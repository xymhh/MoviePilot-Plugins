"""3.7.4：首页按 115STRM 视觉系统对照精简（只做视觉，不改功能与数据）。

只做静态断言（读源码文本），不启动构建、不碰线上实例：

对照笔记：~/workspace/goals/moviepilot-plugin-development/files/csx-3.7.4-115strm-visual.md
（D01–D30；P0 5 条、P1 7 条、P2 16 条全部做完，见各测试类 docstring 的
逐条映射；未做项见 PR 正文——本文件只断言已做的）。

3.8.1：本文件的 plain-Vuetify 方向被复刻原型方向整体取代（Howard 否定
3.8.0 线上效果后返工）：苹果风双层卡、毛玻璃窗口壳、in-flow Dock、
csx-* 主题类全部回来；下述旧断言按 3.8.1 规格重写——
- 卡片：outlined 12px → 双层卡（外层 tray 18px + 内层 card 14px）；
- 卡头：hairline + 淡 tint → 90deg 蓝粉渐变底、无底边，标题 .875rem/620；
- tile 徽章：中性 chip + 未就绪 "—" 占位 → 真实启用状态（加载中/已启用/未启用）；
- 进度条：AccountCard 的 v-progress-linear → .csx-bar 渐变填充；
- 标题行：DashboardPage 自带 slim 标题 → 窗口顶栏（CsxWindow）承载；
- 行间 token：DashboardPage scoped gap → 主题 .csx-bento gap 14px；
- 窗口宽：DashboardPage 自带 max-width → 主题 .csx-window-wrap min(1280px, 100vw-24px)。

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
_CSX_VERSION = (lambda _p: (__import__("re").search(r'^VERSION\s*=\s*"([^"]+)"', __import__("pathlib").Path(_p).read_text(encoding="utf-8")) or __import__("re").match(r"\s*", "")).group(1) if __import__("re").search(r'^VERSION\s*=\s*"([^"]+)"', __import__("pathlib").Path(_p).read_text(encoding="utf-8")) else "3.9.15-dev.29")(str(__import__("pathlib").Path(__file__).resolve().parents[1] / "plugins.v3/cloudsubscribex/version.py"))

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
# 3.8.1：视觉 token 唯一事实来源是主题文件（组件只挂类名，不写数值）。
THEME_CSS = os.path.join(SRC, "styles", "csx-theme.css")
# 3.9.8：原型类（.card/.card-in/.card-head/.bento/.tiles/.tile/.irow/.bar
# 等）与原型值住在 csx-prototype.css，主题文件只留旧 .csx-* 规则。
PROTO_CSS = os.path.join(SRC, "styles", "csx-prototype.css")
CSX_WINDOW = os.path.join(COMPONENTS, "CsxWindow.vue")
APPLE_BENTO_CARD = os.path.join(COMPONENTS, "ui", "AppleBentoCard.vue")
WORKBENCH = os.path.join(COMPONENTS, "PluginWorkbench.vue")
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
    """3.8.1：卡片改回双层卡（外层 tray 18px + 内层 card 14px），
    取代 3.7.4 的 outlined 12px 单卡；视觉数值只在主题文件里。"""

    def test_all_home_cards_are_outlined_with_12px_radius(self):
        # 3.9.8：卡片改原型双层卡（.card 外层 tray 18px + .card-in 内层 14px，
        # 原型 CSS 给）；四卡只挂 .card/.card-in 类名，不再用 AppleBentoCard。
        theme = _read(THEME_CSS)
        self.assertIn("--csx-r-bezel: 18px", theme, "外层托盘圆角应是 18px")
        self.assertIn("--csx-r-card: 14px", theme, "内层卡片圆角应是 14px")
        self.assertIn("border-radius: var(--csx-r-bezel)", theme)
        self.assertIn("border-radius: var(--csx-r-card)", theme)
        proto = _read(PROTO_CSS)
        card = proto.split(".card{")[1].split("}")[0]
        self.assertIn("border-radius:18px", card, "原型外层托盘圆角应是 18px")
        card_in = proto.split(".card-in{")[1].split("}")[0]
        self.assertIn("border-radius:14px", card_in, "原型内层卡片圆角应是 14px")
        for path in CARD_FILES:
            template = _template(_read(path))
            self.assertIn('class="card', template, f"{os.path.basename(path)} 应挂原型双层卡 .card")
            self.assertIn('class="card-in"', template, f"{os.path.basename(path)} 应挂原型内层 .card-in")
        # 统计数值行仍是紧凑行，圆角 11px（与 tile 同档）。
        self.assertIn("border-radius: 11px", _style_text(_read(STATS_GRID)), "统计数值行圆角应是 11px")

    def test_no_other_radius_values_on_home_cards(self):
        # 半径口径收进主题：四个卡片组件自身不得再写 scoped 圆角数值
        #（数值只在主题里，避免两处漂移）；StatsGrid 只许 11px。
        for path in (DASHBOARD_PAGE, ACCOUNT_CARD, SYSTEM_STATUS_CARD, MODULE_NAV_CARD):
            style = _style_text(_read(path))
            self.assertNotIn("border-radius", style, f"{os.path.basename(path)} 圆角应由主题管，不得自写")
        stats_style = _style_text(_read(STATS_GRID))
        radii = [float(m.group(1)) for m in re.finditer(r"border-radius\s*:\s*([\d.]+)px", stats_style)]
        self.assertEqual(radii, [11], f"StatsGrid 卡片圆角只许 11px，出现 {radii}")

    def test_no_apple_style_brought_back(self):
        # 3.9.8：苹果风就是规格——双层卡 + 毛玻璃窗口壳 + 顶部极光渐变
        #（原型 .window 玻璃底 + ::before 极光）全部回来；唯一仍禁的是
        # fixed 定位 Dock（Dock 是 in-flow 页脚，不悬浮）。
        proto = _read(PROTO_CSS)
        # 2026-12-08 方案 A 第 1 步：backdrop-filter 从 .window 壳移到
        # ::before 层，避免壳成为 fixed 浮层的包含块并夹住下拉；视觉不变。
        window = proto.split(".window{")[1].split("}")[0]
        self.assertNotIn(
            "backdrop-filter", window,
            "壳层不得再持有 backdrop-filter（会夹住 fixed 浮层）",
        )
        self.assertIn("background:transparent", window, "壳层背景透明，玻璃由 ::before 承担")
        glass = proto.split(".window::before{")[1].split("}")[0]
        self.assertIn(
            "backdrop-filter:blur(22px) saturate(170%)", glass,
            "毛玻璃移到 ::before 层",
        )
        top_light = proto.split(".window::after{")[1].split("}")[0]
        self.assertIn(
            "linear-gradient(180deg, rgba(91,207,250,.17)",
            top_light,
            "窗口顶部应有极光渐变",
        )
        for path in CARD_FILES:
            self.assertIn('class="card', _template(_read(path)), f"{os.path.basename(path)} 应挂原型双层卡 .card")
        for path in (CSX_WINDOW, WORKBENCH, DASHBOARD_PAGE):
            self.assertNotIn("position: fixed", _read(path), f"{os.path.basename(path)} 不得有 fixed 定位")

    def test_home_and_settings_share_radius_and_header(self):
        # 3.9.8：首页卡头与设置组头不再同档——首页卡头 .875rem/620（原型
        # .card-head h2），设置组头 .81rem/630（原型 .sgroup-head h3），组距 22px。
        proto = _read(PROTO_CSS)
        head = proto.split(".card-head h2{")[1].split("}")[0]
        self.assertIn("font-size:.875rem", head, "首页卡头标题应是 .875rem")
        self.assertIn("font-weight:620", head, "首页卡头标题应是 620")
        group_head = proto.split(".sgroup-head h3{")[1].split("}")[0]
        self.assertIn("font-size:.81rem", group_head, "设置组标题应是 .81rem")
        self.assertIn("font-weight:630", group_head, "设置组标题应是 630")
        group = proto.split(".sgroup{")[1].split("}")[0]
        self.assertIn("margin-bottom:22px", group, "设置组距应是 22px")

    def test_no_shadow_on_home_cards(self):
        # P2 D09：统一零阴影（outlined 卡 + 数值行都不带阴影）。
        for path in HOME_FILES:
            self.assertNotIn("box-shadow", _style_text(_read(path)), f"{os.path.basename(path)} 不得有阴影")


class TestCardHeaders(unittest.TestCase):
    """P0 D14 + P0 D05 + P1 D04 + P2 D18：卡头去气泡、删副文、加分隔与底色、标题 14px/600。"""

    def test_no_tonal_avatar_bubbles_on_card_headers(self):
        # 3.9.8：账户卡头像改 44px 渐变环（原型 .avatar/.face，CSS 画），
        # 不再用 v-avatar；卡头不再有 tonal 气泡。
        account = _template(_read(ACCOUNT_CARD))
        self.assertNotIn("<v-avatar", account, "账户卡头像应是 CSS 渐变环，不用 v-avatar")
        self.assertIn('class="avatar"', account, "账户卡应有 44px 渐变头像环")
        self.assertIn('class="face"', account)
        proto = _read(PROTO_CSS)
        avatar = proto.split(".avatar{")[1].split("}")[0]
        self.assertIn("width:44px", avatar, "头像环应是 44px")
        self.assertIn("linear-gradient(135deg,#2eb8f0,#f5abb9)", avatar, "头像环应是蓝粉渐变")
        for path in (DASHBOARD_PAGE, MODULE_NAV_CARD, SYSTEM_STATUS_CARD):
            self.assertNotIn(
                '<v-avatar color="primary" variant="tonal"',
                _template(_read(path)),
                f"{os.path.basename(path)} 卡头不得再有 36px tonal 气泡",
            )

    def test_card_header_icons_are_bare_18px_primary(self):
        # 3.9.8：卡头图标改原型 P 对象描边 SVG（.ci 18px、ink-blue），各卡只
        # 传 ico 名；3.7.6 频道卡已删的约束保留。
        for path, icon in (
            (ACCOUNT_CARD, "cloud"),
            (MODULE_NAV_CARD, "grid"),
            (SYSTEM_STATUS_CARD, "pulse"),
        ):
            template = _template(_read(path))
            self.assertIn(
                f"ico('{icon}')",
                template,
                f"{os.path.basename(path)} 卡头图标应是原型 SVG：{icon}",
            )
            self.assertIn('class="ci"', template, f"{os.path.basename(path)} 卡头图标应包在 .ci 里")
        proto = _read(PROTO_CSS)
        ci = proto.split(".card-head .ci{")[1].split("}")[0]
        self.assertIn("width:18px", ci, "卡头图标应是 18px")
        self.assertIn("height:18px", ci)
        self.assertIn("color:var(--ink-blue)", ci, "卡头图标应是 ink-blue")
        dashboard_template = _template(_read(DASHBOARD_PAGE))
        self.assertNotIn(
            "mdi-hub-outline",
            dashboard_template,
            "3.7.6 频道卡已删，其卡头图标不得再出现",
        )
        self.assertIn(
            "ico('route')",
            dashboard_template,
            "路径拓扑卡头图标应是原型 route",
        )
        self.assertIn(
            'channels: "send"',
            _read(MODULE_NAV_CARD),
            "渠道管理格图标应是原型 send",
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
        # 3.8.1：卡头改 90deg 蓝粉渐变底、无底边（主题 .csx-card-head），
        # 取代 3.7.4 的 hairline + 淡 tint。
        theme = _read(THEME_CSS)
        head = theme.split(".csx-card-head {")[1].split("}")[0]
        self.assertIn("linear-gradient(", head, "卡头应有 90deg 蓝粉渐变底")
        self.assertIn("rgba(91, 207, 250, 0.13)", head)
        self.assertIn("rgba(245, 171, 185, 0.13)", head)
        self.assertNotIn("border-bottom", head, "卡头不得再有底边分隔")

    def test_card_titles_are_14px_600(self):
        # 3.9.8：卡标题是原型 .card-head h2（.875rem/620），各卡直接写 <h2>。
        proto = _read(PROTO_CSS)
        title_rule = proto.split(".card-head h2{")[1].split("}")[0]
        self.assertIn("font-size:.875rem", title_rule, "卡标题应是 .875rem（14px）")
        self.assertIn("font-weight:620", title_rule, "卡标题应是 620")
        for path, title in (
            (MODULE_NAV_CARD, "功能配置概览"),
            (SYSTEM_STATUS_CARD, "系统状态"),
        ):
            self.assertIn(f"<h2>{title}</h2>", _template(_read(path)), f"{os.path.basename(path)} 卡标题应是 <h2>：{title}")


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
        # 3.8.1 翻转：未就绪占位 "—" 是已确认的线上缺陷，绝不允许再出现；
        # 格子徽章是真实启用状态（加载中 / 已启用 / 未启用）。
        card = _read(MODULE_NAV_CARD)
        self.assertNotIn("countColor", card, "3.7.6 格子不再有计数 chip")
        self.assertNotIn("countText", card, "3.7.6 格子不再有数字徽标")
        self.assertNotIn('"—"', card, "3.8.1 格子徽章绝不能再渲染“—”占位")
        self.assertNotIn('"—"', _read(DASHBOARD_PAGE), "首页任何格子不得再渲染“—”占位")
        self.assertIn('"加载中"', card, "未就绪时应显示中性“加载中”")
        self.assertIn('"已启用"', card)
        self.assertIn('"未启用"', card)
        self.assertIn('"green"', card, "已启用徽章应是原型 .badge.green")
        self.assertIn('"neutral"', card, "未启用/加载中徽章应是原型 .badge.neutral")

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
        # 3.9.8：统计图标改原型 P 对象描边 SVG（.stat-ico 18px、ink-blue），
        # 不再用 v-icon；数值行仍与 tile 同形（44px）。
        template = _template(_read(STATS_GRID))
        self.assertIn('class="stat-ico"', template, "统计图标应包在 .stat-ico 里")
        self.assertIn('v-html="ico(stat.icon)"', template, "统计图标应是原型描边 SVG")
        style = _style_text(_read(STATS_GRID))
        self.assertIn("width: 18px", style, "统计图标应是 18px")
        self.assertIn("height: 18px", style)
        self.assertIn("min-height: 44px", style, "统计数值行应与 tile 同形（44px）")
        self.assertIn("repeat(2, minmax(0, 1fr))", style, "≤600px 统计仍是 2 列（四项全留）")


class TestProgressBars(unittest.TestCase):
    """P1 D25：进度条统一 8px 蓝粉渐变，删流光动画与五段变色。"""

    def test_both_progress_bars_are_8px_blue_pink_gradient(self):
        # 3.9.8：账户卡存储条改原型 .bar（8px 圆角 999px + 蓝粉渐变填充，
        # 数值在原型 CSS 里）；进行中任务条仍是 v-progress-linear 8px。
        account = _read(ACCOUNT_CARD)
        self.assertIn('class="bar"', account, "账户卡存储条应用原型 .bar")
        proto = _read(PROTO_CSS)
        bar = proto.split(".bar{")[1].split("}")[0]
        self.assertIn("height:8px", bar, "存储条应是 8px")
        fill = proto.split(".bar > i{")[1].split("}")[0]
        self.assertIn(
            "linear-gradient(90deg,#2eb8f0,#5bcffa 55%,#f5abb9)",
            fill,
            "存储条填充应是蓝粉渐变",
        )
        runtime = _read(RUNTIME_CARD)
        self.assertIn('height="8"', runtime, "任务进度条应是 8px")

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
        # 3.9.8：tile 尺寸进原型 CSS（.tiles gap 9px / .tile
        # padding 10px 12px / min-height 44px），组件只挂类名。
        proto = _read(PROTO_CSS)
        tiles = proto.split(".tiles{")[1].split("}")[0]
        self.assertIn("gap:9px", tiles)
        tile = proto.split(".tile{")[1].split("}")[0]
        self.assertIn("padding:10px 12px", tile)
        self.assertIn("min-height:44px", tile)
        self.assertNotIn("min-height: 56px", tile)
        self.assertIn('class="tiles"', _template(_read(MODULE_NAV_CARD)), "功能格应挂 .tiles")
        self.assertIn('class="tile"', _template(_read(MODULE_NAV_CARD)), "格子应挂 .tile")

    def test_tile_icons_are_18px_and_chips_are_small_pill(self):
        # 3.9.8：tile 图标仍是 18px（原型 .tile .ti）；徽章不再是 v-chip，
        # 而是原型 .badge（绿已启用 / 中性未启用 / 中性加载中）。
        template = _template(_read(MODULE_NAV_CARD))
        self.assertIn("'ti'", template, "tile 图标应包在 .ti 里")
        self.assertIn("ico(tileIcon(item.value))", template, "tile 图标应是原型描边 SVG")
        self.assertNotIn('size="22"', template)
        self.assertNotIn("<v-chip", template, "格子徽章应是原型 .badge，不再用 v-chip")
        self.assertIn('class="badge', template)
        proto = _read(PROTO_CSS)
        ti = proto.split(".tile .ti{")[1].split("}")[0]
        self.assertIn("width:18px", ti, "tile 图标应是 18px")
        self.assertIn("height:18px", ti)


class TestRowSpacing(unittest.TestCase):
    """P1 D02 + P2 D01/D03/D06/D13/D29：行间 14px、标题 slim、删快捷操作、行高 44px。"""

    def test_row_spacing_is_single_14px_token(self):
        # 3.9.8：行间 14px 进原型 .bento（Bento 网格 gap），
        # DashboardPage 根节点只挂 .bento，不再自写 flex gap。
        proto = _read(PROTO_CSS)
        bento = proto.split(".bento{")[1].split("}")[0]
        self.assertIn("gap:14px", bento, "Bento 网格行间应统一 14px")
        self.assertIn("display:grid", bento)
        self.assertIn('class="bento"', _template(_read(DASHBOARD_PAGE)), "首页根节点应挂 .bento")
        self.assertNotIn("gap: 14px", _style_text(_read(DASHBOARD_PAGE)), "首页不得再自写 gap 数值")
        self.assertNotIn("mb-4", _template(_read(DASHBOARD_PAGE)), "模板里不得再有 mb-4 混用")

    def test_page_max_width_1280_and_gutters_kept(self):
        # 3.8.1：窗口宽 min(1280px, 100vw-24px) 在主题 .csx-window-wrap；
        # 内容区 padding 6px 16px 16px（主题 .csx-window-body）。
        # 3.9.10：主题新增 ≤960px 镜像块（设置壳镜像），960px 是
        # @media (max-width: 960px) 的断点，不是页面 max-width——
        # 注释剥离后，960px 只许出现在该媒体查询里，不得出现在
        # 任何 max-width 声明（页面宽度）中。
        theme = _read(THEME_CSS)
        self.assertIn("width: min(1280px, calc(100vw - 24px))", theme, "窗口宽应是 min(1280px, 100vw-24px)")
        css = re.sub(r"/\*.*?\*/", "", theme, flags=re.DOTALL)
        self.assertGreater(css.count("960px"), 0, "主题应有 ≤960px 镜像块")
        self.assertEqual(
            css.count("960px"),
            css.count("@media (max-width: 960px)"),
            "960px 只许出现在 @media (max-width: 960px) 断点里",
        )
        self.assertNotRegex(
            css,
            r"(?<!@media \()max-width:\s*960px",
            "不得有 max-width: 960px 的页面宽度声明",
        )
        body = theme.split(".csx-window-body {")[1].split("}")[0]
        self.assertIn("padding: 6px 16px 16px", body, "窗口内容区 padding 应是 6px 16px 16px")

    def test_standalone_title_is_slim_16px_600_without_subtitle(self):
        # 3.8.1：DashboardPage 不再自带标题行（窗口顶栏承载标题 + 副标题）；
        # 副标题是原型文案“点击任意状态或功能模块即可直达对应配置分组”。
        page = _read(DASHBOARD_PAGE)
        self.assertNotIn("dashboard-page__title", page, "首页不得再自带标题行")
        self.assertNotIn("text-h6", _template(page), "首页不得再有 20px text-h6 标题")
        self.assertNotIn("转存概览与频道监控状态", page)
        workbench = _read(WORKBENCH)
        self.assertIn('title="网盘订阅助手"', workbench, "窗口顶栏标题应是网盘订阅助手")
        self.assertIn("点击任意状态或功能模块即可直达对应配置分组", workbench, "窗口顶栏副标题应是原型文案")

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
        # 3.9.8：系统状态行进原型（.irow：44px + 顶边 hair2，首行无顶边）；
        # 进行中任务行仍是 RuntimeCard 自有样式（44px + 顶边 hairline）。
        proto = _read(PROTO_CSS)
        irow = proto.split(".irow{")[1].split("}")[0]
        self.assertIn("min-height:44px", irow, "系统状态行应是 44px")
        self.assertIn("border-top:1px solid var(--hair2)", irow, "系统状态行间应有 hairline")
        self.assertIn(".irow:first-child{ border-top:none; }", proto, "首行无顶边")
        self.assertIn('class="irow clickable"', _template(_read(SYSTEM_STATUS_CARD)), "系统状态卡应挂 .irow")
        runtime_style = _style_text(_read(RUNTIME_CARD))
        self.assertIn("min-height: 44px", runtime_style)
        self.assertIn("border-top: 1px solid", runtime_style, "任务行间应有 hairline")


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
        # 3.9.8：行内图标改原型 P 对象描边 SVG（.ri 18px、ink-blue），不再写
        # mdi/size="18"；任务 leading / 结果图标仍是 18px。
        status = _template(_read(SYSTEM_STATUS_CARD))
        for icon in ("power", "link", "clock"):
            self.assertIn(f"ico('{icon}')", status, f"状态行图标 {icon} 应是原型 SVG")
        self.assertIn('class="ri"', status, "状态行图标应包在 .ri 里")
        proto = _read(PROTO_CSS)
        ri = proto.split(".irow .ri{")[1].split("}")[0]
        self.assertIn("width:18px", ri, "状态行图标应是 18px")
        self.assertIn("height:18px", ri)
        runtime = _template(_read(RUNTIME_CARD))
        self.assertIn('size="18" />', runtime, "任务 leading / 结果图标应是 18px")

    def test_disabled_state_is_single_grey_expression(self):
        # 3.9.8：禁用态徽章是原型 .badge.red（插件状态行：启用绿 / 禁用红），
        # 不再是 Vuetify :color grey/default 两套表达。
        status = _read(SYSTEM_STATUS_CARD)
        self.assertIn("pluginEnabled ? 'green' : 'red'", status)
        self.assertNotIn(':color="pluginEnabled', status)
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
        # 3.9.8：v-tabs 整条删，导航只走仪表盘格子——MAIN_TABS 顺序校验
        # 保留，仪表盘是逻辑首位、默认 mainTab 是 dashboard；每页签顶部
        # 有标题行（返回仪表盘 + 页签标题）。格子点按不再切页签——按原型
        # 进配置中心对应子页（DashboardPage 发 open-config，工作台
        # openConfig 直达）。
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
        page = _read(DASHBOARD_PAGE)
        self.assertIn("function navTo(value)", page, "格子点按应走 DashboardPage.navTo")
        self.assertIn('emit("open-config", { section, page })', page, "格子应发 open-config 进配置中心")
        self.assertIn("async function openConfig(target)", workbench, "工作台应有 openConfig 直达子页")
        self.assertIn("configInitialSection.value = String(target?.section", workbench)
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
        self.assertIn("pane-nav-bar", template, "每页签顶部应是原型单行导航栏")
        self.assertEqual(template.count('title="返回仪表盘"'), 7, "七页签每页顶部都应有返回仪表盘入口（按钮带 title + 文字两处，数 title 才准）")

    def test_config_area_root_cause_fix_untouched(self):
        workbench = _read(os.path.join(COMPONENTS, "PluginWorkbench.vue"))
        style = _style_text(workbench)
        self.assertIn(".workspace-pane :deep(.config-tab-content)", style)
        self.assertIn(".workspace-pane :deep(.config-section-scroll)", style)
        self.assertIn("height: auto", style)
        self.assertIn("overflow: visible", style)
        self.assertIn("flex: 0 0 auto", style)

    def test_home_data_all_kept(self):
        # 功能一个不许丢：统计与进行中任务的数据仍在 /overview 里
        #（loadOverview / loadAccount 拉取，任务数仍消费），只改呈现——
        # 两张卡按原型 H-8 已从首页删掉（StatsGrid / RuntimeCard 不再挂在
        # DashboardPage 上，组件文件保留给其他挂载方复用）。
        # 3.7.5：最近转存 5 条随失败记录表删除，不再断言（统计数本身不是
        # 记录表，留着）。3.7.6：频道与渠道摘要卡已删，其数据（loadSummary /
        # channels/summary）随之删除，不再断言。
        page = _read(DASHBOARD_PAGE)
        for marker in ("loadOverview()", "loadAccount()", "plugin/${pluginId}/overview"):
            self.assertIn(marker, page, f"首页数据不得丢：{marker}")
        self.assertNotIn("<StatsGrid", page, "3.9.8 转存统计卡已按原型从首页删掉")
        self.assertNotIn("<RuntimeCard", page, "3.9.8 进行中任务卡已按原型从首页删掉")
        self.assertNotIn("频道与渠道", page, "3.7.6 频道与渠道摘要卡已删")
        self.assertNotIn("loadSummary", page, "3.7.6 汇总加载已随卡删除")
        self.assertNotIn("channels/summary", page, "3.7.6 不再调 channels/summary")
        self.assertNotIn("<HistoryTable", page)
        self.assertNotIn("recent_history", page)
        self.assertIn("stats: []", page, "overview 仍声明 stats 槽位")
        self.assertIn("activeTaskCount", page)

    def test_no_new_global_css(self):
        for path in HOME_FILES:
            source = _read(path)
            for attrs, _body in re.findall(
                r"<style([^>]*)>(.*?)</style>", source, flags=re.DOTALL
            ):
                self.assertIn("scoped", attrs, f"{os.path.basename(path)} 的 <style> 必须 scoped")
            self.assertNotIn(":global(", source, f"{os.path.basename(path)} 不得新增 :global 规则")

    def test_version_3_8_2_consistent(self):
        # 3.9.8：版本号同步升 3.9.8；发版说明禁英文单引号、反引号、$。
        version_py = _read(VERSION_PY)
        self.assertIn(f'VERSION = "{_CSX_VERSION}"', version_py)
        with open(os.path.join(REPO_ROOT, "package.v3.json"), encoding="utf-8") as handle:
            package = json.load(handle)
        entry = package["CloudSubscribeX"]
        self.assertEqual(entry["version"], _CSX_VERSION)
        notes = entry["history"]["v3.9.8"]
        self.assertNotRegex(notes, r"['`$]", "发版说明不得含英文单引号、反引号、$")
        # 3.9.8：发版说明是 Vue + Tailwind 一比一复刻原型。
        self.assertIn("复刻原型", notes)
        self.assertIn("Tailwind", notes)
        self.assertIn("v3.8.0", entry["history"], "3.8.0 发版说明应保留")


if __name__ == "__main__":
    unittest.main()
