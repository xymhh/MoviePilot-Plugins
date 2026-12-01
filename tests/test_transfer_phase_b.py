"""阶段 B（transfer / downloader 模块）单测：新 TransferService 走 driver-p115。

用仓库 tests/ 的 mock 环境 + unittest 跑（pytest 跑不起来）。
不发任何真实网络请求：115 客户端一律用 FakeP115Client 替身
（复用阶段 A 测试文件的替身与驱动组装），夸克下载器一律用假实现，
下载引擎用本地 HTTP 服务器验证。

覆盖：115 来源直接进转存目录（移动 / 分享转存）、夸克下载到本地
再上传（秒传命中 / 未命中）、去重跳过（目标已存在不重复下载）、
download_only（只下载到本地、归 MP 整理、钩子不触发）、钩子防抖
（多次完成只触发一次；开关关时不触发）、队列/进度/等待/取消、
下载失败任务记 failed、每日额度超限 skipped、驱动未就绪失败、
旧 manager 只读接口的最小等价物（cache_info / delete_cache /
active_cache_keys）、create_from_cloud_file 旧签名兼容、
QuarkDownloader 委托、下载引擎本地验证。
"""

from __future__ import annotations

import importlib.util
import os
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import MagicMock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__))))

from plugin_env import (  # noqa: E402
    REPO_ROOT,
    install_app_mocks,
    load_module,
    register_package,
)
from test_driver_p115_phase_a import (  # noqa: E402
    MODS,
    FakeP115Client,
    _make_driver,
    _raw_file_item,
)

TRANSFER_DIR = "/转存"
DOWNLOAD_DIR_NAME = "transfer-phase-b-downloads"


def _load_transfer_modules():
    """加载 downloader + transfer 两个新包（只依赖标准库 + core.cloud 等）。"""
    install_app_mocks()
    register_package("cloudsubscribex", paths=["plugins.v3/cloudsubscribex"])
    register_package(
        "cloudsubscribex.core", paths=["plugins.v3/cloudsubscribex/core"]
    )
    register_package(
        "cloudsubscribex.core.aria2",
        paths=["plugins.v3/cloudsubscribex/core/aria2"],
    )
    register_package(
        "cloudsubscribex.downloader",
        paths=["plugins.v3/cloudsubscribex/downloader"],
    )
    register_package(
        "cloudsubscribex.transfer",
        paths=["plugins.v3/cloudsubscribex/transfer"],
    )
    mods = {}
    for name in ("cloud", "bypass_guard"):
        mods[name] = load_module(
            f"cloudsubscribex.core.{name}",
            f"plugins.v3/cloudsubscribex/core/{name}.py",
        )
    for name in ("rpc", "service"):
        mods[f"aria2_{name}"] = load_module(
            f"cloudsubscribex.core.aria2.{name}",
            f"plugins.v3/cloudsubscribex/core/aria2/{name}.py",
        )
    # 包 __init__：load_module 会把 __package__ 置成父包（错），这里按包加载。
    aria2_path = os.path.join(
        REPO_ROOT, "plugins.v3/cloudsubscribex/core/aria2/__init__.py"
    )
    spec = importlib.util.spec_from_file_location(
        "cloudsubscribex.core.aria2", aria2_path,
        submodule_search_locations=[os.path.dirname(aria2_path)],
    )
    aria2_pkg = importlib.util.module_from_spec(spec)
    aria2_pkg.__package__ = "cloudsubscribex.core.aria2"
    sys.modules["cloudsubscribex.core.aria2"] = aria2_pkg
    spec.loader.exec_module(aria2_pkg)
    mods["aria2"] = aria2_pkg
    for name in ("download", "base", "quark"):
        mods[f"downloader_{name}"] = load_module(
            f"cloudsubscribex.downloader.{name}",
            f"plugins.v3/cloudsubscribex/downloader/{name}.py",
        )
    for name in ("hooks", "service"):
        mods[f"transfer_{name}"] = load_module(
            f"cloudsubscribex.transfer.{name}",
            f"plugins.v3/cloudsubscribex/transfer/{name}.py",
        )
    return mods


TMODS = _load_transfer_modules()
TransferService = TMODS["transfer_service"].TransferService
DebouncedOrganizeTrigger = TMODS["transfer_hooks"].DebouncedOrganizeTrigger
QuarkDownloader = TMODS["downloader_quark"].QuarkDownloader
CloudFile = TMODS["cloud"].CloudFile


class _DynamicFakeClient(FakeP115Client):
    """目录列表按阶段出现：转存/上传完成前为空，完成后出现目标文件。

    ``appear_after``：``{"fs_move": [raw_item, ...]}`` /
    ``{"upload_file_init": [raw_item, ...]}``——对应操作发生后，
    其条目追加进 123 号目录（测试用转存目录的 cid）的列表。
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.appear_after = {}
        self._appeared = set()

    def _maybe_appear(self, method):
        if method in self.appear_after and method not in self._appeared:
            self._appeared.add(method)
            listing = self.dir_listings.setdefault(123, [])
            listing.extend(self.appear_after[method])

    def fs_move(self, payload, pid=0, **kwargs):
        out = super().fs_move(payload, pid=pid, **kwargs)
        self._maybe_appear("fs_move")
        return out

    def upload_file_init(self, *args, **kwargs):
        out = super().upload_file_init(*args, **kwargs)
        self._maybe_appear("upload_file_init")
        return out


class FakeDownloader:
    """假来源下载器：按预设把内容写到目标目录，可注入失败/慢速。"""

    def __init__(self, files=None, fail_with=None, delay=0.0):
        # files: {name: bytes}
        self.files = dict(files or {})
        self.downloaded = []  # (name, dest)
        self.resolve_calls = []
        self.fail_with = fail_with
        self.delay = delay

    def resolve(self, share_url):
        self.resolve_calls.append(share_url)
        if not self.files:
            raise RuntimeError("分享中没有文件")
        name, content = next(iter(self.files.items()))
        return {"id": "q1", "name": name, "size": len(content),
                "sha1": "", "md5": ""}

    def download(self, file_info, dest_dir, progress_callback=None):
        if self.fail_with is not None:
            raise self.fail_with
        info = file_info if isinstance(file_info, dict) else {
            "id": file_info.id, "name": file_info.name,
            "size": file_info.size, "sha1": file_info.sha1,
            "md5": file_info.md5,
        }
        name = info["name"]
        content = self.files.get(name, b"x" * 100)
        dest = Path(dest_dir) / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        if progress_callback is not None and self.delay:
            # 慢速：分 5 次上报进度，让调用方有机会观测到 running 态。
            chunk = max(1, len(content) // 5)
            done = 0
            dest.write_bytes(b"")
            with open(dest, "ab") as handle:
                for start in range(0, len(content), chunk):
                    part = content[start:start + chunk]
                    handle.write(part)
                    done += len(part)
                    progress_callback(done, len(content))
                    time.sleep(self.delay)
        else:
            dest.write_bytes(content)
            if progress_callback is not None:
                progress_callback(len(content), len(content))
        self.downloaded.append((name, str(dest)))
        return str(dest)


class FakeQuota:
    """假每日上传额度：can_start / add。"""

    def __init__(self, limit_bytes=900 * 1024 * 1024 * 1024):
        self.limit_bytes = limit_bytes
        self.used = 0

    def can_start(self, size_bytes):
        if self.used + int(size_bytes or 0) > self.limit_bytes:
            return False, "每日上传额度已满"
        return True, ""

    def add(self, size_bytes):
        self.used += max(0, int(size_bytes or 0))


class FakeShareTransfer:
    """假 115 分享转存服务：记调用，返回预设结果。"""

    def __init__(self, ok=True):
        self.ok = ok
        self.transfer_file_calls = []
        self.transfer_share_calls = []
        #: 转存成功后调用的回调（测试用它把文件补进假目录列表）。
        self.on_transfer = None

    def transfer_file(self, share_url, file_id, save_path, target_name=""):
        self.transfer_file_calls.append(
            (share_url, file_id, save_path, target_name)
        )
        if self.ok and callable(self.on_transfer):
            self.on_transfer()
        return self.ok

    def transfer_share(self, share_url, save_path):
        self.transfer_share_calls.append((share_url, save_path))
        if self.ok and callable(self.on_transfer):
            self.on_transfer()
        return self.ok


class _TransferTestBase(unittest.TestCase):
    """每测 stub 驱动的分片引擎与重试退避（不真传、不 sleep）。"""

    def setUp(self):
        self.upload_mod = MODS["upload"]
        self._orig_fallback = self.upload_mod.upload_with_fallback
        self._orig_retry_delay = self.upload_mod.retry_delay
        self.fallback_calls = []

        def fake_fallback(client, local_path, save_path, **kwargs):
            self.fallback_calls.append((local_path, save_path, kwargs))
            return {"engine": "p115oss", "reused": False}

        self.upload_mod.upload_with_fallback = fake_fallback
        self.upload_mod.retry_delay = lambda *a, **k: 0.0
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.download_dir = os.path.join(self._tmp.name, DOWNLOAD_DIR_NAME)
        self.hook_calls = []

    def tearDown(self):
        self.upload_mod.upload_with_fallback = self._orig_fallback
        self.upload_mod.retry_delay = self._orig_retry_delay

    def _driver(self, fake=None, init_reuse=False, verify_size=None):
        fake = fake or FakeP115Client()
        fake.init_reuse = init_reuse
        driver = _make_driver(fake)
        if verify_size is not None:
            driver.upload_service.verify_fn = lambda p: {
                "size": verify_size, "fileid": 777,
            }
        return driver, fake

    def _service(self, driver=None, downloaders=None, **kwargs):
        kwargs.setdefault("transfer_dir", TRANSFER_DIR)
        kwargs.setdefault("download_dir", self.download_dir)
        kwargs.setdefault("max_concurrent", 2)
        kwargs.setdefault("quota", FakeQuota())
        trigger = DebouncedOrganizeTrigger(debounce_seconds=0)
        trigger.bind_trigger(lambda paths: self.hook_calls.append(list(paths)))
        kwargs.setdefault("organize_trigger", trigger)
        return TransferService(driver, downloaders=downloaders or {}, **kwargs)

    def _wait_task(self, service, task_id, timeout=10.0):
        deadline = time.time() + timeout
        while time.time() < deadline:
            task = service.get(task_id)
            if task is not None and task["status"] not in TransferService.ACTIVE:
                return task
            time.sleep(0.05)
        return service.get(task_id)


class Test115Source(_TransferTestBase):
    """115 来源：文件已在 115 内，直接移动进转存目录，不传数据。"""

    def test_move_to_transfer_dir(self):
        fake = _DynamicFakeClient()
        fake.dir_listings[123] = []
        fake.appear_after["fs_move"] = [
            _raw_file_item(3001, "单集.mkv", 1024)
        ]
        driver, _ = self._driver(fake)
        service = self._service(driver)
        task = service.create_from_cloud_file(
            "115",
            {"id": "3001", "name": "单集.mkv", "size": 1024},
            "115", TRANSFER_DIR, "单集.mkv",
        )
        done = self._wait_task(service, task["id"])
        self.assertEqual(done["status"], "success", done)
        self.assertEqual(done["method"], "move")
        self.assertEqual(done["result_file_name"], "单集.mkv")
        self.assertEqual(done["result_file_size"], 1024)
        self.assertTrue(service.wait(task["id"]))
        move_calls = [c for c in fake.calls if c[0] == "fs_move"]
        self.assertEqual(len(move_calls), 1)
        # 结果落在转存目录：整理钩子被触发（防抖 0，立即触发）。
        self.assertEqual(self.hook_calls, [[f"{TRANSFER_DIR}/单集.mkv"]])

    def test_move_dedup_reuse_skips_move(self):
        fake = FakeP115Client()
        fake.dir_listings[123] = [_raw_file_item(3001, "单集.mkv", 1024)]
        driver, _ = self._driver(fake)
        service = self._service(driver)
        task = service.create_from_cloud_file(
            "115",
            {"id": "3001", "name": "单集.mkv", "size": 1024},
            "115", TRANSFER_DIR, "单集.mkv",
        )
        done = self._wait_task(service, task["id"])
        self.assertEqual(done["status"], "success", done)
        self.assertEqual(done["method"], "reuse")
        self.assertEqual(
            [c for c in fake.calls if c[0] == "fs_move"], []
        )  # 未重复移动

    def test_share_transfer_uses_share_service(self):
        fake = FakeP115Client()
        fake.dir_listings[123] = []
        share = FakeShareTransfer(ok=True)
        driver, _ = self._driver(fake)
        service = self._service(driver, share_transfer_115=share)
        # 分享转存成功后文件才在转存目录可见：回调补列表（模拟真实转存）。
        share.on_transfer = lambda: fake.dir_listings[123].append(
            _raw_file_item(4001, "分享.mkv", 2048)
        )
        task_id = service.create(
            "115", {"id": "4001", "name": "分享.mkv", "size": 2048},
            share_url="https://115.com/s/abc123",
            target_name="分享.mkv",
        )
        done = self._wait_task(service, task_id)
        self.assertEqual(done["status"], "success", done)
        self.assertEqual(done["method"], "share")
        self.assertEqual(done["result_file_name"], "分享.mkv")
        self.assertEqual(len(share.transfer_file_calls), 1)
        self.assertEqual(
            share.transfer_file_calls[0],
            ("https://115.com/s/abc123", "4001", TRANSFER_DIR, "分享.mkv"),
        )
        self.assertEqual(self.hook_calls, [[f"{TRANSFER_DIR}/分享.mkv"]])

    def test_share_transfer_failure_marks_failed(self):
        fake = FakeP115Client()
        fake.dir_listings[123] = []
        share = FakeShareTransfer(ok=False)
        driver, _ = self._driver(fake)
        service = self._service(driver, share_transfer_115=share)
        task_id = service.create(
            "115", {"id": "4001", "name": "分享.mkv", "size": 2048},
            share_url="https://115.com/s/abc123",
            target_name="分享.mkv",
        )
        done = self._wait_task(service, task_id)
        self.assertEqual(done["status"], "failed", done)
        self.assertIn("115 分享转存失败", done["error"])


class TestQuarkSource(_TransferTestBase):
    """夸克来源：下载到本地再上传到 115 转存目录。"""

    def test_download_then_upload(self):
        content = b"q" * 2048
        fake = _DynamicFakeClient()
        fake.dir_listings[123] = []
        fake.appear_after["upload_file_init"] = [
            _raw_file_item(777, "夸克剧集.mkv", len(content))
        ]
        driver, _ = self._driver(fake, verify_size=len(content))
        downloader = FakeDownloader({"夸克剧集.mkv": content})
        service = self._service(driver, {"quark": downloader})
        task = service.create_from_cloud_file(
            "quark",
            {"id": "q1", "name": "夸克剧集.mkv", "size": len(content)},
            "115", TRANSFER_DIR, "夸克剧集.mkv",
        )
        done = self._wait_task(service, task["id"])
        self.assertEqual(done["status"], "success", done)
        self.assertEqual(done["method"], "upload")
        self.assertEqual(done["result_file_name"], "夸克剧集.mkv")
        self.assertEqual(len(downloader.downloaded), 1)
        self.assertEqual(len(self.fallback_calls), 1)  # 真实上传发生过
        # 上传完本地中继文件已清理。
        self.assertFalse(os.path.exists(downloader.downloaded[0][1]))
        self.assertEqual(self.hook_calls, [[f"{TRANSFER_DIR}/夸克剧集.mkv"]])

    def test_rapid_hit_zero_transfer(self):
        content = b"q" * 1024
        fake = _DynamicFakeClient()
        fake.dir_listings[123] = []
        fake.appear_after["upload_file_init"] = [
            _raw_file_item(777, "夸克剧集.mkv", len(content))
        ]
        driver, _ = self._driver(fake, init_reuse=True, verify_size=len(content))
        downloader = FakeDownloader({"夸克剧集.mkv": content})
        service = self._service(driver, {"quark": downloader})
        task = service.create_from_cloud_file(
            "quark",
            {"id": "q1", "name": "夸克剧集.mkv", "size": len(content)},
            "115", TRANSFER_DIR, "夸克剧集.mkv",
        )
        done = self._wait_task(service, task["id"])
        self.assertEqual(done["status"], "success", done)
        self.assertEqual(done["method"], "rapid")
        self.assertEqual(self.fallback_calls, [])  # 秒传命中，零传输
        self.assertEqual(len(downloader.downloaded), 1)

    def test_dedup_reuse_skips_download(self):
        content = b"q" * 1024
        fake = FakeP115Client()
        fake.dir_listings[123] = [_raw_file_item(777, "夸克剧集.mkv", len(content))]
        driver, _ = self._driver(fake)
        downloader = FakeDownloader({"夸克剧集.mkv": content})
        service = self._service(driver, {"quark": downloader})
        task = service.create_from_cloud_file(
            "quark",
            {"id": "q1", "name": "夸克剧集.mkv", "size": len(content)},
            "115", TRANSFER_DIR, "夸克剧集.mkv",
        )
        done = self._wait_task(service, task["id"])
        self.assertEqual(done["status"], "success", done)
        self.assertEqual(done["method"], "reuse")
        self.assertEqual(downloader.downloaded, [])  # 未重复下载
        self.assertEqual(self.fallback_calls, [])

    def test_download_only_keeps_local_file(self):
        content = b"q" * 512
        fake = FakeP115Client()
        fake.dir_listings[123] = []
        driver, _ = self._driver(fake)
        downloader = FakeDownloader({"夸克剧集.mkv": content})
        service = self._service(driver, {"quark": downloader})
        task = service.create_from_cloud_file(
            "quark",
            {"id": "q1", "name": "夸克剧集.mkv", "size": len(content)},
            "115", TRANSFER_DIR, "夸克剧集.mkv",
            download_only=True,
        )
        done = self._wait_task(service, task["id"])
        self.assertEqual(done["status"], "success", done)
        self.assertEqual(done["method"], "download_only")
        local_path = done["result_local_path"]
        self.assertTrue(local_path.startswith(self.download_dir))
        self.assertTrue(os.path.isfile(local_path))  # 归 MP 整理所有，不删
        self.assertEqual(self.fallback_calls, [])  # 未上传
        self.assertEqual(self.hook_calls, [])  # 本地下载路径不触发整理钩子

    def test_download_failure_marks_failed(self):
        fake = FakeP115Client()
        fake.dir_listings[123] = []
        driver, _ = self._driver(fake)
        downloader = FakeDownloader(
            {"夸克剧集.mkv": b"q" * 100},
            fail_with=RuntimeError("夸克直链失效"),
        )
        service = self._service(driver, {"quark": downloader})
        task = service.create_from_cloud_file(
            "quark",
            {"id": "q1", "name": "夸克剧集.mkv", "size": 100},
            "115", TRANSFER_DIR, "夸克剧集.mkv",
        )
        done = self._wait_task(service, task["id"])
        self.assertEqual(done["status"], "failed", done)
        self.assertIn("夸克直链失效", done["error"])
        self.assertFalse(service.wait(task["id"]))
        self.assertEqual(self.fallback_calls, [])
        self.assertEqual(self.hook_calls, [])

    def test_share_url_resolved_by_downloader(self):
        content = b"q" * 256
        fake = _DynamicFakeClient()
        fake.dir_listings[123] = []
        fake.appear_after["upload_file_init"] = [
            _raw_file_item(777, "分享文件.mkv", len(content))
        ]
        driver, _ = self._driver(fake, verify_size=len(content))
        downloader = FakeDownloader({"分享文件.mkv": content})
        service = self._service(driver, {"quark": downloader})
        task_id = service.create(
            "quark", share_url="https://pan.quark.cn/s/xyz",
            target_name="分享文件.mkv",
        )
        done = self._wait_task(service, task_id)
        self.assertEqual(downloader.resolve_calls, ["https://pan.quark.cn/s/xyz"])
        self.assertEqual(done["status"], "success", done)
        self.assertEqual(done["method"], "upload")

    def test_missing_downloader_fails_cleanly(self):
        fake = FakeP115Client()
        fake.dir_listings[123] = []
        driver, _ = self._driver(fake)
        service = self._service(driver, {})  # 未注册任何下载器
        task = service.create_from_cloud_file(
            "quark",
            {"id": "q1", "name": "夸克剧集.mkv", "size": 100},
            "115", TRANSFER_DIR, "夸克剧集.mkv",
        )
        done = self._wait_task(service, task["id"])
        self.assertEqual(done["status"], "failed", done)
        self.assertIn("未配置 quark 下载器", done["error"])


class TestQuotaAndDriver(_TransferTestBase):
    """额度与驱动未就绪。"""

    def test_quota_exceeded_skips_task(self):
        fake = FakeP115Client()
        fake.dir_listings[123] = []
        driver, _ = self._driver(fake)
        downloader = FakeDownloader({"夸克剧集.mkv": b"q" * 100})
        service = self._service(
            driver, {"quark": downloader}, quota=FakeQuota(limit_bytes=0)
        )
        task = service.create_from_cloud_file(
            "quark",
            {"id": "q1", "name": "夸克剧集.mkv", "size": 100},
            "115", TRANSFER_DIR, "夸克剧集.mkv",
        )
        done = self._wait_task(service, task["id"])
        self.assertEqual(done["status"], "skipped", done)
        self.assertEqual(done["progress"], 100)
        self.assertEqual(downloader.downloaded, [])  # 超限直接跳过，不下载
        self.assertFalse(service.wait(task["id"]))

    def test_no_driver_fails_cleanly(self):
        downloader = FakeDownloader({"夸克剧集.mkv": b"q" * 100})
        service = self._service(None, {"quark": downloader})
        task = service.create_from_cloud_file(
            "quark",
            {"id": "q1", "name": "夸克剧集.mkv", "size": 100},
            "115", TRANSFER_DIR, "夸克剧集.mkv",
        )
        done = self._wait_task(service, task["id"])
        self.assertEqual(done["status"], "failed", done)
        self.assertIn("驱动未就绪", done["error"])

    def test_quota_counts_real_upload_only(self):
        content = b"q" * 2048
        fake = _DynamicFakeClient()
        fake.dir_listings[123] = []
        fake.appear_after["upload_file_init"] = [
            _raw_file_item(777, "夸克剧集.mkv", len(content))
        ]
        driver, _ = self._driver(fake, verify_size=len(content))
        quota = FakeQuota()
        downloader = FakeDownloader({"夸克剧集.mkv": content})
        service = self._service(driver, {"quark": downloader}, quota=quota)
        task = service.create_from_cloud_file(
            "quark",
            {"id": "q1", "name": "夸克剧集.mkv", "size": len(content)},
            "115", TRANSFER_DIR, "夸克剧集.mkv",
        )
        done = self._wait_task(service, task["id"])
        self.assertEqual(done["status"], "success", done)
        self.assertEqual(quota.used, len(content))  # 真实上传计入额度


class TestQueueProgressCancel(_TransferTestBase):
    """队列 / 进度 / 等待 / 取消。"""

    def test_progress_monotonic_and_wait(self):
        fake = FakeP115Client()
        fake.dir_listings[123] = []
        driver, _ = self._driver(fake)
        content = b"q" * 5000
        downloader = FakeDownloader({"慢文件.mkv": content}, delay=0.05)
        service = self._service(driver, {"quark": downloader})
        task = service.create_from_cloud_file(
            "quark",
            {"id": "q1", "name": "慢文件.mkv", "size": len(content)},
            "115", TRANSFER_DIR, "慢文件.mkv",
            download_only=True,
        )
        seen = []
        deadline = time.time() + 10
        while time.time() < deadline:
            current = service.get(task["id"])
            if current is None:
                break
            seen.append(current["progress"])
            if current["status"] not in TransferService.ACTIVE:
                break
            time.sleep(0.02)
        done = service.get(task["id"])
        self.assertEqual(done["status"], "success", done)
        self.assertTrue(service.wait(task["id"]))
        self.assertEqual(seen, sorted(seen))  # 进度只增不减
        self.assertGreater(max(seen), 0)
        self.assertEqual(done["progress"], 100)

    def test_cancel_marks_canceled(self):
        fake = FakeP115Client()
        fake.dir_listings[123] = []
        driver, _ = self._driver(fake)
        content = b"q" * 5000
        downloader = FakeDownloader({"慢文件.mkv": content}, delay=0.1)
        service = self._service(driver, {"quark": downloader})
        task = service.create_from_cloud_file(
            "quark",
            {"id": "q1", "name": "慢文件.mkv", "size": len(content)},
            "115", TRANSFER_DIR, "慢文件.mkv",
            download_only=True,
        )
        # 等任务进入 running 再取消。
        deadline = time.time() + 10
        while time.time() < deadline:
            current = service.get(task["id"])
            if current and current["status"] == "running":
                break
            time.sleep(0.02)
        self.assertTrue(service.cancel(task["id"]))
        done = self._wait_task(service, task["id"])
        self.assertEqual(done["status"], "canceled", done)
        self.assertFalse(service.wait(task["id"]))

    def test_max_concurrent_serializes(self):
        fake = FakeP115Client()
        fake.dir_listings[123] = []
        driver, _ = self._driver(fake)
        content = b"q" * 3000
        downloader = FakeDownloader(
            {"慢文件.mkv": content}, delay=0.05,
        )
        service = self._service(
            driver, {"quark": downloader}, max_concurrent=1,
        )
        tasks = [
            service.create_from_cloud_file(
                "quark",
                {"id": f"q{i}", "name": "慢文件.mkv", "size": len(content)},
                "115", TRANSFER_DIR, "慢文件.mkv",
                download_only=True,
            )
            for i in range(2)
        ]
        time.sleep(0.15)
        first = service.get(tasks[0]["id"])
        second = service.get(tasks[1]["id"])
        self.assertEqual(first["status"], "running")
        self.assertEqual(second["status"], "pending")  # 并发 1，第二个排队
        for task in tasks:
            self.assertTrue(service.wait(task["id"], poll_seconds=0.05))

    def test_cancel_parent_cancels_children(self):
        fake = FakeP115Client()
        fake.dir_listings[123] = []
        driver, _ = self._driver(fake)
        content = b"q" * 5000
        downloader = FakeDownloader({"慢文件.mkv": content}, delay=0.1)
        service = self._service(
            driver, {"quark": downloader}, max_concurrent=1,
        )
        tasks = [
            service.create_from_cloud_file(
                "quark",
                {"id": f"q{i}", "name": "慢文件.mkv", "size": len(content)},
                "115", TRANSFER_DIR, "慢文件.mkv",
                parent_task_id="parent-1", download_only=True,
            )
            for i in range(2)
        ]
        self.assertEqual(service.cancel_parent("parent-1"), 2)
        for task in tasks:
            done = self._wait_task(service, task["id"])
            self.assertEqual(done["status"], "canceled", done)

    def test_list_active_only_and_runtime_fields(self):
        fake = FakeP115Client()
        fake.dir_listings[123] = []
        driver, _ = self._driver(fake)
        downloader = FakeDownloader({"快文件.mkv": b"q" * 100})
        service = self._service(driver, {"quark": downloader})
        task = service.create_from_cloud_file(
            "quark",
            {"id": "q1", "name": "快文件.mkv", "size": 100},
            "115", TRANSFER_DIR, "快文件.mkv",
            parent_task_id="parent-9",
            media={"tmdb_id": 123, "media_type": "tv", "season": 1,
                   "poster": "https://example.com/poster.jpg"},
            download_only=True,
        )
        done = self._wait_task(service, task["id"])
        self.assertEqual(done["status"], "success", done)
        listed = service.list()
        self.assertEqual(len(listed), 1)
        item = listed[0]
        # runtime.py 渲染用到的字段必须都在。
        for key in ("id", "parent_task_id", "status", "phase", "progress",
                    "transferred", "total", "downloaded_bytes",
                    "uploaded_bytes", "stage_transferred", "stage_total",
                    "speed_bytes_per_second", "message", "poster",
                    "tmdb_id", "media_type", "season"):
            self.assertIn(key, item, key)
        self.assertEqual(item["poster"], "https://example.com/poster.jpg")
        self.assertEqual(item["media_type"], "电视剧")
        self.assertEqual(service.list(active_only=True), [])
        self.assertIn("pending", TransferService.ACTIVE)
        self.assertIn("running", TransferService.ACTIVE)

    def test_legacy_cache_compat_methods(self):
        fake = FakeP115Client()
        driver, _ = self._driver(fake)
        service = self._service(driver, {})
        info = service.cache_info(
            "quark", {"id": "q1", "name": "x.mkv", "size": 10},
            target_name="x.mkv",
        )
        self.assertEqual(info["cache_status"], "missing")
        self.assertEqual(info["cache_size"], 0)
        self.assertEqual(service.delete_cache("anything"), 0)
        self.assertEqual(service.active_cache_keys(), set())
        self.assertEqual(service.active_cache_names(), set())


class TestOrganizeHook(_TransferTestBase):
    """转存后整理钩子：防抖 + 开关。"""

    def _service_with_hook(self, driver, debounce_seconds, enabled=True):
        trigger = DebouncedOrganizeTrigger(debounce_seconds=debounce_seconds)
        trigger.bind_trigger(lambda paths: self.hook_calls.append(list(paths)))
        return self._service(
            driver, {}, organize_trigger=trigger,
            organize_enabled=enabled,
        )

    def test_debounce_many_completions_one_trigger(self):
        fake = FakeP115Client()
        fake.dir_listings[123] = [_raw_file_item(1, "已存在.mkv", 100)]
        driver, _ = self._driver(fake)
        service = self._service_with_hook(driver, debounce_seconds=60)
        # 三个去重任务快速成功：防抖窗口内只应触发一次（flush 后）。
        for i in range(3):
            task = service.create_from_cloud_file(
                "115",
                {"id": "1", "name": "已存在.mkv", "size": 100},
                "115", TRANSFER_DIR, "已存在.mkv",
            )
            self._wait_task(service, task["id"])
        self.assertEqual(self.hook_calls, [])  # 60 秒防抖未到，不触发
        service._organize_trigger.flush()
        self.assertEqual(len(self.hook_calls), 1)
        self.assertEqual(
            self.hook_calls[0], [f"{TRANSFER_DIR}/已存在.mkv"]
        )

    def test_hook_disabled_never_fires(self):
        fake = FakeP115Client()
        fake.dir_listings[123] = [_raw_file_item(1, "已存在.mkv", 100)]
        driver, _ = self._driver(fake)
        service = self._service_with_hook(
            driver, debounce_seconds=0, enabled=False,
        )
        task = service.create_from_cloud_file(
            "115",
            {"id": "1", "name": "已存在.mkv", "size": 100},
            "115", TRANSFER_DIR, "已存在.mkv",
        )
        done = self._wait_task(service, task["id"])
        self.assertEqual(done["status"], "success", done)
        service._organize_trigger.flush()
        self.assertEqual(self.hook_calls, [])

    def test_bind_trigger_replaces_noop(self):
        trigger = DebouncedOrganizeTrigger(debounce_seconds=0)
        calls = []
        trigger.bind_trigger(calls.append)
        trigger.request_organize(["/转存/a.mkv"])
        self.assertEqual(calls, [["/转存/a.mkv"]])
        trigger.bind_trigger(None)
        trigger.request_organize(["/转存/b.mkv"])  # 空操作，不抛错
        self.assertEqual(calls, [["/转存/a.mkv"]])


class TestQuarkDownloader(unittest.TestCase):
    """QuarkDownloader：委托 drive/quark 的现成能力，不复制实现。"""

    def test_resolve_and_download(self):
        files = MagicMock()
        share = MagicMock()
        share.list_share_files.return_value = [
            {"id": "q1", "name": "分享.mkv", "size": 10,
             "sha1": "aabb", "md5": "", "is_dir": False},
        ]

        def fake_download(file_item, local_path, progress_callback=None,
                          stop_requested=None, preserve_partial=False,
                          download_threads=5):
            Path(local_path).write_bytes(b"0123456789")
            if progress_callback is not None:
                progress_callback(10, 10)
            return local_path

        files.download_file.side_effect = fake_download
        downloader = QuarkDownloader(files, share)
        info = downloader.resolve("https://pan.quark.cn/s/abc")
        self.assertEqual(info["name"], "分享.mkv")
        self.assertEqual(info["size"], 10)
        with tempfile.TemporaryDirectory() as tmp:
            local = downloader.download(info, tmp)
            self.assertEqual(Path(local).read_bytes(), b"0123456789")
            args = files.download_file.call_args
            self.assertEqual(args[0][0].id, "q1")
            self.assertEqual(args[0][0].name, "分享.mkv")

    def test_missing_services_raise_clear_errors(self):
        downloader = QuarkDownloader(None, None)
        with self.assertRaisesRegex(RuntimeError, "夸克分享解析未就绪"):
            downloader.resolve("https://pan.quark.cn/s/abc")
        with self.assertRaisesRegex(RuntimeError, "夸克下载未就绪"):
            downloader.download({"id": "q1", "name": "x.mkv"}, "/tmp")


class TestDownloadEngine(unittest.TestCase):
    """下载引擎（原 core/transfer.py 的 HttpFileDownloadService）本地验证。"""

    def test_download_from_local_http_server(self):
        service_mod = TMODS["downloader_download"]
        HttpFileDownloadService = service_mod.HttpFileDownloadService
        payload = b"hello-download-engine" * 100

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                body = payload
                range_header = self.headers.get("Range")
                if range_header:
                    start, _, end = range_header.replace(
                        "bytes=", ""
                    ).partition("-")
                    start = int(start or 0)
                    end = int(end) if end else len(body) - 1
                    body = body[start:end + 1]
                    self.send_response(206)
                    self.send_header(
                        "Content-Range",
                        f"bytes {start}-{end}/{len(payload)}",
                    )
                else:
                    self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Accept-Ranges", "bytes")
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            port = server.server_address[1]
            url = f"http://127.0.0.1:{port}/file.mkv"

            def resolver(file_item):
                return url, {}

            engine = HttpFileDownloadService(resolver, concurrency=2)
            cloud_file = CloudFile(
                id="x", name="file.mkv", is_directory=False,
                size=len(payload),
            )
            with tempfile.TemporaryDirectory() as tmp:
                local = os.path.join(tmp, "file.mkv")
                result = engine.download_file(cloud_file, local)
                self.assertEqual(Path(result).read_bytes(), payload)
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
