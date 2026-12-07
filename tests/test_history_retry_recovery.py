"""历史记录重试「转存已成功但记录卡在失败」的回归测试。

复现现场（2026-10-09 只要活下去 14.7GB 跨盘转存）：

* 22:14 本地中继传输**成功**后，``retry_history_record`` 在装饰性元数据更新处抛出
  ``NameError: name 'target_subscribe' is not defined``，崩溃发生在写入
  ``finalize_key`` 之前；
* 记录因此既没关联后处理任务、也没刷新状态，后处理完成后找不到记录，
  只能「放弃写入终态」，用户在历史里看到的是「失败」。

本测试锁定两点：成功路径必须把 ``finalize_key``/状态先落定，且装饰性字段异常
不得再让整条重试失败。
"""

import sys
import unittest
from unittest.mock import MagicMock, patch

from plugin_env import (
    OwnerDelegator,
    install_app_mocks,
    load_module,
    set_media_type,
)

install_app_mocks(
    "app.core", "app.core.context", "app.core.metainfo", "app.db",
    "app.db.subscribe_oper", "app.utils", "app.utils.string",
    "cloudsubscribex", "cloudsubscribex.core", "cloudsubscribex.core.media",
    "cloudsubscribex.handlers", "cloudsubscribex.subscribe.engine",
)
set_media_type(movie="电影", tv="电视剧")
sys.modules["cloudsubscribex.core"].OwnerDelegator = OwnerDelegator
sys.modules["cloudsubscribex.core"].CloudFile = MagicMock()
sys.modules["cloudsubscribex.core"].CloudDriveCapability = MagicMock()

HistoryRetryService = load_module(
    "cloudsubscribex.subscribe.engine.retry",
    "plugins.v3/cloudsubscribex/subscribe/engine/retry.py",
).HistoryRetryService

RECORD_TIME = "2026-10-09 21:26:34"
SHARE_URL = "https://pan.quark.cn/s/4df950a3b4b6"
RECORD_FILE = "只要活下去 (2026) - 2160p.mkv"
TARGET_NAME = "只要活下去 (2026) - 2160p.mkv"
CLOUD_DIR = "/Alist/影视/moviepilot/媒体库/电影/外语电影/只要活下去 (2026)"


class HistoryRetryRecoveryTest(unittest.TestCase):
    """跨盘转存成功后的终态关联必须早于装饰性字段更新。"""

    def setUp(self):
        self.owner = MagicMock()
        self.mediainfo = MagicMock()
        self.mediainfo.tmdb_id = 1458857
        self.mediainfo.type = "电影"
        self.mediainfo.title = "只要活下去"
        self.mediainfo.year = "2026"
        self.mediainfo.get_poster_image.return_value = "https://img/x.jpg"
        self.record = {
            "time": RECORD_TIME,
            "share_url": SHARE_URL,
            "file_name": RECORD_FILE,
            "source_file_name": "Doing.Life.2026.2160p.mkv",
            "source_sha1": "abc123",
            "file_size": 1024,
            "status": "失败",
            "failure_reason": "重试转存失败",
            "transfer_mode": "cross",
            "source_drive_key": "quark",
            "target_drive_key": "115",
        }
        self.owner._get_data.return_value = [self.record]
        self.owner._cloud_drive.key = "115"
        self.owner._cloud_transfer_path = "/Alist/影视/moviepilot/转存"
        self.owner._cloud_query.find_file.return_value = None
        self.owner._cross_transfer_manager.cache_info.return_value = {}
        self.owner.transfer_ops._transfer_file.return_value = True
        # 1.10.7：重试会先读本次尝试记下来的失败原因；真实现返回 str，
        # 没记下来时返回 ""，这里按真实行为配桩，否则 MagicMock 的
        # 返回值会被当成原因写进记录。
        self.owner.transfer_ops._transfer_failure_reason.return_value = ""
        self.owner.strm_ops._generate_or_queue_strm.return_value = (
            None, "pending-key-1",
        )
        # v3：调用点改从 owner 本类取，组件桩要挂到同一入口。
        self.owner._generate_or_queue_strm = self.owner.strm_ops._generate_or_queue_strm
        self.owner._is_ed2k_url.return_value = False
        self.owner._share_transfer.check_share_status.return_value.is_valid = True
        self.owner._share_transfer.list_share_files.return_value = []
        self.retry_context = {
            "subscribe": None,
            "mediainfo": self.mediainfo,
            "season": 1,
            "episode": None,
            "cloud_dir": CLOUD_DIR,
            "target_name": TARGET_NAME,
        }
        self.share_file = {
            "id": "file-id-1",
            "name": "Doing.Life.2026.2160p.mkv",
            "size": 1024,
            "sha1": "abc123",
        }
        self.service = HistoryRetryService(self.owner)

    def _retry(self):
        # 上下文还原与分享文件定位属于另外的职责链，这里替换为固定结果，
        # 专注验证「转存成功后」的终态处理
        # v1.13.3：重试入口只查重试索引，不再扫 _get_data("history")，
        # 查找入口也一并钉死。
        with patch.object(
            HistoryRetryService,
            "_find_history_record",
            return_value=self.record,
        ), patch.object(
            HistoryRetryService,
            "_resolve_history_retry_context",
            return_value=self.retry_context,
        ), patch.object(
            HistoryRetryService,
            "_find_share_file_for_history",
            return_value=self.share_file,
        ):
            return self.service.retry_history_record(
                RECORD_TIME, SHARE_URL, RECORD_FILE, force=True
            )

    def test_success_path_links_finalize_key_before_decorating(self):
        """回归：转存成功后必须写入 finalize_key 并置处理中（此前抛 NameError）。"""
        result = self._retry()

        self.assertEqual("pending-key-1", result["pending_key"])
        self.assertEqual("处理中", result["status"])
        self.assertEqual("pending-key-1", self.record["finalize_key"])
        self.assertEqual("处理中", self.record["status"])
        self.assertEqual(TARGET_NAME, self.record["file_name"])
        self.assertNotIn("failure_reason", self.record)
        # v1.13.3：终态不再经 append_history_records 回写 history，
        # 而是写重试索引——后处理跟进中的行以“处理中”留在索引里。
        self.owner.append_history_records.assert_not_called()
        repo = self.owner._get_data_store.return_value.repositories.retry_index
        repo.upsert_row.assert_called()
        last_row = repo.upsert_row.call_args.args[0]
        self.assertEqual(last_row["status"], "处理中")
        self.assertEqual(last_row["finalize_key"], "pending-key-1")

    def test_decorative_metadata_failure_keeps_terminal_link(self):
        """回归：标题/封面等装饰性更新异常不得让整条重试失败。"""
        self.mediainfo.get_poster_image.side_effect = RuntimeError("海报解析失败")

        result = self._retry()

        self.assertEqual("处理中", result["status"])
        self.assertEqual("pending-key-1", self.record["finalize_key"])

    def test_missing_source_file_still_reports_failure(self):
        """转存本身失败时仍要写回失败原因，不能因为顺序调整而丢掉。"""
        self.owner.transfer_ops._transfer_file.return_value = False

        with self.assertRaises(RuntimeError):
            self._retry()

        self.assertEqual("失败", self.record["status"])
        self.assertEqual("重试转存失败", self.record["failure_reason"])

    def test_retry_prefers_fresh_transfer_failure_reason(self):
        """1.10.7：本次尝试记下来的新原因优先于记录上残留的旧原因。"""
        self.owner.transfer_ops._transfer_file.return_value = False
        self.owner.transfer_ops._transfer_failure_reason.return_value = (
            "秒传未命中且普通上传失败：115 open api 429"
        )

        with self.assertRaises(RuntimeError) as caught:
            self._retry()

        self.assertEqual("失败", self.record["status"])
        self.assertEqual(
            "秒传未命中且普通上传失败：115 open api 429",
            self.record["failure_reason"],
        )
        self.assertEqual(
            "秒传未命中且普通上传失败：115 open api 429",
            str(caught.exception),
        )


if __name__ == "__main__":
    unittest.main()


class HistoryRetryExistingEpisodeTest(unittest.TestCase):
    """目标季目录已有同集文件时，重试必须复用而不是再走失效分享。"""

    RECORD_FILE = "玉簟秋 - S01E04 - 第4集.mkv"
    TARGET_NAME = "玉簟秋 - S01E04 - 第4集.mkv"
    CLOUD_DIR = "/Alist/影视/moviepilot/媒体库/剧集/国产剧/玉簟秋 (2026) {tmdb-304452}/Season 1"

    def setUp(self):
        from types import SimpleNamespace

        self.SimpleNamespace = SimpleNamespace
        self.owner = MagicMock()
        self.mediainfo = MagicMock()
        self.mediainfo.tmdb_id = 304452
        self.mediainfo.type = "电视剧"
        self.mediainfo.title = "玉簟秋"
        self.mediainfo.year = "2026"
        self.mediainfo.get_poster_image.return_value = ""
        self.record = {
            "time": "2026-10-19 23:15:44",
            "share_url": "https://pan.quark.cn/s/8106df93bcf2",
            "file_name": self.RECORD_FILE,
            "source_file_name": "S01E04 - 第 4 集 - 2160p WEB-DL H265 AAC.mkv",
            "source_sha1": "",
            "file_size": 2588541913,
            "status": "失败",
            "failure_reason": "夸克网盘分享链接无效：好友已取消了分享",
            "transfer_mode": "cross",
            "source_drive_key": "quark",
            "target_drive_key": "115",
            "type": "电视剧",
            "season": 1,
            "episode": 4,
            "title": "玉簟秋",
            "year": "2026",
        }
        self.owner._get_data.return_value = [self.record]
        self.owner._cloud_drive.key = "115"
        self.owner._cloud_transfer_path = "/Alist/影视/moviepilot/转存"
        self.owner._cloud_query.find_file.return_value = None
        self.owner._cloud_query.list_files_recursive.return_value = []
        self.owner._cross_transfer_manager.cache_info.return_value = {}
        self.owner.strm_ops._generate_or_queue_strm.return_value = (
            "/tmp/玉簟秋.strm", "",
        )
        self.owner._generate_or_queue_strm = self.owner.strm_ops._generate_or_queue_strm
        self.owner._is_ed2k_url.return_value = False
        self.retry_context = {
            "subscribe": None,
            "mediainfo": self.mediainfo,
            "season": 1,
            "episode": 4,
            "cloud_dir": self.CLOUD_DIR,
            "target_name": self.TARGET_NAME,
        }
        self.service = HistoryRetryService(self.owner)

    def _episode_file(self, name, size):
        return self.SimpleNamespace(name=name, size=size, is_directory=False)

    def _retry(self):
        # v1.13.3：重试入口只查重试索引，不再扫 _get_data("history")，
        # 查找入口直接钉死本条记录。
        with patch.object(
            HistoryRetryService,
            "_find_history_record",
            return_value=self.record,
        ), patch.object(
            HistoryRetryService,
            "_resolve_history_retry_context",
            return_value=self.retry_context,
        ):
            return self.service.retry_history_record(
                self.record["time"],
                self.record["share_url"],
                self.record["file_name"],
                force=True,
            )

    def test_same_episode_with_2160p_suffix_is_reused(self):
        """实际文件多了 .2160p 后缀，精确名不中也要按季集命中。"""
        self.owner._cloud_query.list_files_recursive.return_value = [
            self._episode_file("玉簟秋 - S01E04 - 第4集.2160p.mkv", 1809965794),
        ]

        result = self._retry()

        self.assertEqual("成功", result["status"])
        self.assertEqual(
            "玉簟秋 - S01E04 - 第4集.2160p.mkv", self.record["file_name"]
        )
        self.assertEqual("episode_match", self.record["landed_reason"])
        self.assertTrue(self.record["retry_reused_existing"])
        self.owner._transfer_file.assert_not_called()
        self.owner._share_transfer.check_share_status.assert_not_called()

    def test_same_episode_iso_is_reused(self):
        """库内是 ISO 原盘、历史是 MKV 时同样按同集处理。"""
        self.owner._cloud_query.list_files_recursive.return_value = [
            self._episode_file("玉簟秋 - S01E04 - 第4集.iso", 3858965321),
        ]

        result = self._retry()

        self.assertEqual("成功", result["status"])
        self.assertEqual(
            "玉簟秋 - S01E04 - 第4集.iso", self.record["file_name"]
        )
        self.owner._transfer_file.assert_not_called()
        self.owner._share_transfer.check_share_status.assert_not_called()

    def test_other_episode_does_not_count_as_existing(self):
        """只有别的集数时必须继续走分享校验，不能误判为已存在。"""
        self.record["transfer_mode"] = ""
        self.owner._cloud_query.list_files_recursive.return_value = [
            self._episode_file("玉簟秋 - S01E05 - 第5集.iso", 3965982456),
        ]
        self.owner._share_transfer.check_share_status.return_value.is_valid = False
        self.owner._share_transfer.check_share_status.return_value.status_text = "好友已取消了分享"

        with self.assertRaises(ValueError):
            self._retry()

        self.owner._share_transfer.check_share_status.assert_called_once()
        self.owner._transfer_file.assert_not_called()

class HistoryRetryInflightTests(unittest.TestCase):
    """1.10.10：清扫器靠在飞集合判断重试线程是否还活着。"""

    def test_inflight_key_tracks_running_retry(self):
        service = HistoryRetryService.__new__(HistoryRetryService)
        record = {
            "time": RECORD_TIME,
            "share_url": SHARE_URL,
            "file_name": RECORD_FILE,
        }
        # 注意：全量运行时别的测试文件可能又加载过一次 retry 模块，
        # sys.modules 里的不一定是本类定义所在的那个；直接取方法
        # __globals__ 里的集合才是该方法真正读的那一份。
        inflight = HistoryRetryService._history_retry_is_inflight.__globals__[
            "_retry_inflight_keys"
        ]
        key = HistoryRetryService._history_retry_key(
            RECORD_TIME, SHARE_URL, RECORD_FILE,
        )
        self.assertFalse(service._history_retry_is_inflight(record))
        inflight.add(key)
        try:
            self.assertTrue(service._history_retry_is_inflight(record))
        finally:
            inflight.discard(key)
        self.assertFalse(service._history_retry_is_inflight(record))
