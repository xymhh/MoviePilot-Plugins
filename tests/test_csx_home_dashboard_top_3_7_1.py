"""3.7.1：主页同屏总览（仪表盘在上、七页签在下）+ 配置区空白根因修复
的静态接线测试。

只做静态断言（读源码文本），不启动构建、不碰线上实例：

版式（推翻“首位新增总览页签”）：同一屏上仪表盘在上、七个页签在下，
不要两层。115STRM 首页版式来自删除提交 8faffeb 之前的 Page.vue
（2572 行）：顶栏 → 提示条 → 账户 + 系统状态（7/5）→ 8 格功能总览
→ FUSE + 同步删除历史行 → 路径拓扑 → 提示条 → 底部快捷 Dock。
3.7.1 只搬版式与信息架构：复用 3.7.0 已建的 plain-Vuetify 组件
（AccountCard/SystemStatusCard/StatsGrid/RuntimeCard/HistoryTable/
ModuleNavCard），不重造；不带回苹果风视觉；不抄固定 Dock；格子切
到七个页签，复用现成的 sessionStorage 首 tab 接线。

根因（写进 PR 正文的结论，测试锁死）：
- 配置区空白不是 3.7.0 新引入、不是 §8.3 filter 误伤：3.7.0 对
  ConfigSection/ConfigSidebar 只改了 44px 触摸目标与下拉 max-width/
  省略；构建后 dist 里配置区依赖的规则在 3.6.6→3.7.0 间逐条相同。
  本文件用 filter 口径复算：ConfigSection / PluginWorkbench /
  TabConfigSection 三个文件里没有任何一条会被 vuetify-filter 剥掉
  的规则（:global 解包后以 html/body/:root/*/ .v-/.mdi- 开头者）。
- 真正根因是 #46（3.6.0）把设置弹窗的内部滚动结构嵌进七页签，
  工作台挂载链全是高度 auto，.config-section-scroll 被压成 0；
  3.6.5 只在 ≤959px 修过同一塌陷，桌面端没修。修复：工作台内
  （PluginWorkbench scoped :deep）一律自然撑开，由唯一滚动区
  .workspace-body 统一滚动；设置弹窗挂载链是定高，内部滚动保留。
- 详情弹窗：插件详情弹窗与主页是同一 PluginWorkbench 组件
  （AppPage 按 onClose 分流，isHostDialogPage 只换高度与返回按钮），
  同法已修；媒体详情是宿主路由（#/media?mediaid=tmdb:...），
  openMediaDetail 只改 location.hash，插件内无容器可修。

429 字段不在 3.7.1 范围内：ConfigSection 不补 step，definition.py
三项不补 step；默认值/min/max 不动（测试锁死未改）。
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


class TestDashboardOnTop(unittest.TestCase):
    def test_dashboard_section_above_tabs_same_screen(self):
        workbench = _read(os.path.join(COMPONENTS, "PluginWorkbench.vue"))
        template = re.sub(
            r"<!--.*?-->", "", workbench.split("<script")[0], flags=re.DOTALL
        )
        # 仪表盘区、页签栏、七页签 pane 都在唯一滚动区 .workspace-body 里，
        # 且仪表盘区在页签栏之前；不要再有独立的总览页签（两层结构已推翻）。
        self.assertNotIn('<v-tab value="overview">', template)
        self.assertNotIn("overview-pane", template)
        body = template.split('class="workspace-body"')[1]
        dashboard_at = body.find("workspace-dashboard")
        tabs_at = body.find("workspace-tabs-wrap")
        search_at = body.find("search-pane")
        self.assertGreater(dashboard_at, -1, "工作台内应有仪表盘区")
        self.assertGreater(tabs_at, dashboard_at, "仪表盘区应在页签栏之上")
        self.assertGreater(search_at, tabs_at, "七页签 pane 应在页签栏之下")
        dashboard = re.search(
            r'<div class="workspace-dashboard">\s*'
            r"<DashboardPage embedded :api=\"api\" :plugin-id=\"pluginId\" "
            r"@navigate=\"onDashboardNavigate\" />",
            workbench,
        )
        self.assertIsNotNone(dashboard, "仪表盘区应复用 DashboardPage（embedded）")
        # 七页签顺序、默认订阅页、sessionStorage 首 tab 接线都不动。
        values = re.findall(r'<v-tab value="([^"]+)">', template)
        self.assertEqual(
            values,
            ["search", "subscribe", "download", "organize", "strm", "drive", "channels"],
        )
        self.assertIn(
            'ref(props.navKey === "channels" ? "channels" : "subscribe")', workbench
        )
        self.assertIn('"csxMainTab"', workbench)
        self.assertIn("MAIN_TABS", workbench)

    def test_tabs_sticky_within_single_scroll_area(self):
        workbench = _read(os.path.join(COMPONENTS, "PluginWorkbench.vue"))
        style = "".join(body for _attrs, body in _style_blocks(workbench))
        tabs_wrap = re.search(r"\.workspace-tabs-wrap\s*\{([^}]*)\}", style)
        self.assertIsNotNone(tabs_wrap, "页签栏应有样式规则")
        self.assertIn("position: sticky", tabs_wrap.group(1), "页签栏随仪表盘区进滚动区后应吸顶")
        self.assertIn("top: 0", tabs_wrap.group(1))
        body_rule = re.search(r"\.workspace-body\s*\{([^}]*)\}", style)
        self.assertIsNotNone(body_rule)
        self.assertIn("overflow-y: auto", body_rule.group(1), "唯一滚动区仍是 .workspace-body")

    def test_dashboard_tiles_switch_tabs_directly(self):
        workbench = _read(os.path.join(COMPONENTS, "PluginWorkbench.vue"))
        self.assertIn("function onDashboardNavigate(value)", workbench)
        self.assertIn("if (!MAIN_TABS.includes(value)) return", workbench)
        self.assertIn("mainTab.value = value", workbench)
        # 切页签后把页签栏滚到视口顶（仪表盘区很长，不滚会停在原地）。
        self.assertIn("tabsWrapRef.value?.scrollIntoView?.({block: \"start\"})", workbench)
        self.assertIn('ref="tabsWrapRef"', workbench)


class TestDashboardEmbedded(unittest.TestCase):
    def test_embedded_prop_and_navigate_emit(self):
        page = _read(os.path.join(DASHBOARD_DIR, "DashboardPage.vue"))
        self.assertIn("embedded: {type: Boolean, default: false}", page)
        self.assertIn('defineEmits(["navigate"])', page)
        self.assertIn("function navTo(value)", page)
        self.assertIn('if (props.embedded) emit("navigate", value)', page)
        self.assertIn("else goTab(value)", page, "独立仪表盘保持写 sessionStorage")

    def test_embedded_hides_header_and_quick_actions(self):
        page = _read(os.path.join(DASHBOARD_DIR, "DashboardPage.vue"))
        self.assertIn('v-if="!props.embedded"', page)
        quick_at = page.find('<v-card v-if="!props.embedded" variant="outlined">')
        self.assertGreater(quick_at, 0, "底部快捷操作卡应在嵌入时隐藏")
        self.assertIn("快捷操作", page[quick_at : quick_at + 800])
        self.assertIn("打开网盘订阅", page[quick_at : quick_at + 800])

    def test_embedded_navigation_switches_tab(self):
        page = _read(os.path.join(DASHBOARD_DIR, "DashboardPage.vue"))
        self.assertIn('@navigate="navTo"', page, "七模块 tile 经 navTo 直切页签")
        self.assertIn("@click=\"navTo('search')\"", page, "查看全部切搜索页签")
        self.assertIn("@click=\"navTo('channels')\"", page, "打开渠道管理切渠道页签")
        # 嵌入时 tile/按钮不得带 href 跳路由。
        self.assertIn("href: props.embedded", page)
        self.assertIn(":href=\"props.embedded ? undefined : '#/plugin-app/CloudSubscribeX/main'\"", page)
        self.assertIn(
            ":href=\"props.embedded ? undefined : '#/plugin-app/CloudSubscribeX/channels'\"",
            page,
        )

    def test_channel_and_tg_cards_side_by_side(self):
        page = _read(os.path.join(DASHBOARD_DIR, "DashboardPage.vue"))
        row = re.search(
            r"<v-row class=\"mb-4\">\s*<v-col cols=\"12\" md=\"6\" class=\"d-flex\">"
            r".*?dashboard-page__tg.*?dashboard-page__channels.*?</v-row>",
            page,
            flags=re.DOTALL,
        )
        self.assertIsNotNone(row, "频道监控 + 渠道摘要应 md=6/6 并排")
        self.assertIn('class="dashboard-page__tg flex-grow-1"', page)
        self.assertIn('class="dashboard-page__channels flex-grow-1"', page)

    def test_dashboard_data_loading_unchanged(self):
        page = _read(os.path.join(DASHBOARD_DIR, "DashboardPage.vue"))
        for call in ("loadOverview()", "loadSummary()", "loadAccount()"):
            self.assertIn(call, page, f"嵌入不改数据加载：{call}")
        for endpoint in ("plugin/${pluginId}/overview", "channels/summary", "ui_options?scope=drive"):
            self.assertIn(endpoint, page)
        # 复用零改动：六个卡片组件仍在。
        for name in ("AccountCard", "SystemStatusCard", "ModuleNavCard", "StatsGrid", "RuntimeCard", "HistoryTable"):
            self.assertIn(f"<{name}", page, f"复用组件不动：{name}")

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
        # 设置弹窗挂载链是定高，内部滚动保留：ConfigSection 自己的
        # height: 100% 与 flex: 1 1 0 不动，只在工作台内被 :deep 覆盖。
        section = _read(os.path.join(CONFIG_DIR, "ConfigSection.vue"))
        self.assertRegex(
            section,
            r"\.config-tab-content\s*\{[^}]*height:\s*100%",
            "ConfigSection 仍保留内部滚动结构（供设置弹窗）",
        )
        self.assertRegex(
            section,
            r"\.config-section-scroll\s*\{[^}]*flex:\s*1 1 0",
            "ConfigSection 仍保留内部滚动结构（供设置弹窗）",
        )
        # 3.6.5 的 ≤959px 特例保留（弹窗移动端仍走它）。
        self.assertIn("@media (max-width: 959px)", section)

    def test_detail_dialog_uses_same_workbench(self):
        # 插件详情弹窗与主页是同一 PluginWorkbench（AppPage 按 onClose
        # 分流，isHostDialogPage 只换高度与返回按钮），同法已修；
        # 媒体详情是宿主路由，插件内无容器可修。
        app = _read(os.path.join(COMPONENTS, "AppPage.vue"))
        self.assertIn("<PluginWorkbench", app)
        self.assertIn("isHostDialogPage", app)
        history = _read(os.path.join(DASHBOARD_DIR, "HistoryTable.vue"))
        self.assertIn("#/media?mediaid=tmdb:", history, "媒体详情走宿主路由")
        for name in ("PluginWorkbench.vue", "DashboardPage.vue"):
            source = _read(
                os.path.join(COMPONENTS, name)
                if name == "PluginWorkbench.vue"
                else os.path.join(DASHBOARD_DIR, name)
            )
            self.assertIn("window.location.hash = String(link)", source)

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
        # 429 字段不在 3.7.1 范围内：前后端都不动 step。
        section = _read(os.path.join(CONFIG_DIR, "ConfigSection.vue"))
        self.assertNotIn(":step=", section, "数字字段渲染器不得补 step")
        definition = _read(DEFINITION_PY)
        self.assertNotIn("step=0.1", definition, "429 三项不得补 step")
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


class TestVersion371Consistent(unittest.TestCase):
    def test_version_3_7_1_consistent(self):
        version_py = _read(VERSION_PY)
        self.assertIn('VERSION = "3.7.1"', version_py)
        with open(os.path.join(REPO_ROOT, "package.v3.json"), encoding="utf-8") as handle:
            package = json.load(handle)
        entry = package["CloudSubscribeX"]
        self.assertEqual(entry["version"], "3.7.1")
        notes = entry["history"]["v3.7.1"]
        self.assertNotRegex(notes, r"['`$]", "发版说明不得含英文单引号、反引号、$")
        self.assertIn("仪表盘在上", notes)
        self.assertIn("配置区", notes)
        self.assertNotIn("429", notes, "429 不在 3.7.1 范围内")


if __name__ == "__main__":
    unittest.main()
