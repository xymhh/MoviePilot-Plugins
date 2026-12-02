"""#46 strm（C）：媒体信息提取触发接线单测。

覆盖：
- ``MediaServerNotifier.schedule_mediainfo``（抽出的可复用方法）：只调度
  Emby 服务、按 service_names 过滤、开关关闭时不调度；``_submit_batch``
  刷新成功后仍走它；
- 分享 STRM 生成 / 清理 / 迁移后触发器被调用；
- 全量/增量完成后新增路径触发（只对新增/变化路径；超 500 改全库刷新，
  不逐路径触发）；
- 触发失败有限延迟重试一次（第二次失败不再重试）、冷却 300 秒、队列
  256 上限丢最早。

不发任何真实网络请求：Emby 一律用 request_fn/connection_fn 替身，
115 用 FakeProvider/FakeExporter。
"""

from __future__ import annotations

import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__))))

import plugin_env  # noqa: E402
from plugin_env import (  # noqa: E402
    install_app_mocks,
    load_module,
    register_module,
    register_package,
)

install_app_mocks(
    "app.core", "app.core.cache", "app.core.context", "app.core.metainfo",
    "app.modules", "app.modules.filemanager",
    "app.modules.filemanager.transhandler",
    "app.utils", "app.utils.string", "app.db", "app.db.models",
    "app.helper", "app.core.config",
    "app.chain", "app.chain.mediaserver",
    "app.helper.mediaserver", "app.application", "app.application.mediaserver",
    "app.utils.http",
)
register_module("app.chain.mediaserver", MediaServerChain=object)
register_module("app.schemas", MediaInfo=SimpleNamespace,
                RefreshMediaItem=SimpleNamespace)
register_module("app.schemas.types", MediaType=SimpleNamespace)

_ORIG_BIND_REAL_PATH = plugin_env._bind_real_path
plugin_env._bind_real_path = lambda module, parts: None
try:
    for _name, _path in [
        ("cloudsubscribex", "plugins.v3/cloudsubscribex"),
        ("cloudsubscribex.utils", "plugins.v3/cloudsubscribex/utils"),
        ("cloudsubscribex.core", "plugins.v3/cloudsubscribex/core"),
        ("cloudsubscribex.drive", "plugins.v3/cloudsubscribex/drive"),
        ("cloudsubscribex.drive.p115", "plugins.v3/cloudsubscribex/drive/p115"),
        ("cloudsubscribex.handlers", "plugins.v3/cloudsubscribex/handlers"),
        ("cloudsubscribex.subscribe.engine",
         "plugins.v3/cloudsubscribex/subscribe/engine"),
        ("cloudsubscribex.strm", "plugins.v3/cloudsubscribex/strm"),
    ]:
        register_package(_name, paths=[_path])

    import importlib.util

    from plugin_env import REPO_ROOT

    def _load_strm_package():
        path = os.path.join(REPO_ROOT, "plugins.v3/cloudsubscribex/strm/__init__.py")
        spec = importlib.util.spec_from_file_location(
            "cloudsubscribex.strm", path,
            submodule_search_locations=[os.path.dirname(path)],
        )
        pkg = importlib.util.module_from_spec(spec)
        pkg.__package__ = "cloudsubscribex.strm"
        sys.modules["cloudsubscribex.strm"] = pkg
        spec.loader.exec_module(pkg)
        return pkg

    _naming = sys.modules.get("cloudsubscribex.subscribe.engine.naming")
    if _naming is not None and "plugins.v3" not in str(
            getattr(_naming, "__file__", "")):
        sys.modules.pop("cloudsubscribex.subscribe.engine.naming", None)

    load_module(
        "cloudsubscribex.utils.strm", "plugins.v3/cloudsubscribex/utils/strm.py")
    load_module(
        "cloudsubscribex.utils.strm_scan", "plugins.v3/cloudsubscribex/utils/strm_scan.py")
    load_module(
        "cloudsubscribex.utils.strm_export", "plugins.v3/cloudsubscribex/utils/strm_export.py")
    load_module(
        "cloudsubscribex.utils.strm_deletion_suppression",
        "plugins.v3/cloudsubscribex/utils/strm_deletion_suppression.py")
    load_module(
        "cloudsubscribex.utils.legacy_strm",
        "plugins.v3/cloudsubscribex/utils/legacy_strm.py")
    load_module(
        "cloudsubscribex.subscribe.engine.strm_duplicates",
        "plugins.v3/cloudsubscribex/subscribe/engine/strm_duplicates.py")
    _GENERATOR = load_module(
        "cloudsubscribex.strm.generator",
        "plugins.v3/cloudsubscribex/strm/generator.py")
    load_module(
        "cloudsubscribex.strm.scan", "plugins.v3/cloudsubscribex/strm/scan.py")
    load_module(
        "cloudsubscribex.strm.export_tree",
        "plugins.v3/cloudsubscribex/strm/export_tree.py")
    load_module(
        "cloudsubscribex.strm.duplicates",
        "plugins.v3/cloudsubscribex/strm/duplicates.py")
    _SERVICE = load_module(
        "cloudsubscribex.strm.service",
        "plugins.v3/cloudsubscribex/strm/service.py")
    load_module(
        "cloudsubscribex.strm.share_cleaner",
        "plugins.v3/cloudsubscribex/strm/share_cleaner.py")
    _STRM_PKG = _load_strm_package()
    _MEDIAINFO = load_module(
        "cloudsubscribex.subscribe.engine.mediainfo",
        "plugins.v3/cloudsubscribex/subscribe/engine/mediainfo.py")
    _MEDIA_SERVER = load_module(
        "cloudsubscribex.subscribe.engine.media_server",
        "plugins.v3/cloudsubscribex/subscribe/engine/media_server.py")
finally:
    plugin_env._bind_real_path = _ORIG_BIND_REAL_PATH

StrmService = _SERVICE.StrmService
create_generator = _GENERATOR.create_generator
EmbyMediainfoTrigger = _MEDIAINFO.EmbyMediainfoTrigger
MediaServerNotifier = _MEDIA_SERVER.MediaServerNotifier

BASE_URL = "http://172.17.0.1:9527"
CLOUD_ROOT = "/媒体库"
HOST = "http://emby.local:8096"


# ---------------------------------------------------------------------------
# Emby 替身
# ---------------------------------------------------------------------------

class _FakeResponse:
    def __init__(self, status_code, payload):
        self.status_code = status_code
        self._payload = payload

    def json(self):
        return self._payload


class FakeEmby:
    """可编程的 Emby：Items 是否找得到、POST 触发成功与否。"""

    def __init__(self, found=True, post_status=204):
        self.found = found
        self.post_status = post_status
        self.posts = []
        self.gets = []

    def __call__(self, url, params, method="get", timeout=15):
        if url.endswith("/emby/ScheduledTasks") and method == "get":
            self.gets.append(url)
            return _FakeResponse(200, [
                {"Name": "Extract MediaInfo", "Id": "task-1", "State": "Idle"},
            ]), None
        if "/emby/ScheduledTasks/Running/" in url and method == "post":
            self.posts.append(url)
            return _FakeResponse(self.post_status, {}), None
        if url.endswith("/emby/Items"):
            self.gets.append(url)
            items = (
                [{"Id": "item-1", "Path": params.get("Path")}]
                if self.found else []
            )
            return _FakeResponse(200, {"Items": items}), None
        return _FakeResponse(404, {}), None


def _make_trigger(fake):
    return EmbyMediainfoTrigger(
        path_mappings="",
        connection_fn=lambda name: (HOST, "key", "user"),
        request_fn=fake,
    )


class FakeMediainfo:
    def __init__(self):
        self.scheduled = []

    def schedule(self, name, path, attempt=1):
        self.scheduled.append((name, path, attempt))

    def close(self):
        pass


# ---------------------------------------------------------------------------
# 115 / 媒体刷新替身
# ---------------------------------------------------------------------------

class FakeProvider:
    def __init__(self, tree=None):
        self.tree = tree or {}
        self.dir_ids = {}
        cid = 1
        for path in sorted(self.tree):
            self.dir_ids[path] = cid
            cid += 1

    def resolve_directory(self, path, create=False):
        path = "/" + str(path or "/").strip("/")
        dir_id = self.dir_ids.get(path)
        if dir_id is None:
            return {"dir_id": None, "path": path, "created": False,
                    "error": f"目录不存在：{path}"}
        return {"dir_id": dir_id, "path": path, "created": False, "error": None}

    def list_directory(self, dir_id):
        path = next((p for p, c in self.dir_ids.items() if c == int(dir_id)), None)
        if path is None:
            return []
        subdirs, files = self.tree.get(path, ([], []))
        items = []
        for name in subdirs:
            child = f"{path.rstrip('/')}/{name}" if path != "/" else f"/{name}"
            items.append({"id": self.dir_ids.get(child), "name": name,
                          "is_dir": True, "size": 0, "pickcode": ""})
        for name, pickcode in files:
            items.append({"id": hash((path, name)) % 10 ** 9, "name": name,
                          "is_dir": False, "size": 1024, "pickcode": pickcode,
                          "path": f"{path.rstrip('/')}/{name}"})
        return items

    def find_file(self, path, name):
        _subdirs, files = self.tree.get(path, ([], []))
        for file_name, pickcode in files:
            if file_name == name:
                return {"id": 1, "name": file_name, "is_dir": False,
                        "size": 1024, "pickcode": pickcode,
                        "path": f"{path.rstrip('/')}/{name}"}
        return None


class FakeExporter:
    def __init__(self, paths):
        self.paths = list(paths)

    def export_directory_tree(self, directory_id, *, timeout_seconds=600.0):
        return list(self.paths)


class FakeShareService:
    def __init__(self, files=None):
        self.files = files if files is not None else [
            {"id": "111", "name": "分享片.mkv", "relative_path": "分享片.mkv",
             "size": 1000, "sha1": ""},
        ]

    def resolve_share_download_link(self, *args, **kwargs):
        return "http://example.invalid/download"

    def extract_share_info(self, share_url):
        return {"share_code": "abc123", "receive_code": "9999"}

    def list_share_files(self, share_url, max_depth=10):
        return list(self.files)


class FakeMediaRefresh:
    def __init__(self):
        self.calls = []

    def refresh_media_servers(self, paths, update_type):
        self.calls.append((list(paths) if paths is not None else None, update_type))
        return {"Emby": "ok"}


# ---------------------------------------------------------------------------
# schedule_mediainfo：抽出的方法本身
# ---------------------------------------------------------------------------

class ScheduleMediainfoTest(unittest.TestCase):
    def setUp(self):
        self.notifier = MediaServerNotifier(
            enabled=True, mediaservers=["Emby", "Plex"],
            emby_mediainfo_enabled=True,
        )
        self.addCleanup(self.notifier.close, flush=False)
        self.fake_mediainfo = FakeMediainfo()
        self.notifier._mediainfo = self.fake_mediainfo

    def _services(self):
        return {
            "Emby": SimpleNamespace(type="emby"),
            "Plex": SimpleNamespace(type="plex"),
        }

    def test_only_emby_services_scheduled(self):
        count = self.notifier.schedule_mediainfo(
            [Path("/strm/a.strm"), Path("/strm/b.strm")],
            services=self._services(),
        )
        self.assertEqual(count, 2)
        self.assertEqual(
            [(name, path) for name, path, _ in self.fake_mediainfo.scheduled],
            [("Emby", Path("/strm/a.strm")), ("Emby", Path("/strm/b.strm"))],
        )

    def test_service_names_filter(self):
        count = self.notifier.schedule_mediainfo(
            [Path("/strm/a.strm")], service_names={"Plex"},
            services=self._services(),
        )
        self.assertEqual(count, 0)
        self.assertEqual(self.fake_mediainfo.scheduled, [])

    def test_disabled_flag_schedules_nothing(self):
        notifier = MediaServerNotifier(
            enabled=True, mediaservers=["Emby"], emby_mediainfo_enabled=False)
        self.addCleanup(notifier.close, flush=False)
        notifier._mediainfo = self.fake_mediainfo
        self.assertEqual(
            notifier.schedule_mediainfo(
                [Path("/strm/a.strm")], services=self._services()), 0)
        self.assertEqual(self.fake_mediainfo.scheduled, [])

    def test_submit_batch_still_triggers_after_refresh(self):
        notifier = self.notifier
        notifier._refresh_service = lambda *args, **kwargs: True
        services = {
            "Emby": SimpleNamespace(
                type="emby",
                instance=SimpleNamespace(
                    is_inactive=lambda: False,
                    refresh_library_by_items=lambda items: True,
                ),
            ),
        }
        _MEDIA_SERVER.MediaServerHelper = type(
            "FakeHelper", (),
            {"get_services": staticmethod(lambda name_filters=None: services)},
        )
        item = SimpleNamespace(title="剧", year=2026, type=None, category=None)
        entries = [{
            "item": item,
            "paths": {Path("/strm/a.strm")},
            "deleted_paths": set(),
        }]
        self.assertTrue(notifier._submit_batch(entries))
        self.assertEqual(
            [(name, path) for name, path, _ in self.fake_mediainfo.scheduled],
            [("Emby", Path("/strm/a.strm"))],
        )


# ---------------------------------------------------------------------------
# 触发器本体：有限重试 / 冷却 / 队列上限
# ---------------------------------------------------------------------------

class MediainfoTriggerRetryTest(unittest.TestCase):
    def test_trigger_failure_retries_once_then_gives_up(self):
        fake = FakeEmby(found=True, post_status=500)
        trigger = _make_trigger(fake)
        scheduled = []
        trigger.schedule = lambda name, path, attempt=1: scheduled.append(
            (name, path, attempt))
        try:
            path = Path("/strm/剧 S01E01.strm")
            # 第 1 次：找到文件、POST 失败 → 有限重试一次（15 秒档，attempt=2）。
            trigger.trigger_for_path("emby", path, attempt=1)
            self.assertEqual(len(fake.posts), 1)
            self.assertEqual(len(scheduled), 1)
            self.assertEqual(scheduled[0][2], 2)
            # 第 2 次（重试跑起来）：POST 又失败 → 不再重试。
            trigger.trigger_for_path("emby", path, attempt=2)
            self.assertEqual(len(fake.posts), 2)
            self.assertEqual(len(scheduled), 1)
        finally:
            trigger.close()

    def test_trigger_failure_retry_succeeds(self):
        fake = FakeEmby(found=True, post_status=500)
        trigger = _make_trigger(fake)
        scheduled = []
        trigger.schedule = lambda name, path, attempt=1: scheduled.append(
            (name, path, attempt))
        try:
            path = Path("/strm/剧 S01E01.strm")
            trigger.trigger_for_path("emby", path, attempt=1)
            self.assertEqual(len(scheduled), 1)
            # 重试时 POST 成功：不再调度，且冷却已记。
            fake.post_status = 204
            trigger.trigger_for_path("emby", path, attempt=2)
            self.assertEqual(len(fake.posts), 2)
            self.assertEqual(len(scheduled), 1)
            self.assertIsNotNone(trigger.last_triggered_at("emby"))
        finally:
            trigger.close()

    def test_cooldown_blocks_without_retry(self):
        fake = FakeEmby(found=True, post_status=204)
        trigger = _make_trigger(fake)
        scheduled = []
        trigger.schedule = lambda name, path, attempt=1: scheduled.append(
            (name, path, attempt))
        try:
            path = Path("/strm/剧 S01E01.strm")
            trigger.trigger_for_path("emby", path, attempt=1)
            self.assertEqual(len(fake.posts), 1)
            # 300 秒冷却内再触发：不查 Items、不 POST、不重试。
            gets_before = len(fake.gets)
            trigger.trigger_for_path("emby", path, attempt=1)
            self.assertEqual(len(fake.posts), 1)
            self.assertEqual(len(fake.gets), gets_before)
            self.assertEqual(scheduled, [])
        finally:
            trigger.close()

    def test_schedule_queue_limit_drops_oldest(self):
        trigger = _make_trigger(FakeEmby())
        try:
            for index in range(257):
                trigger.schedule("emby", Path(f"/strm/E{index:03d}.strm"))
            self.assertEqual(len(trigger._timers), 256)
            self.assertNotIn("emby\0/strm/E000.strm", trigger._timers)
            self.assertIn("emby\0/strm/E256.strm", trigger._timers)
        finally:
            trigger.close()


# ---------------------------------------------------------------------------
# STRM 侧接线：生成 / 全量 / 增量 / 清理 / 迁移
# ---------------------------------------------------------------------------

class StrmMediainfoWiringTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.media_refresh = FakeMediaRefresh()
        self.scheduled = []

        def scheduler(paths, refreshed):
            self.scheduled.append((list(paths), dict(refreshed)))
            return len(paths)

        self.scheduler = scheduler

    def _make_service(self, provider=None, **kwargs):
        kwargs.setdefault("generator", create_generator(BASE_URL))
        kwargs.setdefault("local_root", str(self.root))
        kwargs.setdefault("cloud_root", CLOUD_ROOT)
        kwargs.setdefault("media_refresh", self.media_refresh)
        kwargs.setdefault("mediainfo_scheduler", self.scheduler)
        kwargs.setdefault("full_scan_interval_seconds", 0.0)
        if provider is not None:
            kwargs["driver"] = provider
        return StrmService(**kwargs)

    def test_share_strm_generation_triggers(self):
        service = self._make_service(share_service=FakeShareService())
        result = service.generate_share_strm(
            "https://115.com/s/abc123", save_path=str(self.root))
        self.assertEqual(result["created"], 1)
        self.assertEqual(result["mediainfo_scheduled"], 1)
        self.assertEqual(len(self.scheduled), 1)
        self.assertEqual(
            self.scheduled[0][0], [self.root / "分享片.strm"])
        self.assertEqual(self.media_refresh.calls[0][1], "Created")

    def test_full_scan_triggers_for_new_paths(self):
        provider = FakeProvider({
            CLOUD_ROOT: (["电影"], []),
            f"{CLOUD_ROOT}/电影": ([], [("A.mkv", "pc1"), ("B.mkv", "pc2")]),
        })
        service = self._make_service(provider)
        stats = service.rebuild_full()
        self.assertEqual(stats["created"], 2)
        self.assertEqual(len(self.scheduled), 1)
        self.assertEqual(
            sorted(str(path) for path in self.scheduled[0][0]),
            sorted([str(self.root / "电影" / "A.strm"),
                    str(self.root / "电影" / "B.strm")]),
        )
        self.assertEqual(self.media_refresh.calls[0][1], "Created")

    def test_full_scan_over_limit_falls_back_to_full_refresh(self):
        tree = {CLOUD_ROOT: ([], [(f"E{i:03d}.mkv", f"pc{i}") for i in range(501)])}
        provider = FakeProvider(tree)
        service = self._make_service(provider)
        stats = service.rebuild_full()
        self.assertEqual(stats["created"], 501)
        # 超 500：全库刷新（paths=None），不逐路径触发。
        self.assertEqual(self.media_refresh.calls, [(None, "Created")])
        self.assertEqual(self.scheduled, [])

    def test_incremental_triggers_for_new_paths(self):
        provider = FakeProvider({
            CLOUD_ROOT: (["电影"], []),
            f"{CLOUD_ROOT}/电影": ([], [("A.mkv", "pc1")]),
        })
        exporter = FakeExporter(["/电影/A.mkv"])
        service = self._make_service(provider, exporter=exporter)
        stats = service.rebuild_incremental()
        self.assertEqual(stats["created"], 1)
        self.assertEqual(len(self.scheduled), 1)
        self.assertEqual(
            self.scheduled[0][0], [self.root / "电影" / "A.strm"])

    def test_clean_share_strm_triggers(self):
        target = self.root / "分享片.strm"
        target.write_text(
            f"{BASE_URL}/api/v1/plugin/CloudSubscribeX/redirect"
            "?share_code=abc123&receive_code=9999&id=111&file_name=分享片.mkv",
            encoding="utf-8")
        service = self._make_service(share_service=FakeShareService())
        result = service.clean_share_strm(
            "https://115.com/s/abc123", save_path=str(self.root))
        self.assertEqual(result["removed"], 1)
        self.assertFalse(target.exists())
        self.assertEqual(len(self.scheduled), 1)
        self.assertEqual(self.scheduled[0][0], [target])

    def test_migrate_legacy_strm_triggers(self):
        legacy = self.root / "旧.strm"
        legacy.write_text(
            "http://127.0.0.1:3000/api/v1/plugin/P115StrmHelper/redirect_url"
            "?pickcode=" + "a" * 17, encoding="utf-8")
        service = self._make_service()
        result = service.migrate_legacy_strm(root=str(self.root))
        self.assertEqual(result["migrated"], 1)
        self.assertEqual(len(self.scheduled), 1)
        self.assertEqual(self.scheduled[0][0], [legacy])

    def test_full_scan_cleanup_orphans_switch(self):
        provider = FakeProvider({
            CLOUD_ROOT: ([], [("A.mkv", "pc1")]),
        })
        orphan = self.root / "孤儿.strm"
        orphan.write_text("http://example.invalid/x", encoding="utf-8")
        (self.root / "孤儿.nfo").write_text("nfo", encoding="utf-8")
        service = self._make_service(provider)
        # 默认关：孤儿保留。
        stats = service.rebuild_full()
        self.assertEqual(stats.get("orphans", 0), 0)
        self.assertTrue(orphan.exists())
        # 开关开：孤儿被清（附带 .nfo）。
        stats = service.rebuild_full(
            cleanup_orphans=True, sweep_nfo=True)
        self.assertEqual(stats.get("orphans", 0), 1)
        self.assertFalse(orphan.exists())
        self.assertFalse((self.root / "孤儿.nfo").exists())


if __name__ == "__main__":
    unittest.main()
