"""Gopeed 第 2 步：多分享拆包选集纯函数单测。

覆盖任务书 R1.2/R1.3 与已拍板的开放决策：4K 1-8 + 1080P 9-12、
同集跨分享取最大、空输入、未识别清单、t:/n: 命名空间不碰撞、
特别篇另放、平局留先解析到的。
"""

import os
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock

from plugin_env import ensure_package, load_module, register_mock

current_dir = os.path.dirname(os.path.abspath(__file__))
project_root = os.path.dirname(current_dir)
plugins_v2_path = os.path.join(project_root, "plugins.v3")
if plugins_v2_path not in sys.path:
    sys.path.insert(0, plugins_v2_path)

register_mock("app.log", logger=MagicMock())

ensure_package("cloudsubscribex")
ensure_package("cloudsubscribex.domain")
share_unpack = load_module(
    "cloudsubscribex.domain.share_unpack",
    "plugins.v3/cloudsubscribex/domain/share_unpack.py",
)
unpack_shares = share_unpack.unpack_shares
group_selected_by_share = share_unpack.group_selected_by_share
parse_episode = share_unpack.parse_episode

GB = 1024 ** 3


def _file(name, size, file_id=""):
    return {"name": name, "size": size, "id": file_id}


def _share(files, share, tmdbid=None):
    entry = {"files": files, "share": share}
    if tmdbid is not None:
        entry["tmdbid"] = tmdbid
    return entry


class UnpackSharesTests(unittest.TestCase):
    def test_4k_first_8_plus_1080p_last_4(self):
        """4K 1-8 + 1080P 9-12：期望输出恰好是 4K 1-8 + 1080P 9-12。"""
        share_4k = _share(
            [
                _file(f"测试剧 S01E{ep:02d} 2160p WEB-DL.mkv", 8 * GB, f"4k-{ep}")
                for ep in range(1, 9)
            ],
            "share-4k",
            tmdbid=12345,
        )
        share_1080p = _share(
            [
                _file(f"测试剧 S01E{ep:02d} 1080p WEB-DL.mkv", 2 * GB, f"hd-{ep}")
                for ep in range(1, 13)
            ],
            "share-1080p",
            tmdbid=12345,
        )
        result = unpack_shares([share_4k, share_1080p])
        self.assertEqual(len(result.selected), 12)
        self.assertEqual(result.unrecognized, [])
        self.assertEqual(result.specials, [])
        by_episode = {item.episode: item for item in result.selected}
        for ep in range(1, 9):
            self.assertEqual(by_episode[ep].share, "share-4k")
            self.assertEqual(by_episode[ep].file_id, f"4k-{ep}")
            self.assertEqual(by_episode[ep].size, 8 * GB)
        for ep in range(9, 13):
            self.assertEqual(by_episode[ep].share, "share-1080p")
            self.assertEqual(by_episode[ep].file_id, f"hd-{ep}")
            self.assertEqual(by_episode[ep].size, 2 * GB)

    def test_same_episode_cross_share_largest_wins(self):
        """同集跨分享取最大；顺序反过来结果不变。"""
        small = _share(
            [_file("测试剧 S01E01 1080p.mkv", 2 * GB, "small")], "share-small", tmdbid=7
        )
        big = _share(
            [_file("测试剧 S01E01 2160p.mkv", 8 * GB, "big")], "share-big", tmdbid=7
        )
        first = unpack_shares([small, big])
        self.assertEqual(len(first.selected), 1)
        self.assertEqual(first.selected[0].file_id, "big")
        self.assertEqual(first.selected[0].share, "share-big")
        second = unpack_shares([big, small])
        self.assertEqual(len(second.selected), 1)
        self.assertEqual(second.selected[0].file_id, "big")

    def test_empty_input(self):
        for empty in ([], None, [{"files": [], "share": "x"}]):
            result = unpack_shares(empty)
            self.assertEqual(result.selected, [])
            self.assertEqual(result.unrecognized, [])
            self.assertEqual(result.specials, [])

    def test_unrecognized_files_listed_not_dropped(self):
        """解析不出季/集的文件进未识别清单，不参与选集也不静默丢弃。"""
        result = unpack_shares(
            [
                _share(
                    [
                        _file("测试剧 S01E01.mkv", 2 * GB, "ok"),
                        _file("花絮.mp4", 500, "featurette"),
                        _file("剧照.jpg", 100, "poster"),
                        _file("说明.txt", 10, "readme"),
                    ],
                    "share-a",
                    tmdbid=7,
                )
            ]
        )
        self.assertEqual([item.file_id for item in result.selected], ["ok"])
        self.assertEqual(
            [item.file_id for item in result.unrecognized],
            ["featurette", "poster", "readme"],
        )
        self.assertTrue(
            all(item.reason == "no-episode" for item in result.unrecognized)
        )
        self.assertEqual(result.specials, [])

    def test_ambiguous_title_without_tmdbid(self):
        """有集号但标题为空、又没有 tmdbid：标题歧义，进未识别清单。"""
        result = unpack_shares(
            [_share([_file("S01E01.mkv", 2 * GB, "bare")], "share-a")]
        )
        self.assertEqual(result.selected, [])
        self.assertEqual(len(result.unrecognized), 1)
        self.assertEqual(result.unrecognized[0].reason, "ambiguous-title")
        self.assertEqual(result.unrecognized[0].file_id, "bare")

    def test_bare_episode_with_tmdbid_is_selectable(self):
        """同一文件给了 tmdbid 就能按 t: 分组，不再算标题歧义。"""
        result = unpack_shares(
            [_share([_file("S01E01.mkv", 2 * GB, "bare")], "share-a", tmdbid=7)]
        )
        self.assertEqual(len(result.selected), 1)
        self.assertEqual(result.selected[0].group, "t:7")
        self.assertEqual(result.unrecognized, [])

    def test_namespaced_keys_never_collide(self):
        """同一归一化标题，有 tmdbid 与无 tmdbid 绝不能组到一起。"""
        with_id = _share(
            [_file("星辰变 S01E01.mkv", 5 * GB, "with-id")], "share-t", tmdbid=777
        )
        without_id = _share(
            [_file("星辰变 S01E01.mkv", 3 * GB, "without-id")], "share-n"
        )
        result = unpack_shares([with_id, without_id])
        self.assertEqual(len(result.selected), 2)
        groups = {item.file_id: item.group for item in result.selected}
        self.assertEqual(groups["with-id"], "t:777")
        self.assertEqual(groups["without-id"], "n:星辰变")
        self.assertEqual(result.unrecognized, [])

    def test_same_title_without_tmdbid_merges(self):
        """都没有 tmdbid 时同一归一化标题按 n: 分组，同集取最大。"""
        first = _share(
            [_file("星辰变 S01E01.mkv", 3 * GB, "a")], "share-a"
        )
        second = _share(
            [_file("星辰变 S01E01.mkv", 4 * GB, "b")], "share-b"
        )
        result = unpack_shares([first, second])
        self.assertEqual(len(result.selected), 1)
        self.assertEqual(result.selected[0].file_id, "b")
        self.assertEqual(result.selected[0].group, "n:星辰变")

    def test_specials_set_aside(self):
        """特别篇 / OVA（S00）不参与跨分享选集，单独保留。"""
        result = unpack_shares(
            [
                _share(
                    [
                        _file("测试剧 S01E01.mkv", 2 * GB, "ep1"),
                        _file("测试剧 S00E01 特别篇.mkv", 1 * GB, "sp1"),
                        _file("测试剧 S00E02 特别篇.mkv", 1 * GB, "sp2"),
                        _file("测试剧 S01E00.mkv", 1 * GB, "ep0"),
                    ],
                    "share-a",
                    tmdbid=7,
                )
            ]
        )
        self.assertEqual([item.file_id for item in result.selected], ["ep1"])
        self.assertEqual(
            [item.file_id for item in result.specials], ["sp1", "sp2", "ep0"]
        )
        self.assertEqual(result.unrecognized, [])

    def test_tie_keeps_first_parsed(self):
        """同集大小相等：留先解析到的那一个。"""
        first = _share([_file("测试剧 S01E01.mkv", 2 * GB, "first")], "share-a", tmdbid=7)
        second = _share([_file("测试剧 S01E01.mkv", 2 * GB, "second")], "share-b", tmdbid=7)
        result = unpack_shares([first, second])
        self.assertEqual(len(result.selected), 1)
        self.assertEqual(result.selected[0].file_id, "first")
        self.assertEqual(result.selected[0].share, "share-a")

    def test_group_selected_by_share(self):
        """选中结果能按来源分享分组，供第 3 步按分享回推 selectFiles。"""
        result = unpack_shares(
            [
                _share(
                    [_file("测试剧 S01E01.mkv", 8 * GB, "a1")], "share-a", tmdbid=7
                ),
                _share(
                    [_file("测试剧 S01E02.mkv", 8 * GB, "b2")], "share-b", tmdbid=7
                ),
            ]
        )
        grouped = group_selected_by_share(result)
        self.assertEqual(set(grouped), {"share-a", "share-b"})
        self.assertEqual([item.file_id for item in grouped["share-a"]], ["a1"])
        self.assertEqual([item.file_id for item in grouped["share-b"]], ["b2"])

    def test_chinese_episode_marker(self):
        """「第 N 集」中文集号：无季号时按第 1 季算。"""
        result = unpack_shares(
            [
                _share(
                    [_file("测试剧 第03集.mp4", 2 * GB, "ep3")], "share-a", tmdbid=7
                )
            ]
        )
        self.assertEqual(len(result.selected), 1)
        self.assertEqual(
            (result.selected[0].season, result.selected[0].episode), (1, 3)
        )

    def test_tmdb_tag_in_filename_as_fallback(self):
        """无任务上下文 tmdbid 时，文件名 {tmdb-} 标签当分组兜底。"""
        result = unpack_shares(
            [
                _share(
                    [_file("测试剧 S01E01 {tmdb-999}.mkv", 2 * GB, "tagged")],
                    "share-a",
                ),
                _share(
                    [_file("测试剧 S01E01.mkv", 3 * GB, "untagged")], "share-b"
                ),
            ]
        )
        self.assertEqual(len(result.selected), 2)
        groups = {item.file_id: item.group for item in result.selected}
        self.assertEqual(groups["tagged"], "t:999")
        self.assertEqual(groups["untagged"], "n:测试剧")

    def test_call_level_tmdbid_beats_filename_tag(self):
        """任务上下文 tmdbid 优先于文件名里的 {tmdb-} 标签。"""
        result = unpack_shares(
            [_share([_file("测试剧 S01E01 {tmdb-999}.mkv", 2 * GB, "f")], "share-a")],
            tmdbid=12345,
        )
        self.assertEqual(result.selected[0].group, "t:12345")

    def test_object_style_shares_and_files(self):
        """对象风格的分享条目与文件条目同样能拆包。"""
        share = SimpleNamespace(
            files=[SimpleNamespace(name="测试剧 S01E01.mkv", size=2 * GB, id="obj")],
            share="share-obj",
            tmdbid=7,
        )
        result = unpack_shares([share])
        self.assertEqual(len(result.selected), 1)
        self.assertEqual(result.selected[0].file_id, "obj")
        self.assertEqual(result.selected[0].share, "share-obj")

    def test_parse_episode(self):
        self.assertEqual(parse_episode("测试剧 S01E02 2160p.mkv"), ("测试剧", 1, 2))
        self.assertEqual(parse_episode("测试剧 第05集.mp4"), ("测试剧", 1, 5))
        self.assertEqual(parse_episode("测试剧 E07.mkv"), ("测试剧", 1, 7))
        self.assertEqual(parse_episode("测试剧 S00E01.mkv"), ("测试剧", 0, 1))
        self.assertIsNone(parse_episode("花絮.mp4"))
        self.assertIsNone(parse_episode(""))


if __name__ == "__main__":
    unittest.main()
