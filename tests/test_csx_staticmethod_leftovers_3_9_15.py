"""3.9.15-dev.13：两处 P5 遗留的错位 @staticmethod（与第 7 步同族）。

根因：P5-4 搬移时留下的孤儿装饰器，被空行隔开仍挂在下一个 def 上。

1. ``drive/p115/client.py`` 的 ``P115ClientManager.get_cache_stats`` 头上
   叠了 3 个 @staticmethod，但方法收 self 且读 self 的缓存锁/缓存。
   经实例调用时 self 没传进去，报
   ``get_cache_stats() missing 1 required positional argument: 'self'``。
   总览聚合 ``platform_overview._cache_stats`` 每调必崩，
   ``GET /overview`` 500，前端只显示“未知错误”（主日志有完整堆栈，
   factory.py “API 请求发生未捕获异常”）。
2. ``subscribe/engine/service.py`` 的 ``SyncHandler._resource_log_reference``
   头上 1 个 @staticmethod，但方法收 (self, share_url) 且用
   self 的方法。经实例调用时 share_url 没传进去，报
   ``_resource_log_reference() missing 1 required positional argument:
   'share_url'``。Howard 2026-12-09 00:52 手动添加电影资源
   “丢失的圣诞礼物”同步时就崩在这里，转存 0 个文件。

修法：删装饰器（两方法本就是实例方法）。本文件钉住两点：
静态不断言两个方法带 @staticmethod；运行时经实例调用不断言
TypeError。只加载真实模块文件，不启动浏览器、不用真实账号。
"""

import ast
import os
import sys
import threading
import types
import unittest
from unittest.mock import MagicMock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tests"))

from plugin_env import install_app_mocks, load_module, register_package  # noqa: E402
from test_component_wiring import SyncHandler  # noqa: E402
from test_driver_p115_phase_a import MODS  # noqa: E402,F401  (装好驱动桩)

CLIENT_PATH = os.path.join(
    ROOT, "plugins.v3", "cloudsubscribex", "drive", "p115", "client.py"
)
SERVICE_PATH = os.path.join(
    ROOT, "plugins.v3", "cloudsubscribex", "subscribe", "engine", "service.py"
)


def _decorators(path, name):
    tree = ast.parse(open(path, encoding="utf-8").read())
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name:
            out = []
            for dec in node.decorator_list:
                if isinstance(dec, ast.Name):
                    out.append(dec.id)
                elif isinstance(dec, ast.Attribute):
                    out.append(dec.attr)
            return out
    return None


class TestNoStrayStaticmethod(unittest.TestCase):
    """两个方法都不应带 @staticmethod（静态断言，防 P5 遗留重犯）。"""

    def test_get_cache_stats_not_static(self):
        self.assertNotIn("staticmethod", _decorators(CLIENT_PATH, "get_cache_stats"))

    def test_resource_log_reference_not_static(self):
        self.assertNotIn(
            "staticmethod", _decorators(SERVICE_PATH, "_resource_log_reference")
        )


class TestResourceLogReferenceRuntime(unittest.TestCase):
    """_resource_log_reference 经实例调用不再报缺 share_url。"""

    def test_instance_call_returns_url(self):
        handler = SyncHandler.__new__(SyncHandler)
        handler._normalize_offline_key = lambda url: ""
        handler._is_magnet_url = lambda url: False
        url = "https://pan.quark.cn/s/abc123"
        self.assertEqual(handler._resource_log_reference(url), url)

    def test_magnet_url_strips_tracker_params(self):
        handler = SyncHandler.__new__(SyncHandler)
        handler._normalize_offline_key = lambda url: ""
        handler._is_magnet_url = lambda url: True
        url = "magnet:?xt=urn:btih:abc&tr=tracker"
        self.assertEqual(
            handler._resource_log_reference(url), "magnet:?xt=urn:btih:abc"
        )


def _load_real_client_manager():
    """加载真实 drive/p115/client.py，返回 P115ClientManager 类。"""
    install_app_mocks()
    load_module(
        "cloudsubscribex.driver.p115.auth",
        "plugins.v3/cloudsubscribex/driver/p115/auth.py",
    )

    def _mod(name, **attrs):
        module = types.ModuleType(name)
        module.__path__ = []
        for key, value in attrs.items():
            setattr(module, key, value)
        sys.modules[name] = module
        return module

    class _FakeLimiter:
        def __init__(self, *args, **kwargs):
            pass

        @classmethod
        def shared(cls, *args, **kwargs):
            return cls()

    _mod(
        "cloudsubscribex.drive.p115.files",
        P115FileService=type("P115FileService", (), {}),
    )
    _mod(
        "cloudsubscribex.drive.p115.offline",
        OfflineDownloadService=type("OfflineDownloadService", (), {}),
    )
    _mod(
        "cloudsubscribex.drive.p115.share",
        ShareService=type("ShareService", (), {}),
    )
    _mod(
        "cloudsubscribex.drive.common",
        DriveRateLimiter=_FakeLimiter,
        create_directory_path_cache=lambda *args, **kwargs: MagicMock(),
    )
    _mod(
        "cloudsubscribex.utils.cache",
        create_platform_ttl_cache=lambda *args, **kwargs: MagicMock(),
    )
    register_package(
        "cloudsubscribex.drive", paths=["plugins.v3/cloudsubscribex/drive"]
    )
    register_package(
        "cloudsubscribex.drive.p115",
        paths=["plugins.v3/cloudsubscribex/drive/p115"],
    )
    module = load_module(
        "cloudsubscribex.drive.p115.client",
        "plugins.v3/cloudsubscribex/drive/p115/client.py",
    )
    return module.P115ClientManager


class TestGetCacheStatsRuntime(unittest.TestCase):
    """get_cache_stats 经实例调用不再报缺 self，返回各缓存计数。"""

    def test_instance_call_returns_counts(self):
        manager_cls = _load_real_client_manager()
        inst = object.__new__(manager_cls)
        inst._share_cache_lock = threading.Lock()
        inst._offline_task_lock = threading.Lock()
        inst._share_info_cache = {"a": 1}
        inst._share_status_cache = {}
        inst._share_file_cache = {}
        inst._target_file_cache = {"x": 1}
        inst._offline_task_cache = {}
        inst.path_cache = MagicMock()
        inst.path_cache.stats.return_value = {"hits": 1}
        stats = inst.get_cache_stats()
        self.assertEqual(stats["share_info"], 1)
        self.assertEqual(stats["share_status"], 0)
        self.assertEqual(stats["share_files"], 0)
        self.assertEqual(stats["target_files"], 1)
        self.assertEqual(stats["offline_tasks"], 0)
        self.assertEqual(stats["path"], {"hits": 1})


if __name__ == "__main__":
    unittest.main()
