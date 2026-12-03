"""Q2（3.2.0）：堵原名回落 + 修双扩展名的回归测试，Q6 按新方向更新。

背景：存量未改名多是电影与个别剧集命名不一致，另有一个明确 bug——
宝珠 E25 文件名是“宝珠 {tmdb-318349} - S01E25.mkv.mp4”双扩展名。
CSX 链内原名回落有三处（transfer_ops.py）：

1. ``_resolve_organize_target`` 末尾（:987）``final_name or target_name``；
2. 同函数预存分支 ``_organize_name or target_name``；
3. ``_transfer_file_impl`` 跨盘分支（:1383）``organize_name or result_name``；
   同款还在 ``_organize_after_save``（:1031）与 ``_organize_uploaded_file``
   （``or local.name``）。

Q2 修法：组织名为空时一律返回 ("", "") / 拒绝入库，走 MP 整理回落，
禁止用下载原名调 organize_one；同盘单文件分支按 organize_after_upload
分流；``_target_final_name`` 目标名自带扩展名时不再补源扩展名
（旧逻辑只判“是否以源扩展名结尾”，目标 .mkv + 源 .mp4 会拼出
“.mkv.mp4”）。

Q6（Howard 2026-12-02 定“CSX 只有下载时重命名，其余重命名都删除掉”）
按新方向重定：

- 组织名不仅不能为空，还必须与文件现有名字一致——不一致即文件未经
  下载改名，``_resolve_organize_target`` 返回 ("", "")、``_organize_after_save``
  与跨盘分支回落 MP 整理、``_organize_uploaded_file`` 拒绝上传（reason
  为 ``name_mismatch``），CSX 不替它改名、也不原名入库；
- 文件名标准改按 MP 模板：不带 tmdb 标签（``RENAMED_NAME`` 去掉
  ``{tmdb-318349}``，旧带标名字保留为 ``OLD_TAGGED_NAME`` 供错名
  用例）；目录名仍带标签，不动；
- 整理不再改名：``_move_targets_batch`` / ``_move_target`` 的改名一步与
  ``_target_final_name`` 已删（双扩展名随之消失：没有任何代码再往文件
  名后追加扩展名），``organize_one`` 目标名与源文件名不一致时拒绝
  （reason 为 ``name_mismatch``）。本文件原 ``TestTargetFinalName320``
  与同名 warning 用例随之改写/删除，等价覆盖见新文件
  ``tests/test_download_rename_mp_template_3_2_0.py``。

只测 v3 位置（``plugins.v3/cloudsubscribex/subscribe/engine/transfer_ops.py``、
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
# ensure_package 会把 core 包 __path__ 重新绑回 plugin_env.PLUGIN_ROOT
#（plugins.v2）；v3 代码里的 ``from ..core.X import`` 随后会解析到 v2
# 文件。organize/service.py 自 3.8.0 起 import ..core.config_normalize，
# v2 没有该函数，单文件跑会 ImportError（全量跑时靠先加载的 v3 模块
# 顶掉才碰巧通过）。这里把 v3 路径重新钉死。
register_package(
    "cloudsubscribex.core", paths=["plugins.v3/cloudsubscribex/core"]
)

transfer_ops = load_module(
    "cloudsubscribex.subscribe.engine.transfer_ops",
    "plugins.v3/cloudsubscribex/subscribe/engine/transfer_ops.py",
)
TransferOpsMixin = transfer_ops.TransferOpsMixin

# organize.service 从 .plan 导入 safe_join / TargetFile 等：不能留
# install_app_mocks 注册的占位包，否则 safe_join 是 MagicMock，
# organize_one 返回的 target 字段就是 mock。先加载真实的 plan /
# recognize（recognize 的 media_resolve 依赖仍用占位即可）。
load_module(
    "cloudsubscribex.organize.plan",
    "plugins.v3/cloudsubscribex/organize/plan.py",
)
load_module(
    "cloudsubscribex.organize.recognize",
    "plugins.v3/cloudsubscribex/organize/recognize.py",
)

organize_service = load_module(
    "cloudsubscribex.organize.service",
    "plugins.v3/cloudsubscribex/organize/service.py",
)
OrganizeService = organize_service.OrganizeService
TargetFile = organize_service.TargetFile

# 顶层加载完成即撤掉 baseline 桩：本文件加载 transfer_ops 时需要它提供
# normalize_platform_cache_key，但把它留在 sys.modules 里会让后导入的
# engine/service.py 从桩上取 UpgradeBaselineService（MagicMock），顶掉
# test_subscribe_phase_d 的导入断言。tearDownModule 来不及（各文件在
# 跑用例前就已全部导入完），只能在导入时就撤。撤桩后各模块手里已绑
# 好桩上的函数，不受影响；后跑的文件重新导入真 baseline。
sys.modules.pop("cloudsubscribex.subscribe.engine.baseline", None)

MEDIA_DIR = "/媒体库/剧集/国产剧/宝珠 (2026)/Season 1"
ORIGINAL_NAME = "宝珠 S01E25.mp4"
#: MP 模板出的标准名：文件名不带 tmdb 标签（Q6 新标准）。
RENAMED_NAME = "宝珠 - S01E25.mp4"
#: 旧标准名：文件名带 {tmdb-<id>} 标记（Q6 之前 _with_tmdb_tag 产的），
#: 现仅用作“与现名不一致”的错名用例。
OLD_TAGGED_NAME = "宝珠 {tmdb-318349} - S01E25.mp4"
#: 旧带标名 + 错扩展名：双扩展名 bug 的输入组合（目标 .mkv + 源 .mp4）。
OLD_TAGGED_MKV_NAME = "宝珠 {tmdb-318349} - S01E25.mkv"


def _target(final_name):
    """fake naming._platform_target：目录固定，只变组织名。"""
    return MEDIA_DIR, final_name


class _FakeNaming:
    def __init__(self, final_name):
        self._final_name = final_name
        self.calls = []

    def _platform_target(self, root, subscribe, mediainfo, source_name,
                         season, episode):
        self.calls.append(source_name)
        return _target(self._final_name)


class _FakeMpOrganize:
    def __init__(self, result=(True, {"triggered_at": 123.0})):
        self.result = result
        self.calls = []

    def _mp_organize_enabled(self):
        return True

    def trigger_mp_organize(self, save_dir, file_name, media=None,
                            season=None, mediainfo=None):
        self.calls.append((save_dir, file_name))
        return self.result


class _FakeOrganizeService:
    """_organize_service() 返回的整理服务替身。"""

    def __init__(self, result=None):
        self.result = result if result is not None else {
            "success": True, "target": f"{MEDIA_DIR}/{RENAMED_NAME}",
        }
        self.calls = []
        self.cleaned = []

    def organize_one(self, source_dir, source_name, target_dir, target_name,
                     episode=0):
        self.calls.append((source_dir, source_name, target_dir, target_name))
        return dict(self.result)

    def cleanup_empty_dirs(self, staging_root):
        self.cleaned.append(staging_root)


class _FakeUpload:
    def __init__(self):
        self.calls = []

    def upload_file(self, local_path, save_path, target_name=""):
        self.calls.append((local_path, save_path, target_name))
        return True


class _FakeDrive:
    def __init__(self):
        self.upload = _FakeUpload()

    def require(self, capability):
        return self.upload


class _Ops(TransferOpsMixin):
    """裸测用的 TransferOpsMixin：配置与依赖全由 owner 注入。"""

    def __init__(self, owner):
        super().__init__(owner)


def _make_ops(*, organize_after_upload=True, naming_final_name=RENAMED_NAME,
              mp_result=(True, {"triggered_at": 123.0}),
              organize_service_obj=None, media_path="/媒体库"):
    owner = SimpleNamespace()
    owner._organize_after_upload = organize_after_upload
    owner._p115_media_path = media_path
    owner._organize_staging_path = "/待整理"
    owner._p115_transfer_path = "/转存"
    owner._organize_staging_cleanup = True
    owner.naming = _FakeNaming(naming_final_name)
    owner.mp_organize = _FakeMpOrganize(mp_result)
    owner._plugin = SimpleNamespace(_organize_service=organize_service_obj)
    owner._stop_requested = lambda: False
    return _Ops(owner), owner


class TestResolveOrganizeTarget320(unittest.TestCase):
    """_resolve_organize_target：组织名为空或与现名不一致时回落 MP 整理。"""

    def setUp(self):
        self._original_logger = transfer_ops.logger
        transfer_ops.logger = MagicMock()

    def tearDown(self):
        transfer_ops.logger = self._original_logger

    def test_final_name_empty_returns_empty_pair(self):
        """命名算不出组织名（final_name 为空）时返回 ("", "")，
        不调 organize_one、不把下载原名当组织名。"""
        ops, owner = _make_ops(naming_final_name="")
        target_dir, final_name = ops._resolve_organize_target(
            {}, {"season": 1, "media_type": "tv", "media_title": "宝珠"},
            ORIGINAL_NAME,
        )
        self.assertEqual(("", ""), (target_dir, final_name))
        transfer_ops.logger.warning.assert_called()

    def test_final_name_differs_from_current_name_returns_empty_pair(self):
        """Q6：命名算出的组织名与文件现有名字不一致（文件未经下载改名）
        时返回 ("", "")，不调 organize_one、不替它改名。"""
        ops, owner = _make_ops(naming_final_name=RENAMED_NAME)
        target_dir, final_name = ops._resolve_organize_target(
            {}, {"season": 1, "media_type": "tv", "media_title": "宝珠"},
            ORIGINAL_NAME,
        )
        self.assertEqual(("", ""), (target_dir, final_name))
        transfer_ops.logger.warning.assert_called()

    def test_final_name_equals_current_name_is_returned(self):
        """Q6：命名算出的组织名与文件现有名字一致（已在下载时改好名）
        时原样返回，整理只做移动。"""
        ops, owner = _make_ops(naming_final_name=RENAMED_NAME)
        target_dir, final_name = ops._resolve_organize_target(
            {}, {"season": 1, "media_type": "tv", "media_title": "宝珠"},
            RENAMED_NAME,
        )
        self.assertEqual((MEDIA_DIR, RENAMED_NAME), (target_dir, final_name))

    def test_stashed_name_empty_returns_empty_pair(self):
        """预存了目录但组织名为空时返回 ("", "")，不回落下载原名，
        且不再调命名服务。"""
        ops, owner = _make_ops(naming_final_name=RENAMED_NAME)
        file_item = {
            "_organize_target": MEDIA_DIR,
            "_organize_name": "",
        }
        target_dir, final_name = ops._resolve_organize_target(
            file_item, {"season": 1}, ORIGINAL_NAME,
        )
        self.assertEqual(("", ""), (target_dir, final_name))
        self.assertEqual([], owner.naming.calls)

    def test_stashed_name_present_is_returned(self):
        """预存目录 + 组织名齐全、且与文件现有名字一致时原样返回，
        不调命名服务。"""
        ops, owner = _make_ops(naming_final_name="不该被调到的名字.mkv")
        file_item = {
            "_organize_target": MEDIA_DIR,
            "_organize_name": RENAMED_NAME,
        }
        target_dir, final_name = ops._resolve_organize_target(
            file_item, {"season": 1}, RENAMED_NAME,
        )
        self.assertEqual((MEDIA_DIR, RENAMED_NAME), (target_dir, final_name))
        self.assertEqual([], owner.naming.calls)

    def test_stashed_name_differs_from_current_name_returns_empty_pair(self):
        """Q6：预存组织名与文件现有名字不一致时返回 ("", "")，不调
        命名服务，不替它改名。"""
        ops, owner = _make_ops(naming_final_name="不该被调到的名字.mkv")
        file_item = {
            "_organize_target": MEDIA_DIR,
            "_organize_name": RENAMED_NAME,
        }
        target_dir, final_name = ops._resolve_organize_target(
            file_item, {"season": 1}, ORIGINAL_NAME,
        )
        self.assertEqual(("", ""), (target_dir, final_name))
        self.assertEqual([], owner.naming.calls)

    def test_switch_off_returns_empty_pair(self):
        """organize_after_upload 关时直接返回 ("", "")，不调命名。"""
        ops, owner = _make_ops(
            organize_after_upload=False, naming_final_name=RENAMED_NAME,
        )
        target_dir, final_name = ops._resolve_organize_target(
            {}, {"season": 1}, ORIGINAL_NAME,
        )
        self.assertEqual(("", ""), (target_dir, final_name))
        self.assertEqual([], owner.naming.calls)


class TestOrganizeUploadedFile320(unittest.TestCase):
    """_organize_uploaded_file：组织名为空拒绝入库；与本地名不一致
    拒绝上传改名（Q6）；同名是正常移动，不打 warning。"""

    def setUp(self):
        self._original_logger = transfer_ops.logger
        transfer_ops.logger = MagicMock()

    def tearDown(self):
        transfer_ops.logger = self._original_logger

    def _ops_with_drive(self):
        service = _FakeOrganizeService()
        ops, owner = _make_ops(organize_service_obj=service)
        drive = _FakeDrive()
        object.__setattr__(ops, "_cloud_drive", drive)
        # OwnerDelegator 的 __setattr__ 会委托到 owner；直接写 owner 也行，
        # 这里经实例写是为确认 _cloud_drive 的读取路径。
        owner._cloud_drive = drive
        return ops, owner, service, drive

    def test_empty_target_name_rejected_without_upload(self):
        """组织名为空时返回 no_target_name，不上传、不调 organize_one。"""
        ops, owner, service, drive = self._ops_with_drive()
        ok, info = ops._organize_uploaded_file(
            "/downloads/宝珠 S01E25.mp4", MEDIA_DIR, "",
            episode=25, task_key="t1",
        )
        self.assertFalse(ok)
        self.assertEqual("no_target_name", info.get("reason"))
        self.assertEqual([], drive.upload.calls)
        self.assertEqual([], service.calls)

    def test_same_name_proceeds_without_warning(self):
        """Q6：组织名与本地源文件名相同（已在下载时改好名）是正常
        移动，不打 warning，正常入库。"""
        ops, owner, service, drive = self._ops_with_drive()
        ok, info = ops._organize_uploaded_file(
            "/downloads/宝珠 S01E25.mp4", MEDIA_DIR, "宝珠 S01E25.mp4",
            episode=25, task_key="t1",
        )
        self.assertTrue(ok, info)
        self.assertEqual("organized", info.get("reason"))
        warnings = [str(call[0][0]) for call in
                    transfer_ops.logger.warning.call_args_list]
        self.assertFalse(
            any("相同" in text for text in warnings), warnings,
        )
        self.assertEqual(1, len(drive.upload.calls))
        self.assertEqual(1, len(service.calls))

    def test_different_name_refused_without_upload(self):
        """Q6：组织名与本地源文件名不同（文件未经下载改名）时拒绝上传，
        reason 为 name_mismatch，不上传、不调 organize_one——调用方
        回落 MP 整理，而不是由 CSX 改名上传。"""
        ops, owner, service, drive = self._ops_with_drive()
        ok, info = ops._organize_uploaded_file(
            "/downloads/宝珠 S01E25.mp4", MEDIA_DIR, RENAMED_NAME,
            episode=25, task_key="t1",
        )
        self.assertFalse(ok)
        self.assertEqual("name_mismatch", info.get("reason"))
        self.assertEqual([], drive.upload.calls)
        self.assertEqual([], service.calls)


class TestOrganizeAfterSave320(unittest.TestCase):
    """_organize_after_save：组织名为空或与保存名不一致时回落 MP 整理。"""

    def test_empty_name_falls_back_to_mp(self):
        """开关开但命名没给组织名：不调 organize_one，走 MP 整理。"""
        service = _FakeOrganizeService()
        ops, owner = _make_ops(
            naming_final_name="", organize_service_obj=service,
        )
        ok, info = ops._organize_after_save(
            "/转存", ORIGINAL_NAME, {"episode": 25, "season": 1},
        )
        self.assertTrue(ok)
        self.assertEqual([], service.calls)
        self.assertEqual(
            [("/转存", ORIGINAL_NAME)], owner.mp_organize.calls,
        )

    def test_name_mismatch_falls_back_to_mp(self):
        """Q6：命名给了组织名，但与保存名不一致（文件未经下载改名）：
        不调 organize_one，走 MP 整理，由 MP 改名。"""
        service = _FakeOrganizeService()
        ops, owner = _make_ops(
            naming_final_name=RENAMED_NAME, organize_service_obj=service,
        )
        ok, info = ops._organize_after_save(
            "/转存", ORIGINAL_NAME, {"episode": 25, "season": 1},
        )
        self.assertTrue(ok)
        self.assertEqual([], service.calls)
        self.assertEqual(
            [("/转存", ORIGINAL_NAME)], owner.mp_organize.calls,
        )

    def test_named_uses_organize_one(self):
        """命名给了组织名、且与保存名一致（已在下载时改好名）：
        调 organize_one，不走 MP 整理。"""
        service = _FakeOrganizeService()
        ops, owner = _make_ops(
            naming_final_name=RENAMED_NAME, organize_service_obj=service,
        )
        ok, info = ops._organize_after_save(
            "/转存", RENAMED_NAME, {"episode": 25, "season": 1},
        )
        self.assertTrue(ok)
        self.assertEqual("organized", info.get("reason"))
        self.assertEqual(
            [("/转存", RENAMED_NAME, MEDIA_DIR, RENAMED_NAME)],
            service.calls,
        )
        self.assertEqual([], owner.mp_organize.calls)

    def test_switch_off_uses_mp(self):
        """开关关：不调 organize_one，走 MP 整理。"""
        service = _FakeOrganizeService()
        ops, owner = _make_ops(
            organize_after_upload=False, naming_final_name=RENAMED_NAME,
            organize_service_obj=service,
        )
        ok, info = ops._organize_after_save(
            "/转存", ORIGINAL_NAME, {"episode": 25, "season": 1},
        )
        self.assertTrue(ok)
        self.assertEqual([], service.calls)
        self.assertEqual(
            [("/转存", ORIGINAL_NAME)], owner.mp_organize.calls,
        )


class TestSameDiskSingleFileBranch320(unittest.TestCase):
    """同盘单文件分支（_transfer_file_impl 尾巴）：按
    organize_after_upload 分流，不再无条件直调 MP 整理。"""

    def _make_same_disk_env(self, after_save_result):
        ops, owner = _make_ops()
        drive = SimpleNamespace(key="115", name="115")
        source = SimpleNamespace(key="115", name="115")
        source.supports = lambda capability: True
        source.require = lambda capability: _FakeShareTransfer()
        owner._cloud_drive = drive
        owner.resource_transfer = SimpleNamespace(
            _is_cloud_resource_url=lambda url: False,
            _resource_provider_for_url=lambda url: source,
        )
        owner.postprocess = SimpleNamespace(
            _cloud_directory_snapshot=lambda path: (True, {}),
        )
        after_save_calls = []

        def fake_after_save(save_dir, file_name, media=None, season=None):
            after_save_calls.append((save_dir, file_name, media, season))
            return after_save_result

        object.__setattr__(ops, "_organize_after_save", fake_after_save)
        return ops, owner, after_save_calls

    def test_routes_through_organize_after_save(self):
        """同盘直存成功后走 _organize_after_save，不再直调 MP 整理；
        整理成功记身份。"""
        after_save_result = (
            True, {"reason": "organized", "target": f"{MEDIA_DIR}/{RENAMED_NAME}"},
        )
        ops, owner, calls = self._make_same_disk_env(after_save_result)
        file_item = {"id": "f1", "name": ORIGINAL_NAME}
        result = ops._transfer_file_impl(
            "https://115.com/s/abc", file_item, "/转存",
            ORIGINAL_NAME, "", media={"season": 1},
        )
        self.assertTrue(result)
        self.assertEqual(
            [("/转存", ORIGINAL_NAME, {"season": 1}, 1)], calls,
        )
        self.assertEqual([], owner.mp_organize.calls)
        self.assertTrue(file_item.get("_mp_organized"))
        self.assertTrue(file_item.get("_self_organized"))
        self.assertEqual(
            after_save_result[1], file_item.get("mp_organize"),
        )

    def test_organize_failure_does_not_fail_transfer(self):
        """整理失败也不影响本次直存结果（文件已在 115 /转存/）。"""
        ops, owner, calls = self._make_same_disk_env(
            (False, {"reason": "organize_failed", "message": "整理失败"}),
        )
        file_item = {"id": "f1", "name": ORIGINAL_NAME}
        result = ops._transfer_file_impl(
            "https://115.com/s/abc", file_item, "/转存",
            ORIGINAL_NAME, "", media={"season": 1},
        )
        self.assertTrue(result)
        self.assertEqual(1, len(calls))
        self.assertNotIn("_mp_organized", file_item)


class _FakeShareTransfer:
    def transfer_file(self, share_url, file_id, save_path, target_name,
                      source_sha1=""):
        return True


class TestOrganizeOneNameMismatch320(unittest.TestCase):
    """organize_one（Q6）：只移动、不改名。

    ``_target_final_name`` 已随改名一步删除（双扩展名的根因随之消失：
    没有任何代码再往文件名后追加扩展名），原 ``TestTargetFinalName320``
    三条用例删除，等价覆盖见
    ``tests/test_download_rename_mp_template_3_2_0.py``（移动后文件名
    与源文件完全一致、单个扩展名；旧“目标 .mkv + 源 .mp4”输入现直接
    以 name_mismatch 拒绝，不再拼出 .mkv.mp4）。
    """

    def setUp(self):
        self._original_logger = organize_service.logger
        organize_service.logger = MagicMock()

    def tearDown(self):
        organize_service.logger = self._original_logger

    def _fake_provider(self):
        # 裸 provider（SimpleNamespace）：_provider() 认有
        # resolve_directory/list_directory 的裸驱动；MagicMock 会让
        # getattr(driver, "provider") 凭空造一个替身，反而走偏。
        provider = SimpleNamespace()
        provider.find_file = lambda d, n: {
            "file_id": "1", "id": "1", "name": ORIGINAL_NAME,
        }
        provider.resolve_directory = lambda path, **kwargs: {"dir_id": "d1"}
        provider.list_directory = lambda dir_id: []
        provider.move_files = lambda items: {"moved": ["1"]}
        provider.rename_files = lambda d, items: {"renamed": ["1"]}
        return provider

    def test_same_name_moves_without_warning(self):
        """源与目标同名（已在下载时改好名）：整理成功，不打 warning。"""
        service = OrganizeService(driver=self._fake_provider())
        result = service.organize_one(
            "/待整理", ORIGINAL_NAME, MEDIA_DIR, ORIGINAL_NAME, episode=25,
        )
        self.assertTrue(result.get("success"), result)
        warnings = [str(call[0][0]) for call in
                    organize_service.logger.warning.call_args_list]
        self.assertFalse(any("相同" in text for text in warnings), warnings)

    def test_different_name_refused(self):
        """Q6：源与目标不同名（文件未经下载改名）：拒绝整理，reason 为
        name_mismatch，不调 rename_files、不调 move_files。"""
        provider = self._fake_provider()
        move_calls = []
        rename_calls = []
        provider.move_files = lambda items: move_calls.append(items) or {"moved": ["1"]}
        provider.rename_files = lambda d, items: rename_calls.append((d, items)) or {"renamed": ["1"]}
        service = OrganizeService(driver=provider)
        result = service.organize_one(
            "/待整理", ORIGINAL_NAME, MEDIA_DIR, RENAMED_NAME, episode=25,
        )
        self.assertFalse(result.get("success"), result)
        self.assertEqual("name_mismatch", result.get("reason"))
        self.assertEqual([], rename_calls)
        self.assertEqual([], move_calls)

    def test_same_name_single_extension(self):
        """同名入库时最终文件名仍是单个扩展名（双扩展名不再出现）。"""
        service = OrganizeService(driver=self._fake_provider())
        result = service.organize_one(
            "/待整理", ORIGINAL_NAME, MEDIA_DIR, ORIGINAL_NAME, episode=25,
        )
        self.assertTrue(result.get("success"), result)
        self.assertEqual(
            f"{MEDIA_DIR}/{ORIGINAL_NAME}", result.get("target"),
        )
        self.assertNotIn(".mkv.mp4", result.get("target"))

    def test_old_tagged_target_name_refused_not_stacked(self):
        """旧带标目标名（.mkv）+ 源文件（.mp4）：不再拼出 .mkv.mp4，
        直接以 name_mismatch 拒绝，由 MP 整理改名。"""
        service = OrganizeService(driver=self._fake_provider())
        result = service.organize_one(
            "/待整理", ORIGINAL_NAME, MEDIA_DIR,
            OLD_TAGGED_MKV_NAME, episode=25,
        )
        self.assertFalse(result.get("success"), result)
        self.assertEqual("name_mismatch", result.get("reason"))


if __name__ == "__main__":
    unittest.main()
