"""dev.32 STRM2 镜像路径换算 / 文件名换算 / 覆盖模式三档。"""

import tempfile
import unittest
from pathlib import Path

from _strm2_loader import load_strm2_modules

generator_mod, full_mod, pan_tree_mod, _, _, _ = load_strm2_modules()
StrmGenerater = generator_mod.StrmGenerater
get_strm_filename = generator_mod.get_strm_filename
WriteQueue = full_mod.WriteQueue
apply_overwrite_mode = full_mod.apply_overwrite_mode
FileEntry = pan_tree_mod.FileEntry


def _entry(name, path=None, pickcode="pc-1", is_dir=False):
    return FileEntry(
        id="1", parent_id="0", name=name, path=path or name,
        is_dir=is_dir, pickcode=pickcode, size=123,
    )


class TestStrm2Mirror(unittest.TestCase):
    def test_get_strm_filename(self):
        self.assertEqual(get_strm_filename("Movie.S01E01.mkv"), "Movie.S01E01.strm")
        self.assertEqual(get_strm_filename("Movie.S01E01.1080p.ts"), "Movie.S01E01.1080p.strm")
        self.assertEqual(get_strm_filename("already.strm"), "already.strm")
        self.assertEqual(get_strm_filename("cover.jpg"), "")

    def test_mirror_path_season_n(self):
        generator = StrmGenerater(
            base_url="http://mp:3000",
            mirror_root="/strm/115网盘",
            pan_media_root="/Alist/影视/moviepilot/媒体库",
        )
        entry = _entry("EP01.mkv", path="剧集/展示名 (2025)/Season 02/EP01.mkv")
        plan = generator.plan(entry)
        self.assertEqual(
            plan["path"],
            Path("/strm/115网盘/剧集/展示名 (2025)/Season 02/EP01.strm"),
        )
        self.assertIn("pickcode=pc-1", plan["content"])
        self.assertIn("/api/v1/plugin/CloudSubscribeX/redirect", plan["content"])

    def test_mirror_path_rejects_traversal(self):
        generator = StrmGenerater(base_url="http://mp:3000", mirror_root="/strm")
        with self.assertRaises(generator_mod.StrmTemplateError):
            generator.plan(_entry("evil.mkv", path="../../evil.mkv"))

    def test_overwrite_modes(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "S01E01.strm"
            self.assertEqual(apply_overwrite_mode(path, "v1", "skip"), "created")
            self.assertEqual(apply_overwrite_mode(path, "v2", "skip"), "skipped")
            self.assertEqual(path.read_text(encoding="utf-8"), "v1")
            # skip 留下旧内容 v1；smart 读到不一致 → 更新为 v2
            self.assertEqual(apply_overwrite_mode(path, "v2", "smart"), "updated")
            self.assertEqual(path.read_text(encoding="utf-8"), "v2")
            self.assertEqual(apply_overwrite_mode(path, "v2", "smart"), "skipped")
            self.assertEqual(apply_overwrite_mode(path, "v3", "smart"), "updated")
            self.assertEqual(apply_overwrite_mode(path, "v4", "always"), "updated")
            self.assertEqual(apply_overwrite_mode(path, "v5", "nonsense"), "updated")

    def test_write_queue_buffer(self):
        with tempfile.TemporaryDirectory() as tmp:
            queue = WriteQueue(buffer=2, overwrite_mode="always")
            queue.add(Path(tmp) / "a.strm", "a")
            queue.add(Path(tmp) / "b.strm", "b")
            self.assertEqual(queue.stats["created"], 2)
            self.assertEqual(len(queue.written_paths), 2)
            queue.add(Path(tmp) / "c.strm", "c")
            result = queue.finish()
            self.assertEqual(result["created"], 3)


if __name__ == "__main__":
    unittest.main()
