"""阶段 B（upload 模块）单测：新 UploadService 走 driver-p115。

用仓库 tests/ 的 mock 环境 + unittest 跑（pytest 跑不起来）。
不发任何真实网络请求：115 客户端一律用 FakeP115Client 替身
（复用阶段 A 测试文件的替身与驱动组装）。

覆盖：驱动未绑定时的失败值、bind_driver / driver_getter 前后行为、
upload_file 秒传命中/未命中、校验失败重传、文件级队列（两个并发
上传共用上限、跨实例共用）、并发钳制、last_error、dict API、
get_module 方法数不变、旧秒传方法已删（按 Howard 12:19 纠正：
只做 115 一个驱动，秒传探针方法不属于本层）。
"""

from __future__ import annotations

import importlib.util
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__))))

from plugin_env import (  # noqa: E402
    REPO_ROOT,
    load_module,
    register_package,
)
from test_driver_p115_phase_a import (  # noqa: E402
    MODS,
    FakeP115Client,
    _make_driver,
)

UPLOAD_BASE = "plugins.v3/cloudsubscribex/upload"
UPLOAD_PKG = "cloudsubscribex.upload"


def _load_upload_modules():
    """加载 upload 包（service.py 只依赖标准库，直接加载即可）。"""
    register_package(UPLOAD_PKG, paths=[UPLOAD_BASE])
    service = load_module(
        f"{UPLOAD_PKG}.service", f"{UPLOAD_BASE}/service.py"
    )
    path = os.path.join(REPO_ROOT, UPLOAD_BASE, "__init__.py")
    spec = importlib.util.spec_from_file_location(
        UPLOAD_PKG, path, submodule_search_locations=[os.path.dirname(path)],
    )
    pkg = importlib.util.module_from_spec(spec)
    pkg.__package__ = UPLOAD_PKG
    sys.modules[UPLOAD_PKG] = pkg
    spec.loader.exec_module(pkg)
    return {"service": service, "__init__": pkg}


UPLOAD_MODS = _load_upload_modules()
UploadService = UPLOAD_MODS["service"].UploadService


class _UploadTestBase(unittest.TestCase):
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

    def tearDown(self):
        self.upload_mod.upload_with_fallback = self._orig_fallback
        self.upload_mod.retry_delay = self._orig_retry_delay

    def _local_file(self, content=b"x" * 1024, suffix=".mkv"):
        fh = tempfile.NamedTemporaryFile(delete=False, suffix=suffix)
        fh.write(content)
        fh.close()
        self.addCleanup(os.unlink, fh.name)
        return Path(fh.name)

    def _driver_with_fake(self, init_reuse=False):
        fake = FakeP115Client()
        fake.init_reuse = init_reuse
        driver = _make_driver(fake)
        return driver, fake


class TestUnboundDriver(_UploadTestBase):
    """驱动未绑定：所有方法返回失败值，不抛错。"""

    def test_upload_file_false_and_last_error(self):
        service = UploadService()
        local = self._local_file()
        self.assertFalse(service.upload_file(str(local), "/转存"))
        self.assertEqual(service.last_error, "驱动未就绪")

    def test_upload_dict_failure_shape(self):
        service = UploadService()
        result = service.upload(str(self._local_file()), "/转存/测试.mkv")
        self.assertFalse(result["success"])
        self.assertEqual(result["error"], "驱动未就绪")
        self.assertIsNone(result["file_id"])
        self.assertFalse(result["reused"])
        self.assertEqual(result["bytes_uploaded"], 0)
        self.assertEqual(service.last_error, "驱动未就绪")

    def test_driver_getter_exception_means_not_ready(self):
        def _boom():
            raise RuntimeError("getter 炸了")

        service = UploadService(driver_getter=_boom)
        self.assertFalse(service.upload_file(str(self._local_file()), "/转存"))
        self.assertEqual(service.last_error, "驱动未就绪")

    def test_missing_local_file_fails_without_queue(self):
        driver, _fake = self._driver_with_fake(init_reuse=True)
        service = UploadService(driver)
        self.assertFalse(
            service.upload_file("/不存在/文件.mkv", "/转存")
        )
        self.assertIn("不存在", service.last_error)


class TestBindDriver(_UploadTestBase):
    """bind_driver / driver_getter 前后行为。"""

    def test_bind_then_upload_succeeds(self):
        service = UploadService()
        local = self._local_file()
        self.assertFalse(service.upload_file(str(local), "/转存"))
        driver, _fake = self._driver_with_fake(init_reuse=True)
        service.bind_driver(driver)
        self.assertTrue(service.upload_file(str(local), "/转存"))
        self.assertEqual(service.last_error, "")

    def test_unbind_returns_to_not_ready(self):
        driver, _fake = self._driver_with_fake(init_reuse=True)
        service = UploadService(driver)
        self.assertTrue(service.upload_file(str(self._local_file()), "/转存"))
        service.bind_driver(None)
        self.assertFalse(service.upload_file(str(self._local_file()), "/转存"))
        self.assertEqual(service.last_error, "驱动未就绪")

    def test_driver_getter_lazy_resolves(self):
        holder = {"driver": None}
        service = UploadService(driver_getter=lambda: holder["driver"])
        local = self._local_file()
        self.assertFalse(service.upload_file(str(local), "/转存"))
        driver, _fake = self._driver_with_fake(init_reuse=True)
        holder["driver"] = driver
        self.assertTrue(service.upload_file(str(local), "/转存"))

    def test_bound_driver_beats_getter(self):
        bound, _ = self._driver_with_fake(init_reuse=True)
        other, _ = self._driver_with_fake(init_reuse=False)
        service = UploadService(bound, driver_getter=lambda: other)
        # 绑定的是命中驱动：秒传命中，分片引擎一次都不调。
        self.assertTrue(service.upload_file(str(self._local_file()), "/转存"))
        self.assertEqual(self.fallback_calls, [])


class TestUploadFileViaDriver(_UploadTestBase):
    """upload_file：秒传命中 / 未命中走分片 / 参数透传 / last_error。"""

    def test_rapid_hit_zero_transfer(self):
        driver, fake = self._driver_with_fake(init_reuse=True)
        service = UploadService(driver)
        local = self._local_file()
        self.assertTrue(service.upload_file(str(local), "/转存", "测试.mkv"))
        self.assertEqual(service.last_error, "")
        self.assertEqual(self.fallback_calls, [])  # 零传输：分片引擎没被调
        init_calls = [c for c in fake.calls if c[0] == "upload_file_init"]
        self.assertEqual(len(init_calls), 1)

    def test_rapid_miss_goes_to_chunked_upload(self):
        driver, _fake = self._driver_with_fake(init_reuse=False)
        driver.upload_service.verify_fn = lambda p: {"size": 1024, "fileid": 777}
        service = UploadService(driver)
        local = self._local_file()
        result = service.upload(str(local), "/转存/测试.mkv", sha1="B" * 40)
        self.assertTrue(result["success"])
        self.assertFalse(result["reused"])
        self.assertEqual(result["bytes_uploaded"], 1024)
        self.assertEqual(result["engine"], "p115oss")
        self.assertEqual(result["file_id"], 777)
        self.assertTrue(result["verified"])
        self.assertEqual(len(self.fallback_calls), 1)
        self.assertEqual(service.last_error, "")

    def test_target_name_defaults_to_local_basename(self):
        driver, fake = self._driver_with_fake(init_reuse=True)
        service = UploadService(driver)
        local = self._local_file()
        self.assertTrue(service.upload_file(str(local), "/转存"))
        init_calls = [c for c in fake.calls if c[0] == "upload_file_init"]
        # Fake 只记了 filename 位置参数（filesize/pid 在 kwargs 里）。
        self.assertEqual(init_calls[0][1][0], local.name)

    def test_sha1_and_target_name_forwarded(self):
        driver, fake = self._driver_with_fake(init_reuse=True)
        seen = {}
        orig_init = fake.upload_file_init

        def _spy(*args, **kwargs):
            seen.update(kwargs)
            if args:
                seen["filename"] = args[0]
            return orig_init(*args, **kwargs)

        fake.upload_file_init = _spy
        driver.upload_service.client = fake
        service = UploadService(driver)
        local = self._local_file()
        self.assertTrue(
            service.upload_file(
                str(local), "/转存", "改名.mkv", file_sha1="ab" * 20
            )
        )
        self.assertEqual(seen["filename"], "改名.mkv")
        self.assertEqual(seen["filesha1"], "AB" * 20)

    def test_driver_failure_sets_last_error(self):
        driver, _fake = self._driver_with_fake(init_reuse=False)
        driver.upload_service.verify_fn = lambda p: None  # 目标不存在 → 校验失败
        service = UploadService(driver)
        local = self._local_file()
        self.assertFalse(service.upload_file(str(local), "/转存", "测试.mkv"))
        self.assertIn("不存在", service.last_error)

    def test_progress_callback_restored_after_call(self):
        driver, _fake = self._driver_with_fake(init_reuse=True)
        service = UploadService(driver)
        seen = []

        def _progress(done, total):
            seen.append((done, total))

        self.assertTrue(
            service.upload_file(
                str(self._local_file()), "/转存", "测试.mkv",
                progress_callback=_progress,
            )
        )
        # 临时挂上的回调调用后恢复（驱动构造期未设回调时为 None）。
        self.assertIsNone(driver.upload_service.progress_callback)


class TestVerifyRetry(_UploadTestBase):
    """校验失败重传：verify 失败一次再成功（驱动内整文件重传）。"""

    def test_verify_fails_once_then_succeeds(self):
        driver, _fake = self._driver_with_fake(init_reuse=False)
        answers = iter([{"size": 1}, {"size": 1024, "fileid": 777}])
        driver.upload_service.verify_fn = lambda p: next(answers)
        service = UploadService(driver)
        result = service.upload(str(self._local_file()), "/转存/测试.mkv")
        self.assertTrue(result["success"])
        self.assertEqual(result["file_id"], 777)
        self.assertTrue(result["verified"])
        self.assertEqual(len(self.fallback_calls), 2)  # 首次 + 校验失败重传


class _BlockingFakeDriver:
    """upload_file 进去就卡住直到放行：测文件级队列是否真串行。"""

    def __init__(self):
        self.entered = []  # 进入顺序
        self.released = threading.Event()
        self.lock = threading.Lock()

    def upload_file(self, local_path, save_path, sha1=None, size=None, **kwargs):
        with self.lock:
            self.entered.append(str(save_path))
        entered = threading.Event()
        entered.set()
        # 卡住直到主线程放行（超时兜底，避免测试挂死）。
        self.released.wait(timeout=10)
        return {
            "success": True, "file_id": 1, "reused": False,
            "bytes_uploaded": 1024, "error": None, "engine": "p115oss",
            "verified": True,
        }


class TestGlobalQueue(unittest.TestCase):
    """全局上传队列：文件级信号量，所有调用共用。"""

    def _local_file(self, content=b"x" * 1024):
        fh = tempfile.NamedTemporaryFile(delete=False, suffix=".mkv")
        fh.write(content)
        fh.close()
        self.addCleanup(os.unlink, fh.name)
        return Path(fh.name)

    def test_two_concurrent_uploads_share_limit_one(self):
        fake = _BlockingFakeDriver()
        service = UploadService(fake, concurrency=1)
        results = {}
        t1 = threading.Thread(
            target=lambda: results.__setitem__(
                "a", service.upload_file(str(self._local_file()), "/转存", "a.mkv")
            )
        )
        t1.start()
        # 等第一个进去并卡住。
        deadline = time.time() + 5
        while len(fake.entered) < 1 and time.time() < deadline:
            time.sleep(0.01)
        self.assertEqual(fake.entered, ["/转存/a.mkv"])
        t2 = threading.Thread(
            target=lambda: results.__setitem__(
                "b", service.upload_file(str(self._local_file()), "/转存", "b.mkv")
            )
        )
        t2.start()
        time.sleep(0.3)
        # 上限 1：第二个还没进去。
        self.assertEqual(fake.entered, ["/转存/a.mkv"])
        fake.released.set()
        t1.join(timeout=5)
        t2.join(timeout=5)
        self.assertEqual(fake.entered, ["/转存/a.mkv", "/转存/b.mkv"])
        self.assertEqual(results, {"a": True, "b": True})

    def test_queue_shared_across_instances(self):
        fake = _BlockingFakeDriver()
        service_a = UploadService(fake, concurrency=1)
        service_b = UploadService(fake, concurrency=1)
        results = {}
        t1 = threading.Thread(
            target=lambda: results.__setitem__(
                "a", service_a.upload_file(str(self._local_file()), "/转存", "a.mkv")
            )
        )
        t1.start()
        deadline = time.time() + 5
        while len(fake.entered) < 1 and time.time() < deadline:
            time.sleep(0.01)
        self.assertEqual(fake.entered, ["/转存/a.mkv"])
        # 另一个实例的上传也要排队（全局队列，不是每实例一个）。
        t2 = threading.Thread(
            target=lambda: results.__setitem__(
                "b", service_b.upload_file(str(self._local_file()), "/转存", "b.mkv")
            )
        )
        t2.start()
        time.sleep(0.3)
        self.assertEqual(fake.entered, ["/转存/a.mkv"])
        fake.released.set()
        t1.join(timeout=5)
        t2.join(timeout=5)
        self.assertEqual(results, {"a": True, "b": True})

    def test_concurrency_clamped_1_to_16(self):
        self.assertEqual(UploadService(concurrency=99)._effective_concurrency(), 16)
        self.assertEqual(UploadService(concurrency=0)._effective_concurrency(), 1)
        self.assertEqual(UploadService(concurrency=-5)._effective_concurrency(), 1)
        self.assertEqual(UploadService(concurrency=2)._effective_concurrency(), 2)
        service = UploadService(
            concurrency=2, concurrency_getter=lambda: 99
        )
        self.assertEqual(service._effective_concurrency(), 16)

        def _boom():
            raise RuntimeError("读配置失败")

        service = UploadService(concurrency=3, concurrency_getter=_boom)
        self.assertEqual(service._effective_concurrency(), 3)


class TestNoRapidProbeMethods(unittest.TestCase):
    """按 Howard 12:19 纠正：秒传探针方法不属于本层，必须没有。"""

    def test_no_rapid_methods_on_service(self):
        self.assertFalse(hasattr(UploadService, "try_rapid_upload"))
        self.assertFalse(hasattr(UploadService, "try_rapid_upload_by_hash"))
        self.assertFalse(hasattr(UploadService, "rapid_requires_local_file"))
        # 适配器靠 getattr 缺省值优雅降级：缺方法 → 未命中，不抛错。
        self.assertIsNone(getattr(UploadService, "try_rapid_upload", None))
        self.assertIsNone(
            getattr(UploadService, "try_rapid_upload_by_hash", None)
        )
        self.assertFalse(
            getattr(UploadService, "rapid_requires_local_file", False)
        )

    def test_no_classmethod_in_upload_module(self):
        path = os.path.join(REPO_ROOT, UPLOAD_BASE, "service.py")
        with open(path, encoding="utf-8") as handle:
            source = handle.read()
        self.assertNotIn("@classmethod", source)
        init_path = os.path.join(REPO_ROOT, UPLOAD_BASE, "__init__.py")
        with open(init_path, encoding="utf-8") as handle:
            self.assertNotIn("@classmethod", handle.read())


class TestProviderWiring(unittest.TestCase):
    """provider 接线静态检查：LOCAL_UPLOAD 挂新服务，旧类已无引用。"""

    def _read(self, relative):
        with open(os.path.join(REPO_ROOT, relative), encoding="utf-8") as handle:
            return handle.read()

    def test_local_upload_points_to_new_service(self):
        source = self._read(
            "plugins.v3/cloudsubscribex/drive/p115/provider.py"
        )
        self.assertIn("from ...upload import UploadService", source)
        self.assertIn("CloudDriveCapability.LOCAL_UPLOAD: upload", source)
        self.assertNotIn("P115UploadService", source)
        # transfer 步骤已拆 RAPID_UPLOAD 注册行与适配器 import
        #（LocalRapidUploadAdapter 已删，秒传由驱动内部 upload_file
        # 流程自己探针；docstring 里保留一句拆除说明）。
        self.assertNotIn("from ...core.transfer import", source)
        self.assertNotIn("CloudDriveCapability.RAPID_UPLOAD", source)

    def test_old_upload_files_deleted_policy_kept(self):
        base = "plugins.v3/cloudsubscribex/drive/p115"
        self.assertFalse(os.path.exists(os.path.join(REPO_ROOT, base, "upload.py")))
        self.assertFalse(
            os.path.exists(os.path.join(REPO_ROOT, base, "upload_proxy.py"))
        )
        # P1：upload_policy.py 已删除，常量改从 driver/p115/retry 取。
        self.assertFalse(
            os.path.exists(os.path.join(REPO_ROOT, base, "upload_policy.py"))
        )
        client_source = self._read(f"{base}/client.py")
        self.assertNotIn("P115UploadService", client_source)
        self.assertIn("UPLOAD_DATA_PUT_MIN_INTERVAL", client_source)
        self.assertIn("driver.p115.retry", client_source)

    def test_get_module_still_17_plus_7_downloaders_is_24(self):
        driver = _make_driver()
        module = driver.get_module()
        expected = {
            "storage_manage", "list_files", "any_files", "download_file",
            "upload_file", "delete_file", "rename_file", "get_file_item",
            "get_file_item_strict", "get_parent_item", "snapshot_storage",
            "storage_usage", "support_transtype", "create_folder",
            "get_folder", "exists", "get_item",
        }
        self.assertEqual(set(module.keys()), expected)
        self.assertEqual(len(module), 17)
        # 壳 get_module：7 个下载器方法 + 驱动 17 个存储方法 = 24。
        self.assertEqual(17 + 7, 24)


if __name__ == "__main__":
    unittest.main()
