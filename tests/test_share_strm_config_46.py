"""#46 strm（B）：分享 STRM 生成补齐单测。

覆盖：
- 多分享配置表 + 定时分享同步（插件级 run_share_strm_sync：逐个调生成、
  单个失败不影响其余、空/非法条目跳过；定时服务按开关 + cron 注册）；
- min_file_size 门槛（小于门槛跳过并计数；大小未知时 fail-open 不拦）；
- 分享缓存读写（生成时登记、TransferOverwriteCheck 查真实大小、删除时清掉）；
- 新配置键默认值（真实 UIConfig）与 6 个新端点的注册。

服务级用 test_strm_phase_c 同款 v3 加载器；插件级复用
test_organize_strm_api_phase_c 的 _ensure_loaded/_make_bare_plugin
（真实加载 plugins.v3/cloudsubscribex/__init__.py）。
"""

from __future__ import annotations

import os
import sys
import tempfile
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
    _CLEANER = load_module(
        "cloudsubscribex.strm.share_cleaner",
        "plugins.v3/cloudsubscribex/strm/share_cleaner.py")
    _STRM_PKG = _load_strm_package()
finally:
    plugin_env._bind_real_path = _ORIG_BIND_REAL_PATH

StrmService = _SERVICE.StrmService
create_generator = _GENERATOR.create_generator
ShareStrmCache = _CLEANER.ShareStrmCache

BASE_URL = "http://172.17.0.1:9527"

# 插件级加载器（复用 organize 测试的真实壳加载，见模块 docstring）。
import test_organize_strm_api_phase_c as _organize_tests  # noqa: E402


def tearDownModule():
    """恢复 organize 加载器在 setUpModule 时拍的快照，避免污染后续测试。"""
    state = _organize_tests._STATE
    if state.get("snapshot") is not None:
        _organize_tests._restore_modules(state["snapshot"])
        state["snapshot"] = None
        state["plugin"] = None
        state["runtime"] = None
        state["registration"] = None


class FakeRuntimeStore:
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


class FakeShareService:
    def __init__(self, files=None):
        self.files = files if files is not None else [
            {"id": "1", "name": "大片.mkv", "relative_path": "大片.mkv",
             "size": 2_000_000_000, "sha1": "aaa"},
            {"id": "2", "name": "预告.mkv", "relative_path": "预告.mkv",
             "size": 5_000_000, "sha1": "bbb"},
            {"id": "3", "name": "未知大小.mkv", "relative_path": "未知大小.mkv",
             "size": None, "sha1": ""},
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
        self.calls.append((list(paths), update_type))
        return {"Emby": "ok"}


def _make_service(local_root, **kwargs):
    kwargs.setdefault("generator", create_generator(BASE_URL))
    kwargs.setdefault("local_root", str(local_root))
    kwargs.setdefault("share_service", FakeShareService())
    return StrmService(**kwargs)


class MinFileSizeTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def test_below_threshold_skipped_and_counted(self):
        service = _make_service(self.root)
        result = service.generate_share_strm(
            "https://115.com/s/abc123", save_path=str(self.root),
            min_file_size=100_000_000,
        )
        # 大片 2GB + 大小未知（fail-open）生成；预告 5MB 被门槛拦下。
        self.assertEqual(result["created"], 2)
        self.assertEqual(result["skipped_min_size"], 1)
        self.assertEqual(result["skipped"], 1)
        self.assertTrue((self.root / "大片.strm").exists())
        self.assertFalse((self.root / "预告.strm").exists())
        # 大小未知的文件 fail-open，不拦。
        self.assertTrue((self.root / "未知大小.strm").exists())

    def test_zero_threshold_keeps_everything(self):
        service = _make_service(self.root)
        result = service.generate_share_strm(
            "https://115.com/s/abc123", save_path=str(self.root),
            min_file_size=0,
        )
        self.assertEqual(result["created"], 3)
        self.assertEqual(result["skipped_min_size"], 0)

    def test_constructor_default_threshold(self):
        service = _make_service(self.root, min_file_size=100_000_000)
        result = service.generate_share_strm(
            "https://115.com/s/abc123", save_path=str(self.root),
        )
        self.assertEqual(result["created"], 2)
        self.assertEqual(result["skipped_min_size"], 1)


class ShareCacheTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.state_store = FakeStateStore()

    def test_generate_registers_cache(self):
        service = _make_service(self.root, state_store=self.state_store)
        service.generate_share_strm(
            "https://115.com/s/abc123", save_path=str(self.root),
        )
        cache = service._get_share_cache()
        entry = cache.lookup("abc123", "9999", "1")
        self.assertIsNotNone(entry)
        self.assertEqual(entry["size"], 2_000_000_000)
        self.assertEqual(entry["sha1"], "aaa")
        self.assertIsNone(cache.lookup("abc123", "9999", "nope"))

    def test_cache_persists_and_drops(self):
        store = self.state_store.runtime_store("share_strm_cache")
        cache = ShareStrmCache(store)
        cache.register("s1", "r1", "10", size=777, sha1="x")
        # 另一实例读同一 store 能读到（持久化生效）。
        other = ShareStrmCache(store)
        self.assertEqual(other.lookup("s1", "r1", "10")["size"], 777)
        self.assertTrue(other.drop("s1", "r1", "10"))
        self.assertIsNone(other.lookup("s1", "r1", "10"))
        # 删除也已持久化：新实例读不到。
        fresh = ShareStrmCache(store)
        self.assertIsNone(fresh.lookup("s1", "r1", "10"))
        fresh.register("s1", "r1", "11", size=1, sha1="")
        fresh.register("s1", "r1", "12", size=2, sha1="")
        self.assertEqual(fresh.drop_share("s1", "r1"), 2)

    def test_overwrite_check_fills_real_sizes(self):
        service = _make_service(self.root, state_store=self.state_store)
        service.generate_share_strm(
            "https://115.com/s/abc123", save_path=str(self.root),
        )
        source = self.root / "大片.strm"
        target = self.root / "预告.strm"
        event_data = SimpleNamespace(
            fileitem=SimpleNamespace(path=str(source), name="大片.strm"),
            target_item=SimpleNamespace(path=str(target), name="预告.strm"),
            target_storage="local",
            overwrite_mode="size",
            source_size=None, target_size=None, overwrite=None,
        )
        service.apply_transfer_overwrite_check(event_data)
        self.assertEqual(event_data.source_size, 2_000_000_000)
        self.assertEqual(event_data.target_size, 5_000_000)
        self.assertIsNone(event_data.overwrite)  # 不直接给覆盖决策
        self.assertEqual(event_data.source, "CloudSubscribeX 分享缓存")

    def test_overwrite_check_ignores_unknown_and_non_strm(self):
        service = _make_service(self.root, state_store=self.state_store)
        unknown = self.root / "未知.strm"
        unknown.write_text(
            f"{BASE_URL}/api/v1/plugin/CloudSubscribeX/redirect"
            "?share_code=zzz&receive_code=0000&id=99&file_name=x.mkv",
            encoding="utf-8",
        )
        event_data = SimpleNamespace(
            fileitem=SimpleNamespace(path=str(unknown), name="未知.strm"),
            target_item=SimpleNamespace(path="/tmp/普通.mkv", name="普通.mkv"),
            source_size=None, target_size=None, overwrite=None,
        )
        service.apply_transfer_overwrite_check(event_data)
        self.assertIsNone(event_data.source_size)
        self.assertIsNone(event_data.target_size)


class _PluginLevelTest(unittest.TestCase):
    """插件级用例的公共加载：真实壳 + 裸插件实例。"""

    @classmethod
    def setUpClass(cls):
        state = _organize_tests._ensure_loaded()
        cls.plugin_module = state["plugin"]
        cls.registration_module = state["registration"]

    def _bare_plugin(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        return _organize_tests._make_bare_plugin(
            self.plugin_module, tmp.name)


class MultiShareSyncTest(_PluginLevelTest):
    def test_sync_iterates_configs_and_isolates_failures(self):
        plugin = self._bare_plugin()
        calls = []

        def fake_generate(share_url, save_path="", overwrite=False):
            calls.append((share_url, save_path, overwrite))
            if share_url.endswith("/bad"):
                raise RuntimeError("分享已失效")
            return {"success": True, "message": "ok", "data": {}}

        plugin.generate_share_strm = fake_generate
        plugin._share_strm_configs = [
            {"share_url": "https://115.com/s/good1", "save_path": "/strm/a",
             "overwrite": True},
            {"share_url": "https://115.com/s/bad"},
            {"share_url": "https://115.com/s/good2", "save_path": ""},
            {"share_url": ""},  # 空链接跳过
            "not-a-dict",  # 非法条目跳过
            {"save_path": "/strm/no-url"},  # 无链接跳过
        ]
        result = plugin.run_share_strm_sync()
        self.assertTrue(result["success"])
        self.assertEqual(result["total"], 3)
        self.assertEqual(result["succeeded"], 2)
        self.assertEqual(
            calls,
            [("https://115.com/s/good1", "/strm/a", True),
             ("https://115.com/s/bad", "", False),
             ("https://115.com/s/good2", "", False)],
        )
        self.assertFalse(result["results"][1]["success"])

    def test_sync_with_non_list_configs(self):
        plugin = self._bare_plugin()
        plugin._share_strm_configs = "not-a-list"
        result = plugin.run_share_strm_sync()
        self.assertEqual(result["total"], 0)


class ConfigDefaultsTest(_PluginLevelTest):
    def test_new_config_keys_and_defaults(self):
        config_module = sys.modules["cloudsubscribex.core.config"]
        defaults = config_module.UIConfig.get_default_config()
        expected = {
            "strm_full_scan_cleanup_orphans": False,
            "strm_full_scan_cleanup_delete_nfo": False,
            "strm_full_scan_cleanup_delete_empty_dirs": False,
            "share_strm_min_file_size": 0,
            "share_strm_organize_after_generate": False,
            "share_strm_configs": [],
            "share_strm_sync_enabled": False,
            "share_strm_sync_cron": "0 6 * * *",
            "share_strm_cleanup_enabled": False,
            "share_strm_cleanup_cron": "0 5 * * 0",
            "share_strm_cleanup_paths": [],
            "share_strm_cleanup_delete_mode": "confirm",
            "share_strm_cleanup_delete_nfo": False,
            "share_strm_cleanup_delete_empty_dirs": False,
            "share_strm_cleanup_delete_organize_records": False,
            "share_strm_cleanup_register_missing_media": False,
        }
        for key, value in expected.items():
            self.assertIn(key, defaults, f"缺少配置键：{key}")
            self.assertEqual(defaults[key], value, f"配置键默认值不对：{key}")
        # 新键都在白名单里（get_default_config 的键 + EXTRA_KEYS）。
        for key in expected:
            self.assertTrue(
                config_module.is_plugin_config_key(key), f"白名单缺键：{key}")


class ShareCleanupRegistrationTest(_PluginLevelTest):
    def _registration(self, cleaner):
        plugin = self._bare_plugin()
        plugin._get_share_strm_cleaner = lambda: cleaner
        cleanup_api = self.plugin_module.ShareCleanupApi(plugin)

        class _Owner:
            def __getattr__(self, name):
                if name.startswith("api_share_cleanup_"):
                    return getattr(cleanup_api, name)
                return lambda *args, **kwargs: {"success": True}

        registration = self.registration_module.MoviePilotRegistration(_Owner())
        return registration, cleanup_api

    def test_six_endpoints_registered_and_bound(self):
        registration, cleanup_api = self._registration(cleaner=None)
        entries = registration.get_api()
        by_path = {}
        for entry in entries:
            for method in entry["methods"]:
                self.assertNotIn(
                    (method, entry["path"]), by_path,
                    f"重复端点 {method} {entry['path']}")
                by_path[(method, entry["path"])] = entry
        expected = {
            ("POST", "/share_cleanup/scan"): "api_share_cleanup_scan",
            ("GET", "/share_cleanup/pending"): "api_share_cleanup_pending",
            ("POST", "/share_cleanup/execute"): "api_share_cleanup_execute",
            ("POST", "/share_cleanup/cancel"): "api_share_cleanup_cancel",
            ("GET", "/share_cleanup/last_summary"): "api_share_cleanup_last_summary",
            ("GET", "/share_cleanup/missing_media"): "api_share_cleanup_missing_media",
        }
        for (method, path), handler in expected.items():
            self.assertIn((method, path), by_path, f"缺少端点 {method} {path}")
            entry = by_path[(method, path)]
            self.assertEqual(entry["auth"], "bear")
            self.assertIs(
                getattr(entry["endpoint"], "__self__", None), cleanup_api,
                f"{path} 应绑定到 ShareCleanupApi 实例",
            )
            self.assertEqual(
                getattr(entry["endpoint"], "__name__", None), handler)

    def test_api_passthrough_to_cleaner(self):
        class FakeCleaner:
            def __init__(self):
                self.calls = []

            def scan(self, roots=None):
                self.calls.append(("scan", roots))
                return {"success": True, "scanned": 3, "invalid": 1,
                        "message": "ok"}

            def pending(self):
                self.calls.append(("pending",))
                return {"batch_id": "b1", "items": []}

            def execute(self, batch_id):
                self.calls.append(("execute", batch_id))
                return {"success": True, "removed": 1}

            def cancel(self, batch_id):
                self.calls.append(("cancel", batch_id))
                return {"success": True, "cancelled": 1}

            def last_summary(self):
                self.calls.append(("last_summary",))
                return {"scanned": 3}

            def missing_media(self, limit=100):
                self.calls.append(("missing_media", limit))
                return [{"path": "/x.strm"}]

        fake = FakeCleaner()
        registration, cleanup_api = self._registration(cleaner=fake)
        self.assertTrue(cleanup_api.api_share_cleanup_scan({})["success"])
        self.assertEqual(
            cleanup_api.api_share_cleanup_pending()["data"]["batch_id"], "b1")
        result = cleanup_api.api_share_cleanup_execute({"batch_id": "b1"})
        self.assertTrue(result["success"])
        self.assertIn("已删除 1 个", result["message"])
        result = cleanup_api.api_share_cleanup_cancel({"batch_id": "b1"})
        self.assertTrue(result["success"])
        self.assertEqual(cleanup_api.api_share_cleanup_last_summary()["data"]["scanned"], 3)
        self.assertEqual(
            len(cleanup_api.api_share_cleanup_missing_media()["data"]), 1)
        self.assertFalse(cleanup_api.api_share_cleanup_execute({})["success"])
        self.assertEqual(
            [call[0] for call in fake.calls],
            ["scan", "pending", "execute", "cancel", "last_summary",
             "missing_media"],
        )


class MaintenanceServicesTest(_PluginLevelTest):
    def _services(self, **attrs):
        plugin = self._bare_plugin()
        for key, value in attrs.items():
            setattr(plugin, key, value)
        registration = self.registration_module.MoviePilotRegistration(plugin)
        return registration._maintenance_services()

    def test_share_services_registered_when_enabled(self):
        services = self._services(
            _strm_generate_enabled=True,
            _share_strm_sync_enabled=True,
            _share_strm_sync_cron="0 6 * * *",
            _share_strm_cleanup_enabled=True,
            _share_strm_cleanup_cron="0 5 * * 0",
        )
        by_id = {item["id"]: item for item in services}
        self.assertIn("CloudSubscribe_ShareStrmSync", by_id)
        self.assertIn("CloudSubscribe_ShareStrmCleanup", by_id)
        self.assertEqual(
            by_id["CloudSubscribe_ShareStrmSync"]["func_kwargs"],
            {"task": "share_strm_sync"},
        )
        self.assertEqual(
            by_id["CloudSubscribe_ShareStrmCleanup"]["func_kwargs"],
            {"task": "share_strm_cleanup"},
        )

    def test_share_services_absent_when_disabled(self):
        services = self._services(_strm_generate_enabled=True)
        ids = {item["id"] for item in services}
        self.assertNotIn("CloudSubscribe_ShareStrmSync", ids)
        self.assertNotIn("CloudSubscribe_ShareStrmCleanup", ids)

    def test_share_services_absent_on_invalid_cron(self):
        # 测试环境里 apscheduler 是桩（from_crontab 永不抛错），且
        # sys.modules 已被桩顶替、import 拿不到真实 CronTrigger；这里把
        # 插件的 _cron_is_valid 换成严格校验函数，只验证“非法 cron 时
        # 不注册”这条接线本身（校验逻辑是既有 _cron_is_valid 的职责）。
        plugin_cls = self.plugin_module.CloudSubscribeX
        original = plugin_cls.__dict__["_cron_is_valid"]
        plugin_cls._cron_is_valid = staticmethod(
            lambda expr: expr in ("0 6 * * *", "0 5 * * 0"))
        self.addCleanup(setattr, plugin_cls, "_cron_is_valid", original)
        services = self._services(
            _strm_generate_enabled=True,
            _share_strm_sync_enabled=True,
            _share_strm_sync_cron="not-a-cron",
            _share_strm_cleanup_enabled=True,
            _share_strm_cleanup_cron="0 5 * * 0",
        )
        ids = {item["id"] for item in services}
        self.assertNotIn("CloudSubscribe_ShareStrmSync", ids)
        self.assertIn("CloudSubscribe_ShareStrmCleanup", ids)


if __name__ == "__main__":
    unittest.main()
