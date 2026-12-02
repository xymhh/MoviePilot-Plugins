"""3.7.4：首页按 115STRM 视觉系统对照精简（只做视觉，不改功能与数据）。

只做静态断言（读源码文本），不启动构建、不碰线上实例：

对照笔记：~/workspace/goals/moviepilot-plugin-development/files/csx-3.7.4-115strm-visual.md
（D01–D30；P0 5 条、P1 7 条、P2 16 条全部做完，见各测试类 docstring 的
逐条映射；未做项见 PR 正文——本文件只断言已做的）。

统一视觉系统（D07/D08/D30，三处取其一即整页一致）：
- 卡片只有一种：plain Vuetify outlined v-card，圆角 12px（与设置组
  .config-group 的 12px 同值）、零阴影；不引 AppleBentoCard、不建
  apple-theme.css、不加 aurora 光晕/毛玻璃/固定 Dock。
- 卡头只有一种：hairline + 淡 tint 底，标题 14px/600（与设置组
  .group-title 的 0.875rem/600 同档）。
- 行间只有一个 token：14px（DashboardPage 容器 flex column gap）。

保留（3.7.2/3.7.3，一行不许回退）：
- 仪表盘单屏 + 七页签独立视图、配置区空白根因修复（两条 :deep 覆盖）、
  窄屏 gutter（桌面 16px、≤959px 12px）；429 字段不在范围内。
- 首页仍是状态 + 模块入口；统计/进行中的数据全部保留，只并成紧凑行，
  不删数据；窄屏不再隐藏「成功」「失败」。

3.7.5：失败记录删除——HistoryTable.vue 与 TabFailureTable.vue 已删，
首页「最近转存」与工作台失败记录表一并删除；TestHistoryReadOnly 翻转为
TestHistoryRemoved375，HOME_FILES 不再含 HistoryTable，test_home_data_all_kept
不再断言最近转存（统计数本身不是记录表，留着）。

运行：``cd <repo> && python -m unittest tests.test_csx_home_visual_cleanup_3_7_4 -v``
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
CONFIG_DIR = os.path.join(COMPONENTS, "config")
VERSION_PY = os.path.join(
    REPO_ROOT, "plugins.v3", "cloudsubscribex", "version.py"
)

DASHBOARD_PAGE = os.path.join(DASHBOARD_DIR, "DashboardPage.vue")
ACCOUNT_CARD = os.path.join(DASHBOARD_DIR, "AccountCard.vue")
SYSTEM_STATUS_CARD = os.path.join(DASHBOARD_DIR, "SystemStatusCard.vue")
MODULE_NAV_CARD = os.path.join(DASHBOARD_DIR, "ModuleNavCard.vue")
STATS_GRID = os.path.join(DASHBOARD_DIR, "StatsGrid.vue")
RUNTIME_CARD = os.path.join(DASHBOARD_DIR, "RuntimeCard.vue")
# 3.7.5：HistoryTable.vue 已删（失败记录删除），不再参与首页视觉断言。
CONFIG_SECTION = os.path.join(CONFIG_DIR, "ConfigSection.vue")

# 首页六文件（CheckinDashboard / ShareStrmCleaner / ChannelManager 不在
# 首页视觉范围内，不参与断言）。
HOME_FILES = (
    DASHBOARD_PAGE,
    ACCOUNT_CARD,
    SYSTEM_STATUS_CARD,
    MODULE_NAV_CARD,
    STATS_GRID,
    RUNTIME_CARD,
)
# 卡头统一样式的四文件（StatsGrid / RuntimeCard / HistoryTable 是行内
# 列表，没有 v-card-item 卡头，走各自的行样式）。
CARD_FILES = (DASHBOARD_PAGE, ACCOUNT_CARD, SYSTEM_STATUS_CARD, MODULE_NAV_CARD)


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


class TestOneCardSystem(unittest.TestCase):
    """P0 D07+D08：卡片五套 → 一套，圆角六档 → 四档（实为一种 12px）。"""

    def test_all_home_cards_are_outlined_with_12px_radius(self):
        # 全页只有 outlined v-card；圆角只写 12px（与设置组卡片一致），
        # 不再有 4/5/6/8px 与 pill 混用（pill 只留给 chip）。
        for path in CARD_FILES:
            source = _read(path)
            self.assertIn('variant="outlined"', source, f"{os.path.basename(path)} 应是 outlined 卡")
            style = _style_text(source)
            self.assertIn("border-radius: 12px", style, f"{os.path.basename(path)} 卡片圆角应统一 12px")
        self.assertIn("border-radius: 12px", _style_text(_read(STATS_GRID)), "统计数值行圆角也是 12px")

    def test_no_other_radius_values_on_home_cards(self):
        for path in (DASHBOARD_PAGE, ACCOUNT_CARD, SYSTEM_STATUS_CARD, MODULE_NAV_CARD, STATS_GRID):
            style = _style_text(_read(path))
            for match in re.finditer(r"border-radius\s*:\s*([\d.]+)px", style):
                self.assertEqual(
                    float(match.group(1)), 12, f"{os.path.basename(path)} 卡片圆角只许 12px，出现 {match.group(0)}"
                )

    def test_no_apple_style_brought_back(self):
        # 硬约束：不许带回苹果风视觉。
        for path in HOME_FILES:
            source = _read(path)
            for banned in ("AppleBentoCard", "apple-theme", "aurora", "position: fixed"):
                self.assertNotIn(banned, source, f"{os.path.basename(path)} 不得带回 {banned}")
        for path in (DASHBOARD_PAGE, ACCOUNT_CARD, SYSTEM_STATUS_CARD, MODULE_NAV_CARD, STATS_GRID, RUNTIME_CARD):
            self.assertNotIn(
                "backdrop-filter", _style_text(_read(path)), "首页卡片不得有毛玻璃"
            )

    def test_home_and_settings_share_radius_and_header(self):
        # P2 D30：首页与设置页共用 14px/600 头样式；3.7.5 起设置组改回
        # 扁平列表（115STRM 截图为准），组卡片与 12px 半径作废。
        settings = _style_text(_read(CONFIG_SECTION))
        self.assertNotIn("border-radius: 12px", settings, "设置组已是扁平列表，不得再有 12px 卡片圆角")
        self.assertIn("font-size: 0.875rem", settings, "设置组标题仍是 0.875rem（14px）")
        self.assertIn("font-weight: 600", settings)
        for path in CARD_FILES:
            style = _style_text(_read(path))
            self.assertIn("border-radius: 12px", style)
            self.assertIn("font-size: 14px", style, f"{os.path.basename(path)} 卡标题应是 14px")
            self.assertIn("font-weight: 600", style, f"{os.path.basename(path)} 卡标题应是 600")

    def test_no_shadow_on_home_cards(self):
        # P2 D09：统一零阴影（outlined 卡 + 数值行都不带阴影）。
        for path in HOME_FILES:
            self.assertNotIn("box-shadow", _style_text(_read(path)), f"{os.path.basename(path)} 不得有阴影")


class TestCardHeaders(unittest.TestCase):
    """P0 D14 + P0 D05 + P1 D04 + P2 D18：卡头去气泡、删副文、加分隔与底色、标题 14px/600。"""

    def test_no_tonal_avatar_bubbles_on_card_headers(self):
        for path in (DASHBOARD_PAGE, MODULE_NAV_CARD, SYSTEM_STATUS_CARD):
            template = _template(_read(path))
            self.assertNotIn(
                '<v-avatar color="primary" variant="tonal"',
                template,
                f"{os.path.basename(path)} 卡头不得再有 36px tonal 气泡",
            )
        # AccountCard 的 v-avatar 是用户头像本身（有图时显示头像），只断言
        # 头像容器无 tonal 底色、无 28px 备用大图标（VIP chip 的 tonal 不算）。
        account = _template(_read(ACCOUNT_CARD))
        self.assertIn('<v-avatar size="40">', account)
        self.assertNotIn('<v-avatar color="primary" variant="tonal"', account)
        self.assertNotIn('size="28"', account)

    def test_card_header_icons_are_bare_18px_primary(self):
        # 3.7.6：频道与渠道摘要卡已删，其卡头 mdi-hub-outline 图标随卡
        # 删除——DashboardPage 模板里不再有该卡头图标；mdi-hub-outline
        # 只剩 mainTabs 里渠道管理 tile 的图标（经 :icon="item.icon" 渲染，
        # 不是卡头图标）。
        for path, icon in (
            (DASHBOARD_PAGE, "mdi-cog-sync-outline"),
            (MODULE_NAV_CARD, "mdi-view-grid-outline"),
            (SYSTEM_STATUS_CARD, "mdi-pulse"),
        ):
            template = _template(_read(path))
            self.assertIn(
                f'<v-icon icon="{icon}" size="18" color="primary"',
                template,
                f"{os.path.basename(path)} 卡头图标应是 18px 裸图标 primary 色",
            )
        dashboard_template = _template(_read(DASHBOARD_PAGE))
        self.assertNotIn(
            '<v-icon icon="mdi-hub-outline"',
            dashboard_template,
            "3.7.6 频道卡已删，其卡头图标不得再出现",
        )
        self.assertIn(
            'icon: "mdi-hub-outline"',
            _read(DASHBOARD_PAGE),
            "mdi-hub-outline 只剩渠道管理 tile 的图标（mainTabs）",
        )

    def test_no_card_header_subtitles(self):
        # 删 6 行卡头副文：标题行副文、系统状态、模块导航、进行中、
        # 最近转存、频道/渠道摘要句。AccountCard 的「115 网盘账户」是
        # 网盘标识（不是副文噪音），单独保留。
        for path in (DASHBOARD_PAGE, MODULE_NAV_CARD, SYSTEM_STATUS_CARD):
            self.assertNotIn(
                "<v-card-subtitle", _template(_read(path)), f"{os.path.basename(path)} 卡头不得再有副文行"
            )
        for gone in (
            "转存概览与频道监控状态",
            "插件 / 网盘 / 任务",
            "点按进入对应页签或配置",
            "重试索引里的最近记录",
        ):
            self.assertNotIn(gone, _read(DASHBOARD_PAGE), f"卡头副文应删：{gone}")
            self.assertNotIn(gone, _read(SYSTEM_STATUS_CARD), f"卡头副文应删：{gone}")
            self.assertNotIn(gone, _read(MODULE_NAV_CARD), f"卡头副文应删：{gone}")

    def test_card_header_has_hairline_and_tint(self):
        for path in CARD_FILES:
            style = _style_text(_read(path))
            self.assertIn("border-bottom: 1px solid", style, f"{os.path.basename(path)} 卡头下应有 hairline")
            self.assertIn(
                "linear-gradient(90deg, rgba(var(--v-theme-primary), 0.06), rgba(var(--v-theme-primary), 0.02))",
                style,
                f"{os.path.basename(path)} 卡头应有淡 tint 底",
            )

    def test_card_titles_are_14px_600(self):
        for path in CARD_FILES:
            self.assertIn(
                "csx-card-title",
                _template(_read(path)),
                f"{os.path.basename(path)} 卡标题应用统一的 csx-card-title（14px/600）",
            )


class TestHistoryRemoved375(unittest.TestCase):
    """3.7.5：失败记录删除——历史卡只读列表与工作台完整表格一并删除
    （原 3.7.4 TestHistoryReadOnly 翻转）。"""

    def test_no_history_table_on_home(self):
        # 首页不再挂 HistoryTable、不再读 recentHistory、不再传只读历史
        # 接线（query-change / retry / mark-success / delete / open-media /
        # status-filter 全部随表删除）。
        page = _read(DASHBOARD_PAGE)
        self.assertNotIn("<HistoryTable", page)
        self.assertNotIn("recentHistory", page)
        self.assertNotIn("recent_history", page)
        for gone in (
            "@query-change",
            "@retry-failed",
            "@retry-selected",
            "@mark-success",
            "@delete-records",
            "@open-media",
            "status-filter",
        ):
            self.assertNotIn(gone, page, f"首页不得再有历史接线：{gone}")

    def test_history_table_files_deleted(self):
        # 表组件与工作台失败记录表文件本身已删。
        for rel_path in (
            os.path.join(DASHBOARD_DIR, "HistoryTable.vue"),
            os.path.join(COMPONENTS, "tabs", "TabFailureTable.vue"),
        ):
            self.assertFalse(
                os.path.exists(rel_path), f"3.7.5 已删的文件不应存在：{rel_path}"
            )

    def test_workbench_has_no_history_table_wiring(self):
        # 工作台不再挂失败记录表、不再接历史操作。
        workbench = _read(os.path.join(COMPONENTS, "PluginWorkbench.vue"))
        for gone in (
            "TabFailureTable",
            "HistoryTable",
            "@retry-failed",
            "@mark-success",
            "@delete-records",
            "history/retry",
            "history/delete",
            "history/clear",
        ):
            self.assertNotIn(gone, workbench, f"工作台不得再有历史接线：{gone}")


class TestColorConvergence(unittest.TestCase):
    """P0 D21+D23：徽标 10 色 → 5 色，模块计数 chip 统一中性色。"""

    def test_no_orange_lighten_1_anywhere_on_home(self):
        # 代码里不得再用 orange-lighten-1（注释里提一句旧值不算）。
        for path in HOME_FILES:
            self.assertNotIn(
                '"orange-lighten-1"', _read(path), f"{os.path.basename(path)} 不得再有 orange-lighten-1"
            )

    def test_module_count_chips_are_all_neutral(self):
        # 3.7.6：格子去全部数字徽标，不再有计数 chip 与 countColor；
        # 状态只展示启用状态（已启用/未启用，未就绪中性占位 "—"）。
        page = _read(DASHBOARD_PAGE)
        self.assertNotIn("countColor", page, "3.7.6 格子不再有计数 chip")
        self.assertNotIn("countText", page, "3.7.6 格子不再有数字徽标")
        card = _read(MODULE_NAV_CARD)
        self.assertNotIn("countColor", card, "3.7.6 格子不再有计数 chip")
        self.assertNotIn("countText", card, "3.7.6 格子不再有数字徽标")
        self.assertIn("module-nav-tile-status", card, "格子状态段只展示启用状态")
        self.assertIn('"已启用"', card)
        self.assertIn('"未启用"', card)
        self.assertIn('"—"', card, "未就绪时渲染中性占位")

    def test_status_chips_keep_semantic_colors_only(self):
        # 状态类徽标仍按状态着色（绿/琥珀/红 + 蓝），不用新颜色。
        for path in (SYSTEM_STATUS_CARD,):
            source = _read(path)
            colors = set(re.findall(r'color="([a-z-]+)"', _template(source)))
            colors |= set(re.findall(r":color=\"([a-z-]+)\"", _template(source)))
            self.assertTrue(
                colors <= {"success", "warning", "error", "primary", "info", "grey", "default", "pink"},
                f"{os.path.basename(path)} 徽标颜色应收敛到蓝/粉 + 绿/琥珀/红 + 中性，出现 {sorted(colors)}",
            )


class TestStatsCompactRows(unittest.TestCase):
    """P1 D17 + D12 + D10 + P2 D16：统计改紧凑数值行，数值降到 1rem/650。"""

    def test_stat_value_is_1rem_650(self):
        style = _style_text(_read(STATS_GRID))
        self.assertIn("font-size: 1rem", style)
        self.assertIn("font-weight: 650", style)
        self.assertNotIn("1.55rem", style, "统计数值不得再是 1.55rem")
        self.assertNotIn("1.35rem", style)

    def test_stats_have_no_gradient_glow_hover_or_entrance(self):
        grid = _read(STATS_GRID)
        for gone in (
            "linear-gradient",
            "stat-glow-bar",
            "stat-icon-box",
            "stat-enter",
            "translateY(-2px)",
            "backdrop-filter",
            "@keyframes",
            "animation:",
            "desktop-only",
        ):
            self.assertNotIn(gone, grid, f"StatsGrid 不得再有 {gone}")
        self.assertNotIn("display: none", _style_text(grid), "窄屏不得再隐藏「成功」「失败」")

    def test_stats_are_tile_like_rows_with_single_blue_icon(self):
        template = _template(_read(STATS_GRID))
        self.assertIn('<v-icon :icon="stat.icon" size="18" color="primary"', template, "统计图标应是 18px 单色 primary")
        style = _style_text(_read(STATS_GRID))
        self.assertIn("min-height: 44px", style, "统计数值行应与 tile 同形（44px）")
        self.assertIn("repeat(2, minmax(0, 1fr))", style, "≤600px 统计仍是 2 列（四项全留）")


class TestProgressBars(unittest.TestCase):
    """P1 D25：进度条统一 8px 蓝粉渐变，删流光动画与五段变色。"""

    def test_both_progress_bars_are_8px_blue_pink_gradient(self):
        for path in (ACCOUNT_CARD, RUNTIME_CARD):
            source = _read(path)
            self.assertIn('height="8"', source, f"{os.path.basename(path)} 进度条应是 8px")
            self.assertIn(
                "linear-gradient(90deg, rgb(var(--v-theme-primary)), #f5abb9)",
                _style_text(source),
                f"{os.path.basename(path)} 进度条填充应是蓝粉渐变",
            )

    def test_no_five_stage_colors_or_shimmer(self):
        runtime = _read(RUNTIME_CARD)
        for gone in ("progressColors", "progressColor", "progressStyle", "task-progress-shimmer", "--task-progress-gradient"):
            self.assertNotIn(gone, runtime, f"RuntimeCard 不得再有 {gone}")
        self.assertNotIn('height="3"', runtime, "任务进度条不得再是 3px")
        account = _read(ACCOUNT_CARD)
        self.assertNotIn(">= 90", account, "存储进度条不得再 ≥90% 变 warning")

    def test_progress_percent_is_neutral(self):
        # P2 D26：百分比文字去色（不再内联 taskColor 着色）。
        percent_span = _template(_read(RUNTIME_CARD)).split("task-progress-percent")[1][:300]
        self.assertNotIn(":style", percent_span, "百分比文字不得再内联着色")
        self.assertNotIn("taskColor", percent_span)


class TestModuleTiles(unittest.TestCase):
    """P1 D11 + P2 D15/D22：tile 改 gap 9px / padding 10px 12px / min-height 44px。"""

    def test_tile_dimensions(self):
        style = _style_text(_read(MODULE_NAV_CARD))
        self.assertIn("gap: 9px", style)
        self.assertIn("padding: 10px 12px", style)
        self.assertIn("min-height: 44px", style)
        self.assertNotIn("min-height: 56px", style)
        self.assertNotIn("padding: 12px 14px", style)

    def test_tile_icons_are_18px_and_chips_are_small_pill(self):
        template = _template(_read(MODULE_NAV_CARD))
        self.assertIn('<v-icon :icon="item.icon" color="primary" size="18"', template)
        self.assertNotIn('size="22"', template)
        self.assertIn('size="small"', template, "计数 chip 应统一 small pill")
        self.assertNotIn('size="x-small"', template)


class TestRowSpacing(unittest.TestCase):
    """P1 D02 + P2 D01/D03/D06/D13/D29：行间 14px、标题 slim、删快捷操作、行高 44px。"""

    def test_row_spacing_is_single_14px_token(self):
        page = _read(DASHBOARD_PAGE)
        style = _style_text(page)
        self.assertIn("gap: 14px", style, "行间应统一 14px 一个 token")
        self.assertIn("display: flex", style)
        self.assertIn("flex-direction: column", style)
        self.assertNotIn("mb-4", _template(page), "模板里不得再有 mb-4 混用")
        self.assertIn("margin-top: 0", style, "v-row 纵向负边距应清掉（不吃 gap）")
        self.assertIn("margin-bottom: 0", style)

    def test_page_max_width_1280_and_gutters_kept(self):
        # P2 D01 只放宽最大宽；横向留白仍是 3.7.3 的 16px / ≤959px 12px，
        # 一行不动（任务硬约束，笔记里改 20px 的那半句不采用）。
        style = _style_text(_read(DASHBOARD_PAGE))
        self.assertIn("max-width: 1280px", style)
        self.assertNotIn("max-width: 960px", style)
        self.assertIn("padding: 16px 16px 24px", style)
        self.assertIn("padding: 12px 12px 20px", style)

    def test_standalone_title_is_slim_16px_600_without_subtitle(self):
        page = _read(DASHBOARD_PAGE)
        self.assertIn("dashboard-page__title", page)
        self.assertIn("font-size: 16px", _style_text(page))
        self.assertIn("font-weight: 600", _style_text(page))
        self.assertNotIn("text-h6", _template(page), "独立标题行不得再是 20px text-h6")
        self.assertNotIn("转存概览与频道监控状态", page)

    def test_quick_actions_card_deleted(self):
        # 模板（注释已剥离）里不得再有 3.7.4 删掉的快捷操作卡与两个入口按钮。
        # 3.7.5：底部按 115STRM 截图改回一排静态快捷按钮（DashboardPage 的
        # dashboard-quick-row，见 test_csx_home_115strm_screenshot_3_7_5），
        # 所以“快捷操作”四字本身不再禁，只禁旧卡的标记。
        template = _template(_read(DASHBOARD_PAGE))
        self.assertNotIn("dashboard-page__links", template)
        self.assertNotIn("打开网盘订阅", template)

    def test_channel_and_tg_merged_into_one_card(self):
        # 3.7.6：频道与渠道摘要卡已删（Howard 手机验 3.7.5：这张卡可删），
        # 不再是“合并为一张卡”——卡与打开渠道管理入口一并删除；渠道入口
        # 仍在七模块格子与页签里。
        page = _read(DASHBOARD_PAGE)
        template = _template(page)
        self.assertNotIn("频道与渠道", template, "3.7.6 频道与渠道摘要卡已删")
        self.assertNotIn("频道监控", template, "3.7.6 频道监控摘要已随卡删除")
        self.assertNotIn("dashboard-page__tg", page)
        self.assertNotIn("dashboard-page__channels", page)
        self.assertNotIn('md="6"', template, "不再有 md=6/6 两张卡并排")
        self.assertNotIn("打开渠道管理", template, "3.7.6 打开渠道管理入口已随卡删除")
        self.assertIn('value: "channels"', page, "渠道管理入口仍在七模块格子里")

    def test_task_and_status_rows_are_44px_with_hairlines(self):
        runtime_style = _style_text(_read(RUNTIME_CARD))
        self.assertIn("min-height: 44px", runtime_style)
        self.assertIn("border-top: 1px solid", runtime_style, "任务行间应有 hairline")
        status_style = _style_text(_read(SYSTEM_STATUS_CARD))
        self.assertIn("min-height: 44px", status_style)
        self.assertIn("border-top: 1px solid", status_style, "状态行间应有 hairline")


class TestInlineTypeAndIcons(unittest.TestCase):
    """P2 D19/D20/D15/D24/D26/D27：行内字两档、数字等宽、图标 18px、空态统一。"""

    def test_no_sub_11px_font_on_home(self):
        for path in HOME_FILES:
            style = _style_text(_read(path))
            for match in re.finditer(r"font-size\s*:\s*([\d.]+)px", style):
                self.assertGreaterEqual(
                    float(match.group(1)), 11, f"{os.path.basename(path)} 行内字不得小于 11px：{match.group(0)}"
                )

    def test_numbers_are_tabular_and_paths_monospace(self):
        # 3.7.6：tabular-nums 只在已删的 .channel-summary-text 里，
        # 已随频道与渠道摘要卡删除——DashboardPage 里不再有 tabular-nums；
        # 统计与进行中任务的数字仍统一 tabular-nums。
        for path in (STATS_GRID, RUNTIME_CARD):
            self.assertIn("tabular-nums", _read(path), f"{os.path.basename(path)} 数字应统一 tabular-nums")
        self.assertNotIn(".channel-summary-text", _read(DASHBOARD_PAGE), "3.7.6 频道摘要卡已删")
        self.assertNotIn("tabular-nums", _read(DASHBOARD_PAGE), "3.7.6 tabular-nums 已随频道摘要卡删除")
        for path in (RUNTIME_CARD,):
            self.assertIn("ui-monospace", _style_text(_read(path)), f"{os.path.basename(path)} 路径应统一等宽字体")

    def test_row_icons_are_18px(self):
        # 行内图标显式写 18（不用 small 档位）；渠道 badge 内 11px 小图标
        # 与后处理步骤 14px 图标是徽标/步骤内的，不在此列。
        status = _template(_read(SYSTEM_STATUS_CARD))
        for icon in ("mdi-power", "mdi-cloud-check-outline", "mdi-play-circle-outline"):
            self.assertIn(f'icon="{icon}" size="18"', status, f"状态行图标 {icon} 应显式写 18")
        runtime = _template(_read(RUNTIME_CARD))
        self.assertIn('size="18" />', runtime, "任务 leading / 结果图标应是 18px")

    def test_disabled_state_is_single_grey_expression(self):
        # P2 D24：禁用态图标与 chip 统一 grey（此前 grey 与 default 两套表达）。
        status = _read(SYSTEM_STATUS_CARD)
        self.assertIn(":color=\"pluginEnabled ? 'success' : 'grey'\"", status)
        self.assertNotIn("pluginEnabled ? 'success' : 'default'", status)

    def test_wash_chip_and_percent_are_decolored(self):
        # P2 D26：洗版 chip 与百分比文字去色，单行着色只剩 leading 图标 + 状态 chip。
        runtime = _read(RUNTIME_CARD)
        self.assertIn('color="default"', _template(runtime), "洗版 chip 应去色为中性")
        self.assertNotIn('"PT 洗版" :color', runtime)
        percent = _template(runtime).split("task-progress-percent")[1][:400]
        self.assertNotIn(":style", percent, "百分比文字不得再内联着色")

    def test_empty_states_are_one_centered_set(self):
        # P2 D27：三套空态 → 一套（120px + 28px 图标 + caption）。
        # 3.7.5：历史空态随 HistoryTable 删除，只剩 RuntimeCard 一套。
        runtime_style = _style_text(_read(RUNTIME_CARD))
        self.assertIn("min-height: 120px", runtime_style)
        self.assertNotIn("min-height: 220px", runtime_style)
        self.assertIn('size="28"', _template(_read(RUNTIME_CARD)), "空态图标应是 28px")


class TestKeptBehavior374(unittest.TestCase):
    """保留：单屏仪表盘 + 七页签独立视图、配置区空白修复、3.7.3 gutter、数据全留。"""

    def test_dashboard_tab_first_and_default_unchanged(self):
        # 3.7.6：v-tabs 整条删，导航只走仪表盘格子——MAIN_TABS 顺序校验
        # 保留，仪表盘是逻辑首位、默认 mainTab 是 dashboard；每页签顶部
        # 有标题行（返回仪表盘 + 页签标题），格子点按经 onDashboardNavigate 切页签。
        workbench = _read(os.path.join(COMPONENTS, "PluginWorkbench.vue"))
        template = _template(workbench)
        self.assertNotIn("<v-tabs", template, "3.7.6 页签切换条已删")
        self.assertNotIn("<v-tab", template, "3.7.6 页签切换条已删")
        self.assertIn(
            'const MAIN_TABS = ["search", "subscribe", "download", "organize", "strm", "drive", "channels"]',
            workbench,
            "MAIN_TABS 顺序校验保留",
        )
        self.assertIn('ref(props.navKey === "channels" ? "channels" : "dashboard")', workbench)
        self.assertIn('"csxMainTab"', workbench)
        self.assertIn("function onDashboardNavigate(value)", workbench)
        self.assertIn("mainTab.value = MAIN_TABS.includes(value) ? value : DEFAULT_TAB", workbench)
        # 仪表盘 pane 在七页签 pane 之前（逻辑首位），七页签 pane 按 MAIN_TABS 顺序排列。
        positions = [
            template.index(f"v-show=\"mainTab === '{value}'\"")
            for value in ("dashboard", "search", "subscribe", "download", "organize", "strm", "drive", "channels")
        ]
        self.assertEqual(
            positions,
            sorted(positions),
            "仪表盘 pane 应在首位，七页签 pane 按 MAIN_TABS 顺序排列",
        )
        # 每页签顶部标题行：返回仪表盘入口 + 页签标题。
        self.assertIn("pane-title-row", template)
        self.assertEqual(template.count("返回仪表盘"), 7, "七页签每页顶部都应有返回仪表盘入口")

    def test_config_area_root_cause_fix_untouched(self):
        workbench = _read(os.path.join(COMPONENTS, "PluginWorkbench.vue"))
        style = _style_text(workbench)
        self.assertIn(".workspace-pane :deep(.config-tab-content)", style)
        self.assertIn(".workspace-pane :deep(.config-section-scroll)", style)
        self.assertIn("height: auto", style)
        self.assertIn("overflow: visible", style)
        self.assertIn("flex: 0 0 auto", style)

    def test_home_data_all_kept(self):
        # 功能一个不许丢：统计四项、进行中任务的数据全部保留，只改呈现。
        # 3.7.5：最近转存 5 条随失败记录表删除，不再断言（统计数本身不是
        # 记录表，留着）。3.7.6：频道与渠道摘要卡已删，其数据（loadSummary /
        # channels/summary）随之删除，不再断言。
        page = _read(DASHBOARD_PAGE)
        for marker in ("<StatsGrid", "<RuntimeCard", "loadOverview()", "loadAccount()"):
            self.assertIn(marker, page, f"首页数据不得丢：{marker}")
        self.assertNotIn("频道与渠道", page, "3.7.6 频道与渠道摘要卡已删")
        self.assertNotIn("loadSummary", page, "3.7.6 汇总加载已随卡删除")
        self.assertNotIn("channels/summary", page, "3.7.6 不再调 channels/summary")
        self.assertNotIn("<HistoryTable", page)
        self.assertNotIn("recent_history", page)
        self.assertIn("overview.stats", page)
        self.assertIn("activeTaskCount", page)

    def test_no_new_global_css(self):
        for path in HOME_FILES:
            source = _read(path)
            for attrs, _body in re.findall(
                r"<style([^>]*)>(.*?)</style>", source, flags=re.DOTALL
            ):
                self.assertIn("scoped", attrs, f"{os.path.basename(path)} 的 <style> 必须 scoped")
            self.assertNotIn(":global(", source, f"{os.path.basename(path)} 不得新增 :global 规则")

    def test_version_3_7_6_consistent(self):
        version_py = _read(VERSION_PY)
        self.assertIn('VERSION = "3.7.6"', version_py)
        with open(os.path.join(REPO_ROOT, "package.v3.json"), encoding="utf-8") as handle:
            package = json.load(handle)
        entry = package["CloudSubscribeX"]
        self.assertEqual(entry["version"], "3.7.6")
        notes = entry["history"]["v3.7.6"]
        self.assertNotRegex(notes, r"['`$]", "发版说明不得含英文单引号、反引号、$")
        # 3.7.6：发版说明改写为手机端布局清理，旧的“视觉/卡片”两处标记
        # 已不在新说明里，改断言新说明里的对应内容。
        self.assertIn("布局", notes)
        self.assertIn("格子", notes)
        self.assertNotIn("429", notes, "429 不在 3.7.6 范围内")


if __name__ == "__main__":
    unittest.main()
