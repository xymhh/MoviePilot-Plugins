"""
剧集查询扫描器测试：内存假 115 + 假链路驱动真实扫描逻辑。
"""

import re
import sys
from pathlib import Path, PurePosixPath
from types import SimpleNamespace
from unittest import TestCase

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from drama_inspector.scanner import DramaScanner

LIB_ROOT = "/Alist/影视/moviepilot/媒体库/剧集"
TR_ROOT = "/Alist/影视/moviepilot/转存"


def _item(path, type_, storage="u115", size=None):
    p = PurePosixPath(path)
    return SimpleNamespace(
        storage=storage,
        type=type_,
        path=str(path),
        name=p.name,
        extension=p.suffix.lstrip(".") if type_ == "file" else "",
        size=size,
        fileid=str(path),
    )


class FakeStorage:
    """内存目录树。"""

    def __init__(self, files, dirs):
        self.files = {f.path: f for f in files}
        self.dirs = {d.path: d for d in dirs}

    def get_file_item(self, storage, path):
        p = str(path).rstrip("/")
        return self.dirs.get(p) or self.files.get(p)

    def list_files(self, fileitem, recursion=False):
        base = fileitem.path.rstrip("/") + "/"
        out = []
        for p, it in list(self.dirs.items()) + list(self.files.items()):
            if not p.startswith(base):
                continue
            rest = p[len(base):]
            if recursion or "/" not in rest.rstrip("/"):
                out.append(it)
        return out


class FakeMeta:
    def __init__(self, title, isfile=False):
        self.title = title
        m = re.search(r"[Ss](\d+)", title)
        self.begin_season = int(m.group(1)) if m else None
        self.episode_list = [int(x) for x in re.findall(r"[Ee](\d+)", title)]


def _mediainfo(tmdb, title, year):
    return SimpleNamespace(
        tmdb_id=tmdb, title=title, year=year, type="tv",
        season=None, origin_country=["CN"], original_language="zh",
    )


class FakeChain:
    def recognize_media(self, meta, cache=True):
        title = meta.title
        if "宝珠" in title:
            return _mediainfo(318349, "宝珠", "2026")
        if "无声的回响" in title:
            return _mediainfo(1001, "无声的回响", "2025")
        if "百花杀" in title:
            return _mediainfo(2001, "百花杀", "2025")
        return None

    def tmdb_episodes(self, tmdbid, season):
        totals = {318349: 12, 1001: 8, 2001: 3}
        n = totals.get(tmdbid, 0)
        return [
            {"episode_number": i, "air_date": f"2025-01-{i:02d}"}
            for i in range(1, n + 1)
        ]


def _build_storage():
    dirs = [
        LIB_ROOT,
        f"{LIB_ROOT}/宝珠 (2026) {{tmdb-318349}}",
        f"{LIB_ROOT}/宝珠 (2026) {{tmdb-318349}}/Season 1",
        f"{LIB_ROOT}/无声的回响",
        f"{LIB_ROOT}/无声的回响/Season 1",
        f"{LIB_ROOT}/百花杀",
        f"{LIB_ROOT}/百花杀/Season 1",
        TR_ROOT,
        f"{TR_ROOT}/百花杀",
    ]
    files = []
    for i in [1, 2, 3, 4, 5, 6, 7, 8, 10]:
        files.append(
            _item(f"{LIB_ROOT}/宝珠 (2026) {{tmdb-318349}}/Season 1/宝珠 - S01E{i:02d}.mkv", "file", size=1000 + i)
        )
    files.append(_item(f"{LIB_ROOT}/宝珠 (2026) {{tmdb-318349}}/Season 1/花絮.mkv", "file", size=50))
    files.append(_item(f"{LIB_ROOT}/无声的回响/Season 1/无声的回响 - S01E07.mkv", "file", size=4580000000))
    for i in [1, 2, 3]:
        files.append(_item(f"{LIB_ROOT}/百花杀/Season 1/百花杀 S01E{i:02d}.mkv", "file", size=1000))
        files.append(_item(f"{TR_ROOT}/百花杀/百花杀 S01E{i:02d}.mkv", "file", size=1000))
    files.append(_item(f"{TR_ROOT}/宝珠 - S01E09.mkv", "file", size=900))
    files.append(_item(f"{TR_ROOT}/无声的回响 - S01E07.mkv", "file", size=272000000))
    files.append(_item(f"{TR_ROOT}/未知剧 - S01E01.mkv", "file", size=500))
    return FakeStorage(files, [_item(d, "dir") for d in dirs])


class TestScanner(TestCase):
    def setUp(self):
        self.storage = _build_storage()
        self.chain = FakeChain()
        self.scanner = DramaScanner(
            chain=self.chain,
            storage_chain=self.storage,
            history_lookup=lambda paths: {f"{TR_ROOT}/无声的回响 - S01E07.mkv"},
            storage_module="u115",
            transfer_paths=f"{TR_ROOT}",
            media_exts={".mkv"},
            meta_factory=lambda title, isfile=False: FakeMeta(title, isfile),
        )

    def test_resolve_roots_filters_tv_library(self):
        helper = SimpleNamespace(
            get_library_dirs=lambda: [
                SimpleNamespace(library_path=f"{LIB_ROOT}", library_storage="u115", media_type="tv"),
                SimpleNamespace(library_path="/Alist/影视/moviepilot/媒体库/电影", library_storage="u115", media_type="movie"),
                SimpleNamespace(library_path="/Alist/影视/moviepilot/媒体库/纪录片", library_storage="u115", media_type=None),
            ]
        )
        scanner = DramaScanner(
            chain=self.chain, storage_chain=self.storage,
            directory_helper=helper, storage_module="u115",
            transfer_paths=f"{TR_ROOT}",
        )
        roots = scanner.resolve_roots("all")
        self.assertIn(("u115", LIB_ROOT, "library"), roots)
        self.assertIn(("u115", "/Alist/影视/moviepilot/媒体库/纪录片", "library"), roots)
        self.assertNotIn(("u115", "/Alist/影视/moviepilot/媒体库/电影", "library"), roots)
        self.assertIn(("u115", TR_ROOT, "transfer"), roots)

    def test_full_scan(self):
        result = self.scanner.scan(
            scope="all",
            roots=[("u115", LIB_ROOT, "library"), ("u115", TR_ROOT, "transfer")],
        )
        self.assertEqual(result["dirs_scanned"], 2)
        self.assertEqual(result["files_found"], 20)
        by_title = {d["title"]: d for d in result["dramas"]}
        self.assertEqual(set(by_title), {"宝珠", "无声的回响", "百花杀"})

        baozhu = by_title["宝珠"]
        s1 = baozhu["seasons"][0]
        self.assertEqual(s1["have"], [1, 2, 3, 4, 5, 6, 7, 8, 10])
        self.assertEqual(s1["transfer_only"], [9])
        self.assertEqual(s1["missing"], [11, 12])
        self.assertEqual(baozhu["region"], "国产")
        self.assertEqual(baozhu["status"], "已完结")

        wusheng = by_title["无声的回响"]
        s1 = wusheng["seasons"][0]
        self.assertEqual(s1["have"], [7])
        self.assertEqual(s1["missing"], [1, 2, 3, 4, 5, 6, 8])
        self.assertEqual(wusheng["missing_count"], 7)

        baihua = by_title["百花杀"]
        self.assertEqual(baihua["seasons"][0]["have"], [1, 2, 3])
        self.assertEqual(baihua["seasons"][0]["missing"], [])

        # 重复组：无声 E07 转存-库重复 + 百花杀 3 组（同大小，最小标不出）
        self.assertEqual(len(result["duplicates"]), 4)
        ws = [g for g in result["duplicates"] if g["tmdb_id"] == 1001][0]
        self.assertEqual(ws["kind"], "transfer_library")
        self.assertEqual(ws["smallest_path"], f"{TR_ROOT}/无声的回响 - S01E07.mkv")
        bh = [g for g in result["duplicates"] if g["tmdb_id"] == 2001]
        self.assertEqual(len(bh), 3)
        self.assertTrue(all(g["smallest_path"] is None for g in bh))

        # 转存那份标了成功整理记录
        ws_files = {f["path"]: f for f in ws["files"]}
        self.assertTrue(ws_files[f"{TR_ROOT}/无声的回响 - S01E07.mkv"]["has_success_record"])
        self.assertFalse(ws_files[f"{LIB_ROOT}/无声的回响/Season 1/无声的回响 - S01E07.mkv"]["has_success_record"])

        # 未识别：未知剧 + 花絮
        unrec = {u["path"]: u["reason"] for u in result["unrecognized"]}
        self.assertEqual(unrec[f"{TR_ROOT}/未知剧 - S01E01.mkv"], "识别失败")
        self.assertEqual(
            unrec[f"{LIB_ROOT}/宝珠 (2026) {{tmdb-318349}}/Season 1/花絮.mkv"], "无法解析集号"
        )
