"""P4：PluginSettings 覆盖率与 from_config 行为。

校验 bootstrap/settings.py 与 core/config.py 的白名单/默认值一致：
字段覆盖全部白名单键（除去下划线内部键、normalize 删掉的历史键、
读本地 dict 的键）；from_config({}) 与 get_default_config() 逐字段一致
（动态年/月同批调用，同一时刻）；用户值优先、未知键丢弃、present
记录 normalize 后在场的键；实例之间不共享可变默认值。
"""
from __future__ import annotations

import ast
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__))))

from test_downloader_plugin_1_9_86 import _load_plugin_module

_load_plugin_module()

from cloudsubscribex.bootstrap.settings import PluginSettings
from cloudsubscribex.core.config import PLUGIN_CONFIG_KEYS, UIConfig


def get_default_config():
    return UIConfig.get_default_config()


REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PLUGIN_DIR = os.path.join(REPO_ROOT, "plugins.v3", "cloudsubscribex")


def _source_default_keys() -> set:
    """源码 AST 提取 get_default_config() 的顶层键 + DEFAULT_TEMPLATES 的键。

    不直接用运行时的 PLUGIN_CONFIG_KEYS：测试环境的 notify.templates 是
    mock，**DEFAULT_TEMPLATES 展开后丢掉 3 个模板键（线上真实模块有）。
    """
    keys = set()
    tree = ast.parse(open(os.path.join(PLUGIN_DIR, "core", "config.py"), encoding="utf-8").read())
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == "get_default_config":
            for stmt in node.body:
                target = getattr(stmt, "target", None)
                if isinstance(target, ast.Name) and target.id == "config" and isinstance(stmt.value, ast.Dict):
                    for key_node in stmt.value.keys:
                        if isinstance(key_node, ast.Constant):
                            keys.add(key_node.value)
    tree = ast.parse(open(os.path.join(PLUGIN_DIR, "notify", "templates.py"), encoding="utf-8").read())
    for node in ast.walk(tree):
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for target in targets:
                if isinstance(target, ast.Name) and target.id == "DEFAULT_TEMPLATES" and isinstance(node.value, ast.Dict):
                    for key_node in node.value.keys:
                        if isinstance(key_node, ast.Constant):
                            keys.add(key_node.value)
    return keys

#: Settings 不收的键：下划线内部键、normalize 删掉的历史键、读本地 dict 的键。
EXCLUDED_KEYS = {
    "block_platform_downloads", "takeover_platform_downloads",
    "unblock_start_time", "unblock_end_time", "quality_prefer_enabled",
    "organize_source_path", "organize_after_transfer", "cs_lite_mode",
    "notify_template_organize",
    "channel", "keywords", "scan_limit", "host", "cookie", "cookies",
    "apikey", "timeout_default", "timeout_slow", "upload_proxy",
    "pansou_cloud_types",
}


class TestPluginSettingsCoverage(unittest.TestCase):
    def test_fields_cover_whitelist(self):
        fields = {f.name for f in PluginSettings.__dataclass_fields__.values()}
        fields.discard("present")
        expected = {
            k for k in (_source_default_keys() | set(PLUGIN_CONFIG_KEYS))
            if not k.startswith("_") and k not in EXCLUDED_KEYS
        }
        self.assertEqual(fields, expected)

    def test_from_config_empty_matches_defaults(self):
        defaults = get_default_config()
        settings = PluginSettings.from_config({})
        for key, value in defaults.items():
            if key.startswith("_") or key in EXCLUDED_KEYS:
                continue
            self.assertEqual(
                getattr(settings, key), value,
                f"from_config({{}}) 的 {key} 与 get_default_config 不一致",
            )

    def test_from_config_extra_defaults(self):
        settings = PluginSettings.from_config({})
        self.assertEqual(settings.checkin_cron, "10 8 * * *")
        self.assertEqual(settings.hdhive_query_mode, "web")
        self.assertEqual(settings.hdhive_token_expires_at, 0)
        self.assertEqual(settings.alipan_access_token, "")
        self.assertEqual(settings.alipan_request_timeout, 30)
        self.assertEqual(settings.yun139_request_timeout, 60)
        self.assertEqual(settings.upload_429_backoff_base_delay, 5.0)
        self.assertEqual(settings.upload_429_backoff_factor, 2.0)
        self.assertEqual(settings.upload_429_backoff_max_delay, 60.0)
        self.assertEqual(settings.upload_rate_limit, 0)
        self.assertIsNone(settings.auto_subscribe_media_type)

    def test_from_config_user_values_win_and_unknown_dropped(self):
        settings = PluginSettings.from_config({
            "notify": False,
            "cron": "0 0 * * *",
            "cs_lite_mode": True,  # normalize 删掉的历史键
            "__not_a_real_config_key__": "evil",
        })
        self.assertFalse(settings.notify)
        self.assertEqual(settings.cron, "0 0 * * *")
        self.assertIn("notify", settings.present)
        self.assertIn("cron", settings.present)
        self.assertNotIn("cs_lite_mode", settings.present)
        self.assertNotIn("__not_a_real_config_key__", settings.present)
        # 声明默认值不受用户缺键影响
        self.assertTrue(PluginSettings.from_config({}).notify)

    def test_to_dict_round_trip(self):
        settings = PluginSettings.from_config({"notify": False})
        d = settings.to_dict()
        self.assertFalse(d["notify"])
        self.assertEqual(d["cron"], get_default_config()["cron"])
        self.assertNotIn("present", d)

    def test_no_shared_mutable_defaults(self):
        a = PluginSettings.from_config({})
        b = PluginSettings.from_config({})
        a.search_source_order.append("__mutated__")
        self.assertNotIn("__mutated__", b.search_source_order)
        c = PluginSettings()
        c.search_source_order.append("__mutated__")
        self.assertNotIn("__mutated__", PluginSettings().search_source_order)


if __name__ == "__main__":
    unittest.main()
