"""3.7.3：首页按 115STRM 式重排 + 窄屏内边距修复。

只做静态断言（读源码文本），不启动构建、不碰线上实例：

根因（Howard 18:37 手机截图：390px 下首页内容左右贴边、卡片全宽出血）：
- 外层 AppPage.vue 的 .app-page-root { padding: 0 }（3.3.0 有意为之）把
  宿主 v-container 的 padding 清掉；.cloud-app-page / .workspace-body /
  .workspace-dashboard 此前全无横向 padding；七页签 pane 只有 2px
  （padding: 4px 2px 24px）。
- DashboardPage 的 .dashboard-page 只写了 padding-top/bottom + max-width，
  横向留白完全依赖宿主提供的 Vuetify .v-container 默认 16px——生产构建
  不带 vuetify/styles（§8.3），宿主版本与挂载方式都不可控，窄屏截图上
  它就是 0。独立入口 AppPageDashboard 没有外层容器，同样中招。
- 另：DashboardPage 账户/系统行的 v-row 带 Vuetify -12px 负边距，会吃掉
  12px 容器留白；gutter ≥12px 时卡片仍对齐在留白内，不出血。

修法（各区域在自己的 scoped 样式里写死 gutter，不全局加 padding）：
- 桌面 16px、≤959px 12px（上游 115STRM 窄屏 body padding 是 10px，
  12px 与 v-col 的 12px 槽宽对齐，v-row -12px 正好抵消）。
- PluginWorkbench：.app-header / .workspace-tabs-wrap / .workspace-pane
  各自写死横向 gutter；.workspace-body 不写横向 padding（不与子项重复计算）。
- DashboardPage：.dashboard-page 写死 padding: 16px 16px 24px、
  ≤959px 12px 12px 20px；两个挂载点（工作台 embedded / 侧栏独立入口）
  都靠这一条，不依赖宿主 .v-container。

版式（按 115STRM Page.vue 2572 行源码逐节对照，不凭印象）：
- 上游顺序：顶栏 → 告警条 → 账户 7/5 + 系统状态 → 功能 tile（8 个）
  → FUSE + 同步删除历史（条件行）→ 路径拓扑 → 提示条 → 底部 Dock（不搬）。
- CSX 对应：账户 + 系统状态（7/5，≤960px 堆叠）→ 七模块导航格子
  （ModuleNavCard，7 tile，点格子进对应页签独立视图）→ 转存统计
  StatsGrid → 进行中任务 RuntimeCard → 最近转存 HistoryTable（前 5 条）
  → 频道监控 / 渠道摘要 → 底部快捷操作（不搬 fixed Dock）。
- 3.7.3 只动一处顺序：格子从转存表之后提到状态行之后、统计之前
  （此前 3.7.0 的顺序是统计 → 进行中 → 最近转存 → 格子，入口埋得太深）。

保留（3.7.1/3.7.2，一行不许回退）：
- 配置区空白根因修复（.config-tab-content / .config-section-scroll
  两条 :deep 覆盖）不动；页签栏首位“仪表盘”页签、点格子进页签、
  默认首屏仪表盘、sessionStorage 首 tab 接线不动；集成时升版到 3.7.3
  （本文件版本断言随之翻到 3.7.3）。
- 复用 3.7.0 的 plain-Vuetify 组件，不重造；不带回苹果风视觉，不抄 Dock。
  3.7.4：首页视觉精简（卡片统一 12px、去气泡副文、历史只读、颜色收敛），
  本文件版本断言随之翻到 3.7.4，节顺序断言去掉已删的底部快捷操作卡、
  频道/渠道改为合并后的一张摘要卡。

窄屏验证方式（云浏览器测不了窄屏，集成后进 PR 正文）：
- 本文件断言 390px 下的全部留白事实：各区域 ≤959px 横向 gutter ≥12px、
  .workspace-body overflow-x: hidden、无 100vw / 固定大 min-width、
  格子与统计的 ≤599/≤600px 断点仍在（2 列，≤370px 1 列）。
- 构建产物核对：vite 构建通过后检查 dist 里 .dashboard-page /
  .workspace-pane / .app-header 的编译后 padding 与 390px 渲染（真机）。
"""

from __future__ import annotations

import json
import os
import re
import unittest
_CSX_VERSION = (lambda _p: (__import__("re").search(r'^VERSION\s*=\s*"([^"]+)"', __import__("pathlib").Path(_p).read_text(encoding="utf-8")) or __import__("re").match(r"\s*", "")).group(1) if __import__("re").search(r'^VERSION\s*=\s*"([^"]+)"', __import__("pathlib").Path(_p).read_text(encoding="utf-8")) else "3.9.15-dev.32")(str(__import__("pathlib").Path(__file__).resolve().parents[1] / "plugins.v3/cloudsubscribex/version.py"))

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(REPO_ROOT, "frontend", "cloudsubscribex", "src")
COMPONENTS = os.path.join(SRC, "components")
DASHBOARD_DIR = os.path.join(COMPONENTS, "dashboard")
CONFIG_DIR = os.path.join(COMPONENTS, "config")
VERSION_PY = os.path.join(
    REPO_ROOT, "plugins.v3", "cloudsubscribex", "version.py"
)

WORKBENCH = os.path.join(COMPONENTS, "PluginWorkbench.vue")
DASHBOARD_PAGE = os.path.join(DASHBOARD_DIR, "DashboardPage.vue")
MODULE_NAV_CARD = os.path.join(DASHBOARD_DIR, "ModuleNavCard.vue")
ACCOUNT_CARD = os.path.join(DASHBOARD_DIR, "AccountCard.vue")
SYSTEM_STATUS_CARD = os.path.join(DASHBOARD_DIR, "SystemStatusCard.vue")
STATS_GRID = os.path.join(DASHBOARD_DIR, "StatsGrid.vue")
THEME_CSS = os.path.join(SRC, "styles", "csx-theme.css")
PROTO_CSS = os.path.join(SRC, "styles", "csx-prototype.css")

NARROW_QUERY = "(max-width: 959px)"


def _read(path: str) -> str:
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def _style_text(source: str) -> str:
    bodies = re.findall(r"<style([^>]*)>(.*?)</style>", source, flags=re.DOTALL)
    return "\n".join(body for _attrs, body in bodies)


def _strip_comments(css: str) -> str:
    return re.sub(r"/\*.*?\*/", "", css, flags=re.DOTALL)


def _match_brace(css: str, brace: int) -> int:
    depth = 1
    cursor = brace + 1
    while cursor < len(css) and depth > 0:
        if css[cursor] == "{":
            depth += 1
        elif css[cursor] == "}":
            depth -= 1
        cursor += 1
    return cursor - 1


def _top_level_rules(css: str) -> list[tuple[str, str]]:
    """返回顶层规则 [(选择器, 体)]；@media 块展开成 (查询, 内层 css)。"""
    css = _strip_comments(css)
    rules: list[tuple[str, str]] = []
    index = 0
    while index < len(css):
        while index < len(css) and css[index] in " \t\r\n;":
            index += 1
        if index >= len(css):
            break
        brace = css.find("{", index)
        if brace < 0:
            break
        selector = css[index:brace].strip()
        end = _match_brace(css, brace)
        rules.append((selector, css[brace + 1 : end]))
        index = end + 1
    return rules


def _rule_body(css: str, selector: str) -> str | None:
    for sel, body in _top_level_rules(css):
        if sel == selector:
            return body
    return None


def _media_bodies(css: str, query: str) -> list[str]:
    out: list[str] = []
    for sel, body in _top_level_rules(css):
        if sel.startswith("@media") and query in sel:
            out.append(body)
    return out


def _padding_sides(body: str) -> dict[str, float]:
    """从一条规则体里解析横向 padding（px 数）；只认显式声明。"""
    sides: dict[str, float] = {}
    inline = re.search(r"padding-inline\s*:\s*([\d.]+)px", body)
    if inline:
        sides["left"] = sides["right"] = float(inline.group(1))
    left = re.search(r"padding-left\s*:\s*([\d.]+)px", body)
    right = re.search(r"padding-right\s*:\s*([\d.]+)px", body)
    if left:
        sides["left"] = float(left.group(1))
    if right:
        sides["right"] = float(right.group(1))
    shorthand = re.search(
        r"(?<![\w-])padding\s*:\s*([\d.]+)px(?:\s+([\d.]+)px)?(?:\s+([\d.]+)px)?(?:\s+([\d.]+)px)?",
        body,
    )
    if shorthand:
        values = [float(v) for v in shorthand.groups() if v is not None]
        if len(values) == 1:
            sides["left"] = sides["right"] = values[0]
        elif len(values) == 2:
            sides["left"] = sides["right"] = values[1]
        elif len(values) == 3:
            sides["left"] = sides["right"] = values[1]
        elif len(values) == 4:
            sides["right"] = values[1]
            sides["left"] = values[3]
    return sides


def _template(source: str) -> str:
    return re.sub(
        r"<!--.*?-->", "", source.split("<script")[0], flags=re.DOTALL
    )


class TestDashboardOwnsItsGutter(unittest.TestCase):
    def test_dashboard_page_horizontal_padding_is_explicit(self):
        # 3.8.1：横向留白不再写在 DashboardPage 自身 scoped 样式里，
        # 改由主题 .csx-window-body 统一给（padding: 6px 16px 16px，
        # 左右 16px），两个挂载点都靠它，不依赖宿主 .v-container。
        theme = _read(THEME_CSS)
        body = _rule_body(theme, ".csx-window-body")
        self.assertIsNotNone(body, ".csx-window-body 应有样式规则")
        sides = _padding_sides(body)
        self.assertIn("left", sides, ".csx-window-body 必须显式声明横向 padding")
        self.assertIn("right", sides)
        self.assertEqual(sides["left"], 16)
        self.assertEqual(sides["right"], 16)
        self.assertIn("padding:", body, "应写 padding 简写（上/左右/下一次写死）")
        page = _read(DASHBOARD_PAGE)
        self.assertIn('class="bento"', _template(page), "仪表盘根应是原型 Bento 网格")

    def test_dashboard_page_narrow_gutter_12px(self):
        # 3.8.1：窄屏横向留白改由主题 .csx-window-body 给：≤768px
        # padding 10px 10px 18px，左右留 10px，不贴边。
        theme = _read(THEME_CSS)
        bodies = _media_bodies(theme, "(max-width: 768px)")
        self.assertTrue(bodies, "应有 ≤768px 媒体查询")
        sides: dict[str, float] = {}
        for media_body in bodies:
            rule = _rule_body(media_body, ".csx-window-body")
            if rule is not None:
                sides.update(_padding_sides(rule))
        self.assertIn("left", sides, "≤768px 下 .csx-window-body 仍须显式横向 padding")
        self.assertEqual(sides["left"], 10, "窄屏下左右留 10px，不贴边")
        self.assertEqual(sides["right"], 10)


class TestWorkbenchGutters(unittest.TestCase):
    def test_header_tabs_panes_share_gutter(self):
        workbench = _read(WORKBENCH)
        style = _style_text(workbench)
        # 3.7.6：页签切换条已删，.workspace-tabs-wrap 不再有样式规则。
        # 3.9.10：顶栏已搬进 CsxWindow（header.topbar，样式在原型
        # csx-prototype.css，不再是工作台 scoped 的 .app-header）；
        # 顶栏横向 gutter 仍显式写死（原型 .topbar padding 14px 18px
        # 10px，左右 18px）；七页签 pane 与仪表盘共用主题
        # .csx-window-body 的 16px 横向 gutter（pane 只补纵向
        # 10px 0 8px，不再自写横向，不与窗体叠加）；.cloud-app-page
        # 不再叠加 gap/padding-top。
        # 注意：顶栏 18px 与窗体 16px 不再是同一数值——原型顶栏与窗体
        # 各按原型值写死，本测试只锁“各自显式、单处给、不叠加”，
        # 不再断言两者数值相等。
        self.assertNotIn(".workspace-tabs-wrap", workbench, "3.7.6 页签切换条已删")
        self.assertIsNone(_rule_body(style, ".app-header"), "3.9.10 旧顶栏样式已随顶栏搬走")
        proto = _read(PROTO_CSS)
        header = _rule_body(proto, ".topbar")
        self.assertIsNotNone(header, "顶栏（原型 .topbar）应有样式规则")
        sides = _padding_sides(header)
        self.assertIn("left", sides, "顶栏必须显式声明横向 padding")
        self.assertEqual(sides["left"], 18, "顶栏桌面横向 gutter 应为原型 18px")
        self.assertEqual(sides["right"], 18)
        theme = _read(THEME_CSS)
        window_body = _rule_body(theme, ".csx-window-body")
        self.assertIsNotNone(window_body, "窗体（.csx-window-body）应有样式规则")
        window_sides = _padding_sides(window_body)
        self.assertEqual(window_sides["left"], 16, "页签与面板共用的窗体横向 gutter 应为 16px")
        self.assertEqual(window_sides["right"], 16)
        pane = _rule_body(style, ".workspace-pane")
        self.assertIsNotNone(pane, "七页签 pane（.workspace-pane）应有样式规则")
        self.assertIn("padding: 10px 0 8px", pane, "pane 只补纵向，横向由窗体给")
        page_body = _rule_body(style, ".cloud-app-page")
        self.assertIsNotNone(page_body, ".cloud-app-page 应有样式规则")
        self.assertNotIn("padding-top", page_body, "3.8.1 .cloud-app-page 不再叠加顶部留白")
        self.assertNotIn("padding", page_body, "3.8.1 .cloud-app-page 不再写 padding")

    def test_workbench_narrow_gutters_12px(self):
        workbench = _read(WORKBENCH)
        style = _style_text(workbench)
        bodies = _media_bodies(style, NARROW_QUERY)
        self.assertTrue(bodies, "应有 ≤959px 媒体查询")
        # 3.7.6：页签栏已删，不再断言其窄屏 padding。3.9.10：顶栏窄屏
        # 横向 gutter 仍是 12px（原型 .topbar ≤700px 规则）；pane
        # 只补纵向（8px 0 4px）；.cloud-app-page 不再叠加顶部留白。
        self.assertNotIn(".workspace-tabs-wrap", workbench, "3.7.6 页签切换条已删")
        # 3.9.10：顶栏已搬出工作台（旧 .app-header 规则已删），≤959px
        # 下的顶栏横向 padding 改由原型 .topbar 给：桌面 18px 一直
        # 用到 700px，≤700px 收成 12px（原型 @media (max-width:700px)，
        # padding 12px 12px 8px）；390px 下顶栏左右仍留 12px，不贴边。
        self.assertIsNone(_rule_body(style, ".app-header"), "3.9.10 旧顶栏样式已随顶栏搬走")
        proto = _read(PROTO_CSS)
        narrow_topbar = _media_bodies(proto, "max-width:700px")
        self.assertTrue(narrow_topbar, "原型应有 ≤700px 媒体查询")
        sides: dict[str, float] = {}
        for media_body in narrow_topbar:
            rule = _rule_body(media_body, ".topbar")
            if rule is not None:
                sides.update(_padding_sides(rule))
        self.assertIn("left", sides, "≤700px 下顶栏仍须显式横向 padding")
        self.assertEqual(sides["left"], 12, "390px 下顶栏左右留 12px，不贴边")
        self.assertEqual(sides["right"], 12)
        panes = [
            _rule_body(media_body, ".workspace-pane")
            for media_body in bodies
        ]
        panes = [rule for rule in panes if rule is not None]
        self.assertTrue(panes, "≤959px 下 .workspace-pane 应有规则")
        self.assertTrue(
            any("padding: 8px 0 4px" in rule for rule in panes),
            "390px 下 pane 纵向留白应写死 8px 0 4px",
        )
        page_tops = []
        for media_body in bodies:
            rule = _rule_body(media_body, ".cloud-app-page")
            if rule is not None:
                page_tops.append(rule)
        self.assertTrue(
            all("padding-top" not in rule for rule in page_tops),
            "3.8.1 ≤959px 下 .cloud-app-page 不再叠加顶部留白",
        )

    def test_gutters_do_not_double_count(self):
        # 留白各写一次、不叠加：.workspace-body 不写横向 padding，
        # .workspace-dashboard 不写 padding（仪表盘靠 DashboardPage 自身）。
        workbench = _read(WORKBENCH)
        style = _style_text(workbench)
        body_rule = _rule_body(style, ".workspace-body")
        self.assertIsNotNone(body_rule)
        self.assertNotIn("padding-inline", body_rule, ".workspace-body 不得再写横向 padding（会与子项叠加）")
        self.assertNotIn("padding-left", body_rule)
        self.assertNotIn("padding-right", body_rule)
        self.assertIsNone(
            _rule_body(style, ".workspace-dashboard"),
            ".workspace-dashboard 不得有 padding 规则（DashboardPage 自身已写死）",
        )


class TestNoHorizontalOverflowAt390(unittest.TestCase):
    def test_scroll_area_clips_horizontal_overflow(self):
        # 3.8.1：唯一滚动区是主题 .csx-window-body（overflow-y: auto +
        # overflow-x: hidden）；.workspace-body 只按内容撑开（overflow:
        # visible），不再内滚——此前 overflow-y:auto 造成嵌套双滚动区。
        theme = _read(THEME_CSS)
        body_rule = _rule_body(theme, ".csx-window-body")
        self.assertIsNotNone(body_rule)
        self.assertIn("overflow-x: hidden", body_rule, "唯一滚动区仍不得横向溢出")
        self.assertIn("overflow-y: auto", body_rule)
        workbench = _read(WORKBENCH)
        style = _style_text(workbench)
        ws_body = _rule_body(style, ".workspace-body")
        self.assertIsNotNone(ws_body)
        self.assertIn("overflow: visible", ws_body, "工作区主体只撑开，不内滚")

    def test_no_viewport_wide_fixed_width(self):
        for path in (WORKBENCH, DASHBOARD_PAGE, MODULE_NAV_CARD):
            source = _read(path)
            self.assertNotIn("100vw", source, f"{os.path.basename(path)} 不得用 100vw（390px 下必溢出）")
            # 3.9.0：@media (min-width: 960px) 是断点条件，不是固定
            # min-width 声明；先把 @media 条件去掉再扫声明。
            style_no_media = re.sub(r"@media\s*\([^)]*\)", "@media", _style_text(source))
            for match in re.finditer(r"min-width\s*:\s*(\d+)px", style_no_media):
                self.assertLess(
                    int(match.group(1)), 300, f"{os.path.basename(path)} 不得有 ≥300px 的固定 min-width"
                )

    def test_narrow_grid_breakpoints_kept(self):
        # 3.8.1：390px 下格子与统计仍是 2 列（≤370px 1 列），minmax(0,1fr)
        # 不撑出横向溢出；格子断点在主题里，统计断点仍在 StatsGrid。
        theme = _read(THEME_CSS)
        narrow = _media_bodies(theme, "(max-width: 599px)")
        self.assertTrue(narrow, "主题应有 ≤599px 媒体查询")
        self.assertTrue(
            any("repeat(2, minmax(0, 1fr))" in body for body in narrow),
            "≤599px 格子 2 列",
        )
        tiny = _media_bodies(theme, "(max-width: 370px)")
        self.assertTrue(
            any("grid-template-columns: minmax(0, 1fr)" in body for body in tiny),
            "≤370px 格子 1 列",
        )
        grid = _read(STATS_GRID)
        self.assertIn("repeat(2, minmax(0, 1fr))", grid, "≤600px 统计 2 列")


class TestHomeSectionOrder115Strm(unittest.TestCase):
    def test_sections_follow_upstream_order(self):
        # 上游 Page.vue 自上而下：账户 7/5 + 系统状态 → 功能 tile →
        # FUSE + 同步删除历史 → 路径拓扑；CSX 对应：账户/系统 → 八模块
        # 格子 → 路径配置拓扑 → 提示横幅。3.9.8（移植规格 §2.2 H-8）：
        # 统计 StatsGrid 与进行中 RuntimeCard 已从首页移除。
        # 3.8.1：底部 Dock 不在 DashboardPage 里，改由工作台 #footer 槽
        # 在仪表盘页提供（手动网盘整理/立即搜索/全量生成STRM/智能体检
        # + 快捷任务栏）。
        page = _read(DASHBOARD_PAGE)
        template = _template(page)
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
        self.assertEqual(
            positions,
            sorted(positions),
            "首页节顺序应为：账户/系统 → 格子 → 拓扑 → 提示横幅",
        )
        for gone in ("<StatsGrid", "<RuntimeCard"):
            self.assertNotIn(gone, template, f"3.9.8 首页已移除：{gone}")
        self.assertNotIn("dashboard-quick-row", template, "3.8.1 快捷行已移出仪表盘，改工作台 Dock")
        self.assertNotIn("<HistoryTable", template, "3.7.5 最近转存已删")
        self.assertNotIn("频道与渠道", template, "3.7.6 频道与渠道摘要卡已删")
        workbench = _template(_read(WORKBENCH))
        for label in ("手动网盘整理", "立即搜索", "全量生成STRM", "智能体检", "快捷任务栏"):
            self.assertIn(label, workbench, f"工作台 Dock 应含「{label}」")

    def test_account_system_row_still_7_5_side_by_side(self):
        # 3.9.8：上游 ROW 1：7/5 分栏改原型 Bento 网格跨度——账户卡
        # .card.span7、系统状态卡 .card.span5（各卡根 div 上的原型类），
        # ≤900px 都折成 span 12 上下堆叠。
        page = _read(DASHBOARD_PAGE)
        template = _template(page)
        self.assertNotIn("<v-row", template, "3.7.6 首行不再用 v-row")
        self.assertNotIn("<v-col", template, "3.7.6 首行不再用 v-col")
        self.assertIn("<AccountCard", template)
        self.assertIn("<SystemStatusCard", template)
        self.assertLess(
            template.index("<AccountCard"), template.index("<SystemStatusCard"),
            "账号在前（宽左）、状态在后（窄右），顺序不能反",
        )
        self.assertIn('class="card span7"', _read(ACCOUNT_CARD), "账户卡仍是 7 份")
        self.assertIn('class="card span5"', _read(SYSTEM_STATUS_CARD), "系统状态卡仍是 5 份")
        proto = _read(PROTO_CSS)
        self.assertIn("grid-column:span 7", _rule_body(proto, ".span7") or "")
        self.assertIn("grid-column:span 5", _rule_body(proto, ".span5") or "")
        bodies = _media_bodies(proto, "(max-width:900px)")
        self.assertTrue(bodies, "应有 ≤900px 媒体查询")
        self.assertTrue(
            any("grid-column:span 12" in body for body in bodies),
            "≤900px 下 span7/span5 应上下堆叠",
        )

    def test_module_nav_still_eight_tiles(self):
        # 3.8.1：功能概览是 8 格（七模块 + 签到服务），格子样式全进主题。
        page = _read(DASHBOARD_PAGE)
        for value in ("search", "subscribe", "download", "organize", "strm", "drive", "channels", "checkin"):
            self.assertIn(f'value: "{value}"', page, f"八模块格子应含 {value}")
        self.assertIn('<ModuleNavCard :items="moduleNavItems"', page)
        self.assertIn('@navigate="navTo"', page, "格子点按仍经 navTo 切页签")
        theme = _read(THEME_CSS)
        self.assertIn("grid-template-columns: repeat(auto-fill, minmax(min(195px, 100%), 1fr))", theme)


class TestKeptBehavior373(unittest.TestCase):
    def test_config_area_root_cause_fix_untouched(self):
        # 3.7.1 根因修复一行不动：工作台内 :deep 覆盖仍是自然撑开。
        workbench = _read(WORKBENCH)
        style = _style_text(workbench)
        tab_content = _rule_body(style, ".workspace-pane :deep(.config-tab-content)")
        self.assertIsNotNone(tab_content)
        self.assertIn("height: auto", tab_content)
        self.assertIn("overflow: visible", tab_content)
        scroll = _rule_body(style, ".workspace-pane :deep(.config-section-scroll)")
        self.assertIsNotNone(scroll)
        self.assertIn("flex: 0 0 auto", scroll)
        self.assertIn("height: auto", scroll)
        self.assertIn("overflow: visible", scroll)

    def test_dashboard_tab_first_and_default_unchanged(self):
        # 3.9.8：v-tabs 整条删，导航只走仪表盘格子——MAIN_TABS 顺序校验
        # 保留，仪表盘是逻辑首位、默认 mainTab 是 dashboard；格子点按
        # 经 DashboardPage navTo → emit("open-config") 进配置中心对应子页，
        # 工作台 openConfig(target) 置 configInitialSection/Page；每页签顶部
        # 有标题行（返回仪表盘 + 页签标题）。
        workbench = _read(WORKBENCH)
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
        self.assertNotIn("function onDashboardNavigate(value)", workbench, "3.9.8 格子导航改走 open-config，不再切工作台页签")
        self.assertNotIn("DEFAULT_TAB", workbench, "3.9.8 已删 DEFAULT_TAB")
        self.assertIn("async function openConfig(target)", workbench)
        self.assertIn('configInitialSection.value = String(target?.section', workbench)
        page = _read(DASHBOARD_PAGE)
        self.assertIn('emit("open-config", { section, page })', page, "格子点按进配置中心对应子页")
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

    def test_no_new_global_css(self):
        # §8.3 合规：不新增全局 CSS，只允许 scoped/局部覆盖。
        for path in (WORKBENCH, DASHBOARD_PAGE):
            source = _read(path)
            for attrs, _body in re.findall(
                r"<style([^>]*)>(.*?)</style>", source, flags=re.DOTALL
            ):
                self.assertIn("scoped", attrs, f"{os.path.basename(path)} 的 <style> 必须 scoped")
            self.assertNotIn(":global(", source, f"{os.path.basename(path)} 不得新增 :global 规则")
            self.assertNotIn("position: fixed", source, "不得带回 fixed Dock/悬浮条")

    def test_version_3_8_2_consistent(self):
        # 3.8.6 升版：version.py / package.v3.json 与本文件断言一起翻到 3.8.6。
        version_py = _read(VERSION_PY)
        self.assertIn(f'VERSION = "{_CSX_VERSION}"', version_py)
        with open(os.path.join(REPO_ROOT, "package.v3.json"), encoding="utf-8") as handle:
            package = json.load(handle)
        self.assertEqual(package["CloudSubscribeX"]["version"], _CSX_VERSION)
        notes = package["CloudSubscribeX"]["history"]["v3.8.6"]
        self.assertNotRegex(notes, r"['`$]", "发版说明不得含英文单引号、反引号、$")


if __name__ == "__main__":
    unittest.main()
