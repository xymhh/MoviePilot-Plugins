"""dev.19：115STRM 式 STRM 同步范围——全量/增量目录对 + 黑名单 +
remove_unless 清理（阈值 + 3 点 CV 稳定性）。

照抄 115STRM（``~/workspace/ddsrem-plugins/plugins.v3/p115strmhelper``）：
- 目录对 ``本地目录#网盘目录`` 每行一对（行尾 ``#0`` 停用），全量
  ``full_sync_strm_paths`` 与增量 ``increment_sync_strm_paths`` 各一组；
  只生成目录对里的内容，目录对之外的绝不生成。
- 黑名单 ``strm_generate_blacklist``：文件名不区分大小写子串匹配，
  只拦新生成，已有的 .strm 不因此删除（期望登记在黑名单检查之前）。
- remove_unless 清理：本地 .strm − 期望集合；占比
  ``|本地数−期望数|/本地数`` 超阈值（默认 10%）时不删，攒满 3 个数据点
  且 CV 稳定（默认 5%）才删；本轮有失败/本地或期望为空时跳过。
  全量按本地总根扫（期望取各对并集），增量按每对扫。

harness 复用 dev.18 的加载块（真实插件本体 + StrmService 加载块），
另加载 ``strm/sync_paths``（目录对解析/黑名单）与
``utils/strm_export.remove_unless_strms`` / ``is_stable_cv``。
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

from cloudsubscribex.bootstrap.settings import PluginSettings  # noqa: E402
from cloudsubscribex.core.config import UIConfig  # noqa: E402

# --- StrmService：复用 test_strm_phase_c 的加载块 ---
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

# init_mixin 里 `from ...utils import StrmGenerator` 必须拿到真实类
#（utils 包是占位包时默认给 MagicMock），这里显式钉死。
_UTILS_PKG = sys.modules["cloudsubscribex.utils"]
_UTILS_PKG.StrmGenerator = _UTILS_STRM.StrmGenerator
_UTILS_PKG.StrmTemplateError = _UTILS_STRM.StrmTemplateError

# --- init_mixin：直接加载模块，媒体服务器/刮削器用桩 ---
_INIT_MIXIN = load_module(
    "cloudsubscribex.subscribe.engine.init_mixin",
    "plugins.v3/cloudsubscribex/subscribe/engine/init_mixin.py")


class _StubMediaScraper:
    """刮削器桩：init_mixin 只 import 不实例化（NFO/图片默认关）。"""

    def __init__(self, *args, **kwargs):
        raise AssertionError("测试里不应实例化刮削器")


class _StubMediaServerNotifier:
    """媒体服务器通知器桩：只记构造参数。"""

    instances = []

    def __init__(self, enabled=None, mediaservers=None, path_mappings="",
                delay_seconds=0, emby_mediainfo_enabled=False):
        self.enabled = enabled
        self.mediaservers = mediaservers
        self.path_mappings = path_mappings
        self.delay_seconds = delay_seconds
        self.emby_mediainfo_enabled = emby_mediainfo_enabled
        _StubMediaServerNotifier.instances.append(self)


class _StubMediaServerResolver:
    """媒体服务器解析器桩：只记 configure 入参。"""

    configured = []

    @classmethod
    def configure(cls, name_filters):
        cls.configured.append(name_filters)


register_module(
    "cloudsubscribex.core.scraper", MediaScraper=_StubMediaScraper)
register_module(
    "cloudsubscribex.subscribe.engine.media_server",
    MediaServerNotifier=_StubMediaServerNotifier,
    MediaServerResolver=_StubMediaServerResolver)

BASE_URL = "http://moviepilot-v3:3000"
CLOUD_ROOT = "/媒体库"


class FakeProvider:
    """generate_strm 用的最小 provider 替身：只实现 find_file。"""

    def find_file(self, path, name):
        if name == "片名.mkv":
            return {"id": 1, "name": name, "is_dir": False,
                    "size": 1024, "pickcode": "pc001",
                    "path": f"{path.rstrip('/')}/{name}"}
        return None


class FakeMediaRefresh:
    """媒体服务器刷新替身：只记调用。"""

    def __init__(self):
        self.calls = []

    def refresh_media_servers(self, paths, update_type):
        self.calls.append((list(paths), update_type))
        return {"emby": "ok"}


class RaisingMediaRefresh:
    """刷新即抛错的替身：生成结论不受影响才是对的。"""

    def refresh_media_servers(self, paths, update_type):
        raise RuntimeError("Emby 挂了")


def _make_service(provider, local_root, **kwargs):
    kwargs.setdefault("generator", create_generator(BASE_URL))
    kwargs.setdefault("local_root", str(local_root))
    kwargs.setdefault("cloud_root", CLOUD_ROOT)
    kwargs.setdefault("full_scan_interval_seconds", 0.0)
    return StrmService(driver=provider, **kwargs)


def _make_get_val(values):
    def get_val(name, default=None):
        return values.get(name, default)
    return get_val


def _make_handler(values):
    """裸 handler + init_mixin 两组初始化（升级规则 + STRM/媒体服务器）。"""
    handler = _INIT_MIXIN.SyncHandlerInitMixin()
    handler._plugin = None
    handler._cloud_upload = None
    handler._playback_reference = SimpleNamespace(
        template_variables=("pickcode",))
    handler.resource_transfer = SimpleNamespace(
        _normalize_cross_transfer_media_type=lambda value: value)
    get_val = _make_get_val(values)
    handler._init_upgrade_rules(get_val)
    handler._init_strm_media_server(get_val)
    return handler


MOVIE_CLOUD = "/Alist/影视/moviepilot/媒体库/电影"
TV_CLOUD = "/Alist/影视/moviepilot/媒体库/剧集"
STAGING_CLOUD = "/Alist/影视/moviepilot/转存"
MOVIE_PAIR = "/strm/115网盘/电影#/Alist/影视/moviepilot/媒体库/电影"
TV_PAIR = "/strm/115网盘/剧集#/Alist/影视/moviepilot/媒体库/剧集"
DEFAULT_PAIRS = [MOVIE_PAIR, TV_PAIR]

# 115STRM 的默认值对照（抄自 ddsrem-plugins p115strmhelper core/config.py）：
# full_sync_remove_unless_max_threshold=10、stable_threshold=5；
# remove_unless 主开关默认 False——CSX 全量默认 True 是有意偏离
#（dev.19 就是为了让 Howard 手动跑一次全量清掉 dev.18 的越界 .strm）。


class DictHistoryStore:
    """remove_unless 历史计数存储替身（dict 后端，load/save 口径）。"""

    def __init__(self):
        self.data = {}

    def load(self, key, default=None):
        return self.data.get(key, default)

    def save(self, key, value):
        self.data[key] = value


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
        # 目录条目 id 可能含双斜杠（根目录下拼出的 "//Alist"），归一化后再查树。
        path = "/" + path.strip("/")
        return [
            {"id": f"{path}/{name}", "name": name,
            "is_dir": is_dir, "pickcode": pickcode}
            for name, is_dir, pickcode in self.tree.get(path, [])
        ]

    def find_file(self, path, name):
        for item_name, is_dir, pickcode in self.tree.get(self._norm(path), []):
            if not is_dir and item_name == name:
                return {"id": f"{path}/{name}", "name": name, "is_dir": False,
                        "pickcode": pickcode,
                        "path": f"{str(path).rstrip('/')}/{name}"}
        return None


def _cloud_tree():
    """电影 21 个视频（含 1 个黑名单样片）+ 剧集 5 个 + 转存 1 个。

    注意：云端没有“个人文件”目录——对应“115 电影库里没有 个人文件
    文件夹”的情况，本地已有的个人文件 .strm 都不在期望集合里。
    """
    movies = [
        ("阿凡达.mkv", "pc-avatar"),
        ("丢失的圣诞礼物.mkv", "pc-gift"),
        ("饥饿游戏：收获日出.mkv", "pc-hunger"),
        ("克拉拉与太阳.mkv", "pc-clara"),
    ] + [(f"电影{i:02d}.mkv", f"pc-m{i:02d}") for i in range(1, 17)]
    movies.append(("样片.mkv", "pc-sample"))
    tvs = [(f"剧集S01E0{i}.mkv", f"pc-tv{i}") for i in range(1, 6)]
    return {
        MOVIE_CLOUD: [(name, False, pc) for name, pc in movies],
        TV_CLOUD: [(name, False, pc) for name, pc in tvs],
        STAGING_CLOUD: [("转存片.mkv", False, "pc-staging")],
    }


def _local_pairs(tmp):
    """测试用目录对：本地根落在 tmp 下（不碰真实 /strm）。"""
    movie_local = str(Path(tmp) / "115网盘" / "电影")
    tv_local = str(Path(tmp) / "115网盘" / "剧集")
    return [
        f"{movie_local}#{MOVIE_CLOUD}",
        f"{tv_local}#{TV_CLOUD}",
    ]


def _expected_strm_names():
    """云视频对应的本地 .strm 相对路径（相对 tmp 本地根）。"""
    names = [
        "115网盘/电影/阿凡达.strm",
        "115网盘/电影/丢失的圣诞礼物.strm",
        "115网盘/电影/饥饿游戏：收获日出.strm",
        "115网盘/电影/克拉拉与太阳.strm",
    ]
    names += [f"115网盘/电影/电影{i:02d}.strm" for i in range(1, 17)]
    names.append("115网盘/电影/样片.strm")
    names += [f"115网盘/剧集/剧集S01E0{i}.strm" for i in range(1, 6)]
    return names


def _touch(path, content="old"):
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return target


class SyncPathsTests(unittest.TestCase):
    def test_parse_sync_paths(self):
        parse = _SYNC_PATHS.parse_sync_paths
        self.assertEqual(
            parse(["/strm/115网盘/电影#/Alist/影视/moviepilot/媒体库/电影"]),
            [("/strm/115网盘/电影", "/Alist/影视/moviepilot/媒体库/电影")])
        # 字符串按行切；行尾 #0 停用；缺 # 与空侧跳过。
        self.assertEqual(
            parse("/a#/b\n/c#/d#0\nnohash\n#/x\n"),
            [("/a", "/b")])
        self.assertEqual(parse(None), [])
        self.assertEqual(parse([]), [])
        # 去重 + 归一化（尾部斜杠）。
        self.assertEqual(
            parse(["/a/#x/", "/a#/x"]),
            [("/a", "/x")])

    def test_match_sync_pair(self):
        pairs = _SYNC_PATHS.parse_sync_paths(DEFAULT_PAIRS)
        self.assertEqual(
            _SYNC_PATHS.match_sync_pair(
                "/Alist/影视/moviepilot/媒体库/电影/子目录", pairs),
            ("/strm/115网盘/电影", "/Alist/影视/moviepilot/媒体库/电影"))
        self.assertEqual(
            _SYNC_PATHS.match_sync_pair(
                "/Alist/影视/moviepilot/媒体库/电影", pairs),
            ("/strm/115网盘/电影", "/Alist/影视/moviepilot/媒体库/电影"))
        self.assertIsNone(
            _SYNC_PATHS.match_sync_pair("/Alist/影视/moviepilot/转存", pairs))
        # 云根最长前缀优先。
        pairs = [("/l1", "/a"), ("/l2", "/a/b")]
        self.assertEqual(
            _SYNC_PATHS.match_sync_pair("/a/b/c", pairs), ("/l2", "/a/b"))

    def test_blacklist_filename_match(self):
        hit = _SYNC_PATHS.is_blacklisted_filename
        self.assertEqual(hit("样片.mkv", ["样片"]), "样片")
        self.assertEqual(hit("SAMPLE.MKV", ["sample"]), "sample")
        self.assertIsNone(hit("正常.mkv", ["样片"]))
        self.assertIsNone(hit("正常.mkv", []))
        # 匹配对象是文件名：关键词在目录名里出现不算。
        self.assertIsNone(hit("正片.mkv", ["个人文件"]))


class StableCvTests(unittest.TestCase):
    def test_stable(self):
        stable = _STRM_EXPORT.is_stable_cv
        self.assertTrue(stable([10, 10, 10]))
        self.assertTrue(stable([100, 102, 101]))
        self.assertTrue(stable([0, 0, 0]))
        self.assertFalse(stable([10, 11, 12]))
        self.assertFalse(stable([10, 10, 20]))
        self.assertFalse(stable([5, 6]))


class RemoveUnlessTests(unittest.TestCase):
    def _layout(self, tmp, expected_count=20, stray_count=2):
        """本地 tmp：expected_count 个期望 .strm + stray_count 个越界 .strm。"""
        root = Path(tmp)
        expected = []
        for index in range(expected_count):
            target = _touch(root / f"115网盘/电影/片{index:02d}.strm")
            expected.append(str(target.resolve()))
        strays = []
        for index in range(stray_count):
            strays.append(_touch(root / f"个人文件/私/越界{index}.strm"))
        return root, expected, strays

    def test_within_threshold_deletes_out_of_scope(self):
        # 115 原文件还在也要删：越界 .strm 不在期望集合里，占比 2/22=9.1%<=10%。
        with tempfile.TemporaryDirectory() as tmp:
            root, expected, strays = self._layout(tmp)
            result = _STRM_EXPORT.remove_unless_strms(
                str(tmp), expected, history_store=DictHistoryStore(),
                history_key="k", delete_empty_dirs=True)
            self.assertFalse(result["deferred"])
            self.assertEqual(len(result["deleted"]), 2)
            for stray in strays:
                self.assertFalse(stray.exists())
            # 掏空的父目录一并删掉（只到本地根）。
            self.assertFalse((root / "个人文件").exists())
            # 期望的 .strm 全保留。
            for path in expected:
                self.assertTrue(Path(path).is_file())

    def test_over_threshold_defers_until_stable(self):
        # 本地 10、期望 5：待删数 |10-5|=5，占比 50% 超阈值，三轮才删。
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            expected = []
            for index in range(5):
                expected.append(str(_touch(
                    root / f"115网盘/电影/片{index}.strm").resolve()))
            for index in range(5):
                _touch(root / f"越界{index}.strm")
            store = DictHistoryStore()
            kwargs = dict(history_store=store, history_key="k")
            first = _STRM_EXPORT.remove_unless_strms(str(tmp), expected, **kwargs)
            self.assertTrue(first["deferred"])
            self.assertEqual(first["deleted"], [])
            self.assertEqual(store.data["k"], [5])
            second = _STRM_EXPORT.remove_unless_strms(str(tmp), expected, **kwargs)
            self.assertTrue(second["deferred"])
            self.assertEqual(store.data["k"], [5, 5])
            third = _STRM_EXPORT.remove_unless_strms(str(tmp), expected, **kwargs)
            self.assertFalse(third["deferred"])
            self.assertEqual(len(third["deleted"]), 5)
            self.assertEqual(store.data["k"], [])

    def test_unstable_resets_counter(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            expected = [str(_touch(root / "115网盘/电影/片0.strm").resolve())]
            for index in range(10):
                _touch(root / f"越界{index}.strm")
            store = DictHistoryStore()
            store.save("k", [5, 6])
            result = _STRM_EXPORT.remove_unless_strms(
                str(tmp), expected, history_store=store, history_key="k")
            # 本轮待删 |11-1|=10，counts=[5,6,10] CV 不稳定 → 重置为 [10]，不删。
            self.assertTrue(result["deferred"])
            self.assertEqual(result["deleted"], [])
            self.assertEqual(store.data["k"], [10])
            self.assertTrue((root / "越界0.strm").exists())

    def test_failures_and_empty_sets_skip(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            stray = _touch(root / "越界.strm")
            expected = [str(_touch(root / "115网盘/电影/片0.strm").resolve())]
            skipped = _STRM_EXPORT.remove_unless_strms(
                str(tmp), expected, has_failures=True)
            self.assertEqual(skipped["deleted"], [])
            self.assertTrue(stray.exists())
            skipped = _STRM_EXPORT.remove_unless_strms(str(tmp), [])
            self.assertEqual(skipped["skipped"], "empty_expected")
            self.assertTrue(stray.exists())
        with tempfile.TemporaryDirectory() as tmp:
            skipped = _STRM_EXPORT.remove_unless_strms(str(tmp), ["x"])
            self.assertEqual(skipped["skipped"], "empty_local")

    def test_delete_related_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            stray = _touch(root / "越界.strm")
            _touch(root / "越界.nfo")
            _touch(root / "越界.jpg")
            # 期望 10 个、越界 1 个：占比 1/11=9.1% 在阈值内，才会真的删。
            kept = []
            for index in range(10):
                kept.append(str(_touch(
                    root / f"115网盘/电影/片{index}.strm").resolve()))
            result = _STRM_EXPORT.remove_unless_strms(
                str(tmp), kept, delete_related_files=True)
            self.assertEqual(len(result["deleted"]), 1)
            self.assertFalse(stray.exists())
            self.assertFalse((root / "越界.nfo").exists())
            self.assertFalse((root / "越界.jpg").exists())


class FullRebuildPairsTests(unittest.TestCase):
    def test_full_rebuild_only_covers_pairs(self):
        provider = TreeProvider(_cloud_tree())
        with tempfile.TemporaryDirectory() as tmp:
            pairs = _local_pairs(tmp)
            root = Path(tmp)
            # 全部 26 个期望 .strm 预先存在（内容旧，overwrite=False 时跳过）。
            for name in _expected_strm_names():
                _touch(root / name)
            # 越界旧账：对外的 /strm/个人文件/ 与对内的个人文件子目录。
            stray_out = _touch(root / "个人文件/私/越界.strm")
            stray_in = _touch(root / "115网盘/电影/个人文件/私/旧片.strm")
            service = _make_service(
                provider, tmp, cloud_root="/",
                full_sync_paths=pairs,
                generate_blacklist=["样片"],
                full_remove_unless=True,
                full_remove_unless_dir=True,
                remove_unless_history_store=DictHistoryStore())
            stats = service.rebuild_full()
            self.assertEqual(stats["files"], 26)
            self.assertEqual(stats["created"], 0)
            self.assertEqual(stats["blacklisted"], 1)
            # 转存目录的视频绝不生成。
            self.assertFalse((root / "Alist").exists())
            # 黑名单命中的样片不重写（内容仍是旧的），但期望里有它，不被删。
            sample = root / "115网盘/电影/样片.strm"
            self.assertTrue(sample.is_file())
            self.assertEqual(sample.read_text(encoding="utf-8"), "old")
            # 越界的两个 .strm 都删掉，掏空的目录也删掉；正常的保留。
            self.assertEqual(stats["removed_unless"], 2)
            self.assertFalse(stray_out.exists())
            self.assertFalse(stray_in.exists())
            self.assertFalse((root / "个人文件").exists())
            self.assertFalse((root / "115网盘/电影/个人文件").exists())
            self.assertTrue((root / "115网盘/电影/阿凡达.strm").is_file())

    def test_full_rebuild_errors_skip_cleanup(self):
        # 一对云根解析失败 → 本轮有失败，remove_unless 跳过（防遍历不完整误删）。
        provider = TreeProvider(_cloud_tree())
        with tempfile.TemporaryDirectory() as tmp:
            pairs = _local_pairs(tmp) + ["%s#/不存在/目录" % (Path(tmp) / "坏",)]
            root = Path(tmp)
            stray = _touch(root / "个人文件/私/越界.strm")
            service = _make_service(
                provider, tmp, cloud_root="/",
                full_sync_paths=pairs,
                full_remove_unless=True,
                full_remove_unless_dir=True,
                remove_unless_history_store=DictHistoryStore())
            stats = service.rebuild_full()
            self.assertGreater(stats["errors"], 0)
            self.assertEqual(stats.get("removed_unless", 0), 0)
            self.assertTrue(stray.exists())

    def test_legacy_single_root_still_scans_everything(self):
        # 目录对未配时走旧单根：转存目录的视频也会生成（dev.18 行为保留）。
        tree = _cloud_tree()
        tree["/"] = [("Alist", True, "")]
        tree["/Alist"] = [("影视", True, "")]
        tree["/Alist/影视"] = [("moviepilot", True, "")]
        tree["/Alist/影视/moviepilot"] = [
            ("媒体库", True, ""), ("转存", True, "")]
        tree["/Alist/影视/moviepilot/媒体库"] = [
            ("电影", True, ""), ("剧集", True, "")]
        provider = TreeProvider(tree)
        with tempfile.TemporaryDirectory() as tmp:
            service = _make_service(provider, tmp, cloud_root="/")
            stats = service.rebuild_full()
            self.assertGreater(stats["files"], 0)
            self.assertTrue(
                (Path(tmp) / "Alist/影视/moviepilot/转存/转存片.strm").is_file())


class IncrementalPairsTests(unittest.TestCase):
    def test_incremental_only_covers_increment_pairs(self):
        provider = TreeProvider(_cloud_tree())
        with tempfile.TemporaryDirectory() as tmp:
            pairs = _local_pairs(tmp)
            root = Path(tmp)
            for name in _expected_strm_names():
                _touch(root / name)
            # 对内越界（增量按对清理，应删）；对外越界（不在任何对里，增量不管）。
            stray_in = _touch(root / "115网盘/电影/旧片.strm")
            stray_out = _touch(root / "个人文件/私/越界.strm")
            service = _make_service(
                provider, tmp, cloud_root="/",
                increment_sync_paths=pairs,
                increment_remove_unless=True,
                increment_remove_unless_dir=True,
                remove_unless_history_store=DictHistoryStore())
            stats = service.rebuild_incremental()
            self.assertEqual(stats.get("fallback_to_scan"), 1)
            self.assertFalse(stray_in.exists())
            self.assertTrue(stray_out.exists())
            self.assertEqual(stats.get("removed_unless"), 1)
            self.assertFalse((root / "Alist").exists())


class GenerateStrmGateTests(unittest.TestCase):
    def test_generate_only_in_pairs_and_not_blacklisted(self):
        provider = TreeProvider(_cloud_tree())
        with tempfile.TemporaryDirectory() as tmp:
            pairs = _local_pairs(tmp)
            service = _make_service(
                provider, tmp, cloud_root="/",
                full_sync_paths=pairs, increment_sync_paths=pairs,
                generate_blacklist=["样片"])
            result = service.generate_strm(MOVIE_CLOUD, "阿凡达.mkv")
            self.assertIsNotNone(result)
            self.assertTrue(Path(result).is_file())
            # 目录对之外绝不生成。
            self.assertIsNone(service.generate_strm(STAGING_CLOUD, "转存片.mkv"))
            # 黑名单不生成。
            self.assertIsNone(service.generate_strm(MOVIE_CLOUD, "样片.mkv"))

    def test_generate_legacy_without_pairs(self):
        provider = FakeProvider()
        with tempfile.TemporaryDirectory() as tmp:
            service = _make_service(provider, tmp)
            result = service.generate_strm(CLOUD_ROOT, "片名.mkv")
            self.assertIsNotNone(result)


class DefaultsTests(unittest.TestCase):
    def test_settings_defaults(self):
        settings = PluginSettings()
        self.assertEqual(settings.strm_full_sync_paths, DEFAULT_PAIRS)
        self.assertEqual(settings.strm_increment_sync_paths, DEFAULT_PAIRS)
        self.assertEqual(settings.strm_generate_blacklist, [])
        self.assertIs(settings.strm_full_sync_remove_unless_strm, True)
        self.assertIs(settings.strm_full_sync_remove_unless_dir, True)
        self.assertIs(settings.strm_full_sync_remove_unless_file, False)
        self.assertEqual(settings.strm_full_sync_remove_unless_max_threshold, 10)
        self.assertEqual(settings.strm_full_sync_remove_unless_stable_threshold, 5)
        self.assertIs(settings.strm_increment_sync_remove_unless_strm, False)
        self.assertIs(settings.strm_increment_sync_remove_unless_dir, False)
        self.assertIs(settings.strm_increment_sync_remove_unless_file, False)
        self.assertEqual(
            settings.strm_increment_sync_remove_unless_max_threshold, 10)
        self.assertEqual(
            settings.strm_increment_sync_remove_unless_stable_threshold, 5)

    def test_core_default_config(self):
        config = UIConfig.get_default_config()
        self.assertEqual(config["strm_full_sync_paths"], DEFAULT_PAIRS)
        self.assertEqual(config["strm_increment_sync_paths"], DEFAULT_PAIRS)
        self.assertEqual(config["strm_generate_blacklist"], [])
        self.assertIs(config["strm_full_sync_remove_unless_strm"], True)
        self.assertIs(config["strm_increment_sync_remove_unless_strm"], False)

    def test_normalize_config_splits_lines(self):
        target = UIConfig.get_default_config()
        target["strm_full_sync_paths"] = "/a#/b\n/c#/d\n"
        target["strm_generate_blacklist"] = "样片\n 预告 "
        UIConfig.normalize_config(target)
        self.assertEqual(target["strm_full_sync_paths"], ["/a#/b", "/c#/d"])
        self.assertEqual(target["strm_generate_blacklist"], ["样片", "预告"])


if __name__ == "__main__":
    unittest.main()
