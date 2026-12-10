"""3.9.5 移动端三项修复（Howard 2026-12-03 23:32 手机反馈，3.9.4 真机）。

1. 移动端首页底部任务快捷栏挤成两行：根因是主题
   `.csx-window-footer` 写了 `flex-wrap: wrap`，390px 下 4 个按钮 +
   快捷任务栏注脚换行成两行；原型 `.dock` 是单行横向滚动、不换行
   （`overflow-x: auto`，≤700px 只收 padding 到 `10px 12px`）。
   修法：footer 改 `flex-wrap: nowrap`，按钮 `flex-shrink: 0`；
   `.csx-spacer`（flex: 1 1 auto / min-width: 0）超宽时缩到 0，
   `.csx-dock-note` 本就 `flex-shrink: 0` + nowrap。桌面端不动：
   宽屏下内容本就一行，nowrap 与 wrap 渲染一致。
2. 配置中心有些页面还是顶部左侧返回 + 中间标题：漏改的是工作台
   七页签（PluginWorkbench.vue 的 7 个 `.pane-title-row`：左侧
   返回仪表盘文字按钮 + 居中标题 + 本页操作）。3.8.8/3.8.9 已改过
   的设置弹窗顶栏（`.config-main-header`）与移动端 Brand 栏
   （`.sidebar-brand` 承载标题/徽章/返回总览）以及窗口壳
   （CsxWindow `.csx-header-brand`）不动。修法：七页签统一换成
   原型单行导航栏（Brand 栏：圆角图标 + 标题 … 本页操作 +
   返回仪表盘 primary sm），单行不换行，标题省略、按钮不挤。
3. 配置中心里的页面无法滚动：根因是 ConfigSection 自带的
   ≤959px 规则（`.config-tab-content` height: auto /
   `.config-section-scroll` overflow: visible）是为工作台挂载点
   写的（父级高度 auto、由外层 `.csx-window-body` 统一滚动），但
   设置弹窗挂载链是定高（min(800px, 100dvh - 56px)，移动端全屏
   100dvh）且层层 overflow: hidden，取消内部滚动后内容超出即被裁、
   没有任何滚动区可滚。修法：只在弹窗内（Config.vue ≤959px，
   `.config-main-body :deep(...)`）把内层滚动接回来
   （`.config-section-scroll` 恢复 overflow-y: auto，
   `.config-tab-content` 恢复 height: 100%）；工作台挂载点另有
   PluginWorkbench 的 :deep 覆盖、ChannelEditDialog 走 Vuetify
   scrollable v-card-text，均不动。3.8.3 的移动端全屏弹窗底部
   48px（AppPage `calc(100dvh - 48px)`）是已知取舍，不动。

测试：静态源码断言（读源码文本，不启动构建、不碰线上实例）。
云端浏览器无法模拟 390px 窄屏，真机移动端验证只能由 Howard 在
手机上做，本文件不断言任何移动端真机结果。

运行：``cd <repo> && python -m unittest tests.test_csx_mobile_3_9_5 -v``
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
PROTOTYPE = os.path.join(
    os.path.dirname(REPO_ROOT),
    "your_files",
    "csx-fu-ke-yuan-xing",
    "csx-fu-ke-yuan-xing.html",
)
# 原型在 ~/workspace/your_files 下，与仓库同级；REPO_ROOT 是
# ~/workspace/moviepilot-plugins，故用 dirname(REPO_ROOT) 定位。
if not os.path.exists(PROTOTYPE):
    PROTOTYPE = os.path.expanduser(
        "~/workspace/your_files/csx-fu-ke-yuan-xing/csx-fu-ke-yuan-xing.html"
    )

THEME_CSS = os.path.join(SRC, "styles", "csx-theme.css")
WORKBENCH = os.path.join(COMPONENTS, "PluginWorkbench.vue")
CONFIG_VUE = os.path.join(COMPONENTS, "Config.vue")
CONFIG_SECTION = os.path.join(COMPONENTS, "config", "ConfigSection.vue")
CONFIG_SIDEBAR = os.path.join(COMPONENTS, "config", "ConfigSidebar.vue")
CSX_WINDOW = os.path.join(COMPONENTS, "CsxWindow.vue")
APP_PAGE = os.path.join(COMPONENTS, "AppPage.vue")
VERSION_PY = os.path.join(REPO_ROOT, "plugins.v3", "cloudsubscribex", "version.py")

# 七页签：mainTab 值 → 标题 → 原型 P 对象图标名 → 图标渐变色
#（3.9.8：mdi 圆角图标已换原型描边 SVG，.ni 渐变块 g-blue/g-pink）。
PANES = [
    ("search", "网盘搜索", "search", "g-blue"),
    ("subscribe", "订阅管理", "rss", "g-blue"),
    ("download", "下载管理", "download", "g-blue"),
    ("organize", "网盘整理", "folder", "g-blue"),
    ("strm", "STRM生成", "film", "g-blue"),
    ("drive", "网盘驱动", "drive", "g-pink"),
    ("channels", "渠道管理", "send", "g-blue"),
]

# Dock 四按钮（与原型首页 Dock 一致，顺序一致）。
DOCK_BUTTONS = ["手动网盘整理", "立即搜索", "全量生成STRM", "智能体检"]


def _read(path: str) -> str:
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def _template(source: str) -> str:
    return re.sub(r"<!--.*?-->", "", source.split("<script")[0], flags=re.DOTALL)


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
    return [body for sel, body in _top_level_rules(css) if sel.startswith("@media") and query in sel]


def _pane_block(template: str, value: str) -> str:
    """取某页签 pane 的模板块（从 v-show 起到下一页签 pane 的 v-show 止）。"""
    start = template.index(f"v-show=\"mainTab === '{value}'\"")
    rest = template[start:]
    nxt = rest.find("v-show=\"mainTab === '", 10)
    return rest if nxt < 0 else rest[:nxt]


class TestDockSingleRowScroll(unittest.TestCase):
    def test_footer_is_nowrap_with_horizontal_scroll(self):
        css = _read(THEME_CSS)
        body = _rule_body(css, ".csx-window-footer")
        self.assertIsNotNone(body, "主题应有 .csx-window-footer 规则")
        self.assertIn("flex-wrap: nowrap", body, "Dock 应单行不换行（原型 .dock 同款）")
        self.assertNotIn("flex-wrap: wrap", body, "390px 下不得再换行成两行")
        self.assertIn("overflow-x: auto", body, "超宽时横向滚动")
        self.assertIn("scrollbar-width: none", body, "滚动条隐藏（原型同款）")

    def test_footer_buttons_do_not_shrink(self):
        css = _read(THEME_CSS)
        # 选择器刻意写成 `> button` 而非 `> .csx-btn`：旧测试用
        # `.csx-btn {` 字面切规则体，带类名的选择器会抢在基准规则前
        # 被命中（见 test_csx_dock_3_8_3）。
        body = _rule_body(css, ".csx-window-footer > button")
        self.assertIsNotNone(body, "Dock 按钮应有 flex-shrink 规则")
        self.assertIn("flex-shrink: 0", body, "按钮不得被压扁")
        base = _rule_body(css, ".csx-btn")
        self.assertIn("white-space: nowrap", base, "按钮文字不换行")

    @unittest.skipUnless(
        os.path.exists(PROTOTYPE), "原型 artifact 只在本机有，CI 跳过；回归由本文件字面量断言兜底"
    )
    def test_prototype_dock_is_single_row_scroll(self):
        proto = _read(PROTOTYPE)
        # 原型有两个 <style> 块，取含 .dock 的主样式块。
        styles = re.findall(r"<style>(.*?)</style>", proto, flags=re.DOTALL)
        style = next(s for s in styles if ".dock{" in s)
        body = _rule_body(style, ".dock")
        self.assertIsNotNone(body, "原型应有 .dock 规则")
        self.assertIn("overflow-x:auto", body, "原型 Dock 横向滚动")
        self.assertNotIn("wrap", body, "原型 Dock 不换行")
        bodies_700 = _media_bodies(style, "700px")
        self.assertTrue(bodies_700, "原型应有 ≤700px 断点")
        footer_700 = _rule_body("\n".join(bodies_700), ".dock")
        self.assertIsNotNone(footer_700, "原型 ≤700px 应收 Dock padding")
        self.assertIn("10px 12px", footer_700, "原型 ≤700px Dock padding 为 10px 12px")

    def test_footer_narrow_padding_kept(self):
        css = _read(THEME_CSS)
        bodies_700 = _media_bodies(css, "max-width: 700px")
        self.assertTrue(bodies_700, "主题应有 ≤700px 断点")
        footer_700 = _rule_body("\n".join(bodies_700), ".csx-window-footer")
        self.assertIsNotNone(footer_700, "≤700px 应收 Dock padding")
        self.assertIn("10px 12px", footer_700, "≤700px Dock padding 与原型一致")

    def test_dock_buttons_and_note_unchanged(self):
        template = _template(_read(WORKBENCH))
        for label in DOCK_BUTTONS:
            self.assertIn(label, template, f"Dock 按钮 {label} 不动")
        self.assertIn("快捷任务栏", template, "Dock 右侧快捷任务栏注脚不动")
        self.assertIn('class="dock-note"', template, "Dock 注脚应用原型 .dock-note")
        self.assertIn('class="spacer"', template, "Dock spacer 不动")


class TestPaneNavBar(unittest.TestCase):
    def test_seven_panes_use_brand_nav_bar(self):
        template = _template(_read(WORKBENCH))
        self.assertEqual(
            template.count('class="pane-nav-bar"'),
            7,
            "七页签每页都应是原型单行导航栏",
        )
        self.assertEqual(template.count('title="返回仪表盘"'), 7, "七页签每页都有返回仪表盘入口（按钮带 title + 文字两处，数 title 才准）")
        for value, title, icon, tone in PANES:
            block = _pane_block(template, value)
            self.assertIn('class="pane-nav-bar"', block, f"{value} 页应有导航栏")
            self.assertIn(
                f'<h2 class="pane-nav-title">{title}</h2>',
                block,
                f"{value} 页标题应为 {title}",
            )
            self.assertIn(
                f'<span class="ni {tone}" v-html="ico(\'{icon}\')" />',
                block,
                f"{value} 页 Brand 栏原型图标应为 {icon}",
            )
            self.assertIn(
                'class="btn primary sm"',
                block,
                f"{value} 页返回仪表盘应为 primary sm（与设置页返回总览同款）",
            )
            self.assertIn(
                "@click=\"mainTab = 'dashboard'\"",
                block,
                f"{value} 页返回仪表盘应切回仪表盘",
            )

    def test_old_back_left_center_title_bar_gone(self):
        source = _read(WORKBENCH)
        for token in (
            "pane-title-row",
            "pane-back-btn",
            'class="pane-title"',
            "pane-action-btn",
            "pane-title-spacer",
        ):
            self.assertNotIn(token, source, f"旧顶栏残留 {token} 应清掉")

    def test_nav_bar_css_is_single_row(self):
        css = _style_text(_read(WORKBENCH))
        bar = _rule_body(css, ".pane-nav-bar")
        self.assertIsNotNone(bar, "应有 .pane-nav-bar 规则")
        self.assertIn("display: flex", bar)
        self.assertIn("flex-wrap: nowrap", bar, "导航栏单行不换行")
        title = _rule_body(css, ".pane-nav-title")
        self.assertIsNotNone(title, "应有 .pane-nav-title 规则")
        self.assertIn("white-space: nowrap", title)
        self.assertIn("overflow: hidden", title)
        self.assertIn("text-overflow: ellipsis", title, "窄屏下标题先省略")
        back = _rule_body(css, ".pane-nav-bar > .btn")
        self.assertIsNotNone(back, "导航栏按钮应有 flex-shrink 规则")
        self.assertIn("flex-shrink: 0", back, "返回按钮不被挤")
        # 3.9.10：A lane 重写 CheckinDashboard 时删了 .pane-nav-action-btn
        # 死样式——本页操作按钮不再有专属类，直接用原型 .btn（仍是
        # .pane-nav-bar 的直接子元素，.pane-nav-bar > .btn 的
        # flex-shrink: 0 照样兜住它们，不被挤）。
        self.assertNotIn(".pane-nav-action-btn", css, "死样式 .pane-nav-action-btn 应已清掉")
        template = _template(_read(WORKBENCH))
        for value, label, handler in (
            ("search", "手动添加", "openManualDialog()"),
            ("download", "暂停转存", "toggleTransferPause"),
        ):
            pane = _pane_block(template, value)
            bar = re.search(
                r'<div class="pane-nav-bar">(.*?)</div>', pane, flags=re.DOTALL
            ).group(1)
            self.assertIn('class="btn tonal sm"', bar, f"{value} 页操作按钮仍是原型 .btn")
            self.assertIn(label, bar, f"{value} 页操作按钮 {label} 不动")
            self.assertIn(handler, bar, f"{value} 页操作按钮接线不动")

    def test_page_actions_preserved(self):
        template = _template(_read(WORKBENCH))
        search = _pane_block(template, "search")
        self.assertIn("手动添加", search, "搜索页手动添加入口不动")
        self.assertIn("openManualDialog()", search)
        download = _pane_block(template, "download")
        self.assertIn("toggleTransferPause", download, "下载页暂停/恢复转存不动")
        self.assertIn("恢复转存", download)
        self.assertIn("暂停转存", download)
        # 3.9.8：暂停/恢复变色（:color="transferPaused ? 'success' : 'warning'"）
        # 已删——原型 .btn tonal 无 success/warning 变色形态，暂停态只剩
        # 按钮文字“恢复转存 / 暂停转存”，该单条断言无对应物，删。
        for value in ("subscribe", "organize", "strm", "drive", "channels"):
            self.assertNotIn(
                "pane-nav-action-btn",
                _pane_block(template, value),
                f"{value} 页本来就没有本页操作，不新增",
            )

    def test_already_converted_pages_untouched(self):
        config = _read(CONFIG_VUE)
        self.assertIn("config-main-header", config, "设置弹窗顶栏不动")
        self.assertIn("返回总览", config, "设置弹窗返回总览不动")
        sidebar = _read(CONFIG_SIDEBAR)
        # 3.9.8：左栏按原型 .sidebar 重做，移动端 Brand 栏（sidebar-brand）
        # 已删——左栏只剩搜索框 + 下拉结果 + 导航；返回总览只在设置顶栏。
        self.assertNotIn("sidebar-brand", sidebar, "左栏 Brand 栏应已按原型删除")
        self.assertIn("search-box", sidebar, "左栏搜索框不动")
        self.assertIn("search-results", sidebar, "左栏搜索下拉不动")
        self.assertIn("nav-item", sidebar, "左栏导航不动")
        window = _read(CSX_WINDOW)
        self.assertIn("app-ico", window, "窗口壳顶栏图标不动")
        self.assertNotIn("csx-header-brand", window, "窗口壳旧 Brand 栏应已按原型删除")


class TestConfigDialogScroll(unittest.TestCase):
    def test_dialog_restores_inner_scroll_on_mobile(self):
        # 3.9.12：3.9.5 的 ≤959px 块已删——它把 .config-section-scroll
        # 恢复成第二滚动体，与“唯一滚动体是 .stage-scroll”冲突；弹窗内
        # 滚动只靠内层 .stage-scroll（原型基规则 overflow-y:auto），
        # 根节点定高 100dvh。
        config = _read(CONFIG_VUE)
        self.assertNotIn("@media (max-width: 959px)", config, "3.9.5 的 ≤959px 块已删")
        css = _style_text(config)
        bodies_960 = _media_bodies(css, "max-width: 960px")
        self.assertTrue(bodies_960, "Config.vue 应有 ≤960px 断点")
        joined = "\n".join(bodies_960)
        root = _rule_body(joined, ".cloud-subscribe-config")
        self.assertIsNotNone(root, "≤960px 块应有根节点规则")
        self.assertIn("height: 100dvh", root, "手机档根节点定高 100dvh")
        scroll = _rule_body(joined, ".config-main-body > .stage-scroll")
        self.assertIsNotNone(scroll, "≤960px 块应有 .stage-scroll 规则")
        self.assertIn("overscroll-behavior: contain", scroll, "滚动体须补 overscroll-behavior:contain")
        proto = _read(os.path.join(SRC, "styles", "csx-prototype.css"))
        match = re.search(r"\.stage-scroll\s*\{([^}]*)\}", proto)
        self.assertIsNotNone(match, "原型 CSS 缺少 .stage-scroll 基规则")
        self.assertIn("overflow-y:auto", match.group(1).replace(" ", ""),
                        "弹窗内滚动只靠 .stage-scroll（原型基规则 overflow-y:auto）")

    def test_workbench_mount_still_uses_outer_scroll(self):
        # 3.9.12：ConfigSection 自带的 ≤959px 释放块已删；两层容器只做
        # min-height:0 + overflow:visible（基规则），工作台挂载点仍由
        # .workspace-pane :deep 覆盖（不动）。
        section_source = _read(CONFIG_SECTION)
        self.assertNotIn("@media (max-width: 959px)", section_source,
                        "ConfigSection 的 ≤959px 块已删")
        css = _style_text(section_source)
        tab = _rule_body(css, ".config-tab-content")
        self.assertIsNotNone(tab)
        self.assertIn("height: auto", tab, "工作台挂载点仍自然撑开")
        self.assertIn("overflow: visible", tab, "工作台挂载点仍不内滚")
        scroll = _rule_body(css, ".config-section-scroll")
        self.assertIsNotNone(scroll)
        self.assertIn("overflow: visible", scroll, "工作台挂载点仍不内滚")
        self.assertNotIn("overflow-y", scroll, "工作台挂载点仍不内滚（唯一滚动体是 .stage-scroll）")
        workbench = _style_text(_read(WORKBENCH))
        self.assertIn(
            ".workspace-pane :deep(.config-tab-content)",
            workbench,
            "工作台 :deep 覆盖不动",
        )
        self.assertIn(
            ".workspace-pane :deep(.config-section-scroll)",
            workbench,
            "工作台 :deep 覆盖不动",
        )

    def test_desktop_scroll_rule_unchanged(self):
        # 3.9.12：桌面端内部滚动只剩 Config.vue 的 .stage-scroll（原型
        # 基规则 overflow-y:auto）；ConfigSection 的 .config-section-scroll
        # 不再是滚动体，改 overflow:visible + flex:none + height:auto。
        css = _style_text(_read(CONFIG_SECTION))
        base = _rule_body(css, ".config-section-scroll")
        self.assertIsNotNone(base, "桌面端基准规则不动")
        self.assertIn("overflow: visible", base, "桌面端 .config-section-scroll 不再内滚")
        self.assertIn("flex: none", base, "桌面端 .config-section-scroll 不再占 flex:1")
        self.assertNotIn("overflow-y", base, "桌面端不得再有第二滚动体")
        proto = _read(os.path.join(SRC, "styles", "csx-prototype.css"))
        match = re.search(r"\.stage-scroll\s*\{([^}]*)\}", proto)
        self.assertIsNotNone(match, "原型 CSS 缺少 .stage-scroll 基规则")
        self.assertIn("overflow-y:auto", match.group(1).replace(" ", ""),
                        "桌面端内部滚动只剩 .stage-scroll")

    def test_dialog_heights_unchanged(self):
        config = _read(CONFIG_VUE)
        self.assertIn(
            "height: calc(100dvh - 80px)",
            config,
            "2026-12-08 dev.6 真机：去掉 800px 上限，设置壳填满宿主弹窗，Dock 贴底",
        )
        app_page = _read(APP_PAGE)
        self.assertIn(
            "height: calc(100dvh - 80px)",
            app_page,
            "2026-12-08 dev.5 真机回调：弹窗根预留 80px，Dock 贴底且空隙最小",
        )

    def test_all_dialog_pages_share_the_same_scroll_chain(self):
        # 设置弹窗全部子页（6 分组 + 搜索结果 + 订阅同步 4 子页）都经
        # .config-main-body 挂 ConfigSection，同一条恢复规则全覆盖。
        template = _template(_read(CONFIG_VUE))
        self.assertIn("config-main-body", template)
        # 3.9.8：搜索结果页不在 Config.vue 里——搜索改回左栏下拉定位，
        # 下拉 .search-results 住在 ConfigSidebar.vue，与内容区同链。
        self.assertIn("search-results", _read(CONFIG_SIDEBAR), "搜索结果下拉同链")
        self.assertIn("SearchChannelsPage", template, "订阅同步搜索渠道子页同链")
        self.assertIn("DownloadTransferPage", template, "订阅同步下载转存子页同链")


class TestVersion395Consistent(unittest.TestCase):
    def test_version_3_9_5_consistent(self):
        version_py = _read(VERSION_PY)
        self.assertIn(f'VERSION = "{_CSX_VERSION}"', version_py)
        with open(os.path.join(REPO_ROOT, "package.v3.json"), encoding="utf-8") as handle:
            package = json.load(handle)
        self.assertEqual(package["CloudSubscribeX"]["version"], _CSX_VERSION)
        notes = package["CloudSubscribeX"]["history"]["v3.9.5"]
        self.assertNotRegex(notes, r"['`]", "发版说明不得含英文单引号、反引号")
        self.assertNotIn("$(", notes, "发版说明不得含 $(")


if __name__ == "__main__":
    unittest.main()
