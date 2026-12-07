"""#46 三插件整合：驱动收敛静态锁 + provider 写操作行为测试。

静态锁（AST，不拉起任何插件代码，只读源码树）：

* ``driver/p115/`` 之外，任何文件不得出现 p115client 写调用
  （``share_receive`` / 离线添加删除重启 / ``fs_delete`` /
  ``fs_rename`` / ``fs_move`` / ``fs_copy`` / ``fs_mkdir`` /
  ``fs_makedirs`` / ``recyclebin_revert`` / ``batch_delete`` /
  ``batch_move`` / ``makedir`` / ``update_name``）。
  写调用包括直接调、经 ``rate_limiter.call`` / ``_rate_limited_call``
  传参、经 ``call(...)`` 变量转发三种形态——因此按属性名全树扫描，
  而不只看 Call 节点的 func。唯一例外：接收者是局部变量 ``provider``
  的调用（新驱动的同名门面，如 ``provider.share_receive``），不算绕路。
* 例外只有一份显式 allowlist，收敛完成后只剩 client 构造本身
  （``drive/p115/client.py`` 里建 ``P115ClientWithTimeout``）。
* ``upload_file`` 不在属性集合里：驱动的 ``upload_file`` 是已收敛的
  门面，与 p115client 的同名方法无法只按名字区分；直接调
  ``client.upload_file`` 的唯一一处在 ``driver/p115/engine.py``
  （已在豁免目录内），其余调用方走的都是驱动门面。

本测试必须在 #46 改动前失败、改动后通过（先红后绿）。

行为测试（FakeP115Client，不发真实网络请求）：

* 分享转存 / 离线添加 / 批量移动 / 批量删除：熔断打开时直接跳过
  （不发请求）；遇 429 时按新退避表等待后重试。
* 整理移动走 provider 且过 pacing（限流器 acquire 被调）。
* 限速：默认 0 时不建 TokenBucket（行为与原来一致）；配了值才建。
* 背压字段在 definition.py 的 schema 里、默认 2、钳制 0–10。
"""

from __future__ import annotations

import ast
import importlib.util
import os
import sys
import types
import unittest
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__))))

from test_driver_p115_phase_a import FakeP115Client, MODS  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent
PLUGIN_DIR = REPO_ROOT / "plugins.v3" / "cloudsubscribex"
DRIVER_DIR = PLUGIN_DIR / "driver" / "p115"

#: p115client 写操作的属性名集合（读操作 fs_files / fs_dir_getid /
#: download_url / share_snap / share_iterdir / clouddownload_iter 等
#: 不在其中；upload_file 见模块 docstring）。
MUTATION_ATTRS = {
    "share_receive",
    "clouddownload_task_add_urls",
    "clouddownload_task_del",
    "clouddownload_task_restart",
    "fs_delete",
    "fs_delete_app",
    "fs_rename",
    "fs_move",
    "fs_copy",
    "fs_mkdir",
    "fs_makedirs",
    "recyclebin_revert",
}

#: p115client.tool 写操作的函数名（只认从 p115client import 来的）。
MUTATION_TOOL_NAMES = {"batch_delete", "batch_move", "makedir", "update_name"}

#: 允许的例外：收敛完成后只剩 client 构造本身。
#: （相对插件根目录的路径，方法名）——构造调用不在 MUTATION_* 里，
#: 这里单列是为把“谁可以建 client”也锁死。
ALLOWLIST_CONSTRUCTORS = {
    ("drive/p115/client.py", "P115ClientWithTimeout"),
}


def _iter_plugin_py_files():
    for path in sorted(PLUGIN_DIR.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        yield path


def _scan_mutations():
    """扫全树，返回 [(相对路径, 行号, 调用名)]（driver/p115/ 除外）。"""
    hits = []
    for path in _iter_plugin_py_files():
        rel = str(path.relative_to(PLUGIN_DIR))
        if rel.startswith("driver/p115/"):
            continue
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        except SyntaxError:
            continue
        p115_tool_imports = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and (node.module or "").startswith("p115client"):
                for alias in node.names:
                    p115_tool_imports.add(alias.asname or alias.name)
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute) and node.attr in MUTATION_ATTRS:
                # 收敛后的新驱动调用不算绕路：各旧栈文件里取驱动 provider
                # 的局部变量统一叫 ``provider``（share / offline / files /
                # export_tree），``provider.<写方法>`` 是已收敛的门面。
                # 旧栈的 p115client 调用接收者永远是 ``self.client`` /
                # ``client`` 等，不叫 ``provider``，故只按接收者名豁免。
                receiver = node.value
                if isinstance(receiver, ast.Name) and receiver.id == "provider":
                    continue
                hits.append((rel, node.lineno, node.attr))
            elif (
                isinstance(node, ast.Name)
                and isinstance(node.ctx, ast.Load)
                and node.id in MUTATION_TOOL_NAMES
                and node.id in p115_tool_imports
            ):
                # 工具函数常以参数形态传入 _rate_limited_call(...)，
                # 不是直接 Call 的 func，Load 上下文的 Name 也要算。
                hits.append((rel, node.lineno, node.id))
    return hits


def _scan_constructors():
    """扫全树，返回 [(相对路径, 行号, 类名)]（driver/p115/ 除外）。"""
    hits = []
    for path in _iter_plugin_py_files():
        rel = str(path.relative_to(PLUGIN_DIR))
        if rel.startswith("driver/p115/"):
            continue
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id in {"P115Client", "P115ClientWithTimeout"}
            ):
                hits.append((rel, node.lineno, node.func.id))
    return hits


class TestNoBypassAST(unittest.TestCase):
    def test_no_p115client_write_calls_outside_driver(self):
        hits = _scan_mutations()
        self.assertEqual(
            hits, [],
            f"driver/p115/ 之外仍有 p115client 写调用（须改走新驱动 provider）：{hits}",
        )

    def test_client_construction_allowlist(self):
        hits = _scan_constructors()
        allowed = {
            (rel, name)
            for (rel, name) in ALLOWLIST_CONSTRUCTORS
        }
        unexpected = [
            (rel, lineno, name)
            for (rel, lineno, name) in hits
            if (rel, name) not in allowed
        ]
        self.assertEqual(
            unexpected, [],
            f"client 构造出现在 allowlist 之外：{unexpected}",
        )
        self.assertEqual(
            {(rel, name) for (rel, _, name) in hits},
            allowed,
            f"client 构造 allowlist 已漂移（当前：{hits}，期望：{sorted(allowed)}）",
        )


class _FakeClient46(FakeP115Client):
    """FakeP115Client + 分享/离线/回收站写接口（按需失败可配）。"""

    def __init__(self):
        super().__init__()
        self.fail_times = {}  # method -> 还要失败几次（429 文本异常）
        self.dir_listings = {}

    def _maybe_fail(self, method):
        remaining = self.fail_times.get(method, 0)
        if remaining > 0:
            self.fail_times[method] = remaining - 1
            raise RuntimeError("429 Too Many Requests")

    def share_receive(self, payload, **kwargs):
        self._record("share_receive", payload)
        self._maybe_fail("share_receive")
        return self._ok({})

    def clouddownload_task_add_urls(self, payload, **kwargs):
        self._record("clouddownload_task_add_urls", payload)
        self._maybe_fail("clouddownload_task_add_urls")
        return self._ok({"result": []})

    def clouddownload_task_del(self, payload, **kwargs):
        self._record("clouddownload_task_del", payload)
        self._maybe_fail("clouddownload_task_del")
        return self._ok({})

    def clouddownload_task_restart(self, payload, **kwargs):
        self._record("clouddownload_task_restart", payload)
        self._maybe_fail("clouddownload_task_restart")
        return self._ok({})

    def recyclebin_revert(self, payload, **kwargs):
        self._record("recyclebin_revert", payload)
        self._maybe_fail("recyclebin_revert")
        return self._ok({})

    def fs_mkdir(self, payload, **kwargs):
        # 真客户端 fs_mkdir 返回顶层 cid（与 storage.create_folder 的
        # 读取口径一致）；phase_a 基类把它嵌在 data 里，这里按真形状覆盖。
        self._record("fs_mkdir", payload)
        self._maybe_fail("fs_mkdir")
        return {"state": True, "cid": 999}

    def fs_move(self, payload, pid=0, **kwargs):
        self._record("fs_move", payload, pid=pid)
        self._maybe_fail("fs_move")
        # 模拟移动成功：目标目录出现该文件（供移动后轮询确认）。
        for file_id in payload if isinstance(payload, list) else [payload]:
            self.dir_listings.setdefault(int(pid), []).append(
                {"fid": int(file_id), "n": "E01.mkv", "s": 1000,
                 "pt": 1700000000, "pc": "pc1"}
            )
        return self._ok({})


class _RecordingLimiter:
    """只记 acquire 次数的限流器替身（不 sleep）。"""

    def __init__(self):
        self.acquires = 0

    def acquire(self, *args, **kwargs):
        self.acquires += 1


def _make_provider(fake_client=None, breaker=None, limiter=None):
    provider_cls = MODS["provider"].P115Provider
    return provider_cls(
        client=fake_client,
        storage=None,
        upload_service=None,
        id_cache=None,
        item_cache=None,
        sha1_cache=None,
        rate_limiter=limiter if limiter is not None else _RecordingLimiter(),
        breaker=breaker,
    )


class TestProviderGuardedWrites(unittest.TestCase):
    def setUp(self):
        retry_mod = MODS["retry"]
        self._saved_backoff = dict(retry_mod.UPLOAD_429_BACKOFF)
        # 退避表改小：429 测试不等 5 秒；tearDown 恢复默认值。
        retry_mod.configure_429_backoff(
            base_delay=0.01, factor=2.0, jitter=0.0, max_delay=0.05
        )
        self.addCleanup(
            lambda: retry_mod.configure_429_backoff(**self._saved_backoff)
        )

    def _open_breaker(self):
        breaker = MODS["ratelimit"].CircuitBreaker(
            failure_threshold=1, cooldown_seconds=300.0
        )
        breaker.record_failure()
        self.assertEqual(breaker.state(), "open")
        return breaker

    def test_share_receive_breaker_open_skips_without_request(self):
        fake = _FakeClient46()
        provider = _make_provider(fake, breaker=self._open_breaker())
        with self.assertRaises(RuntimeError):
            provider.share_receive("sc", "rc", "0", 123)
        self.assertEqual(
            [c for c in fake.calls if c[0] == "share_receive"], [],
            "熔断打开时分享接收不得发请求",
        )

    def test_share_receive_429_retries_with_backoff_table(self):
        fake = _FakeClient46()
        fake.fail_times["share_receive"] = 2
        provider = _make_provider(fake)
        resp = provider.share_receive("sc", "rc", "0", 123)
        self.assertTrue(resp.get("state"))
        self.assertEqual(
            len([c for c in fake.calls if c[0] == "share_receive"]), 3,
            "429 两次后第三次成功：共 3 次调用",
        )

    def test_offline_add_breaker_open_skips(self):
        fake = _FakeClient46()
        provider = _make_provider(fake, breaker=self._open_breaker())
        with self.assertRaises(RuntimeError):
            provider.add_offline_tasks(["ed2k://x"], 123)
        self.assertEqual(
            [c for c in fake.calls if c[0] == "clouddownload_task_add_urls"], [],
        )

    def test_offline_add_429_retries(self):
        fake = _FakeClient46()
        fake.fail_times["clouddownload_task_add_urls"] = 1
        provider = _make_provider(fake)
        resp = provider.add_offline_tasks(["ed2k://x"], 123)
        self.assertTrue(resp.get("state"))
        self.assertEqual(
            len([c for c in fake.calls if c[0] == "clouddownload_task_add_urls"]), 2,
        )

    def test_move_files_breaker_open_skips(self):
        fake = _FakeClient46()
        provider = _make_provider(fake, breaker=self._open_breaker())
        result = provider.move_files([{
            "file_id": 101, "target_dir": "/媒体库", "name": "E01.mkv",
            "size": 1000, "is_dir": False,
        }])
        self.assertFalse(result.get("success"))
        self.assertEqual(result.get("moved"), [])
        self.assertTrue(result.get("errors"), "熔断打开时移动应记 errors")
        self.assertEqual([c for c in fake.calls if c[0] == "fs_move"], [])

    def test_delete_files_breaker_open_skips(self):
        fake = _FakeClient46()
        provider = _make_provider(fake, breaker=self._open_breaker())
        result = provider.delete_files([201])
        self.assertFalse(result.get("success"))
        self.assertEqual(result.get("deleted"), [])
        self.assertTrue(result.get("errors"), "熔断打开时删除应记 errors")
        self.assertEqual([c for c in fake.calls if c[0] == "fs_delete"], [])

    def test_organize_move_goes_through_provider_and_pacing(self):
        fake = _FakeClient46()
        limiter = _RecordingLimiter()
        provider = _make_provider(fake, limiter=limiter)
        result = provider.move_files([{
            "file_id": 101, "target_dir": "/媒体库/剧集", "name": "E01.mkv",
            "size": 1000, "is_dir": False,
        }])
        self.assertTrue(result.get("success"), result)
        self.assertEqual(result.get("moved"), [101])
        self.assertTrue(
            any(c[0] == "fs_move" for c in fake.calls),
            "整理移动须经 provider 调 fs_move",
        )
        self.assertGreater(limiter.acquires, 0, "整理移动须过 pacing（限流器 acquire）")

    def test_revert_recyclebin_through_provider(self):
        fake = _FakeClient46()
        provider = _make_provider(fake)
        self.assertTrue(provider.revert_recyclebin(["r1", "r2"]))
        self.assertTrue(
            any(c[0] == "recyclebin_revert" for c in fake.calls),
        )

    def test_create_directory_through_provider(self):
        fake = _FakeClient46()
        provider = _make_provider(fake)
        new_id = provider.create_directory(123, "子目录")
        self.assertEqual(new_id, 999)
        self.assertTrue(any(c[0] == "fs_mkdir" for c in fake.calls))


class TestRateLimitWiring(unittest.TestCase):
    def test_rate_limit_off_by_default_builds_no_bucket(self):
        driver = MODS["__init__"].create_driver({"cookie": ""})
        self.assertEqual(driver.config.get("upload_rate_limit"), 0)
        self.assertIsNone(driver.upload_rate_bucket)

    def test_rate_limit_on_builds_token_bucket(self):
        driver = MODS["__init__"].create_driver(
            {"cookie": "", "upload_rate_limit": 10}
        )
        bucket = driver.upload_rate_bucket
        self.assertIsNotNone(bucket)
        self.assertAlmostEqual(bucket.rate, 10 * 1024 * 1024)
        self.assertEqual(driver.upload_service.rate_bucket, bucket)


class TestBackpressureField(unittest.TestCase):
    """背压字段在 definition.py 的 schema 里、默认 2、钳制 0–10。"""

    def _load_definition(self):
        root = types.ModuleType("csx46test")
        root.__path__ = []
        sys.modules["csx46test"] = root
        core_pkg = types.ModuleType("csx46test.core")
        core_pkg.__path__ = []
        sys.modules["csx46test.core"] = core_pkg
        drive_pkg = types.ModuleType("csx46test.drive")
        drive_pkg.__path__ = []
        sys.modules["csx46test.drive"] = drive_pkg
        p115_pkg = types.ModuleType("csx46test.drive.p115")
        p115_pkg.__path__ = []
        sys.modules["csx46test.drive.p115"] = p115_pkg
        # P2 第 0 步：core/definitions.py 已成转接层，需注册 domain 包
        # （转接层做 ``from ..domain.definitions import ...``）。
        domain_pkg = types.ModuleType("csx46test.domain")
        domain_pkg.__path__ = [str(PLUGIN_DIR / "domain")]
        sys.modules["csx46test.domain"] = domain_pkg

        def _load(name, path):
            spec = importlib.util.spec_from_file_location(name, str(path))
            module = importlib.util.module_from_spec(spec)
            module.__package__ = name.rpartition(".")[0]
            sys.modules[name] = module
            spec.loader.exec_module(module)
            return module

        _load("csx46test.core.definitions", PLUGIN_DIR / "core" / "definitions.py")
        client_stub = types.ModuleType("csx46test.drive.p115.client")
        client_stub.P115CheckinError = type(
            "P115CheckinError", (RuntimeError,), {}
        )
        client_stub.P115ClientManager = object
        sys.modules["csx46test.drive.p115.client"] = client_stub
        provider_stub = types.ModuleType("csx46test.drive.p115.provider")
        provider_stub.create_p115_provider = lambda *a, **k: None
        sys.modules["csx46test.drive.p115.provider"] = provider_stub
        return _load(
            "csx46test.drive.p115.definition",
            PLUGIN_DIR / "drive" / "p115" / "definition.py",
        )

    def _all_fields(self):
        module = self._load_definition()
        fields = {}
        for group in module.P115DriverDefinition.get_config_groups():
            for field in group.fields:
                fields[field.key] = field
        return fields

    def test_backpressure_field_present_with_defaults(self):
        fields = self._all_fields()
        field = fields.get("cross_transfer_backpressure_threshold")
        self.assertIsNotNone(field, "definition.py 缺背压字段")
        self.assertEqual(field.type, "number")
        self.assertEqual(field.default, 2)
        self.assertEqual(field.min, 0)
        self.assertEqual(field.max, 10)
        self.assertIn("organize_after_upload", field.hint or "")

    def test_upload_fields_single_source(self):
        """上传字段只在 definition.py 出现一次（transfer.js 的重复已删）。"""
        fields = self._all_fields()
        for key in (
            "cross_transfer_upload_concurrency",
            "cross_transfer_upload_partsize_mb",
            "cross_transfer_upload_breaker_threshold",
            "cross_transfer_upload_breaker_cooldown_seconds",
            "cross_transfer_upload_proxy",
            "cross_transfer_daily_upload_limit_gb",
        ):
            self.assertIn(key, fields, f"definition.py 缺上传字段 {key}")
        transfer_js = (
            REPO_ROOT / "frontend" / "cloudsubscribex" / "src" / "config"
            / "fields" / "transfer.js"
        ).read_text(encoding="utf-8")
        for key in (
            "cross_transfer_upload_concurrency",
            "cross_transfer_upload_partsize_mb",
            "cross_transfer_upload_breaker_threshold",
            "cross_transfer_upload_breaker_cooldown_seconds",
            "cross_transfer_upload_proxy",
            "cross_transfer_daily_upload_limit_gb",
        ):
            self.assertNotIn(
                f'"{key}"', transfer_js,
                f"transfer.js 里仍有与 definition.py 重复的上传字段 {key}",
            )


if __name__ == "__main__":
    unittest.main()
