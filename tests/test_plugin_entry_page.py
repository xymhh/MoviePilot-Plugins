"""3.1.6：插件主入口回归——点开插件应进失败记录首页，而非渠道管理页。

3.1.5 清理把主入口改错了：AppPage.vue 改成直接渲染 ChannelManager，
并删了 PluginWorkbench.vue、dashboard/HistoryTable.vue、
composables/usePageData.js，以及后端 runtime.py 里 6 个 history 处理器
与 registration.py 里 6 条 /history/* 路由。3.1.6 把它们恢复回来。

本文件只做源码级断言（不加载插件本体）：

1. 主入口 AppPage.vue import 并渲染 PluginWorkbench，且不含 ChannelManager；
2. PluginWorkbench.vue、HistoryTable.vue、usePageData.js 三个文件存在，
   且 PluginWorkbench 仍挂载 HistoryTable 并用 useHistoryPageData；
3. v3 registration.py 里 6 条 /history/* 路由在册（路径 + 方法 + 处理器
   与恢复前一致），v3 runtime.py 里 6 个处理器与 _retry_index_record_ids
   在册；
4. 导航仍只留 channels：已删的 AppPageHistory.vue 不复活。

本测试在 3.1.5 代码上必须失败（主入口是渠道页、文件与路由缺失），
3.1.6 恢复后通过。
"""

from __future__ import annotations

import os
import re
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

APP_PAGE = "frontend/cloudsubscribex/src/components/AppPage.vue"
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
    def test_app_page_renders_workbench_not_channels(self):
        source = _read(APP_PAGE)
        self.assertIn(
            'import PluginWorkbench from "./PluginWorkbench.vue"',
            source,
            "主入口 AppPage.vue 应 import PluginWorkbench",
        )
        self.assertIn("<PluginWorkbench", source, "主入口应渲染 PluginWorkbench")
        self.assertNotIn(
            "ChannelManager", source, "主入口不应再直接渲染渠道管理页"
        )

    def test_workbench_and_history_files_exist(self):
        for rel_path in (WORKBENCH, HISTORY_TABLE, PAGE_DATA):
            self.assertTrue(_exists(rel_path), f"恢复文件缺失：{rel_path}")

    def test_workbench_mounts_history_table_and_page_data(self):
        source = _read(WORKBENCH)
        self.assertIn(
            'import HistoryTable from "./dashboard/HistoryTable.vue"',
            source,
        )
        self.assertIn("<HistoryTable", source)
        self.assertIn(
            'import {useHistoryPageData} from "../composables/usePageData.js"',
            source,
        )
        self.assertIn("useHistoryPageData", source)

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


if __name__ == "__main__":
    unittest.main()
