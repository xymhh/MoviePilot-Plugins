"""STRM 增量导出与新驱动限流器单测（dev.21）。

根因：``strm/export_tree.py`` 的 ``P115StrmExport`` 无条件调
``limiter.call``，但 ``strm/service.py`` 的 ``_rate_limiter()`` 从新驱动
拿到的 ``driver/p115/ratelimit.py`` 的 ``DriveRateLimiter`` 只有
``acquire()/try_acquire()``、没有 ``call()``，于是每次增量都报
``'DriveRateLimiter' object has no attribute 'call'``。

本文件用真实的新驱动限流器走导出全程：旧代码上
``export_directory_tree`` 在取 ``limiter.call`` 时直接抛
``AttributeError``；补上 ``call()`` 后通过。
"""

import importlib.util
import os
import sys
import types
import unittest
from unittest.mock import MagicMock, patch

from plugin_env import ensure_package, install_app_mocks

current_dir = os.path.dirname(os.path.abspath(__file__))
project_root = os.path.dirname(current_dir)
plugins_v2_path = os.path.join(project_root, "plugins.v3")

install_app_mocks("app.core", "app.core.config", "app.core.cache", "app.core.metainfo", "app.utils", "app.utils.http")
ensure_package("app")
ensure_package("app.log").logger = MagicMock()

package = ensure_package("cloudsubscribex")
package.__path__ = [os.path.join(plugins_v2_path, "cloudsubscribex")]
drive_package = ensure_package("cloudsubscribex.drive")
drive_package.__path__ = [os.path.join(plugins_v2_path, "cloudsubscribex", "drive")]
ensure_package("cloudsubscribex.drive.common").DriveRateLimiter = object
ensure_package("cloudsubscribex.drive.p115").__path__ = [
    os.path.join(plugins_v2_path, "cloudsubscribex", "drive", "p115")
]

# 防止直接加载 export_tree 时触发 strm/__init__ → service → export_tree 的环。
strm_package = ensure_package("cloudsubscribex.strm")
strm_package.__path__ = [os.path.join(plugins_v2_path, "cloudsubscribex", "strm")]

module_name = "cloudsubscribex.strm.export_tree"
if module_name not in sys.modules:
    spec = importlib.util.spec_from_file_location(
        module_name,
        os.path.join(plugins_v2_path, "cloudsubscribex", "strm", "export_tree.py"),
    )
    export_module = importlib.util.module_from_spec(spec)
    export_module.__package__ = "cloudsubscribex.strm"
    sys.modules[module_name] = export_module
    spec.loader.exec_module(export_module)
else:
    export_module = sys.modules[module_name]

# 真实的新驱动限流器（只依赖标准库，直接按文件加载）。
_ratelimit_name = "cloudsubscribex.driver.p115.ratelimit"
if _ratelimit_name not in sys.modules:
    _spec = importlib.util.spec_from_file_location(
        _ratelimit_name,
        os.path.join(
            plugins_v2_path, "cloudsubscribex", "driver", "p115", "ratelimit.py"
        ),
    )
    ratelimit_module = importlib.util.module_from_spec(_spec)
    sys.modules[_ratelimit_name] = ratelimit_module
    _spec.loader.exec_module(ratelimit_module)
else:
    ratelimit_module = sys.modules[_ratelimit_name]

DriveRateLimiter = ratelimit_module.DriveRateLimiter


class _FakeClient:
    def __init__(self):
        self.listed = []

    def fs_files(self, payload):
        self.listed.append(payload)
        return {"state": True, "data": []}


def _stub_export_dir(paths):
    """桩 ``p115client.tool.export_dir``：start 一次、status 立即可取。"""
    fake_export = types.ModuleType("p115client.tool.export_dir")
    fake_export.export_dir_start = MagicMock(return_value=42)
    fake_export.export_dir_status = MagicMock(return_value={"file_id": 999})
    fake_export.export_dir_parse_iter = MagicMock(return_value=iter(paths))
    p115_client = types.ModuleType("p115client")
    p115_tool = types.ModuleType("p115client.tool")
    p115_client.__path__ = []
    p115_tool.__path__ = []
    p115_tool.export_dir = fake_export
    p115_client.tool = p115_tool
    return {
        "p115client": p115_client,
        "p115client.tool": p115_tool,
        "p115client.tool.export_dir": fake_export,
    }, fake_export


class DriverLimiterCallTest(unittest.TestCase):
    def test_call_executes_and_returns_value(self):
        limiter = DriveRateLimiter(min_interval=0.001)
        calls = []

        def _func(left, right=0):
            calls.append((left, right))
            return left + right

        self.assertEqual(limiter.call(_func, 2, right=3), 5)
        self.assertEqual(calls, [(2, 3)])

    def test_call_retries_transient_error_once(self):
        limiter = DriveRateLimiter(min_interval=0.001)
        attempts = []

        def _flaky():
            attempts.append(1)
            if len(attempts) == 1:
                raise ConnectionError("瞬断")
            return "ok"

        result = limiter.call(_flaky, max_retries=1, initial_delay=0.1)
        self.assertEqual(result, "ok")
        self.assertEqual(len(attempts), 2)

    def test_call_does_not_retry_non_transient_error(self):
        limiter = DriveRateLimiter(min_interval=0.001)
        attempts = []

        def _bad():
            attempts.append(1)
            raise ValueError("参数错，不该重试")

        with self.assertRaises(ValueError):
            limiter.call(_bad, max_retries=2, initial_delay=0.1)
        self.assertEqual(len(attempts), 1)

    def test_call_raises_after_retries_exhausted(self):
        limiter = DriveRateLimiter(min_interval=0.001)
        attempts = []

        def _always_down():
            attempts.append(1)
            raise ConnectionError("一直不通")

        with self.assertRaises(ConnectionError):
            limiter.call(_always_down, max_retries=1, initial_delay=0.1)
        self.assertEqual(len(attempts), 2)


class ExportTreeWithDriverLimiterTest(unittest.TestCase):
    def test_export_directory_tree_with_driver_p115_limiter(self):
        """线上形态：service._rate_limiter() 给的就是这个新驱动限流器。"""
        stubs, fake_export = _stub_export_dir(["/某剧/E01.mkv", "/某剧/E02.mkv"])
        with patch.dict(sys.modules, stubs):
            manager = types.SimpleNamespace(
                client=_FakeClient(),
                rate_limiter=DriveRateLimiter(min_interval=0.001),
            )
            exporter = export_module.P115StrmExport(manager)
            paths = list(exporter.export_directory_tree("123", timeout_seconds=5))

        self.assertEqual(paths, ["/某剧/E01.mkv", "/某剧/E02.mkv"])
        fake_export.export_dir_start.assert_called_once()
        fake_export.export_dir_status.assert_called()


if __name__ == "__main__":
    unittest.main()
