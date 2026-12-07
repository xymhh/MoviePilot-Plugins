"""
剧集查询服务测试：假扫描器 + 内存库驱动状态机。
"""

import sys
import time
from contextlib import contextmanager
from pathlib import Path
from unittest import TestCase

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

PLUGIN = Path(__file__).resolve().parent.parent

from drama_test_helper import DramaTestBase as _Base, load_drama_modules

_store_mod, service_mod = load_drama_modules()


def _canned_result():
    return {
        "started_at": "2026-12-07T00:00:00+00:00",
        "finished_at": "2026-12-07T00:03:00+00:00",
        "scope": "all",
        "dirs_scanned": 1,
        "files_found": 2,
        "dramas": [
            {
                "tmdb_id": 1, "title": "宝珠", "year": "2026", "region": "国产",
                "status": "已完结", "missing_count": 1, "duplicate_count": 0,
                "seasons": [
                    {
                        "season_no": 1, "tmdb_total": 3, "tmdb_aired_total": 3,
                        "have": [1, 2], "transfer_only": [], "missing": [3],
                        "episodes": [
                            {"episode_no": 1, "air_date": "2026-01-01", "state": "have",
                             "files": [{"path": "/lib/E01.mkv", "storage": "u115", "size": 100,
                                        "location": "library", "resolution": "1080p",
                                        "has_success_record": False}]},
                            {"episode_no": 3, "air_date": "2026-01-03", "state": "missing", "files": []},
                        ],
                    }
                ],
            }
        ],
        "duplicates": [],
        "unrecognized": [],
    }


class FakeScanner:
    def __init__(self, result):
        self._result = result

    def scan(self, scope="all"):
        return self._result


class TestService(TestCase):
    def setUp(self):
        # 后台线程与主线程共享同一内存库
        self.engine = create_engine(
            "sqlite:///:memory:",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        _Base.metadata.create_all(self.engine)
        self.Session = sessionmaker(bind=self.engine)

        @contextmanager
        def _factory():
            session = self.Session()
            try:
                yield session
            finally:
                session.close()

        self.service = service_mod.DramaInspectorService(
            session_factory=_factory,
            scanner_factory=lambda progress_cb=None: FakeScanner(_canned_result()),
        )

    def tearDown(self):
        _Base.metadata.drop_all(self.engine)
        self.engine.dispose()

    def _wait_idle(self, timeout=10):
        deadline = time.time() + timeout
        while time.time() < deadline:
            if not self.service._running:
                return True
            time.sleep(0.05)
        return False

    def test_status_empty(self):
        st = self.service.status()
        self.assertFalse(st["scanning"])
        self.assertIsNone(st["last_scan"])

    def test_start_scan_and_result(self):
        ok, msg = self.service.start_scan("all")
        self.assertTrue(ok)
        self.assertTrue(self._wait_idle())
        st = self.service.status()
        self.assertFalse(st["scanning"])
        self.assertEqual(st["last_scan"]["status"], "done")
        self.assertFalse(st["last_scan"]["expired"])
        res = self.service.result()
        self.assertEqual(len(res["dramas"]), 1)
        self.assertEqual(res["dramas"][0]["title"], "宝珠")
        res = self.service.result(region="欧美")
        self.assertEqual(res["dramas"], [])

    def test_start_scan_while_running_rejected(self):
        self.service._running = True
        ok, msg = self.service.start_scan("all")
        self.assertFalse(ok)
        self.assertIn("进行中", msg)
        self.service._running = False

    def test_refresh_without_scan(self):
        ok, msg = self.service.refresh_drama(1)
        self.assertFalse(ok)

    def test_refresh_unknown_drama(self):
        ok, _ = self.service.start_scan("all")
        self.assertTrue(ok)
        self.assertTrue(self._wait_idle())
        ok, msg = self.service.refresh_drama(999)
        self.assertFalse(ok)
