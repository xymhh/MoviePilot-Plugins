"""115 上传并发与分片（v3）：上传队列钳制 + driver 分片大小。

v2 的 ``P115UploadService`` 分片并发实现已随上传分支删除；v3 的文件级
并发在 ``upload/service.py``（全局信号量），分片大小在
``driver/p115/engine.py``。本文件锁定这两处可测的纯策略。
"""

import os
import sys
import threading
import time
import unittest

from plugin_env import load_module, register_module

current_dir = os.path.dirname(os.path.abspath(__file__))
project_root = os.path.dirname(current_dir)
plugin_dir = os.path.join(project_root, "plugins.v3", "cloudsubscribex")
if plugin_dir not in sys.path:
    sys.path.insert(0, os.path.dirname(plugin_dir))

for name, path in (
    ("cloudsubscribex", plugin_dir),
    ("cloudsubscribex.upload", os.path.join(plugin_dir, "upload")),
    ("cloudsubscribex.driver", os.path.join(plugin_dir, "driver")),
    ("cloudsubscribex.driver.p115", os.path.join(plugin_dir, "driver", "p115")),
):
    package = register_module(name, package=True)
    package.__path__ = [path]

service_module = load_module(
    "cloudsubscribex.upload.service",
    "plugins.v3/cloudsubscribex/upload/service.py",
)
engine_module = load_module(
    "cloudsubscribex.driver.p115.engine",
    "plugins.v3/cloudsubscribex/driver/p115/engine.py",
)


class ClampConcurrencyTests(unittest.TestCase):
    def test_default_and_bounds(self):
        self.assertEqual(service_module._clamp_concurrency(None), 2)
        self.assertEqual(service_module._clamp_concurrency(0), 1)
        self.assertEqual(service_module._clamp_concurrency(-3), 1)
        self.assertEqual(service_module._clamp_concurrency(4), 4)
        self.assertEqual(service_module._clamp_concurrency(99), 16)
        self.assertEqual(service_module._clamp_concurrency("bad", default=7), 7)


class EffectiveConcurrencyTests(unittest.TestCase):
    def test_constructor_value(self):
        service = service_module.UploadService(concurrency=5)
        self.assertEqual(service._effective_concurrency(), 5)

    def test_getter_is_read_live_and_clamped(self):
        state = {"limit": 3}
        service = service_module.UploadService(
            concurrency=2, concurrency_getter=lambda: state["limit"]
        )
        self.assertEqual(service._effective_concurrency(), 3)
        state["limit"] = 99
        self.assertEqual(service._effective_concurrency(), 16)

    def test_getter_failure_falls_back_to_constructor(self):
        def broken():
            raise RuntimeError("config missing")

        service = service_module.UploadService(
            concurrency=4, concurrency_getter=broken
        )
        self.assertEqual(service._effective_concurrency(), 4)


class QueueSlotTests(unittest.TestCase):
    def test_limits_in_flight_slots(self):
        active = 0
        peak = 0
        guard = threading.Lock()

        def worker():
            nonlocal active, peak
            with service_module._queue_slot(2):
                with guard:
                    active += 1
                    peak = max(peak, active)
                time.sleep(0.05)
                with guard:
                    active -= 1

        threads = [threading.Thread(target=worker) for _ in range(4)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=10)
        self.assertEqual(peak, 2)


class PartSizeTests(unittest.TestCase):
    def test_never_below_five_mb(self):
        self.assertEqual(
            engine_module.determine_part_size(1_000, 1_000_000),
            engine_module.MIN_PART_SIZE,
        )

    def test_grows_to_keep_parts_under_limit(self):
        size = engine_module.MIN_PART_SIZE * (engine_module.MAX_PARTS + 1)
        part = engine_module.determine_part_size(size, engine_module.MIN_PART_SIZE)
        self.assertGreater(part, engine_module.MIN_PART_SIZE)
        self.assertLessEqual(-(-size // part), engine_module.MAX_PARTS)

    def test_preferred_size_when_valid(self):
        preferred = engine_module.MIN_PART_SIZE * 2
        self.assertEqual(
            engine_module.determine_part_size(1024 ** 3, preferred), preferred
        )


if __name__ == "__main__":
    unittest.main()
