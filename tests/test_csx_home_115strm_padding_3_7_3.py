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
STATS_GRID = os.path.join(DASHBOARD_DIR, "StatsGrid.vue")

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
        # 3.7.3 根因：此前 .dashboard-page 只写 padding-top/bottom，横向
        # 全靠宿主 .v-container（生产构建不带 vuetify/styles），窄屏上就是 0。
        # 此后横向留白必须写死在自身 scoped 样式里，两个挂载点都靠它。
        page = _read(DASHBOARD_PAGE)
        style = _style_text(page)
        body = _rule_body(style, ".dashboard-page")
        self.assertIsNotNone(body, ".dashboard-page 应有样式规则")
        sides = _padding_sides(body)
        self.assertIn("left", sides, ".dashboard-page 必须显式声明横向 padding（不得只靠宿主 .v-container）")
        self.assertIn("right", sides)
        self.assertEqual(sides["left"], 16)
        self.assertEqual(sides["right"], 16)
        self.assertIn("padding:", body, "应写 padding 简写（上/左右/下一次写死），不是只补 padding-top/bottom")

    def test_dashboard_page_narrow_gutter_12px(self):
        page = _read(DASHBOARD_PAGE)
        style = _style_text(page)
        bodies = _media_bodies(style, NARROW_QUERY)
        self.assertTrue(bodies, "应有 ≤959px 媒体查询")
        sides: dict[str, float] = {}
        for media_body in bodies:
            rule = _rule_body(media_body, ".dashboard-page")
            if rule is not None:
                sides.update(_padding_sides(rule))
        self.assertIn("left", sides, "≤959px 下 .dashboard-page 仍须显式横向 padding")
        self.assertEqual(sides["left"], 12, "390px 下左右留 12px，不贴边")
        self.assertEqual(sides["right"], 12)


class TestWorkbenchGutters(unittest.TestCase):
    def test_header_tabs_panes_share_gutter(self):
        workbench = _read(WORKBENCH)
        style = _style_text(workbench)
        # 3.7.6：页签切换条已删，.workspace-tabs-wrap 不再有样式规则；
        # 顶栏与七页签 pane 的横向 gutter 仍写死 16px，页面顶部留白改由
        # .cloud-app-page 的 padding-top: 16px 保证。
        self.assertNotIn(".workspace-tabs-wrap", workbench, "3.7.6 页签切换条已删")
        for selector, label in (
            (".app-header", "顶栏"),
            (".workspace-pane", "七页签 pane"),
        ):
            body = _rule_body(style, selector)
            self.assertIsNotNone(body, f"{label}（{selector}）应有样式规则")
            sides = _padding_sides(body)
            self.assertIn("left", sides, f"{label}必须显式声明横向 padding")
            self.assertEqual(sides["left"], 16, f"{label}桌面横向 gutter 应为 16px")
            self.assertEqual(sides["right"], 16)
        page_body = _rule_body(style, ".cloud-app-page")
        self.assertIsNotNone(page_body, ".cloud-app-page 应有样式规则")
        self.assertIn("padding-top: 16px", page_body, "桌面页面顶部留白应写死 16px")

    def test_workbench_narrow_gutters_12px(self):
        workbench = _read(WORKBENCH)
        style = _style_text(workbench)
        bodies = _media_bodies(style, NARROW_QUERY)
        self.assertTrue(bodies, "应有 ≤959px 媒体查询")
        # 3.7.6：页签栏已删，不再断言其窄屏 padding；顶栏与七页签 pane
        # 的窄屏横向 gutter 仍是 12px，页面顶部留白改由 .cloud-app-page
        # 的 padding-top: 12px 保证。
        self.assertNotIn(".workspace-tabs-wrap", workbench, "3.7.6 页签切换条已删")
        for selector, label in (
            (".app-header", "顶栏"),
            (".workspace-pane", "七页签 pane"),
        ):
            sides: dict[str, float] = {}
            for media_body in bodies:
                rule = _rule_body(media_body, selector)
                if rule is not None:
                    sides.update(_padding_sides(rule))
            self.assertIn("left", sides, f"≤959px 下{label}仍须显式横向 padding")
            self.assertEqual(sides["left"], 12, f"390px 下{label}左右留 12px，不贴边")
            self.assertEqual(sides["right"], 12)
        page_tops = []
        for media_body in bodies:
            rule = _rule_body(media_body, ".cloud-app-page")
            if rule is not None:
                page_tops.append(rule)
        self.assertTrue(page_tops, "≤959px 下 .cloud-app-page 应有规则")
        self.assertTrue(
            any("padding-top: 12px" in rule for rule in page_tops),
            "390px 下页面顶部留白应写死 12px",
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
        workbench = _read(WORKBENCH)
        style = _style_text(workbench)
        body_rule = _rule_body(style, ".workspace-body")
        self.assertIsNotNone(body_rule)
        self.assertIn("overflow-x: hidden", body_rule, "唯一滚动区仍不得横向溢出")
        self.assertIn("overflow-y: auto", body_rule)

    def test_no_viewport_wide_fixed_width(self):
        for path in (WORKBENCH, DASHBOARD_PAGE, MODULE_NAV_CARD):
            source = _read(path)
            self.assertNotIn("100vw", source, f"{os.path.basename(path)} 不得用 100vw（390px 下必溢出）")
            for match in re.finditer(r"min-width\s*:\s*(\d+)px", _style_text(source)):
                self.assertLess(
                    int(match.group(1)), 300, f"{os.path.basename(path)} 不得有 ≥300px 的固定 min-width"
                )

    def test_narrow_grid_breakpoints_kept(self):
        # 390px 下格子与统计仍是 2 列（≤370px 1 列），minmax(0,1fr) 不撑出横向溢出。
        card = _read(MODULE_NAV_CARD)
        self.assertIn("repeat(2, minmax(0, 1fr))", card, "≤599px 格子 2 列")
        self.assertIn("grid-template-columns: minmax(0, 1fr)", card, "≤370px 格子 1 列")
        grid = _read(STATS_GRID)
        self.assertIn("repeat(2, minmax(0, 1fr))", grid, "≤600px 统计 2 列")


class TestHomeSectionOrder115Strm(unittest.TestCase):
    def test_sections_follow_upstream_order(self):
        # 上游 Page.vue 自上而下：账户 7/5 + 系统状态 → 功能 tile →
        # FUSE + 同步删除历史 → 路径拓扑；CSX 对应：账户/系统 → 七模块
        # 格子 → 统计 → 进行中 → 底部快捷行。3.7.5：最近转存（失败记录表）
        # 已删，不在顺序里。3.7.6：频道与渠道摘要卡已删，底部快捷行
        # 补第 4 个「配置中心」，是首页最后一节。
        page = _read(DASHBOARD_PAGE)
        template = _template(page)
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
        self.assertEqual(
            positions,
            sorted(positions),
            "首页节顺序应为：账户/系统 → 格子 → 统计 → 进行中 → 快捷行",
        )
        self.assertNotIn("<HistoryTable", template, "3.7.5 最近转存已删")
        self.assertNotIn("频道与渠道", template, "3.7.6 频道与渠道摘要卡已删")

    def test_account_system_row_still_7_5_side_by_side(self):
        # 上游 ROW 1：7/5 分栏（≤900px 堆叠）；CSX 用 Vuetify md 断点
        # （960px，最接近的标准断点），不是上下堆大卡片。
        # 3.7.6：首行不再用 v-row/v-col，改普通 flex div（.dashboard-top-row），
        # 7/5 分栏比写死为 flex: 7 1 0 / 5 1 0，≤959px 改上下堆叠。
        page = _read(DASHBOARD_PAGE)
        template = _template(page)
        self.assertNotIn("<v-row", template, "3.7.6 首行不再用 v-row")
        self.assertNotIn("<v-col", template, "3.7.6 首行不再用 v-col")
        row = re.search(
            r'<div class="dashboard-top-row">\s*'
            r'<div class="dashboard-top-col dashboard-top-col--main">\s*<AccountCard'
            r".*?"
            r'<div class="dashboard-top-col dashboard-top-col--side">\s*<SystemStatusCard',
            template,
            flags=re.DOTALL,
        )
        self.assertIsNotNone(row, "账户 7 / 系统状态 5 应并排（flex 7/5），≤959px 才堆叠")
        style = _style_text(page)
        self.assertIn("flex: 7 1 0", style, "账户列仍是 7 份")
        self.assertIn("flex: 5 1 0", style, "系统状态列仍是 5 份")
        bodies = _media_bodies(style, NARROW_QUERY)
        self.assertTrue(
            any(
                "flex-direction: column" in (_rule_body(body, ".dashboard-top-row") or "")
                for body in bodies
            ),
            "≤959px 下首行应上下堆叠",
        )

    def test_module_nav_still_seven_tiles(self):
        page = _read(DASHBOARD_PAGE)
        for value in ("search", "subscribe", "download", "organize", "strm", "drive", "channels"):
            self.assertIn(f'value: "{value}"', page, f"七模块格子应含 {value}")
        self.assertIn('<ModuleNavCard :items="moduleNavItems"', page)
        self.assertIn('@navigate="navTo"', page, "格子点按仍经 navTo 切页签")
        card = _read(MODULE_NAV_CARD)
        self.assertIn("grid-template-columns: repeat(auto-fill, minmax(195px, 1fr))", card)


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
        # 3.7.6：v-tabs 整条删，导航只走仪表盘格子——MAIN_TABS 顺序校验
        # 保留，仪表盘是逻辑首位、默认 mainTab 是 dashboard；每页签顶部
        # 有标题行（返回仪表盘 + 页签标题），格子点按经 onDashboardNavigate 切页签。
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

    def test_version_3_7_7_consistent(self):
        # 3.7.7 集成升版：version.py / package.v3.json 与本文件断言一起翻到 3.7.7。
        version_py = _read(VERSION_PY)
        self.assertIn('VERSION = "3.7.7"', version_py)
        with open(os.path.join(REPO_ROOT, "package.v3.json"), encoding="utf-8") as handle:
            package = json.load(handle)
        self.assertEqual(package["CloudSubscribeX"]["version"], "3.7.7")


if __name__ == "__main__":
    unittest.main()
