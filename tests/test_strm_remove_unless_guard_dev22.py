"""dev.22 修复 C：remove_unless 期望集合过小防线。

真机 2026-12-09 16:42：全量遍历的期望集合只有 406 个，本地却有
12951 个 .strm，待删 12545 个（占比 96.9%）被阈值拦住；但旧逻辑
攒满 3 个数据点且 CV 稳定（<=0.05）后会真删——若遍历一直只找到
406，3 次之后 12545 个 .strm（含好的和 /strm/个人文件/ 错镜像）
会被删光。全量与增量共用 ``utils/strm_export.remove_unless_strms``，
一处修两处生效。

防线（改动最小、最稳的一种）：期望数不到本地数一半时永不删，
即使 3 个数据点都稳定；历史计数按“不稳定”重置为 [本次待删数]，
不留可删授权。边界是严格小于一半：期望恰好一半时仍走旧的
CV 逻辑（与 dev.19 ``test_over_threshold_defers_until_stable``
本地 10 / 期望 5 的语义一致）。

本文件先写测试、后修代码：写完先在旧代码上跑，
``test_live_406_three_stable_runs_delete_nothing`` 必须失败
（第 3 次真删），修完再通过。
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__))))

import plugin_env  # noqa: E402
from plugin_env import (  # noqa: E402
    install_app_mocks,
    load_module,
    register_module,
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
    # utils.strm_export 已在上面加载过（dev.18 加载块），这里只取引用，
    # 不重复加载（重复加载会让 export_tree 与 service 拿到两个模块对象）。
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
rebuild_full_tree = sys.modules["cloudsubscribex.strm.scan"].rebuild_full_tree
RecordingGenerator = _SERVICE._RecordingGenerator

BASE_URL = "http://moviepilot-v3:3000"
CLOUD_ROOT = "/媒体库"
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


def _touch(path, content="old"):
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return target


class TreeProvider:
    """按云路径建树的 provider（dict 形态，新驱动口径）。"""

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
            {"id": f"{path}/{name}", "name": name,
            "is_dir": is_dir, "pickcode": pickcode}
            for name, is_dir, pickcode in self.tree.get(path, [])
        ]


def _make_service(provider, local_root, **kwargs):
    kwargs.setdefault("generator", create_generator(BASE_URL))
    kwargs.setdefault("local_root", str(local_root))
    kwargs.setdefault("cloud_root", CLOUD_ROOT)
    kwargs.setdefault("full_scan_interval_seconds", 0.0)
    return StrmService(driver=provider, **kwargs)


class Live406GuardTests(unittest.TestCase):
    """真机 406/12951 回归：连续 3 次稳定也一个不删。"""

    def test_live_406_three_stable_runs_delete_nothing(self):
        # 本地 12951 个 .strm：406 个在期望集合里，12545 个不在。
        # 旧代码第 3 次调用会真删 12545 个；修完 3 次都一个不删。
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            expected = []
            for index in range(406):
                target = _touch(
                    root / "115网盘" / "电影" / f"片{index:04d}.strm")
                expected.append(str(target.resolve()))
            strays = []
            for index in range(12545):
                strays.append(_touch(
                    root / "越界" / f"旧{index:05d}.strm"))
            self.assertEqual(
                len(list(root.rglob("*.strm"))), 12951)
            store = DictHistoryStore()
            kwargs = dict(history_store=store, history_key="full")
            for round_no in range(1, 4):
                result = _STRM_EXPORT.remove_unless_strms(
                    str(tmp), expected, **kwargs)
                self.assertEqual(
                    result["deleted"], [],
                    f"第 {round_no} 次调用删了文件：{result['deleted'][:3]}")
                self.assertTrue(result["deferred"])
                self.assertEqual(result["local_count"], 12951)
                self.assertEqual(result["expected_count"], 406)
            for stray in strays:
                self.assertTrue(stray.is_file())
            for path in expected:
                self.assertTrue(Path(path).is_file())
            # 历史里不能留下“可删授权”：攒满 3 点后仍不删。
            self.assertNotEqual(store.data.get("full"), [])

    def test_expected_below_half_vetoed_even_with_two_stable_points(self):
        # 本地 100、期望 49：已攒两点 [51, 51]，第 3 次仍不删。
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            expected = []
            for index in range(49):
                expected.append(str(_touch(
                    root / f"片{index:02d}.strm").resolve()))
            for index in range(51):
                _touch(root / f"越界{index:02d}.strm")
            store = DictHistoryStore()
            store.save("k", [51, 51])
            result = _STRM_EXPORT.remove_unless_strms(
                str(tmp), expected, history_store=store, history_key="k")
            self.assertEqual(result["deleted"], [])
            self.assertTrue(result["deferred"])
            self.assertEqual(result["skipped"], "expected_too_small")
            self.assertEqual(len(list(root.rglob("*.strm"))), 100)
            self.assertNotEqual(store.data.get("k"), [])

    def test_expected_exactly_half_still_uses_cv(self):
        # 边界：期望恰好一半（本地 100、期望 50）时不触发防线，
        # 仍走旧的 3 点 CV 逻辑，第 3 次稳定后删——与 dev.19 本地 10 /
        # 期望 5 的用例语义一致，防线只拦“不到一半”。
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            expected = []
            for index in range(50):
                expected.append(str(_touch(
                    root / f"片{index:02d}.strm").resolve()))
            for index in range(50):
                _touch(root / f"越界{index:02d}.strm")
            store = DictHistoryStore()
            kwargs = dict(history_store=store, history_key="k")
            for _ in range(2):
                result = _STRM_EXPORT.remove_unless_strms(
                    str(tmp), expected, **kwargs)
                self.assertEqual(result["deleted"], [])
            result = _STRM_EXPORT.remove_unless_strms(
                str(tmp), expected, **kwargs)
            self.assertEqual(len(result["deleted"]), 50)
            self.assertEqual(len(list(root.rglob("*.strm"))), 50)


class FullScanScaleTests(unittest.TestCase):
    """任务 1：两对目录下上千视频时，期望集合必须接近全量。

    406 之谜的定性：遍历 + 记录逻辑本身在上千视频规模下是全的
    （本测试在旧代码上就应通过）；真机 406 只能来自遍历上游
    （云根解析 / 列目录 / 断点续扫 / 限流静默失败）走到的视频
    本身就少，或视频在 local_path 登记前被静默跳过——那几处
    需要真机 per-pair 日志才能定到行，见修复 C 汇报。
    """

    def _big_tree(self, movie_dirs=60, movie_per_dir=20,
                tv_dirs=40, tv_per_dir=20):
        """电影 1200 + 剧集 800 = 2000 个视频，分散在多级目录里。"""
        tree = {MOVIE_CLOUD: [], TV_CLOUD: []}
        for dir_index in range(movie_dirs):
            sub = f"{MOVIE_CLOUD}/片库{dir_index:02d}"
            tree[MOVIE_CLOUD].append((f"片库{dir_index:02d}", True, ""))
            tree[sub] = [
                (f"片{dir_index:02d}-{file_index:02d}.mkv", False,
                f"pc-m{dir_index:02d}-{file_index:02d}")
                for file_index in range(movie_per_dir)
            ]
        for dir_index in range(tv_dirs):
            sub = f"{TV_CLOUD}/剧{dir_index:02d}"
            tree[TV_CLOUD].append((f"剧{dir_index:02d}", True, ""))
            tree[sub] = [
                (f"剧{dir_index:02d}S01E{file_index:02d}.mkv", False,
                f"pc-t{dir_index:02d}-{file_index:02d}")
                for file_index in range(tv_per_dir)
            ]
        return tree

    def test_expected_set_covers_thousands_of_videos(self):
        provider = TreeProvider(self._big_tree())
        with tempfile.TemporaryDirectory() as tmp:
            movie_local = str(Path(tmp) / "115网盘" / "电影")
            tv_local = str(Path(tmp) / "115网盘" / "剧集")
            total_expected = set()
            for local_root, cloud_root in (
                    (movie_local, MOVIE_CLOUD), (tv_local, TV_CLOUD)):
                # 全部 .strm 预先存在（旧内容）：覆盖“已存在被跳过”的路径，
                # 期望登记发生在跳过之前，必须仍进期望集合。
                if cloud_root == MOVIE_CLOUD:
                    dir_count, per_dir = 60, 20
                else:
                    dir_count, per_dir = 40, 20
                for dir_index in range(dir_count):
                    for file_index in range(per_dir):
                        if cloud_root == MOVIE_CLOUD:
                            name = (f"片库{dir_index:02d}/"
                                    f"片{dir_index:02d}-{file_index:02d}.strm")
                        else:
                            name = (f"剧{dir_index:02d}/"
                                    f"剧{dir_index:02d}S01E{file_index:02d}.strm")
                        _touch(Path(local_root) / name)
                recorder = RecordingGenerator(create_generator(BASE_URL))
                stats = rebuild_full_tree(
                    provider=provider,
                    generator=recorder,
                    local_root=local_root,
                    cloud_root=cloud_root,
                    video_extensions=[".mkv"],
                    reference_values=reference_values_from_dict,
                    interval_seconds=0.0,
                )
                self.assertEqual(stats["errors"], 0)
                self.assertIsNone(stats.get("interrupted"))
                total_expected.update(
                    str(path.resolve()) for path in recorder.expected_paths)
            self.assertEqual(len(total_expected), 2000)

    def test_full_rebuild_at_scale_deletes_only_real_strays(self):
        # 端到端：2000 个视频全在期望里 + 3 个真越界 .strm，
        # 全量 remove_unless 只删 3 个越界的，2000 个全保留——
        # 证明防线不挡正常小比例清理。
        provider = TreeProvider(self._big_tree())
        with tempfile.TemporaryDirectory() as tmp:
            pairs = [
                f"{Path(tmp) / '115网盘' / '电影'}#{MOVIE_CLOUD}",
                f"{Path(tmp) / '115网盘' / '剧集'}#{TV_CLOUD}",
            ]
            root = Path(tmp)
            for dir_index in range(60):
                for file_index in range(20):
                    _touch(root / "115网盘" / "电影" / f"片库{dir_index:02d}" /
                        f"片{dir_index:02d}-{file_index:02d}.strm")
            for dir_index in range(40):
                for file_index in range(20):
                    _touch(root / "115网盘" / "剧集" / f"剧{dir_index:02d}" /
                        f"剧{dir_index:02d}S01E{file_index:02d}.strm")
            strays = [
                _touch(root / "个人文件" / "私" / f"越界{i}.strm")
                for i in range(3)
            ]
            service = _make_service(
                provider, tmp, cloud_root="/",
                full_sync_paths=pairs,
                full_remove_unless=True,
                full_remove_unless_dir=True,
                remove_unless_history_store=DictHistoryStore())
            stats = service.rebuild_full()
            self.assertEqual(stats["files"], 2000)
            self.assertEqual(stats["errors"], 0)
            self.assertEqual(stats.get("removed_unless"), 3)
            for stray in strays:
                self.assertFalse(stray.exists())
            self.assertEqual(
                len(list(root.rglob("*.strm"))), 2000)


if __name__ == "__main__":
    unittest.main()
