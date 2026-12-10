"""dev.32 STRM2 增量树 diff：addition-only、目录新增、深度嵌套。"""

import tempfile
import unittest
from pathlib import Path

from _strm2_loader import load_strm2_modules

generator_mod, full_mod, pan_tree_mod, localtree_mod, increment_mod, _ = load_strm2_modules()
StrmGenerater = generator_mod.StrmGenerater
FileEntry = pan_tree_mod.FileEntry
diff_trees = increment_mod.diff_trees
IncrementSyncService = increment_mod.IncrementSyncService
WriteQueue = full_mod.WriteQueue


def _entry(name, path, pickcode="pc"):
    return FileEntry(
        id=path, parent_id="0", name=name, path=path,
        is_dir=False, pickcode=pickcode, size=1,
    )


class _FakeProvider:
    """驱动替身：resolve_directory / list_directory + supports(DIRECTORY_READ)。"""

    def __init__(self, tree):
        self.tree = tree  # {目录路径: [children dict]}

    def supports(self, capability):
        return True

    def resolve_directory(self, path, create=False):
        path = "/" + str(path or "/").strip("/")
        if path.rstrip("/") in {key.rstrip("/") for key in self.tree}:
            return {"dir_id": "root", "path": path, "error": None}
        return {"dir_id": None, "path": path, "error": "not found"}

    def list_directory(self, dir_id):
        # 真实驱动用 cid；这里把 dict 里的 id 当作 key 建索引
        by_id = {
            str(child.get("id")): child
            for children in self.tree.values() for child in children
            if child.get("is_dir")
        }
        node = by_id.get(str(dir_id))
        if node is None:
            # 根：按名字为唯一根节点查找
            return next(iter(self.tree.values()), [])
        for path, children in self.tree.items():
            if node["name"] == path.rstrip("/").rsplit("/", 1)[-1]:
                return children
        return []


class TestStrm2Increment(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.generator = StrmGenerater(
            base_url="http://mp:3000",
            mirror_root=str(self.root),
            pan_media_root="/media",
        )

    def tearDown(self):
        self.tmp.cleanup()

    def test_diff_addition_only_and_deep_nesting(self):
        entries = [
            FileEntry("1", "0", "Season 01", "剧/Show/Season 01", True),
            _entry("E01.mkv", "剧/Show/Season 01/E01.mkv"),
            _entry("E02.mkv", "剧/Show/Season 01/E02.mkv"),
        ]
        local = localtree_mod.LocalTree(self.root)
        diff = diff_trees(entries, local, self.generator)
        self.assertEqual(diff.addition_count, 2)
        self.assertTrue(all(not key.endswith(".mkv") for key in diff.additions))
        self.assertIn("剧/Show/Season 01/E01.strm", diff.additions)

    def test_increment_creates_deep_dirs_and_preserves_existing_mtime(self):
        # 先全量写一份
        entries = [
            FileEntry("1", "0", "Season 01", "剧/Show/Season 01", True),
            _entry("E01.mkv", "剧/Show/Season 01/E01.mkv"),
        ]
        full = full_mod.FullSyncService(self.generator)
        full.run(entries=entries)
        first = self.root / "剧/Show/Season 01/E01.strm"
        self.assertTrue(first.is_file())
        mtime = first.stat().st_mtime_ns

        # 增加一集 + 更深层目录
        entries2 = entries + [
            FileEntry("2", "1", "Season 02", "剧/Show/Season 02", True),
            _entry("E03.mkv", "剧/Show/Season 02/E03.mkv", "pc2"),
        ]
        service = IncrementSyncService(self.generator)
        stats = service.run(entries=entries2)
        self.assertEqual(stats["created"], 1)
        self.assertTrue((self.root / "剧/Show/Season 02/E03.strm").is_file())
        # 存量未动：mtime 不变
        self.assertEqual(first.stat().st_mtime_ns, mtime)

    def test_iter_media_tree_recurses_season_dirs_via_provider(self):
        provider = _FakeProvider({
            "/media": [
                {"id": "dir1", "name": "剧集", "is_dir": True},
            ],
            "/media/剧集": [
                {"id": "dir2", "name": "Season 03", "is_dir": True},
            ],
            "/media/剧集/Season 03": [
                {"id": "f1", "name": "E05.mkv", "is_dir": False, "pickcode": "pc3"},
            ],
        })
        entries = list(pan_tree_mod.iter_media_tree("/media", provider))
        files = [entry for entry in entries if not entry.is_dir]
        self.assertEqual(len(files), 1)
        self.assertEqual(files[0].path, "剧集/Season 03/E05.mkv")
        self.assertEqual(files[0].pickcode, "pc3")


if __name__ == "__main__":
    unittest.main()
