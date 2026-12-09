"""3.9.15-dev.17：仪表盘上传进度卡片回归单测。

主流程上传走 MP 核心，进度唯一来源是 MP 核心 ProgressHelper 快照
（只有百分比）。本文件锁定：

* 登记表写入侧（report/remove/heartbeat）与过期清理；
* 采样器：只认 enable=True 且 value<100 的快照（秒传无快照不进卡片，
  终态残留不进卡片）；速度按两次采样差推导；不再在传的条目清掉；
  数值变化时推 SSE（_mark_runtime_changed）；
* md5(src_path) 与 MP 核心 HashUtils.md5 同值（快照键锁定，真实核心模块）；
* _runtime_snapshot() 的 uploads 键形状（media_title/tmdb 解析复用
  downloader_view 同款函数）。

前端卡片（UploadProgressCard.vue）无新轮询、走 SSE，见 Vite 构建与
真机验证；本文件只覆盖后端。
"""

from __future__ import annotations

import importlib.util
import os
import sys
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__))))

from plugin_env import (
    ensure_package,
    install_app_mocks,
    install_core_delegation,
    load_module,
    set_media_type,
)

ensure_package("cloudsubscribex")
ensure_package("cloudsubscribex.core")

progress_module = load_module(
    "cloudsubscribex.core.upload_progress",
    "plugins.v3/cloudsubscribex/core/upload_progress.py",
)
sampler_module = load_module(
    "cloudsubscribex.core.upload_sampler",
    "plugins.v3/cloudsubscribex/core/upload_sampler.py",
)

UploadProgressSampler = sampler_module.UploadProgressSampler
build_upload_snapshot_entries = sampler_module.build_upload_snapshot_entries


def _pending_item(src_path, file_size, moved_at=None, with_organize=True):
    item = {
        "file_name": Path(src_path).name,
        "file_size": file_size,
    }
    if with_organize:
        item["mp_organize"] = {
            "src_path": src_path,
            "src_storage": "local",
            "file_name": Path(src_path).name,
        }
    if moved_at is not None:
        item["moved_at"] = moved_at
    return item


class _FakeOwner:
    def __init__(self, pending_items):
        self._pending_items = list(pending_items or [])
        self._sync_handler = SimpleNamespace(
            get_pending_finalize_tasks=lambda: list(self._pending_items)
        )
        self.mark_changed_calls = 0

    def _mark_runtime_changed(self):
        self.mark_changed_calls += 1


class _FakeClock:
    def __init__(self):
        self.now_value = 1000.0

    def now(self):
        return self.now_value

    def advance(self, seconds):
        self.now_value += float(seconds)


class UploadProgressRegistryTests(unittest.TestCase):
    def setUp(self):
        progress_module.clear_upload_progress()

    def tearDown(self):
        progress_module.clear_upload_progress()

    def test_report_and_snapshot_shape(self):
        progress_module.report("/downloads/剧 S01E01.mkv", "剧 S01E01.mkv", 1000, 250, 125.0)
        entries = progress_module.snapshot_upload_progress()
        self.assertEqual(len(entries), 1)
        entry = entries[0]
        self.assertEqual(entry["key"], "/downloads/剧 S01E01.mkv")
        self.assertEqual(entry["file_name"], "剧 S01E01.mkv")
        self.assertEqual(entry["total"], 1000)
        self.assertEqual(entry["uploaded"], 250)
        self.assertEqual(entry["speed"], 125.0)

    def test_report_keeps_previous_speed_when_none(self):
        progress_module.report("/downloads/a.mkv", "a.mkv", 1000, 100, 50.0)
        progress_module.report("/downloads/a.mkv", "a.mkv", 1000, 200, None)
        self.assertEqual(
            progress_module.snapshot_upload_progress()[0]["speed"], 50.0
        )

    def test_report_clamps_uploaded_to_total(self):
        progress_module.report("/downloads/a.mkv", "a.mkv", 1000, 1500, 10.0)
        self.assertEqual(
            progress_module.snapshot_upload_progress()[0]["uploaded"], 1000
        )

    def test_report_ignores_invalid_entries(self):
        progress_module.report("", "a.mkv", 1000, 100, 10.0)
        progress_module.report("/downloads/a.mkv", "", 1000, 100, 10.0)
        progress_module.report("/downloads/a.mkv", "a.mkv", 0, 100, 10.0)
        self.assertEqual(progress_module.snapshot_upload_progress(), [])

    def test_remove_and_heartbeat(self):
        progress_module.report("/downloads/a.mkv", "a.mkv", 1000, 100, 10.0)
        progress_module.heartbeat("/downloads/a.mkv")
        self.assertEqual(len(progress_module.snapshot_upload_progress()), 1)
        progress_module.remove("/downloads/a.mkv")
        self.assertEqual(progress_module.snapshot_upload_progress(), [])

    def test_snapshot_prunes_expired(self):
        progress_module.report("/downloads/a.mkv", "a.mkv", 1000, 100, 10.0)
        self.assertEqual(
            progress_module.snapshot_upload_progress(max_age_seconds=0), []
        )


class UploadSamplerTests(unittest.TestCase):
    def setUp(self):
        progress_module.clear_upload_progress()

    def tearDown(self):
        progress_module.clear_upload_progress()

    def _sampler(self, snapshots, clock=None):
        reader = lambda src_path: dict(snapshots.get(src_path) or {}) or None
        clock = clock or _FakeClock()
        return UploadProgressSampler(progress_reader=reader, monotonic=clock.now), clock

    def test_live_snapshot_reported_with_percent_uploaded(self):
        owner = _FakeOwner([_pending_item("/downloads/剧 S01E01.mkv", 1000)])
        sampler, _ = self._sampler({"/downloads/剧 S01E01.mkv": {"enable": True, "value": 50}})
        self.assertTrue(sampler.sample_once(owner))
        entries = progress_module.snapshot_upload_progress()
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["uploaded"], 500)
        # 首轮无速度基线，速度记 0，不瞎猜。
        self.assertEqual(entries[0]["speed"], 0.0)
        self.assertEqual(owner.mark_changed_calls, 1)

    def test_speed_derived_from_two_samples(self):
        owner = _FakeOwner([_pending_item("/downloads/剧 S01E01.mkv", 1000)])
        sampler, clock = self._sampler(
            {"/downloads/剧 S01E01.mkv": {"enable": True, "value": 50}}
        )
        sampler.sample_once(owner)
        sampler._progress_reader = lambda src_path: {"enable": True, "value": 75}
        clock.advance(2.0)
        self.assertTrue(sampler.sample_once(owner))
        entries = progress_module.snapshot_upload_progress()
        # (750-500) / 2 秒 = 125 B/s。
        self.assertEqual(entries[0]["uploaded"], 750)
        self.assertAlmostEqual(entries[0]["speed"], 125.0)

    def test_rapid_upload_without_snapshot_not_shown(self):
        """秒传：从未出现进度快照，不进卡片。"""
        owner = _FakeOwner([_pending_item("/downloads/剧 S01E01.mkv", 1000)])
        sampler, _ = self._sampler({})
        self.assertFalse(sampler.sample_once(owner))
        self.assertEqual(progress_module.snapshot_upload_progress(), [])
        self.assertEqual(owner.mark_changed_calls, 0)

    def test_terminal_snapshot_residue_not_shown(self):
        """终态残留（enable=False / value=100）不进卡片。

        enable=False + value<100 也要排除：end(value=None) 会保留
        当时的百分比并关掉 enable，这种残留不是在传。
        """
        owner = _FakeOwner([_pending_item("/downloads/剧 S01E01.mkv", 1000)])
        for snapshot in (
            {"enable": False, "value": 100},
            {"enable": True, "value": 100},
            {"enable": False, "value": 50},
        ):
            progress_module.clear_upload_progress()
            sampler, _ = self._sampler({"/downloads/剧 S01E01.mkv": snapshot})
            self.assertFalse(sampler.sample_once(owner))
            self.assertEqual(progress_module.snapshot_upload_progress(), [])

    def test_moved_and_unorganized_items_skipped(self):
        owner = _FakeOwner([
            _pending_item("/downloads/已入库.mkv", 1000, moved_at=1234567890),
            _pending_item("/downloads/无身份.mkv", 1000, with_organize=False),
        ])
        sampler, _ = self._sampler({
            "/downloads/已入库.mkv": {"enable": True, "value": 50},
            "/downloads/无身份.mkv": {"enable": True, "value": 50},
        })
        self.assertFalse(sampler.sample_once(owner))
        self.assertEqual(progress_module.snapshot_upload_progress(), [])

    def test_stale_entry_removed_when_no_longer_uploading(self):
        owner = _FakeOwner([_pending_item("/downloads/剧 S01E01.mkv", 1000)])
        sampler, _ = self._sampler({"/downloads/剧 S01E01.mkv": {"enable": True, "value": 50}})
        self.assertTrue(sampler.sample_once(owner))
        # 下一轮 pending 已出队（文件已入库）：条目清掉、推 SSE。
        owner._pending_items = []
        self.assertTrue(sampler.sample_once(owner))
        self.assertEqual(progress_module.snapshot_upload_progress(), [])

    def test_no_handler_never_raises(self):
        owner = SimpleNamespace(_sync_handler=None)
        sampler, _ = self._sampler({})
        self.assertFalse(sampler.sample_once(owner))
        self.assertFalse(sampler.sample_once(None))

    def test_md5_key_matches_real_mp_core_hashutils(self):
        """快照键锁定：md5(src_path) 与 MP 核心 HashUtils.md5 同值。"""
        core_path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "..", "moviepilot-core", "app", "foundation", "crypto.py",
        )
        core_path = os.path.normpath(core_path)
        spec = importlib.util.spec_from_file_location(
            "mp_core_crypto_real", core_path
        )
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        for src_path in (
            "/downloads/丢失的圣诞礼物 (2026).2160p.HDR10.H265.DDP 5.1 Atmos.mkv",
            "/downloads/剧 S01E01.mkv",
        ):
            self.assertEqual(
                sampler_module._md5_path(src_path),
                module.HashUtils.md5(src_path),
            )


class BuildUploadSnapshotTests(unittest.TestCase):
    def setUp(self):
        progress_module.clear_upload_progress()

    def tearDown(self):
        progress_module.clear_upload_progress()

    def test_entries_shape_with_media_parsing(self):
        progress_module.report(
            "/downloads/克拉拉与太阳 (2026).2160p.HDR DV.H265.DDP 5.1 {tmdb-858035}.mkv",
            "克拉拉与太阳 (2026).2160p.HDR DV.H265.DDP 5.1 {tmdb-858035}.mkv",
            20530000000, 10265000000, 8388608.0,
        )
        uploads = build_upload_snapshot_entries()
        self.assertEqual(len(uploads), 1)
        item = uploads[0]
        self.assertEqual(item["file_name"], "克拉拉与太阳 (2026).2160p.HDR DV.H265.DDP 5.1 {tmdb-858035}.mkv")
        self.assertEqual(item["media_title"], "克拉拉与太阳 (2026).2160p.HDR DV.H265.DDP 5.1")
        self.assertEqual(item["tmdb_id"], 858035)
        self.assertEqual(item["total"], 20530000000)
        self.assertEqual(item["uploaded"], 10265000000)
        self.assertEqual(item["speed"], 8388608.0)
        self.assertEqual(item["progress"], 50.0)

    def test_empty_registry_returns_empty_list(self):
        self.assertEqual(build_upload_snapshot_entries(), [])


class RuntimeSnapshotUploadsTests(unittest.TestCase):
    """_runtime_snapshot() 的 uploads 键（真实 SyncRuntimeService）。"""

    def setUp(self):
        progress_module.clear_upload_progress()
        install_app_mocks(
            "app.core", "app.core.config", "app.log", "app.schemas.types",
            "apscheduler", "apscheduler.schedulers",
            "apscheduler.schedulers.background",
            "apscheduler.triggers", "apscheduler.triggers.interval", "pytz",
            "cloudsubscribex", "cloudsubscribex.core",
            "cloudsubscribex.core.services",
        )
        install_core_delegation()
        set_media_type(movie="电影", tv="电视剧")
        self._runtime = load_module(
            "cloudsubscribex.core.services.runtime",
            "plugins.v3/cloudsubscribex/core/services/runtime.py",
        )

    def tearDown(self):
        progress_module.clear_upload_progress()

    def _service(self):
        owner = SimpleNamespace(
            _sync_tasks={},
            _sync_tasks_lock=threading.RLock(),
            _sync_handler=SimpleNamespace(
                subscription_budget_key=lambda sub: "budget-key-1",
                _strm_generate_enabled=False,
                _metadata_scraper=None,
                _local_resource_path=None,
                get_pending_finalize_tasks=lambda: [],
            ),
            _runtime_revision_lock=threading.RLock(),
            _runtime_revision=0,
            _history_revision=0,
            _transfer_service=None,
            _task_local=None,
            _sync_status="idle",
            _sync_task_text="",
            _sync_progress=0,
            _sync_context={},
            _cloud_drive=None,
        )
        return self._runtime.SyncRuntimeService(owner)

    def test_snapshot_includes_live_uploads(self):
        progress_module.report(
            "/downloads/剧 S01E01.mkv", "剧 S01E01.mkv", 1000, 400, 100.0
        )
        snapshot = self._service()._runtime_snapshot()
        self.assertIn("uploads", snapshot)
        self.assertEqual(len(snapshot["uploads"]), 1)
        self.assertEqual(snapshot["uploads"][0]["media_title"], "剧 S01E01")
        self.assertEqual(snapshot["uploads"][0]["progress"], 40.0)

    def test_snapshot_uploads_empty_without_entries(self):
        snapshot = self._service()._runtime_snapshot()
        self.assertEqual(snapshot.get("uploads"), [])


if __name__ == "__main__":
    unittest.main()
