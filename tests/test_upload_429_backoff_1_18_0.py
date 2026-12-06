"""115 上传 429 退避（v3）：``driver/p115/retry.py`` 的纯策略函数。

v2 时代的 ``upload_policy`` + ``P115UploadService`` 已随上传分支删除；v3
把退避表与判据收进 driver-p115。本文件锁定：5 秒起步、指数翻倍、±20%
抖动上限、可配钳制，以及风控异常识别。
"""

import os
import sys
import unittest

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

_NO_JITTER = lambda _low, _high: 0.0  # noqa: E731 - 测试用确定性随机


class RetryDelayTests(unittest.TestCase):
    def setUp(self):
        self._saved = dict(retry_module.UPLOAD_429_BACKOFF)
        self.addCleanup(self._restore)

    def _restore(self):
        retry_module.UPLOAD_429_BACKOFF.clear()
        retry_module.UPLOAD_429_BACKOFF.update(self._saved)

    def test_429_starts_at_five_seconds_and_doubles(self):
        delays = [
            retry_module.retry_delay(
                "part", attempt, rate_limited=True, rand=_NO_JITTER
            )
            for attempt in (1, 2, 3)
        ]
        self.assertEqual(delays, [5.0, 10.0, 20.0])

    def test_429_respects_configured_cap(self):
        retry_module.UPLOAD_429_BACKOFF["max_delay"] = 12.0
        self.assertEqual(
            retry_module.retry_delay(
                "part", 9, rate_limited=True, rand=_NO_JITTER
            ),
            12.0,
        )

    def test_non_429_uses_stage_policy(self):
        self.assertEqual(
            retry_module.retry_delay("range", 1, rand=_NO_JITTER), 0.5
        )
        self.assertEqual(
            retry_module.retry_delay("file", 2, rand=_NO_JITTER), 4.0
        )

    def test_jitter_stays_within_band(self):
        delay = retry_module.retry_delay(
            "part", 1, rate_limited=True,
            rand=lambda low, high: high,
        )
        self.assertLessEqual(delay, 5.0 * 1.2 + 1e-6)
        self.assertGreaterEqual(delay, 5.0)


class Configure429BackoffTests(unittest.TestCase):
    def setUp(self):
        self._saved = dict(retry_module.UPLOAD_429_BACKOFF)
        self.addCleanup(self._restore)

    def _restore(self):
        retry_module.UPLOAD_429_BACKOFF.clear()
        retry_module.UPLOAD_429_BACKOFF.update(self._saved)

    def test_defaults(self):
        self.assertEqual(
            dict(retry_module.UPLOAD_429_BACKOFF),
            {"base_delay": 5.0, "factor": 2.0, "jitter": 0.2, "max_delay": 60.0},
        )

    def test_clamps_and_invalid_values_fall_back(self):
        updated = retry_module.configure_429_backoff(
            base_delay=0.01, factor=99, jitter=-1, max_delay=9999
        )
        self.assertEqual(updated["base_delay"], 0.1)
        self.assertEqual(updated["factor"], 10.0)
        self.assertEqual(updated["jitter"], 0.0)
        self.assertEqual(updated["max_delay"], 3600.0)
        before = dict(retry_module.UPLOAD_429_BACKOFF)
        retry_module.configure_429_backoff(base_delay="bad", factor="bad")
        self.assertEqual(dict(retry_module.UPLOAD_429_BACKOFF), before)


class RateLimitDetectTests(unittest.TestCase):
    def test_numeric_and_text_signals(self):
        self.assertTrue(retry_module.is_rate_limit_error(RuntimeError("429")))
        self.assertTrue(retry_module.is_rate_limit_error("请求过于频繁"))
        self.assertTrue(retry_module.is_rate_limit_error(OSError("风控拦截")))
        self.assertFalse(retry_module.is_rate_limit_error(ValueError("文件不存在")))
        self.assertFalse(retry_module.is_rate_limit_error(None))

    def test_nested_cause_does_not_change_top_level_text(self):
        """v3 只沿异常链找数字码；纯文本判据只看最外层。"""
        inner = RuntimeError("429")
        outer = OSError("upload failed")
        outer.__cause__ = inner
        self.assertFalse(retry_module.is_rate_limit_error(outer))
        self.assertTrue(retry_module.is_rate_limit_error(inner))


if __name__ == "__main__":
    unittest.main()
