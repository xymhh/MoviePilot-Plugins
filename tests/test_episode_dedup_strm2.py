"""dev.32 判重接管：Season N 递归可见性 + 按集号归组。"""

import unittest

from _strm2_loader import load_strm2_modules

_, _, pan_tree_mod, _, _, _ = load_strm2_modules()
service_mod = None
import importlib

service_mod = importlib.import_module("cloudsubscribex.strm2.service")
FileEntry = pan_tree_mod.FileEntry
has_season_episodes = service_mod.has_season_episodes
_episode_number = service_mod._episode_number


class _Provider:
    def __init__(self):
        self.dirs = {
            "root": [
                {"id": "s1", "name": "Season 01", "is_dir": True},
                {"id": "s2", "name": "Season 02", "is_dir": True},
                {"id": "f0", "name": "Show.S01E01.mkv", "is_dir": False, "pickcode": "p0"},
            ],
            "s1": [
                {"id": "f1", "name": "[Group] Show - 02 [1080p].mkv", "is_dir": False},
            ],
            "s2": [
                {"id": "f2", "name": "Show.S02E05.mkv", "is_dir": False},
            ],
        }

    def supports(self, capability):
        return True

    def resolve_directory(self, path, create=False):
        return {"dir_id": "root"}

    def list_directory(self, dir_id):
        return self.dirs.get(str(dir_id), [])


class _BadProvider(_Provider):
    def resolve_directory(self, path, create=False):
        return {"dir_id": None}


class TestEpisodeDedupStrm2(unittest.TestCase):
    def test_episode_number_parsing(self):
        self.assertEqual(_episode_number("Show.S01E02.mkv"), 2)
        self.assertEqual(_episode_number("[Group] Show - 07 [1080p].mkv"), 7)
        self.assertEqual(_episode_number("第12集.mkv"), 12)
        self.assertIsNone(_episode_number("OVA.mkv"))

    def test_season_n_recursive_visibility(self):
        result = has_season_episodes(
            "/剧/展示名", 1, [1, 2, 3], provider=_Provider()
        )
        self.assertTrue(result[1])  # 根目录文件（按集号归组，不限季目录）
        self.assertTrue(result[2])  # Season 01/ 深层
        self.assertFalse(result[3])

    def test_bad_provider_returns_all_false(self):
        result = has_season_episodes(
            "/剧/展示名", 1, [1, 2], provider=_BadProvider()
        )
        self.assertEqual(result, {1: False, 2: False})

    def test_episode_versions_grouped_by_episode(self):
        service = service_mod.Strm2Service(
            generator=type("G", (), {"mirror_root": "", "pan_media_root": "/剧/展示名"})(),
            provider=_Provider(),
        )
        versions = service.episode_versions("/剧/展示名", 1)
        self.assertEqual(set(versions), {1, 2, 5})
        self.assertEqual(versions[2][0]["file_name"], "[Group] Show - 02 [1080p].mkv")

    def test_dedup_scan_groups_same_episode(self):
        import tempfile
        from pathlib import Path

        gen_mod = importlib.import_module("cloudsubscribex.strm2.generator")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "Show" / "Season 01").mkdir(parents=True)
            (root / "Show" / "Season 01" / "Show.S01E01.strm").write_text("a")
            (root / "Show" / "Season 01" / "Show.S01E01.dup.strm").write_text("b")
            generator = gen_mod.StrmGenerater(
                base_url="http://x", mirror_root=str(root), pan_media_root="/m"
            )
            service = service_mod.Strm2Service(generator, provider=None)
            result = service.dedup_scan()
            self.assertEqual(result["duplicate_groups"], 1)
            self.assertEqual(result["duplicate_files"], 2)



if __name__ == "__main__":
    unittest.main()
