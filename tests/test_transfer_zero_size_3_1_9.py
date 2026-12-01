"""回归单测：转存结果不得报假成功（3.1.9）。

2026-12-02 吞噬星空 E252.mkv 的“成功 + 0.00 B”记录：目标在 115 上
根本不存在，任务却记了成功。CSX 侧两处旧代码要背锅：

1. ``_success_result``（transfer/service.py）把结果里明确的 0 大小
   用 ``or total`` 回落成预期大小后照常记成功。
2. ``_run_downloader_source`` 在上传引擎报成功、随后 ``find_file``
   找不到目标文件时，用预期大小凭空拼一条结果记成功。

修完：0 字节的结果直接失败（抛错进 failed，不记成功）；上传后找不
到目标文件也直接失败。两个测试都在 3.1.8 代码上失败、修完通过。
"""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__))))

from test_transfer_phase_b import (
    TRANSFER_DIR,
    FakeDownloader,
    _DynamicFakeClient,
    _TransferTestBase,
)


class TestTransferZeroSize319(_TransferTestBase):
    """0 字节 / 目标不存在的转存结果不得记成功。"""

    def test_success_result_rejects_zero_size(self):
        """_success_result：结果文件大小明确为 0 时抛错，不许记成功。"""
        driver, _ = self._driver()
        service = self._service(driver)
        with self.assertRaises(RuntimeError):
            service._success_result(
                "不存在的任务", "upload", "ok",
                {"id": "777", "name": "x.mkv", "size": 0,
                 "sha1": "", "md5": ""},
                "x.mkv", 2048, TRANSFER_DIR,
            )

    def test_success_result_keeps_total_fallback_when_size_missing(self):
        """_success_result：结果里没给大小时仍可用预期大小（别把正常
        路径也堵死）；这里只断言不抛错。"""
        driver, _ = self._driver()
        service = self._service(driver)
        service._success_result(
            "不存在的任务", "upload", "ok",
            {"id": "777", "name": "x.mkv", "sha1": "", "md5": ""},
            "x.mkv", 2048, TRANSFER_DIR,
        )

    def test_downloader_upload_missing_target_fails(self):
        """下载器来源：上传引擎报成功、但随后在转存目录里找不到目标
        文件时，任务必须记 failed（旧代码凭空拼预期大小记 success）。"""
        content = b"q" * 2048
        fake = _DynamicFakeClient()
        fake.dir_listings[123] = []  # 上传后目标始终不出现
        driver, _ = self._driver(fake, verify_size=len(content))
        downloader = FakeDownloader({"夸克剧集.mkv": content})
        service = self._service(driver, {"quark": downloader})
        task = service.create_from_cloud_file(
            "quark",
            {"id": "q1", "name": "夸克剧集.mkv", "size": len(content)},
            "115", TRANSFER_DIR, "夸克剧集.mkv",
        )
        done = self._wait_task(service, task["id"])
        self.assertEqual(done["status"], "failed", done)
        self.assertIn("未找到目标文件", done.get("error") or "")
        # 整理钩子不触发：没有成功结果可整理。
        self.assertEqual(self.hook_calls, [])


if __name__ == "__main__":
    unittest.main()
