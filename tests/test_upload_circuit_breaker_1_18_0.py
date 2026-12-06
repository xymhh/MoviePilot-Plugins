"""115 上传熔断器状态机（v3）：``driver/p115/ratelimit.py`` 的 ``CircuitBreaker``。

v2 时代的 ``upload_policy.UploadCircuitBreaker`` 与服务层接线已随上传分支
删除；v3 把状态机收进 driver-p115。本文件保留状态机回归，服务层断言
不再适用（``P115UploadService`` 已删）。
"""

import os
import sys
import unittest
from types import SimpleNamespace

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

policy_module = load_module(
    "cloudsubscribex.driver.p115.ratelimit",
    "plugins.v3/cloudsubscribex/driver/p115/ratelimit.py",
)


class _FakeClock:
    def __init__(self, now=1000.0):
        self.now = now

    def monotonic(self):
        return self.now

    def time(self):
        return self.now


def _remaining(breaker):
    """v3 没暴露 cooldown_remaining()，按同一口径直接读内部截止时刻。"""
    return max(0.0, breaker._open_until - policy_module.time.monotonic())


class CircuitBreakerStateTests(unittest.TestCase):
    def setUp(self):
        self._clock = _FakeClock()
        self._saved_time = policy_module.time
        policy_module.time = SimpleNamespace(
            monotonic=self._clock.monotonic, time=self._clock.time
        )
        self.addCleanup(self._restore_time)

    def _restore_time(self):
        policy_module.time = self._saved_time

    def test_closed_until_threshold_then_open(self):
        breaker = policy_module.CircuitBreaker(
            failure_threshold=3, cooldown_seconds=60.0
        )
        self.assertEqual(breaker.state(), "closed")
        self.assertTrue(breaker.can_upload())
        breaker.record_failure()
        breaker.record_failure()
        self.assertEqual(breaker.state(), "closed")
        self.assertTrue(breaker.can_upload())
        breaker.record_failure()
        self.assertEqual(breaker.state(), "open")
        self.assertFalse(breaker.can_upload())
        self.assertGreater(_remaining(breaker), 0)

    def test_success_resets_failure_count(self):
        breaker = policy_module.CircuitBreaker(
            failure_threshold=3, cooldown_seconds=60.0
        )
        breaker.record_failure()
        breaker.record_failure()
        breaker.record_success()
        breaker.record_failure()
        breaker.record_failure()
        self.assertEqual(breaker.state(), "closed")

    def test_half_open_after_cooldown_then_success_closes(self):
        breaker = policy_module.CircuitBreaker(
            failure_threshold=2, cooldown_seconds=60.0
        )
        breaker.record_failure()
        breaker.record_failure()
        self.assertEqual(breaker.state(), "open")
        self._clock.now += 59.0
        self.assertEqual(breaker.state(), "open")
        self.assertFalse(breaker.can_upload())
        self._clock.now += 2.0
        self.assertEqual(breaker.state(), "half_open")
        self.assertTrue(breaker.can_upload())
        breaker.record_success()
        self.assertEqual(breaker.state(), "closed")
        self.assertEqual(_remaining(breaker), 0.0)

    def test_half_open_failure_reopens(self):
        breaker = policy_module.CircuitBreaker(
            failure_threshold=2, cooldown_seconds=60.0
        )
        breaker.record_failure()
        breaker.record_failure()
        self._clock.now += 61.0
        self.assertTrue(breaker.can_upload())
        breaker.record_failure()
        self.assertEqual(breaker.state(), "open")
        self.assertFalse(breaker.can_upload())

    def test_configure_clamps(self):
        breaker = policy_module.CircuitBreaker()
        breaker.configure(failure_threshold=0, cooldown_seconds=1.0)
        self.assertEqual(breaker._failure_threshold, 1)
        self.assertEqual(breaker._cooldown_seconds, 5.0)
        breaker.configure(failure_threshold=7, cooldown_seconds=600.0)
        self.assertEqual(breaker._failure_threshold, 7)
        self.assertEqual(breaker._cooldown_seconds, 600.0)

    def test_defaults(self):
        breaker = policy_module.CircuitBreaker()
        self.assertEqual(
            breaker._failure_threshold,
            policy_module.UPLOAD_BREAKER_DEFAULT_THRESHOLD,
        )
        self.assertEqual(
            breaker._cooldown_seconds,
            policy_module.UPLOAD_BREAKER_DEFAULT_COOLDOWN_SECONDS,
        )

    def test_rapid_probe_bypasses_open_breaker(self):
        breaker = policy_module.CircuitBreaker(failure_threshold=1)
        breaker.record_failure()
        self.assertEqual(breaker.state(), "open")
        self.assertFalse(breaker.can_upload())
        self.assertTrue(breaker.allow_rapid_probe())

    def test_last_opened_at_recorded_once(self):
        breaker = policy_module.CircuitBreaker(failure_threshold=1)
        self.assertIsNone(breaker.last_opened_at())
        breaker.record_failure()
        first = breaker.last_opened_at()
        self.assertEqual(first, self._clock.time())
        self._clock.now += 61.0
        breaker.record_failure()
        self.assertEqual(breaker.last_opened_at(), first)


if __name__ == "__main__":
    unittest.main()
