"""Gopeed 路径翻译接线：service_init 分别注入 MP 侧与 Gopeed 侧目录，
gopeed_download_path 默认值改为 /app/Downloads。

2026-12-09 Copaw 评审：Gopeed 与 MP 共用一个宿主下载目录，只是容器里
名字不同（Gopeed /app/Downloads，MP /downloads）；插件不该拿一个路径
两边用。翻译只放在 downloader/gopeed/service.py 的 _run_task 边界，
接线在 service_init：download_dir ← cross_transfer_download_path
（MP 侧），gopeed_download_dir ← gopeed_download_path（Gopeed 侧）。

纯源码 AST 断言，不加载插件包，避免 _load_plugin_module 的
sys.modules 桩干扰其它测试文件。
"""
from __future__ import annotations

import ast
import os
import unittest


REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PLUGIN_DIR = os.path.join(REPO_ROOT, "plugins.v3", "cloudsubscribex")
SERVICE_INIT_PATH = os.path.join(PLUGIN_DIR, "bootstrap", "service_init.py")
SETTINGS_PATH = os.path.join(PLUGIN_DIR, "bootstrap", "settings.py")
CONFIG_PATH = os.path.join(PLUGIN_DIR, "core", "config.py")


def _parse(path):
    with open(path, encoding="utf-8") as fh:
        return ast.parse(fh.read())


def _dict_value_for_key(tree, key):
    """在 AST 里找字典字面量里指定键的值（第一个匹配）。"""
    for node in ast.walk(tree):
        if isinstance(node, ast.Dict):
            for k, v in zip(node.keys, node.values):
                if isinstance(k, ast.Constant) and k.value == key:
                    return ast.literal_eval(v)
    return None


class GopeedPathWiringTests(unittest.TestCase):
    def test_settings_default_is_gopeed_side_path(self):
        """gopeed_download_path 默认值是 Gopeed 侧路径 /app/Downloads。"""
        tree = _parse(SETTINGS_PATH)
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef) and node.name == "PluginSettings":
                for stmt in node.body:
                    if (
                        isinstance(stmt, ast.AnnAssign)
                        and isinstance(stmt.target, ast.Name)
                        and stmt.target.id == "gopeed_download_path"
                    ):
                        self.assertEqual(
                            ast.literal_eval(stmt.value), "/app/Downloads"
                        )
                        break
                else:
                    self.fail("PluginSettings 里找不到 gopeed_download_path")
                break
        else:
            self.fail("找不到 PluginSettings")
        # core/config.py 的默认值也要一致（生成器 --check 另行兜底）。
        config_tree = _parse(CONFIG_PATH)
        for node in ast.walk(config_tree):
            if (
                isinstance(node, ast.FunctionDef)
                and node.name == "get_default_config"
            ):
                self.assertEqual(
                    _dict_value_for_key(node, "gopeed_download_path"),
                    "/app/Downloads",
                )
                break
        else:
            self.fail("core/config.py 里找不到 get_default_config")

    def test_service_init_injects_mp_and_gopeed_dirs_separately(self):
        """service_init 把 MP 侧与 Gopeed 侧目录分别注入服务构造。"""
        tree = _parse(SERVICE_INIT_PATH)
        calls = [
            node
            for node in ast.walk(tree)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "GopeedDownloadService"
        ]
        self.assertEqual(len(calls), 1)
        keywords = {kw.arg: ast.unparse(kw.value) for kw in calls[0].keywords}
        self.assertIn(
            "_cross_transfer_download_path", keywords["download_dir"]
        )
        self.assertNotIn("_gopeed_download_path", keywords["download_dir"])
        self.assertIn(
            "resolve_gopeed_download_dir", keywords["gopeed_download_dir"]
        )
        # 存量配置自愈：解析器读 Gopeed 实际 downloadDir；已是新值不请求。
        self.assertIn(
            "_gopeed_download_path", keywords["gopeed_download_dir"]
        )
        self.assertIn("gopeed_client", keywords["gopeed_download_dir"])
