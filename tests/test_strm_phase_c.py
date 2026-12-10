"""阶段 C（strm）单测：单文件生成 / 模板变量适配 / 兄弟清理 /
全量断点续扫 / 增量补缺失与孤儿清理及 30% 放弃 / verify /
分享 STRM / 旧 STRM 迁移。

用仓库 tests/ 的 mock 环境 + unittest 跑（pytest 跑不起来）。
不发任何真实网络请求：115 客户端一律用替身（FakeProvider /
FakeExporter / FakeShareService），目录树导出用注入的假导出器，
不调真实 p115client。
"""

from __future__ import annotations

import inspect
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__))))

import plugin_env  # noqa: E402
from plugin_env import (  # noqa: E402
    install_app_mocks,
    load_module,
    register_package,
)

# install_app_mocks 先跑（它依赖 plugin_env 把包路径绑到 plugins.v3）；
# 之后把 _bind_real_path 置空，再把 v3 包路径显式注册上去，否则
# _ensure_parents 会把 subscribe.engine 等包的 __path__ 绑回 v2。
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

    # 全量进程里先跑的旧测试可能把 library.naming 留成桩模块
    # （AutoMockModule）或 v2 模块；v3 strm_duplicates 加载时
    # `from ...library.naming import _TMDB_TAG_RE` 会直接取桩上的 MagicMock，
    # 分组键算不出、兄弟清理静默跳过。这里先把非 v3 的 naming 驱逐，
    # 让真实 v3 模块加载（已绑定的旧引用不受影响）。
    _naming = sys.modules.get("cloudsubscribex.library.naming")
    if _naming is not None and "plugins.v3" not in str(
            getattr(_naming, "__file__", "")):
        sys.modules.pop("cloudsubscribex.library.naming", None)

    _UTILS_STRM = load_module(
        "cloudsubscribex.utils.strm", "plugins.v3/cloudsubscribex/utils/strm.py")
    _UTILS_SCAN = load_module(
        "cloudsubscribex.utils.strm_scan", "plugins.v3/cloudsubscribex/utils/strm_scan.py")
    _UTILS_EXPORT = load_module(
        "cloudsubscribex.utils.strm_export", "plugins.v3/cloudsubscribex/utils/strm_export.py")
    load_module(
        "cloudsubscribex.utils.strm_deletion_suppression",
        "plugins.v3/cloudsubscribex/utils/strm_deletion_suppression.py")
    load_module(
        "cloudsubscribex.utils.legacy_strm",
        "plugins.v3/cloudsubscribex/utils/legacy_strm.py")
    # 阶段 C 集成：P115StrmExport 已从 strm/export_tree.py 物理搬入
    # strm/export_tree.py（旧文件已删），导出器由 export_tree 自带，不再
    # 单独加载旧模块；这里断言新位置有该类（create_exporter 用它）。
    # 阶段 D：strm_duplicates 已随订阅引擎搬入 subscribe/engine
    #（旧 subscribe/engine/strm_duplicates.py 已删）。
    # P5-10：引擎模块改在 _DUPLICATES 之后加载——它在模块末尾 import 即
    # 注册清理本体，注册须落在下面 load_module 的同一份 duplicates 模块
    # 对象上（先加载会触发隐式真加载、再 load_module 又造出第二份对象，
    # 注册就丢了）；test_sibling_cleanup_and_suppression 端到端断言旧兄弟
    # 真被清掉，即自注册已生效，不再显式注入。
    _GENERATOR = load_module(
        "cloudsubscribex.strm.generator",
        "plugins.v3/cloudsubscribex/strm/generator.py")
    _SCAN = load_module(
        "cloudsubscribex.strm.scan", "plugins.v3/cloudsubscribex/strm/scan.py")
    _EXPORT_TREE = load_module(
        "cloudsubscribex.strm.export_tree",
        "plugins.v3/cloudsubscribex/strm/export_tree.py")
    _DUPLICATES = load_module(
        "cloudsubscribex.strm.duplicates",
        "plugins.v3/cloudsubscribex/strm/duplicates.py")
    _STRM_DUP_ENGINE = load_module(
        "cloudsubscribex.subscribe.engine.strm_duplicates",
        "plugins.v3/cloudsubscribex/subscribe/engine/strm_duplicates.py")
    _SERVICE = load_module(
        "cloudsubscribex.strm.service",
        "plugins.v3/cloudsubscribex/strm/service.py")
    # P5-10：引擎模块在模块末尾 import 即注册清理本体（已落在上面同一份
    # _DUPLICATES 上）；test_sibling_cleanup_and_suppression 端到端断言
    # 旧兄弟真被清掉，即自注册已生效。
    assert _DUPLICATES._cleanup_fn is _STRM_DUP_ENGINE.cleanup_sibling_strms, (
        "P5-10 自注册未生效：strm/duplicates 未持有引擎清理本体")
    _STRM_PKG = _load_strm_package()
finally:
    plugin_env._bind_real_path = _ORIG_BIND_REAL_PATH

StrmService = _SERVICE.StrmService
StrmGenerator = _GENERATOR.StrmGenerator
create_generator = _GENERATOR.create_generator
reference_values_from_dict = _GENERATOR.reference_values_from_dict

BASE_URL = "http://172.17.0.1:9527"
CLOUD_ROOT = "/媒体库"


class FakeProvider:
    """新驱动 provider 替身：dict 形态的 resolve/list/find/recursive。"""

    def __init__(self, tree=None, list_delay: float = 0.0):
        # tree: {dir_path: ([subdir names], [(file name, pickcode)])}
        self.tree = tree or {}
        self.dir_ids = {}
        self.listings = {}
        self.list_delay = list_delay
        self.calls = []
        cid = 1
        for path in sorted(self.tree):
            self.dir_ids[path] = cid
            cid += 1

    def resolve_directory(self, path, create=False):
        self.calls.append(("resolve", path))
        path = "/" + str(path or "/").strip("/")
        dir_id = self.dir_ids.get(path)
        if dir_id is None:
            return {"dir_id": None, "path": path, "created": False,
                    "error": f"目录不存在：{path}"}
        return {"dir_id": dir_id, "path": path, "created": False, "error": None}

    def list_directory(self, dir_id):
        self.calls.append(("list", dir_id))
        if self.list_delay:
            time.sleep(self.list_delay)
        path = next((p for p, c in self.dir_ids.items() if c == int(dir_id)), None)
        if path is None:
            return []
        subdirs, files = self.tree.get(path, ([], []))
        items = []
        for name in subdirs:
            child = f"{path.rstrip('/')}/{name}" if path != "/" else f"/{name}"
            items.append({
                "id": self.dir_ids.get(child), "name": name,
                "is_dir": True, "size": 0, "pickcode": "",
            })
        for name, pickcode in files:
            items.append({
                "id": hash((path, name)) % 10 ** 9, "name": name,
                "is_dir": False, "size": 1024,
                "pickcode": pickcode,
                "path": f"{path.rstrip('/')}/{name}",
            })
        return items

    def find_file(self, path, name):
        self.calls.append(("find", path, name))
        _subdirs, files = self.tree.get(path, ([], []))
        for file_name, pickcode in files:
            if file_name == name:
                return {"id": 1, "name": file_name, "is_dir": False,
                        "size": 1024, "pickcode": pickcode,
                        "path": f"{path.rstrip('/')}/{name}"}
        return None

    def list_files_recursive(self, path, max_depth=8):
        self.calls.append(("recursive", path))
        result = []
        stack = [(path, 0)]
        seen = set()
        while stack:
            current, depth = stack.pop()
            if current in seen or depth > max_depth:
                continue
            seen.add(current)
            subdirs, files = self.tree.get(current, ([], []))
            for name in subdirs:
                stack.append((f"{current.rstrip('/')}/{name}", depth + 1))
            for name, pickcode in files:
                result.append({
                    "id": 1, "name": name, "is_dir": False, "size": 1024,
                    "pickcode": pickcode,
                    "path": f"{current.rstrip('/')}/{name}",
                })
        return result


class FakeExporter:
    """导出目录树替身：返回预设的相对路径列表。"""

    def __init__(self, paths):
        self.paths = list(paths)
        self.calls = []

    def export_directory_tree(self, directory_id, *, timeout_seconds=600.0):
        self.calls.append((directory_id, timeout_seconds))
        return list(self.paths)


class FakeStateStore:
    """断点续扫状态存取替身（内存 dict）。"""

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


class FakeShareService:
    """115 分享服务替身。"""

    def __init__(self, files=None):
        self.files = files if files is not None else [
            {"id": "111", "name": "分享片.mkv", "relative_path": "分享片.mkv"},
            {"id": "112", "name": "说明.txt", "relative_path": "说明.txt"},
        ]

    def resolve_share_download_link(self, *args, **kwargs):
        return "http://example.invalid/download"

    def extract_share_info(self, share_url):
        return {"share_code": "abc123", "receive_code": "9999"}

    def list_share_files(self, share_url, max_depth=10):
        return list(self.files)


class FakeMediaRefresh:
    """媒体服务器刷新替身：只记调用。"""

    def __init__(self):
        self.calls = []

    def refresh_media_servers(self, paths, update_type):
        self.calls.append((list(paths), update_type))
        return {"refreshed": len(paths)}


def _make_service(provider, local_root, **kwargs):
    generator = create_generator(BASE_URL)
    kwargs.setdefault("generator", generator)
    kwargs.setdefault("local_root", str(local_root))
    kwargs.setdefault("cloud_root", CLOUD_ROOT)
    kwargs.setdefault("full_scan_interval_seconds", 0.0)
    return StrmService(driver=provider, **kwargs)


def _redirect_content(name, pickcode):
    return (
        f"{BASE_URL}/api/v1/plugin/CloudSubscribeX/redirect"
        f"?pickcode={pickcode}&file_name={name}"
    )


class StrmGeneratorTests(unittest.TestCase):
    def test_redirect_template_content(self):
        generator = create_generator(BASE_URL)
        content = generator.render(
            file_name="片名.mkv", file_path="/媒体库/电影/片名.mkv",
            template_values={"pickcode": "pc001"},
        )
        self.assertEqual(
            content,
            f"{BASE_URL}/api/v1/plugin/CloudSubscribeX/redirect"
            "?pickcode=pc001&file_name=%E7%89%87%E5%90%8D.mkv",
        )

    def test_reference_values_from_dict(self):
        self.assertEqual(
            reference_values_from_dict({"pickcode": "pc1"}), {"pickcode": "pc1"})
        # 115 原始响应形态：pickcode 也可能叫 pc。
        self.assertEqual(
            reference_values_from_dict({"pc": "pc2"}), {"pickcode": "pc2"})
        # 旧 CloudFile 形态：playback_values 映射。
        self.assertEqual(
            reference_values_from_dict({"playback_values": {"pickcode": "pc3"}}),
            {"pickcode": "pc3"})
        self.assertEqual(reference_values_from_dict({}), {})
        self.assertEqual(reference_values_from_dict(None), {})
        self.assertEqual(reference_values_from_dict({"name": "a.mkv"}), {})

    def test_package_exports(self):
        self.assertIs(_STRM_PKG.StrmService, StrmService)
        self.assertIs(_STRM_PKG.StrmGenerator, StrmGenerator)


class GenerateStrmTests(unittest.TestCase):
    def test_single_file_generate(self):
        provider = FakeProvider({CLOUD_ROOT: ([], [("片名.mkv", "pc001")])})
        with tempfile.TemporaryDirectory() as tmp:
            service = _make_service(provider, tmp)
            result = service.generate_strm(CLOUD_ROOT, "片名.mkv")
            self.assertIsNotNone(result)
            self.assertTrue(result.is_file())
            self.assertEqual(result.name, "片名.strm")
            self.assertEqual(result.read_text(encoding="utf-8"),
                             _redirect_content("%E7%89%87%E5%90%8D.mkv", "pc001"))

    def test_generate_with_given_target_file_dict(self):
        provider = FakeProvider({CLOUD_ROOT: ([], [])})
        with tempfile.TemporaryDirectory() as tmp:
            service = _make_service(provider, tmp)
            result = service.generate_strm(
                CLOUD_ROOT, "片名.mkv",
                target_file={"id": 7, "name": "片名.mkv", "pickcode": "pc777"},
                lookup_target=False,
            )
            self.assertIsNotNone(result)
            self.assertIn("pickcode=pc777", result.read_text(encoding="utf-8"))
            # 给了 target_file 且 lookup_target=False 时不查网盘。
            self.assertEqual(provider.calls, [])

    def test_generate_missing_target_returns_none(self):
        provider = FakeProvider({CLOUD_ROOT: ([], [])})
        with tempfile.TemporaryDirectory() as tmp:
            service = _make_service(provider, tmp)
            self.assertIsNone(service.generate_strm(CLOUD_ROOT, "不存在.mkv"))
            self.assertEqual(list(Path(tmp).rglob("*.strm")), [])

    def test_generate_refreshes_when_pickcode_missing(self):
        # target_file 缺 pickcode（move 接口返回的 matched 文件常见形态），
        # 按最终文件名重查一次后拿到完整变量，应生成成功。
        provider = FakeProvider({CLOUD_ROOT: ([], [("片名.mkv", "pc001")])})
        with tempfile.TemporaryDirectory() as tmp:
            service = _make_service(provider, tmp)
            result = service.generate_strm(
                CLOUD_ROOT, "片名.mkv",
                target_file={"id": 7, "name": "片名.mkv"},
                lookup_target=False,
            )
            self.assertIsNotNone(result)
            self.assertIn("pickcode=pc001", result.read_text(encoding="utf-8"))

    def test_generate_unrefreshable_pickcode_returns_none(self):
        provider = FakeProvider({CLOUD_ROOT: ([], [])})
        with tempfile.TemporaryDirectory() as tmp:
            service = _make_service(provider, tmp)
            result = service.generate_strm(
                CLOUD_ROOT, "片名.mkv",
                target_file={"id": 7, "name": "片名.mkv"},
                lookup_target=False,
            )
            self.assertIsNone(result)

    def test_generate_disabled_returns_none(self):
        provider = FakeProvider({CLOUD_ROOT: ([], [("片名.mkv", "pc001")])})
        with tempfile.TemporaryDirectory() as tmp:
            service = _make_service(provider, tmp, enabled=False)
            self.assertIsNone(service.generate_strm(CLOUD_ROOT, "片名.mkv"))
            self.assertEqual(list(Path(tmp).rglob("*.strm")), [])

    def test_generate_no_local_root_returns_none(self):
        provider = FakeProvider({CLOUD_ROOT: ([], [("片名.mkv", "pc001")])})
        service = _make_service(provider, "", generator=create_generator(BASE_URL))
        self.assertIsNone(service.generate_strm(CLOUD_ROOT, "片名.mkv"))

    def test_sibling_cleanup_and_suppression(self):
        # 同集旧兄弟：一次带 {tmdb-} 一次不带，各写一份 .strm；
        # 新生成后旧兄弟被清掉，并经 on_strm_deleted 登记屏蔽。
        tree = {CLOUD_ROOT: ([], [("Show S01E01 {tmdb-326247}.mkv", "pc-new")])}
        provider = FakeProvider(tree)
        deleted = []
        with tempfile.TemporaryDirectory() as tmp:
            old = Path(tmp) / "Show S01E01.strm"
            old.write_text(_redirect_content("Show%20S01E01.mkv", "pc-old"),
                           encoding="utf-8")
            old_nfo = Path(tmp) / "Show S01E01.nfo"
            old_nfo.write_text("<nfo/>", encoding="utf-8")
            service = _make_service(provider, tmp, on_strm_deleted=deleted.append)
            result = service.generate_strm(
                CLOUD_ROOT, "Show S01E01 {tmdb-326247}.mkv")
            self.assertIsNotNone(result)
            self.assertFalse(old.exists(), "同集旧兄弟 .strm 应被清理")
            self.assertFalse(old_nfo.exists(), "同主干 .nfo 应一并清理")
            self.assertEqual(deleted, [old])


class RebuildFullTests(unittest.TestCase):
    def test_full_creates_missing_only(self):
        tree = {
            CLOUD_ROOT: (["电影", "剧集"], []),
            f"{CLOUD_ROOT}/电影": ([], [("A.mkv", "pc-a"), ("B.mp4", "pc-b")]),
            f"{CLOUD_ROOT}/剧集": ([], [("S01E01.mkv", "pc-e1")]),
        }
        provider = FakeProvider(tree)
        with tempfile.TemporaryDirectory() as tmp:
            existing = Path(tmp) / "电影" / "A.strm"
            existing.parent.mkdir(parents=True)
            existing.write_text("old", encoding="utf-8")
            service = _make_service(provider, tmp)
            stats = service.rebuild_full(overwrite=False, overwrite_mode="skip")
            self.assertEqual(stats["files"], 3)
            self.assertEqual(stats["created"], 2)
            self.assertEqual(stats["skipped"], 1)
            self.assertEqual(stats["errors"], 0)
            self.assertTrue((Path(tmp) / "电影" / "B.strm").is_file())
            self.assertTrue((Path(tmp) / "剧集" / "S01E01.strm").is_file())
            # 已存在的不同内容不被覆盖。
            self.assertEqual(existing.read_text(encoding="utf-8"), "old")

    def test_full_overwrite_updates(self):
        tree = {CLOUD_ROOT: ([], [("A.mkv", "pc-a")])}
        provider = FakeProvider(tree)
        with tempfile.TemporaryDirectory() as tmp:
            existing = Path(tmp) / "A.strm"
            existing.write_text("old", encoding="utf-8")
            service = _make_service(provider, tmp)
            stats = service.rebuild_full(overwrite=True)
            self.assertEqual(stats["updated"], 1)
            self.assertIn("pickcode=pc-a", existing.read_text(encoding="utf-8"))

    def test_full_resume_from_breakpoint(self):
        # 6 个子目录、每目录 1 个视频；列目录各耗时 0.05s，预算 0.12s
        # 必在中途断点；续扫后全部补齐，状态被清理。
        tree = {CLOUD_ROOT: ([f"D{i}" for i in range(6)], [])}
        for i in range(6):
            tree[f"{CLOUD_ROOT}/D{i}"] = ([], [(f"F{i}.mkv", f"pc-{i}")])
        provider = FakeProvider(tree, list_delay=0.05)
        store = FakeStateStore()
        generator = create_generator(BASE_URL)
        with tempfile.TemporaryDirectory() as tmp:
            first = _SCAN.rebuild_full_tree(
                provider, generator, tmp, CLOUD_ROOT,
                (".mkv", ".mp4", ".avi", ".iso"), reference_values_from_dict,
                interval_seconds=0.0, time_budget_seconds=0.12, state_store=store,
            )
            self.assertEqual(first.get("interrupted"), 1)
            self.assertGreater(first.get("pending_directories", 0), 0)
            self.assertIsNotNone(store.payload)
            second = _SCAN.rebuild_full_tree(
                provider, generator, tmp, CLOUD_ROOT,
                (".mkv", ".mp4", ".avi", ".iso"), reference_values_from_dict,
                interval_seconds=0.0, time_budget_seconds=0.0, state_store=store,
            )
            self.assertNotIn("interrupted", second)
            self.assertIsNone(store.payload, "全量跑完应清理断点状态")
            self.assertEqual(len(list(Path(tmp).rglob("*.strm"))), 6)

    def test_full_disabled_returns_zeros(self):
        provider = FakeProvider({CLOUD_ROOT: ([], [("A.mkv", "pc-a")])})
        with tempfile.TemporaryDirectory() as tmp:
            service = _make_service(provider, tmp, enabled=False)
            stats = service.rebuild_full()
            self.assertEqual(
                stats, {"directories": 0, "files": 0, "created": 0,
                        "updated": 0, "skipped": 0, "errors": 0})


class RebuildIncrementalTests(unittest.TestCase):
    def _tree(self):
        return {
            CLOUD_ROOT: (["电影", "剧集"], []),
            f"{CLOUD_ROOT}/电影": ([], [("A.mkv", "pc-a")]),
            f"{CLOUD_ROOT}/剧集": ([], [("S01E01.mkv", "pc-e1")]),
        }

    def test_incremental_fills_missing_and_sweeps_orphan(self):
        provider = FakeProvider(self._tree())
        exporter = FakeExporter(["/电影/A.mkv", "/剧集/S01E01.mkv"])
        deleted = []
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "电影").mkdir(parents=True)
            (Path(tmp) / "电影" / "A.strm").write_text(
                _redirect_content("A.mkv", "pc-a"), encoding="utf-8")
            orphan = Path(tmp) / "电影" / "旧片.strm"
            orphan.write_text(_redirect_content("old.mkv", "pc-old"), encoding="utf-8")
            service = _make_service(
                provider, tmp, exporter=exporter, on_strm_deleted=deleted.append)
            stats = service.rebuild_incremental(timeout_seconds=60.0)
            self.assertEqual(stats["files"], 2)
            self.assertEqual(stats["created"], 1)
            self.assertEqual(stats["skipped"], 1)
            self.assertEqual(stats["orphans"], 1)
            self.assertEqual(stats["exported"], 2)
            self.assertFalse(orphan.exists(), "孤儿 STRM 应被清理")
            self.assertEqual(deleted, [orphan])
            self.assertTrue((Path(tmp) / "剧集" / "S01E01.strm").is_file())

    def test_incremental_orphan_guard_abandons_whole_round(self):
        # 25 份本地 .strm、导出树只有 2 个视频：待删 24/25 超 30% 且样本 ≥20，
        # 整轮放弃删除（orphans=0），但缺失仍补齐。
        provider = FakeProvider(self._tree())
        exporter = FakeExporter(["/电影/A.mkv", "/剧集/S01E01.mkv"])
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "电影").mkdir(parents=True)
            (Path(tmp) / "电影" / "A.strm").write_text(
                _redirect_content("A.mkv", "pc-a"), encoding="utf-8")
            for i in range(24):
                (Path(tmp) / "电影" / f"旧片{i:02d}.strm").write_text(
                    _redirect_content(f"old{i}.mkv", f"pc-old{i}"), encoding="utf-8")
            service = _make_service(provider, tmp, exporter=exporter)
            stats = service.rebuild_incremental(timeout_seconds=60.0)
            self.assertEqual(stats["orphans"], 0)
            self.assertEqual(stats["created"], 1)
            self.assertEqual(len(list(Path(tmp).rglob("*.strm"))), 26)

    def test_incremental_fallback_without_exporter(self):
        # 无导出器、无 client：降级为逐目录遍历，fallback_to_scan=1。
        provider = FakeProvider(self._tree())
        with tempfile.TemporaryDirectory() as tmp:
            service = _make_service(provider, tmp)
            stats = service.rebuild_incremental(timeout_seconds=60.0)
            self.assertEqual(stats.get("fallback_to_scan"), 1)
            self.assertEqual(stats["created"], 2)
            self.assertTrue((Path(tmp) / "电影" / "A.strm").is_file())

    def test_create_exporter_needs_client(self):
        self.assertIsNone(_EXPORT_TREE.create_exporter(client=None))
        fake_client = object()
        exporter = _EXPORT_TREE.create_exporter(client=fake_client)
        self.assertIsNotNone(exporter)
        self.assertTrue(hasattr(exporter, "export_directory_tree"))
        self.assertIs(exporter.manager.client, fake_client)
        # 阶段 C 集成：P115StrmExport 已搬入 strm/export_tree.py，旧
        # strm/export_tree.py 已删；导出器就是搬入后的类。
        self.assertIsInstance(exporter, _EXPORT_TREE.P115StrmExport)


class VerifyTests(unittest.TestCase):
    def _tree(self):
        return {
            CLOUD_ROOT: (["电影"], []),
            f"{CLOUD_ROOT}/电影": ([], [("A.mkv", "pc-a"), ("B.mkv", "pc-b")]),
        }

    def test_verify_reports_missing_orphans_invalid(self):
        provider = FakeProvider(self._tree())
        exporter = FakeExporter(["/电影/A.mkv", "/电影/B.mkv"])
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "电影").mkdir(parents=True)
            (Path(tmp) / "电影" / "A.strm").write_text(
                _redirect_content("A.mkv", "pc-a"), encoding="utf-8")
            (Path(tmp) / "电影" / "B.strm").write_text(
                "not a url", encoding="utf-8")  # 存在但内容无效
            orphan = Path(tmp) / "电影" / "旧片.strm"
            orphan.write_text(_redirect_content("old.mkv", "pc-old"), encoding="utf-8")
            service = _make_service(provider, tmp, exporter=exporter)
            stats = service.verify()
            self.assertEqual(stats["files"], 2)
            self.assertEqual(stats["missing"], 0)
            self.assertEqual(stats["orphans"], 1)
            self.assertEqual(stats["invalid"], 1)
            self.assertEqual(stats["errors"], 0)
            self.assertTrue(orphan.exists(), "verify 只校验不写，不删文件")

    def test_verify_missing_and_guard_blocked(self):
        provider = FakeProvider(self._tree())
        exporter = FakeExporter(["/电影/A.mkv", "/电影/B.mkv"])
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "电影").mkdir(parents=True)
            for i in range(25):
                (Path(tmp) / "电影" / f"旧片{i:02d}.strm").write_text(
                    _redirect_content(f"old{i}.mkv", f"pc-old{i}"), encoding="utf-8")
            service = _make_service(provider, tmp, exporter=exporter)
            stats = service.verify()
            self.assertEqual(stats["missing"], 2)
            self.assertEqual(stats["orphans"], 25)
            self.assertEqual(stats["guard_blocked"], 1)

    def test_verify_recursive_fallback_without_exporter(self):
        provider = FakeProvider(self._tree())
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "电影").mkdir(parents=True)
            (Path(tmp) / "电影" / "A.strm").write_text(
                _redirect_content("A.mkv", "pc-a"), encoding="utf-8")
            service = _make_service(provider, tmp)
            stats = service.verify()
            self.assertEqual(stats["files"], 2)
            self.assertEqual(stats["missing"], 1)
            self.assertEqual(stats["orphans"], 0)


class ShareStrmTests(unittest.TestCase):
    def test_generate_share_strm(self):
        share = FakeShareService()
        refresh = FakeMediaRefresh()
        with tempfile.TemporaryDirectory() as tmp:
            service = _make_service(
                FakeProvider({}), tmp, share_service=share, media_refresh=refresh)
            result = service.generate_share_strm(
                "https://115.com/s/abc123?password=9999", save_path=tmp)
            self.assertEqual(result["created"], 1)
            self.assertEqual(result["skipped"], 1, "非视频文件应跳过")
            target = Path(tmp) / "分享片.strm"
            self.assertTrue(target.is_file())
            content = target.read_text(encoding="utf-8")
            self.assertIn("share_code=abc123", content)
            self.assertIn("receive_code=9999", content)
            self.assertIn("id=111", content)
            self.assertEqual(refresh.calls[0][1], "Created")

    def test_generate_share_strm_no_service_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            service = _make_service(FakeProvider({}), tmp)
            with self.assertRaises(RuntimeError):
                service.generate_share_strm("https://115.com/s/abc123")

    def test_clean_share_strm(self):
        share = FakeShareService()
        refresh = FakeMediaRefresh()
        deleted = []
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "分享片.strm"
            target.write_text("x", encoding="utf-8")
            service = _make_service(
                FakeProvider({}), tmp, share_service=share,
                media_refresh=refresh, on_strm_deleted=deleted.append)
            result = service.clean_share_strm(
                "https://115.com/s/abc123?password=9999", save_path=tmp)
            self.assertEqual(result["removed"], 1)
            self.assertFalse(target.exists())
            self.assertEqual(deleted, [target])
            self.assertEqual(refresh.calls[0][1], "Deleted")


class MigrateLegacyTests(unittest.TestCase):
    def test_migrate_legacy_strm(self):
        refresh = FakeMediaRefresh()
        with tempfile.TemporaryDirectory() as tmp:
            legacy = Path(tmp) / "旧片.strm"
            legacy.write_text(
                "http://host/P115StrmHelper/redirect_url?pickcode=pc1",
                encoding="utf-8")
            current = Path(tmp) / "新片.strm"
            current.write_text(
                f"{BASE_URL}/api/v1/plugin/CloudSubscribeX/redirect?pickcode=pc2",
                encoding="utf-8")
            service = _make_service(FakeProvider({}), tmp, media_refresh=refresh)
            result = service.migrate_legacy_strm(root=tmp)
            self.assertEqual(result["scanned"], 2)
            self.assertEqual(result["migrated"], 1)
            self.assertEqual(result["skipped"], 1)
            self.assertIn("CloudSubscribeX/redirect",
                          legacy.read_text(encoding="utf-8"))
            self.assertEqual(refresh.calls[0][1], "Modified")

    def test_migrate_legacy_dry_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            legacy = Path(tmp) / "旧片.strm"
            original = "http://host/P115StrmHelper/redirect_url?pickcode=pc1"
            legacy.write_text(original, encoding="utf-8")
            service = _make_service(FakeProvider({}), tmp)
            result = service.migrate_legacy_strm(root=tmp, dry_run=True)
            self.assertEqual(result["migrated"], 1)
            self.assertTrue(result["dry_run"])
            self.assertEqual(legacy.read_text(encoding="utf-8"), original)


class ServiceShapeTests(unittest.TestCase):
    def test_plain_class_no_classmethod(self):
        for name, member in inspect.getmembers(StrmService):
            if name.startswith("_") and name not in ("__init__",):
                continue
            if isinstance(inspect.getattr_static(StrmService, name, None),
                          (classmethod, staticmethod)):
                self.fail(f"StrmService.{name} 不应是类方法/静态方法")
        service = _make_service(FakeProvider({}), "/tmp")
        for name in ("generate_strm", "rebuild_full", "rebuild_incremental",
                     "verify", "generate_share_strm", "clean_share_strm",
                     "migrate_legacy_strm"):
            self.assertTrue(callable(getattr(service, name)), name)
        # 待终态队列留在 SyncHandler：strm 不提供 generate_or_queue。
        self.assertFalse(hasattr(service, "generate_or_queue_strm"))
        self.assertFalse(hasattr(service, "generate_or_queue_strm_batch"))


if __name__ == "__main__":
    unittest.main()
