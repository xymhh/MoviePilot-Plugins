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
THEME_CSS = os.path.join(SRC, "styles", "csx-theme.css")
PROTO_CSS = os.path.join(SRC, "styles", "csx-prototype.css")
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
        # 3.8.1：7/5 分栏改 Bento 网格跨度——账户卡 .csx-span7、系统
        # 状态卡 .csx-span5（各卡 AppleBentoCard 上的 class），≤900px
        # 都折成 span 12 上下堆叠。
        template = _template(_read(DASHBOARD_PAGE))
        self.assertNotIn("<v-row", template, "首行不再用 v-row")
        self.assertNotIn("<v-col", template, "首行不再用 v-col")
        self.assertIn("<AccountCard", template)
        self.assertIn("<SystemStatusCard", template)
        theme = _read(THEME_CSS)
        span7 = re.search(r"\.csx-span7\s*\{([^}]*)\}", theme)
        self.assertIsNotNone(span7, "主题应有 .csx-span7 规则")
        self.assertIn("grid-column: span 7", span7.group(1), "账户列仍是 7 份")
        span5 = re.search(r"\.csx-span5\s*\{([^}]*)\}", theme)
        self.assertIsNotNone(span5, "主题应有 .csx-span5 规则")
        self.assertIn("grid-column: span 5", span5.group(1), "系统状态列仍是 5 份")
        narrow = _media_block(theme, "max-width: 900px")
        self.assertIn("grid-column: span 12", narrow, "≤900px 首行应上下堆叠")

    def test_container_gutters_and_row_gap_kept_on_desktop(self):
        # 3.8.1：桌面 16px 上限不动、最大宽 1280 不动、行间 14px 基值不动，
        # 全部改由主题给（.csx-page-host / .csx-bento / .csx-window-body）。
        theme = _read(THEME_CSS)
        self.assertIn("width: min(1280px, calc(100vw - 24px))", theme)
        self.assertIn("padding: 6px 16px 16px", theme)
        bento = re.search(r"\.csx-bento\s*\{([^}]*)\}", theme)
        self.assertIsNotNone(bento, "主题应有 .csx-bento 规则")
        self.assertIn("gap: 14px", bento.group(1))
        self.assertNotIn("mb-4", _template(_read(DASHBOARD_PAGE)), "模板里不得再有 mb-4 混用")

    def test_narrow_bento_gap_is_10px(self):
        # 3.8.1：窄屏行间改由主题 .csx-bento 给——桌面 14px，≤599px 10px。
        theme = _read(THEME_CSS)
        bento = re.search(r"\.csx-bento\s*\{([^}]*)\}", theme)
        self.assertIsNotNone(bento, "主题应有 .csx-bento 规则")
        self.assertIn("gap: 14px", bento.group(1), "桌面行间应是 14px")
        narrow = _media_block(theme, "max-width: 599px")
        self.assertIn("gap: 10px", narrow, "窄屏行间应是 10px")

    def test_card_text_padding_is_dead_in_scoped_style(self):
        # 3.8.1：两文件的 scoped 样式只剩注释（卡内 body padding 全进
        # 主题）；模板里仍不得有裸 <v-card-text> 与 pt-0/mb-4 工具类。
        for path in HOME_TWO_FILES:
            source = _read(path)
            template = _template(source)
            self.assertNotIn("<v-card-text>", template, f"{os.path.basename(path)} 不得再有裸 v-card-text")
            self.assertNotIn("pt-0", template, f"{os.path.basename(path)} 不得再用宿主 pt-0 工具类")
            self.assertNotIn("mb-4", template)
        theme = _read(THEME_CSS)
        body = re.search(r"\.csx-window-body\s*\{([^}]*)\}", theme)
        self.assertIsNotNone(body, "主题应有 .csx-window-body 规则")
        self.assertIn("padding: 6px 16px 16px", body.group(1))
        card_body = re.search(r"\.csx-card-body\s*\{([^}]*)\}", theme)
        self.assertIsNotNone(card_body, "主题应有 .csx-card-body 规则")
        self.assertIn("padding: 11px 12px", _media_block(theme, "max-width: 599px"), "格子卡 ≤599px 内边距写死 11px 12px")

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
        # 3.9.8（移植规格 §2.2 H-8）：删卡后首页节顺序：账户/系统 →
        # 格子 → 路径配置拓扑 → 提示横幅；统计与进行中卡已移除；
        # 底部 Dock 不在仪表盘里，改由工作台 #footer 槽提供。
        template = _template(_read(DASHBOARD_PAGE))
        order = [
            ("<AccountCard", "账户卡"),
            ("<SystemStatusCard", "系统状态卡"),
            ("<ModuleNavCard", "八模块导航格子"),
            ('class="card span12"', "路径配置拓扑"),
            ("点击底栏快捷按钮", "提示横幅"),  # 3.9.9：顶栏新增同为 .banner.info 的瞬态加载条，须按提示文案定位底部横幅
        ]
        positions = []
        for marker, label in order:
            at = template.find(marker)
            self.assertGreater(at, -1, f"首页应有{label}（{marker}）")
            positions.append(at)
        self.assertEqual(positions, sorted(positions), "首页节顺序应为：账户/系统 → 格子 → 拓扑 → 提示横幅")
        for gone in ("<StatsGrid", "<RuntimeCard"):
            self.assertNotIn(gone, template, f"3.9.8 首页已移除：{gone}")
        self.assertNotIn("dashboard-quick-row", template, "3.8.1 快捷行已移出仪表盘，改工作台 Dock")
        workbench = _template(_read(WORKBENCH))
        for label in ("手动网盘整理", "立即搜索", "全量生成STRM", "智能体检"):
            self.assertIn(label, workbench, f"工作台 Dock 应含「{label}」")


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
        # 3.9.8：tile 里不再有 v-chip（卡头“已启用 n / 8”也是 span.badge）；
        # 未就绪显示中性“加载中”，绝不渲染“—”占位。
        self.assertEqual(template.count("<v-chip"), 0, "tile 与卡头徽章都是 span.badge，不再有 v-chip")
        self.assertIn("已启用 {{ enabledCount }} / {{ items.length }}", template, "卡头徽章保留")
        self.assertIn("['badge', statusBadgeClass(item.enabled)]", template, "tile 应有原型徽章")
        self.assertIn("已启用", card, "tile 状态应含「已启用」")
        self.assertIn("未启用", card, "tile 状态应含「未启用」")
        self.assertIn('"加载中"', card, "未就绪时应渲染中性“加载中”，不先给错误的「未启用」")
        self.assertNotIn('"—"', card, "3.8.1 格子绝不渲染“—”占位")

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
        self.assertIn("statusBadgeClass(item.enabled)", card)

    def test_tiles_are_uniform_three_part_rows(self):
        # 3.9.8：图标 + 名称 + 状态三段式，同一高度与内边距；样式全进
        # 原型（.tile 44px / .tn 0.82rem / .badge），名称
        # 字数不一不改名，靠统一样式解决。
        theme = _read(THEME_CSS)
        tile = re.search(r"\.csx-tile\s*\{([^}]*)\}", theme)
        self.assertIsNotNone(tile, "主题应有 .csx-tile 规则")
        self.assertIn("gap: 9px", tile.group(1))
        self.assertIn("padding: 10px 12px", tile.group(1))
        self.assertIn("min-height: 44px", tile.group(1))
        name = re.search(r"\.csx-tn\s*\{([^}]*)\}", theme)
        self.assertIsNotNone(name, "主题应有 .csx-tn 规则")
        self.assertIn("font-size: 0.82rem", name.group(1), "名称字号应写死 0.82rem")
        self.assertIn(".csx-badge", theme)
        template = _template(_read(MODULE_NAV_CARD))
        self.assertIn("ico(tileIcon(item.value))", template, "tile 图标仍是 18px 原型 SVG")
        proto = _read(PROTO_CSS)
        self.assertIn(".tile .ti{ width:18px; height:18px;", proto, "tile 图标仍是 18px")
        self.assertIn("grid-template-columns: repeat(auto-fill, minmax(min(195px, 100%), 1fr))", theme, "桌面 tile 网格不动")
        self.assertIn("repeat(2, minmax(0, 1fr))", theme, "≤599px 仍是 2 列")


class TestQuickRowAndStopAll376(unittest.TestCase):
    """4. 底部快捷行 4 个含配置中心；进行中任务卡头有条件停止全部。"""

    def test_quick_row_has_four_buttons_including_config(self):
        # 3.8.1：底部改成工作台 #footer 槽 Dock——手动网盘整理 / 立即搜索 /
        # 全量生成STRM / 智能体检；配置中心在工作台顶栏（CsxWindow actions 槽）。
        # 3.9.5：移动端 390px 下 footer 单行横向滚动、不换行（原型 .dock 同款）。
        workbench = _template(_read(WORKBENCH))
        footer = workbench.split('<template v-if="mainTab === \'dashboard\'" #footer>', 1)[1]
        footer = footer.split("</template>", 1)[0]
        self.assertEqual(footer.count("<button"), 4, "Dock 应正好 4 个按钮")
        for label in ("手动网盘整理", "立即搜索", "全量生成STRM", "智能体检"):
            self.assertIn(label, footer, f"Dock 应含「{label}」")
        self.assertIn('title="配置中心"', workbench, "配置中心在工作台顶栏")
        theme = _read(THEME_CSS)
        footer_rule = re.search(r"\.csx-window-footer\s*\{([^}]*)\}", theme)
        self.assertIsNotNone(footer_rule, "主题应有 .csx-window-footer 规则")
        self.assertIn("flex-wrap: nowrap", footer_rule.group(1), "3.9.5：窄屏 Dock 单行横向滚动、不换行")

    def test_stop_all_button_in_running_tasks_header(self):
        # 3.9.8（移植规格 §2.2 H-8）：进行中任务卡已从首页移除，“停止全部”
        # 按钮随卡删除（触发点暂无）；stop-all 事件名与工作台确认流程保留——
        # 仪表盘仍声明 stop-all，工作台仍监听并弹确认框（停止全部任务）。
        page = _read(DASHBOARD_PAGE)
        template = _template(page)
        self.assertNotIn("停止全部", template, "3.9.8 首页已无停止全部按钮")
        self.assertIn('"stop-all"', page, "仪表盘仍声明 stop-all 事件")
        for kept in ("navigate", "open-cache", "immediate-search"):
            self.assertIn(f'"{kept}"', page, f"原有 emit 应保留：{kept}")
        self.assertIn('"open-config"', page)
        workbench = _read(WORKBENCH)
        self.assertIn('@stop-all="confirmStopSync"', workbench, "工作台仍监听 stop-all")
        self.assertIn("function confirmStopSync()", workbench)
        self.assertIn(":title=\"stoppingTask ? '停止任务' : '停止全部任务'\"", workbench, "停止确认框仍在工作台")

    def test_single_task_stop_still_uses_confirm_dialog(self):
        # 3.9.8（移植规格 §2.2 H-8）：单任务停止的确认框已随进行中任务卡
        # 从首页移除；停止路径保留在工作台——ConfirmDialog（停止任务/
        # 停止全部任务）仍在工作台，sync/task/stop 仍由 useRuntimeData 调。
        page = _read(DASHBOARD_PAGE)
        self.assertNotIn("<ConfirmDialog", page, "3.9.8 首页已无停止确认框")
        self.assertNotIn("sync/task/stop", page)
        self.assertNotIn("confirmStopTask", page)
        workbench = _read(WORKBENCH)
        self.assertIn("<ConfirmDialog", workbench, "停止确认框仍在工作台")
        self.assertIn(":title=\"stoppingTask ? '停止任务' : '停止全部任务'\"", workbench)
        self.assertIn("@confirm=\"stopConfirmed\"", workbench)
        runtime_data = _read(
            os.path.join(
                REPO_ROOT, "frontend", "cloudsubscribex", "src",
                "composables", "useRuntimeData.js",
            )
        )
        self.assertIn("sync/task/stop", runtime_data, "停止任务仍走已有接口")


if __name__ == "__main__":
    unittest.main()
