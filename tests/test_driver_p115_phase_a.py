"""阶段 A（driver-p115）单测：驱动组装、重试/熔断/限流、上传/秒传、批量移动、存储方法、壳接线。

用仓库 tests/ 的 mock 环境 + unittest 跑（pytest 跑不起来）。
不发任何真实网络请求：115 客户端一律用 FakeP115Client 替身。
"""

from __future__ import annotations

import hashlib
import importlib.util
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__))))

from plugin_env import (  # noqa: E402
    REPO_ROOT,
    ensure_package,
    install_app_mocks,
    load_module,
    register_package,
)

DRIVER_BASE = "plugins.v3/cloudsubscribex/driver/p115"
DRIVER_PKG = "cloudsubscribex.driver.p115"


def _load_driver_modules():
    """加载驱动包全部模块（包 __init__ 需 __package__ 为自身名）。"""
    install_app_mocks()
    register_package("cloudsubscribex.driver", paths=["plugins.v3/cloudsubscribex/driver"])
    register_package(DRIVER_PKG, paths=[DRIVER_BASE])
    mods = {}
    for name in (
        "retry", "ratelimit", "cache", "transport", "tools", "client",
        "resume", "engine", "upload", "storage", "provider",
    ):
        mods[name] = load_module(f"{DRIVER_PKG}.{name}", f"{DRIVER_BASE}/{name}.py")
    # 包 __init__：load_module 会把 __package__ 置成父包（错），这里按包加载。
    path = os.path.join(REPO_ROOT, DRIVER_BASE, "__init__.py")
    spec = importlib.util.spec_from_file_location(
        DRIVER_PKG, path, submodule_search_locations=[os.path.dirname(path)],
    )
    pkg = importlib.util.module_from_spec(spec)
    pkg.__package__ = DRIVER_PKG
    sys.modules[DRIVER_PKG] = pkg
    spec.loader.exec_module(pkg)
    mods["__init__"] = pkg
    return mods


MODS = _load_driver_modules()


class _NoOpLimiter:
    """测试用限流器：acquire 立即返回（不 pacing、不 sleep）。"""

    def acquire(self):
        return None

    def try_acquire(self):
        return True


class FakeP115Client:
    """115 客户端替身：记调用、按预设返回 canned 响应。"""

    def __init__(self):
        self.calls = []  # (method, args, kwargs)
        self.dir_ids = {}  # path -> cid
        self.dir_listings = {}  # cid -> [raw item, ...]
        self.init_reuse = False
        self.init_resp_extra = {}
        self.raise_on = {}  # method -> Exception
        self.index_total = 100 * 1024 * 1024 * 1024
        self.index_used = 10 * 1024 * 1024 * 1024

    def _record(self, method, *args, **kwargs):
        self.calls.append((method, args, kwargs))
        if method in self.raise_on:
            raise self.raise_on[method]
        return None

    def _ok(self, data=None):
        resp = {"state": True}
        if data is not None:
            resp["data"] = data
        return resp

    # -- 目录解析 --
    def fs_dir_getid(self, payload, **kwargs):
        self._record("fs_dir_getid", payload)
        path = payload if isinstance(payload, str) else payload.get("path", "/")
        cid = self.dir_ids.get(path, 123)
        return self._ok({"cid": cid, "name": path.rsplit("/", 1)[-1] or "/"})

    def fs_dir_getid_app(self, payload, **kwargs):
        self._record("fs_dir_getid_app", payload)
        path = payload if isinstance(payload, str) else payload.get("path", "/")
        cid = self.dir_ids.get(path, 123)
        return self._ok({"cid": cid, "name": path.rsplit("/", 1)[-1] or "/"})

    def fs_makedirs_app(self, path, pid=0, **kwargs):
        self._record("fs_makedirs_app", path, pid=pid)
        self.dir_ids[path] = 456
        return self._ok({"cid": 456})

    def fs_makedirs(self, path, pid=0, **kwargs):
        self._record("fs_makedirs", path, pid=pid)
        self.dir_ids[path] = 456
        return self._ok({"cid": 456})

    def fs_mkdir(self, path, pid=0, **kwargs):
        self._record("fs_mkdir", path, pid=pid)
        return self._ok({"cid": 999})

    def fs_move_app(self, payload, pid=0, **kwargs):
        self._record("fs_move_app", payload, pid=pid)
        return self._ok({})

    def fs_copy_app(self, payload, pid=0, **kwargs):
        self._record("fs_copy_app", payload, pid=pid)
        return self._ok({})

    def fs_rename_app(self, payload, **kwargs):
        self._record("fs_rename_app", payload)
        return self._ok({})

    # -- 目录列表 --
    def fs_files(self, payload=None, **kwargs):
        self._record("fs_files", payload)
        if isinstance(payload, dict):
            cid = int(payload.get("cid") or 0)
        elif payload is None:
            cid = 0
        else:
            cid = int(payload)
        items = list(self.dir_listings.get(cid, []))
        # fs_files_iter（p115client）要求 count/offset 字段做分页判定。
        return {"state": True, "data": items, "count": len(items), "offset": 0}

    def fs_files_open(self, payload=None, **kwargs):
        # fs_files_iter 对非 P115Client 实例走 fs_files_open。
        return self.fs_files(payload, **kwargs)

    def to_id(self, payload, **kwargs):
        # fs_files_iter 调 client.to_id(payload) 归一化目录 id。
        self._record("to_id", payload)
        if isinstance(payload, int):
            return payload
        if isinstance(payload, dict):
            return int(payload.get("cid") or 0)
        if isinstance(payload, str):
            if payload.isdigit():
                return int(payload)
            return int(self.dir_ids.get(payload, 123))
        return 0

    def fs_index_info(self, payload=0, **kwargs):
        self._record("fs_index_info", payload)
        return self._ok({
            "space_info": {
                "all_total": {"size": self.index_total},
                "all_use": {"size": self.index_used},
            },
        })

    # -- 批量操作 --
    def fs_move(self, payload, pid=0, **kwargs):
        self._record("fs_move", payload, pid=pid)
        return self._ok({})

    def fs_delete(self, payload, **kwargs):
        self._record("fs_delete", payload)
        return self._ok({})

    def fs_rename(self, payload, **kwargs):
        self._record("fs_rename", payload)
        return self._ok({})

    def fs_copy(self, payload, pid=0, **kwargs):
        self._record("fs_copy", payload, pid=pid)
        return self._ok({})

    def fs_delete_app(self, payload, **kwargs):
        self._record("fs_delete_app", payload)
        return self._ok({})

    # -- 上传 --
    def upload_file_init(self, filename=None, filesha1=None, filesize=None,
                         dirname="", read_range_bytes_or_hash=None, pid=0,
                         **kwargs):
        self._record("upload_file_init", filename, filesize=filesize, pid=pid)
        resp = {"state": True, "reuse": bool(self.init_reuse)}
        resp.update(self.init_resp_extra)
        return resp

    def upload_gettoken(self, **kwargs):
        self._record("upload_gettoken")
        return self._ok({
            "bucket": "test-bucket",
            "object": "test-object",
            "callback": {},
        })

    def upload_file(self, *args, **kwargs):
        self._record("upload_file", *args)
        return self._ok({})

    # -- 其他 --
    def download_url(self, pickcode, **kwargs):
        self._record("download_url", pickcode)
        return {"state": True, "data": {"url": f"https://example.com/{pickcode}"}}

    def to_pickcode(self, file_id, **kwargs):
        self._record("to_pickcode", file_id)
        return "pickcode123"


def _make_driver(fake_client=None, **config):
    """建驱动并注入假 client + 无操作限流器（测试不 pacing、不 sleep）。"""
    pkg = MODS["__init__"]
    driver = pkg.create_driver({"cookie": "", **config})
    noop = _NoOpLimiter()
    driver.rate_limiter = noop
    driver.upload_service.rate_limiter = noop
    driver.storage.rate_limiter = noop
    driver.provider.rate_limiter = noop
    if fake_client is not None:
        driver.client = fake_client
        driver.upload_service.client = fake_client
        driver.storage.client = fake_client
        driver.provider.client = fake_client
    return driver


def _raw_file_item(file_id, name, size, is_dir=False):
    """fs_files 返回的原始条目（长键/短键混用，贴近真实响应）。"""
    if is_dir:
        return {"cid": file_id, "n": name, "s": 0, "pt": 1700000000, "pc": ""}
    return {"fid": file_id, "n": name, "s": size, "pt": 1700000000, "pc": "pc1"}


def _direct_query_fns(fake):
    """按 FakeP115Client 的 dir_ids/dir_listings 实现直接查询二件套。

    返回 ``(get_id_to_path, get_attr)``，签名与
    ``p115client.tool.attr`` 同款（多余 kwargs 如 refresh/headers 忽略）：
    按父目录 id + 名在 listings 里找条目，找不到抛 FileNotFoundError；
    根目录 id 为 0。供 storage 的 ``_p115_get_id_to_path`` /
    ``_p115_get_attr`` 打桩（mock.patch.object），让单测不依赖真实
    p115client 的 dirnode 缓存与网络。
    """
    def _find(path):
        path = str(path or "").strip().replace("\\", "/")
        if not path.startswith("/"):
            path = "/" + path
        if path == "/":
            return 0, None
        parent, _, name = path.rstrip("/").rpartition("/")
        parent = parent or "/"
        pid = 0 if parent == "/" else fake.dir_ids.get(parent)
        if pid is None:
            raise FileNotFoundError(f"no such path: {path!r}")
        for raw in fake.dir_listings.get(int(pid), []):
            raw_name = raw.get("n") or raw.get("name")
            if raw_name == name:
                fid = raw.get("fid") or raw.get("cid") or raw.get("id")
                return int(fid), raw
        raise FileNotFoundError(f"no such path: {path!r}")

    def get_id_to_path(client, path, **kwargs):
        file_id, _ = _find(path)
        return file_id

    def get_attr(client, file_id=None, id=None, **kwargs):  # noqa: A002
        fid = file_id if file_id is not None else id
        if fid is None:
            raise FileNotFoundError("no such id: None")
        fid = int(fid)
        if fid == 0:
            return {
                "id": 0, "name": "", "is_dir": True, "size": 0,
                "parent_id": 0, "mtime": 0, "pickcode": "",
            }
        for items in fake.dir_listings.values():
            for raw in items:
                rid = raw.get("fid") or raw.get("cid") or raw.get("id")
                if rid is not None and int(rid) == fid:
                    return {
                        "id": fid,
                        "name": raw.get("n") or raw.get("name") or "",
                        "is_dir": "fid" not in raw,
                        "size": raw.get("s") if raw.get("s") is not None else raw.get("size"),
                        "parent_id": raw.get("pid") or raw.get("parent_id"),
                        "mtime": raw.get("pt") or raw.get("te") or raw.get("ctime"),
                        "pickcode": raw.get("pc") or raw.get("pickcode"),
                    }
        raise FileNotFoundError(f"no such id: {fid}")

    return get_id_to_path, get_attr


def _install_direct_query(testcase, storage_mod, fake):
    """把 storage 模块的直接查询接到 fake 上（用例结束自动恢复）。"""
    from unittest import mock

    get_id_to_path, get_attr = _direct_query_fns(fake)
    patcher1 = mock.patch.object(
        storage_mod, "_p115_get_id_to_path", get_id_to_path
    )
    patcher2 = mock.patch.object(storage_mod, "_p115_get_attr", get_attr)
    patcher1.start()
    patcher2.start()
    testcase.addCleanup(patcher1.stop)
    testcase.addCleanup(patcher2.stop)


class TestDriverAssembly(unittest.TestCase):
    def test_no_cookie_client_is_none(self):
        driver = MODS["__init__"].create_driver({"cookie": ""})
        self.assertIsNone(driver.client)
        self.assertFalse(driver.is_connected())

    def test_dummy_cookie_builds_timeout_client(self):
        driver = MODS["__init__"].create_driver({"cookie": "UID=1; CID=x; SEID=y"})
        self.assertTrue(driver.is_connected())
        self.assertEqual(type(driver.client).__name__, "P115ClientWithTimeout")

    def test_timeout_disabled_passes_empty_dict(self):
        # timeout_enabled=False 时 create_client 收到 {} 而不是 None（None 会启用默认超时）。
        client_mod = MODS["client"]
        seen = {}
        orig = client_mod.create_client

        def spy(cookies, default_timeout=None, slow_timeout=None):
            seen["default"] = default_timeout
            seen["slow"] = slow_timeout
            return orig(cookies, default_timeout=default_timeout, slow_timeout=slow_timeout)

        pkg = MODS["__init__"]
        orig_pkg_create = pkg.create_client
        pkg.create_client = spy
        try:
            pkg.create_driver({"cookie": "UID=1; CID=x; SEID=y", "timeout_enabled": False})
        finally:
            pkg.create_client = orig_pkg_create
        self.assertEqual(seen.get("default"), {})
        self.assertEqual(seen.get("slow"), {})

    def test_get_module_has_17_methods_no_move_copy(self):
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
        self.assertNotIn("move", module)
        self.assertNotIn("copy", module)
        for name, fn in module.items():
            self.assertTrue(callable(fn), name)

    def test_move_copy_on_driver_not_in_module(self):
        driver = _make_driver()
        self.assertTrue(callable(driver.move))
        self.assertTrue(callable(driver.copy))
        self.assertNotIn("move", driver.get_module())

    def test_breaker_initial_state_closed(self):
        driver = _make_driver()
        state = driver.breaker_state()
        self.assertEqual(state["state"], "closed")
        self.assertEqual(state["cooldown_remaining"], 0.0)

    def test_provider_has_all_methods(self):
        driver = _make_driver()
        for name in (
            "rapid_upload", "resolve_directory", "list_directory",
            "list_files_recursive", "find_file", "rename_files",
            "move_files", "delete_files", "export_strm", "get_account",
        ):
            self.assertTrue(callable(getattr(driver.provider, name, None)), name)

    def test_clear_cache_returns_counts(self):
        driver = _make_driver()
        counts = driver.clear_cache()
        self.assertEqual(
            set(counts.keys()),
            {"id_cache", "item_cache", "sha1_cache", "p115client_dirnode"},
        )


class TestRetryPolicy(unittest.TestCase):
    def setUp(self):
        self.retry = MODS["retry"]

    def test_policy_table_values(self):
        policy = self.retry.UPLOAD_RETRY_POLICY
        self.assertEqual(policy["init"]["attempts"], 3)
        self.assertEqual(policy["init"]["base_delay"], 2.0)
        # 3.7.8：分片重试由 2 次对齐回 P115DiskX 的 3 次。
        self.assertEqual(policy["part"]["attempts"], 3)
        self.assertEqual(policy["part"]["base_delay"], 1.0)
        self.assertEqual(policy["file"]["attempts"], 3)
        self.assertEqual(policy["range"]["base_delay"], 0.5)

    def test_retry_delay_grows_with_attempt(self):
        # 抖动 ±20%：只断言量级与单调趋势（多次采样取最小/最大）。
        d1 = [self.retry.retry_delay("init", 1) for _ in range(20)]
        d2 = [self.retry.retry_delay("init", 2) for _ in range(20)]
        self.assertTrue(all(1.6 <= v <= 2.4 for v in d1))
        self.assertTrue(all(3.2 <= v <= 4.8 for v in d2))

    def test_retry_delay_caps_at_60(self):
        # 上限 60 秒是抖动前的基数，抖动 ±20% 后最大 72 秒。
        for _ in range(20):
            self.assertLessEqual(self.retry.retry_delay("init", 99), 72.0)

    def test_rate_limit_429_backoff_starts_at_5(self):
        for _ in range(20):
            d = self.retry.retry_delay("init", 1, rate_limited=True)
            self.assertTrue(4.0 <= d <= 6.0, d)

    def test_is_rate_limit_error(self):
        self.assertTrue(self.retry.is_rate_limit_error(Exception("429 Too Many Requests")))
        self.assertTrue(self.retry.is_rate_limit_error({"code": 429}))
        self.assertTrue(self.retry.is_rate_limit_error({"status": 429}))
        self.assertFalse(self.retry.is_rate_limit_error(Exception("404 not found")))
        self.assertFalse(self.retry.is_rate_limit_error({"code": 200}))


class TestCircuitBreaker(unittest.TestCase):
    def setUp(self):
        self.Breaker = MODS["ratelimit"].CircuitBreaker

    def test_closed_to_open_after_threshold(self):
        breaker = self.Breaker(failure_threshold=3, cooldown_seconds=5.0)
        self.assertEqual(breaker.state(), "closed")
        self.assertTrue(breaker.can_upload())
        breaker.record_failure()
        breaker.record_failure()
        self.assertEqual(breaker.state(), "closed")
        breaker.record_failure()
        self.assertEqual(breaker.state(), "open")
        self.assertFalse(breaker.can_upload())
        self.assertGreater(breaker.cooldown_remaining(), 0)

    def test_success_resets_failures(self):
        breaker = self.Breaker(failure_threshold=3, cooldown_seconds=5.0)
        breaker.record_failure()
        breaker.record_failure()
        breaker.record_success()
        breaker.record_failure()
        breaker.record_failure()
        self.assertEqual(breaker.state(), "closed")

    def test_half_open_after_cooldown_expires(self):
        breaker = self.Breaker(failure_threshold=2, cooldown_seconds=5.0)
        breaker.record_failure()
        breaker.record_failure()
        self.assertEqual(breaker.state(), "open")
        # 白盒：把冷却到期时间拨到过去，模拟冷却走完。
        breaker._open_until = time.monotonic() - 1
        self.assertEqual(breaker.state(), "half_open")
        self.assertTrue(breaker.can_upload())  # 半开放行一次当探针
        breaker.record_success()
        self.assertEqual(breaker.state(), "closed")

    def test_half_open_failure_reopens(self):
        breaker = self.Breaker(failure_threshold=2, cooldown_seconds=5.0)
        breaker.record_failure()
        breaker.record_failure()
        breaker._open_until = time.monotonic() - 1
        self.assertTrue(breaker.can_upload())
        breaker.record_failure()
        breaker.record_failure()
        self.assertEqual(breaker.state(), "open")

    def test_rapid_probe_always_allowed(self):
        breaker = self.Breaker(failure_threshold=1, cooldown_seconds=5.0)
        breaker.record_failure()
        self.assertEqual(breaker.state(), "open")
        self.assertTrue(breaker.allow_rapid_probe())


class TestRateLimiter(unittest.TestCase):
    def test_token_bucket_acquire_and_refill(self):
        Bucket = MODS["ratelimit"].TokenBucket
        bucket = Bucket(rate=10.0, capacity=2.0)
        self.assertTrue(bucket.acquire(1))
        self.assertTrue(bucket.acquire(1))
        # acquire() 默认 timeout=None 会一直等到补到令牌，空桶用非阻塞取。
        self.assertFalse(bucket.try_acquire(1))
        time.sleep(0.15)  # 10/s → 0.15s 补约 1.5 个
        self.assertTrue(bucket.try_acquire(1))

    def test_token_bucket_rejects_over_capacity(self):
        Bucket = MODS["ratelimit"].TokenBucket
        bucket = Bucket(rate=10.0, capacity=2.0)
        self.assertFalse(bucket.acquire(3))

    def test_drive_limiter_try_acquire_pacing(self):
        Limiter = MODS["ratelimit"].DriveRateLimiter
        limiter = Limiter(min_interval=0.2, jitter_ratio=0.0)
        self.assertTrue(limiter.try_acquire())
        self.assertFalse(limiter.try_acquire())  # 未隔够 0.2s
        time.sleep(0.22)
        self.assertTrue(limiter.try_acquire())


class TestCache(unittest.TestCase):
    def test_id_path_cache_roundtrip(self):
        Cache = MODS["cache"].IdPathCache
        cache = Cache(maxsize=10)
        cache.add_cache(id=123, directory="/转存/电视剧")
        self.assertEqual(cache.get_id_by_dir("/转存/电视剧"), 123)

    def test_id_path_cache_ttl_expiry(self):
        Cache = MODS["cache"].IdPathCache
        cache = Cache(maxsize=10, ttl=0.05)
        cache.add_cache(id=7, directory="/tmp/x")
        self.assertEqual(cache.get_id_by_dir("/tmp/x"), 7)
        time.sleep(0.08)
        self.assertIsNone(cache.get_id_by_dir("/tmp/x"))

    def test_sha1_cache_calc_and_get(self):
        Sha1Cache = MODS["cache"].Sha1Cache
        cache = Sha1Cache()
        with tempfile.NamedTemporaryFile(delete=False) as fh:
            fh.write(b"hello driver")
            path = fh.name
        try:
            expected = hashlib.sha1(b"hello driver").hexdigest().upper()
            self.assertEqual(cache.calc(path), expected)
            self.assertEqual(cache.get(path), expected)
        finally:
            os.unlink(path)

    def test_sha1_cache_clear(self):
        Sha1Cache = MODS["cache"].Sha1Cache
        cache = Sha1Cache()
        with tempfile.NamedTemporaryFile(delete=False) as fh:
            fh.write(b"abc")
            path = fh.name
        try:
            cache.calc(path)
            cache.clear()
            self.assertIsNone(cache.get(path))
        finally:
            os.unlink(path)


class TestResumeStore(unittest.TestCase):
    def test_save_load_mark_completed(self):
        Store = MODS["resume"].ResumeStore
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp) / "resume.json")
            store.save("k1", {"upload_id": "u1"})
            self.assertEqual(store.get_upload_id("k1"), "u1")
            store.mark_part("k1", 1)
            store.mark_part("k1", 3)
            self.assertEqual(sorted(store.completed_parts("k1").keys()), [1, 3])
            loaded = store.load("k1")
            self.assertEqual(loaded.get("upload_id"), "u1")
            store.clear("k1")
            self.assertIsNone(store.get_upload_id("k1"))

    def test_corrupt_file_returns_empty(self):
        Store = MODS["resume"].ResumeStore
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "resume.json"
            path.write_text("{not json", encoding="utf-8")
            store = Store(path)
            self.assertIsNone(store.get_upload_id("missing"))
            self.assertEqual(store.completed_parts("missing"), {})


class TestUploadService(unittest.TestCase):
    def setUp(self):
        self.upload_mod = MODS["upload"]
        self._orig_fallback = self.upload_mod.upload_with_fallback
        self._orig_retry_delay = self.upload_mod.retry_delay
        self.fallback_calls = []

        def fake_fallback(client, local_path, save_path, **kwargs):
            self.fallback_calls.append((local_path, save_path, kwargs))
            return {"engine": "p115oss", "reused": False}

        self.upload_mod.upload_with_fallback = fake_fallback
        # 失败路径不真 sleep。
        self.upload_mod.retry_delay = lambda *a, **k: 0.0

    def tearDown(self):
        self.upload_mod.upload_with_fallback = self._orig_fallback
        self.upload_mod.retry_delay = self._orig_retry_delay

    def _local_file(self, content=b"x" * 1024):
        fh = tempfile.NamedTemporaryFile(delete=False, suffix=".mkv")
        fh.write(content)
        fh.close()
        self.addCleanup(os.unlink, fh.name)
        return Path(fh.name)

    def _driver_with_fake(self, init_reuse=False):
        fake = FakeP115Client()
        fake.init_reuse = init_reuse
        driver = _make_driver(fake)
        return driver, fake

    def test_rapid_upload_hit_zero_transfer(self):
        driver, fake = self._driver_with_fake(init_reuse=True)
        local = self._local_file()
        result = driver.upload_service.upload_file(
            local, "/转存/测试.mkv",
            sha1="A" * 40, size=1024,
        )
        self.assertTrue(result["success"])
        self.assertTrue(result["reused"])
        self.assertEqual(result["bytes_uploaded"], 0)
        self.assertEqual(result["engine"], "rapid")
        self.assertEqual(self.fallback_calls, [])  # 零传输：分片引擎没被调

    def test_rapid_upload_miss_goes_to_chunked_upload(self):
        driver, fake = self._driver_with_fake(init_reuse=False)
        driver.upload_service.verify_fn = lambda p: {"size": 1024, "fileid": 777}
        local = self._local_file()
        result = driver.upload_service.upload_file(
            local, "/转存/测试.mkv",
            sha1="B" * 40, size=1024,
        )
        self.assertTrue(result["success"])
        self.assertFalse(result["reused"])
        self.assertEqual(result["bytes_uploaded"], 1024)
        self.assertEqual(result["engine"], "p115oss")
        self.assertEqual(result["file_id"], 777)
        self.assertTrue(result["verified"])
        self.assertEqual(len(self.fallback_calls), 1)

    def test_breaker_open_skips_real_upload_but_allows_rapid_hit(self):
        # 熔断开 + 未命中 → 跳过真实上传。
        driver, fake = self._driver_with_fake(init_reuse=False)
        for _ in range(5):
            driver.breaker.record_failure()
        self.assertEqual(driver.breaker.state(), "open")
        local = self._local_file()
        result = driver.upload_service.upload_file(
            local, "/转存/测试.mkv", sha1="C" * 40, size=1024,
        )
        self.assertFalse(result["success"])
        self.assertTrue(result.get("breaker_open"))
        self.assertEqual(self.fallback_calls, [])

        # 熔断开 + 秒传命中 → 仍放行（探针不受熔断影响）。
        fake.init_reuse = True
        result2 = driver.upload_service.upload_file(
            local, "/转存/测试.mkv", sha1="C" * 40, size=1024,
        )
        self.assertTrue(result2["success"])
        self.assertTrue(result2["reused"])
        self.assertEqual(self.fallback_calls, [])

    def test_verify_failure_reuploads_then_errors(self):
        driver, fake = self._driver_with_fake(init_reuse=False)
        # 校验总说大小不对：重传一次（共 2 次）后如实报错。
        driver.upload_service.verify_fn = lambda p: {"size": 999, "fileid": 777}
        local = self._local_file()
        result = driver.upload_service.upload_file(
            local, "/转存/测试.mkv", sha1="D" * 40, size=1024,
        )
        self.assertFalse(result["success"])
        self.assertIn("大小不一致", result["error"])
        self.assertEqual(len(self.fallback_calls), 2)

    def test_upload_without_client_fails_cleanly(self):
        driver = _make_driver()  # 无 client
        local = self._local_file()
        result = driver.upload_service.upload_file(local, "/转存/测试.mkv")
        self.assertFalse(result["success"])
        self.assertIn("未初始化", result["error"])

    def test_rapid_upload_probe_api(self):
        driver, fake = self._driver_with_fake(init_reuse=True)
        out = driver.rapid_upload("E" * 40, 2048, "/转存/探针.mkv")
        self.assertTrue(out["reused"])
        self.assertIsNone(out["error"])
        self.assertEqual(
            [c[0] for c in fake.calls if c[0] == "upload_file_init"],
            ["upload_file_init"],
        )


class TestProviderBatch(unittest.TestCase):
    def _driver_with_listing(self, target_cid=123, moved_names=()):
        fake = FakeP115Client()
        fake.dir_ids["/转存/电视剧"] = target_cid
        # 目标目录列表：包含已移动的文件（供移动后确认用）。
        fake.dir_listings[target_cid] = [
            _raw_file_item(1000 + i, name, 100)
            for i, name in enumerate(moved_names)
        ]
        driver = _make_driver(fake)
        return driver, fake

    def test_move_files_batches_100(self):
        names = [f"剧集{i:03d}.mkv" for i in range(150)]
        driver, fake = self._driver_with_listing(moved_names=names)
        items = [
            {"file_id": 2000 + i, "target_dir": "/转存/电视剧", "new_name": names[i]}
            for i in range(150)
        ]
        result = driver.provider.move_files(items)
        self.assertTrue(result["success"], result)
        self.assertEqual(len(result["moved"]), 150)
        self.assertEqual(result["failed"], 0)  # failed 是失败个数（int）
        move_calls = [c for c in fake.calls if c[0] == "fs_move"]
        self.assertEqual(len(move_calls), 2)  # 100 + 50 两批
        self.assertEqual(len(move_calls[0][1][0]), 100)
        self.assertEqual(len(move_calls[1][1][0]), 50)
        self.assertEqual(move_calls[0][2].get("pid"), 123)

    def test_move_files_single_item(self):
        driver, fake = self._driver_with_listing(moved_names=["单集.mkv"])
        result = driver.provider.move_files([
            {"file_id": 3001, "target_dir": "/转存/电视剧", "new_name": "单集.mkv"},
        ])
        self.assertTrue(result["success"])
        self.assertEqual(result["moved"], [3001])

    def test_rename_files_batches_100(self):
        fake = FakeP115Client()
        fake.dir_ids["/转存"] = 123
        fake.dir_listings[123] = []
        driver = _make_driver(fake)
        items = [{"file_id": 4000 + i, "new_name": f"新名{i}.mkv"} for i in range(120)]
        result = driver.provider.rename_files("/转存", items)
        self.assertTrue(result["success"], result)
        rename_calls = [c for c in fake.calls if c[0] == "fs_rename"]
        self.assertEqual(len(rename_calls), 120)  # 改名逐个调

    def test_delete_files_batches_100(self):
        fake = FakeP115Client()
        driver = _make_driver(fake)
        result = driver.provider.delete_files([5000 + i for i in range(250)])
        self.assertTrue(result["success"], result)
        delete_calls = [c for c in fake.calls if c[0] == "fs_delete"]
        self.assertEqual(len(delete_calls), 3)  # 100 + 100 + 50
        self.assertEqual(len(delete_calls[0][1][0]), 100)

    def test_find_file_and_list_directory(self):
        driver, fake = self._driver_with_listing(
            moved_names=["目标.mkv", "另一集.mkv"]
        )
        found = driver.provider.find_file("/转存/电视剧", "目标.mkv")
        self.assertIsNotNone(found)
        self.assertEqual(found["name"], "目标.mkv")
        self.assertIsNone(driver.provider.find_file("/转存/电视剧", "不存在.mkv"))
        listing = driver.provider.list_directory(123)
        self.assertEqual(len(listing), 2)

    def test_get_account_without_client(self):
        driver = _make_driver()
        account = driver.provider.get_account()
        self.assertFalse(account.get("connected", True))


class TestStorageMethods(unittest.TestCase):
    def _driver(self):
        fake = FakeP115Client()
        fake.dir_ids["/转存"] = 123
        fake.dir_listings[123] = [
            _raw_file_item(1, "电影.mkv", 1000),
            _raw_file_item(2, "剧集", 0, is_dir=True),
        ]
        fake.dir_listings[0] = [_raw_file_item(3, "转存", 0, is_dir=True)]
        return _make_driver(fake), fake

    def test_support_transtype(self):
        driver, _ = self._driver()
        self.assertEqual(
            driver.storage.support_transtype("115网盘Plus"),
            {"move": "移动", "copy": "复制"},
        )
        self.assertIsNone(driver.storage.support_transtype("其他存储"))

    def test_storage_usage(self):
        driver, _ = self._driver()
        usage = driver.storage.storage_usage("115网盘Plus")
        self.assertIsNotNone(usage)
        self.assertEqual(usage.total, 100 * 1024 * 1024 * 1024)
        self.assertEqual(
            usage.available, 90 * 1024 * 1024 * 1024
        )

    def test_list_files_returns_file_items(self):
        driver, _ = self._driver()
        fileitem = SimpleNamespace(
            storage="115网盘Plus", path="/转存", type="dir",
        )
        items = driver.storage.list_files(fileitem)
        self.assertIsNotNone(items)
        names = {getattr(i, "name", None) for i in items}
        self.assertEqual(names, {"电影.mkv", "剧集"})

    def test_get_file_item(self):
        # 3.7.8：普通查询走直接查询（get_id_to_path + get_attr），
        # 不再列父目录按名匹配；直接查询接 fake 的 listings。
        driver, fake = self._driver()
        _install_direct_query(self, MODS["storage"], fake)
        item = driver.storage.get_file_item("115网盘Plus", Path("/转存/电影.mkv"))
        self.assertIsNotNone(item)
        self.assertEqual(getattr(item, "name", None), "电影.mkv")

    def test_storage_methods_reject_other_storage(self):
        driver, _ = self._driver()
        self.assertIsNone(driver.storage.list_files(
            SimpleNamespace(storage="本地", path="/", type="dir")
        ))
        self.assertIsNone(driver.storage.storage_usage("本地"))

    def test_move_copy_not_in_get_module_but_callable(self):
        driver, fake = self._driver()
        self.assertTrue(callable(driver.storage.move))
        self.assertTrue(callable(driver.storage.copy))


class TestTransportAndClient(unittest.TestCase):
    def test_proxy_url_validation_rejects_ftp(self):
        transport = MODS["transport"]
        with self.assertRaises(ValueError):
            transport.build_proxy_url("ftp://example.com:21")

    def test_proxy_url_builds_with_auth(self):
        transport = MODS["transport"]
        url = transport.build_proxy_url("http://127.0.0.1:7890", "user", "pass")
        self.assertIn("user", url)
        self.assertIn("127.0.0.1:7890", url)

    def test_pool_singleton_per_proxy_key(self):
        transport = MODS["transport"]
        pool_a = transport.get_http_pool("http://127.0.0.1:7890")
        pool_b = transport.get_http_pool("http://127.0.0.1:7890")
        pool_c = transport.get_http_pool("")
        self.assertIs(pool_a, pool_b)
        self.assertIsNot(pool_a, pool_c)

    def test_normalize_proxies_empty(self):
        transport = MODS["transport"]
        self.assertIsNone(transport.normalize_proxies(""))

    def test_timeout_config_defaults(self):
        client_mod = MODS["client"]
        cfg = client_mod.build_timeout_config(True)
        self.assertEqual(cfg["connect"], 30)
        self.assertEqual(cfg["read"], 60)
        cfg_slow = client_mod.build_timeout_config(True, read=300, write=300)
        self.assertEqual(cfg_slow["read"], 300)


class TestShellWiring(unittest.TestCase):
    """壳接线：get_module 并入存储方法；storage_oper_selection 交存储对象。

    注意：壳模块名 cloudsubscribex 与其他测试文件加载的 V2 壳同名，
    这里保存已加载的壳、测完恢复，避免干扰测试顺序。
    """

    _prev_shell = None
    shell = None

    @classmethod
    def setUpClass(cls):
        cls._prev_shell = sys.modules.get("cloudsubscribex")
        cls.shell = _load_shell_module()

    @classmethod
    def tearDownClass(cls):
        if cls._prev_shell is None:
            sys.modules.pop("cloudsubscribex", None)
        else:
            sys.modules["cloudsubscribex"] = cls._prev_shell

    def _bare_plugin(self):
        plugin = self.shell.CloudSubscribeX.__new__(self.shell.CloudSubscribeX)
        # get_module 要的 7 个下载器方法。
        for name in (
            "search_torrents", "download", "list_torrents", "torrent_files",
            "start_torrents", "stop_torrents", "remove_torrents",
        ):
            setattr(plugin, name, lambda *a, **k: None)
        return plugin

    def test_get_module_merges_storage_methods(self):
        plugin = self._bare_plugin()
        fake_driver = SimpleNamespace(
            disk_name="115网盘Plus",
            get_module=lambda: {
                "storage_manage": lambda *a, **k: None,
                "list_files": lambda *a, **k: None,
                "support_transtype": lambda *a, **k: None,
            },
        )
        plugin._driver_p115 = fake_driver
        modules = plugin.get_module()
        for name in (
            "search_torrents", "download", "list_torrents",
            "storage_manage", "list_files", "support_transtype",
        ):
            self.assertIn(name, modules)
        # 3.1.2：存储方法始终来自常驻存储对象的 17 个，不再读 driver.get_module()。
        self.assertEqual(len(modules), 24)
        for name in (
            "storage_manage", "list_files", "any_files", "download_file",
            "upload_file", "delete_file", "rename_file", "get_file_item",
            "get_file_item_strict", "get_parent_item", "snapshot_storage",
            "storage_usage", "support_transtype", "create_folder",
            "get_folder", "exists", "get_item",
        ):
            self.assertIs(
                getattr(modules[name], "__self__", None),
                plugin._get_p115_storage(),
                f"{name} 应绑定到常驻存储对象",
            )

    def test_get_module_without_driver_still_registers_storage(self):
        # 3.1.2：无 Cookie（驱动未就绪）时 17 个存储方法仍声明，
        # 否则 MP 存储设置页报“不支持的存储类型：115网盘Plus”。
        plugin = self._bare_plugin()
        plugin._driver_p115 = None
        modules = plugin.get_module()
        self.assertEqual(len(modules), 24)
        self.assertIn("list_files", modules)

    def test_storage_oper_selection_hands_driver_storage(self):
        plugin = self._bare_plugin()
        fake_storage = object()
        fake_driver = SimpleNamespace(
            disk_name="115网盘Plus", storage=fake_storage,
        )
        plugin._driver_p115 = fake_driver
        event_data = SimpleNamespace(storage="115网盘Plus", storage_oper=None)
        event = SimpleNamespace(event_data=event_data)
        plugin.storage_oper_selection(event)
        self.assertIs(event_data.storage_oper, fake_storage)

    def test_storage_oper_selection_ignores_other_storage(self):
        plugin = self._bare_plugin()
        fake_driver = SimpleNamespace(
            disk_name="115网盘Plus", storage=object(),
        )
        plugin._driver_p115 = fake_driver
        event_data = SimpleNamespace(storage="本地", storage_oper=None)
        plugin.storage_oper_selection(SimpleNamespace(event_data=event_data))
        self.assertIsNone(event_data.storage_oper)

    def test_storage_oper_selection_without_driver_is_noop(self):
        plugin = self._bare_plugin()
        plugin._driver_p115 = None
        event_data = SimpleNamespace(storage="115网盘Plus", storage_oper=None)
        plugin.storage_oper_selection(SimpleNamespace(event_data=event_data))
        self.assertIsNone(event_data.storage_oper)


def _load_shell_module():
    """加载真实插件壳 plugins.v3（app.* 与第三方依赖全部打桩）。

    注意：不复用 sys.modules 里已有的 cloudsubscribex（可能是其他测试
    文件加载的 V2 壳），每次都重新加载 V3 壳；调用方负责在测完后恢复。
    """
    app_schemas = ensure_package("app.schemas")

    class _Torrent:
        def __init__(self, **kwargs):
            self.__dict__.update(kwargs)

    class _File:
        def __init__(self, **kwargs):
            self.__dict__.update(kwargs)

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
        "cloudsubscribex.utils.notify_template",
        "cloudsubscribex.notify", "cloudsubscribex.notify.templates",
        "cloudsubscribex.notify.webhook",
        "cloudsubscribex.emby", "cloudsubscribex.emby.redirect",
        "cloudsubscribex.emby.proxy", "cloudsubscribex.emby.rules",
        "cloudsubscribex.core.aria2", "cloudsubscribex.core.api",
        "cloudsubscribex.core.hook", "cloudsubscribex.core.legacy_migration",
        "cloudsubscribex.core.media_scope", "cloudsubscribex.core.services",
        "cloudsubscribex.core.storage", "cloudsubscribex.core.retry_policy",
        "cloudsubscribex.core.task_center", "cloudsubscribex.core.subscribe",
        "cloudsubscribex.drive", "cloudsubscribex.drive.scanner",
        "cloudsubscribex.handlers", "cloudsubscribex.search",
        "cloudsubscribex.search.scanner", "cloudsubscribex.subscribe",
        "cloudsubscribex.utils.file_parser", "cloudsubscribex.utils.http_client",
        "cloudsubscribex.core.services.upload_quota",
    )
    sys.modules["app.core.config"].settings = SimpleNamespace(
        API_TOKEN="test",
        PROXY_HOST="",
    )
    # #46 集成：core.api 占位包的 __path__ 被 plugin_env 指到 v2 目录
    #（PLUGIN_ROOT=plugins.v2），v2 没有 v3 才有的 share_cleanup.py，壳
    # 里 `from .core.api.share_cleanup import ShareCleanupApi` 会
    # ModuleNotFoundError；指回 v3 目录后子模块能正常解析（属性访问仍走
    # 占位 Mock，不执行真实 core/api/__init__.py）。
    sys.modules["cloudsubscribex.core.api"].__path__ = [
        os.path.join(
            REPO_ROOT, "plugins.v3", "cloudsubscribex", "core", "api"
        )
    ]
    return load_module(
        "cloudsubscribex", "plugins.v3/cloudsubscribex/__init__.py"
    )


if __name__ == "__main__":
    unittest.main()
