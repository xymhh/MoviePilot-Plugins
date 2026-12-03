"""3.7.6：Howard 手机验 3.7.5——首页窄屏留白与格子丑。

只做静态断言（读源码文本），不启动构建、不碰线上实例。

改动（本文件只断言已做的）：
1. 窄屏留白根因修复：首行 v-row/v-col 删掉，改普通 flex div，关键间距
   全部写死在 scoped 样式里，不再依赖宿主 Vuetify 默认值；窄屏顶边
   20px（容器 12px + 首行 margin-top 8px）、行间 16px。
2. 频道与渠道摘要卡删除，summary 加载代码一并删除。
3. 格子去全部数字徽标，只展示启用状态（图标 + 名称 + 已启用/未启用），
   未就绪时中性占位 "—"；ModuleNavCard props 从 countText/countColor
   改成 enabled 布尔；"已启用 n / 7" 卡头 chip 保留。
4. 底部快捷行加「配置中心」（新 emit open-config）；进行中任务卡头加
   条件渲染的「停止全部」按钮（新 emit stop-all）。

根因（实测 3.7.5 手机截图，390 CSS px）：顶栏底到账号卡顶只有约 8px，
而设计链应给容器 padding-top 12px + v-col 顶槽宽 12px = 24px——v-col
的 12px 顶槽宽在真实渲染里没落到实处；横向卡片落在约 13px，是因为
v-row 横向 -12px 负边距与 v-col 12px 槽宽恰好抵消。生产构建不带
vu-etify/styles（vite.config 把 "vuetify/styles" 设 shared generate:
false，node_modules/vuetify 来的整棵 CSS 由 postcss 清空），网格与
v-card-text 的默认间距全靠宿主 MP 的 Vuetify 版本/挂载方式——一对全靠
宿主的数，哪边一变就贴边或内缩；.workspace-dashboard/.workspace-body
包裹层本身没有 padding，留白只能由本页自己保证。

运行：``cd <repo> && python -m unittest tests.test_csx_home_mobile_3_7_6 -v``
"""

from __future__ import annotations

import os
import re
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(REPO_ROOT, "frontend", "cloudsubscribex", "src")
COMPONENTS = os.path.join(SRC, "components")
DASHBOARD_DIR = os.path.join(COMPONENTS, "dashboard")

DASHBOARD_PAGE = os.path.join(DASHBOARD_DIR, "DashboardPage.vue")
MODULE_NAV_CARD = os.path.join(DASHBOARD_DIR, "ModuleNavCard.vue")
WORKBENCH = os.path.join(COMPONENTS, "PluginWorkbench.vue")
CHANNEL_MANAGER = os.path.join(DASHBOARD_DIR, "ChannelManager.vue")

HOME_TWO_FILES = (DASHBOARD_PAGE, MODULE_NAV_CARD)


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


def _media_block(style: str, query: str) -> str:
    """取 style 里 @media (<query>) { ... } 的块内容（花括号配对截取）。"""
    start = style.find(f"@media ({query})")
    assert start != -1, f"样式里应有 @media ({query})"
    open_brace = style.find("{", start)
    depth = 0
    for index in range(open_brace, len(style)):
        if style[index] == "{":
            depth += 1
        elif style[index] == "}":
            depth -= 1
            if depth == 0:
                return style[open_brace + 1 : index]
    raise AssertionError(f"@media ({query}) 花括号未闭合")


class TestNarrowGutterRootCause376(unittest.TestCase):
    """1. 窄屏留白根因修复：首行不再经过 v-row/v-col，关键间距写死。"""

    def test_no_v_row_or_v_col_on_dashboard(self):
        # 根因：v-row 横向 -12px 负边距与 v-col 12px 槽宽全是宿主默认值，
        # 生产构建不带 vuetify/styles，窄屏实测顶边只剩约 8px（设计链 24px）。
        # 首行改普通 flex div，模板里不得再有 v-row/v-col。
        template = _template(_read(DASHBOARD_PAGE))
        self.assertNotIn("<v-row", template, "首页首行不得再用 v-row（宿主负边距）")
        self.assertNotIn("<v-col", template, "首页首行不得再用 v-col（宿主槽宽）")
        self.assertNotIn("dashboard-page__tg", template)
        self.assertNotIn('md="7"', template)
        self.assertNotIn('md="5"', template)

    def test_top_row_is_plain_flex_with_dead_spacing(self):
        # 7/5 分栏比、边距、gap 全部写死在 scoped 样式里；≤959px 上下堆叠。
        style = _style_text(_read(DASHBOARD_PAGE))
        self.assertIn(".dashboard-top-row", style)
        self.assertIn("display: flex", style)
        self.assertIn(".dashboard-top-col--main", style)
        self.assertIn("flex: 7 1 0", style, "账户列仍是 7 份")
        self.assertIn(".dashboard-top-col--side", style)
        self.assertIn("flex: 5 1 0", style, "系统状态列仍是 5 份")
        row_match = re.search(r"\.dashboard-top-row\s*\{([^}]*)\}", style)
        self.assertIsNotNone(row_match, "样式里应有 .dashboard-top-row 规则")
        row_block = row_match.group(1)
        for dead in ("margin-top: 0", "margin-bottom: 0", "margin-left: 0", "margin-right: 0"):
            self.assertIn(dead, row_block, f"首行边距应写死：{dead}")
        self.assertIn("gap: 14px", row_block, "首行桌面 gap 仍是 14px")
        narrow = _media_block(style, "max-width: 959px")
        self.assertIn("flex-direction: column", narrow, "≤959px 首行应上下堆叠")
        self.assertIn("margin-top: 8px", narrow, "窄屏首行 margin-top 8px，顶边共 12+8=20px")

    def test_container_gutters_and_row_gap_kept_on_desktop(self):
        # 桌面 16px 上限不动、最大宽 1280 不动、行间 14px 基值不动。
        style = _style_text(_read(DASHBOARD_PAGE))
        self.assertIn("max-width: 1280px", style)
        self.assertIn("padding: 16px 16px 24px", style)
        self.assertIn("padding: 12px 12px 20px", style)
        self.assertIn("gap: 14px", style)
        self.assertNotIn("mb-4", _template(_read(DASHBOARD_PAGE)), "模板里不得再有 mb-4 混用")

    def test_narrow_row_gap_is_16px(self):
        # 窄屏行间 14px → 16px：390px 下两张通栏深色卡之间 14px 看着贴边，
        # 功能配置概览卡顶部与上一张卡之间要有明确间距。
        narrow = _media_block(_style_text(_read(DASHBOARD_PAGE)), "max-width: 959px")
        self.assertIn("gap: 16px", narrow, "窄屏行间应是 16px")

    def test_card_text_padding_is_dead_in_scoped_style(self):
        # v-card-text 默认 16px 也是宿主值：两文件的卡内 body padding 必须
        # 写死在 scoped 样式里，模板里不得再有裸 <v-card-text> 与 pt-0 工具类。
        for path in HOME_TWO_FILES:
            source = _read(path)
            template = _template(source)
            self.assertNotIn("<v-card-text>", template, f"{os.path.basename(path)} 不得再有裸 v-card-text")
            self.assertNotIn("pt-0", template, f"{os.path.basename(path)} 不得再用宿主 pt-0 工具类")
            self.assertNotIn("mb-4", template)
        page_style = _style_text(_read(DASHBOARD_PAGE))
        self.assertIn(".csx-card-body", page_style)
        self.assertIn("padding-top: 0", page_style)
        self.assertIn("padding-right: 16px", page_style)
        self.assertIn("padding-bottom: 16px", page_style)
        self.assertIn("padding-left: 16px", page_style)
        card_style = _style_text(_read(MODULE_NAV_CARD))
        self.assertIn(".module-nav-card-body", card_style)
        self.assertIn("padding: 16px", card_style)
        narrow_card = _media_block(card_style, "max-width: 599px")
        self.assertIn("padding: 12px", narrow_card, "格子卡 ≤599px 内边距写死 12px")

    def test_no_new_global_css(self):
        for path in HOME_TWO_FILES:
            source = _read(path)
            for attrs, _body in re.findall(
                r"<style([^>]*)>(.*?)</style>", source, flags=re.DOTALL
            ):
                self.assertIn("scoped", attrs, f"{os.path.basename(path)} 的 <style> 必须 scoped")
            self.assertNotIn(":global(", source, f"{os.path.basename(path)} 不得新增 :global 规则")


class TestChannelCardRemoved376(unittest.TestCase):
    """2. 频道与渠道摘要卡删除，summary 加载代码一并删除。"""

    def test_channel_summary_card_gone(self):
        page = _read(DASHBOARD_PAGE)
        template = _template(page)
        for gone in (
            "频道与渠道",
            "打开渠道管理",
            "channel-summary-row",
            "channel-summary-label",
            "channel-summary-text",
        ):
            self.assertNotIn(gone, page, f"首页不得再有频道与渠道卡残留：{gone}")
        self.assertNotIn("mdi-hub-outline", template, "频道与渠道卡的卡头图标应随卡删除")

    def test_summary_loading_code_gone(self):
        # loadSummary/summary/summaryLoaded/summaryLoading/summaryError 若只
        # 服务于这张卡与格子计数，一并删掉；refreshAll 与 refreshing 去掉
        # summary 一路；首页不再调汇总接口。
        page = _read(DASHBOARD_PAGE)
        for gone in (
            "loadSummary",
            "summaryLoading",
            "summaryLoaded",
            "summaryError",
            "summary.value",
            "summary.tg_",
            "summary.total",
            "summary.enabled",
            "summary.search_",
            "channels/summary",
        ):
            self.assertNotIn(gone, page, f"首页不得再有 summary 加载代码：{gone}")
        self.assertNotRegex(page, r"\bsummary\b", "首页不得再有 summary 标识残留")
        self.assertIn("loadOverview()", page)
        self.assertIn("loadAccount()", page)
        self.assertIn("function refreshAll()", page)
        refreshing = re.search(r"const refreshing = computed\((.*?)\)\n", page)
        self.assertIsNotNone(refreshing, "refreshing expose 应保留")
        self.assertNotIn("summary", refreshing.group(1), "refreshing 不得再含 summary 一路")
        self.assertIn("overviewLoading", refreshing.group(1))
        self.assertIn("accountLoading", refreshing.group(1))

    def test_no_other_component_used_dashboard_summary(self):
        # DashboardPage 的 summary 只服务于本页的卡与格子：工作台不读它，
        # ChannelManager 是独立组件，自己调汇总接口。
        # 3.8.0：工作台顶栏刷新状态按钮回来了（CsxWindow actions 槽），
        # dashboardRef/refreshDashboard 随之恢复；DashboardPage 的 expose 保留。
        workbench = _read(WORKBENCH)
        self.assertNotIn("dashboardRef.value?.summary", workbench)
        self.assertNotIn("dashboardRef?.summary", workbench)
        self.assertIn("dashboardRef", workbench, "工作台 3.8.0 起恢复 dashboardRef（顶栏刷新）")
        self.assertIn("function refreshDashboard()", workbench)
        self.assertNotIn("refreshTopBar", workbench, "旧顶栏刷新接线已删")
        manager = _read(CHANNEL_MANAGER)
        self.assertIn("channels/summary", manager, "ChannelManager 自己的汇总加载不受影响")

    def test_home_sections_after_removal(self):
        # 删卡后首页节顺序：账户/系统 → 格子 → 统计 → 进行中 → 快捷行。
        template = _template(_read(DASHBOARD_PAGE))
        order = [
            ("<AccountCard", "账户卡"),
            ("<SystemStatusCard", "系统状态卡"),
            ("<ModuleNavCard", "七模块导航格子"),
            ("<StatsGrid", "转存统计"),
            ("<RuntimeCard", "进行中任务"),
            ("dashboard-quick-row", "底部快捷行"),
        ]
        positions = []
        for marker, label in order:
            at = template.find(marker)
            self.assertGreater(at, -1, f"首页应有{label}（{marker}）")
            positions.append(at)
        self.assertEqual(positions, sorted(positions), "首页节顺序应为：账户/系统 → 格子 → 统计 → 进行中 → 快捷行")


class TestModuleTilesEnabledOnly376(unittest.TestCase):
    """3. 格子去全部数字徽标，只展示启用状态。"""

    def test_no_count_badges_anywhere(self):
        # 搜索 1/15、订阅/下载/整理 0、网盘驱动"已登录"、渠道管理 1/17 全删；
        # ModuleNavCard 的 props 从 countText/countColor 改成 enabled 布尔。
        for path in HOME_TWO_FILES:
            source = _read(path)
            for gone in ("countText", "countColor", "search_enabled", "search_total"):
                self.assertNotIn(gone, source, f"{os.path.basename(path)} 不得再有数字徽标：{gone}")
        page = _read(DASHBOARD_PAGE)
        self.assertNotIn("downloadingCount", page, "下载任务数计数已随徽标删除")
        self.assertNotIn("postprocessingCount", page, "整理任务数计数已随徽标删除")

    def test_tiles_show_enabled_state_only(self):
        card = _read(MODULE_NAV_CARD)
        template = _template(card)
        # tile 里只剩一个 v-chip（卡头"已启用 n / 7"），tile 本身不再有 chip。
        self.assertEqual(template.count("<v-chip"), 1, "tile 不得再有计数 chip，只留卡头一个")
        self.assertIn("已启用 {{ enabledCount }} / {{ items.length }}", template, "卡头 chip 保留")
        self.assertIn("module-nav-tile-status", template, "tile 应有状态段")
        self.assertIn("已启用", card, "tile 状态应含「已启用」")
        self.assertIn("未启用", card, "tile 状态应含「未启用」")
        self.assertIn('"—"', card, "未就绪时应渲染中性占位，不先给错误的「未启用」")

    def test_enabled_prop_uses_same_per_module_rule(self):
        # 启用口径沿用 enabledModuleCount 的单模块逻辑：该模块页签分组里
        # 至少一个开关开即已启用（moduleSwitchCounts + moduleCountsReady 下发）。
        # 3.8.0：签到服务格复用 channels 分组计数（countKey 映射）。
        page = _read(DASHBOARD_PAGE)
        self.assertIn("enabled: props.moduleCountsReady ? Number(counts[countKey(tab)] || 0) > 0 : null", page, "未就绪时 enabled 应为 null")
        self.assertIn("Number(counts[countKey(tab)] || 0) > 0", page, "单模块启用口径与计数 chip 同款")
        card = _read(MODULE_NAV_CARD)
        self.assertIn("enabled", card, "ModuleNavCard 应接 enabled 布尔")
        self.assertIn("statusText(item.enabled)", card)
        self.assertIn("statusClass(item.enabled)", card)

    def test_tiles_are_uniform_three_part_rows(self):
        # 图标 + 名称 + 状态三段式，同一高度与内边距；名称字数不一不改名，
        # 靠统一样式解决（tile 尺寸与 3.7.4 一致）。
        style = _style_text(_read(MODULE_NAV_CARD))
        self.assertIn("gap: 9px", style)
        self.assertIn("padding: 10px 12px", style)
        self.assertIn("min-height: 44px", style)
        self.assertIn("font-size: 14px", style, "名称字号应写死 14px")
        self.assertIn(".module-nav-tile-status", style)
        self.assertIn("font-size: 12px", style, "状态字号应写死 12px")
        self.assertIn("module-nav-tile-status--on", style)
        self.assertIn("module-nav-tile-status--off", style)
        self.assertIn("module-nav-tile-status--pending", style)
        template = _template(_read(MODULE_NAV_CARD))
        self.assertIn('<v-icon :icon="item.icon" color="primary" size="18"', template, "tile 图标仍是 18px")
        self.assertIn("grid-template-columns: repeat(auto-fill, minmax(195px, 1fr))", style, "桌面 tile 网格不动")
        self.assertIn("repeat(2, minmax(0, 1fr))", style, "≤599px 仍是 2 列")


class TestQuickRowAndStopAll376(unittest.TestCase):
    """4. 底部快捷行 4 个含配置中心；进行中任务卡头有条件停止全部。"""

    def test_quick_row_has_four_buttons_including_config(self):
        # 3.8.0：底部改成 Dock——手动网盘整理 / 立即搜索 / 全量生成STRM /
        # 智能体检；配置中心已移回工作台顶栏（CsxWindow actions 槽）。
        template = _template(_read(DASHBOARD_PAGE))
        self.assertEqual(template.count("dashboard-quick-btn"), 4, "Dock 应正好 4 个按钮")
        for label in ("手动网盘整理", "立即搜索", "全量生成STRM", "智能体检"):
            self.assertIn(label, template, f"Dock 应含「{label}」")
        workbench = _template(_read(WORKBENCH))
        self.assertIn('title="配置中心"', workbench, "配置中心在工作台顶栏")
        style = _style_text(_read(DASHBOARD_PAGE))
        narrow = _media_block(style, "max-width: 599px")
        self.assertIn("grid-template-columns: repeat(2, minmax(0, 1fr))", narrow, "窄屏 2 列网格应放下 4 个按钮")

    def test_stop_all_button_in_running_tasks_header(self):
        # 仅当 activeTaskCount > 0 时显示；新 emit stop-all，工作台接；
        # 其余 emits 原样保留。
        page = _read(DASHBOARD_PAGE)
        template = _template(page)
        self.assertIn("停止全部", template, "进行中任务卡头应有停止全部按钮")
        self.assertIn('v-if="activeTaskCount > 0"', template, "停止全部仅当有进行中任务时显示")
        self.assertIn("emit('stop-all')", template, "停止全部应发 stop-all 给工作台")
        for kept in ("navigate", "open-cache", "immediate-search"):
            self.assertIn(f'"{kept}"', page, f"原有 emit 应保留：{kept}")
        self.assertIn('"open-config"', page)
        self.assertIn('"stop-all"', page)
        # 按钮在进行中任务卡头里（RuntimeCard 之前、空闲 chip 附近），不在顶栏。
        stop_at = template.find("停止全部")
        runtime_at = template.find("<RuntimeCard")
        self.assertGreater(stop_at, -1)
        self.assertLess(stop_at, runtime_at, "停止全部应在进行中任务卡头，不在别处")
        self.assertIn("dashboard-task-head-actions", _style_text(page), "卡头按钮与 chip 并排间距应写死")

    def test_single_task_stop_still_uses_confirm_dialog(self):
        # 单任务停止仍走本页 ConfirmDialog（sync/task/stop），没被 stop-all 顶掉。
        page = _read(DASHBOARD_PAGE)
        self.assertIn("<ConfirmDialog", page)
        self.assertIn("sync/task/stop", page)
        self.assertIn("confirmStopTask", page)


if __name__ == "__main__":
    unittest.main()
