"""dev.23 修复：续扫期望跨批累计 + 只有从头全量才跑 remove_unless。

17:12 机制：续扫轮 expected_all 只含本批 448，去比全局本地 12945，
删 12497；阀门因 3 点 CV 稳定打开；dev.21 无 expected_too_small 防线。

修法（任务 2 选 (a)）：
- 期望集合随断点一起持久化（每对每批的期望 + 覆盖标志），续扫轮
  加载旧期望再续；
- 只有从头开始且未中断、且全部目录对都扫完的轮次，才有资格调
  remove_unless；续扫完成轮一律跳过（记明日志，原因 resumed）；
- 断点槽按 cloud_root 分键，不再多对互相覆盖。

本文件先写测试、后修代码：写完先在旧代码上跑，续扫轮“一个不删”、
“期望 1009”、“多对断点不丢”三处必须失败，修完再通过。

断点用剧本时钟控制（不依赖真实耗时）：patch
``cloudsubscribex.utils.strm_scan.time``，monotonic() 在指定调用
次数后跳变，遍历到点即中断；调用次数可精确算出处理了几个目录。
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__))))

import plugin_env  # noqa: E402
from plugin_env import (  # noqa: E402
    install_app_mocks,
    load_module,
    register_package,
)

# --- 默认值：真实插件本体（settings / core/config）---
from test_downloader_plugin_1_9_86 import _load_plugin_module  # noqa: E402

_load_plugin_module()

# --- StrmService：复用 test_strm_dev19 的加载块 ---
install_app_mocks(
    "app.core", "app.core.cache", "app.core.context", "app.core.metainfo",
    "app.modules", "app.modules.filemanager",
    "app.modules.filemanager.transhandler",
    "app.utils", "app.utils.string", "app.db", "app.db.models",
    "app.helper", "app.core.config",
)
_ORIG_BIND_REAL_PATH = plugin_env._bind_real_path
plugin_env._bind_real_path = lambda module, parts: None
try:
    for _name, _path in [
        ("cloudsubscribex", "plugins.v3/cloudsubscribex"),
        ("cloudsubscribex.utils", "plugins.v3/cloudsubscribex/utils"),
        ("cloudsubscribex.core", "plugins.v3/cloudsubscribex/core"),
        ("cloudsubscribex.drive", "plugins.v3/cloudsubscribex/drive"),
        ("cloudsubscribex.drive.p115", "plugins.v3/cloudsubscribex/drive/p115"),
        ("cloudsubscribex.handlers", "plugins.v3/cloudsubscribex/handlers"),
        ("cloudsubscribex.subscribe.engine",
        "plugins.v3/cloudsubscribex/subscribe/engine"),
        ("cloudsubscribex.strm", "plugins.v3/cloudsubscribex/strm"),
    ]:
        register_package(_name, paths=[_path])

    import importlib.util

    from plugin_env import REPO_ROOT

    def _load_strm_package():
        path = os.path.join(REPO_ROOT, "plugins.v3/cloudsubscribex/strm/__init__.py")
        spec = importlib.util.spec_from_file_location(
            "cloudsubscribex.strm", path,
            submodule_search_locations=[os.path.dirname(path)],
        )
        pkg = importlib.util.module_from_spec(spec)
        pkg.__package__ = "cloudsubscribex.strm"
        sys.modules["cloudsubscribex.strm"] = pkg
        spec.loader.exec_module(pkg)
        return pkg

    _naming = sys.modules.get("cloudsubscribex.library.naming")
    if _naming is not None and "plugins.v3" not in str(
            getattr(_naming, "__file__", "")):
        sys.modules.pop("cloudsubscribex.library.naming", None)

    _UTILS_STRM = load_module(
        "cloudsubscribex.utils.strm", "plugins.v3/cloudsubscribex/utils/strm.py")
    load_module(
        "cloudsubscribex.utils.strm_scan", "plugins.v3/cloudsubscribex/utils/strm_scan.py")
    load_module(
        "cloudsubscribex.utils.strm_export", "plugins.v3/cloudsubscribex/utils/strm_export.py")
    load_module(
        "cloudsubscribex.utils.strm_deletion_suppression",
        "plugins.v3/cloudsubscribex/utils/strm_deletion_suppression.py")
    load_module(
        "cloudsubscribex.utils.legacy_strm",
        "plugins.v3/cloudsubscribex/utils/legacy_strm.py")
    _GENERATOR = load_module(
        "cloudsubscribex.strm.generator",
        "plugins.v3/cloudsubscribex/strm/generator.py")
    load_module(
        "cloudsubscribex.strm.scan", "plugins.v3/cloudsubscribex/strm/scan.py")
    load_module(
        "cloudsubscribex.strm.export_tree",
        "plugins.v3/cloudsubscribex/strm/export_tree.py")
    _DUPLICATES = load_module(
        "cloudsubscribex.strm.duplicates",
        "plugins.v3/cloudsubscribex/strm/duplicates.py")
    _STRM_DUP_ENGINE = load_module(
        "cloudsubscribex.subscribe.engine.strm_duplicates",
        "plugins.v3/cloudsubscribex/subscribe/engine/strm_duplicates.py")
    load_module(
        "cloudsubscribex.strm.sync_paths",
        "plugins.v3/cloudsubscribex/strm/sync_paths.py")
    _SYNC_PATHS = sys.modules["cloudsubscribex.strm.sync_paths"]
    _STRM_EXPORT = sys.modules["cloudsubscribex.utils.strm_export"]
    _SERVICE = load_module(
        "cloudsubscribex.strm.service",
        "plugins.v3/cloudsubscribex/strm/service.py")
    assert _DUPLICATES._cleanup_fn is _STRM_DUP_ENGINE.cleanup_sibling_strms, (
        "P5-10 自注册未生效：strm/duplicates 未持有引擎清理本体")
    _STRM_PKG = _load_strm_package()
finally:
    plugin_env._bind_real_path = _ORIG_BIND_REAL_PATH

StrmService = _SERVICE.StrmService
create_generator = _GENERATOR.create_generator
reference_values_from_dict = _GENERATOR.reference_values_from_dict
_SCAN_MODULE = sys.modules["cloudsubscribex.utils.strm_scan"]

BASE_URL = "http://moviepilot-v3:3000"
MOVIE_CLOUD = "/Alist/影视/moviepilot/媒体库/电影"
TV_CLOUD = "/Alist/影视/moviepilot/媒体库/剧集"


class DictHistoryStore:
    """remove_unless 历史计数存储替身（dict 后端，load/save 口径）。"""

    def __init__(self):
        self.data = {}

    def load(self, key, default=None):
        return self.data.get(key, default)

    def save(self, key, value):
        self.data[key] = value


class FakeStateStore:
    """断点续扫状态存取替身（内存 dict，与 test_strm_phase_c 同款）。"""

    def __init__(self):
        self.payload = None

    def load_scan_state(self):
        return self.payload

    def save_scan_state(self, payload):
        self.payload = dict(payload)
        return True

    def clear_scan_state(self):
        self.payload = None
        return True


def _touch(path, content="old"):
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return target


class TreeProvider:
    """按云路径建树的 provider（dict 形态，新驱动口径，复用 dev.22）。"""

    def __init__(self, tree):
        self.tree = dict(tree)

    @staticmethod
    def _norm(path):
        return "/" + str(path or "/").replace("\\", "/").strip("/")

    def resolve_directory(self, path, create=False):
        norm = self._norm(path)
        if norm in self.tree:
            return {"dir_id": f"cid:{norm}", "path": norm,
                    "checked": True, "error": None}
        return {"dir_id": None, "path": norm,
                "checked": False, "error": "not found"}

    def list_directory(self, dir_id):
        path = str(dir_id or "")
        if path.startswith("cid:"):
            path = path[4:]
        path = "/" + path.strip("/")
        return [
            {"id": f"{path}/{name}", "name": name, "is_dir": is_dir, "pickcode": pickcode}
            for name, is_dir, pickcode in self.tree.get(path, [])
        ]


class ScriptedClock:
    """剧本时钟：monotonic() 在指定调用序号上跳变到超大值。

    遍历每次循环顶调一次 monotonic()，第一次调是算 deadline。
    设 jumps={59}：第 1 次算 deadline，第 2..58 次放行（57 个目录），
    第 59 次跳变 → 中断。time()/sleep() 按需提供（断点保存调 time）。
    """

    def __init__(self, jumps=()):
        self.calls = 0
        self.jumps = set(jumps)

    def monotonic(self):
        self.calls += 1
        if self.calls in self.jumps:
            return 100000.0
        return 1000.0

    def time(self):
        return 1700000000.0

    def sleep(self, seconds):
        return None


def _make_service(provider, local_root, state_store, **kwargs):
    kwargs.setdefault("generator", create_generator(BASE_URL))
    kwargs.setdefault("local_root", str(local_root))
    kwargs.setdefault("cloud_root", "/")
    kwargs.setdefault("full_scan_interval_seconds", 0.0)
    kwargs.setdefault("state_store", state_store)
    return StrmService(driver=provider, **kwargs)


def _movie_tree_1009():
    """单对：根 1 个视频 + 101 个子目录，D044 只有 8 个、其余 10 个，
    共 1009 个视频。栈是 LIFO：先弹出 D100..D045（56 个目录、560 视频），
    剩 D044..D000（45 个目录、448 视频）。"""
    tree = {MOVIE_CLOUD: [("根片.mkv", False, "pc-root")]}
    for dir_index in range(101):
        sub = f"D{dir_index:03d}"
        tree[MOVIE_CLOUD].append((sub, True, ""))
        count = 8 if dir_index == 44 else 10
        tree[f"{MOVIE_CLOUD}/{sub}"] = [
            (f"{sub}-{file_index:02d}.mkv", False, f"pc-{sub}-{file_index:02d}")
            for file_index in range(count)
        ]
    return tree


def _expected_local_paths(root, cloud=MOVIE_CLOUD, local_sub="115网盘/电影"):
    """1009 个期望 .strm 的本地路径（与生成器映射一致）。"""
    paths = [root / local_sub / "根片.strm"]
    for dir_index in range(101):
        sub = f"D{dir_index:03d}"
        count = 8 if dir_index == 44 else 10
        for file_index in range(count):
            paths.append(
                root / local_sub / sub / f"{sub}-{file_index:02d}.strm")
    return paths


class ResumeExpectedTests(unittest.TestCase):
    """任务 2：上批 561 + 续扫批 448，本地 1100，续扫轮一个不删。"""

    def test_resumed_run_deletes_nothing_and_expected_is_sum(self):
        provider = TreeProvider(_movie_tree_1009())
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            expected = _expected_local_paths(root)
            self.assertEqual(len(expected), 1009)
            for path in expected:
                _touch(path)
            # 91 个真越界：期望 1009、本地 1100，占比 8.3%<=10%，
            # 旧代码续扫轮会直接删掉这 91 个。
            strays = [
                _touch(root / "个人文件" / "私" / f"越界{i:02d}.strm")
                for i in range(91)
            ]
            pairs = [f"{root / '115网盘' / '电影'}#{MOVIE_CLOUD}"]
            store = FakeStateStore()
            history = DictHistoryStore()

            # 第 1 轮：57 个目录（根 + D100..D045）= 561 视频后中断。
            clock = ScriptedClock(jumps={59})
            with mock.patch.object(_SCAN_MODULE, "time", clock):
                service = _make_service(
                    provider, tmp, store,
                    full_sync_paths=pairs,
                    full_remove_unless=True,
                    full_remove_unless_dir=True,
                    remove_unless_history_store=history)
                first = service.rebuild_full(time_budget_seconds=900)
            self.assertEqual(first.get("interrupted"), 1, f"{first}")
            self.assertEqual(first["files"], 561, f"{first}")
            self.assertIsNotNone(store.payload, "中断后断点应已保存")

            # 第 2 轮（续扫）：剩 45 个目录 = 448 视频，期望集合是两批之和。
            with mock.patch.object(_SCAN_MODULE, "time", ScriptedClock()):
                service = _make_service(
                    provider, tmp, store,
                    full_sync_paths=pairs,
                    full_remove_unless=True,
                    full_remove_unless_dir=True,
                    remove_unless_history_store=history)
                with self.assertLogs(
                    "cloudsubscribex.strm.service", level="WARNING"
                ) as logs:
                    second = service.rebuild_full(time_budget_seconds=0)
            self.assertEqual(second["files"], 448, f"{second}")
            self.assertEqual(
                second.get("expected_count"), 1009,
                f"续扫后期望集合应是两批之和：{second}")
            self.assertNotIn("interrupted", second)
            self.assertEqual(second.get("removed_unless", 0), 0, f"{second}")
            self.assertEqual(
                second.get("remove_unless_skipped"), "resumed",
                f"续扫完成轮应记 skipped=resumed：{second}")
            self.assertTrue(
                any("续扫" in line for line in logs.output),
                f"应记一条明日志说明跳过原因：{logs.output}")
            for stray in strays:
                self.assertTrue(stray.exists(), "续扫轮一个越界也不应删")
            self.assertEqual(len(list(root.rglob("*.strm"))), 1100)
            self.assertIsNone(store.payload, "续扫跑完应清理断点状态")

            # 第 3 轮（从头全量）：覆盖全量，91 个真越界照常删。
            service = _make_service(
                provider, tmp, store,
                full_sync_paths=pairs,
                full_remove_unless=True,
                full_remove_unless_dir=True,
                remove_unless_history_store=history)
            third = service.rebuild_full(time_budget_seconds=0)
            self.assertEqual(third["files"], 1009, f"{third}")
            self.assertEqual(third.get("removed_unless"), 91, f"{third}")
            for stray in strays:
                self.assertFalse(stray.exists())
            self.assertEqual(len(list(root.rglob("*.strm"))), 1009)


class MultiPairCheckpointTests(unittest.TestCase):
    """任务 2：断点按 cloud_root 分键，多对时后一对不覆盖前一对。"""

    def _two_pair_tree(self):
        tree = {}
        for cloud in (MOVIE_CLOUD, TV_CLOUD):
            tree[cloud] = [("根片.mkv", False, "pc-root")]
            for dir_index in range(10):
                sub = f"D{dir_index}"
                tree[cloud].append((sub, True, ""))
                tree[f"{cloud}/{sub}"] = [
                    (f"{sub}-{file_index}.mkv", False, f"pc-{sub}-{file_index}")
                    for file_index in range(10)
                ]
        return tree

    def test_both_pairs_resume_from_own_checkpoint(self):
        provider = TreeProvider(self._two_pair_tree())
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pairs = [
                f"{root / '115网盘' / '电影'}#{MOVIE_CLOUD}",
                f"{root / '115网盘' / '剧集'}#{TV_CLOUD}",
            ]
            store = FakeStateStore()
            history = DictHistoryStore()
            # 第 1 轮：电影对 5 个目录（根+D9..D6=41 视频）后中断，
            # 剧集对 4 个目录（根+D9..D7=31 视频）后中断。
            # 调用：第 1 次电影 deadline，第 2..6 次放行，第 7 次跳变；
            # 第 8 次剧集 deadline，第 9..12 次放行，第 13 次跳变。
            clock = ScriptedClock(jumps={7, 13})
            with mock.patch.object(_SCAN_MODULE, "time", clock):
                service = _make_service(
                    provider, tmp, store,
                    full_sync_paths=pairs,
                    full_remove_unless=True,
                    full_remove_unless_dir=True,
                    remove_unless_history_store=history)
                first = service.rebuild_full(time_budget_seconds=900)
            self.assertEqual(first.get("interrupted"), 1, f"{first}")
            self.assertEqual(first["files"], 72, f"{first}")
            # 第 2 轮（续扫）：两对各从自己的断点续，电影剩 60、剧集剩 70。
            # 旧单槽：电影对断点先被剧集对覆盖；第 2 轮电影对从头扫，
            # 跑完时整槽清空又把剧集对断点清掉，剧集对也从头扫，
            # 总计 202；修完应是 130。
            with mock.patch.object(_SCAN_MODULE, "time", ScriptedClock()):
                service = _make_service(
                    provider, tmp, store,
                    full_sync_paths=pairs,
                    full_remove_unless=True,
                    full_remove_unless_dir=True,
                    remove_unless_history_store=history)
                second = service.rebuild_full(time_budget_seconds=0)
            self.assertEqual(second["files"], 130, f"{second}")
            self.assertEqual(
                second.get("expected_count"), 202,
                f"两对期望之和：{second}")
            self.assertEqual(second.get("removed_unless", 0), 0, f"{second}")
            self.assertEqual(
                second.get("remove_unless_skipped"), "resumed", f"{second}")
            self.assertIsNone(store.payload, "续扫跑完应清理全部断点状态")


if __name__ == "__main__":
    unittest.main()
