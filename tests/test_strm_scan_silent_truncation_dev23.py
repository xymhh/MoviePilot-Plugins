"""dev.23 修复 D：全量遍历静默截断。

17:12 事故里遍历本身也有三处静默截断（帮凶，不是 448 的主因）：
- (a) 缺 id 的目录条目：``visited`` 用空字符串 "" 作键，多个缺 id
  子目录被合并成一个，后面的悄悄跳过；
- (b) 缺 pickcode 的视频：``reference_values`` 为空时只计 skipped、
  不进期望集合、也不报错，看起来像扫干净了；
- (c) ``list_directory`` 失败返回 [] 时，适配器包成 checked=True，
  与空目录无法区分。

本文件先写测试、后修代码：写完先在旧代码上跑，标 (a)/(b)/(c) 的
用例必须失败，修完再通过。
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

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
rebuild_full_tree = sys.modules["cloudsubscribex.strm.scan"].rebuild_full_tree
DirectoryOpsAdapter = sys.modules["cloudsubscribex.strm.scan"].DirectoryOpsAdapter

BASE_URL = "http://moviepilot-v3:3000"
CLOUD_ROOT = "/媒体库"
MOVIE_CLOUD = "/Alist/影视/moviepilot/媒体库/电影"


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


class NoIdTreeProvider:
    """部分子目录缺 id 的 provider（dict 形态，新驱动口径）。

    缺 id 的目录在 ``list_directory`` 里只能按路径解析：空 cid 调
    ``list_directory("")`` 返回 []（真实 115 接口也认不出空 cid）。
    ``unresolvable`` 里的路径按路径解析也失败（模拟目录已删 / 权限丢）。
    """

    def __init__(self, tree, unresolvable=()):
        self.tree = dict(tree)
        self.unresolvable = {"/" + str(p).strip("/") for p in unresolvable}

    @staticmethod
    def _norm(path):
        return "/" + str(path or "/").replace("\\", "/").strip("/")

    def resolve_directory(self, path, create=False):
        norm = self._norm(path)
        if norm in self.unresolvable or norm not in self.tree:
            return {"dir_id": None, "path": norm,
                    "checked": False, "error": "not found"}
        return {"dir_id": f"cid:{norm}", "path": norm,
                "checked": True, "error": None}

    def list_directory(self, dir_id):
        path = str(dir_id or "")
        if path.startswith("cid:"):
            path = path[4:]
        path = "/" + path.strip("/")
        if not path or path == "/":
            # 空 cid：真实接口列不出东西，这里按失败的空列表走。
            return []
        return [
            {"id": item_id, "name": name, "is_dir": is_dir, "pickcode": pickcode}
            for item_id, name, is_dir, pickcode in self.tree.get(path, [])
        ]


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
            {"id": item_id, "name": name, "is_dir": is_dir, "pickcode": pickcode}
            for item_id, name, is_dir, pickcode in self.tree.get(path, [])
        ]


def _make_service(provider, local_root, **kwargs):
    kwargs.setdefault("generator", create_generator(BASE_URL))
    kwargs.setdefault("local_root", str(local_root))
    kwargs.setdefault("cloud_root", CLOUD_ROOT)
    kwargs.setdefault("full_scan_interval_seconds", 0.0)
    return StrmService(driver=provider, **kwargs)


class MissingIdTests(unittest.TestCase):
    """(a) 缺 id 的目录：不用 "" 作 visited 键，要全走完、失败要报错。"""

    def _no_id_tree(self):
        tree = {MOVIE_CLOUD: []}
        for sub in ("A", "B", "C"):
            tree[MOVIE_CLOUD].append(("", sub, True, ""))
            tree[f"{MOVIE_CLOUD}/{sub}"] = [
                (f"pc-{sub}1", f"{sub}1.mkv", False, f"pc-{sub}1"),
                (f"pc-{sub}2", f"{sub}2.mkv", False, f"pc-{sub}2"),
            ]
        return tree

    def test_dirs_missing_id_all_visited(self):
        # 3 个缺 id 子目录 × 2 个视频 = 6 个视频全要走完。
        # 旧代码：visited 里 "" 只占一个坑，第一个缺 id 目录列出来是空、
        # 其余两个直接跳过，files=0。
        provider = NoIdTreeProvider(self._no_id_tree())
        with tempfile.TemporaryDirectory() as tmp:
            stats = rebuild_full_tree(
                provider=provider,
                generator=create_generator(BASE_URL),
                local_root=tmp,
                cloud_root=MOVIE_CLOUD,
                video_extensions=[".mkv"],
                reference_values=reference_values_from_dict,
                interval_seconds=0.0,
            )
            self.assertEqual(stats["files"], 6, f"缺 id 目录没走完：{stats}")
            self.assertEqual(stats["errors"], 0, f"不应有失败：{stats}")
            self.assertEqual(len(list(Path(tmp).rglob("*.strm"))), 6)

    def test_dir_missing_id_and_unresolvable_counts_error(self):
        # 缺 id 且按路径也解析失败的目录：计 errors（loud），
        # 其他缺 id 目录照常走完，不静默丢一整棵子树。
        tree = self._no_id_tree()
        provider = NoIdTreeProvider(tree, unresolvable=[f"{MOVIE_CLOUD}/B"])
        with tempfile.TemporaryDirectory() as tmp:
            stats = rebuild_full_tree(
                provider=provider,
                generator=create_generator(BASE_URL),
                local_root=tmp,
                cloud_root=MOVIE_CLOUD,
                video_extensions=[".mkv"],
                reference_values=reference_values_from_dict,
                interval_seconds=0.0,
            )
            self.assertEqual(stats["files"], 4, f"A/C 应走完：{stats}")
            self.assertGreaterEqual(stats["errors"], 1, f"B 应计错：{stats}")
            self.assertEqual(len(list(Path(tmp).rglob("*.strm"))), 4)


class MissingPickcodeTests(unittest.TestCase):
    """(b) 缺 pickcode 的视频：计 errors（fail-open），不静默跳过。"""

    def _tree(self):
        return {
            MOVIE_CLOUD: [
                ("id-a", "好片A.mkv", False, "pc-a"),
                ("id-b", "好片B.mkv", False, "pc-b"),
                ("id-c", "坏片C.mkv", False, ""),
            ],
        }

    def test_missing_pickcode_counts_error_not_skipped(self):
        # 旧代码：坏片 C 只计 skipped、不进期望、也不报错，遍历看起来干净。
        provider = TreeProvider(self._tree())
        with tempfile.TemporaryDirectory() as tmp:
            stats = rebuild_full_tree(
                provider=provider,
                generator=create_generator(BASE_URL),
                local_root=tmp,
                cloud_root=MOVIE_CLOUD,
                video_extensions=[".mkv"],
                reference_values=reference_values_from_dict,
                interval_seconds=0.0,
            )
            self.assertEqual(stats["files"], 3, f"{stats}")
            self.assertGreaterEqual(stats["errors"], 1, f"缺 pickcode 应计错：{stats}")
            self.assertEqual(stats["skipped"], 0, f"缺 pickcode 不应只算跳过：{stats}")
            self.assertTrue((Path(tmp) / "好片A.strm").is_file())
            self.assertTrue((Path(tmp) / "好片B.strm").is_file())
            self.assertFalse((Path(tmp) / "坏片C.strm").exists())

    def test_missing_pickcode_blocks_remove_unless(self):
        # 服务层：本轮有 errors → has_failures=True → remove_unless 跳过，
        # 越界 .strm 一个不删。旧代码 errors=0，占比 1/11<=10% 直接删。
        provider = TreeProvider({
            MOVIE_CLOUD: [
                (f"id-{i}", f"好片{i:02d}.mkv", False, f"pc-{i}")
                for i in range(10)
            ] + [("id-bad", "坏片.mkv", False, "")],
        })
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for i in range(10):
                _touch(root / "115网盘" / "电影" / f"好片{i:02d}.strm")
            stray = _touch(root / "115网盘" / "电影" / "越界.strm")
            pairs = [f"{root / '115网盘' / '电影'}#{MOVIE_CLOUD}"]
            service = _make_service(
                provider, tmp, cloud_root="/",
                full_sync_paths=pairs,
                full_remove_unless=True,
                full_remove_unless_dir=True,
                remove_unless_history_store=DictHistoryStore())
            stats = service.rebuild_full()
            self.assertGreaterEqual(stats["errors"], 1, f"{stats}")
            self.assertEqual(stats.get("removed_unless", 0), 0, f"{stats}")
            self.assertTrue(stray.exists(), "有失败时越界 .strm 不应被删")


class AdapterCheckedTests(unittest.TestCase):
    """(c) 适配器：provider 失败不得包成 checked=True。"""

    def test_raising_provider_is_not_checked(self):
        class RaisingProvider:
            def resolve_directory(self, path, create=False):
                return {"dir_id": "cid:/x", "path": path}

            def list_directory(self, dir_id):
                raise RuntimeError("115 接口 500")

        listing = DirectoryOpsAdapter(RaisingProvider()).list_directory("cid:/x")
        self.assertFalse(listing.checked)
        self.assertEqual(listing.files, ())

    def test_none_result_is_not_checked(self):
        # provider 返回 None（旧驱动失败时的一种形态）：不是空目录。
        class NoneProvider:
            def resolve_directory(self, path, create=False):
                return {"dir_id": "cid:/x", "path": path}

            def list_directory(self, dir_id):
                return None

        listing = DirectoryOpsAdapter(NoneProvider()).list_directory("cid:/x")
        self.assertFalse(listing.checked, "返回 None 时不得按空目录处理")

    def test_empty_list_is_checked_empty_dir(self):
        # 真空目录仍是 checked=True：空列表本身不是失败信号。
        class EmptyProvider:
            def resolve_directory(self, path, create=False):
                return {"dir_id": "cid:/x", "path": path}

            def list_directory(self, dir_id):
                return []

        listing = DirectoryOpsAdapter(EmptyProvider()).list_directory("cid:/x")
        self.assertTrue(listing.checked)
        self.assertEqual(listing.files, ())

    def test_listing_failure_counts_error_in_scan(self):
        # 端到端：列目录失败 → 上层 errors+1（checked=False 这条线要通）。
        class FailingProvider:
            def resolve_directory(self, path, create=False):
                return {"dir_id": "cid:/x", "path": path}

            def list_directory(self, dir_id):
                raise RuntimeError("115 接口 500")

        with tempfile.TemporaryDirectory() as tmp:
            stats = rebuild_full_tree(
                provider=FailingProvider(),
                generator=create_generator(BASE_URL),
                local_root=tmp,
                cloud_root="/x",
                video_extensions=[".mkv"],
                reference_values=reference_values_from_dict,
                interval_seconds=0.0,
            )
            self.assertGreaterEqual(stats["errors"], 1, f"{stats}")
            self.assertEqual(stats["files"], 0, f"{stats}")


if __name__ == "__main__":
    unittest.main()
