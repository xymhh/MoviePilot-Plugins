"""Phase 5（v1.19.0）：SyncHandler 显式组合的回归测试。

删掉 ``SyncHandler.__getattr__`` + ``resolve_component`` 的隐式解析后：
- 29 个职责组件以 COMPONENT_FIELDS 的具名服务字段持有（v1.29.7 加 funnel；v1.31.0 加 strm_duplicates；v1.31.6 加 recyclebin_restore）；
- 插件宿主与 core/api、core/hook 经 ``self._sync_handler`` 调用的 35 个
  组件方法，由 SyncHandler 上的显式转发方法承接（调用方不用改）；
- 组件间调用走 ``self.<字段>.<方法>``（组件内走 ``self._owner.<字段>.<方法>``）；
- ``_effective_mediainfo`` 的重名按调用点分流：MpOrganizeMixin 内用本类版本，
  其余位置用 SyncNamingService 版本。
"""

from __future__ import annotations

import os
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock

from plugin_env import (
    ensure_package,
    install_app_mocks,
    install_core_delegation,
    install_real_ttl_cache,
    load_module,
    stub_component_method,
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


install_app_mocks("app.helper.browser")

install_app_mocks("app.db.models.downloadhistory")

install_app_mocks("app.db.downloadhistory_oper")

install_app_mocks("app.utils.string")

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
install_real_ttl_cache()
ensure_package("cloudsubscribex.core.sync_pause").is_paused = lambda *a, **k: False

_service_module = load_module(
    "cloudsubscribex.subscribe.engine.service",
    "plugins.v3/cloudsubscribex/subscribe/engine/service.py",
)
SyncHandler = _service_module.SyncHandler

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

EXPECTED_FIELDS = {
    "movie", "television", "history_cleanup", "history_retry",
    "transfer_details", "media_targets", "file_matching", "postprocess",
    "upgrade_baseline", "upgrade_rule_scoring", "episode_dedup",
    "landed_verify", "resource_transfer", "subtitles", "upgrade",
    "pt_upgrade", "metadata", "naming", "notifications", "subscribe_flow",
    "platform_history", "media_refresh", "mp_organize",
    "transfer_ops", "history_backfill", "strm_duplicates",
    "recyclebin_restore",
}

# （转发方法，具名服务字段，组件类名，调用参数）
# 只选本用例里真实加载的组件（media_refresh）；其余转发由全量套件覆盖。
FORWARDERS = (
    ("begin_notification_batch", "media_refresh", "MediaRefreshMixin", ()),
    ("finish_notification_batch", "media_refresh", "MediaRefreshMixin", ()),
    (
        "update_notification_config",
        "media_refresh",
        "MediaRefreshMixin",
        (True, "x", True, ["emby"], "{}", 0, False),
    ),
)


class ExplicitCompositionTests(unittest.TestCase):
    def test_no_implicit_getattr_on_sync_handler(self):
        self.assertNotIn("__getattr__", vars(SyncHandler))
        source = open(
            os.path.join(REPO_ROOT, "plugins.v3/cloudsubscribex/subscribe/engine/service.py"),
            encoding="utf-8",
        ).read()
        # 注释里仍会提到 resolve_component（说明删掉了它）；只断言代码里没有
        # 导入与调用。
        self.assertNotIn("resolve_component,", source)
        self.assertNotRegex(source, r"resolve_component\s*\(")

    def test_component_fields_cover_all_services(self):
        # 本用例里其余组件被 Mock 顶替，只断言字段名集合与个数；
        # “是真实类”由 test_component_wiring 与全量套件覆盖。
        fields = dict(_service_module.COMPONENT_FIELDS)
        self.assertEqual(set(fields), EXPECTED_FIELDS)
        self.assertEqual(len(_service_module.COMPONENT_FIELDS), 27)
        for field_name, component_type in _service_module.COMPONENT_FIELDS:
            self.assertIsNotNone(component_type, field_name)

    def test_forwarders_delegate_to_named_fields(self):
        handler = SyncHandler.__new__(SyncHandler)
        handler._plugin = SimpleNamespace()
        for method_name, field_name, class_name, args in FORWARDERS:
            component_type = next(
                cls for f, cls in _service_module.COMPONENT_FIELDS if f == field_name
            )
            self.assertEqual(component_type.__name__, class_name)
            stub = MagicMock(return_value=f"ok-{method_name}")
            stub_component_method(handler, component_type, method_name, stub)
            self.assertIs(getattr(handler, field_name)._owner, handler)
            result = getattr(handler, method_name)(*args)
            self.assertEqual(result, f"ok-{method_name}")
            stub.assert_called_once_with(*args)

    def test_effective_mediainfo_split_by_callsite(self):
        """重名方法按调用点分流：mp_organize 用本类版本，其余用 naming 版本。"""
        sync_root = os.path.join(
            REPO_ROOT, "plugins.v3/cloudsubscribex/subscribe/engine",
        )
        mp_source = open(
            os.path.join(REPO_ROOT, "plugins.v3/cloudsubscribex/library/mp_organize.py"),
            encoding="utf-8",
        ).read()
        self.assertIn("self._effective_mediainfo(", mp_source)
        self.assertNotIn("self._owner.naming._effective_mediainfo(", mp_source)
        details_source = open(
            os.path.join(sync_root, "transfer_details.py"), encoding="utf-8",
        ).read()
        self.assertIn("self._owner.naming._effective_mediainfo(", details_source)
        self.assertNotIn("self._effective_mediainfo(", details_source)


if __name__ == "__main__":
    unittest.main()
