"""UI 方案 A 第 6 步：提供方注册表与账户验证日志回归。

只加载真实 domain/driver_registry.py 与 core/drive_manager.py（其余依赖
沿用 plugin_env 桩），用假 definition 验证注册/查找链；并静态锁定
“注册表缺失时按注册表补建，不硬编码 115”与失败日志口径。
"""

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tests"))

from plugin_env import register_mock  # noqa: E402
for _name in ("app.core.cache", "app.utils.string", "app.chain"):
    try:
        register_mock(_name)
    except Exception:
        pass

from test_downloader_plugin_1_9_86 import _load_plugin_module  # noqa: E402

_load_plugin_module()

from cloudsubscribex.domain.driver_registry import DriverRegistry  # noqa: E402
from cloudsubscribex.core.drive_manager import CloudDriveManager  # noqa: E402


class _FakeProvider:
    key = "fake-step6"


class _FakeDefinition:
    id = "fake-step6"

    @classmethod
    def create_client(cls, config, context=None):
        return object()

    @classmethod
    def create_provider(cls, client, config, context=None):
        return _FakeProvider()


class TestProviderRegistration(unittest.TestCase):
    def test_registry_lookup_uses_registered_definition(self):
        DriverRegistry.register(_FakeDefinition)
        plugin = type("FakePlugin", (), {})()
        plugin.__dict__["_cloud_drive_key"] = "fake-step6"
        manager = CloudDriveManager(plugin)
        self.assertTrue(manager.register_provider("fake-step6"))
        self.assertIsInstance(manager.registry.get("fake-step6"), _FakeProvider)

    def test_real_115_definition_registers_by_id(self):
        import cloudsubscribex.drive.p115.definition  # noqa: F401

        ids = [item.id for item in DriverRegistry.get_definitions()]
        self.assertIn("115", ids)


class TestAccountVerifyLogs(unittest.TestCase):
    def test_missing_provider_rebuilds_from_registry_not_hardcoded(self):
        source = open(os.path.join(
            ROOT, "plugins.v3", "cloudsubscribex", "core", "api", "account.py"
        ), encoding="utf-8").read()
        self.assertIn('getattr(manager, "register_provider", None)', source)
        self.assertNotIn("register_provider('115')", source)
        self.assertNotIn('register_provider("115")', source)

    def test_failure_log_is_visible(self):
        source = open(os.path.join(
            ROOT, "plugins.v3", "cloudsubscribex", "core", "api", "account.py"
        ), encoding="utf-8").read()
        self.assertIn('f"{provider_key} 账户验证失败：{error}"', source)

    def test_credential_save_keeps_other_unsaved_changes_dirty(self):
        config_source = open(os.path.join(
            ROOT, "frontend", "cloudsubscribex", "src",
            "components", "Config.vue"
        ), encoding="utf-8").read()
        self.assertIn("markCredentialsSaved", config_source)
        self.assertIn("savedSnapshot.value = JSON.stringify(saved)", config_source)
        self.assertNotIn('@credentials-saved="takeSnapshot"', config_source)
        page_source = open(os.path.join(
            ROOT, "frontend", "cloudsubscribex", "src",
            "components", "config", "DownloadTransferPage.vue"
        ), encoding="utf-8").read()
        self.assertIn('emit("credentials-saved", Object.keys(updates))', page_source)

    def test_definitions_registered_before_manager_init(self):
        source = open(os.path.join(
            ROOT, "plugins.v3", "cloudsubscribex", "__init__.py"
        ), encoding="utf-8").read()
        self.assertLess(
            source.index("_ensure_driver_definitions()"),
            source.index("self._drive_manager.initialize()"),
        )


if __name__ == "__main__":
    unittest.main()
