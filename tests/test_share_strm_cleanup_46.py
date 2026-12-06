"""#46 strm（A）：分享 STRM 失效清理单测。

覆盖：分享 STRM 内容解析（share_code/receive_code/id）、逐个 share_snap
校验有效/失效/过期三种状态、待确认队列 claim/execute/cancel、删除屏蔽
登记、摘要持久化、already_running 互斥、默认 confirm 不立即删除。

用仓库 tests/ 的 mock 环境 + unittest 跑，不发任何真实网络请求：
share_snap 一律用 FakeShareService 替身，删除走真实
``StrmService.delete_share_strm_files``（与 clean_share_strm 共用的唯一实现）。
"""

from __future__ import annotations

import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__))))

import plugin_env  # noqa: E402
from plugin_env import (  # noqa: E402
    install_app_mocks,
    load_module,
    register_package,
)

# install_app_mocks 先跑（它依赖 plugin_env 把包路径绑到 plugins.v3）；
# 之后把 _bind_real_path 置空，再把 v3 包路径显式注册上去，否则
# _ensure_parents 会把 subscribe.engine 等包的 __path__ 绑回 v2。
install_app_mocks(
    "app.core", "app.core.cache", "app.core.context", "app.core.metainfo",
    "app.modules", "app.modules.filemanager",
    "app.modules.filemanager.transhandler",
    "app.utils", "app.utils.string", "app.db", "app.db.models",
    "app.helper", "app.core.config",
)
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

    _UTILS_STRM = load_module(
        "cloudsubscribex.utils.strm", "plugins.v3/cloudsubscribex/utils/strm.py")
    _UTILS_SCAN = load_module(
        "cloudsubscribex.utils.strm_scan", "plugins.v3/cloudsubscribex/utils/strm_scan.py")
    _UTILS_EXPORT = load_module(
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
    _SCAN = load_module(
        "cloudsubscribex.strm.scan", "plugins.v3/cloudsubscribex/strm/scan.py")
    _EXPORT_TREE = load_module(
        "cloudsubscribex.strm.export_tree",
        "plugins.v3/cloudsubscribex/strm/export_tree.py")
    _DUPLICATES = load_module(
        "cloudsubscribex.strm.duplicates",
        "plugins.v3/cloudsubscribex/strm/duplicates.py")
    _SERVICE = load_module(
        "cloudsubscribex.strm.service",
        "plugins.v3/cloudsubscribex/strm/service.py")
    _CLEANER = load_module(
        "cloudsubscribex.strm.share_cleaner",
        "plugins.v3/cloudsubscribex/strm/share_cleaner.py")
    _STRM_PKG = _load_strm_package()
finally:
    plugin_env._bind_real_path = _ORIG_BIND_REAL_PATH

StrmService = _SERVICE.StrmService
create_generator = _GENERATOR.create_generator
ShareStrmCleaner = _CLEANER.ShareStrmCleaner
ShareStrmCache = _CLEANER.ShareStrmCache
parse_share_strm_content = _CLEANER.parse_share_strm_content
build_share_url = _CLEANER.build_share_url

BASE_URL = "http://172.17.0.1:9527"


def _share_content(share_code, receive_code, file_id, file_name="S01E01.mkv"):
    return (
        f"{BASE_URL}/api/v1/plugin/CloudSubscribeX/redirect"
        f"?share_code={share_code}&receive_code={receive_code}"
        f"&id={file_id}&file_name={file_name}"
    )


def _status(valid=False, expired=False, cancelled=False, deleted=False, message=""):
    return SimpleNamespace(
        is_valid=valid, is_expired=expired, is_cancelled=cancelled,
        is_deleted=deleted, error_code=0 if valid else 404,
        error_message=message, status_text=message or ("有效" if valid else "分享已失效"),
    )


class FakeShareService:
    """check_share_status 替身：按 share_code 返回预设状态。"""

    def __init__(self, by_code=None, delay: float = 0.0):
        self.by_code = dict(by_code or {})
        self.delay = delay
        self.calls = []
        self._gate = None

    def check_share_status(self, share_url):
        self.calls.append(share_url)
        if self._gate is not None:
            self._gate.wait(timeout=10)
        if self.delay:
            time.sleep(self.delay)
        code = share_url.split("/s/")[-1].split("?")[0]
        status = self.by_code.get(code)
        if status is None:
            return _status(valid=False, message="分享不存在")
        if isinstance(status, Exception):
            raise status
        return status


class FakeRuntimeStore:
    """runtime_store 替身：内存 dict。"""

    def __init__(self):
        self.data = {}

    def load(self, key, default=None):
        return self.data.get(key, default)

    def save(self, key, value):
        self.data[key] = value


class FakeStateStore:
    def __init__(self):
        self.namespaces = {}

    def runtime_store(self, namespace):
        store = self.namespaces.get(namespace)
        if store is None:
            store = FakeRuntimeStore()
            self.namespaces[namespace] = store
        return store


class FakeMediaRefresh:
    def __init__(self):
        self.calls = []

    def refresh_media_servers(self, paths, update_type):
        self.calls.append((list(paths), update_type))
        return {"Emby": "ok"}


class ShareStrmCleanupTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name) / "share"
        self.root.mkdir(parents=True)
        self.state_store = FakeStateStore()
        self.suppressed = []
        self.media_refresh = FakeMediaRefresh()
        # 真实 StrmService 只当删除实现（delete_share_strm_files），
        # on_strm_deleted 记录屏蔽登记。
        self.strm_service = StrmService(
            generator=create_generator(BASE_URL),
            local_root=str(self.root),
            on_strm_deleted=lambda path: self.suppressed.append(str(path)),
        )

    def _write(self, name, content, subdir=""):
        target = self.root / subdir / name if subdir else self.root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        return target

    def _make_cleaner(self, share_service, **kwargs):
        kwargs.setdefault("roots", [str(self.root)])
        kwargs.setdefault("share_service", share_service)
        kwargs.setdefault("strm_service", self.strm_service)
        kwargs.setdefault("state_store", self.state_store)
        kwargs.setdefault("media_refresh", self.media_refresh)
        kwargs.setdefault("check_interval_seconds", 0)
        return ShareStrmCleaner(**kwargs)

    def test_parse_share_strm_content(self):
        parsed = parse_share_strm_content(
            _share_content("sw123", "abcd", "9001", "剧 S01E01.mkv"))
        self.assertEqual(parsed, {
            "share_code": "sw123", "receive_code": "abcd",
            "file_id": "9001", "file_name": "剧 S01E01.mkv",
        })
        self.assertIsNone(parse_share_strm_content(
            "http://h/redirect?pickcode=" + "a" * 17))
        self.assertIsNone(parse_share_strm_content("not a url"))
        self.assertIsNone(parse_share_strm_content(""))

    def test_build_share_url_roundtrip(self):
        url = build_share_url("sw123", "abcd")
        self.assertEqual(url, "https://115.com/s/sw123?password=abcd")

    def test_scan_classifies_valid_expired_cancelled(self):
        self._write("ok.strm", _share_content("good", "1111", "1"))
        self._write("old.strm", _share_content("gone", "2222", "2"))
        self._write("off.strm", _share_content("stop", "3333", "3"))
        self._write("plain.strm", "http://example.invalid/direct.mkv")
        service = FakeShareService({
            "good": _status(valid=True),
            "gone": _status(expired=True, message="分享已过期"),
            "stop": _status(cancelled=True, message="分享已取消"),
        })
        cleaner = self._make_cleaner(service)
        summary = cleaner.scan()
        self.assertTrue(summary["success"])
        self.assertEqual(summary["scanned"], 4)
        self.assertEqual(summary["share_groups"], 3)
        self.assertEqual(summary["valid"], 1)
        self.assertEqual(summary["invalid"], 2)
        self.assertEqual(summary["skipped_not_share"], 1)
        self.assertEqual(summary["pending"], 2)
        self.assertEqual(summary["deleted"], 0)
        # 默认 confirm：文件还在，只进待确认队列。
        self.assertTrue((self.root / "old.strm").exists())
        self.assertTrue((self.root / "off.strm").exists())
        batch = cleaner.pending()
        self.assertIsNotNone(batch)
        self.assertEqual(batch["status"], "pending")
        self.assertEqual(
            sorted(item["file_id"] for item in batch["items"]), ["2", "3"])
        self.assertEqual(
            {item["file_id"]: item["reason"] for item in batch["items"]},
            {"2": "分享已过期", "3": "分享已取消"})

    def test_scan_unknown_status_not_queued(self):
        self._write("bad.strm", _share_content("boom", "1111", "9"))
        service = FakeShareService({"boom": RuntimeError("115 限流")})
        cleaner = self._make_cleaner(service)
        summary = cleaner.scan()
        self.assertEqual(summary["invalid"], 0)
        self.assertEqual(summary["unknown"], 1)
        self.assertIsNone(cleaner.pending())
        self.assertTrue((self.root / "bad.strm").exists())

    def test_execute_deletes_and_registers_suppression(self):
        gone = self._write("gone.strm", _share_content("gone", "2222", "2"))
        self._write("gone.nfo", "nfo")
        service = FakeShareService({"gone": _status(expired=True, message="分享已过期")})
        cleaner = self._make_cleaner(
            service, delete_nfo=True, register_missing_media=True)
        cleaner.scan()  # 只需副作用（生成待确认批次），返回值本用例不 assert
        batch = cleaner.pending()
        self.assertIsNotNone(batch)
        result = cleaner.execute(batch["batch_id"])
        self.assertTrue(result["success"])
        self.assertEqual(result["removed"], 1)
        self.assertFalse(gone.exists())
        # 同主干 .nfo 顺带删除。
        self.assertFalse((self.root / "gone.nfo").exists())
        # 删除屏蔽已登记（防 v1.31.6 事故重现）。
        self.assertIn(str(gone), self.suppressed)
        # 媒体服务器收到 Deleted 刷新。
        self.assertEqual(self.media_refresh.calls, [([gone], "Deleted")])
        # 待确认队列已清空，摘要持久化。
        self.assertIsNone(cleaner.pending())
        self.assertEqual(cleaner.last_summary()["deleted"], 1)
        # 缺失媒体已登记。
        missing = cleaner.missing_media()
        self.assertEqual(len(missing), 1)
        self.assertEqual(missing[0]["file_id"], "2")
        # 批次只执行一次：重复执行返回失败。
        again = cleaner.execute(batch["batch_id"])
        self.assertFalse(again["success"])

    def test_execute_drops_share_cache_when_configured(self):
        self._write("gone.strm", _share_content("gone", "2222", "2"))
        cache = ShareStrmCache(self.state_store.runtime_store("share_strm_cache"))
        cache.register("gone", "2222", "2", size=1234, sha1="abc")
        service = FakeShareService({"gone": _status(expired=True, message="分享已过期")})
        cleaner = self._make_cleaner(
            service, share_cache=cache, delete_organize_records=True)
        cleaner.scan()
        batch = cleaner.pending()
        result = cleaner.execute(batch["batch_id"])
        self.assertEqual(result["cache_dropped"], 1)
        self.assertIsNone(cache.lookup("gone", "2222", "2"))

    def test_cancel_keeps_files(self):
        self._write("gone.strm", _share_content("gone", "2222", "2"))
        service = FakeShareService({"gone": _status(expired=True, message="分享已过期")})
        cleaner = self._make_cleaner(service)
        cleaner.scan()
        batch = cleaner.pending()
        result = cleaner.cancel(batch["batch_id"])
        self.assertTrue(result["success"])
        self.assertEqual(result["cancelled"], 1)
        self.assertTrue((self.root / "gone.strm").exists())
        self.assertIsNone(cleaner.pending())
        self.assertFalse(cleaner.execute(batch["batch_id"])["success"])

    def test_immediate_mode_deletes_on_scan(self):
        gone = self._write("gone.strm", _share_content("gone", "2222", "2"))
        service = FakeShareService({"gone": _status(expired=True, message="分享已过期")})
        cleaner = self._make_cleaner(service, delete_mode="immediate")
        summary = cleaner.scan()
        self.assertEqual(summary["deleted"], 1)
        self.assertEqual(summary["pending"], 0)
        self.assertFalse(gone.exists())
        self.assertIsNone(cleaner.pending())

    def test_already_running_mutex(self):
        self._write("gone.strm", _share_content("gone", "2222", "2"))
        service = FakeShareService({"gone": _status(expired=True, message="分享已过期")})
        gate = threading.Event()
        service._gate = gate
        cleaner = self._make_cleaner(service)
        thread = threading.Thread(target=cleaner.scan, daemon=True)
        thread.start()
        try:
            for _ in range(100):
                if service.calls:
                    break
                time.sleep(0.01)
            self.assertTrue(service.calls, "扫描线程未开始校验")
            again = cleaner.scan()
            self.assertFalse(again.get("success", True))
            self.assertTrue(again.get("already_running"))
            again_execute = cleaner.execute("whatever")
            self.assertTrue(again_execute.get("already_running"))
        finally:
            gate.set()
            thread.join(timeout=10)
        self.assertFalse(thread.is_alive())

    def test_summary_persists_across_instances(self):
        self._write("gone.strm", _share_content("gone", "2222", "2"))
        service = FakeShareService({"gone": _status(expired=True, message="分享已过期")})
        cleaner = self._make_cleaner(service)
        first = cleaner.scan()
        other = self._make_cleaner(service)
        saved = other.last_summary()
        self.assertIsNotNone(saved)
        self.assertEqual(saved["invalid"], first["invalid"])
        self.assertEqual(saved["batch_id"], first["batch_id"])

    def test_delete_empty_dirs_prunes_parents(self):
        target = self._write("gone.strm", _share_content("gone", "2222", "2"),
                             subdir="剧集/某剧")
        service = FakeShareService({"gone": _status(expired=True, message="分享已过期")})
        cleaner = self._make_cleaner(service, delete_empty_dirs=True)
        cleaner.scan()
        batch = cleaner.pending()
        cleaner.execute(batch["batch_id"])
        self.assertFalse(target.exists())
        # 删空后的两级父目录都被清理，但清理根本身保留。
        self.assertFalse((self.root / "剧集" / "某剧").exists())
        self.assertFalse((self.root / "剧集").exists())
        self.assertTrue(self.root.exists())


if __name__ == "__main__":
    unittest.main()
