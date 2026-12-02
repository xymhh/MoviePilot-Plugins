"""3.1.6：插件主入口回归——点开插件应进失败记录首页，而非渠道管理页。

3.1.5 清理把主入口改错了：AppPage.vue 改成直接渲染 ChannelManager，
并删了 PluginWorkbench.vue、dashboard/HistoryTable.vue、
composables/usePageData.js，以及后端 runtime.py 里 6 个 history 处理器
与 registration.py 里 6 条 /history/* 路由。3.1.6 把它们恢复回来。

3.1.7：渠道路由回归——宿主按 nav_key 先试 ./AppPage{Channels} 再回退
./AppPage；真机上回退到 AppPage 时 AppPage 不分流，渠道路由也显示首页。
修复：AppPage.vue 按 navKey 分流（channels → ChannelManager，
其余 → PluginWorkbench），与 ./AppPageChannels 暴露并存。本文件只做
源码级断言（不加载插件本体）：

1. 主入口 AppPage.vue 默认渲染 PluginWorkbench，navKey=channels 时
   渲染 ChannelManager（3.1.6 的“不含 ChannelManager”断言已随之翻转）；
2. PluginWorkbench.vue、HistoryTable.vue、usePageData.js 三个文件存在，
   且 PluginWorkbench 仍用 useHistoryPageData 拉失败记录、
   按 stage 分流给四个页签的 TabFailureTable（#46 §6，失败记录不再
   单独成页；HistoryTable 本体由 TabFailureTable 挂载）；
3. v3 registration.py 里 6 条 /history/* 路由在册（路径 + 方法 + 处理器
   与恢复前一致），v3 runtime.py 里 6 个处理器与 _retry_index_record_ids
   在册；
4. 导航仍只留 channels：已删的 AppPageHistory.vue 不复活；
5. 渠道路由：vite 仍暴露 ./AppPageChannels，AppPageChannels.vue 仍渲染
   ChannelManager。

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

# 恢复的 6 条路由：(path, method, endpoint)。
HISTORY_ROUTES = (
    ("/history/clear", "POST", "api_vue_clear_history"),
    ("/history/delete", "POST", "api_vue_delete_history"),
    ("/history/delete_batch", "POST", "api_vue_delete_history_batch"),
    ("/history/retry", "POST", "api_vue_retry_history"),
    ("/history/retry_batch", "POST", "api_vue_retry_history_batch"),
    ("/history/mark_success", "POST", "api_vue_mark_history_success"),
)

HISTORY_HANDLERS = (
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
        # 3.1.7：主入口按 navKey 分流——缺省/main 进失败记录首页，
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

    def test_workbench_and_history_files_exist(self):
        for rel_path in (WORKBENCH, HISTORY_TABLE, PAGE_DATA):
            self.assertTrue(_exists(rel_path), f"恢复文件缺失：{rel_path}")

    def test_workbench_mounts_history_table_and_page_data(self):
        source = _read(WORKBENCH)
        # #46 §6：HistoryTable 本体由四个页签的 TabFailureTable 挂载，
        # PluginWorkbench 只负责拉数据（useHistoryPageData）与按 stage 分流。
        self.assertIn(
            'import {useHistoryPageData} from "../composables/usePageData.js"',
            source,
        )
        self.assertIn("useHistoryPageData", source)
        self.assertIn("filterFailuresByTab", source)
        for tab in ("SearchTab", "SubscribeTab", "DownloadTab", "OrganizeTab"):
            tab_source = _read(
                f"frontend/cloudsubscribex/src/components/tabs/{tab}.vue"
            )
            self.assertIn("<TabFailureTable", tab_source)
        failure_table = _read(
            "frontend/cloudsubscribex/src/components/tabs/TabFailureTable.vue"
        )
        self.assertIn(
            'import HistoryTable from "../dashboard/HistoryTable.vue"',
            failure_table,
        )
        self.assertIn("<HistoryTable", failure_table)

    def test_history_routes_registered(self):
        source = _read(REGISTRATION)
        for path, method, endpoint in HISTORY_ROUTES:
            pattern = re.compile(
                r'\{\s*"path":\s*"%s",\s*"endpoint":\s*self\.%s,\s*'
                r'"methods":\s*\["%s"\]'
                % (re.escape(path), re.escape(endpoint), method),
                re.DOTALL,
            )
            self.assertRegex(
                source, pattern, f"路由缺失：{method} {path} -> {endpoint}"
            )

    def test_history_handlers_implemented(self):
        source = _read(RUNTIME)
        self.assertIn(
            "def _retry_index_record_ids(", source, "重试索引换算辅助缺失"
        )
        for handler in HISTORY_HANDLERS:
            self.assertIn(
                f"def {handler}(", source, f"后端处理器缺失：{handler}"
            )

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
