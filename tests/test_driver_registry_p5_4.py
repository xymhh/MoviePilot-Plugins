"""P5-4 定向验证：DriverRegistry 显式注册 + 默认值收集 + 小助手搬家。

- 注册表：import 真实 drive 包（``__init__`` 显式 import 7 家 definition
  模块）后 7 家定义齐全、有序；``drive/scanner.py`` 转接与 domain 注册表
  是同一对象；``discover()`` 已删除（目录扫描不再是注册来源）。
- 默认值：``collect_definitions_defaults()`` 含驱动字段键——注册缺失时
  ``core/config.py`` 的 try/except 会把缺失吞成“默认值缺失”，故此处断言
  存在，搬坏了立刻红而不是静默（Copaw 2026-12-08 08:10 补充）。
- 非空断言负向对照：注册表清空后 ``ensure_registered()`` 必须报
  AssertionError（用完恢复，不污染其它用例）。
- 小助手：``utils.format_helpers`` 与 ``drive.common`` 转发同一对象；
  ``format_size`` / ``positive_int`` / ``safe_int`` 行为与搬家前一致。
"""

import importlib.util
import os
import sys
import unittest

from plugin_env import ensure_package, install_app_mocks, load_module

current_dir = os.path.dirname(os.path.abspath(__file__))
project_root = os.path.dirname(current_dir)
plugins_v2_path = os.path.join(project_root, "plugins.v3")
if plugins_v2_path not in sys.path:
    sys.path.insert(0, plugins_v2_path)

install_app_mocks(
    "app.db", "app.db.site_oper", "app.db.subscribe_oper",
    "app.helper", "app.helper.mediaserver",
    "app.core.cache", "app.core.config", "app.core.context",
    "app.core.metainfo", "app.utils", "app.utils.string", "app.utils.path",
    "app.schemas",
)
sys.modules["app.db"].SessionFactory = lambda: None
sys.modules["app.db.site_oper"].SiteOper = type("SiteOper", (), {})
sys.modules["app.db.subscribe_oper"].SubscribeOper = type("SubscribeOper", (), {})

ensure_package("cloudsubscribex")
ensure_package("cloudsubscribex.domain")


def _load_package_init(module_name: str, relative_path: str):
    """真实加载一个包的 __init__.py（plugin_env.load_module 不给包设 __path__）。"""
    path = os.path.join(project_root, relative_path)
    spec = importlib.util.spec_from_file_location(
        module_name, path,
        submodule_search_locations=[os.path.dirname(path)],
    )
    pkg = importlib.util.module_from_spec(spec)
    pkg.__package__ = module_name
    sys.modules[module_name] = pkg
    spec.loader.exec_module(pkg)
    return pkg


# 真实 drive 包：__init__ 显式 import 7 家 definition 模块完成注册。
_load_package_init(
    "cloudsubscribex.drive", "plugins.v3/cloudsubscribex/drive/__init__.py"
)

from cloudsubscribex.domain.driver_registry import (  # noqa: E402
    DriverRegistry,
    get_driver_definitions,
)

scanner_module = load_module(
    "cloudsubscribex.drive.scanner",
    "plugins.v3/cloudsubscribex/drive/scanner.py",
)
format_helpers = load_module(
    "cloudsubscribex.utils.format_helpers",
    "plugins.v3/cloudsubscribex/utils/format_helpers.py",
)
common_module = load_module(
    "cloudsubscribex.drive.common",
    "plugins.v3/cloudsubscribex/drive/common.py",
)
load_module(
    "cloudsubscribex.notify.templates",
    "plugins.v3/cloudsubscribex/notify/templates.py",
)
load_module(
    "cloudsubscribex.core.media",
    "plugins.v3/cloudsubscribex/core/media.py",
)
config_module = load_module(
    "cloudsubscribex.core.config",
    "plugins.v3/cloudsubscribex/core/config.py",
)

EXPECTED_DRIVER_IDS = ["115", "123", "quark", "guangya", "tianyi", "yun139", "alipan"]


class DriverRegistryTest(unittest.TestCase):
    def test_seven_definitions_registered_in_order(self):
        definitions = get_driver_definitions()
        self.assertEqual([d.id for d in definitions], EXPECTED_DRIVER_IDS)
        self.assertEqual(
            [d.order for d in definitions], [10, 20, 30, 40, 50, 55, 60]
        )

    def test_scanner_shim_is_same_registry(self):
        self.assertIs(scanner_module.DriverRegistry, DriverRegistry)
        self.assertIs(scanner_module.get_driver_definitions, get_driver_definitions)
        self.assertEqual(
            [d.id for d in scanner_module.get_driver_definitions()],
            EXPECTED_DRIVER_IDS,
        )

    def test_discover_is_gone(self):
        # P5-4“诚实点”：目录扫描已删除，注册表只认显式注册。
        self.assertFalse(hasattr(DriverRegistry, "discover"))

    def test_driver_schemas_cover_all_drivers(self):
        schemas = DriverRegistry.get_driver_schemas()
        self.assertEqual([s["id"] for s in schemas], EXPECTED_DRIVER_IDS)
        for schema in schemas:
            self.assertIn("subtab", schema)
            self.assertIn("groups", schema)
            self.assertTrue(schema["groups"])

    def test_collect_definitions_defaults_has_driver_keys(self):
        # 注册缺失时这些键会静默缺失（collect 的 try/except 只记 debug），
        # 故断言存在：搬坏了立刻红。
        defaults = config_module.UIConfig.collect_definitions_defaults()
        for key in (
            "quark_cookie",
            "alipan_access_token",
            "alipan_refresh_token",
            "cookies",
            "p123_token",
            "tianyi_cookie",
            "yun139_authorization",
            "guangya_access_token",
        ):
            self.assertIn(key, defaults, f"驱动字段 {key} 缺失于默认配置")
        self.assertEqual(defaults["upload_engine"], "auto")
        self.assertEqual(defaults["cross_transfer_backpressure_threshold"], 2)
        full = config_module.UIConfig.get_default_config()
        self.assertIn("quark_cookie", full)

    def test_ensure_registered_fails_when_empty(self):
        saved = dict(DriverRegistry._definitions)
        try:
            DriverRegistry._definitions.clear()
            self.assertEqual(get_driver_definitions(), [])
            with self.assertRaises(AssertionError):
                DriverRegistry.ensure_registered()
        finally:
            DriverRegistry._definitions.update(saved)
        # 恢复后断言恢复通过。
        DriverRegistry.ensure_registered()


class FormatHelpersTest(unittest.TestCase):
    def test_common_forwards_same_objects(self):
        self.assertIs(common_module.format_size, format_helpers.format_size)
        self.assertIs(common_module.positive_int, format_helpers.positive_int)
        self.assertIs(common_module.safe_int, format_helpers.safe_int)

    def test_format_size(self):
        self.assertEqual(format_helpers.format_size(1500), "1.5 KB")
        self.assertEqual(format_helpers.format_size(5 * 1024 ** 3), "5.0 GB")
        self.assertEqual(format_helpers.format_size(500), "500 B")
        self.assertEqual(format_helpers.format_size(0, default="未知"), "未知")
        self.assertEqual(format_helpers.format_size("2048"), "2.0 KB")

    def test_positive_int_and_safe_int(self):
        self.assertEqual(format_helpers.positive_int("3"), 3)
        self.assertIsNone(format_helpers.positive_int(0))
        self.assertIsNone(format_helpers.positive_int(-2))
        self.assertIsNone(format_helpers.positive_int("x"))
        self.assertEqual(format_helpers.safe_int("x"), 0)
        self.assertEqual(format_helpers.safe_int(None), 0)


if __name__ == "__main__":
    unittest.main()
