"""3.1.6：插件主入口回归——点开插件应进失败记录首页，而非渠道管理页。

3.1.5 清理把主入口改错了：AppPage.vue 改成直接渲染 ChannelManager，
并删了 PluginWorkbench.vue、dashboard/HistoryTable.vue、
composables/usePageData.js，以及后端 runtime.py 里 6 个 history 处理器
与 registration.py 里 6 条 /history/* 路由。3.1.6 把它们恢复回来。

3.7.5：失败记录删除——上面恢复的失败记录表/数据层/后端接口全部删除
（见 test_csx_no_failure_records_3_7_5.py 的零残留断言）。本文件的
历史断言随之翻转：PluginWorkbench 不再挂失败记录表与 usePageData，
6 条 /history/* 路由与 6 个处理器（含 _retry_index_record_ids）在
v3 注册表里不再出现；留下的 /page_data（cli.py 仍调）与
/history/upgrade（洗版入口）仍在。主入口分流与渠道路由的断言不变。

本测试在 3.1.6 代码上必须失败（AppPage 不按 navKey 分流），
3.1.7 修复后通过。
"""

from __future__ import annotations

import os
import re
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

APP_PAGE = "frontend/cloudsubscribex/src/components/AppPage.vue"
APP_PAGE_CHANNELS = "frontend/cloudsubscribex/src/components/AppPageChannels.vue"
VITE_CONFIG = "frontend/cloudsubscribex/vite.config.js"
WORKBENCH = "frontend/cloudsubscribex/src/components/PluginWorkbench.vue"
HISTORY_TABLE = "frontend/cloudsubscribex/src/components/dashboard/HistoryTable.vue"
PAGE_DATA = "frontend/cloudsubscribex/src/composables/usePageData.js"
APP_PAGE_HISTORY = "frontend/cloudsubscribex/src/components/AppPageHistory.vue"
REGISTRATION = "plugins.v3/cloudsubscribex/core/api/registration.py"
RUNTIME = "plugins.v3/cloudsubscribex/core/api/runtime.py"

# 3.7.5 删掉的 6 条路由：(path, method, endpoint)。
DELETED_HISTORY_ROUTES = (
    ("/history/clear", "POST", "api_vue_clear_history"),
    ("/history/delete", "POST", "api_vue_delete_history"),
    ("/history/delete_batch", "POST", "api_vue_delete_history_batch"),
    ("/history/retry", "POST", "api_vue_retry_history"),
    ("/history/retry_batch", "POST", "api_vue_retry_history_batch"),
    ("/history/mark_success", "POST", "api_vue_mark_history_success"),
)

DELETED_HISTORY_HANDLERS = (
    "api_vue_clear_history",
    "api_vue_delete_history",
    "api_vue_delete_history_batch",
    "api_vue_retry_history",
    "api_vue_retry_history_batch",
    "api_vue_mark_history_success",
)


def _read(rel_path: str) -> str:
    with open(os.path.join(REPO_ROOT, rel_path), encoding="utf-8") as handle:
        return handle.read()


def _exists(rel_path: str) -> bool:
    return os.path.exists(os.path.join(REPO_ROOT, rel_path))


class TestPluginEntryPage(unittest.TestCase):
    def test_app_page_renders_workbench_by_default_channels_by_nav_key(self):
        # 3.1.7：主入口按 navKey 分流——缺省/main 进插件首页，
        # navKey=channels 进渠道管理；3.1.6 的“不含 ChannelManager”已翻转。
        source = _read(APP_PAGE)
        self.assertIn(
            'import PluginWorkbench from "./PluginWorkbench.vue"',
            source,
            "主入口 AppPage.vue 应 import PluginWorkbench",
        )
        self.assertIn(
            'import ChannelManager from "./dashboard/ChannelManager.vue"',
            source,
            "主入口 AppPage.vue 应 import ChannelManager 用于 navKey 分流",
        )
        self.assertIn("<PluginWorkbench", source, "主入口应渲染 PluginWorkbench")
        self.assertIn("<ChannelManager", source, "主入口应渲染 ChannelManager")
        self.assertRegex(
            source,
            r'''<ChannelManager\s+v-if="navKey === 'channels'"''',
            "ChannelManager 必须只在 navKey=channels 时渲染",
        )
        self.assertRegex(
            source,
            r"<PluginWorkbench\s+v-else",
            "PluginWorkbench 必须是 navKey 非 channels 时的默认分支",
        )

    def test_workbench_file_exists_and_history_files_deleted(self):
        # 3.7.5：PluginWorkbench 在，失败记录表文件（HistoryTable、
        # TabFailureTable、usePageData）已删。
        self.assertTrue(_exists(WORKBENCH), f"主入口文件缺失：{WORKBENCH}")
        for rel_path in (
            HISTORY_TABLE,
            PAGE_DATA,
            "frontend/cloudsubscribex/src/components/tabs/TabFailureTable.vue",
        ):
            self.assertFalse(
                _exists(rel_path), f"3.7.5 已删的文件不应存在：{rel_path}"
            )

    def test_workbench_mounts_no_history_table(self):
        # 3.7.5：PluginWorkbench 不再拉失败记录（useHistoryPageData 已删）、
        # 不按 stage 分流，四个页签不再挂 TabFailureTable。
        source = _read(WORKBENCH)
        for marker in (
            "useHistoryPageData",
            "usePageData",
            "TabFailureTable",
            "filterFailuresByTab",
        ):
            self.assertNotIn(marker, source, f"工作台不应再有失败记录接线：{marker}")
        for tab in ("SearchTab", "SubscribeTab", "DownloadTab", "OrganizeTab"):
            tab_source = _read(
                f"frontend/cloudsubscribex/src/components/tabs/{tab}.vue"
            )
            self.assertNotIn("<TabFailureTable", tab_source)

    def test_history_routes_removed(self):
        # 3.7.5：6 条 /history/* 失败记录路由在 v3 注册表里不再出现；
        # 留下的 /page_data（cli.py 仍调）与 /history/upgrade（洗版入口）仍在。
        source = _read(REGISTRATION)
        for path, method, endpoint in DELETED_HISTORY_ROUTES:
            pattern = re.compile(
                r'\{\s*"path":\s*"%s",\s*"endpoint":\s*self\.%s,\s*'
                r'"methods":\s*\["%s"\]'
                % (re.escape(path), re.escape(endpoint), method),
                re.DOTALL,
            )
            self.assertNotRegex(
                source, pattern, f"3.7.5 已删路由不应在册：{method} {path}"
            )
        self.assertIn('"path": "/page_data"', source)
        self.assertIn('"path": "/history/upgrade"', source)

    def test_history_handlers_removed(self):
        # 3.7.5：6 个失败记录处理器与重试索引换算辅助在 v3 runtime.py
        # 里不再出现；洗版入口 api_vue_upgrade_history 留着。
        source = _read(RUNTIME)
        self.assertNotIn(
            "def _retry_index_record_ids(", source, "重试索引换算辅助已随失败记录接口删除"
        )
        for handler in DELETED_HISTORY_HANDLERS:
            self.assertNotIn(
                f"def {handler}(", source, f"3.7.5 已删处理器不应在册：{handler}"
            )
        self.assertIn("def api_vue_upgrade_history(", source)

    def test_deleted_history_nav_page_not_restored(self):
        # 导航只留 channels 的要求不变：AppPageHistory.vue 不复活。
        self.assertFalse(
            _exists(APP_PAGE_HISTORY),
            "已删的 history 导航包装页 AppPageHistory.vue 不应恢复",
        )


class TestChannelsRoute(unittest.TestCase):
    """3.1.7：渠道路由回归——#/plugin-app/CloudSubscribeX/channels 应进
    渠道列表，而非插件首页。宿主按 nav_key 先试 ./AppPageChannels 再回退
    ./AppPage；两条路都必须指向 ChannelManager。"""

    def test_vite_exposes_app_page_channels(self):
        vite = _read(VITE_CONFIG)
        self.assertIn(
            '"./AppPageChannels": "./src/components/AppPageChannels.vue"',
            vite,
            "vite 必须暴露 ./AppPageChannels，宿主才有优先加载的目标",
        )

    def test_app_page_channels_renders_channel_manager(self):
        source = _read(APP_PAGE_CHANNELS)
        self.assertIn("ChannelManager", source)
        self.assertIn(':active="true"', source)

    def test_app_page_fallback_routes_channels_by_nav_key(self):
        # 宿主回退到 AppPage 时，AppPage 必须按 navKey 分流到渠道管理。
        source = _read(APP_PAGE)
        self.assertRegex(
            source,
            r'''<ChannelManager\s+v-if="navKey === 'channels'"''',
            "回退到 AppPage 时 navKey=channels 必须渲染 ChannelManager",
        )
        self.assertRegex(
            source,
            r"<PluginWorkbench\s+v-else",
            "回退到 AppPage 时非 channels 必须渲染 PluginWorkbench 首页",
        )


if __name__ == "__main__":
    unittest.main()
