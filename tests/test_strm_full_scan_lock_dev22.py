"""dev.22 修复 B：手动全量被占锁时不再静默跳过。

背景：``run_strm_full_scan`` 与 ``run_strm_increment`` 共用同一把
``_strm_scan_lock``；增量每 10 分钟跑一次，导出失败后降级走慢速逐目录
遍历，单次最多占锁约 180 秒。Howard 点“立即全量校准”时若锁正被增量
占着，旧代码直接 return ``success=False`` 且不记任何日志——按钮没反应、
日志里也看不到。

覆盖（真实 ``plugins.v3/cloudsubscribex/__init__.py``，加载块复用
``test_organize_strm_api_phase_c`` 的 ``_ensure_loaded`` /
``_make_bare_plugin``；``_strm_service`` 换成可阻塞的假服务来占锁）：

- 增量占锁时手动全量返回 ``success=False``，且记一条 WARNING（文案点名
  是增量占着锁、本次手动全量已跳过）；
- 全量占锁时第二次全量同样记 WARNING（文案点名是全量占着锁）；
- 增量被占锁时 debug 文案按实际占锁方写（增量占着就写增量，不再一律写
  “全量校准正在运行”）；
- 锁空闲时手动全量正常启动（``success=True``），完成后锁被释放、可再次启动。

旧代码上必须失败：前三条断言的都是修复 B 新增的日志/文案，旧代码里
全量被占时不记任何日志、增量被占时 debug 一律写“全量校准正在运行”。
"""

from __future__ import annotations

import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "tests"))

import test_organize_strm_api_phase_c as phase_c  # noqa: E402


def setUpModule():
    phase_c._ensure_loaded()


def tearDownModule():
    phase_c.tearDownModule()


class _BlockingStrmService:
    """假 STRM 服务：rebuild 进去后卡住，直到测试放行（模拟占锁的慢扫描）。"""

    def __init__(self):
        self.entered = threading.Event()
        self.release = threading.Event()
        self.calls = []

    def rebuild_full(self, **kwargs):
        self.calls.append("full")
        self.entered.set()
        self.release.wait(timeout=10)
        return {
            "directories": 1, "files": 1, "created": 0, "updated": 0,
            "skipped": 1, "errors": 0, "interrupted": False,
            "pending_directories": 0,
        }

    def rebuild_incremental(self, **kwargs):
        self.calls.append("increment")
        self.entered.set()
        self.release.wait(timeout=10)
        return {
            "directories": 1, "files": 1, "created": 0,
            "errors": 0, "skipped": 1,
        }


class _InstantStrmService:
    """假 STRM 服务：立即返回（模拟空闲时一次正常全量）。"""

    def __init__(self):
        self.calls = []

    def rebuild_full(self, **kwargs):
        self.calls.append("full")
        return {
            "directories": 1, "files": 1, "created": 0, "updated": 0,
            "skipped": 1, "errors": 0, "interrupted": False,
            "pending_directories": 0,
        }

    def rebuild_incremental(self, **kwargs):
        self.calls.append("increment")
        return {
            "directories": 1, "files": 1, "created": 0,
            "errors": 0, "skipped": 1,
        }


def _warning_texts(logger_mock):
    return [str(call.args[0]) for call in logger_mock.warning.call_args_list
            if call.args]


def _debug_texts(logger_mock):
    return [str(call.args[0]) for call in logger_mock.debug.call_args_list
            if call.args]


class StrmScanLockTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.plugin = phase_c._make_bare_plugin(
            phase_c._STATE["plugin"], self._tmp.name)
        self.service = _BlockingStrmService()
        self.plugin._strm_service = self.service
        # app.log 是桩：logger 是 MagicMock，直接看调用记录。
        self.logger = phase_c._STATE["plugin"].logger
        self.addCleanup(self.service.release.set)

    def _wait_lock_free(self, timeout=5.0):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            lock = self.plugin.__dict__.get("_strm_scan_lock")
            if lock is not None and lock.acquire(blocking=False):
                lock.release()
                return True
            time.sleep(0.05)
        return False

    def test_full_scan_blocked_by_increment_logs_warning(self):
        """增量占锁时手动全量：返回失败 + WARNING 点名是增量占着锁。"""
        result = self.plugin.run_strm_increment()
        self.assertTrue(result["success"], f"增量应先启动成功，实得 {result}")
        self.assertTrue(
            self.service.entered.wait(timeout=5),
            "增量后台线程应已进入 rebuild_incremental（占住锁）",
        )
        self.logger.reset_mock()
        result = self.plugin.run_strm_full_scan()
        self.assertFalse(result["success"], f"锁被占时全量应跳过，实得 {result}")
        self.assertIn("增量", result["message"], f"返回文案应点名是增量占锁，实得 {result['message']!r}")
        warnings = _warning_texts(self.logger)
        self.assertTrue(
            any("增量" in text and "跳过" in text for text in warnings),
            f"应记一条 WARNING（增量占锁、本次手动全量已跳过），实得 {warnings}",
        )
        self.service.release.set()
        self.assertTrue(self._wait_lock_free(), "增量结束后锁应被释放")

    def test_full_scan_blocked_by_full_scan_logs_warning(self):
        """全量占锁时第二次全量：返回失败 + WARNING 点名是全量占着锁。"""
        result = self.plugin.run_strm_full_scan()
        self.assertTrue(result["success"], f"第一次全量应启动成功，实得 {result}")
        self.assertTrue(
            self.service.entered.wait(timeout=5),
            "全量后台线程应已进入 rebuild_full（占住锁）",
        )
        self.logger.reset_mock()
        result = self.plugin.run_strm_full_scan()
        self.assertFalse(result["success"], f"锁被占时全量应跳过，实得 {result}")
        self.assertIn("全量", result["message"], f"返回文案应点名是全量占锁，实得 {result['message']!r}")
        warnings = _warning_texts(self.logger)
        self.assertTrue(
            any("全量" in text and "跳过" in text for text in warnings),
            f"应记一条 WARNING（全量占锁、本次手动全量已跳过），实得 {warnings}",
        )
        self.service.release.set()
        self.assertTrue(self._wait_lock_free(), "全量结束后锁应被释放")

    def test_increment_blocked_debug_names_actual_holder(self):
        """增量被占锁时 debug 文案按实际占锁方写，不再一律写“全量校准正在运行”。"""
        result = self.plugin.run_strm_increment()
        self.assertTrue(result["success"], f"第一次增量应启动成功，实得 {result}")
        self.assertTrue(
            self.service.entered.wait(timeout=5),
            "增量后台线程应已进入 rebuild_incremental（占住锁）",
        )
        self.logger.reset_mock()
        result = self.plugin.run_strm_increment()
        self.assertFalse(result["success"], f"锁被占时增量应跳过，实得 {result}")
        debugs = _debug_texts(self.logger)
        self.assertTrue(
            any("增量" in text and "正在运行" in text for text in debugs),
            f"debug 文案应写是增量在运行，实得 {debugs}",
        )
        self.assertFalse(
            any("全量校准正在运行" in text for text in debugs),
            f"增量占锁时 debug 不应再写“全量校准正在运行”，实得 {debugs}",
        )
        self.service.release.set()
        self.assertTrue(self._wait_lock_free(), "增量结束后锁应被释放")

    def test_full_scan_starts_when_idle_and_lock_released(self):
        """锁空闲时手动全量正常启动，完成后锁释放、可再次启动。"""
        self.plugin._strm_service = _InstantStrmService()
        self.logger.reset_mock()
        result = self.plugin.run_strm_full_scan()
        self.assertTrue(result["success"], f"空闲时全量应启动成功，实得 {result}")
        self.assertEqual(
            _warning_texts(self.logger), [],
            "空闲启动不应记 WARNING",
        )
        self.assertTrue(self._wait_lock_free(), "全量完成后锁应被释放")
        self.assertIsNone(
            getattr(self.plugin, "_strm_scan_holder", None),
            "全量完成后占锁方标记应清掉",
        )
        result = self.plugin.run_strm_full_scan()
        self.assertTrue(result["success"], f"锁释放后应可再次启动，实得 {result}")
        self.assertTrue(self._wait_lock_free(), "第二次全量完成后锁应被释放")


if __name__ == "__main__":
    unittest.main()
