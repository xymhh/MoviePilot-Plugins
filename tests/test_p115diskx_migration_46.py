"""#46 §3：P115DiskX 配置迁移单测。

固定契约：

组1 触发条件：
  1. 旧配置存在 → 按映射合并（cookie/代理/凭据/并发/分片/引擎/8 个超时）；
  2. CSX 已有值 → 不覆盖（键缺失才填；凭据类键为空才填）；
  3. 旧代理等于 P115DiskX 默认值 http://mihomo:7890 → 不迁移；
  4. 旧配置不存在 → 静默跳过，不写留痕、不调 update_config；
  5. 已迁移过（留痕键存在）→ 第二次 no-op（不读旧配置、不写配置）；
  6. 读旧配置抛异常 → 只告警、不中断启动；
  7. update_config 返回 False → 返回原配置、不写留痕（下次重载重试）。

组2 逐键规则：
  8. cookie 只在 CSX cookies 与 _cookies 均为空时填；
  9. 代理凭据只在 CSX 对应键为空时填；
  10. upload_engine 旧值非 p115oss/oss2 时跳过；
  11. enabled 不被改动；旧配置读后原样保留。

组3 留痕与日志：
  12. 留痕键 p115diskx_config_migration，含 from_plugin_id、时间、迁了哪些键；
  13. 日志不含 Cookie 值；
  14. 真实 store 声明了该键（is_persistent_key 为真，_load/_save 走
      migration 仓储）——1.12.14 式事故必须在这里就变成测试失败。
"""

from __future__ import annotations

import importlib.util
import os
import sys
import types
import unittest
from pathlib import Path
from threading import RLock
from unittest.mock import MagicMock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from plugin_env import install_app_mocks, load_module  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent
PLUGIN_DIR = REPO_ROOT / "plugins.v3" / "cloudsubscribex"
MIGRATION_PATH = PLUGIN_DIR / "core" / "p115diskx_migration.py"
STORAGE_PATH = PLUGIN_DIR / "core" / "storage.py"

install_app_mocks("cloudsubscribex", "cloudsubscribex.core")
logger_ref = sys.modules["app.log"].logger

migration_module = load_module(
    "cloudsubscribex.core.p115diskx_migration",
    str(MIGRATION_PATH),
)
P115DiskXMigrator = migration_module.P115DiskXMigrator


def _load_storage_module():
    """隔离加载真实的 core/storage.py（v3），database 层用桩顶替。

    包名用 csx46store，与其他测试的隔离包名不冲突；``app.log`` 走
    plugin_env 已装的 mock。
    """
    root = types.ModuleType("csx46store")
    root.__path__ = []
    sys.modules["csx46store"] = root
    core_pkg = types.ModuleType("csx46store.core")
    core_pkg.__path__ = []
    sys.modules["csx46store.core"] = core_pkg

    database_stub = types.ModuleType("csx46store.core.database")

    class CloudSubscribeDatabaseManager:  # noqa: D101 - 桩
        def __init__(self, *args, **kwargs):
            pass

    class CloudSubscribeRepositories:  # noqa: D101 - 桩
        def __init__(self, *args, **kwargs):
            pass

    database_stub.CloudSubscribeDatabaseManager = CloudSubscribeDatabaseManager
    database_stub.CloudSubscribeRepositories = CloudSubscribeRepositories
    sys.modules["csx46store.core.database"] = database_stub

    spec = importlib.util.spec_from_file_location(
        "csx46store.core.storage", str(STORAGE_PATH)
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules["csx46store.core.storage"] = module
    spec.loader.exec_module(module)
    return module


STORAGE_MOD = _load_storage_module()

#: P115DiskX 默认配置（plugins.v3/p115diskx/__init__.py get_form 默认）。
LEGACY_DEFAULTS = {
    "cookie": "",
    "timeout_enabled": True,
    "timeout_default_connect": 30,
    "timeout_default_pool": 15,
    "timeout_default_read": 60,
    "timeout_default_write": 60,
    "timeout_slow_connect": 30,
    "timeout_slow_pool": 15,
    "timeout_slow_read": 300,
    "timeout_slow_write": 300,
    "upload_proxy": "http://mihomo:7890",
    "upload_proxy_username": "",
    "upload_proxy_password": "",
    "upload_concurrency": 2,
    "upload_part_size_mb": 64,
    "upload_engine": "p115oss",
}

COOKIE_VALUE = "UID=12345; CID=abcdef; SEID=xyz789"


class _FakeOwner:
    """按 SDK 契约实现的宿主桩：只记录调用，不碰真实库。

    ``save_data`` 按真实 ``CloudSubscribeDataStore`` 的白名单校验
    （见 ``core/storage.py`` 的键清单）：未声明的键抛 ValueError——
    1.12.14 式事故必须在这里就变成测试失败，而不是线上回滚。
    """

    plugin_version = "3.5.1"

    # 与真实 store 的 handles() 保持一致的镜像；组3 的测试负责校验真实 store。
    _DECLARED_KEYS = {
        "pending_offline_strm",
        "checkin_schedule_state",
        "legacy_id_migration",
        "p115diskx_config_migration",
        "account_info_cache",
    }
    _DECLARED_SUFFIXES = ("_checkin_history", "_sub_points_history", "_auth_session")

    @classmethod
    def _handles_key(cls, key) -> bool:
        text = str(key or "")
        return text in cls._DECLARED_KEYS or text.endswith(cls._DECLARED_SUFFIXES)

    def __init__(self, legacy_config=None, legacy_config_error=None,
                 update_config_result=None):
        self.legacy_config = legacy_config
        self.legacy_config_error = legacy_config_error
        self.update_config_result = update_config_result
        self.config = None
        self.saved = {}
        self.calls = []

    # ---- SDK 端口 ----
    def get_data(self, key=None, plugin_id=None):
        self.calls.append(("get_data", key, plugin_id))
        if key is not None:
            return self.saved.get(key)
        return None

    def save_data(self, key, value, plugin_id=None):
        self.calls.append(("save_data", key, plugin_id))
        if not self._handles_key(key):
            raise ValueError(f"未声明的数据键不能持久化：{key}")
        self.saved[key] = value

    def get_config(self, plugin_id=None):
        self.calls.append(("get_config", plugin_id))
        if self.legacy_config_error is not None:
            raise self.legacy_config_error
        if plugin_id == "P115DiskX":
            return self.legacy_config
        return self.config

    def update_config(self, config, plugin_id=None):
        self.calls.append(("update_config", dict(config), plugin_id))
        if self.update_config_result is False:
            return False
        self.config = dict(config)
        return True


class TestP115DiskXMigration(unittest.TestCase):
    """组1+组2：触发条件与逐键规则。"""

    def setUp(self):
        logger_ref.reset_mock()
        self._cookie = COOKIE_VALUE

    def _owner(self, **kwargs):
        return _FakeOwner(**kwargs)

    def _legacy(self, **overrides):
        config = dict(LEGACY_DEFAULTS)
        config.update(overrides)
        return config

    def _log_text(self):
        """本次迁移期间 logger 所有调用的文本拼接（断言 Cookie 不外泄用）。"""
        parts = []
        for method in ("info", "warning", "error", "debug"):
            mock = getattr(logger_ref, method, None)
            for call in getattr(mock, "call_args_list", []):
                parts.append(str(call))
        return "\n".join(parts)

    # ---- 组1 触发条件 ----

    def test_migrates_full_mapping(self):
        owner = self._owner(legacy_config=self._legacy(
            cookie=self._cookie,
            upload_proxy="http://10.0.0.5:8080",
            upload_proxy_username="proxy-user",
            upload_proxy_password="proxy-pass",
            upload_concurrency=4,
            upload_part_size_mb=128,
            upload_engine="oss2",
            timeout_default_read=90,
        ))
        result = P115DiskXMigrator(owner).migrate({})
        self.assertEqual(result["cookies"], self._cookie)
        self.assertEqual(result["cross_transfer_upload_proxy"], "http://10.0.0.5:8080")
        self.assertEqual(result["cross_transfer_upload_proxy_username"], "proxy-user")
        self.assertEqual(result["cross_transfer_upload_proxy_password"], "proxy-pass")
        self.assertEqual(result["cross_transfer_upload_concurrency"], 4)
        self.assertEqual(result["cross_transfer_upload_partsize_mb"], 128)
        self.assertEqual(result["upload_engine"], "oss2")
        self.assertEqual(result["timeout_default_read"], 90)
        self.assertEqual(result["timeout_default_connect"], 30)
        self.assertEqual(result["timeout_slow_read"], 300)
        # 一次 update_config 写回全量 dict。
        update_calls = [c for c in owner.calls if c[0] == "update_config"]
        self.assertEqual(len(update_calls), 1)
        self.assertEqual(update_calls[0][1], result)
        # 留痕：from_plugin_id、时间、迁了哪些键。
        marker = owner.saved.get("p115diskx_config_migration")
        self.assertIsNotNone(marker)
        self.assertEqual(marker["from_plugin_id"], "P115DiskX")
        self.assertIn("migrated_at", marker)
        self.assertIn("cookies", marker["migrated_keys"])
        self.assertIn("cross_transfer_upload_proxy", marker["migrated_keys"])
        self.assertIn("upload_engine", marker["migrated_keys"])

    def test_existing_csx_values_are_not_overwritten(self):
        owner = self._owner(legacy_config=self._legacy(
            cookie=self._cookie,
            upload_concurrency=4,
            upload_part_size_mb=128,
            upload_engine="oss2",
            timeout_default_read=90,
        ))
        existing = {
            "cookies": "UID=9; CID=old; SEID=old",
            "cross_transfer_upload_concurrency": 8,
            "cross_transfer_upload_partsize_mb": 32,
            "upload_engine": "auto",
            "timeout_default_read": 45,
        }
        result = P115DiskXMigrator(owner).migrate(dict(existing))
        self.assertEqual(result["cookies"], existing["cookies"])
        self.assertEqual(result["cross_transfer_upload_concurrency"], 8)
        self.assertEqual(result["cross_transfer_upload_partsize_mb"], 32)
        self.assertEqual(result["upload_engine"], "auto")
        self.assertEqual(result["timeout_default_read"], 45)
        marker = owner.saved.get("p115diskx_config_migration")
        self.assertIsNotNone(marker)
        self.assertNotIn("cookies", marker["migrated_keys"])
        self.assertNotIn("upload_engine", marker["migrated_keys"])

    def test_default_proxy_is_not_migrated(self):
        owner = self._owner(legacy_config=self._legacy(
            upload_proxy="http://mihomo:7890",
        ))
        result = P115DiskXMigrator(owner).migrate({})
        self.assertNotIn("cross_transfer_upload_proxy", result)
        marker = owner.saved.get("p115diskx_config_migration")
        self.assertIsNotNone(marker)
        self.assertNotIn("cross_transfer_upload_proxy", marker["migrated_keys"])

    def test_no_legacy_config_skips_silently(self):
        owner = self._owner(legacy_config=None)
        result = P115DiskXMigrator(owner).migrate({"enabled": True})
        self.assertEqual(result, {"enabled": True})
        self.assertNotIn("p115diskx_config_migration", owner.saved)
        self.assertFalse([c for c in owner.calls if c[0] == "update_config"])

    def test_second_run_is_noop(self):
        owner = self._owner(legacy_config=self._legacy(cookie=self._cookie))
        first = P115DiskXMigrator(owner).migrate({})
        self.assertEqual(first["cookies"], self._cookie)
        calls_after_first = len(owner.calls)
        second = P115DiskXMigrator(owner).migrate(dict(first))
        self.assertEqual(second, first)
        # 第二次不读旧配置、不写配置。
        self.assertEqual(
            [c for c in owner.calls[calls_after_first:] if c[0] == "get_config"],
            [],
        )
        self.assertEqual(
            [c for c in owner.calls[calls_after_first:] if c[0] == "update_config"],
            [],
        )

    def test_legacy_config_error_does_not_block(self):
        owner = self._owner(legacy_config_error=RuntimeError("宿主接口炸了"))
        result = P115DiskXMigrator(owner).migrate({"enabled": True})
        self.assertEqual(result, {"enabled": True})
        self.assertNotIn("p115diskx_config_migration", owner.saved)

    def test_update_config_failure_returns_original_and_no_marker(self):
        owner = self._owner(
            legacy_config=self._legacy(cookie=self._cookie),
            update_config_result=False,
        )
        original = {"enabled": True}
        result = P115DiskXMigrator(owner).migrate(dict(original))
        self.assertEqual(result, original)
        self.assertNotIn("p115diskx_config_migration", owner.saved)

    # ---- 组2 逐键规则 ----

    def test_cookie_only_when_both_csx_cookie_keys_empty(self):
        # CSX cookies 已有值 → 不填。
        owner = self._owner(legacy_config=self._legacy(cookie=self._cookie))
        result = P115DiskXMigrator(owner).migrate({"cookies": "UID=9; CID=x; SEID=y"})
        self.assertEqual(result["cookies"], "UID=9; CID=x; SEID=y")
        # CSX _cookies 已有值（cookies 为空）→ 也不填。
        owner = self._owner(legacy_config=self._legacy(cookie=self._cookie))
        result = P115DiskXMigrator(owner).migrate({"_cookies": "UID=9; CID=x; SEID=y"})
        self.assertNotIn("cookies", result)
        # 两者都空 → 填。
        owner = self._owner(legacy_config=self._legacy(cookie=self._cookie))
        result = P115DiskXMigrator(owner).migrate({"cookies": "", "_cookies": ""})
        self.assertEqual(result["cookies"], self._cookie)

    def test_proxy_credentials_only_when_csx_empty(self):
        owner = self._owner(legacy_config=self._legacy(
            upload_proxy_username="proxy-user",
            upload_proxy_password="proxy-pass",
        ))
        result = P115DiskXMigrator(owner).migrate({
            "cross_transfer_upload_proxy_username": "existing",
            "cross_transfer_upload_proxy_password": "",
        })
        self.assertEqual(result["cross_transfer_upload_proxy_username"], "existing")
        self.assertEqual(result["cross_transfer_upload_proxy_password"], "proxy-pass")

    def test_unknown_upload_engine_is_skipped(self):
        owner = self._owner(legacy_config=self._legacy(upload_engine="weird"))
        result = P115DiskXMigrator(owner).migrate({})
        self.assertNotIn("upload_engine", result)
        owner = self._owner(legacy_config=self._legacy(upload_engine="p115oss"))
        result = P115DiskXMigrator(owner).migrate({})
        self.assertEqual(result["upload_engine"], "p115oss")

    def test_enabled_is_not_touched_and_legacy_config_preserved(self):
        legacy = self._legacy(cookie=self._cookie)
        legacy["enabled"] = True
        snapshot = dict(legacy)
        owner = self._owner(legacy_config=legacy)
        result = P115DiskXMigrator(owner).migrate({"enabled": True})
        # CSX 的 enabled 原样保留；旧配置的 enabled 不搬过来。
        self.assertIs(result["enabled"], True)
        self.assertEqual(owner.legacy_config, snapshot)

    def test_cookie_never_appears_in_logs(self):
        owner = self._owner(legacy_config=self._legacy(cookie=self._cookie))
        P115DiskXMigrator(owner).migrate({})
        log_text = self._log_text()
        self.assertNotIn(self._cookie, log_text)
        self.assertNotIn("UID=12345", log_text)


class TestP115DiskXMigrationStoreKey(unittest.TestCase):
    """组3：真实 store 声明了留痕键（防 1.12.14 式事故）。"""

    def test_store_declares_marker_key(self):
        store_cls = STORAGE_MOD.CloudSubscribeDataStore
        self.assertEqual(
            store_cls.P115DISKX_MIGRATION_KEY, "p115diskx_config_migration"
        )
        self.assertTrue(
            store_cls.is_persistent_key("p115diskx_config_migration")
        )
        self.assertTrue(store_cls.handles("p115diskx_config_migration"))

    def test_store_load_save_route_to_migration_namespace(self):
        store_cls = STORAGE_MOD.CloudSubscribeDataStore
        store = object.__new__(store_cls)
        store._lock = RLock()
        runtime = MagicMock()
        runtime.load.return_value = {"from_plugin_id": "P115DiskX"}
        store.repositories = types.SimpleNamespace(runtime=runtime)
        loaded = store._load_database("p115diskx_config_migration")
        self.assertEqual(loaded, {"from_plugin_id": "P115DiskX"})
        runtime.load.assert_called_once_with(
            "migration", "p115diskx_config_migration"
        )
        store._save_database(
            "p115diskx_config_migration", {"from_plugin_id": "P115DiskX"}
        )
        runtime.save.assert_called_once_with(
            "migration", "p115diskx_config_migration",
            {"from_plugin_id": "P115DiskX"},
        )


if __name__ == "__main__":
    unittest.main()
