"""
剧集查询结果存取测试：内存 SQLite 驱动真实模型与 store。
模型文件用 importlib 直加载，db_manager 父包用假模块顶替宿主链。
"""

from pathlib import Path
from unittest import TestCase

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

PLUGIN = Path(__file__).resolve().parent.parent

from drama_test_helper import DramaTestBase as _Base, load_drama_modules

store, _service_mod = load_drama_modules()


def _result():
    return {
        "started_at": "2026-12-07T00:00:00+00:00",
        "finished_at": "2026-12-07T00:03:00+00:00",
        "scope": "all",
        "dirs_scanned": 2,
        "files_found": 5,
        "dramas": [
            {
                "tmdb_id": 1, "title": "宝珠", "year": "2026", "region": "国产",
                "status": "已完结", "missing_count": 2, "duplicate_count": 0,
                "seasons": [
                    {
                        "season_no": 1, "tmdb_total": 12, "tmdb_aired_total": 12,
                        "have": [1, 2], "transfer_only": [], "missing": [3, 4],
                        "episodes": [
                            {"episode_no": 1, "air_date": "2026-01-01", "state": "have",
                             "files": [{"path": "/lib/E01.mkv", "storage": "u115", "size": 100,
                                        "location": "library", "resolution": "1080p",
                                        "has_success_record": False}]},
                            {"episode_no": 3, "air_date": "2026-01-03", "state": "missing", "files": []},
                        ],
                    }
                ],
            },
            {
                "tmdb_id": 2, "title": "美剧", "year": "2025", "region": "欧美",
                "status": "连载中", "missing_count": 0, "duplicate_count": 1,
                "seasons": [
                    {
                        "season_no": 1, "tmdb_total": 8, "tmdb_aired_total": 8,
                        "have": [1], "transfer_only": [], "missing": [],
                        "episodes": [
                            {"episode_no": 1, "air_date": "2025-01-01", "state": "have",
                             "files": [
                                 {"path": "/lib/E01.mkv", "storage": "u115", "size": 800,
                                  "location": "library", "resolution": "4K", "has_success_record": False},
                                 {"path": "/tr/E01.mkv", "storage": "u115", "size": 400,
                                  "location": "transfer", "resolution": "1080p", "has_success_record": True},
                             ]},
                        ],
                    }
                ],
            },
        ],
        "duplicates": [
            {"key": "2:1:1", "tmdb_id": 2, "title": "美剧", "season_no": 1, "episode_no": 1,
             "kind": "transfer_library",
             "files": [
                 {"path": "/lib/E01.mkv", "storage": "u115", "size": 800,
                  "location": "library", "resolution": "4K", "has_success_record": False},
                 {"path": "/tr/E01.mkv", "storage": "u115", "size": 400,
                  "location": "transfer", "resolution": "1080p", "has_success_record": True},
             ],
             "smallest_path": "/tr/E01.mkv"},
        ],
        "unrecognized": [
            {"path": "/tr/xxx.mkv", "storage": "u115", "size": 10,
             "location": "transfer", "reason": "识别失败"},
        ],
    }


class TestStore(TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        _Base.metadata.create_all(self.engine)
        self.Session = sessionmaker(bind=self.engine)

    def tearDown(self):
        _Base.metadata.drop_all(self.engine)
        self.engine.dispose()

    def test_save_and_read_back(self):
        with self.Session() as db:
            scan_id = store.save_scan_result(db, _result(), status="done")
            db.commit()
            last = store.get_last_scan(db)
            self.assertEqual(last["id"], scan_id)
            self.assertEqual(last["status"], "done")
            self.assertEqual(last["drama_count"], 2)
            self.assertEqual(last["missing_total"], 2)
            self.assertEqual(last["duplicate_groups"], 1)
            self.assertEqual(last["unrecognized_count"], 1)
            res = store.get_result(db, scan_id)
            self.assertEqual(len(res["dramas"]), 2)
            self.assertEqual(len(res["duplicates"]), 1)
            self.assertEqual(len(res["unrecognized"]), 1)
            baozhu = [d for d in res["dramas"] if d["tmdb_id"] == 1][0]
            self.assertEqual(baozhu["seasons"][0]["missing"], [3, 4])
            self.assertEqual(baozhu["seasons"][0]["episodes"][0]["files"][0]["path"], "/lib/E01.mkv")

    def test_region_and_status_filters(self):
        with self.Session() as db:
            scan_id = store.save_scan_result(db, _result())
            db.commit()
            res = store.get_result(db, scan_id, region="国产")
            self.assertEqual([d["title"] for d in res["dramas"]], ["宝珠"])
            res = store.get_result(db, scan_id, status_filter="missing")
            self.assertEqual([d["title"] for d in res["dramas"]], ["宝珠"])
            res = store.get_result(db, scan_id, status_filter="duplicate")
            self.assertEqual([d["title"] for d in res["dramas"]], ["美剧"])
            res = store.get_result(db, scan_id, status_filter="normal")
            self.assertEqual(res["dramas"], [])

    def test_second_scan_replaces_details(self):
        with self.Session() as db:
            store.save_scan_result(db, _result())
            db.commit()
            second = _result()
            second["dramas"] = second["dramas"][:1]
            second["duplicates"] = []
            second["unrecognized"] = []
            scan_id = store.save_scan_result(db, second)
            db.commit()
            res = store.get_result(db, scan_id)
            self.assertEqual(len(res["dramas"]), 1)
            self.assertEqual(res["duplicates"], [])
            self.assertEqual(res["unrecognized"], [])

    def test_replace_drama(self):
        with self.Session() as db:
            scan_id = store.save_scan_result(db, _result())
            db.commit()
            new_drama = {
                "tmdb_id": 1, "title": "宝珠", "year": "2026", "region": "国产",
                "status": "已完结", "missing_count": 1, "duplicate_count": 0,
                "seasons": [
                    {
                        "season_no": 1, "tmdb_total": 12, "tmdb_aired_total": 12,
                        "have": [1, 2, 3], "transfer_only": [], "missing": [4],
                        "episodes": [
                            {"episode_no": 3, "air_date": "2026-01-03", "state": "have",
                             "files": [{"path": "/lib/E03.mkv", "storage": "u115", "size": 100,
                                        "location": "library", "resolution": "1080p",
                                        "has_success_record": False}]},
                        ],
                    }
                ],
            }
            store.replace_drama(db, scan_id, new_drama, [])
            db.commit()
            res = store.get_result(db, scan_id)
            baozhu = [d for d in res["dramas"] if d["tmdb_id"] == 1][0]
            self.assertEqual(baozhu["missing_count"], 1)
            self.assertEqual(baozhu["seasons"][0]["missing"], [4])
            self.assertEqual(baozhu["seasons"][0]["have"], [1, 2, 3])
            # 另一部剧不受影响
            self.assertEqual(len([d for d in res["dramas"] if d["tmdb_id"] == 2]), 1)

    def test_empty_result(self):
        with self.Session() as db:
            self.assertIsNone(store.get_last_scan(db))
            res = store.get_result(db, 999)
            self.assertEqual(res, {"scan": None, "dramas": [], "duplicates": [], "unrecognized": []})
