"""API/上传调用计量（v3）：``telemetry/meter.py`` 的 ``ApiCallMeter``。

v2 里上传服务自己记的 ``P115_AVAILABLE``/分片计量已随 ``P115UploadService``
删除；v3 计量收敛到 telemetry 的扁平计数器，上传引擎与驱动共用同一份。
本文件锁定计数器与快照格式。
"""

import os
import sys
import threading
import unittest

from plugin_env import load_module, register_module

current_dir = os.path.dirname(os.path.abspath(__file__))
project_root = os.path.dirname(current_dir)
plugin_dir = os.path.join(project_root, "plugins.v3", "cloudsubscribex")
if plugin_dir not in sys.path:
    sys.path.insert(0, os.path.dirname(plugin_dir))

package = register_module("cloudsubscribex", package=True)
package.__path__ = [plugin_dir]
telemetry = register_module("cloudsubscribex.telemetry", package=True)
telemetry.__path__ = [os.path.join(plugin_dir, "telemetry")]

meter_module = load_module(
    "cloudsubscribex.telemetry.meter",
    "plugins.v3/cloudsubscribex/telemetry/meter.py",
)
api_meter = meter_module.api_meter
format_snapshot = meter_module.format_snapshot


class ApiCallMeterTests(unittest.TestCase):
    def setUp(self):
        api_meter.reset()

    def test_record_and_snapshot(self):
        api_meter.record("oss2:part", bytes_=4)
        api_meter.record("oss2:part", bytes_=4)
        api_meter.record("control:upload_file_init")
        snapshot = api_meter.snapshot()
        self.assertEqual(snapshot["oss2:part"], {"calls": 2, "bytes": 8})
        self.assertEqual(snapshot["control:upload_file_init"], {"calls": 1, "bytes": 0})
        snapshot["oss2:part"]["calls"] = 999
        self.assertEqual(api_meter.snapshot()["oss2:part"]["calls"], 2)

    def test_reset_clears(self):
        api_meter.record("rapid:hit")
        api_meter.reset()
        self.assertEqual(api_meter.snapshot(), {})

    def test_format_snapshot(self):
        api_meter.record("oss2:part", bytes_=1024 * 1024 * 3)
        api_meter.record("rapid:hit")
        text = format_snapshot(api_meter.snapshot())
        self.assertIn("oss2:part=1次/3.0MB", text)
        self.assertIn("rapid:hit=1次", text)
        self.assertEqual(format_snapshot({}), "无")

    def test_concurrent_record_is_exact(self):
        def worker():
            for _ in range(200):
                api_meter.record("oss2:part", bytes_=4)

        threads = [threading.Thread(target=worker) for _ in range(5)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(
            api_meter.snapshot()["oss2:part"], {"calls": 1000, "bytes": 4000}
        )


if __name__ == "__main__":
    unittest.main()
