"""1.10.9：静默失败点补原因——重试不再只剩一句通用话。

复现（2026-11-16 08:25，LOST10 S01E05 在 1.10.8 下重试）：
记录原因从 1.10.7 的详细字典变成了通用的「重试转存失败」，分类
也从「秒传未命中」变回「未分类失败」。机制：点重试提交时
submit_history_retry 先 clear_failure 清掉旧原因，后台线程再跑；
这次尝试失败在了能记原因之前的步骤——_transfer_file_impl 里几处
提前 return False 都不留原因（跨盘前置条件、分享转存返回失败、
暂存文件不可见、媒体类型未启用），账本包装里暂停/未认领/账本
不可用也一样；重试的兜底链（新原因 > 记录旧原因 > 「重试转存
失败」）两头都空，就只剩通用句。本版：

- subscribe/engine/transfer_ops.py：新增 _fail_transfer（记原因再
  返回 False），所有静默出口都走它；前置条件逐项点名缺了哪块；
  _remember_transfer_failure 记之前先脱敏（失败原因进历史记录
  的必经口）。
"""

from __future__ import annotations

import sys
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from plugin_env import (
    ensure_package, install_app_mocks, install_core_delegation, load_module,
    materialize_handler_fields, migrate_handler_stubs,
)

# v3 迁移：统一补齐宿主 app.* 占位包（install_app_mocks 幂等）。

# v3 迁移：补齐第二批宿主 app.* 占位包。
install_app_mocks("app.db.models.mediaserver")
install_app_mocks("app.db.models.subscribe")
install_app_mocks("app.db.models.downloadhistory")
install_app_mocks("app.core.security")
install_app_mocks("app.core.plugin")
install_app_mocks("app.utils.timer")
install_app_mocks("app.schemas")
install_app_mocks("app.agent")
install_app_mocks("app.agent.tools")
install_app_mocks("app.agent.tools.base")
install_app_mocks("app.agent.tools.tags")

install_app_mocks("app")
install_app_mocks("app.core")
install_app_mocks("app.core.config")
install_app_mocks("app.core.cache")
install_app_mocks("app.core.context")
install_app_mocks("app.core.metainfo")
install_app_mocks("app.utils")
install_app_mocks("app.utils.string")
install_app_mocks("app.utils.http")
install_app_mocks("app.chain")
install_app_mocks("app.chain.mediaserver")
install_app_mocks("app.chain.media")
install_app_mocks("app.chain.subscribe")
install_app_mocks("app.chain.download")
install_app_mocks("app.chain.message")
install_app_mocks("app.helper")
install_app_mocks("app.helper.mediaserver")
install_app_mocks("app.helper.browser")
install_app_mocks("app.db")
install_app_mocks("app.db.models")
install_app_mocks("app.db.subscribe_oper")
install_app_mocks("app.db.downloadhistory_oper")
install_app_mocks("app.schemas.file")
install_app_mocks("app.application")
install_app_mocks("app.application.mediaserver")
install_app_mocks("app.adapters")
install_app_mocks("app.modules")
install_app_mocks("app.modules.filemanager")
install_app_mocks("app.modules.filemanager.transhandler")


install_app_mocks("app.core.cache")

install_app_mocks("app.db.models.mediaserver")

install_app_mocks("app.db.models")

install_app_mocks("app.helper.mediaserver")

install_app_mocks("app.chain.mediaserver")

install_app_mocks("app.chain")

install_app_mocks(
    "app.core", "app.core.config", "app.core.context", "app.core.metainfo",
    "app.db", "app.db.subscribe_oper", "app.modules",
    "app.modules.filemanager", "app.modules.filemanager.transhandler",
    "app.utils", "app.utils.http", "app.helper", "app.application", "app.adapters",
    "cloudsubscribex", "cloudsubscribex.core", "cloudsubscribex.core.media",
    "cloudsubscribex.drive", "cloudsubscribex.drive.scanner",
    "cloudsubscribex.handlers", "cloudsubscribex.subscribe.engine",
    "cloudsubscribex.handlers.notification", "cloudsubscribex.handlers.search",
    "cloudsubscribex.handlers.subscription", "cloudsubscribex.utils",
    "cloudsubscribex.utils.cache", "cloudsubscribex.search_core.types",
    *[
        f"cloudsubscribex.subscribe.engine.{sibling}"
        for sibling in (
            "baseline", "cleanup", "episode_dedup", "history", "landed",
            "matching", "metadata", "movie", "naming", "notify",
            "platform_history", "postprocess", "pt_upgrade", "resources",
            "retry", "rule_scoring", "subtitles", "television", "upgrade", "utils",
        )
    ],
)




install_core_delegation()
pause_module = ensure_package("cloudsubscribex.core.sync_pause")
pause_module.is_paused = MagicMock(return_value=False)
ensure_package("cloudsubscribex.core").sync_pause = pause_module
mock_utils = ensure_package("cloudsubscribex.utils")
MediaFileParser = load_module(
    "cloudsubscribex.utils.file_parser",
    "plugins.v3/cloudsubscribex/utils/file_parser.py",
).MediaFileParser
mock_utils.MediaFileParser = MediaFileParser
mock_utils.parse_magnet_metadata = MagicMock()

load_module(
    "cloudsubscribex.search_core.matching",
    "plugins.v3/cloudsubscribex/search_core/matching.py",
)
load_module(
    "cloudsubscribex.utils.magnet",
    "plugins.v3/cloudsubscribex/utils/magnet.py",
)
load_module(
    "cloudsubscribex.search_core.magnet",
    "plugins.v3/cloudsubscribex/search_core/magnet.py",
)
_service_module = load_module(
    "cloudsubscribex.subscribe.engine.service",
    "plugins.v3/cloudsubscribex/subscribe/engine/service.py",
)
SyncHandler = _service_module.SyncHandler
TransferOpsMixin = _service_module.TransferOpsMixin
# transfer_ops 里用的能力枚举（与 service 模块同一份 mock 对象，
# 按 is 区分 SHARE_TRANSFER / FILE_QUERY）。
_CAP = sys.modules["cloudsubscribex.subscribe.engine.transfer_ops"].CloudDriveCapability


def _provider(*, key, name, supports=True, share_transfer=None, file_query=None):
    def _supports(capability):
        if isinstance(supports, bool):
            return supports
        return capability in supports

    def _require(capability):
        if share_transfer is not None and capability is _CAP.SHARE_TRANSFER:
            return share_transfer
        if file_query is not None and capability is _CAP.FILE_QUERY:
            return file_query
        return MagicMock()

    provider = SimpleNamespace(
        key=key, name=name, supports=_supports, require=_require,
    )
    return provider


class FailTransferTests(unittest.TestCase):
    def _handler(self):
        handler = SyncHandler.__new__(SyncHandler)
        materialize_handler_fields(handler, "transfer_ops")
        return handler

    def test_fail_transfer_returns_false_and_remembers(self):
        handler = self._handler()
        file_item = {"id": "fid1", "name": "05.mkv"}
        self.assertFalse(handler.transfer_ops._fail_transfer(file_item, "夸克分享转存失败"))
        self.assertEqual(
            handler.transfer_ops._transfer_failure_reason("fid1"), "夸克分享转存失败",
        )

    def test_remember_sanitizes_credentials(self):
        handler = self._handler()
        file_item = {"id": "fid1", "name": "05.mkv"}
        handler.transfer_ops._remember_transfer_failure(
            file_item, "上传失败：{'user_key': 'FAKEUSERKEY0123456789ABCDEF0123'}",
        )
        reason = handler.transfer_ops._transfer_failure_reason("fid1")
        self.assertIn("'user_key': '***'", reason)
        self.assertNotIn("FAKEUSERKEY0123456789ABCDEF0123", reason)

    def test_remember_ignores_empty_file_id(self):
        handler = self._handler()
        handler.transfer_ops._remember_transfer_failure({"name": "05.mkv"}, "某原因")
        self.assertEqual(handler.transfer_ops._transfer_failure_reason(""), "")


class ImplSilentGapTests(unittest.TestCase):
    """_transfer_file_impl 的静默出口：返回 False 时必须留下原因。"""

    def _handler(self, *, enabled=True, manager=True):
        handler = SyncHandler.__new__(SyncHandler)
        handler._cross_transfer_enabled = enabled
        handler._cross_transfer_manager = MagicMock() if manager else None
        # v3：跨盘服务改读 _transfer_service。
        handler._transfer_service = handler._cross_transfer_manager
        handler._cross_transfer_media_types = {"电视剧", "电影"}
        handler._cloud_drive = _provider(key="115", name="115网盘")
        handler._stop_requested = lambda: False
        handler._is_cloud_resource_url = lambda url: False
        handler._normalize_cross_transfer_media_type = lambda mt: mt
        # 注意：_cross_transfer_staging_path 是 TransferOpsMixin 自身的方法，
        # 直接给宿主赋值同名属性不会生效（类属性优先于委托）；改给宿主挂
        # 真实方法要读的 _cloud_transfer_paths，让真实方法自己算。
        handler._cloud_transfer_paths = {"quark": "/staging/quark"}
        materialize_handler_fields(
            handler, "transfer_ops", "resource_transfer",
        )
        migrate_handler_stubs(handler)
        # resources 同级模块在本文件被 mock，migrate 认不出它的方法名，
        # 桩直接挂字段实例上。
        handler.resource_transfer._is_cloud_resource_url = \
            handler._is_cloud_resource_url
        handler.resource_transfer._normalize_cross_transfer_media_type = \
            handler._normalize_cross_transfer_media_type
        return handler

    def _source(self, *, share_transfer=None, file_query=None):
        return _provider(
            key="quark", name="夸克网盘",
            share_transfer=share_transfer, file_query=file_query,
        )

    def _file_item(self, **overrides):
        item = {
            "id": "fid1", "name": "05.mkv", "media_type": "电视剧",
            "size": 3239498038, "sha1": "A" * 40,
        }
        item.update(overrides)
        return item

    def _run_impl(self, handler, source, file_item):
        handler._resource_provider_for_url = lambda url: source
        migrate_handler_stubs(handler)
        handler.resource_transfer._resource_provider_for_url = \
            handler._resource_provider_for_url
        return handler.transfer_ops._transfer_file_impl(
            "https://pan.quark.cn/s/abc", file_item, "/转存", "05.mkv",
            source_sha1="A" * 40,
        )

    def test_cross_disabled_names_the_missing_piece(self):
        handler = self._handler(enabled=False)
        file_item = self._file_item()
        self.assertFalse(self._run_impl(handler, self._source(), file_item))
        reason = handler.transfer_ops._transfer_failure_reason("fid1")
        self.assertIn("无法跨盘转存", reason)
        self.assertIn("跨盘转存未启用", reason)

    def test_media_type_not_enabled_is_remembered(self):
        handler = self._handler()
        file_item = self._file_item(media_type="音乐")
        self.assertFalse(self._run_impl(handler, self._source(), file_item))
        reason = handler.transfer_ops._transfer_failure_reason("fid1")
        self.assertIn("媒体类型", reason)
        self.assertIn("未启用跨盘转存", reason)

    def test_share_staging_false_is_remembered(self):
        handler = self._handler()
        share_transfer = SimpleNamespace(
            transfer_file=MagicMock(return_value=False),
        )
        file_item = self._file_item()
        self.assertFalse(
            self._run_impl(
                handler, self._source(share_transfer=share_transfer), file_item,
            )
        )
        reason = handler.transfer_ops._transfer_failure_reason("fid1")
        self.assertIn("夸克网盘分享转存失败", reason)
        self.assertIn("未返回暂存文件", reason)

    def test_staged_file_invisible_is_remembered(self):
        handler = self._handler()
        share_transfer = SimpleNamespace(
            transfer_file=MagicMock(return_value=True),
        )
        file_query = SimpleNamespace(find_file=MagicMock(return_value=None))
        file_item = self._file_item()
        with patch("time.sleep"):
            self.assertFalse(
                self._run_impl(
                    handler,
                    self._source(
                        share_transfer=share_transfer, file_query=file_query,
                    ),
                    file_item,
                )
            )
        reason = handler.transfer_ops._transfer_failure_reason("fid1")
        self.assertIn("跨盘临时文件尚未可见", reason)
        self.assertIn("/staging/quark/05.mkv", reason)


class SameDriveMpOrganizeIdentityTests(unittest.TestCase):
    """P1 单文件同盘直存：触发成功时把 MP 整理身份写回 file_item（v1.12.6）。

    补 C 波留下的已知缺口：同盘单文件路径调了 trigger 却没把结果写回
    file_item，同盘重试走老定位。跨盘分支已在 A+B 波处理，这里只补同盘。
    """

    _INFO = {
        "src_path": "/转存/凡人修仙传 - S01E200 - 第200集.mkv",
        "src_storage": "local",
        "triggered_at": 1763270400.0,
        "target_dir": "/媒体库/剧集",
        "target_storage": "u115cs",
        "target_name": "剧集",
        "file_name": "凡人修仙传 - S01E200 - 第200集.mkv",
    }

    def _handler(self):
        handler = SyncHandler.__new__(SyncHandler)
        handler._cloud_drive = _provider(key="115", name="115网盘")
        handler._stop_requested = lambda: False
        handler._is_cloud_resource_url = lambda url: False
        # 本文件把 resources 同级模块也 mock 掉了，真实
        # _normalize_cross_transfer_media_type 是个恒真 MagicMock，
        # 会误进媒体类型分支；像 ImplSilentGapTests 一样钉成恒等。
        handler._normalize_cross_transfer_media_type = lambda mt: mt
        materialize_handler_fields(handler)
        migrate_handler_stubs(handler)
        handler.resource_transfer._is_cloud_resource_url = \
            handler._is_cloud_resource_url
        handler.resource_transfer._normalize_cross_transfer_media_type = \
            handler._normalize_cross_transfer_media_type
        return handler

    def _run_same_drive(self, handler, file_item, *, trigger_result, parent_task_id=""):
        object.__setattr__(
            handler, "trigger_mp_organize",
            MagicMock(return_value=trigger_result),
        )
        share_transfer = SimpleNamespace(
            transfer_file=MagicMock(return_value=True),
        )
        source = _provider(key="115", name="115网盘", share_transfer=share_transfer)
        handler._resource_provider_for_url = lambda url: source
        migrate_handler_stubs(handler)
        handler.resource_transfer._resource_provider_for_url = \
            handler._resource_provider_for_url
        handler.mp_organize.trigger_mp_organize = \
            handler.__dict__["trigger_mp_organize"]
        return handler.transfer_ops._transfer_file_impl(
            "https://115.com/s/abc", file_item, "/转存",
            "凡人修仙传 - S01E200 - 第200集.mkv",
            source_sha1="A" * 40, parent_task_id=parent_task_id,
            media={"media_type": "tv", "tmdb_id": 106449, "season": 1},
        )

    def test_trigger_success_writes_identity(self):
        """触发成功：MP 整理身份写进 file_item（Phase 4：登记表已删，
        不再另行登记，身份本身就是下载页推导“整理中”的依据）。"""
        handler = self._handler()
        file_item = {"id": "fid1", "name": "凡人修仙传 - S01E200 - 第200集.mkv"}
        result = self._run_same_drive(
            handler, file_item,
            trigger_result=(True, dict(self._INFO)),
            parent_task_id="subscribe:123",
        )
        self.assertTrue(result)
        self.assertEqual(file_item.get("mp_organize"), self._INFO)
        self.assertTrue(file_item.get("_mp_organized"))

    def test_trigger_decline_keeps_success_without_identity(self):
        handler = self._handler()
        file_item = {"id": "fid1", "name": "凡人修仙传 - S01E200 - 第200集.mkv"}
        result = self._run_same_drive(
            handler, file_item,
            trigger_result=(
                False, {"reason": "not_accepted", "message": "MP 整理未接受"},
            ),
            parent_task_id="subscribe:123",
        )
        self.assertTrue(result)
        self.assertNotIn("mp_organize", file_item)

    def test_trigger_success_without_parent_task_writes_identity(self):
        handler = self._handler()
        file_item = {"id": "fid1", "name": "凡人修仙传 - S01E200 - 第200集.mkv"}
        result = self._run_same_drive(
            handler, file_item,
            trigger_result=(True, dict(self._INFO)),
            parent_task_id="",
        )
        self.assertTrue(result)
        self.assertEqual(file_item.get("mp_organize"), self._INFO)


if __name__ == "__main__":
    unittest.main()
