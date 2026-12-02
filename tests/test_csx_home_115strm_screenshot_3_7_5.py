"""3.7.5：首页按 115STRM 首页真机截图逐项对照重排（只做首页）。

只做静态断言（读源码文本），不启动构建、不碰线上实例：

参考图：~/workspace/user/files/1000010706_0_gq3v.jpg（115STRM 首页），
对照笔记：~/workspace/goals/moviepilot-plugin-development/files/csx-3.7.4-115strm-visual.md。

截图逐项对照：
1. 顶栏：标题 + 已启用徽标 + 刷新状态按钮 + 配置中心按钮；删副文
   “统一管理订阅搜索、资源转存与运行记录”与 v3.7.4/就绪两个 chip。
2. 账号卡宽左 + 系统状态卡窄右并排（md 7/5，3.7.3 比例不变）。
3. 功能配置概览卡一张：七个模块格子统一样式（图标 + 名称 + 状态 chip），
   头上写“已启用 n / 7”；格子点进对应页签独立视图（复用现有接线）。
   “已启用 n / 7”的定义：模块算已启用当且仅当它的页签分组里至少有
   一个开关是开的——口径与 Config.vue 的 sectionSwitchCounts 完全一致
   （字段 type === "switch" 且当前配置值为真），只把统计对象从设置弹窗
   的 6 个分组换成七模块页签（tabFields.js 的 TAB_LAYOUT 与设置共用
   同一批字段定义，不复制、不新增口径）；未就绪时不显示数字。
4. 历史卡一张干净列表（最近转存，只读：行 + 查看全部 + 刷新，无搜索 /
   批量 / 复选框 / 分页），复用现有 HistoryTable 数据源。
5. 底部一排快捷按钮（静态行，不是 fixed Dock）：立即搜索 / 重试失败 /
   智能体检 / 清理缓存 4 个（从现有操作里挑，不全堆）。
6. 统计 / 进行中任务保留数据，并成紧凑行（3.7.4 的做法），不要各占一张大卡片。

保留（3.7.2/3.7.3/3.7.4，一行不许回退）：
- 仪表盘单屏 + 七页签独立视图、配置区空白根因修复（两条 :deep 覆盖）、
  窄屏 gutter（桌面 16px、≤959px 12px）；429 字段不动；版本号不动（3.7.4）。
- plain-Vuetify 组件复用，不重造；不带回苹果风视觉；不抄固定 Dock。

运行：``cd <repo> && python -m unittest tests.test_csx_home_115strm_screenshot_3_7_5 -v``
"""

from __future__ import annotations

import json
import os
import re
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(REPO_ROOT, "frontend", "cloudsubscribex", "src")
COMPONENTS = os.path.join(SRC, "components")
DASHBOARD_DIR = os.path.join(COMPONENTS, "dashboard")
VERSION_PY = os.path.join(
    REPO_ROOT, "plugins.v3", "cloudsubscribex", "version.py"
)

WORKBENCH = os.path.join(COMPONENTS, "PluginWorkbench.vue")
DASHBOARD_PAGE = os.path.join(DASHBOARD_DIR, "DashboardPage.vue")
ACCOUNT_CARD = os.path.join(DASHBOARD_DIR, "AccountCard.vue")
SYSTEM_STATUS_CARD = os.path.join(DASHBOARD_DIR, "SystemStatusCard.vue")
MODULE_NAV_CARD = os.path.join(DASHBOARD_DIR, "ModuleNavCard.vue")
STATS_GRID = os.path.join(DASHBOARD_DIR, "StatsGrid.vue")
RUNTIME_CARD = os.path.join(DASHBOARD_DIR, "RuntimeCard.vue")
HISTORY_TABLE = os.path.join(DASHBOARD_DIR, "HistoryTable.vue")
CONFIG_VUE = os.path.join(COMPONENTS, "Config.vue")

HOME_FILES = (
    WORKBENCH,
    DASHBOARD_PAGE,
    ACCOUNT_CARD,
    SYSTEM_STATUS_CARD,
    MODULE_NAV_CARD,
    STATS_GRID,
    RUNTIME_CARD,
    HISTORY_TABLE,
)


def _read(path: str) -> str:
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def _style_text(source: str) -> str:
    bodies = re.findall(r"<style([^>]*)>(.*?)</style>", source, flags=re.DOTALL)
    return "\n".join(body for _attrs, body in bodies)


def _template(source: str) -> str:
    return re.sub(
        r"<!--.*?-->", "", source.split("<script")[0], flags=re.DOTALL
    )


class TestTopBar(unittest.TestCase):
    """截图项 1：顶栏 = 标题 + 已启用徽标 + 刷新状态 + 配置中心；删副文与版本/就绪 chip。"""

    def test_subtitle_and_version_and_ready_chips_are_gone(self):
        workbench = _read(WORKBENCH)
        # 3.7.4 真机验证确认的残留：副文、版本 chip、就绪 chip 全部删掉。
        self.assertNotIn("统一管理订阅搜索、资源转存与运行记录", workbench)
        self.assertNotIn("runtimeSummary", workbench)
        self.assertNotIn("currentVersion", workbench)
        self.assertNotIn("version-chip", workbench)
        self.assertNotIn("v{{ currentVersion }}", workbench)
        template = _template(workbench)
        self.assertNotIn("就绪", template)
        self.assertNotIn("同步中", template)

    def test_top_bar_has_enabled_badge_refresh_and_config_center(self):
        template = _template(_read(WORKBENCH))
        self.assertIn("网盘订阅助手", template, "顶栏标题保留")
        self.assertIn("已启用", template, "顶栏应有已启用徽标")
        self.assertIn("enabled-chip", template)
        self.assertIn("刷新状态", template, "顶栏应有刷新状态按钮")
        self.assertIn("@click=\"refreshTopBar\"", template)
        self.assertIn("配置中心", template, "设置按钮改名配置中心（点开设置）")
        self.assertIn("@click=\"openConfig\"", template)

    def test_refresh_button_refreshes_dashboard_or_current_tab(self):
        workbench = _read(WORKBENCH)
        self.assertIn("dashboardRef", workbench, "刷新状态要调到仪表盘的 refreshAll")
        self.assertIn("refreshAll", workbench)
        self.assertIn("defineExpose({ refreshAll, refreshing })", _read(DASHBOARD_PAGE))
        self.assertIn("void loadPage()", workbench, "非仪表盘页签时刷新当前页")


class TestAccountAndStatusSideBySide(unittest.TestCase):
    """截图项 2：账号卡宽左 + 系统状态卡窄右并排（md 7/5）。"""

    def test_account_7_and_status_5_side_by_side(self):
        template = _template(_read(DASHBOARD_PAGE))
        self.assertIn('<v-col cols="12" md="7"', template)
        self.assertIn('<v-col cols="12" md="5"', template)
        self.assertIn("<AccountCard", template)
        self.assertIn("<SystemStatusCard", template)
        # 账号在前（宽左）、状态在后（窄右），顺序不能反。
        self.assertLess(
            template.index("<AccountCard"), template.index("<SystemStatusCard")
        )


class TestModuleOverviewCard(unittest.TestCase):
    """截图项 3：功能配置概览卡一张，七格子统一样式，头上“已启用 n / 7”。"""

    def test_card_title_is_function_overview_with_enabled_count_chip(self):
        template = _template(_read(MODULE_NAV_CARD))
        self.assertIn("功能配置概览", template)
        self.assertNotIn("七个模块", template)
        self.assertIn("已启用 {{ enabledCount }} / {{ items.length }}", template)
        self.assertIn("enabledCount", _read(MODULE_NAV_CARD))

    def test_enabled_count_definition_matches_section_switch_counts(self):
        # 口径：与 Config.vue sectionSwitchCounts 同一公式（switch 且值为真），
        # 只把统计对象换成七模块页签分组；模块已启用 ⟺ 计数 > 0；未就绪返回 null。
        workbench = _read(WORKBENCH)
        self.assertIn("moduleSwitchCounts", workbench)
        self.assertIn("moduleCountsReady", workbench)
        self.assertIn('field?.type === "switch" && field?.key && tabConfig[field.key]', workbench)
        self.assertIn("tabSections.value", workbench, "统计对象是七模块页签分组（TAB_LAYOUT）")
        self.assertIn("createTabSections(tabOptions, tabConfig)", workbench)
        page = _read(DASHBOARD_PAGE)
        self.assertIn("enabledModuleCount", page)
        self.assertIn("Number(counts[tab.value] || 0) > 0 ? 1 : 0", page)
        self.assertIn("if (!props.moduleCountsReady) return null", page)

    def test_seven_tiles_uniform_and_navigating(self):
        page = _read(DASHBOARD_PAGE)
        self.assertEqual(len(re.findall(r'\{ value: "(search|subscribe|download|organize|strm|drive|channels)"', page)), 7)
        self.assertIn(":enabled-count=\"enabledModuleCount\"", page)
        tile = _template(_read(MODULE_NAV_CARD))
        self.assertIn(":icon=\"item.icon\"", tile, "格子有图标")
        self.assertIn("module-nav-tile-title", tile, "格子有名称")
        self.assertIn("countText", tile, "格子有状态 chip")
        self.assertIn("@click=\"emit('navigate', item.value)\"", tile, "格子点进对应页签独立视图")
        self.assertIn("@navigate=\"navTo\"", _template(page), "复用现有导航接线")

    def test_tile_chips_stay_neutral(self):
        # 3.7.4 D23：计数 chip 统一中性色，不因加“已启用 n / 7”带回多色。
        self.assertIn('countColor: "default"', _read(DASHBOARD_PAGE))


class TestHistoryCleanList(unittest.TestCase):
    """截图项 4：历史卡一张干净列表（只读：行 + 查看全部 + 刷新）。"""

    def test_history_card_has_view_all_and_refresh_only(self):
        template = _template(_read(DASHBOARD_PAGE))
        self.assertIn("最近转存", template)
        self.assertIn("查看全部", template)
        self.assertIn("mdi-refresh", template, "历史卡头应有刷新按钮（D28：查看全部 + 刷新）")
        self.assertIn("read-only", template, "首页 HistoryTable 应传 read-only")
        self.assertIn(":items=\"recentHistory\"", template, "复用现有 HistoryTable 数据源（前 5 条）")

    def test_readonly_list_has_no_search_batch_checkbox_or_pagination(self):
        # 3.7.4 已做只读化，这里钉住不回退：只读分支里没有搜索/批量/复选框/分页。
        table = _read(HISTORY_TABLE)
        readonly = table.split("history-readonly-list", 1)[1].split("history-toolbar", 1)[0]
        for gone in ("v-checkbox-btn", "v-pagination", "history-search", "v-text-field", "v-data-table-server"):
            self.assertNotIn(gone, readonly, f"只读历史列表不得有 {gone}")
        for gone in ("@query-change", "@clear", "@retry-failed", "@retry-selected", "@mark-success", "@delete-records"):
            self.assertNotIn(gone, _read(DASHBOARD_PAGE), f"首页不得再接工作台操作：{gone}")


class TestQuickActionRow(unittest.TestCase):
    """截图项 5：底部一排快捷按钮（静态行，不是 fixed Dock），4 个常用操作。"""

    def test_quick_row_exists_with_four_common_actions(self):
        template = _template(_read(DASHBOARD_PAGE))
        self.assertIn("dashboard-quick-row", template)
        self.assertIn("立即搜索", template)
        self.assertIn("重试失败", template)
        self.assertIn("智能体检", template)
        self.assertIn("清理缓存", template)

    def test_quick_row_is_static_not_fixed_dock(self):
        page = _read(DASHBOARD_PAGE)
        style = _style_text(page)
        self.assertIn(".dashboard-quick-row", style)
        self.assertIn("display: flex", style)
        # 快捷行自己的样式块里不得有任何 position（静态行，随页面滚动）。
        quick_block = style.split(".dashboard-quick-row", 1)[1].split("}", 1)[0]
        self.assertNotIn("position:", quick_block, "快捷行不得是 fixed Dock 或 sticky")
        self.assertNotIn("position: fixed", page, "首页不得带回 fixed 元素")

    def test_quick_actions_reuse_existing_wiring(self):
        page = _read(DASHBOARD_PAGE)
        # 立即搜索：工作台确认框；清理缓存：工作台清理缓存弹窗；智能体检：进网盘驱动页。
        self.assertIn('emit(\'immediate-search\')', page)
        self.assertIn('emit(\'open-cache\')', page)
        self.assertIn('@open-cache="cacheVisible = true"', _read(WORKBENCH))
        self.assertIn('@immediate-search="openImmediateSearchConfirm"', _read(WORKBENCH))
        self.assertIn("navTo('drive')", page, "智能体检进网盘驱动页（体检卡片在该页）")
        # 重试失败：与工作台同一后端接口 history/retry_batch、同一单次 20 条分批。
        self.assertIn("history/retry_batch", page)
        self.assertIn("RETRY_BATCH_CHUNK_SIZE = 20", page)
        self.assertIn("confirmRetryFailedRecent", page)

    def test_quick_row_buttons_are_uniform_outlined_44px(self):
        style = _style_text(_read(DASHBOARD_PAGE))
        self.assertIn("min-height: 44px", style)
        self.assertIn("border-radius: 12px", style)
        template = _template(_read(DASHBOARD_PAGE))
        self.assertEqual(template.count("dashboard-quick-btn"), 4, "快捷行应正好 4 个按钮，不全堆")


class TestStatsAndRuntimeCompactRows(unittest.TestCase):
    """截图项 6：统计 / 进行中任务保留数据，并成紧凑行（3.7.4 的做法）。"""

    def test_stats_and_runtime_data_all_kept(self):
        page = _read(DASHBOARD_PAGE)
        for marker in ("<StatsGrid", "<RuntimeCard", "overview.stats", "activeTaskCount", "recent_history", "loadOverview()"):
            self.assertIn(marker, page, f"首页数据不得丢：{marker}")

    def test_stats_are_bare_compact_rows_not_a_big_card(self):
        template = _template(_read(DASHBOARD_PAGE))
        stats_pos = template.index("<StatsGrid")
        # StatsGrid 前后没有给它包一层 csx-card（3.7.4：裸紧凑数值行）。
        window = template[max(0, stats_pos - 400):stats_pos]
        self.assertNotIn("csx-card", window, "统计行不得再包进一张大卡片")
        style = _style_text(_read(STATS_GRID))
        self.assertIn("min-height: 44px", style, "统计数值行应是 44px 紧凑行")

    def test_runtime_rows_stay_compact_44px(self):
        style = _style_text(_read(RUNTIME_CARD))
        self.assertIn("min-height: 44px", style, "进行中任务行应是 44px 紧凑行")


class TestKeptBehavior375(unittest.TestCase):
    """保留：单屏仪表盘 + 七页签独立视图、配置区空白修复、3.7.3 gutter、版本不动。"""

    def test_dashboard_tab_first_and_default_unchanged(self):
        template = _template(_read(WORKBENCH))
        values = re.findall(r'<v-tab value="([^"]+)">', template)
        self.assertEqual(
            values,
            ["dashboard", "search", "subscribe", "download", "organize", "strm", "drive", "channels"],
            "页签栏首位仍是仪表盘，其余七页签顺序不动",
        )

    def test_config_area_root_cause_fix_untouched(self):
        style = _style_text(_read(WORKBENCH))
        self.assertIn(".workspace-pane :deep(.config-tab-content)", style)
        self.assertIn(".workspace-pane :deep(.config-section-scroll)", style)
        self.assertIn("height: auto", style)
        self.assertIn("overflow: visible", style)
        self.assertIn("flex: 0 0 auto", style)

    def test_narrow_gutters_kept(self):
        style = _style_text(_read(DASHBOARD_PAGE))
        self.assertIn("max-width: 1280px", style)
        self.assertIn("padding: 16px 16px 24px", style)
        self.assertIn("padding: 12px 12px 20px", style)

    def test_no_new_global_css_and_no_apple_style(self):
        for path in HOME_FILES:
            source = _read(path)
            for attrs, _body in re.findall(
                r"<style([^>]*)>(.*?)</style>", source, flags=re.DOTALL
            ):
                self.assertIn("scoped", attrs, f"{os.path.basename(path)} 的 <style> 必须 scoped")
            self.assertNotIn(":global(", source, f"{os.path.basename(path)} 不得新增 :global 规则")
        for path in (DASHBOARD_PAGE, MODULE_NAV_CARD):
            for banned in ("AppleBentoCard", "apple-theme", "aurora", "position: fixed"):
                self.assertNotIn(banned, _read(path), f"{os.path.basename(path)} 不得带回 {banned}")
        # 工作台另有复制到剪贴板的临时 textarea（input.style.position = "fixed"，
        # 不在模板/样式里），只查它的模板与样式。
        workbench_text = _template(_read(WORKBENCH)) + _style_text(_read(WORKBENCH))
        for banned in ("AppleBentoCard", "apple-theme", "aurora", "position: fixed"):
            self.assertNotIn(banned, workbench_text, f"PluginWorkbench.vue 不得带回 {banned}")

    def test_version_still_3_7_4(self):
        # 升版由协调员统一做；本分支不动 version.py / package.v3.json。
        version_py = _read(VERSION_PY)
        self.assertIn('VERSION = "3.7.4"', version_py)
        with open(os.path.join(REPO_ROOT, "package.v3.json"), encoding="utf-8") as handle:
            package = json.load(handle)
        self.assertEqual(package["CloudSubscribeX"]["version"], "3.7.4")


if __name__ == "__main__":
    unittest.main()
