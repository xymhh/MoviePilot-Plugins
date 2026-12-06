"""115 上传引擎选择（v3）：``driver/p115/engine.upload_with_fallback``。

v2 的 ``P115UploadService`` 分片重试与 oss2 细节已随上传分支删除；v3 的
引擎选择契约是：p115oss 首选，auto 失败回落 oss2，回落也失败报主路子
原错（回落错挂 ``fallback_error``）。本文件锁定这层选择逻辑，分片内部
由 driver 自身实现负责。
"""

import os
import sys
import unittest
from unittest.mock import MagicMock, patch

from plugin_env import load_module, register_module

current_dir = os.path.dirname(os.path.abspath(__file__))
project_root = os.path.dirname(current_dir)
plugin_dir = os.path.join(project_root, "plugins.v3", "cloudsubscribex")
if plugin_dir not in sys.path:
    sys.path.insert(0, os.path.dirname(plugin_dir))

for name, path in (
    ("cloudsubscribex", plugin_dir),
    ("cloudsubscribex.driver", os.path.join(plugin_dir, "driver")),
    ("cloudsubscribex.driver.p115", os.path.join(plugin_dir, "driver", "p115")),
):
    package = register_module(name, package=True)
    package.__path__ = [path]

# engine 只用到这两个兄弟模块里的纯函数，桩掉可避免把 p115client 拉进来。
cache_stub = register_module("cloudsubscribex.driver.p115.cache")
cache_stub.calc_sha1 = lambda _path: "SHA1"
tools_stub = register_module("cloudsubscribex.driver.p115.tools")
tools_stub.get_ios_ua_app = lambda: "ua"

engine = load_module(
    "cloudsubscribex.driver.p115.engine",
    "plugins.v3/cloudsubscribex/driver/p115/engine.py",
)

CLIENT = object()
PATH = "/tmp/05.mkv"


class FallbackTests(unittest.TestCase):
    def setUp(self):
        self.primary = patch.object(
            engine, "upload_via_p115oss",
            return_value={"success": True, "engine": "p115oss"},
        ).start()
        self.fallback = patch.object(
            engine, "upload_via_oss2",
            return_value={"success": True, "engine": "oss2"},
        ).start()
        self.addCleanup(patch.stopall)

    def test_auto_uses_primary_and_never_falls_back_on_success(self):
        result = engine.upload_with_fallback(CLIENT, PATH, "/影视")
        self.assertEqual(result["engine"], "p115oss")
        self.assertEqual(self.primary.call_count, 1)
        self.fallback.assert_not_called()

    def test_auto_falls_back_when_primary_fails(self):
        self.primary.side_effect = OSError("p115oss 失败")
        result = engine.upload_with_fallback(CLIENT, PATH, "/影视")
        self.assertEqual(result["engine"], "oss2")
        self.assertEqual(self.primary.call_count, 1)
        self.assertEqual(self.fallback.call_count, 1)

    def test_auto_reports_primary_error_with_fallback_attached(self):
        primary_error = OSError("primary failed")
        fallback_error = RuntimeError("fallback failed")
        self.primary.side_effect = primary_error
        self.fallback.side_effect = fallback_error
        with self.assertRaises(OSError) as caught:
            engine.upload_with_fallback(CLIENT, PATH, "/影视")
        self.assertIs(caught.exception, primary_error)
        self.assertIs(primary_error.fallback_error, fallback_error)

    def test_auto_does_not_fallback_when_oss2_unavailable(self):
        self.primary.side_effect = OSError("primary failed")
        with patch.object(engine, "OSS2_AVAILABLE", False):
            with self.assertRaisesRegex(OSError, "primary failed"):
                engine.upload_with_fallback(CLIENT, PATH, "/影视")
        self.fallback.assert_not_called()

    def test_p115oss_only_never_calls_fallback(self):
        self.primary.side_effect = OSError("primary failed")
        with self.assertRaisesRegex(OSError, "primary failed"):
            engine.upload_with_fallback(CLIENT, PATH, "/影视", engine="p115oss")
        self.fallback.assert_not_called()

    def test_oss2_only_never_calls_primary(self):
        result = engine.upload_with_fallback(CLIENT, PATH, "/影视", engine="oss2")
        self.assertEqual(result["engine"], "oss2")
        self.primary.assert_not_called()

    def test_oss2_only_without_oss2_raises_explicit_error(self):
        with patch.object(engine, "OSS2_AVAILABLE", False):
            with self.assertRaisesRegex(RuntimeError, "oss2 引擎不可用"):
                engine.upload_with_fallback(CLIENT, PATH, "/影视", engine="oss2")
        self.primary.assert_not_called()

    def test_unknown_engine_falls_back_to_auto(self):
        result = engine.upload_with_fallback(CLIENT, PATH, "/影视", engine="bogus")
        self.assertEqual(result["engine"], "p115oss")
        self.fallback.assert_not_called()

    def test_interrupted_propagates_without_fallback(self):
        self.primary.side_effect = InterruptedError("stopped")
        with self.assertRaises(InterruptedError):
            engine.upload_with_fallback(CLIENT, PATH, "/影视")
        self.fallback.assert_not_called()


if __name__ == "__main__":
    unittest.main()
