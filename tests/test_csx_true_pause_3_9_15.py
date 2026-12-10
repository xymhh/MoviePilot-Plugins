"""3.9.15-dev.17：真暂停（暂停=取消+删除 的修复）回归单测。

Howard 2026-12-09 10:31 报“下载无法暂停，我一点暂停任务直接没了”；
查实是暂停走取消+删除：删 Gopeed 任务、删半成品、记录随后丢弃，
start_torrents 恒 False。本文件锁定修复后的三层契约：

* 客户端：Gopeed ``pause`` 是挂起态（``GopeedPaused``），不是
  ``GopeedError``；``pause_task`` / ``continue_task`` 发正确的 PUT；
  终态判定在进度回调之前（回调里的停止检查不得把暂停误报成取消），
  但 ``done`` 时仍上报最终进度。
* Gopeed 服务：暂停不清理（任务、半成品、台账都保留）、不重试；
  同一落盘路径再次下时按路径反查已暂停任务并 ``continue`` 断点续传，
  不新建任务；``continue`` 失败直接抛错，不建重复任务。
* 转存引擎 + 插件入口：``pause_parent`` 只暂停进行中的 Gopeed 子任务
  并记 ``gopeed_task_id``；子任务记 ``paused``、半成品与落盘路径保留；
  ``resume_task`` 重跑沿用原路径；插件 ``stop_torrents`` 先真暂停，
  无进行中 Gopeed 下载时才回落取消；``start_torrents`` 真恢复。

running-phase（下载进行中）与 postprocessing-phase（下载已完、
整理进行中、无进行中 Gopeed 下载）两条暂停路径都覆盖。
"""

from __future__ import annotations

import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__))))

from plugin_env import (
    ensure_package,
    install_app_mocks,
    install_core_delegation,
    load_module,
    register_mock,
    register_module,
)

MOCK_LOGGER = MagicMock()
register_mock("app.log", logger=MOCK_LOGGER)

ensure_package("cloudsubscribex")
ensure_package("cloudsubscribex.domain")
ensure_package("cloudsubscribex.downloader")
ensure_package("cloudsubscribex.downloader.gopeed")

client_module = load_module(
    "cloudsubscribex.downloader.gopeed.client",
    "plugins.v3/cloudsubscribex/downloader/gopeed/client.py",
)
service_module = load_module(
    "cloudsubscribex.downloader.gopeed.service",
    "plugins.v3/cloudsubscribex/downloader/gopeed/service.py",
)

GopeedClient = client_module.GopeedClient
GopeedError = service_module.GopeedError
GopeedPaused = service_module.GopeedPaused
GopeedStopped = service_module.GopeedStopped
GopeedDownloadService = service_module.GopeedDownloadService

TOKEN = "test-token-123"
BASE_URL = "http://gopeed:9999"


# ---------- 客户端层：假 HTTP transport ----------


class FakeResponse:
    def __init__(self, status_code=200, payload=None):
        self.status_code = status_code
        self._payload = payload

    def json(self):
        return self._payload


class FakeTransport:
    def __init__(self, handler):
        self.handler = handler
        self.calls = []

    def __call__(self, method, url, **kwargs):
        self.calls.append({"method": method, "url": url, **kwargs})
        return self.handler(method, url, kwargs)


def _ok(data):
    return FakeResponse(200, {"code": 0, "data": data})


class GopeedPauseClientTests(unittest.TestCase):
    def _client(self, handler, token=TOKEN):
        transport = FakeTransport(handler)
        client = GopeedClient(BASE_URL, token, timeout=5.0, request_fn=transport)
        return client, transport

    def test_wait_until_done_pause_raises_gopeed_paused_not_error(self):
        """Gopeed pause 是挂起态：抛 GopeedPaused，不是 GopeedError。"""
        self.assertTrue(issubclass(GopeedPaused, GopeedError))
        client, _ = self._client(
            lambda method, url, kwargs: _ok(
                {"status": "pause", "progress": {"downloaded": 500},
                 "meta": {"res": {"size": 1000}}}
            )
        )
        with self.assertRaises(GopeedPaused) as context:
            client.wait_until_done("task-1", poll_interval=0.01)
        self.assertIn("task-1", str(context.exception))

    def test_wait_until_done_pause_does_not_call_progress_callback(self):
        """暂停快照不得进进度回调：回调里的停止检查会把暂停误报成取消。"""
        client, _ = self._client(
            lambda method, url, kwargs: _ok(
                {"status": "pause", "progress": {"downloaded": 500},
                 "meta": {"res": {"size": 1000}}}
            )
        )
        seen = []
        with self.assertRaises(GopeedPaused):
            client.wait_until_done(
                "task-1", poll_interval=0.01,
                progress_callback=lambda done, total: seen.append((done, total)),
            )
        self.assertEqual(seen, [])

    def test_wait_until_done_error_still_raises_gopeed_error(self):
        client, _ = self._client(
            lambda method, url, kwargs: _ok({"status": "error"})
        )
        with self.assertRaises(GopeedError) as context:
            client.wait_until_done("task-1", poll_interval=0.01)
        self.assertNotIsInstance(context.exception, GopeedPaused)

    def test_pause_task_puts_pause(self):
        client, transport = self._client(lambda method, url, kwargs: _ok({}))
        client.pause_task("task-9")
        call = transport.calls[0]
        self.assertEqual(call["method"], "PUT")
        self.assertTrue(call["url"].endswith("/api/v1/tasks/task-9/pause"))

    def test_continue_task_puts_continue(self):
        client, transport = self._client(lambda method, url, kwargs: _ok({}))
        client.continue_task("task-9")
        call = transport.calls[0]
        self.assertEqual(call["method"], "PUT")
        self.assertTrue(call["url"].endswith("/api/v1/tasks/task-9/continue"))

    def test_continue_task_exported(self):
        self.assertIn("GopeedPaused", client_module.__all__)
        self.assertTrue(callable(getattr(GopeedClient, "continue_task")))


# ---------- Gopeed 服务层：可暂停的假客户端 ----------


class FakePausableClient:
    """假 Gopeed 客户端：带暂停态；落盘写真实文件。"""

    def __init__(self, size):
        self.size = int(size)
        self._tasks = {}
        self._counter = 0
        self._lock = threading.Lock()
        self.paused = []
        self.continued = []
        self.deleted = []
        self.created = []
        # 下一次 wait 时模拟“下载中被暂停”：落盘一半、抛 GopeedPaused。
        self.pause_during_wait = False

    def _next_task_id(self):
        with self._lock:
            self._counter += 1
            return f"task-{self._counter}"

    def create_task(self, url, headers=None, path="", name="",
                    select_files=None, connections=0, labels=None):
        task_id = self._next_task_id()
        self.created.append(task_id)
        self._tasks[task_id] = {
            "status": "running", "name": name, "path": path, "url": url,
        }
        return task_id

    def create_task_by_share(self, share_url, path="", name="",
                             select_files=None, connections=0):
        task_id = self._next_task_id()
        self.created.append(task_id)
        self._tasks[task_id] = {
            "status": "running", "name": name, "path": path,
            "share_url": share_url,
        }
        return task_id

    def get_task(self, task_id):
        record = self._tasks.get(task_id, {})
        status = str(record.get("status") or "removed")
        downloaded = self.size if status == "done" else self.size // 2
        return {
            "status": status,
            "progress": {"downloaded": downloaded},
            "meta": {"res": {"name": record.get("name"), "size": self.size}},
        }

    def wait_until_done(self, task_id, poll_interval=1.0, timeout=None,
                        progress_callback=None, stop_requested=None):
        record = self._tasks.get(task_id)
        if record is None:
            raise GopeedError("task not found")
        target = Path(str(record.get("path") or "")) / str(record.get("name") or "")
        if self.pause_during_wait:
            self.pause_during_wait = False
            record["status"] = "pause"
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(b"\0" * (self.size // 2))
            raise GopeedPaused(task_id)
        if str(record.get("status") or "") == "pause":
            raise GopeedPaused(task_id)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"\0" * self.size)
        record["status"] = "done"
        if progress_callback is not None:
            progress_callback(self.size, self.size)
        return {"status": "done", "progress": {"downloaded": self.size},
                "meta": {"res": {"size": self.size}}}

    def pause_task(self, task_id):
        self.paused.append(task_id)
        if task_id in self._tasks:
            self._tasks[task_id]["status"] = "pause"

    def continue_task(self, task_id):
        self.continued.append(task_id)
        if task_id in self._tasks:
            self._tasks[task_id]["status"] = "running"

    def delete_task(self, task_id, force=False):
        self.deleted.append(task_id)
        self._tasks.pop(task_id, None)

    def list_tasks(self):
        return []

    def info(self):
        return {"code": 0, "data": {"version": "2.0.0"}}


def _rfile(name, size, fid="fid-1"):
    return {
        "name": name, "size": size, "path": "", "ctime": 1700000000,
        "req": {
            "url": f"https://direct.example/{fid}",
            "extra": {"header": {}},
            "labels": {"fid": fid, "type": "file"},
            "rawUrl": "https://pan.quark.cn/s/abc",
            "skipVerifyCert": False,
        },
        "file_id": fid, "id": fid,
    }


class GopeedPauseServiceTests(unittest.TestCase):
    def _service(self, client, dest):
        return GopeedDownloadService(
            client, download_dir=str(dest), sleep_fn=lambda seconds: None,
        )

    def test_run_task_pause_keeps_task_file_and_ledger(self):
        """暂停：不删 Gopeed 任务、不删半成品、台账保留、原样抛 GopeedPaused。"""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        dest = Path(tmp.name)
        client = FakePausableClient(size=1000)
        client.pause_during_wait = True
        service = self._service(client, dest)
        with self.assertRaises(GopeedPaused):
            service._run_task(
                share_url="https://pan.quark.cn/s/abc", index=None,
                target="剧 S01E01.mkv", dest_dir=str(dest),
                expected_name="剧 S01E01.mkv", expected_size=1000,
                direct_url="https://direct.example/fid-1",
                direct_headers={}, direct_labels={"fid": "fid-1"},
            )
        self.assertEqual(client.deleted, [])
        partial = dest / "剧 S01E01.mkv"
        self.assertTrue(partial.exists())
        self.assertEqual(partial.stat().st_size, 500)
        task_id = service.find_task_id_by_path(str(partial))
        self.assertTrue(task_id)
        self.assertEqual(client.get_task(task_id)["status"], "pause")

    def test_run_task_resume_continues_paused_task(self):
        """同一路径再下：找到已暂停任务并 continue，不新建任务，断点续传。"""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        dest = Path(tmp.name)
        client = FakePausableClient(size=1000)
        client.pause_during_wait = True
        service = self._service(client, dest)
        kwargs = dict(
            share_url="https://pan.quark.cn/s/abc", index=None,
            target="剧 S01E01.mkv", dest_dir=str(dest),
            expected_name="剧 S01E01.mkv", expected_size=1000,
            direct_url="https://direct.example/fid-1",
            direct_headers={}, direct_labels={"fid": "fid-1"},
        )
        with self.assertRaises(GopeedPaused):
            service._run_task(**kwargs)
        paused_id = service.find_task_id_by_path(str(dest / "剧 S01E01.mkv"))
        self.assertTrue(paused_id)
        created_before = list(client.created)
        landed = service._run_task(**kwargs)
        self.assertEqual(client.created, created_before)
        self.assertEqual(client.continued, [paused_id])
        self.assertEqual(Path(landed).stat().st_size, 1000)
        self.assertEqual(service.find_task_id_by_path(str(dest / "剧 S01E01.mkv")), "")

    def test_download_one_pause_does_not_retry(self):
        """_download_one 遇暂停直接上抛，不重试（不建第二个任务）。"""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        dest = Path(tmp.name)
        client = FakePausableClient(size=1000)
        client.pause_during_wait = True
        service = self._service(client, dest)
        with self.assertRaises(GopeedPaused):
            service._download_one(
                share_url="https://pan.quark.cn/s/abc", index=0,
                expected_name="剧 S01E01.mkv", expected_size=1000,
                expected_fid="fid-1", target_name="剧 S01E01.mkv",
                dest_dir=str(dest),
                resolved_files=[_rfile("剧 S01E01.mkv", 1000)],
            )
        self.assertEqual(len(client.created), 1)
        self.assertEqual(client.deleted, [])


# ---------- 转存引擎层：可暂停的假下载器 ----------

plugin_dir = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "plugins.v3", "cloudsubscribex",
)
for _name, _path in (
    ("cloudsubscribex", plugin_dir),
    ("cloudsubscribex.transfer_engine", os.path.join(plugin_dir, "transfer_engine")),
    ("cloudsubscribex.downloader", os.path.join(plugin_dir, "downloader")),
):
    _package = register_module(_name, package=True)
    _package.__path__ = [_path]

_base = register_module("cloudsubscribex.downloader.base")
_base.normalize_file_info = lambda value: value or {}
_download = register_module("cloudsubscribex.downloader.download")


class _SpeedSampler:
    def update(self, _done):
        return 0.0


_download._SpeedSampler = _SpeedSampler
_backpressure = register_module("cloudsubscribex.transfer_engine.backpressure")


class _BackpressureGate:
    def __init__(self, **_kwargs):
        pass

    def acquire(self, _key):
        return True

    def release(self, _key):
        pass

    def snapshot(self):
        return {"paused": False, "pending_nonrapid": 0, "threshold": 0}


_backpressure.BackpressureGate = _BackpressureGate
_hooks = register_module("cloudsubscribex.transfer_engine.hooks")


class _DebouncedOrganizeTrigger:
    def __init__(self, _target=None):
        self.paths = []

    def bind_trigger(self, _target):
        pass

    def request_organize(self, paths):
        self.paths.extend(paths)


_hooks.DebouncedOrganizeTrigger = _DebouncedOrganizeTrigger

transfer_module = load_module(
    "cloudsubscribex.transfer_engine.service",
    "plugins.v3/cloudsubscribex/transfer_engine/service.py",
)
TransferService = transfer_module.TransferService


class _NoTargetProvider:
    def find_file(self, _path, _name):
        return None


class _NoTargetDriver:
    def __init__(self):
        self.provider = _NoTargetProvider()


class _PausableDownloader:
    """假 Gopeed 下载器：先落盘一半、阻塞等暂停/放行信号。"""

    def __init__(self):
        self.started = threading.Event()
        self.release = threading.Event()
        self.paused = False
        self.pause_calls = []
        self.download_calls = []
        self._gopeed_task_id = "gopeed-task-1"

    def find_task_id_by_path(self, expected_path):
        for call in self.download_calls:
            if str(call.get("path") or "") == str(expected_path or ""):
                return self._gopeed_task_id
        return ""

    def pause_task(self, task_id):
        self.pause_calls.append(task_id)
        self.paused = True
        self.release.set()

    def continue_task(self, task_id):
        self.paused = False

    def download(self, file_info, dest_dir, progress_callback=None):
        info = dict(file_info or {})
        name = str(info.get("name") or "file.bin")
        size = int(info.get("size") or 0)
        target = Path(str(dest_dir or "")) / name
        self.download_calls.append({"path": str(target), "name": name})
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"\0" * (size // 2))
        self.started.set()
        self.release.wait(timeout=10)
        if self.paused:
            self.paused = False
            self.release.clear()
            raise GopeedPaused(self._gopeed_task_id)
        target.write_bytes(b"\0" * size)
        return str(target)


def _wait_until(predicate, timeout=5.0, interval=0.05):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(interval)
    return predicate()


class TransferPauseTests(unittest.TestCase):
    def _service(self, downloader, tmp):
        return TransferService(
            driver=_NoTargetDriver(),
            downloaders={"quark": downloader},
            transfer_dir="/Alist/影视/moviepilot/转存",
            download_dir=tmp,
            organize_enabled=False,
        )

    def test_running_phase_pause_keeps_partial_and_marks_paused(self):
        """running-phase：下载进行中暂停 → 子任务 paused，半成品与路径保留。"""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        downloader = _PausableDownloader()
        service = self._service(downloader, tmp.name)
        child_id = service.create(
            "quark", {"id": "f1", "name": "剧 S01E01.mkv", "size": 1000},
            parent_task_id="subscribe:1",
        )
        self.assertTrue(downloader.started.wait(timeout=5))
        paused = service.pause_parent("subscribe:1")
        self.assertEqual(paused, 1)
        self.assertEqual(downloader.pause_calls, ["gopeed-task-1"])
        self.assertTrue(_wait_until(
            lambda: str((service.get(child_id) or {}).get("status") or "") == "paused"
        ))
        child = service.get(child_id) or {}
        self.assertEqual(child.get("status"), "paused")
        self.assertEqual(child.get("gopeed_task_id"), "gopeed-task-1")
        # local_path 不进公开字典（_public 剥掉），从内部字典断言保留：
        # 恢复时按它反查已暂停的 Gopeed 任务，清掉就续不上了。
        local_path = str(service._tasks[child_id].get("local_path") or "")
        self.assertTrue(local_path)
        partial = Path(local_path)
        self.assertTrue(partial.exists())
        self.assertEqual(partial.stat().st_size, 500)

    def test_resume_after_pause_continues_and_completes(self):
        """暂停后恢复：沿用原路径断点续传，文件下完、子任务成功。"""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        downloader = _PausableDownloader()
        service = self._service(downloader, tmp.name)
        child_id = service.create(
            "quark", {"id": "f1", "name": "剧 S01E01.mkv", "size": 1000},
            parent_task_id="subscribe:1",
        )
        self.assertTrue(downloader.started.wait(timeout=5))
        self.assertEqual(service.pause_parent("subscribe:1"), 1)
        self.assertTrue(_wait_until(
            lambda: str((service.get(child_id) or {}).get("status") or "") == "paused"
        ))
        local_path = str(service._tasks[child_id].get("local_path") or "")
        downloader.started.clear()
        downloader.release.clear()
        self.assertTrue(service.resume_task(child_id))
        self.assertTrue(downloader.started.wait(timeout=5))
        # 第二次 download 沿用原路径，不加消歧后缀。
        self.assertEqual(
            downloader.download_calls[-1]["path"], local_path
        )
        downloader.release.set()
        self.assertTrue(_wait_until(
            lambda: str((service.get(child_id) or {}).get("status") or "") == "success",
            timeout=5.0,
        ))
        self.assertEqual(Path(local_path).stat().st_size, 1000)

    def test_postprocessing_phase_pause_parent_returns_zero(self):
        """postprocessing-phase：子任务已不在进行中，pause_parent 返回 0。

        整理进行中没有进行中的 Gopeed 下载，插件入口据此回落取消逻辑，
        不把整理中的任务当下载暂停。
        """
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        downloader = _PausableDownloader()
        service = self._service(downloader, tmp.name)
        child_id = service.create(
            "quark", {"id": "f1", "name": "剧 S01E01.mkv", "size": 1000},
            parent_task_id="subscribe:1",
        )
        self.assertTrue(downloader.started.wait(timeout=5))
        downloader.release.set()
        self.assertTrue(_wait_until(
            lambda: str((service.get(child_id) or {}).get("status") or "") == "success",
            timeout=5.0,
        ))
        self.assertEqual(service.pause_parent("subscribe:1"), 0)
        self.assertEqual(downloader.pause_calls, [])

    def test_resume_only_paused_with_gopeed_task_id(self):
        self.assertFalse(TransferService(
            driver=_NoTargetDriver(), download_dir=tempfile.mkdtemp(),
            organize_enabled=False,
        ).resume_task("cross:nope"))


# ---------- 插件入口层：stop/start_torrents 分支 ----------


class _Torrent:
    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)


class _File:
    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)


class _FakeSystemConfig:
    def __init__(self, downloaders=None):
        self.downloaders = list(downloaders or [])
        self.set_calls = 0

    def get(self, key):
        return list(self.downloaders)

    def set(self, key, value):
        self.downloaders = list(value)
        self.set_calls += 1


_PAUSE_TASKS = [
    {
        "id": "subscribe:123",
        "title": "谷雨",
        "media_type": "电视剧",
        "year": "2026",
        "season": 1,
        "target_episodes": [21, 22],
        "status": "transferring",
        "progress": 45,
        "transferred": 450,
        "total": 1000,
        "speed_bytes_per_second": 2097152,
        "current_file": "",
    },
]


def _load_plugin_module():
    module = sys.modules.get("cloudsubscribex")
    if isinstance(getattr(module, "__dict__", {}).get("CloudSubscribeX"), type):
        return module
    app_schemas = ensure_package("app.schemas")
    app_schemas.DownloaderTorrent = _Torrent
    app_schemas.DownloaderFile = _File
    app_schemas.Notification = _Torrent
    types_mod = ensure_package("app.schemas.types")

    class _SystemConfigKey:
        Downloaders = "Downloaders"

    types_mod.SystemConfigKey = _SystemConfigKey

    class _TorrentQueryStatus:
        ALL = "all"

    types_mod.TorrentQueryStatus = _TorrentQueryStatus

    class _EventManager:
        def register(self, *args, **kwargs):
            def deco(fn):
                return fn

            return deco

    app_core_event = ensure_package("app.core.event")
    app_core_event.eventmanager = _EventManager()
    app_core_event.Event = object

    class _PluginBase:
        def __init__(self, *args, **kwargs):
            pass

    ensure_package("app.plugins")._PluginBase = _PluginBase
    install_app_mocks(
        "app.core", "app.core.config", "app.api", "app.api.endpoints",
        "app.api.endpoints.plugin",
        "app.db", "app.db.subscribe_oper", "app.helper.mediaserver",
        "app.core.plugin",
        "apscheduler", "apscheduler.schedulers",
        "apscheduler.schedulers.background",
        "apscheduler.triggers", "apscheduler.triggers.cron",
        "apscheduler.triggers.interval", "pytz",
        "cloudsubscribex", "cloudsubscribex.core", "cloudsubscribex.utils",
        "cloudsubscribex.notify.templates",
        "cloudsubscribex.downloader.aria2", "cloudsubscribex.core.api",
        "cloudsubscribex.core.hook", "cloudsubscribex.core.legacy_migration",
        "cloudsubscribex.core.media_scope", "cloudsubscribex.core.services",
        "cloudsubscribex.core.storage", "cloudsubscribex.core.retry_policy",
        "cloudsubscribex.core.task_center", "cloudsubscribex.core.subscribe",
        "cloudsubscribex.drive", "cloudsubscribex.drive.scanner",
        "cloudsubscribex.handlers", "cloudsubscribex.search",
        "cloudsubscribex.search_core.scanner", "cloudsubscribex.subscribe",
        "cloudsubscribex.utils.file_parser", "cloudsubscribex.utils.http_client",
        "cloudsubscribex.core.services.upload_quota",
    )
    install_core_delegation()
    sys.modules["app.core.config"].settings = SimpleNamespace(
        API_TOKEN="test-token-123"
    )
    return load_module(
        "cloudsubscribex", "plugins.v3/cloudsubscribex/__init__.py"
    )


class _FakeTransferManager:
    def __init__(self, paused_count=0):
        self.paused_count = paused_count
        self.pause_calls = []

    def pause_parent(self, parent_task_id):
        self.pause_calls.append(parent_task_id)
        return self.paused_count


def _pause_plugin(paused_count=0):
    module = _load_plugin_module()
    plugin = module.CloudSubscribeX.__new__(module.CloudSubscribeX)
    plugin.systemconfig = _FakeSystemConfig([
        {"name": "Qbittorrent", "type": "Qbittorrent", "enabled": True},
    ])
    plugin._serialize_runtime_tasks = lambda: [dict(task) for task in _PAUSE_TASKS]
    plugin._sync_tasks = {
        "subscribe:123": {
            "id": "subscribe:123", "title": "谷雨",
            "status": "transferring", "phase": "整理中",
            "stop_event": threading.Event(),
            "paused": False, "finished_at": None, "progress": 45,
        },
    }
    plugin._sync_tasks_lock = threading.RLock()
    plugin._transfer_service = _FakeTransferManager(paused_count=paused_count)
    plugin._stop_calls = []
    plugin.api_stop_sync_task = lambda task_id: (
        plugin._stop_calls.append(task_id),
        {"success": True, "message": "已请求停止"},
    )[1]
    plugin._resume_calls = []
    plugin.api_resume_sync_task = lambda task_id: (
        plugin._resume_calls.append(task_id),
        {"success": True, "message": "已恢复"},
    )[1]
    return plugin


class PluginPauseEntryTests(unittest.TestCase):
    def test_stop_running_phase_true_pauses_without_cancel(self):
        """running-phase：有进行中 Gopeed 下载 → 真暂停，不走取消。"""
        plugin = _pause_plugin(paused_count=2)
        from cloudsubscribex.core.downloader_view import task_hash

        self.assertTrue(
            plugin.stop_torrents(hashs=[task_hash("subscribe:123")])
        )
        self.assertEqual(plugin._transfer_service.pause_calls, ["subscribe:123"])
        self.assertEqual(plugin._stop_calls, [])
        task = plugin._sync_tasks["subscribe:123"]
        self.assertEqual(task["status"], "stopped")
        self.assertTrue(task["paused"])
        self.assertTrue(task["stop_event"].is_set())
        self.assertIsNotNone(task.get("finished_at"))

    def test_stop_postprocessing_phase_falls_back_to_cancel(self):
        """postprocessing-phase：无进行中 Gopeed 下载 → 回落原有停止逻辑。"""
        plugin = _pause_plugin(paused_count=0)
        from cloudsubscribex.core.downloader_view import task_hash

        self.assertTrue(
            plugin.stop_torrents(hashs=[task_hash("subscribe:123")])
        )
        self.assertEqual(plugin._transfer_service.pause_calls, ["subscribe:123"])
        self.assertEqual(plugin._stop_calls, ["subscribe:123"])
        task = plugin._sync_tasks["subscribe:123"]
        self.assertFalse(task.get("paused"))

    def test_start_resumes_paused_parent(self):
        """start_torrents 按 hash 恢复已暂停的父任务。"""
        plugin = _pause_plugin(paused_count=0)
        from cloudsubscribex.core.downloader_view import task_hash

        self.assertTrue(
            plugin.start_torrents(hashs=[task_hash("subscribe:123")])
        )
        self.assertEqual(plugin._resume_calls, ["subscribe:123"])

    def test_start_unknown_hash_returns_false(self):
        plugin = _pause_plugin(paused_count=0)
        self.assertFalse(plugin.start_torrents(hashs=["a" * 40]))
        self.assertEqual(plugin._resume_calls, [])


if __name__ == "__main__":
    unittest.main()
