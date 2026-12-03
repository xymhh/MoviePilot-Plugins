"""Q6（3.2.0）：下载时重命名按 MP 模板 + 其余重命名全删的回归测试。

背景（Howard 2026-12-02 07:34 定）：“当然是用 mp，csx 只有下载时重
命名，其余重命名都删除掉”。即：

- 命名标准用 MP 核心的那套：文件名不带 tmdb 标签（如
  “宝珠 - S01E22.mkv”），目录名仍带标签（如
  “宝珠 (2026) {tmdb-318349}”，目录命名不动）；
- CSX 只保留下载时的重命名（下载落盘时改成标准名），其余重命名逻辑
  全部删除：``organize/service.py`` 的 ``rename_files`` 改名一步、
  ``organize_one`` 里的重命名、``naming.py`` 的 ``_with_tmdb_tag``
  与手拼 fallback 模板、``transfer_ops`` 里与重命名相关的回落（按新
  方向重定为“组织名必须与文件现有名字一致，否则回落 MP 整理”）；
- 删完后入库流转：(a) 经下载改好名的文件，上传与整理只移动、不改名；
  (b) 未经下载改名的文件（直接进 115、秒传）不得由 CSX 原名移进媒体
  库，必须走 MP 整理链由 MP 改名；(c) organize 扫描整理既有 115 文件
  （从未经过下载改名）同样不得由 CSX 改名，走 MP 整理链。

MP 模板原文（只读核对，见 ``~/workspace/moviepilot-core``）：
电视剧默认模板 ``TV_RENAME_FORMAT``（``app/runtime/config.py:683``）::

    {{title}}{% if year %} ({{year}}){% endif %}/Season {{season}}/{{title}} - {{season_episode}}{% if part %}-{{part}}{% endif %}{% if episode %} - 第 {{episode}} 集{% endif %}{{fileExt}}

其中 ``season_episode`` 即 ``S01E22``（``message.py:444``）。本文件用
替身 ``FileManagerModule.recommend_name`` 返回该模板算出的形状，验
证 CSX 原样采用、不再自己加标签或手拼名字；MP 模板本身的值（线上实
例是否含“ - 第 X 集”后缀、目录段是否带 ``{tmdb-...}``）以线上 MP 配
置为准，不在本文件里断言。

只测 v3 位置（``plugins.v3/cloudsubscribex/subscribe/engine/naming.py``、
``plugins.v3/cloudsubscribex/subscribe/engine/transfer_ops.py``、
``plugins.v3/cloudsubscribex/organize/service.py``），不碰真机、不碰线上文件。
"""

import os
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__))))

import plugin_env  # noqa: E402
from plugin_env import (  # noqa: E402
    OwnerDelegator,
    ensure_package,
    install_app_mocks,
    load_module,
    register_package,
    set_media_type,
)

install_app_mocks(
    "app.core", "app.core.config", "app.core.context", "app.core.metainfo",
    "app.db", "app.db.subscribe_oper", "app.modules",
    "app.modules.filemanager", "app.modules.filemanager.transhandler",
    "app.helper", "app.helper.directory", "app.sdk", "app.sdk.classification",
    "app.modules.themoviedb", "app.modules.themoviedb.category",
    "cloudsubscribex", "cloudsubscribex.core", "cloudsubscribex.core.media",
    "cloudsubscribex.core.episode_parse",
    "cloudsubscribex.utils", "cloudsubscribex.utils.share_recognize",
    "cloudsubscribex.subscribe", "cloudsubscribex.subscribe.engine",
    "cloudsubscribex.subscribe.engine.baseline",
    "cloudsubscribex.subscribe.engine.utils",
    "cloudsubscribex.drive", "cloudsubscribex.drive.scanner",
    "cloudsubscribex.organize", "cloudsubscribex.organize.plan",
    "cloudsubscribex.organize.recognize",
    "cloudsubscribex.core.services", "cloudsubscribex.core.services.media_resolve",
)

# install_app_mocks 会把 cloudsubscribex 包路径绑回 plugins.v2；
# 这里按 test_naming_type_folder_3_2_0 的做法置空绑定，再把 v3 包路径
# 显式注册上去，否则 engine 的相对导入找不到 v3 模块。
_ORIG_BIND_REAL_PATH = plugin_env._bind_real_path
plugin_env._bind_real_path = lambda module, parts: None
try:
    for _name, _path in [
        ("cloudsubscribex", "plugins.v3/cloudsubscribex"),
        ("cloudsubscribex.subscribe", "plugins.v3/cloudsubscribex/subscribe"),
        ("cloudsubscribex.subscribe.engine",
         "plugins.v3/cloudsubscribex/subscribe/engine"),
        ("cloudsubscribex.organize", "plugins.v3/cloudsubscribex/organize"),
        ("cloudsubscribex.utils", "plugins.v3/cloudsubscribex/utils"),
        ("cloudsubscribex.core", "plugins.v3/cloudsubscribex/core"),
        ("cloudsubscribex.core.services",
         "plugins.v3/cloudsubscribex/core/services"),
        ("cloudsubscribex.drive", "plugins.v3/cloudsubscribex/drive"),
    ]:
        register_package(_name, paths=[_path])
finally:
    plugin_env._bind_real_path = _ORIG_BIND_REAL_PATH

ensure_package("cloudsubscribex.core").OwnerDelegator = OwnerDelegator
ensure_package("cloudsubscribex.core").CloudFile = MagicMock()
ensure_package("cloudsubscribex.core.media").media_identity = lambda value: (
    getattr(value, "media_source", None),
    getattr(value, "media_id", None),
)
ensure_package(
    "cloudsubscribex.subscribe.engine.baseline"
).normalize_platform_cache_key = lambda key: key

MediaType = set_media_type(movie="电影", tv="电视剧")
naming = load_module(
    "cloudsubscribex.subscribe.engine.naming",
    "plugins.v3/cloudsubscribex/subscribe/engine/naming.py",
)
SyncNamingService = naming.SyncNamingService

transfer_ops = load_module(
    "cloudsubscribex.subscribe.engine.transfer_ops",
    "plugins.v3/cloudsubscribex/subscribe/engine/transfer_ops.py",
)
TransferOpsMixin = transfer_ops.TransferOpsMixin

load_module(
    "cloudsubscribex.organize.plan",
    "plugins.v3/cloudsubscribex/organize/plan.py",
)
load_module(
    "cloudsubscribex.organize.recognize",
    "plugins.v3/cloudsubscribex/organize/recognize.py",
)
# ensure_package("cloudsubscribex.core") 与 load_module 的
# _ensure_parents 会把 core 包 __path__ 绑回 plugins.v2；
# organize/service.py 自 3.8.0 起 import ..core.config_normalize
#（v2 没有），加载前把 v3 路径重新钉死。
register_package(
    "cloudsubscribex.core", paths=["plugins.v3/cloudsubscribex/core"]
)
organize_service = load_module(
    "cloudsubscribex.organize.service",
    "plugins.v3/cloudsubscribex/organize/service.py",
)
OrganizeService = organize_service.OrganizeService
TargetFile = organize_service.TargetFile
organize_plan = load_module(
    "cloudsubscribex.organize.plan",
    "plugins.v3/cloudsubscribex/organize/plan.py",
)
OrganizeEntry = organize_plan.OrganizeEntry
PackagePlan = organize_plan.PackagePlan
VideoCandidate = organize_plan.VideoCandidate

# 顶层加载完成即撤掉 baseline 桩：本文件加载 naming/transfer_ops 时需要
# 它提供 normalize_platform_cache_key，但把它留在 sys.modules 里会让
# 后导入的 engine/service.py 从桩上取 UpgradeBaselineService（MagicMock），
# 顶掉 test_subscribe_phase_d 的导入断言。tearDownModule 来不及（各文件
# 在跑用例前就已全部导入完），只能在导入时就撤。撤桩后各模块手里已绑
# 好桩上的函数，不受影响；后跑的文件重新导入真 baseline。
sys.modules.pop("cloudsubscribex.subscribe.engine.baseline", None)

MEDIA_ROOT = "/媒体库"
MEDIA_DIR = "/媒体库/剧集/国产剧/宝珠 (2026) {tmdb-318349}/Season 1"
MP_TEMPLATE_TV_PATH = "宝珠 (2026) {tmdb-318349}/Season 1/宝珠 - S01E22.mkv"
STANDARD_TV_NAME = "宝珠 - S01E22.mkv"
ORIGINAL_TV_NAME = "宝珠 S01E22.mkv"


# ----------------------------------------------------------------------
# 下载时重命名：MP 模板
# ----------------------------------------------------------------------

class _FakeNamingService(SyncNamingService):
    """只暴露下载重命名所需的最小状态（同 test_naming_type_folder_3_2_0）。"""

    def __init__(self, category="国产剧", **config):
        config.setdefault("_type_folder_enabled", True)
        config.setdefault("_type_folder_movie", "电影")
        config.setdefault("_type_folder_tv", "剧集")
        super().__init__(SimpleNamespace(**config))
        self._category = category

    def _resolve_classification_category(self, subscribe, mediainfo):
        return self._category

    def _effective_mediainfo(self, subscribe, mediainfo):
        return mediainfo


def _mediainfo(media_type, title="宝珠", tmdb_id=318349, year=2026):
    return SimpleNamespace(
        type=media_type,
        category=None,
        library_category=None,
        media_source="tmdb",
        media_id=str(tmdb_id),
        tmdb_id=tmdb_id,
        title=title,
        year=year,
    )


class TestDownloadRenameMpTemplate320(unittest.TestCase):
    """_platform_rename_path / _platform_target：下载时重命名只用 MP 模板。"""

    def setUp(self):
        self._original_recommend = naming.FileManagerModule.recommend_name
        self._original_directory_helper = naming.DirectoryHelper
        self._original_logger = naming.logger
        naming.DirectoryHelper = None
        naming.logger = MagicMock()

    def tearDown(self):
        naming.FileManagerModule.recommend_name = self._original_recommend
        naming.DirectoryHelper = self._original_directory_helper
        naming.logger = self._original_logger

    def _target(self, source_name, media_type, recommend, **kwargs):
        naming.FileManagerModule.recommend_name = (
            lambda meta, mediainfo: recommend
        )
        service = _FakeNamingService(**kwargs)
        return service._platform_target(
            MEDIA_ROOT, None, _mediainfo(media_type),
            source_name, season=1, episode=22,
        )

    def test_tv_file_name_has_no_tmdb_tag(self):
        """MP 模板算出的剧集名原样采用：文件名不带 tmdb 标签，
        目录名仍带标签。"""
        target_dir, target_name = self._target(
            ORIGINAL_TV_NAME, MediaType.TV, MP_TEMPLATE_TV_PATH,
        )
        self.assertEqual(STANDARD_TV_NAME, target_name)
        self.assertNotIn("{tmdb-", target_name)
        self.assertEqual(MEDIA_DIR, target_dir)
        self.assertIn("{tmdb-318349}", target_dir)

    def test_movie_file_name_plain(self):
        """电影同样：文件名就是 MP 模板出的标准名，不加标签。"""
        target_dir, target_name = self._target(
            "捕风追影 2025.mkv", MediaType.MOVIE,
            "捕风追影 (2025)/捕风追影 (2025).mkv",
            category="外语电影",
        )
        self.assertEqual("捕风追影 (2025).mkv", target_name)
        self.assertNotIn("{tmdb-", target_name)
        self.assertEqual("/媒体库/电影/外语电影/捕风追影 (2025)", target_dir)

    def test_mp_template_empty_returns_empty_pair(self):
        """MP 模板算不出名字时返回 ("", "")：CSX 不自己手拼一个
        fallback 名字，调用方回落（下载不改名 / 走 MP 整理）。"""
        target_dir, target_name = self._target(
            ORIGINAL_TV_NAME, MediaType.TV, "",
        )
        self.assertEqual(("", ""), (target_dir, target_name))

    def test_mp_template_output_is_used_verbatim(self):
        """MP 模板输出原样采用：CSX 不增删后缀、不改扩展名。"""
        target_dir, target_name = self._target(
            ORIGINAL_TV_NAME, MediaType.TV,
            "宝珠 (2026) {tmdb-318349}/Season 1/宝珠 - S01E22 - 第22集.mkv",
        )
        self.assertEqual("宝珠 - S01E22 - 第22集.mkv", target_name)
        self.assertEqual(MEDIA_DIR, target_dir)

    def test_with_tmdb_tag_helper_is_deleted(self):
        """文件名的 tmdb 标签注入函数已删除（Q6：文件名不带标签）。

        注意：``_TMDB_TAG_RE`` 本身保留——它只是解析/去标签用的正
        则，``strm_duplicates`` 去重时仍靠它剥存量文件名上的标记；
        删的是“给新文件名加标签”的注入函数 ``_with_tmdb_tag``。
        """
        self.assertFalse(hasattr(naming, "_with_tmdb_tag"))
        self.assertTrue(hasattr(naming, "_TMDB_TAG_RE"))
        self.assertIsNone(naming._TMDB_TAG_RE.search("宝珠 - S01E22.mkv"))
        self.assertIsNotNone(
            naming._TMDB_TAG_RE.search("宝珠 {tmdb-318349} - S01E22.mkv")
        )

    def test_target_final_name_helper_is_deleted(self):
        """整理侧拼扩展名的 _target_final_name 已随改名一步删除。"""
        self.assertFalse(hasattr(OrganizeService, "_target_final_name"))


# ----------------------------------------------------------------------
# 整理扫描：只移动、不改名
# ----------------------------------------------------------------------

class FakeProvider:
    """内存 115（P115Provider 的 dict API 最小实现）：记 rename/move 调用。"""

    def __init__(self):
        self.files = {}  # file_id -> dict
        self.dirs = {"/"}
        self.rename_calls = []
        self.move_calls = []
        self._next_id = 1

    def add_file(self, dir_path, name, size=100):
        dir_path = "/" + str(dir_path or "/").strip("/")
        self.dirs.add(dir_path)
        fid = str(self._next_id)
        self._next_id += 1
        self.files[fid] = {
            "file_id": fid, "id": fid, "name": name,
            "path": f"{dir_path.rstrip('/')}/{name}",
            "parent_path": dir_path, "size": size,
        }
        return fid

    def resolve_directory(self, path, create=False, **kwargs):
        path = "/" + str(path or "/").strip("/")
        if path in self.dirs:
            return {"dir_id": path, "path": path, "created": False, "error": None}
        if create:
            self.dirs.add(path)
            return {"dir_id": path, "path": path, "created": True, "error": None}
        return {"dir_id": None, "path": path, "created": False,
                "error": f"目录不存在：{path}"}

    def list_directory(self, dir_id):
        return [
            dict(item) for item in self.files.values()
            if item["parent_path"] == dir_id
        ]

    def find_file(self, path, name):
        path = "/" + str(path or "/").strip("/")
        for item in self.files.values():
            if item["parent_path"] == path and item["name"] == name:
                return dict(item)
        return None

    def rename_files(self, path, items):
        self.rename_calls.append((path, list(items or [])))
        renamed = []
        for item in items or []:
            fid = str(item.get("file_id") or item.get("id") or "")
            entry = self.files.get(fid)
            if entry is None:
                continue
            entry["name"] = str(item.get("new_name") or item.get("name") or "")
            entry["path"] = (
                f"{entry['parent_path'].rstrip('/')}/{entry['name']}"
            )
            renamed.append(fid)
        return {"renamed": renamed}

    def move_files(self, items):
        self.move_calls.append(list(items or []))
        moved = []
        for item in items or []:
            fid = str(item.get("file_id") or item.get("id") or "")
            entry = self.files.get(fid)
            if entry is None:
                continue
            target_dir = str(item.get("target_dir") or "/").rstrip("/") or "/"
            new_name = str(
                item.get("new_name") or item.get("name") or entry["name"]
            )
            self.dirs.add(target_dir)
            entry["parent_path"] = target_dir
            entry["name"] = new_name
            entry["path"] = f"{target_dir}/{new_name}"
            moved.append(fid)
        return {"moved": moved}

    def exists(self, path):
        return any(item["path"] == path for item in self.files.values())


class _FakeScanNaming:
    """整理扫描的命名桩：只按构造名返回目标目录与标准名。"""

    def __init__(self, target_name):
        self._target_name = target_name

    def _platform_target(self, root_path, subscribe, media, source_name,
                         season=None, episode=None):
        title = getattr(media, "title", "未知")
        return (
            f"{root_path}/剧集/{title}/Season {season or 1}",
            self._target_name,
        )


def _make_organize_service(provider, naming_obj, recognizer=None):
    return OrganizeService(
        provider,
        naming=naming_obj,
        recognizer=recognizer,
        chain=object(),
        media_root=MEDIA_ROOT,
        strm_service=None,
        config_getter=lambda key, default: default,
        state_store={},
    )


def _fake_recognizer(media):
    def recognize(key, **kwargs):
        return media
    return recognize


def _package(source_name, episode=22):
    entry = OrganizeEntry(
        file_id="1", name=source_name, size=1000,
        parent_path="/转存/宝珠",
    )
    return PackagePlan(
        key="宝珠", pack_name="宝珠", source_dirs=["/转存/宝珠"],
        videos=[VideoCandidate(entry=entry, season=1, episode=episode)],
        duplicates=[], ignored=[], is_tv=True,
    )


class TestOrganizeScanMoveOnly320(unittest.TestCase):
    """_build_group_plan / _move_targets_batch / organize_one：只移动、不改名。"""

    def test_build_group_plan_ready_when_already_standard_named(self):
        """(a) 源文件名已是标准名：分组 ready，目标名与源文件名一致。"""
        media = SimpleNamespace(title="宝珠", year=2026, tmdb_id=318349)
        service = _make_organize_service(
            FakeProvider(),
            _FakeScanNaming(STANDARD_TV_NAME),
            recognizer=_fake_recognizer(media),
        )
        plan = service._build_group_plan(
            _package(STANDARD_TV_NAME), 0,
        )
        self.assertEqual("ready", plan.group.get("status"))
        self.assertEqual(1, len(plan.targets))
        self.assertEqual(STANDARD_TV_NAME, plan.targets[0].target_name)
        self.assertEqual(STANDARD_TV_NAME, plan.targets[0].source_name)

    def test_build_group_plan_unmatched_when_not_renamed(self):
        """(c) 源文件名不是标准名（未经下载改名）：分组 unmatched，不建
        移动目标，原因写明需走 MP 整理——CSX 不改名也不原名入库。"""
        media = SimpleNamespace(title="宝珠", year=2026, tmdb_id=318349)
        service = _make_organize_service(
            FakeProvider(),
            _FakeScanNaming(STANDARD_TV_NAME),
            recognizer=_fake_recognizer(media),
        )
        plan = service._build_group_plan(
            _package(ORIGINAL_TV_NAME), 0,
        )
        self.assertEqual("unmatched", plan.group.get("status"))
        self.assertEqual([], plan.targets)
        self.assertIn("MP 整理", plan.group.get("reason") or "")

    def test_move_targets_batch_never_renames(self):
        """批量移动不调 rename_files：已是标准名的文件按源文件名移动，
        落点文件名与源文件完全一致。"""
        provider = FakeProvider()
        fid = provider.add_file("/转存/宝珠", STANDARD_TV_NAME, size=1000)
        service = _make_organize_service(provider, _FakeScanNaming(""))
        results = service._move_targets_batch([TargetFile(
            file_id=fid, source_name=STANDARD_TV_NAME,
            source_dir="/转存/宝珠", target_dir=MEDIA_DIR,
            target_name=STANDARD_TV_NAME, episode=22,
        )], "skip")
        self.assertTrue(results[fid][0], results)
        self.assertEqual([], provider.rename_calls)
        self.assertEqual(1, len(provider.move_calls))
        self.assertEqual(STANDARD_TV_NAME, provider.move_calls[0][0]["name"])
        self.assertTrue(provider.exists(f"{MEDIA_DIR}/{STANDARD_TV_NAME}"))

    def test_move_targets_batch_mismatched_name_fails_without_rename(self):
        """批量移动遇到目标名与源文件名不一致：直接失败，不调
        rename_files，也不调 move_files（不原名入库）。"""
        provider = FakeProvider()
        fid = provider.add_file("/转存/宝珠", ORIGINAL_TV_NAME, size=1000)
        service = _make_organize_service(provider, _FakeScanNaming(""))
        results = service._move_targets_batch([TargetFile(
            file_id=fid, source_name=ORIGINAL_TV_NAME,
            source_dir="/转存/宝珠", target_dir=MEDIA_DIR,
            target_name=STANDARD_TV_NAME, episode=22,
        )], "skip")
        self.assertFalse(results[fid][0])
        self.assertIn("MP 整理", results[fid][2])
        self.assertEqual([], provider.rename_calls)
        self.assertEqual([], provider.move_calls)
        self.assertTrue(provider.exists(f"/转存/宝珠/{ORIGINAL_TV_NAME}"))

    def test_move_targets_batch_mixed_only_moves_standard_named(self):
        """一批里混着已改名与未改名：已改名的照常移动，未改名的失败，
        全程不调 rename_files。"""
        provider = FakeProvider()
        fid_ok = provider.add_file("/转存/宝珠", STANDARD_TV_NAME, size=1000)
        fid_bad = provider.add_file("/转存/宝珠", ORIGINAL_TV_NAME, size=1000)
        service = _make_organize_service(provider, _FakeScanNaming(""))
        results = service._move_targets_batch([
            TargetFile(
                file_id=fid_ok, source_name=STANDARD_TV_NAME,
                source_dir="/转存/宝珠", target_dir=MEDIA_DIR,
                target_name=STANDARD_TV_NAME, episode=22,
            ),
            TargetFile(
                file_id=fid_bad, source_name=ORIGINAL_TV_NAME,
                source_dir="/转存/宝珠", target_dir=MEDIA_DIR,
                target_name=STANDARD_TV_NAME, episode=22,
            ),
        ], "skip")
        self.assertTrue(results[fid_ok][0])
        self.assertFalse(results[fid_bad][0])
        self.assertEqual([], provider.rename_calls)
        self.assertEqual(1, len(provider.move_calls))

    def test_organize_one_mismatched_name_produces_no_double_extension(self):
        """双扩展名（Q6）：旧“目标 .mkv + 源 .mp4”输入不再拼出
        .mkv.mp4——organize_one 直接以 name_mismatch 拒绝，文件不动。"""
        provider = FakeProvider()
        provider.add_file("/待整理", "宝珠 S01E25.mp4", size=1000)
        service = _make_organize_service(provider, _FakeScanNaming(""))
        result = service.organize_one(
            "/待整理", "宝珠 S01E25.mp4", MEDIA_DIR,
            "宝珠 {tmdb-318349} - S01E25.mkv", episode=25,
        )
        self.assertFalse(result.get("success"), result)
        self.assertEqual("name_mismatch", result.get("reason"))
        self.assertEqual([], provider.rename_calls)
        self.assertEqual([], provider.move_calls)
        self.assertTrue(provider.exists("/待整理/宝珠 S01E25.mp4"))

    def test_conflict_suffix_still_works_for_standard_named(self):
        """同名冲突的 suffix 策略保留：已是标准名的文件遇目标同名时
        加“ (2)”区分——这是防覆盖，不是改名到标准名。"""
        provider = FakeProvider()
        provider.add_file("/转存/宝珠", STANDARD_TV_NAME, size=1000)
        provider.add_file(MEDIA_DIR, STANDARD_TV_NAME, size=1000)
        service = _make_organize_service(provider, _FakeScanNaming(""))
        results = service._move_targets_batch([TargetFile(
            file_id="1", source_name=STANDARD_TV_NAME,
            source_dir="/转存/宝珠", target_dir=MEDIA_DIR,
            target_name=STANDARD_TV_NAME, episode=22,
        )], "suffix")
        self.assertTrue(results["1"][0], results)
        self.assertEqual([], provider.rename_calls)
        self.assertEqual("宝珠 - S01E22 (2).mkv", results["1"][1])


# ----------------------------------------------------------------------
# 未改名文件走 MP 整理链：跨盘 download_only 分支
# ----------------------------------------------------------------------

class _FakeMpOrganize:
    def __init__(self):
        self.calls = []

    def _mp_organize_enabled(self):
        return True

    def trigger_mp_organize(self, save_dir, file_name, media=None,
                            season=None, mediainfo=None):
        self.calls.append((save_dir, file_name))
        return True, {"triggered_at": 123.0}


class _FakeTransferService:
    """跨盘任务替身：download_only 成功，本地文件已落盘。"""

    def __init__(self, completed_task):
        self._completed_task = completed_task
        self.create_calls = []

    def create_from_cloud_file(self, *args, **kwargs):
        self.create_calls.append((args, kwargs))
        return {"id": "t1"}

    def wait(self, task_id, cancel_check=None):
        return True

    def list(self):
        return [dict(self._completed_task)]


class _Ops(TransferOpsMixin):
    """裸测用的 TransferOpsMixin：配置与依赖全由 owner 注入。"""

    def __init__(self, owner):
        super().__init__(owner)


class TestUnrenamedFileGoesToMpOrganize320(unittest.TestCase):
    """(b) 未经下载改名的文件：不由 CSX 原名入库，走 MP 整理链。"""

    def setUp(self):
        self._original_logger = transfer_ops.logger
        transfer_ops.logger = MagicMock()

    def tearDown(self):
        transfer_ops.logger = self._original_logger

    def _make_cross_env(self, organize_uploaded_result):
        owner = SimpleNamespace()
        owner._organize_after_upload = True
        owner._p115_media_path = MEDIA_ROOT
        owner._organize_staging_path = "/待整理"
        owner._p115_transfer_path = "/转存"
        owner._organize_staging_cleanup = True
        owner._cross_transfer_enabled = True
        owner._cross_transfer_media_types = {"tv"}
        owner._cloud_drive = SimpleNamespace(
            key="115", name="115", supports=lambda cap: True,
        )
        source = SimpleNamespace(
            key="quark", name="夸克", supports=lambda cap: True,
        )
        owner.resource_transfer = SimpleNamespace(
            _is_cloud_resource_url=lambda url: True,
            _resource_provider_for_url=lambda url: source,
            _normalize_cross_transfer_media_type=lambda value: (
                str(value or "").strip().lower() or ""
            ),
            _cloud_file_from_dict=lambda item: SimpleNamespace(
                id=item.get("id"), name=item.get("name"),
                size=item.get("size") or 0, sha1="", md5="",
                playback_values=None, native=None,
            ),
        )
        owner.mp_organize = _FakeMpOrganize()
        owner._plugin = SimpleNamespace(_organize_service=None)
        owner._stop_requested = lambda: False
        completed = {
            "id": "t1", "method": "download_only",
            "result_local_path": f"/downloads/{ORIGINAL_TV_NAME}",
            "result_file_name": ORIGINAL_TV_NAME,
            "result_sha1": "", "result_md5": "", "result_file_size": 1000,
        }
        transfer_service = _FakeTransferService(completed)
        owner._transfer_service = transfer_service
        ops = _Ops(owner)
        # _resolve_organize_target 按旧行为算出组织名（与本地文件名不
        # 一致）：真实门在 _resolve_organize_target 里已拦（见
        # test_transfer_fallback_3_2_0），这里桩出不一致的组织名，
        # 只测 _transfer_file_impl 里 name_mismatch 的回落接线。
        object.__setattr__(
            ops, "_resolve_organize_target",
            lambda *args, **kwargs: (MEDIA_DIR, STANDARD_TV_NAME),
        )
        object.__setattr__(
            ops, "_organize_uploaded_file",
            lambda *args, **kwargs: organize_uploaded_result,
        )
        return ops, owner, transfer_service

    def test_download_only_name_mismatch_falls_back_to_mp_organize(self):
        """跨盘只下载到本地、组织名与本地文件名不一致时：不记失败，
        本地文件直接交 MP 整理（由 MP 按模板改名），不经 CSX 上传改名。"""
        ops, owner, _service = self._make_cross_env(
            (False, {"reason": "name_mismatch", "message": "不一致"}),
        )
        file_item = {
            "id": "f1", "name": ORIGINAL_TV_NAME,
            "episode": 22, "season": 1, "size": 1000,
        }
        result = ops._transfer_file_impl(
            "https://quark.cn/s/abc", file_item, "/转存",
            ORIGINAL_TV_NAME, "",
            parent_task_id="p1",
            media={"season": 1, "media_type": "tv",
                   "tmdb_id": 318349, "media_title": "宝珠"},
        )
        self.assertTrue(result)
        self.assertEqual(
            [("/downloads", ORIGINAL_TV_NAME)], owner.mp_organize.calls,
        )
        self.assertTrue(file_item.get("_mp_organized"))

    def test_download_only_other_upload_failure_still_fails(self):
        """非 name_mismatch 的上传失败仍按失败处理，不误回落 MP 整理。"""
        ops, owner, _service = self._make_cross_env(
            (False, {"reason": "upload_failed", "message": "上传失败"}),
        )
        file_item = {
            "id": "f1", "name": ORIGINAL_TV_NAME,
            "episode": 22, "season": 1, "size": 1000,
        }
        result = ops._transfer_file_impl(
            "https://quark.cn/s/abc", file_item, "/转存",
            ORIGINAL_TV_NAME, "",
            parent_task_id="p1",
            media={"season": 1, "media_type": "tv",
                   "tmdb_id": 318349, "media_title": "宝珠"},
        )
        self.assertFalse(result)
        self.assertEqual([], owner.mp_organize.calls)


if __name__ == "__main__":
    unittest.main()
