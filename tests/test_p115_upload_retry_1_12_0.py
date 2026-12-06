"""115 写操作重试门（v3）：``driver/p115/retry.guarded_call``。

v2 的 ``P115UploadService`` 整文件重传已随上传分支删除；v3 由 driver 的
``guarded_call`` 统一做：熔断检查 → pacing 调用 → 429 按表退避重试 →
熔断记账。本文件锁定调用次数、异常传播与熔断记账。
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

retry_module = load_module(
    "cloudsubscribex.driver.p115.retry",
    "plugins.v3/cloudsubscribex/driver/p115/retry.py",
)


def _paced(func, *args, **kwargs):
    return func(*args, **kwargs)


class _Breaker:
    def __init__(self, allowed=True):
        self.allowed = allowed
        self.failures = 0
        self.successes = 0

    def can_upload(self):
        return self.allowed

    def record_failure(self):
        self.failures += 1

    def record_success(self):
        self.successes += 1


class GuardedCallTests(unittest.TestCase):
    def setUp(self):
        patcher = patch.object(retry_module.time, "sleep")
        self.sleep = patcher.start()
        self.addCleanup(patcher.stop)
        delay_patcher = patch.object(
            retry_module, "retry_delay", return_value=0.0
        )
        delay_patcher.start()
        self.addCleanup(delay_patcher.stop)

    def test_success_first_try_no_retry(self):
        func = MagicMock(return_value={"state": True})
        breaker = _Breaker()
        result = retry_module.guarded_call(breaker, _paced, func, "x")
        self.assertEqual(result, {"state": True})
        self.assertEqual(func.call_count, 1)
        self.assertEqual(breaker.successes, 1)
        self.assertEqual(breaker.failures, 0)
        self.sleep.assert_not_called()

    def test_ordinary_failure_is_not_retried(self):
        func = MagicMock(side_effect=OSError("disk error"))
        breaker = _Breaker()
        with self.assertRaisesRegex(OSError, "disk error"):
            retry_module.guarded_call(breaker, _paced, func)
        self.assertEqual(func.call_count, 1)
        self.assertEqual(breaker.failures, 1)
        self.assertEqual(breaker.successes, 0)

    def test_429_retries_until_success(self):
        func = MagicMock(side_effect=[RuntimeError("429"), {"state": True}])
        breaker = _Breaker()
        result = retry_module.guarded_call(breaker, _paced, func, max_attempts=3)
        self.assertEqual(result, {"state": True})
        self.assertEqual(func.call_count, 2)
        self.sleep.assert_called_once_with(0.0)
        self.assertEqual(breaker.successes, 1)
        self.assertEqual(breaker.failures, 0)

    def test_429_exhausted_raises_last_error(self):
        func = MagicMock(side_effect=RuntimeError("429 forever"))
        breaker = _Breaker()
        with self.assertRaisesRegex(RuntimeError, "429 forever"):
            retry_module.guarded_call(breaker, _paced, func, max_attempts=3)
        self.assertEqual(func.call_count, 3)
        self.assertEqual(breaker.failures, 1)

    def test_open_breaker_skips_call(self):
        func = MagicMock(return_value={"state": True})
        breaker = _Breaker(allowed=False)
        with self.assertRaisesRegex(RuntimeError, "熔断器开启中"):
            retry_module.guarded_call(breaker, _paced, func)
        func.assert_not_called()
        self.assertEqual(breaker.failures, 0)
        self.assertEqual(breaker.successes, 0)

    def test_none_breaker_still_retries_429(self):
        func = MagicMock(side_effect=[RuntimeError("429"), {"state": True}])
        result = retry_module.guarded_call(None, _paced, func, max_attempts=2)
        self.assertEqual(result, {"state": True})
        self.assertEqual(func.call_count, 2)


if __name__ == "__main__":
    unittest.main()
