"""3.9.15-dev.17：下载管理页查询状态归一化 + 整理中任务不上下载页。

回归背景（Howard 2026-12-09 10:10/10:16）：
- MP 核心传来的是 TorrentStatus.DOWNLOADING，值是中文“下载中”；
  旧代码只做 ``.lower()``，匹配不到任何查询态，过滤失效，已完成/
  已暂停全漏进下载中列表。
- 整理中的父任务（MP 整理中、95% 假进度）不属于下载页：Howard 定
  下载页只显示真正正在下载的。

本文件用 MP 核心的真实 TorrentStatus / TorrentQueryStatus 枚举
（~/workspace/moviepilot-core/app/schemas/types.py 直接加载，
不用测试桩枚举——桩枚举测不出“中文值”这个根因）。
"""

from __future__ import annotations

import importlib.util
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__))))

from plugin_env import load_module

_view = load_module(
    "cloudsubscribex.core.downloader_view",
    "plugins.v3/cloudsubscribex/core/downloader_view.py",
)


def _load_mp_core_types():
    """加载 MP 核心的真实枚举模块（只依赖 pydantic，与插件桩无关）。"""
    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    types_path = os.path.join(
        os.path.dirname(project_root),
        "moviepilot-core",
        "app",
        "schemas",
        "types.py",
    )
    if not os.path.isfile(types_path):
        raise unittest.SkipTest(
            f"MP 核心源码不在 {types_path}，无法用真实枚举回归"
        )
    spec = importlib.util.spec_from_file_location(
        "mp_core_types_real", types_path
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_MP_TYPES = _load_mp_core_types()
TorrentStatus = _MP_TYPES.TorrentStatus
TorrentQueryStatus = _MP_TYPES.TorrentQueryStatus


class _Torrent:
    """桩 DownloaderTorrent：按传入字段存属性。"""

    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)


# 真正在下的任务：status downloading、transfer_phase downloading。
DOWNLOADING = {
    "id": "subscribe:1",
    "title": "多喜一家人",
    "media_type": "电视剧",
    "season": 1,
    "target_episodes": [31],
    "status": "downloading",
    "phase": "正在下载",
    "transfer_phase": "downloading",
    "progress": 50,
    "transferred": 500,
    "total": 1000,
    "downloaded_bytes": 500,
    "uploaded_bytes": 0,
    "download_speed_bytes_per_second": 1048576,
}

# 已完成：status completed、进度 100。
COMPLETED = {
    "id": "subscribe:2",
    "title": "饥饿游戏：收获日出",
    "media_type": "电影",
    "status": "completed",
    "phase": "已转存 1 个文件",
    "progress": 100,
    "transferred": 1000,
    "total": 1000,
    "downloaded_bytes": 1000,
    "uploaded_bytes": 1000,
}

# 已暂停：status stopped → 下载页画成 paused。
PAUSED = {
    "id": "subscribe:3",
    "title": "傲慢与偏见",
    "media_type": "电视剧",
    "season": 1,
    "target_episodes": [1],
    "status": "stopped",
    "phase": "已暂停",
    "transfer_phase": "downloading",
    "progress": 30,
    "transferred": 300,
    "total": 1000,
    "downloaded_bytes": 300,
    "uploaded_bytes": 0,
}

# 整理中：transferring + transfer_phase organizing，95% 假进度
#（2026-12-09 饥饿游戏那张卡的形态：已下完在 MP 整理，不应再上下载页）。
ORGANIZING = {
    "id": "subscribe:4",
    "title": "克拉拉与太阳",
    "media_type": "电影",
    "status": "transferring",
    "phase": "MP 整理中",
    "transfer_phase": "organizing",
    "progress": 95,
    "transferred": 20000,
    "total": 20000,
    "downloaded_bytes": 20000,
    "uploaded_bytes": 0,
}

# 进行中的 115 上传合成卡：transfer_phase uploading，不属于整理中。
UPLOADING = {
    "id": "upload:abc123",
    "title": "克拉拉与太阳 (2026).mkv · 12000/20000MB",
    "media_title": "克拉拉与太阳",
    "media_type": "电影",
    "status": "transferring",
    "transfer_phase": "uploading",
    "total": 20000,
    "uploaded_bytes": 12000,
    "upload_speed_bytes_per_second": 1048576,
}

ALL_TASKS = [DOWNLOADING, COMPLETED, PAUSED, ORGANIZING, UPLOADING]


class DownloaderQueryTests(unittest.TestCase):
    def test_real_enums_have_chinese_values(self):
        # 先锁住根因的前提：MP 核心的枚举值确实是中文。
        self.assertEqual(TorrentStatus.DOWNLOADING.value, "下载中")
        self.assertEqual(TorrentStatus.TRANSFER.value, "可转移")
        self.assertEqual(TorrentQueryStatus.DOWNLOADING.value, "downloading")
        self.assertEqual(TorrentQueryStatus.PAUSED.value, "paused")

    def test_chinese_downloading_enum_filters(self):
        # MP 下载页默认就是这么查的：旧代码返回全部 5 张卡，新代码只剩 2 张。
        rows = _view.project_tasks(
            ALL_TASKS, status=TorrentStatus.DOWNLOADING, torrent_cls=_Torrent
        )
        ids = {row.hash for row in rows}
        self.assertEqual(
            ids,
            {
                _view.task_hash("subscribe:1"),
                _view.task_hash("upload:abc123"),
            },
        )

    def test_chinese_downloading_string_filters(self):
        rows = _view.project_tasks(
            ALL_TASKS, status="下载中", torrent_cls=_Torrent
        )
        ids = {row.hash for row in rows}
        self.assertEqual(
            ids,
            {
                _view.task_hash("subscribe:1"),
                _view.task_hash("upload:abc123"),
            },
        )

    def test_english_downloading_still_works(self):
        rows = _view.project_tasks(
            ALL_TASKS, status="downloading", torrent_cls=_Torrent
        )
        ids = {row.hash for row in rows}
        self.assertEqual(
            ids,
            {
                _view.task_hash("subscribe:1"),
                _view.task_hash("upload:abc123"),
            },
        )

    def test_query_enum_paused(self):
        rows = _view.project_tasks(
            ALL_TASKS, status=TorrentQueryStatus.PAUSED, torrent_cls=_Torrent
        )
        self.assertEqual(
            [row.hash for row in rows], [_view.task_hash("subscribe:3")]
        )

    def test_transfer_enum_returns_only_completed(self):
        rows = _view.project_tasks(
            ALL_TASKS, status=TorrentStatus.TRANSFER, torrent_cls=_Torrent
        )
        self.assertEqual(
            [row.hash for row in rows], [_view.task_hash("subscribe:2")]
        )

    def test_completed_enum(self):
        rows = _view.project_tasks(
            ALL_TASKS, status=TorrentQueryStatus.COMPLETED, torrent_cls=_Torrent
        )
        self.assertEqual(
            [row.hash for row in rows], [_view.task_hash("subscribe:2")]
        )

    def test_organizing_parent_excluded_from_downloading(self):
        rows = _view.project_tasks(
            [ORGANIZING],
            status=TorrentStatus.DOWNLOADING,
            torrent_cls=_Torrent,
        )
        self.assertEqual(rows, [])

    def test_organizing_parent_excluded_from_all(self):
        rows = _view.project_tasks(
            [ORGANIZING], status=None, torrent_cls=_Torrent
        )
        self.assertEqual(rows, [])

    def test_unknown_status_falls_back_to_all(self):
        rows = _view.project_tasks(
            ALL_TASKS, status="nonsense", torrent_cls=_Torrent
        )
        ids = {row.hash for row in rows}
        self.assertEqual(
            ids,
            {
                _view.task_hash("subscribe:1"),
                _view.task_hash("subscribe:2"),
                _view.task_hash("subscribe:3"),
                _view.task_hash("upload:abc123"),
            },
        )

    def test_normalize_query_status(self):
        self.assertEqual(
            _view.normalize_query_status(TorrentStatus.DOWNLOADING),
            "downloading",
        )
        self.assertEqual(
            _view.normalize_query_status(TorrentStatus.TRANSFER), "transfer"
        )
        self.assertEqual(_view.normalize_query_status("已完成"), "completed")
        self.assertEqual(_view.normalize_query_status("已暂停"), "paused")
        self.assertEqual(_view.normalize_query_status(""), "all")
        self.assertEqual(_view.normalize_query_status(None), "all")
        self.assertEqual(_view.normalize_query_status("???"), "all")


if __name__ == "__main__":
    unittest.main()
