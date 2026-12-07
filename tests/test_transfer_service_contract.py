"""跨盘转移服务契约（v3）：``transfer/service.TransferService``。

v2 的 ``CrossTransferTaskManager`` / ``CrossDriveTransfer`` /
``LocalRapidUploadAdapter`` 已收敛为 v3 的 ``TransferService``：115 来源
直接经驱动移动或复用，其余来源只下载到本地，不再自建缓存与上传分支。
本文件锁定公开契约：任务建/查/终态、去重复用、进度单调、缓存接口退役。
"""

import os
import sys
import tempfile
import unittest

from plugin_env import load_module, register_module

current_dir = os.path.dirname(os.path.abspath(__file__))
project_root = os.path.dirname(current_dir)
plugin_dir = os.path.join(project_root, "plugins.v3", "cloudsubscribex")
if plugin_dir not in sys.path:
    sys.path.insert(0, os.path.dirname(plugin_dir))

for name, path in (
    ("cloudsubscribex", plugin_dir),
    ("cloudsubscribex.transfer_engine", os.path.join(plugin_dir, "transfer_engine")),
    ("cloudsubscribex.downloader", os.path.join(plugin_dir, "downloader")),
):
    package = register_module(name, package=True)
    package.__path__ = [path]

base = register_module("cloudsubscribex.downloader.base")
base.normalize_file_info = lambda value: value or {}
download = register_module("cloudsubscribex.downloader.download")
class _SpeedSampler:
    def update(self, _done):
        return 0.0
download._SpeedSampler = _SpeedSampler
backpressure = register_module("cloudsubscribex.transfer_engine.backpressure")
class BackpressureGate:
    def __init__(self, **_kwargs):
        pass
    def acquire(self, _key):
        return True
    def release(self, _key):
        pass
    def snapshot(self):
        return {"paused": False, "pending_nonrapid": 0, "threshold": 0}
backpressure.BackpressureGate = BackpressureGate
hooks = register_module("cloudsubscribex.transfer_engine.hooks")
class DebouncedOrganizeTrigger:
    def __init__(self, _target=None):
        self.paths = []
    def bind_trigger(self, _target):
        pass
    def request_organize(self, paths):
        self.paths.extend(paths)
hooks.DebouncedOrganizeTrigger = DebouncedOrganizeTrigger

service_module = load_module(
    "cloudsubscribex.transfer_engine.service",
    "plugins.v3/cloudsubscribex/transfer_engine/service.py",
)
TransferService = service_module.TransferService


class _Provider:
    def __init__(self):
        self.moved = []

    def find_file(self, _path, name):
        return {"id": "f-1", "name": name, "size": 100}

    def move_files(self, items):
        self.moved.extend(items)
        return {"errors": []}


class _Driver:
    def __init__(self):
        self.provider = _Provider()


class TransferServiceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.driver = _Driver()
        self.service = TransferService(
            driver=self.driver,
            transfer_dir="/Alist/影视/moviepilot/转存",
            download_dir=self.tmp.name,
            organize_enabled=False,
        )

    def test_115_source_reuses_existing_file(self):
        task_id = self.service.create(
            "115", {"id": "src-1", "name": "05.mkv", "size": 100}
        )
        self.assertTrue(self.service.wait(task_id, poll_seconds=0.01))
        task = self.service.get(task_id)
        self.assertEqual(task["status"], "success")
        self.assertEqual(task["method"], "reuse")
        self.assertEqual(task["progress"], 100)
        self.assertEqual(self.driver.provider.moved, [])

    def test_task_list_and_public_shape(self):
        task_id = self.service.create(
            "115", {"id": "src-2", "name": "06.mkv", "size": 100}
        )
        self.service.wait(task_id, poll_seconds=0.01)
        public = self.service.get(task_id)
        self.assertNotIn("stop_event", public)
        self.assertNotIn("source_file", public)
        self.assertEqual([item["id"] for item in self.service.list()], [task_id])

    def test_progress_never_moves_backwards(self):
        task_id = self.service.create(
            "115", {"id": "src-3", "name": "07.mkv", "size": 100}
        )
        self.service._update(task_id, progress=60)
        self.service._update(task_id, progress=20)
        self.assertEqual(self.service.get(task_id)["progress"], 100)

    def test_legacy_cache_api_is_retired(self):
        self.assertEqual(
            self.service.cache_info("115", object()),
            {"cache_key": "", "cache_status": "missing", "cache_size": 0},
        )
        self.assertEqual(self.service.delete_cache("anything"), 0)
        self.assertEqual(self.service.active_cache_keys(), set())

    def test_missing_driver_fails_task_loudly(self):
        service = TransferService(driver=None, download_dir=self.tmp.name)
        task_id = service.create(
            "quark", {"id": "src-4", "name": "08.mkv", "size": 100}
        )
        self.assertFalse(service.wait(task_id, poll_seconds=0.01))
        self.assertEqual(service.get(task_id)["status"], "failed")
        self.assertIn("驱动", service.get(task_id)["error"])


if __name__ == "__main__":
    unittest.main()
