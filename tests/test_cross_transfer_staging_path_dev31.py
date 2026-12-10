"""dev.31：网盘转存路径/媒体库目录键必须进配置白名单（否则跨盘暂存回退 /）。"""

import ast
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__))))

from test_downloader_plugin_1_9_86 import _load_plugin_module

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG_PATH = os.path.join(
    REPO_ROOT, "plugins.v3", "cloudsubscribex", "core", "config.py"
)


def _suffixes() -> tuple:
    tree = ast.parse(open(CONFIG_PATH, encoding="utf-8").read())
    for node in ast.walk(tree):
        if isinstance(node, ast.AnnAssign):
            target = node.target
            if isinstance(target, ast.Name) and target.id == "PLUGIN_CONFIG_KEY_SUFFIXES":
                return tuple(
                    elt.value for elt in node.value.elts
                    if isinstance(elt, ast.Constant)
                )
    raise AssertionError("PLUGIN_CONFIG_KEY_SUFFIXES 未找到")


class TransferPathWhitelistDev31(unittest.TestCase):
    def test_suffix_declares_path_keys(self):
        suffixes = _suffixes()
        self.assertIn("_transfer_path", suffixes)
        self.assertIn("_media_path", suffixes)

    def test_is_plugin_config_key_accepts_driver_paths(self):
        module = _load_plugin_module()
        for key in (
            "quark_transfer_path",
            "quark_media_path",
            "p115_transfer_path",
            "p115_media_path",
            "alipan_transfer_path",
            "yun139_media_path",
        ):
            self.assertTrue(
                module.is_plugin_config_key(key), f"白名单漏键：{key}"
            )

    def test_unrelated_key_still_rejected(self):
        module = _load_plugin_module()
        self.assertFalse(module.is_plugin_config_key("__not_a_real_config_key__"))
