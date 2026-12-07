"""回归单测：上传背压门 Q4（3.2.0）。

覆盖（任务书 §8）：
1. 阈值内不阻塞；2. 达到阈值阻塞等待；3. 上传终态后放行（含成功与
   失败两路）；4. 阈值 0 关闭；5. organize_after_upload 关时失效；
6. 超龄条目过期；7. 等待超时 30 分钟记 failed（原因“等待上传超时”）。

超时逻辑可注入：``BackpressureGate(wait_timeout_s=...)``，单测传小值
模拟超时，不用真实等 30 分钟；条目超龄用可注入的 ``time_fn`` 模拟
时钟推进。``TransferService`` 层用假驱动 + 假夸克下载器（下载在
``threading.Event`` 上阻塞，可精确控制在途状态），不碰真机、不碰
115、不碰 MP 整理链。
"""

from __future__ import annotations

import importlib.util
import os
import shutil
import sys
import tempfile
import threading
import time
import types
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from plugin_env import ensure_package  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent
PLUGIN_DIR = REPO_ROOT / "plugins.v3" / "cloudsubscribex"

# ---------------------------------------------------------------------------
# 模块加载：v3 插件模块在隔离包名 csx320bp 下加载，避免与其它测试文件
# 的 cloudsubscribex.* 占位互相污染；重依赖一律打桩。
# ---------------------------------------------------------------------------

_PKG = "csx320bp"


def _ensure_pkg(name: str, path: Path | None = None) -> types.ModuleType:
    module = sys.modules.get(name)
    if module is None:
        module = types.ModuleType(name)
        module.__path__ = [str(path)] if path else []
        sys.modules[name] = module
    parent_name, _, child = name.rpartition(".")
    if parent_name and child:
        parent = sys.modules.get(parent_name)
        if parent is not None:
            setattr(parent, child, module)
    return module


def _load(name: str, relpath: str) -> types.ModuleType:
    path = REPO_ROOT / relpath
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    module.__package__ = name.rsplit(".", 1)[0]
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _stub_module(name: str, **attrs: object) -> types.ModuleType:
    module = types.ModuleType(name)
    for key, value in attrs.items():
        setattr(module, key, value)
    sys.modules[name] = module
    parent_name, _, child = name.rpartition(".")
    if parent_name and child:
        parent = sys.modules.get(parent_name)
        if parent is not None:
            setattr(parent, child, module)
    return module


_ensure_pkg(_PKG, PLUGIN_DIR)
_ensure_pkg(f"{_PKG}.transfer_engine", PLUGIN_DIR / "transfer_engine")
_ensure_pkg(f"{_PKG}.downloader", PLUGIN_DIR / "downloader")
_ensure_pkg(f"{_PKG}.core", PLUGIN_DIR / "core")
_ensure_pkg(f"{_PKG}.core.services", PLUGIN_DIR / "core" / "services")


class _FakeSpeedSampler:
    """downloader.download._SpeedSampler 替身：速度恒为 0。"""

    def update(self, done: int) -> float:
        return 0.0


def _fake_normalize_file_info(file_info):  # noqa: ANN001, ANN202
    """downloader.base.normalize_file_info 替身：只规范 dict 形态。"""
    if isinstance(file_info, dict):
        return {
            "id": str(file_info.get("id") or ""),
            "name": str(file_info.get("name") or ""),
            "size": int(file_info.get("size") or 0),
            "sha1": str(file_info.get("sha1") or ""),
            "md5": str(file_info.get("md5") or ""),
        }
    return {}


_stub_module(
    f"{_PKG}.downloader.base",
    normalize_file_info=_fake_normalize_file_info,
)
_stub_module(
    f"{_PKG}.downloader.download",
    _SpeedSampler=_FakeSpeedSampler,
)

backpressure_module = _load(
    f"{_PKG}.transfer.backpressure",
    "plugins.v3/cloudsubscribex/transfer_engine/backpressure.py",
)
hooks_module = _load(
    f"{_PKG}.transfer.hooks",
    "plugins.v3/cloudsubscribex/transfer_engine/hooks.py",
)
service_module = _load(
    f"{_PKG}.transfer.service",
    "plugins.v3/cloudsubscribex/transfer_engine/service.py",
)

BackpressureGate = backpressure_module.BackpressureGate
clamp_backpressure_threshold = backpressure_module.clamp_backpressure_threshold
DEFAULT_BACKPRESSURE_THRESHOLD = (
    backpressure_module.DEFAULT_BACKPRESSURE_THRESHOLD
)
TransferService = service_module.TransferService

# runtime.py 的宿主依赖：app.* 用 plugin_env 占位包，插件内依赖打桩。
for _app_name in (
    "app", "app.core", "app.core.config", "app.log",
    "app.schemas", "app.schemas.types",
    "app.db", "app.db.subscribe_oper",
    "app.helper", "app.helper.mediaserver",
    "app.application", "app.application.mediaserver",
    "app.utils",
):
    ensure_package(_app_name)
_core_stub = _stub_module(
    f"{_PKG}.core",
    CloudDriveCapability=SimpleNamespace(OFFLINE_TASKS="offline_tasks"),
    OwnerDelegator=object,
)
# core 仍是真实包目录：config.py 的相对导入（.config_normalize /
# .media）要走它找真实兄弟模块。
_core_stub.__path__ = [str(PLUGIN_DIR / "core")]
_stub_module(
    f"{_PKG}.core.media",
    media_identity=lambda subscribe: ("", ""),
    tmdb_id_of=lambda subscribe: 0,
)
_stub_module(
    f"{_PKG}.core.downloader_view",
    display_phase=lambda item: str(item.get("phase") or ""),
    display_progress=lambda item: 0,
)
runtime_module = _load(
    f"{_PKG}.core.services.runtime",
    "plugins.v3/cloudsubscribex/core/services/runtime.py",
)
SyncRuntimeService = runtime_module.SyncRuntimeService

# config.py：真实加载，验证默认值与白名单（重依赖走 app.* 占位包；
# collect_definitions_defaults 内部 try/except 兜底，失败只记 debug）。
# notify/templates 要 jinja2，测试 venv 里没有：只打桩到够
# get_default_config() 展开 DEFAULT_TEMPLATES 的程度。桩只在加载
# config 期间存在，加载完立即撤掉——templates.py 导入时已把
# Environment / TemplateError / _ENV 绑进自己命名空间，撤桩不影响它；
# 但桩留在 sys.modules 里会遮住其它测试文件自己的 jinja2 桩
#（test_emby_notify_telemetry_phase_e.py 的 _stub_jinja2 只在
# "jinja2" 不在 sys.modules 时才装，遮住后它的模板渲染测试会失败）。
_jinja2_stub_installed = False
if "jinja2" not in sys.modules:
    try:
        import jinja2  # noqa: F401
    except ImportError:
        class _StubTemplateError(Exception):
            pass

        class _StubTemplate:
            def render(self, **context):
                return ""

        class _StubEnvironment:
            def __init__(self, **kwargs):
                pass

            def from_string(self, source):
                return _StubTemplate()

        _stub_module(
            "jinja2",
            Environment=_StubEnvironment,
            TemplateError=_StubTemplateError,
        )
        _jinja2_stub_installed = True
_config_module = _load(
    f"{_PKG}.core.config",
    "plugins.v3/cloudsubscribex/core/config.py",
)
if _jinja2_stub_installed:
    sys.modules.pop("jinja2", None)
UIConfig = _config_module.UIConfig


# ---------------------------------------------------------------------------
# 假驱动 / 假下载器
# ---------------------------------------------------------------------------

class FakeProvider:
    """115 provider 替身：去重查 + 移动 + 上传后确认。"""

    def __init__(self) -> None:
        self.moved: dict[str, int] = {}
        self.lock = threading.Lock()

    def find_file(self, target_path: str, name: str):
        with self.lock:
            size = self.moved.get(name)
        if size is None:
            return None
        return {"id": "fake-id", "name": name, "size": size}

    def move_files(self, moves):
        with self.lock:
            for move in moves:
                # 测试文件一律 10 字节：移动后确认查到的大小必须 > 0 且
                # 与任务 total 一致，否则 _success_result 会判 0 字节假成功。
                self.moved[str(move.get("new_name") or "")] = 10
        return {}


class FakeDriver:
    """115 驱动替身：upload_file 记成功并登记目标文件。"""

    def __init__(self, provider: FakeProvider) -> None:
        self.provider = provider
        self.upload_calls: list[str] = []
        self.fail_names: set[str] = set()

    def upload_file(self, local_path: str, target: str, sha1=None):
        name = str(target or "").rsplit("/", 1)[-1]
        size = Path(local_path).stat().st_size
        with threading.Lock():
            self.upload_calls.append(name)
        if name in self.fail_names:
            return {"success": False, "error": "模拟上传失败"}
        self.provider.moved[name] = size
        return {"success": True, "reused": False, "bytes_uploaded": size}


class FakeDownloader:
    """夸克下载器替身：按文件名阻塞在 Event 上，写出定长文件。

    ``blockers[name]`` 是每文件的放行事件；没登记时直接写完返回。
    ``fail_names`` 里的文件下载即抛错（模拟下载失败终态）。
    ``entered`` / ``max_entered`` 记录同时在下载的文件数。
    """

    def __init__(self, download_dir: str) -> None:
        self.download_dir = download_dir
        self.blockers: dict[str, threading.Event] = {}
        self.fail_names: set[str] = set()
        self.entered = 0
        self.max_entered = 0
        self.lock = threading.Lock()

    def download(self, info, download_dir, progress_cb=None):
        name = str(info.get("name") or "")
        size = int(info.get("size") or 0)
        with self.lock:
            self.entered += 1
            self.max_entered = max(self.max_entered, self.entered)
        try:
            if name in self.fail_names:
                raise RuntimeError("模拟下载失败")
            blocker = self.blockers.get(name)
            if blocker is not None:
                assert blocker.wait(timeout=30), f"下载 {name} 等放行超时"
            path = Path(download_dir) / name
            path.write_bytes(b"0" * size)
            return str(path)
        finally:
            with self.lock:
                self.entered -= 1


def _file_info(name: str, sha1: str, size: int = 10) -> dict:
    return {"id": f"id-{name}", "name": name, "size": size, "sha1": sha1,
            "md5": ""}


def _wait_until(predicate, timeout: float = 10.0,
                interval: float = 0.05) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(interval)
    return predicate()


# ---------------------------------------------------------------------------
# 门本身的单测
# ---------------------------------------------------------------------------

class TestClampThreshold(unittest.TestCase):
    def test_clamp(self):
        self.assertEqual(clamp_backpressure_threshold(2), 2)
        self.assertEqual(clamp_backpressure_threshold(0), 0)
        self.assertEqual(clamp_backpressure_threshold(-1), 0)
        self.assertEqual(clamp_backpressure_threshold(11), 10)
        self.assertEqual(clamp_backpressure_threshold(10), 10)
        self.assertEqual(clamp_backpressure_threshold("abc"), 2)
        self.assertEqual(clamp_backpressure_threshold(None), 2)
        self.assertEqual(clamp_backpressure_threshold("5"), 5)


class TestBackpressureGate(unittest.TestCase):
    def _gate(self, threshold=2, **kwargs):
        kwargs.setdefault("organize_enabled_getter", lambda: True)
        kwargs.setdefault("threshold_getter", lambda: threshold)
        return BackpressureGate(**kwargs)

    def test_threshold_zero_disables(self):
        gate = self._gate(threshold=0)
        self.assertTrue(gate.acquire("k1"))
        self.assertTrue(gate.acquire("k2"))
        self.assertEqual(gate.pending_nonrapid, 0)
        self.assertTrue(gate.paused)
        self.assertEqual(
            gate.snapshot(),
            {"paused": True, "pending_nonrapid": 0, "threshold": 0},
        )

    def test_organize_off_disables(self):
        gate = BackpressureGate(
            threshold_getter=lambda: 1,
            organize_enabled_getter=lambda: False,
        )
        self.assertTrue(gate.acquire("k1"))
        self.assertEqual(gate.pending_nonrapid, 0)
        self.assertTrue(gate.snapshot()["paused"])

    def test_no_organize_getter_disables_fail_closed(self):
        # 开关状态未知时门恒关闭，不在未知状态下限流。
        gate = BackpressureGate(threshold_getter=lambda: 1)
        self.assertTrue(gate.acquire("k1"))
        self.assertEqual(gate.pending_nonrapid, 0)
        self.assertTrue(gate.paused)

    def test_within_threshold_not_blocked(self):
        gate = self._gate(threshold=2)
        self.assertTrue(gate.acquire("k1"))
        self.assertTrue(gate.acquire("k2"))
        self.assertEqual(gate.pending_nonrapid, 2)
        self.assertEqual(
            gate.snapshot(),
            {"paused": False, "pending_nonrapid": 2, "threshold": 2},
        )

    def test_acquire_same_key_idempotent(self):
        gate = self._gate(threshold=1)
        self.assertTrue(gate.acquire("sha1:ABC"))
        self.assertTrue(gate.acquire("sha1:ABC"))
        self.assertEqual(gate.pending_nonrapid, 1)

    def test_blocks_at_threshold_and_releases_on_terminal(self):
        gate = self._gate(threshold=1)
        self.assertTrue(gate.acquire("k1"))
        acquired: list[bool] = []

        def _waiter():
            acquired.append(gate.acquire("k2", timeout_s=10))

        thread = threading.Thread(target=_waiter, daemon=True)
        thread.start()
        time.sleep(0.3)
        self.assertEqual(acquired, [])  # 还在等，没放行
        self.assertEqual(gate.pending_nonrapid, 1)
        self.assertTrue(gate.release("k1"))  # 上传终态
        thread.join(timeout=5)
        self.assertEqual(acquired, [True])
        self.assertEqual(gate.pending_nonrapid, 1)

    def test_wait_timeout_returns_false(self):
        # 可注入的小超时模拟 30 分钟等待超时，不用真实等。
        gate = self._gate(threshold=1, wait_timeout_s=0.2)
        self.assertTrue(gate.acquire("k1"))
        started = time.monotonic()
        self.assertFalse(gate.acquire("k2"))
        self.assertLess(time.monotonic() - started, 10)
        self.assertEqual(gate.pending_nonrapid, 1)  # 超时没占位

    def test_expired_entries_purged(self):
        clock = [1000.0]
        gate = self._gate(
            threshold=1, entry_ttl_s=3600, time_fn=lambda: clock[0],
        )
        self.assertTrue(gate.acquire("k1"))
        clock[0] = 1000.0 + 3601.0  # 推进 1 小时零 1 秒
        self.assertEqual(gate.purge_expired(), 1)
        self.assertEqual(gate.pending_nonrapid, 0)
        self.assertTrue(gate.acquire("k2"))  # 过期后空位恢复

    def test_rapid_mark_never_counts(self):
        gate = self._gate(threshold=1)
        self.assertTrue(gate.acquire("k1"))
        self.assertTrue(gate.mark_rapid("k1"))  # 上传发现是秒传
        self.assertEqual(gate.pending_nonrapid, 0)
        self.assertTrue(gate.acquire("k1"))  # 再调不占位
        self.assertEqual(gate.pending_nonrapid, 0)
        self.assertTrue(gate.probe_hit("sha1:ZZZ"))
        self.assertTrue(gate.acquire("sha1:ZZZ"))
        self.assertEqual(gate.pending_nonrapid, 0)

    def test_probe_miss_and_register_nonrapid(self):
        gate = self._gate(threshold=1)
        self.assertTrue(gate.probe_miss("k1"))
        self.assertFalse(gate.register_nonrapid("k2"))  # 满了，不等
        self.assertTrue(gate.release("k1"))
        self.assertTrue(gate.register_nonrapid("k2"))

    def test_release_unknown_key_is_noop(self):
        gate = self._gate(threshold=1)
        self.assertFalse(gate.release("nope"))

    def test_default_threshold_is_two(self):
        self.assertEqual(DEFAULT_BACKPRESSURE_THRESHOLD, 2)
        gate = BackpressureGate(organize_enabled_getter=lambda: True)
        self.assertEqual(gate.threshold, 2)


# ---------------------------------------------------------------------------
# TransferService 接线单测
# ---------------------------------------------------------------------------

class TransferServiceBackpressureCase(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.mkdtemp(prefix="csx320-bp-")
        self.provider = FakeProvider()
        self.driver = FakeDriver(self.provider)
        self.downloader = FakeDownloader(self.tmpdir)

    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def _service(self, threshold=1, organize_on=True, max_concurrent=2,
                 wait_timeout_s=None):
        gate_kwargs = {}
        if wait_timeout_s is not None:
            gate_kwargs["wait_timeout_s"] = wait_timeout_s
        gate = BackpressureGate(
            threshold_getter=lambda: threshold,
            organize_enabled_getter=lambda: organize_on,
            **gate_kwargs,
        )
        return TransferService(
            driver=self.driver,
            downloaders={"quark": self.downloader},
            download_dir=self.tmpdir,
            max_concurrent=max_concurrent,
            organize_enabled=False,  # 只关整理钩子，不影响背压门
            backpressure_gate=gate,
        )

    def _create_quark(self, service, name, sha1):
        return service.create_from_cloud_file(
            "quark", _file_info(name, sha1), "115", "/转存",
            target_name=name, download_only=False,
        )["id"]

    def test_within_threshold_not_blocked(self):
        service = self._service(threshold=2, max_concurrent=5)
        for name in ("a.mkv", "b.mkv"):
            self.downloader.blockers[name] = threading.Event()
        task_a = self._create_quark(service, "a.mkv", "sha1-a")
        task_b = self._create_quark(service, "b.mkv", "sha1-b")
        self.assertTrue(_wait_until(
            lambda: self.downloader.max_entered >= 2))
        self.assertEqual(service.backpressure_snapshot()["pending_nonrapid"], 2)
        for name in ("a.mkv", "b.mkv"):
            self.downloader.blockers[name].set()
        self.assertTrue(service.wait(task_a))
        self.assertTrue(service.wait(task_b))

    def test_blocks_at_threshold_and_releases_on_success(self):
        service = self._service(threshold=1)
        self.downloader.blockers["a.mkv"] = threading.Event()
        self.downloader.blockers["b.mkv"] = threading.Event()
        task_a = self._create_quark(service, "a.mkv", "sha1-a")
        # 先等 A 占住唯一的空位，再建 B：否则 B 的线程可能抢先占位。
        self.assertTrue(_wait_until(
            lambda: service.get(task_a)["status"] == "running"))
        task_b = self._create_quark(service, "b.mkv", "sha1-b")
        # B 卡在门前：还是 pending，没开始下载。
        time.sleep(0.3)
        self.assertEqual(service.get(task_b)["status"], "pending")
        self.assertIsNone(service.get(task_b)["started_at"])
        self.assertEqual(service.backpressure_snapshot()["pending_nonrapid"], 1)
        # A 下载完 → 上传成功 → 终态释放，B 才放行。
        self.downloader.blockers["a.mkv"].set()
        self.assertTrue(service.wait(task_a))
        self.assertTrue(_wait_until(
            lambda: service.get(task_b)["status"] == "running"))
        self.downloader.blockers["b.mkv"].set()
        self.assertTrue(service.wait(task_b))
        self.assertEqual(service.backpressure_snapshot()["pending_nonrapid"], 0)

    def test_releases_on_download_failure(self):
        service = self._service(threshold=1)
        self.downloader.fail_names.add("a.mkv")
        self.downloader.blockers["b.mkv"] = threading.Event()
        task_a = self._create_quark(service, "a.mkv", "sha1-a")
        # 先等 A 下载失败终态（已释放），再建 B。
        self.assertTrue(_wait_until(
            lambda: service.get(task_a)["status"] == "failed"))
        task_b = self._create_quark(service, "b.mkv", "sha1-b")
        self.assertFalse(service.wait(task_a))  # A 下载失败
        self.assertEqual(service.get(task_a)["status"], "failed")
        # A 失败终态已释放，B 放行。
        self.assertTrue(_wait_until(
            lambda: service.get(task_b)["status"] == "running"))
        self.downloader.blockers["b.mkv"].set()
        self.assertTrue(service.wait(task_b))

    def test_threshold_zero_disables(self):
        service = self._service(threshold=0, max_concurrent=5)
        for name in ("a.mkv", "b.mkv", "c.mkv"):
            self.downloader.blockers[name] = threading.Event()
        tasks = [self._create_quark(service, n, f"sha1-{n}")
                 for n in ("a.mkv", "b.mkv", "c.mkv")]
        self.assertTrue(_wait_until(
            lambda: self.downloader.max_entered >= 3))
        self.assertEqual(service.backpressure_snapshot()["pending_nonrapid"], 0)
        for name in ("a.mkv", "b.mkv", "c.mkv"):
            self.downloader.blockers[name].set()
        for task_id in tasks:
            self.assertTrue(service.wait(task_id))

    def test_organize_off_disables(self):
        service = self._service(threshold=1, organize_on=False,
                                max_concurrent=5)
        for name in ("a.mkv", "b.mkv", "c.mkv"):
            self.downloader.blockers[name] = threading.Event()
        tasks = [self._create_quark(service, n, f"sha1-{n}")
                 for n in ("a.mkv", "b.mkv", "c.mkv")]
        self.assertTrue(_wait_until(
            lambda: self.downloader.max_entered >= 3))
        self.assertTrue(service.backpressure_snapshot()["paused"])
        for name in ("a.mkv", "b.mkv", "c.mkv"):
            self.downloader.blockers[name].set()
        for task_id in tasks:
            self.assertTrue(service.wait(task_id))

    def test_wait_timeout_marks_failed(self):
        # 门等待超时注入 0.2 秒，模拟 30 分钟超时：B 记 failed，原因
        # “等待上传超时”；A 不受影响。
        service = self._service(threshold=1, wait_timeout_s=0.2)
        self.downloader.blockers["a.mkv"] = threading.Event()
        task_a = self._create_quark(service, "a.mkv", "sha1-a")
        self.assertTrue(_wait_until(
            lambda: service.get(task_a)["status"] == "running"))
        task_b = self._create_quark(service, "b.mkv", "sha1-b")
        self.assertFalse(service.wait(task_b, poll_seconds=0.05))
        failed = service.get(task_b)
        self.assertEqual(failed["status"], "failed")
        self.assertEqual(failed["message"], "等待上传超时")
        self.assertIn("等待上传超时", failed["error"])
        self.assertEqual(service.backpressure_snapshot()["pending_nonrapid"], 1)
        self.downloader.blockers["a.mkv"].set()
        self.assertTrue(service.wait(task_a))

    def test_115_source_does_not_occupy_gate(self):
        service = self._service(threshold=1)
        self.downloader.blockers["a.mkv"] = threading.Event()
        task_a = self._create_quark(service, "a.mkv", "sha1-a")
        self.assertTrue(_wait_until(
            lambda: service.get(task_a)["status"] == "running"))
        # 115 内移动不下载到本地：门满了也不等，直接成功。
        task_115 = service.create_from_cloud_file(
            "115", _file_info("m.mkv", "sha1-m"), "115", "/转存",
            target_name="m.mkv", download_only=False,
        )["id"]
        self.assertTrue(service.wait(task_115, poll_seconds=0.05))
        self.assertEqual(service.get(task_115)["status"], "success")
        self.assertEqual(service.backpressure_snapshot()["pending_nonrapid"], 1)
        self.downloader.blockers["a.mkv"].set()
        self.assertTrue(service.wait(task_a))


# ---------------------------------------------------------------------------
# 配置默认值与 runtime 快照
# ---------------------------------------------------------------------------

class TestConfigDefault(unittest.TestCase):
    def test_backpressure_threshold_default(self):
        defaults = UIConfig.get_default_config()
        self.assertIn("cross_transfer_backpressure_threshold", defaults)
        self.assertEqual(defaults["cross_transfer_backpressure_threshold"], 2)
        # 白名单由 get_default_config 自动派生：新键必须能落到实例属性上。
        self.assertIn(
            "cross_transfer_backpressure_threshold",
            _config_module.PLUGIN_CONFIG_KEYS,
        )
        self.assertTrue(
            _config_module.is_plugin_config_key(
                "cross_transfer_backpressure_threshold"
            )
        )


class TestRuntimeSnapshot(unittest.TestCase):
    def _runtime(self, transfer_service):
        runtime = SyncRuntimeService.__new__(SyncRuntimeService)
        runtime._runtime_revision = 1
        runtime._runtime_revision_lock = threading.Lock()
        runtime._history_revision = 1
        runtime._sync_status = "idle"
        runtime._sync_task_text = ""
        runtime._sync_progress = 0
        runtime._sync_context = {}
        runtime._sync_tasks = {}
        runtime._sync_tasks_lock = threading.Lock()
        runtime._sync_handler = None
        runtime._cloud_drive = None
        runtime._transfer_service = transfer_service
        return runtime

    def test_snapshot_reads_gate(self):
        fake_transfer = SimpleNamespace(
            ACTIVE={"pending", "running", "stopping"},
            list=lambda: [],
            backpressure_snapshot=lambda: {
                "paused": False, "pending_nonrapid": 1, "threshold": 2,
            },
        )
        snapshot = self._runtime(fake_transfer)._runtime_snapshot()
        self.assertEqual(
            snapshot["backpressure"],
            {"paused": False, "pending_nonrapid": 1, "threshold": 2},
        )

    def test_snapshot_without_transfer_service(self):
        snapshot = self._runtime(None)._runtime_snapshot()
        self.assertEqual(
            snapshot["backpressure"],
            {"paused": True, "pending_nonrapid": 0, "threshold": 2},
        )


if __name__ == "__main__":
    unittest.main()
