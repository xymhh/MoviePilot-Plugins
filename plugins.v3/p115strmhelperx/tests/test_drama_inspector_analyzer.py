"""
剧集查询缺集 / 重复组计算测试（纯函数，不依赖宿主）。
"""

import sys
from datetime import date
from pathlib import Path
from unittest import TestCase

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from drama_inspector.analyzer import compute_season, drama_status, group_duplicates

TODAY = date(2026, 12, 7)


def _tmdb_eps(n, aired_until=99, start="2026-01-01"):
    import datetime

    base = datetime.date.fromisoformat(start)
    out = []
    for i in range(1, n + 1):
        air = base + datetime.timedelta(days=i - 1)
        out.append({"episode_number": i, "air_date": air.isoformat()})
    return out


def _file(tmdb, season, ep, path, location="library", size=100):
    return {
        "tmdb_id": tmdb,
        "title": "测试剧",
        "season_no": season,
        "episode_no": ep,
        "path": path,
        "storage": "u115",
        "size": size,
        "location": location,
        "resolution": "1080p",
        "has_success_record": False,
    }


class TestComputeSeason(TestCase):
    def test_missing_only_aired(self):
        eps = _tmdb_eps(12)
        files = [_file(1, 1, i, f"/lib/E{i:02d}.mkv") for i in [1, 2, 3, 4, 5, 6, 7, 8, 10]]
        files.append(_file(1, 1, 9, "/tr/E09.mkv", location="transfer"))
        r = compute_season(1, eps, files, today=TODAY)
        self.assertEqual(r["tmdb_total"], 12)
        self.assertEqual(r["tmdb_aired_total"], 12)
        self.assertEqual(r["have"], [1, 2, 3, 4, 5, 6, 7, 8, 10])
        self.assertEqual(r["transfer_only"], [9])
        self.assertEqual(r["missing"], [11, 12])
        states = {e["episode_no"]: e["state"] for e in r["episodes"]}
        self.assertEqual(states[1], "have")
        self.assertEqual(states[9], "transfer_only")
        self.assertEqual(states[11], "missing")

    def test_unaired_not_missing(self):
        eps = _tmdb_eps(10)
        eps[9]["air_date"] = "2999-01-01"
        files = [_file(1, 1, i, f"/lib/E{i:02d}.mkv") for i in range(1, 10)]
        r = compute_season(1, eps, files, today=TODAY)
        self.assertEqual(r["tmdb_aired_total"], 9)
        self.assertEqual(r["missing"], [])
        states = {e["episode_no"]: e["state"] for e in r["episodes"]}
        self.assertEqual(states[10], "unaired")

    def test_s00_never_missing(self):
        eps = _tmdb_eps(5)
        files = [_file(1, 0, 1, "/lib/S00E01.mkv")]
        r = compute_season(0, eps, files, today=TODAY)
        self.assertEqual(r["missing"], [])

    def test_tmdb_unknown_no_missing(self):
        files = [_file(1, 1, 1, "/lib/E01.mkv")]
        r = compute_season(1, None, files, today=TODAY)
        self.assertIsNone(r["tmdb_total"])
        self.assertEqual(r["missing"], [])
        self.assertEqual(r["episodes"][0]["state"], "have")

    def test_multi_episode_file_counts_all(self):
        eps = _tmdb_eps(4)
        files = [_file(1, 1, 1, "/lib/E01E02.mkv"), _file(1, 1, 2, "/lib/E01E02.mkv")]
        r = compute_season(1, eps, files, today=TODAY)
        self.assertEqual(r["have"], [1, 2])
        self.assertEqual(r["missing"], [3, 4])


class TestDramaStatus(TestCase):
    def test_finished(self):
        self.assertEqual(drama_status({1: _tmdb_eps(3)}), "已完结")

    def test_airing(self):
        eps = _tmdb_eps(3)
        eps[2]["air_date"] = "2999-01-01"
        self.assertEqual(drama_status({1: eps}), "连载中")

    def test_unknown(self):
        self.assertEqual(drama_status({1: None}), "未知")


class TestGroupDuplicates(TestCase):
    def test_transfer_library_group(self):
        files = [
            _file(1001, 1, 7, "/lib/E07.mkv", size=4580000000),
            _file(1001, 1, 7, "/tr/E07.mkv", location="transfer", size=272000000),
        ]
        groups = group_duplicates(files)
        self.assertEqual(len(groups), 1)
        g = groups[0]
        self.assertEqual(g["key"], "1001:1:7")
        self.assertEqual(g["kind"], "transfer_library")
        self.assertEqual(g["smallest_path"], "/tr/E07.mkv")

    def test_library_only_group(self):
        files = [
            _file(1, 1, 1, "/lib/E01-4K.mkv", size=8000),
            _file(1, 1, 1, "/lib/E01-1080.mkv", size=4000),
        ]
        groups = group_duplicates(files)
        self.assertEqual(groups[0]["kind"], "library")

    def test_single_file_no_group(self):
        self.assertEqual(group_duplicates([_file(1, 1, 1, "/lib/E01.mkv")]), [])

    def test_smallest_tie_is_none(self):
        files = [
            _file(1, 1, 1, "/lib/a.mkv", size=100),
            _file(1, 1, 1, "/lib/b.mkv", size=100),
        ]
        self.assertIsNone(group_duplicates(files)[0]["smallest_path"])
