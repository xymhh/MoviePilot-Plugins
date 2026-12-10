"""回归：三大问题加固的静态/行为断言。

用源码断言是因为这些集成路径依赖 MoviePilot 运行时；真正的网络/浏览器
行为由真机验证。这里锁住容易回退的关键点。
"""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
PKG = ROOT / "plugins.v3" / "cloudsubscribex"


class ThreeIssuesHardeningTests(unittest.TestCase):
    def test_backpressure_follows_organize_flag(self):
        text = (PKG / "bootstrap" / "service_init.py").read_text(encoding="utf-8")
        self.assertIn(
            'lambda: bool(getattr(self, "_organize_after_transfer", True))',
            text,
        )
        self.assertNotIn(
            "lambda: bool(getattr(self, \"_organize_after_upload\", False))",
            text,
        )

    def test_transfer_wait_has_timeout_and_disk_guard(self):
        ops = (PKG / "transfer_engine" / "transfer_ops.py").read_text(encoding="utf-8")
        svc = (PKG / "transfer_engine" / "service.py").read_text(encoding="utf-8")
        self.assertIn("TRANSFER_WAIT_TIMEOUT_SECONDS = 45 * 60", ops)
        self.assertIn("MIN_FREE_DOWNLOAD_BYTES = 10 * 1024 * 1024 * 1024", ops)
        self.assertIn("has_space, space_reason = self._download_dir_has_space(download_dir)", ops)
        self.assertIn("timeout=TRANSFER_WAIT_TIMEOUT_SECONDS", ops)
        self.assertIn("timeout: Optional[float] = None", svc)
        self.assertIn("等待任务终态超时", svc)

    def test_strm_cleanup_is_per_completed_pair(self):
        text = (PKG / "strm" / "service.py").read_text(encoding="utf-8")
        self.assertIn("completed_pairs = []", text)
        self.assertIn("for local_root, cloud_root in completed_pairs", text)
        self.assertIn("expected_local = [", text)

    def test_emby_status_self_check(self):
        text = (PKG / "emby" / "proxy.py").read_text(encoding="utf-8")
        self.assertIn('def _self_check(self)', text)
        self.assertIn("path_mappings_configured", text)
        self.assertIn("cloud_drive_available", text)

class StrmCleanupHardeningTests(unittest.TestCase):
    def test_cleanup_confirm_mode_exists(self):
        settings = (PKG / "bootstrap" / "settings.py").read_text(encoding="utf-8")
        config = (PKG / "core" / "config.py").read_text(encoding="utf-8")
        service = (PKG / "strm" / "service.py").read_text(encoding="utf-8")
        exporter = (ROOT / "plugins.v3/cloudsubscribex/utils/strm_export.py").read_text(encoding="utf-8")
        registration = (PKG / "core" / "api" / "registration.py").read_text(encoding="utf-8")
        self.assertIn("strm_full_sync_cleanup_confirm_mode", settings)
        self.assertIn("strm_full_sync_cleanup_confirm_mode", config)
        self.assertIn("cleanup_confirm_mode", service)
        self.assertIn("dry_run: bool = False", exporter)
        self.assertIn("/strm_cleanup/pending", registration)
        self.assertIn("/strm_cleanup/execute", registration)
        self.assertIn("/strm_cleanup/cancel", registration)

class CompanionAudioHardeningTests(unittest.TestCase):
    def test_audio_companion_extensions_and_records(self):
        parser = (PKG / "utils" / "file_parser.py").read_text(encoding="utf-8")
        subtitles = (PKG / "subscribe" / "engine" / "subtitles.py").read_text(encoding="utf-8")
        organize = (PKG / "subscribe" / "engine" / "postprocess_organize.py").read_text(encoding="utf-8")
        self.assertIn("DEFAULT_AUDIO_EXTENSIONS", parser)
        self.assertIn("def is_audio", parser)
        self.assertIn("def _companion_media_files", subtitles)
        self.assertIn('"companion_kind"', subtitles)
        self.assertIn("外置音轨不需要下载内容识别语言", subtitles)
        self.assertIn("companion_failures", organize)

class OrganizeSkipHardeningTests(unittest.TestCase):
    def test_stale_history_and_media_guard_fixed(self):
        mp = (PKG / "library" / "mp_organize.py").read_text(encoding="utf-8")
        ops = (PKG / "transfer_engine" / "transfer_ops.py").read_text(encoding="utf-8")
        self.assertIn("_clear_stale_success_history", mp)
        self.assertIn('get_success_by_src(local_path, storage="local")', mp)
        self.assertIn("oper.delete(history_id)", mp)
        self.assertIn("_current_season_episode_numbers", ops)
        self.assertIn("episode_no in library_episodes", ops)
        self.assertIn("self._current_season_episode_numbers(versions, episode_no)", ops)

class EmbyPathFallbackTests(unittest.TestCase):
    def test_proxy_has_suffix_alignment_fallback(self):
        text = (PKG / "emby" / "proxy.py").read_text(encoding="utf-8")
        self.assertIn("def _localize_strm_path", text)
        self.assertIn("local_path = self._localize_strm_path(emby_path)", text)
        self.assertIn("路径尾部对齐命中", text)
        self.assertIn("local_root_configured", text)


if __name__ == "__main__":
    unittest.main()
