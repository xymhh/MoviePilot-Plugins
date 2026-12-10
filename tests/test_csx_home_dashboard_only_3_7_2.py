"""3.7.2：主页只留仪表盘，七页签拆成独立视图（翻版 3.7.1 同屏总览测试）。

只做静态断言（读源码文本），不启动构建、不碰线上实例：

版式（Howard 否了 3.7.1 的同屏堆叠，“全放在首页这也叫 UI”）：
首页只留仪表盘（DashboardPage 嵌入），七页签是分开的视图、由
仪表盘模块格子或页签栏进入，不再与仪表盘同屏堆叠。页签栏最前面
加一个“仪表盘”页签；首屏默认仪表盘；仪表盘↔页签切换时滚回顶部，
页签之间切换不置顶。

保留（3.7.1 的根因修复与接线，一行不许回退）：
- 配置区空白根因是桌面端高度塌陷（3.6.5 只修了 ≤959px 移动端），
  不是 §8.3 filter 误伤：工作台内（PluginWorkbench scoped :deep）
  一律自然撑开，由唯一滚动区 .workspace-body 统一滚动；设置弹窗
  挂载链是定高，内部滚动保留。
- 详情弹窗：插件详情弹窗与主页是同一 PluginWorkbench 组件
  （AppPage 按 onClose 分流，isHostDialogPage 只换高度与返回按钮），
  同法已修；媒体详情是宿主路由（#/media?mediaid=tmdb:...），
  openMediaDetail 只改 location.hash，插件内无容器可修。

429 字段不在 3.7.2 范围内：ConfigSection 不补 step，definition.py
三项不补 step；默认值/min/max 不动（测试锁死未改）。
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
TABS_DIR = os.path.join(COMPONENTS, "tabs")
CONFIG_DIR = os.path.join(COMPONENTS, "config")
VERSION_PY = os.path.join(
    REPO_ROOT, "plugins.v3", "cloudsubscribex", "version.py"
)
DEFINITION_PY = os.path.join(
    REPO_ROOT,
    "plugins.v3",
    "cloudsubscribex",
    "drive",
    "p115",
    "definition.py",
)
VITE_CONFIG = os.path.join(REPO_ROOT, "frontend", "cloudsubscribex", "vite.config.js")
THEME_CSS = os.path.join(SRC, "styles", "csx-theme.css")

# 与 vite.config.js 的 GLOBAL_SELECTOR_RE 同义（锚定选择器开头）。
GLOBAL_SELECTOR_RE = re.compile(
    r"^(html\b|body\b|:root\b|\*\s*(?:$|[,>+~.#[:])|\.v-|\.mdi-|\.rounded(?:\b|-)|"
    r"\.elevation-\d+\b)"
)


def _read(path: str) -> str:
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def _read_repo(relpath: str) -> str:
    return _read(os.path.join(REPO_ROOT, relpath))


def _style_blocks(source: str) -> list[str]:
    return re.findall(r"<style([^>]*)>(.*?)</style>", source, flags=re.DOTALL)


def _unwrap_global(selector: str) -> str:
    out = ""
    index = 0
    while index < len(selector):
        if selector.startswith(":global(", index):
            index += len(":global(")
            depth = 1
            start = index
            while index < len(selector) and depth > 0:
                if selector[index] == "(":
                    depth += 1
                elif selector[index] == ")":
                    depth -= 1
                index += 1
            out += selector[start : index - 1]
        else:
            out += selector[index]
            index += 1
    return out


def _stripped_rules(source: str) -> list[str]:
    """按 vite.config.js 的 vuetify-filter 口径，返回会被剥掉的规则选择器。"""
    stripped: list[str] = []
    for _attrs, css in _style_blocks(source):
        css = re.sub(r"/\*.*?\*/", "", css, flags=re.DOTALL)

        def scan(block: str) -> None:
            index = 0
            size = len(block)
            while index < size:
                while index < size and block[index] in " \t\r\n;":
                    index += 1
                if index >= size:
                    break
                brace = block.find("{", index)
                if brace < 0:
                    break
                selector = block[index:brace].strip()
                depth = 1
                cursor = brace + 1
                while cursor < size and depth > 0:
                    if block[cursor] == "{":
                        depth += 1
                    elif block[cursor] == "}":
                        depth -= 1
                    cursor += 1
                body = block[brace + 1 : cursor - 1]
                if selector.startswith("@"):
                    scan(body)
                else:
                    for part in _unwrap_global(selector).split(","):
                        normalized = re.sub(r"\s+", " ", part.strip())
                        if normalized and GLOBAL_SELECTOR_RE.search(normalized):
                            stripped.append(normalized)
                index = cursor

        scan(css)
    return stripped


class TestDashboardOnlyHome(unittest.TestCase):
    def test_dashboard_tab_first_and_seven_tabs_order_unchanged(self):
        workbench = _read(os.path.join(COMPONENTS, "PluginWorkbench.vue"))
        template = re.sub(
            r"<!--.*?-->", "", workbench.split("<script")[0], flags=re.DOTALL
        )
        # 3.7.6：v-tabs 整条删，导航只走仪表盘格子——MAIN_TABS 顺序校验
        # 保留，仪表盘是逻辑首位、默认 mainTab 是 dashboard；每页签顶部
        # 有标题行（返回仪表盘 + 页签标题）。
        self.assertNotIn("<v-tabs", template, "3.7.6 页签切换条已删")
        self.assertNotIn("<v-tab", template, "3.7.6 页签切换条已删")
        self.assertIn(
            'const MAIN_TABS = ["search", "subscribe", "download", "organize", "strm", "drive", "channels"]',
            workbench,
            "MAIN_TABS 顺序校验保留",
        )
        positions = [
            template.index(f"v-show=\"mainTab === '{value}'\"")
            for value in ("dashboard", "search", "subscribe", "download", "organize", "strm", "drive", "channels")
        ]
        self.assertEqual(
            positions,
            sorted(positions),
            "仪表盘 pane 应在首位，七页签 pane 按 MAIN_TABS 顺序排列",
        )
        self.assertIn("pane-nav-bar", template, "每页签顶部应是原型单行导航栏")
        self.assertEqual(template.count('title="返回仪表盘"'), 7, "七页签每页顶部都应有返回仪表盘入口（按钮带 title + 文字两处，数 title 才准）")
        # 3.9.8：返回入口是纯文字 primary 按钮（不再挂 mdi-arrow-left 图标）。
        self.assertEqual(
            template.count('<button type="button" class="btn primary sm" title="返回仪表盘"'),
            7,
            "七页签返回入口应是同款 primary 文字按钮",
        )
        self.assertNotIn("mdi-arrow-left", template, "3.9.8 返回入口不再用 mdi 图标")

    def test_dashboard_and_panes_mutually_exclusive(self):
        workbench = _read(os.path.join(COMPONENTS, "PluginWorkbench.vue"))
        template = re.sub(
            r"<!--.*?-->", "", workbench.split("<script")[0], flags=re.DOTALL
        )
        # 仪表盘区与七个页签 pane 都在唯一滚动区 .workspace-body 里，
        # 但互斥显示：同一屏不同时出现，不再是 3.7.1 的同屏堆叠。
        body = template.split('class="workspace-body"')[1]
        self.assertIn(
            '<div v-show="mainTab === \'dashboard\'" class="workspace-dashboard">',
            body,
            "仪表盘区只在 mainTab 为 dashboard 时显示",
        )
        self.assertNotIn(
            '<div class="workspace-dashboard">', body,
            "仪表盘区不得无条件常显（3.7.1 同屏堆叠已拆）",
        )
        dashboard = re.search(
            # 3.7.5：DashboardPage 元素改多行写法（新增 module-switch-counts /
            # module-counts-ready 两个 prop 与 open-cache / immediate-search
            # 两个 emit），只断言元素与关键属性都在，不再要求单行原文。
            r'<div v-show="mainTab === \'dashboard\'" class="workspace-dashboard">\s*'
            r"<DashboardPage\b[^>]*>",
            workbench,
            flags=re.DOTALL,
        )
        self.assertIsNotNone(dashboard, "仪表盘区应复用 DashboardPage（embedded）")
        dashboard_tag = dashboard.group(0)
        for attr in (
            "embedded",
            ':api="api"',
            ':plugin-id="pluginId"',
            '@open-config="openConfig"',
        ):
            self.assertIn(attr, dashboard_tag, f"仪表盘元素应带 {attr}")
        for value in ("search", "subscribe", "download", "organize", "strm", "drive", "channels"):
            self.assertIn(
                f"v-show=\"mainTab === '{value}'\"",
                body,
                f"{value} 页签 pane 仍按 mainTab 互斥显示",
            )

    def test_default_tab_is_dashboard(self):
        workbench = _read(os.path.join(COMPONENTS, "PluginWorkbench.vue"))
        # 首屏默认仪表盘；navKey 为 channels 时仍进渠道管理；
        # sessionStorage csxMainTab 指名七页签之一时仍优先（接线不动）。
        self.assertIn(
            'ref(props.navKey === "channels" ? "channels" : "dashboard")', workbench
        )
        self.assertIn('"csxMainTab"', workbench)
        self.assertIn("MAIN_TABS.includes(saved)", workbench)
        self.assertIn('window.sessionStorage?.removeItem("csxMainTab")', workbench)
        # 3.9.8：DEFAULT_TAB 常量已删（无效导航目标不再落到订阅页，
        # 格子导航改走配置中心，见 test_default_tab_constant_is_subscribe）。
        self.assertNotIn("DEFAULT_TAB", workbench)

    def test_default_tab_constant_is_subscribe(self):
        workbench = _read(os.path.join(COMPONENTS, "PluginWorkbench.vue"))
        # 3.9.8：七页签内部默认订阅页已随 DEFAULT_TAB 删除——导航目标
        # 无效时不再落到订阅页：格子点按先查 TILE_TARGETS，无效值直接
        # 忽略（不切页签、不进配置中心）。
        self.assertNotIn('const DEFAULT_TAB = "subscribe"', workbench)
        self.assertNotIn("DEFAULT_TAB", workbench)
        page = _read(os.path.join(DASHBOARD_DIR, "DashboardPage.vue"))
        self.assertIn("const target = TILE_TARGETS[value]", page)
        self.assertIn("if (target) navToConfig(target.section, target.page)", page)

    def test_tabs_sticky_within_single_scroll_area(self):
        # 3.7.6：页签切换条已删，不再有页签栏 sticky；唯一滚动区仍是
        # 顶栏之外的外层容器。3.8.0：顶栏与滚动区都搬进 CsxWindow 壳——
        # <header> 在 .csx-window-body 之前，body 是唯一实际滚动区
        # （overflow-y: auto，见 csx-theme.css）；.workspace-body 在
        # 它里面按内容撑开（overflow: visible），不内滚。
        workbench = _read(os.path.join(COMPONENTS, "PluginWorkbench.vue"))
        style = "".join(body for _attrs, body in _style_blocks(workbench))
        self.assertNotIn(".workspace-tabs-wrap", workbench, "3.7.6 页签切换条已删")
        # 3.9.0 左侧导航栏（.workspace-sidebar）本身是 sticky 定位，
        # 不是页签栏；先去掉它再断言页签栏 sticky 已删。
        style_no_sidebar = re.sub(
            r"\.workspace-sidebar\s*\{[^}]*\}", "", style
        )
        self.assertNotIn(
            "position: sticky", style_no_sidebar, "3.7.6 不再有页签栏 sticky"
        )
        window = _read(os.path.join(COMPONENTS, "CsxWindow.vue"))
        template = window.split("<template>", 1)[1]
        self.assertLess(
            template.index("<header"),
            template.index('class="csx-window-body scroll"'),
            "顶栏应在滚动区之外（外层 flex 列），不跟内容走",
        )
        theme = _read(os.path.join(SRC, "styles", "csx-theme.css"))
        body_rule = re.search(r"\.csx-window-body\s*\{([^}]*)\}", theme)
        self.assertIsNotNone(body_rule)
        self.assertIn("overflow-y: auto", body_rule.group(1), "唯一实际滚动区是 .csx-window-body")
        self.assertIn("overflow-x: hidden", body_rule.group(1), "唯一滚动区仍不得横向溢出")
        self.assertIn("<CsxWindow", workbench, "工作台应挂 CsxWindow 窗口壳")
        body_rule = re.search(r"\.workspace-body\s*\{([^}]*)\}", style)
        self.assertIsNotNone(body_rule)
        self.assertIn("overflow: visible", body_rule.group(1), "内容容器只撑开，不内滚（3.8.1 单滚动区）")

    def test_dashboard_tab_switch_scrolls_to_top(self):
        workbench = _read(os.path.join(COMPONENTS, "PluginWorkbench.vue"))
        # 仪表盘↔页签切换时滚回顶部（仪表盘很长，不置 0 会落到页签内容中间）；
        # 页签之间切换不置 0，保持现有行为。
        self.assertIn('ref="workspaceBodyRef"', workbench)
        self.assertIn("const workspaceBodyRef = ref(null)", workbench)
        watch_body = workbench.split("watch(mainTab, (tab, prev) => {")[1].split("\n})")[0]
        self.assertIn('tab === "dashboard" || prev === "dashboard"', watch_body)
        self.assertIn("nextTick(() => {", watch_body)
        self.assertIn("workspaceBodyRef.value.scrollTop = 0", watch_body)
        self.assertNotIn("scrollIntoView", workbench, "3.7.1 的页签栏 scrollIntoView 已由 scrollTop 置 0 取代")

    def test_mobile_tab_reachability_kept(self):
        # 3.7.6：页签切换条已删，不再有 show-arrows 与 44px 页签箭头；
        # 窄屏下导航只走仪表盘格子（2 列）与每页签顶部的返回仪表盘入口。
        # 3.6.3–3.6.6 的移动端修复不回退：Dock 静态 + safe-area；
        # 390px 下工作区不挤出横向溢出。
        # 3.8.1：safe-area 改由主题 .csx-window-footer 给；唯一滚动区
        # 是 .csx-window-body，.workspace-body 只撑开不内滚。
        workbench = _read(os.path.join(COMPONENTS, "PluginWorkbench.vue"))
        template = workbench.split("<script")[0]
        self.assertNotIn("show-arrows", template, "3.7.6 页签切换条已删，不再有箭头")
        self.assertNotIn("show-arrows", workbench, "3.7.6 不再有 show-arrows")
        style = "".join(body for _attrs, body in _style_blocks(workbench))
        self.assertNotIn("height: 44px", style, "3.7.6 页签 44px 触控规则已随切换条删除")
        self.assertNotIn("min-width: 40px", style, "3.7.6 页签箭头触控宽度已随切换条删除")
        theme = _read(THEME_CSS)
        self.assertIn("env(safe-area-inset-bottom", theme, "Dock safe-area 保留（主题 .csx-window-footer）")
        body_rule = re.search(r"\.workspace-body\s*\{([^}]*)\}", style)
        self.assertIn("overflow: visible", body_rule.group(1), "工作区主体只撑开，不内滚")
        body_rule = re.search(r"\.csx-window-body\s*\{([^}]*)\}", theme)
        self.assertIn("overflow-x: hidden", body_rule.group(1), "唯一滚动区不得横向溢出")
        # 窄屏下格子仍是 2 列（≤370px 1 列），点格子进页签；每页签顶部
        # 有返回仪表盘入口，不把用户困在页签里。
        self.assertIn("repeat(2, minmax(0, 1fr))", theme, "≤599px 格子 2 列")
        self.assertIn("pane-nav-bar", template, "每页签顶部应是原型单行导航栏")
        self.assertIn("返回仪表盘", template, "窄屏下每页签都有返回仪表盘入口")


class TestDashboardNavigation(unittest.TestCase):
    def test_dashboard_tiles_switch_to_standalone_tab_views(self):
        workbench = _read(os.path.join(COMPONENTS, "PluginWorkbench.vue"))
        # 3.9.8：格子点按不再切页签——按原型进配置中心对应子页：
        # tile 目标经 TILE_TARGETS 查表，发 open-config，不跳路由、不写
        # sessionStorage；仪表盘区随 mainTab 离开 dashboard 而隐藏。
        page = _read(os.path.join(DASHBOARD_DIR, "DashboardPage.vue"))
        self.assertIn("function navTo(value)", page)
        self.assertIn("const target = TILE_TARGETS[value]", page)
        self.assertIn('emit("open-config", { section, page })', page)
        self.assertIn('@open-config="openConfig"', workbench, "格子 open-config 由工作台接住直达子页")
        self.assertIn("async function openConfig(target)", workbench)
        self.assertIn(
            '<div v-show="mainTab === \'dashboard\'" class="workspace-dashboard">',
            workbench,
            "切到页签后仪表盘区隐藏，不再同屏",
        )

    def test_embedded_prop_and_navigate_emit(self):
        page = _read(os.path.join(DASHBOARD_DIR, "DashboardPage.vue"))
        self.assertIn("embedded: { type: Boolean, default: false }", page)
        # 3.7.6：底部快捷行加 open-config（配置中心）、进行中任务卡头加
        # stop-all（停止全部），emit 随之变为五项。
        self.assertIn('defineEmits(["navigate", "open-cache", "immediate-search", "open-config", "stop-all"])', page)
        self.assertIn("function navTo(value)", page)
        # 3.9.8：格子导航改 TILE_TARGETS 查表进配置中心（签到服务进
        # extra|signin）；embedded 不再分流——8 格一律发 open-config。
        self.assertIn('checkin: { section: "extra", page: "signin" }', page)
        self.assertIn('emit("open-config", { section, page })', page)
        self.assertNotIn('if (props.embedded) emit("navigate", target)', page)
        self.assertNotIn("goTab(", page, "独立仪表盘不再写 sessionStorage")

    def test_embedded_hides_header_and_quick_actions(self):
        # 3.9.8：嵌入形态只剩一个区别——embedded prop 保留供旧调用方传，
        # 但格子点按不再按 embedded 分流，一律发 open-config 进配置中心；
        # Dock 不在仪表盘里（工作台 #footer 槽），嵌入/独立都是首页的一
        # 部分，不再分两种形态；旧快捷操作卡的标记仍不得回来。
        page = _read(os.path.join(DASHBOARD_DIR, "DashboardPage.vue"))
        template = re.sub(r"<!--.*?-->", "", page.split("<script")[0], flags=re.DOTALL)
        self.assertIn('embedded: { type: Boolean, default: false }', page)
        self.assertIn('emit("open-config", { section, page })', page)
        self.assertNotIn("dashboard-quick-row", template, "3.8.1 快捷行已移出仪表盘，改工作台 Dock")
        self.assertNotIn("dashboard-page__links", template, "3.7.4 删掉的旧快捷操作卡不得回来")
        self.assertNotIn("打开网盘订阅", template)

    def test_embedded_navigation_switches_tab(self):
        page = _read(os.path.join(DASHBOARD_DIR, "DashboardPage.vue"))
        self.assertIn('@navigate="navTo"', page, "七模块 tile 经 navTo 进配置中心")
        # 3.7.5：最近转存（失败记录表）已删，其“查看全部切搜索页签”入口随之删除。
        self.assertNotIn("@click=\"navTo('search')\"", page)
        # 3.7.6：频道卡的 @click="navTo('channels')" 已随卡删除；导航只走
        # 七模块格子——tile 发 navigate，DashboardPage 按 TILE_TARGETS 发 open-config。
        self.assertNotIn("@click=\"navTo('channels')\"", page, "3.7.6 频道卡已删，不再有直切渠道页签的按钮")
        self.assertIn("function navTo(value)", page)
        self.assertIn('emit("open-config", { section, page })', page)
        workbench = _read(os.path.join(COMPONENTS, "PluginWorkbench.vue"))
        self.assertIn('@open-config="openConfig"', workbench, "格子 open-config 由工作台接住直达子页")
        self.assertIn("async function openConfig(target)", workbench)
        # 嵌入时 tile/按钮不得带 href 跳路由——3.9.8 起首页不再有站内路由跳转。
        self.assertNotIn("#/plugin-app/CloudSubscribeX", page)
        self.assertNotIn("href: props.embedded", page)

    def test_channel_and_tg_cards_side_by_side(self):
        # 3.7.6：频道与渠道摘要卡已删（Howard 手机验 3.7.5：这张卡可删，
        # 渠道入口在格子/页签里已有），首页不再有这张卡与打开渠道管理入口。
        page = _read(os.path.join(DASHBOARD_DIR, "DashboardPage.vue"))
        template = re.sub(r"<!--.*?-->", "", page.split("<script")[0], flags=re.DOTALL)
        self.assertNotIn("频道与渠道", template, "3.7.6 频道与渠道摘要卡已删")
        self.assertNotIn("频道监控", template, "3.7.6 频道监控摘要已随卡删除")
        self.assertNotIn("dashboard-page__tg", page)
        self.assertNotIn("dashboard-page__channels", page)
        self.assertNotIn('md="6"', template, "不再有 md=6/6 两张卡并排")
        self.assertNotIn("打开渠道管理", template, "3.7.6 打开渠道管理入口已随卡删除")
        # 渠道入口仍在：七模块格子里有渠道管理 tile，点格子进配置中心渠道管理子页。
        self.assertIn('value: "channels"', page, "渠道管理入口仍在七模块格子里")
        self.assertIn('channels: { section: "extra", page: "channel" }', page)

    def test_dashboard_data_loading_unchanged(self):
        # 3.7.6：渠道摘要卡已删，汇总加载（loadSummary / channels/summary）
        # 随之删除；数据只剩 loadOverview + loadAccount 两路。
        page = _read(os.path.join(DASHBOARD_DIR, "DashboardPage.vue"))
        for call in ("loadOverview()", "loadAccount()"):
            self.assertIn(call, page, f"嵌入不改数据加载：{call}")
        self.assertNotIn("loadSummary()", page, "3.7.6 汇总加载已随渠道摘要卡删除")
        self.assertNotIn("loadSummary", page, "3.7.6 不再有 loadSummary")
        for endpoint in ("plugin/${pluginId}/overview", "ui_options?scope=drive"):
            self.assertIn(endpoint, page)
        self.assertNotIn("channels/summary", page, "3.7.6 不再调 channels/summary")
        # 复用零改动：三张卡片组件仍在（3.9.8：StatsGrid / RuntimeCard
        # 按原型 H-8 已从首页删掉，组件文件保留给其他挂载方复用）。
        for name in ("AccountCard", "SystemStatusCard", "ModuleNavCard"):
            self.assertIn(f"<{name}", page, f"复用组件不动：{name}")
        for name in ("StatsGrid", "RuntimeCard"):
            self.assertNotIn(f"<{name}", page, f"3.9.8 {name} 已按原型从首页删掉")

    def test_standalone_dashboard_still_not_embedded(self):
        app = _read(os.path.join(COMPONENTS, "AppPageDashboard.vue"))
        self.assertIn("<DashboardPage", app)
        self.assertNotIn("embedded", app, "侧边栏独立仪表盘不走 embedded")


class TestConfigAreaRootCauseFix(unittest.TestCase):
    def test_filter_strips_no_config_area_rule(self):
        # 根因定性：filter 只剥 :global 解包后以 html/body/:root/*/
        # .v-/.mdi- 开头的规则；配置区路径上（ConfigSection /
        # PluginWorkbench / TabConfigSection）一条都没有。
        for relpath in (
            os.path.join(CONFIG_DIR, "ConfigSection.vue"),
            os.path.join(COMPONENTS, "PluginWorkbench.vue"),
            os.path.join(TABS_DIR, "TabConfigSection.vue"),
        ):
            stripped = _stripped_rules(_read(relpath))
            self.assertEqual(stripped, [], f"{relpath} 不得有被 filter 剥掉的规则：{stripped}")
        # 门禁本身不动：vite.config.js 仍有 vuetify-filter。
        self.assertIn("vuetify-filter", _read(VITE_CONFIG))

    def test_workbench_overrides_inner_scroll(self):
        workbench = _read(os.path.join(COMPONENTS, "PluginWorkbench.vue"))
        style = "".join(body for _attrs, body in _style_blocks(workbench))
        tab_content = re.search(
            r"\.workspace-pane :deep\(\.config-tab-content\)\s*\{([^}]*)\}", style
        )
        self.assertIsNotNone(tab_content, "工作台内应覆盖 .config-tab-content")
        self.assertIn("height: auto", tab_content.group(1))
        self.assertIn("overflow: visible", tab_content.group(1))
        scroll = re.search(
            r"\.workspace-pane :deep\(\.config-section-scroll\)\s*\{([^}]*)\}", style
        )
        self.assertIsNotNone(scroll, "工作台内应覆盖 .config-section-scroll")
        self.assertIn("flex: 0 0 auto", scroll.group(1))
        self.assertIn("height: auto", scroll.group(1))
        self.assertIn("overflow: visible", scroll.group(1))

    def test_config_section_inner_scroll_kept_for_dialog(self):
        # 3.9.12：ConfigSection 的两层容器不再是滚动体——唯一滚动体是
        # Config.vue 的内层 .stage-scroll；.config-tab-content 与
        # .config-section-scroll 只做 min-height:0 + overflow:visible，
        # 不得再设 overflow-y:auto 或定高；#46 的 ≤959px 释放块随之删除。
        section = _read(os.path.join(CONFIG_DIR, "ConfigSection.vue"))
        self.assertRegex(
            section,
            r"\.config-tab-content\s*\{[^}]*height:\s*auto",
            "ConfigSection 仍保留结构（供设置弹窗）：.config-tab-content 是 height:auto",
        )
        self.assertRegex(
            section,
            r"\.config-tab-content\s*\{[^}]*overflow:\s*visible",
            "ConfigSection 仍保留结构（供设置弹窗）：.config-tab-content 是 overflow:visible",
        )
        scroll = re.search(r"\.config-section-scroll\s*\{([^}]*)\}", section)
        self.assertIsNotNone(scroll, "ConfigSection 缺少 .config-section-scroll 基规则")
        self.assertIn("flex: none", scroll.group(1),
                        "ConfigSection 仍保留结构（供设置弹窗）：.config-section-scroll 是 flex:none")
        self.assertIn("height: auto", scroll.group(1),
                        "ConfigSection 仍保留结构（供设置弹窗）：.config-section-scroll 是 height:auto")
        self.assertIn("overflow: visible", scroll.group(1),
                        "ConfigSection 仍保留结构（供设置弹窗）：.config-section-scroll 是 overflow:visible")
        self.assertNotIn("overflow-y", scroll.group(1),
                        ".config-section-scroll 不得再是滚动体（唯一滚动体是 .stage-scroll）")
        # 3.6.5 的 ≤959px 特例已随 3.9.12 删除（弹窗移动端不再走它）。
        self.assertNotIn("@media (max-width: 959px)", section,
                        "3.9.12：#46 的 ≤959px 释放块已删")

    def test_detail_dialog_uses_same_workbench(self):
        # 插件详情弹窗与主页是同一 PluginWorkbench（AppPage 按 onClose
        # 分流，isHostDialogPage 只换高度与返回按钮），同法已修；
        # 媒体详情是宿主路由，插件内无容器可修。
        app = _read(os.path.join(COMPONENTS, "AppPage.vue"))
        self.assertIn("<PluginWorkbench", app)
        self.assertIn("isHostDialogPage", app)
        # 3.7.5：媒体详情入口随失败记录表删除——HistoryTable.vue 已删，
        # PluginWorkbench 的 openMediaDetail（window.location.hash 接线）
        # 已随之删除。
        self.assertFalse(
            os.path.exists(os.path.join(DASHBOARD_DIR, "HistoryTable.vue")),
            "3.7.5 HistoryTable.vue 已删",
        )
        source = _read(os.path.join(COMPONENTS, "PluginWorkbench.vue"))
        self.assertNotIn("window.location.hash = String(link)", source)
        self.assertNotIn("openMediaDetail", source)

    def test_no_new_global_styles(self):
        workbench = _read(os.path.join(COMPONENTS, "PluginWorkbench.vue"))
        page = _read(os.path.join(DASHBOARD_DIR, "DashboardPage.vue"))
        for source, name in ((workbench, "PluginWorkbench.vue"), (page, "DashboardPage.vue")):
            for attrs, _body in _style_blocks(source):
                self.assertIn("scoped", attrs, f"{name} 的 <style> 必须 scoped")
        self.assertNotIn("position: fixed", workbench)
        self.assertNotIn("position: fixed", page)


class TestBackoffUntouched(unittest.TestCase):
    def test_no_step_change_for_backoff_fields(self):
        # 429 字段不在 3.7.2 范围内：前后端都不动 step。
        # 3.9.8：数字字段渲染器新增通用 :step 绑定（取字段自身的 step 定义），
        # 但 429 三项的定义里仍无 step——绑定取 undefined，不渲染 step 属性，
        # 行为与原来一致；此处锁死的是“429 字段不带 step”，不是“渲染器没有 :step”。
        section = _read(os.path.join(CONFIG_DIR, "ConfigSection.vue"))
        self.assertIn(':step="field.step"', section, "数字字段 step 应取字段定义，不写死")
        definition = _read(DEFINITION_PY)
        self.assertNotIn("step", definition, "429 定义文件不得出现 step")
        for key, default, minimum, maximum in (
            ("upload_429_backoff_base_delay", "5.0", "0.1", "300"),
            ("upload_429_backoff_factor", "2.0", "1.0", "10"),
            ("upload_429_backoff_max_delay", "60.0", "1", "3600"),
        ):
            block = re.search(
                rf'key="{key}",\s*label="[^"]*",\s*type="number",\s*'
                rf"default={re.escape(default)},\s*min={re.escape(minimum)},\s*"
                rf"max={re.escape(maximum)},",
                definition,
            )
            self.assertIsNotNone(
                block, f"{key} 的默认值/min/max 应保持原值"
            )


class TestVersion373Consistent(unittest.TestCase):
    def test_version_3_8_2_consistent(self):
        # 3.8.6 升版：version.py / package.v3.json 与断言一起翻到 3.8.6。
        version_py = _read(VERSION_PY)
        self.assertIn(f'VERSION = "{_CSX_VERSION}"', version_py)
        with open(os.path.join(REPO_ROOT, "package.v3.json"), encoding="utf-8") as handle:
            package = json.load(handle)
        entry = package["CloudSubscribeX"]
        self.assertEqual(entry["version"], _CSX_VERSION)
        notes = entry["history"]["v3.8.6"]
        self.assertNotRegex(notes, r"['`$]", "发版说明不得含英文单引号、反引号、$")
        # 3.8.6：发版说明是网盘搜索按复刻原型重做。
        self.assertIn("复刻原型", notes)
        self.assertNotIn("429", notes, "429 不在 3.8.6 范围内")


if __name__ == "__main__":
    unittest.main()
