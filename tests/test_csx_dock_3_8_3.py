"""3.8.3 Dock 缺陷修复测试：宿主弹窗模式下底部 Dock 不可见。

根因（3.8.2 真机实测，1919x998 视口，见 AppPage.vue 注释）：
- 插件页以宿主弹窗（Vuetify v-dialog）打开时，弹窗上下各有 24px 边距，
  内容盒只有 100dvh - 48px（约 950px）。
- 弹窗根 `.app-page-root.is-host-dialog-page` 却写了 `height: 100dvh`
  （998px），比内容盒高出 48px，多出的部分被弹窗裁掉。
- 窗口是 flex 列（顶栏 / 可滚 body / 页脚 Dock），Dock 高约 55px，
  正好落在被裁区里：Dock 在 y 966→1021，按钮从约 y 976 起，全部在
  裁剪线（约 y 975）之下。DOM 里有“快捷任务栏”，线上看不见；
  仪表盘滚到底只能看到最后一张卡“进行中任务”。
- 注意这不是 3.8.2 的回归：footer 模板、CsxWindow 结构、窗口/body/
  footer 的 CSS 规则在 3.8.1 与 3.8.2 构建产物里逐字节相同，3.8.2
  唯一布局改动是 `.csx-bento { align-items: start }`（只缩短内容，
  藏不住 flex 页脚）。缺陷是弹窗根高度自写下就潜伏的，3.8.2 验证
  恰好走了弹窗入口才暴露；3.8.1 的 Dock 是在路由入口看到的。

修复：弹窗根高度改为 `calc(100dvh - 48px)`（AppPage 与
AppPageDashboard 两处同款规则），与路由模式扣 64px 顶栏、测试弹窗
扣 48px 是同一算法。Dock 保持 in-flow 页脚，绝不改 fixed/sticky。

只做静态断言（读源码文本 + 已构建的 dist，不启动构建、不碰线上实例）：
- footer 槽在滚动容器外、body 为 flex:1 且 min-height:0 可内滚、
  footer flex-shrink:0（源码 + 构建产物）。
- 弹窗根高度是 calc(100dvh - 48px)（源码 + 构建产物），不再是 100dvh；
  路由模式仍是 calc(100dvh - 64px)。
- Dock 几何不变量：footer 高（padding 10+10 + 按钮 min-height 34 +
  border 1 = 55px）> 弹窗超出的 0px，按钮落在窗口内。
- 版本号不由本测试锁定（3.8.3 由协调员在集成时统一升）。

dist 断言读已构建产物（plugins.v3/cloudsubscribex/dist）：发版流程先
`pnpm build` 再跑全量单测；本地未构建时相关用例会明确失败并提示
先构建（不静默跳过）。

运行：``cd <repo> && python -m unittest tests.test_csx_dock_3_8_3 -v``
"""

from __future__ import annotations

import os
import re
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(REPO_ROOT, "frontend", "cloudsubscribex", "src")
COMPONENTS = os.path.join(SRC, "components")
DIST = os.path.join(REPO_ROOT, "plugins.v3", "cloudsubscribex", "dist", "assets")

THEME_CSS = os.path.join(SRC, "styles", "csx-theme.css")
CSX_WINDOW = os.path.join(COMPONENTS, "CsxWindow.vue")
WORKBENCH = os.path.join(COMPONENTS, "PluginWorkbench.vue")
APP_PAGE = os.path.join(COMPONENTS, "AppPage.vue")
APP_PAGE_DASHBOARD = os.path.join(COMPONENTS, "AppPageDashboard.vue")

# 宿主弹窗（Vuetify v-dialog）上下边距：线上实测各约 24px，内容盒
# 高 = 100dvh - 48px；与 ConfigAutoSubscribeTestDialog /
# ConfigSourceTestDialog 里既有的 calc(100dvh - 48px) 同一口径。
DIALOG_MARGIN_PX = 24
DIALOG_CHROME_PX = 80  # 2026-12-08 dev.5 真机验后回调：96px 空隙过大（普通页 80–100px、短页约 235px），80px 以 Dock 贴底且 55px 完整可见为准


def _read(path: str) -> str:
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def _style_text(source: str) -> str:
    bodies = re.findall(r"<style([^>]*)>(.*?)</style>", source, flags=re.DOTALL)
    return "\n".join(body for _attrs, body in bodies)


def _template(source: str) -> str:
    return re.sub(r"<!--.*?-->", "", source.split("<script")[0], flags=re.DOTALL)


def _dist_css(basename_pattern: str, what: str) -> str:
    """dist 里按文件名前缀取构建产物 CSS（未构建时明确失败，不静默跳过）。"""
    names = sorted(name for name in os.listdir(DIST) if re.match(basename_pattern, name))
    assert names, (
        f"dist 未构建：先跑 pnpm build（frontend/cloudsubscribex），"
        f"再跑本测试（发版流程亦然）；缺 {what}"
    )
    return _read(os.path.join(DIST, names[-1]))


def _dist_theme_css() -> str:
    return _dist_css(r"csx-theme-[A-Za-z0-9_-]+\.css", "csx-theme CSS")


def _rule_block(css: str, selector: str) -> str:
    """取 CSS 里 selector { ... } 的第一块体（选择器按字面给；源码与
    压缩后的构建产物（`{` 前无空格）都支持）。"""
    match = re.search(re.escape(selector) + r"\s*\{", css)
    assert match, f"CSS 里找不到规则：{selector}"
    start = match.start()
    return css[start:].split("}", 1)[0]


class TestDockFlexPreconditions(unittest.TestCase):
    """Dock 可见的必要条件：页脚在滚动区外、body 可缩可滚、页脚不伸缩。"""

    def test_footer_slot_is_sibling_after_scroll_body(self):
        # CsxWindow：footer 是 body 的兄弟（在滚动容器外），不是 body 的子节点——
        # 否则 Dock 会随内容滚动，滚到底才出现、平时看不见。
        template = _template(_read(CSX_WINDOW))
        # 3.9.8：body 是原型 .scroll 修饰的 .csx-window-body，footer 是
        # 原型 .dock（#footer slot）。
        body_open = template.index('class="csx-window-body scroll"')
        footer_open = template.index("<footer")
        self.assertLess(body_open, footer_open, "footer 应在 body 之后")
        between = template[body_open:footer_open]
        self.assertIn("</div>", between, "body 的 div 应在 footer 之前闭合（footer 在滚动容器外）")
        self.assertIn('<footer v-if="$slots.footer" class="dock">', template)

    def test_window_is_flex_column_with_hidden_overflow(self):
        theme = _read(THEME_CSS)
        window = _rule_block(theme, ".csx-window")
        self.assertIn("display: flex", window)
        self.assertIn("flex-direction: column", window)
        self.assertIn("height: 100%", window)
        self.assertIn("overflow: hidden", window)
        built = _dist_theme_css()
        built_window = _rule_block(built, ".csx-window")
        for marker in ("display:flex", "flex-direction:column", "height:100%", "overflow:hidden"):
            self.assertIn(marker, built_window, f"构建产物 .csx-window 应含 {marker}")

    def test_body_is_flexible_scroll_region(self):
        theme = _read(THEME_CSS)
        body = _rule_block(theme, ".csx-window-body")
        self.assertIn("flex: 1 1 auto", body, "body 应占剩余高度")
        self.assertIn("min-height: 0", body, "body 应能缩到 0（否则长内容会把页脚顶出窗口）")
        self.assertIn("overflow-y: auto", body, "body 应是唯一内滚区")
        built = _dist_theme_css()
        built_body = _rule_block(built, ".csx-window-body")
        for marker in ("flex:1 1 auto", "min-height:0", "overflow-y:auto"):
            self.assertIn(marker, built_body, f"构建产物 .csx-window-body 应含 {marker}")

    def test_footer_is_in_flow_flex_footer(self):
        theme = _read(THEME_CSS)
        footer = _rule_block(theme, ".csx-window-footer")
        self.assertIn("flex-shrink: 0", footer, "Dock 应是 in-flow 页脚（不被 body 挤掉）")
        self.assertIn("display: flex", footer)
        self.assertNotIn("position: fixed", footer, "Dock 不得改成 fixed 蒙混")
        self.assertNotIn("position: sticky", footer, "Dock 不得改成 sticky 蒙混")
        built = _dist_theme_css()
        built_footer = _rule_block(built, ".csx-window-footer")
        self.assertIn("flex-shrink:0", built_footer, "构建产物 footer 应含 flex-shrink:0")
        self.assertNotIn("position:fixed", built_footer)
        self.assertNotIn("position:sticky", built_footer)

    def test_workbench_provides_dock_on_dashboard(self):
        workbench = _template(_read(WORKBENCH))
        self.assertIn('<template v-if="mainTab === \'dashboard\'" #footer>', workbench)
        footer = workbench.split("#footer")[1]
        for label in ("手动网盘整理", "立即搜索", "全量生成STRM", "智能体检"):
            self.assertIn(label, footer, f"Dock 应有 {label}")
        self.assertIn("快捷任务栏", footer)


class TestDialogModeRootHeight(unittest.TestCase):
    """根因修复：弹窗根高度必须小于弹窗内容盒（100dvh - 80px），不是 100dvh。"""

    def test_app_page_dialog_root_is_viewport_minus_dialog_chrome(self):
        style = _style_text(_read(APP_PAGE))
        block = _rule_block(style, ".app-page-root.is-host-dialog-page")
        self.assertIn(f"height: calc(100dvh - {DIALOG_CHROME_PX}px)", block)
        self.assertIn(f"max-height: calc(100dvh - {DIALOG_CHROME_PX}px)", block)
        self.assertNotRegex(block, r"height:\s*100dvh", "弹窗根不得再写裸 100dvh（会高出内容盒 48px）")

    def test_dashboard_entry_has_same_dialog_root_fix(self):
        # AppPageDashboard 是同一弹窗根的另一入口，同款规则同款缺陷，一并修。
        style = _style_text(_read(APP_PAGE_DASHBOARD))
        block = _rule_block(style, ".app-page-dashboard-root.is-host-dialog-page")
        self.assertIn(f"height: calc(100dvh - {DIALOG_CHROME_PX}px)", block)
        self.assertIn(f"max-height: calc(100dvh - {DIALOG_CHROME_PX}px)", block)
        self.assertNotRegex(block, r"height:\s*100dvh", "弹窗根不得再写裸 100dvh")

    def test_route_mode_still_deducts_host_top_bar(self):
        # 路由模式不动：宿主顶栏 64px，3.8.1 在此入口看到过 Dock。
        for path, selector in (
            (APP_PAGE, ".app-page-root"),
            (APP_PAGE_DASHBOARD, ".app-page-dashboard-root"),
        ):
            style = _style_text(_read(path))
            block = _rule_block(style, selector)
            self.assertIn("height: calc(100dvh - 64px)", block, f"{path} 路由模式应仍扣 64px 顶栏")
            self.assertIn("max-height: calc(100dvh - 64px)", block)

    def test_dialog_margin_basis_is_documented(self):
        # 48px 的依据（上下各 24px 边距）应写在源码注释里，后人改数有据可查。
        self.assertIn("24px", _read(APP_PAGE), "AppPage 应注明弹窗上下 24px 边距")

    def test_built_app_page_css_has_dialog_fix(self):
        built = _dist_css(r"__federation_expose_AppPage-[A-Za-z0-9_-]+\.css", "AppPage expose CSS")
        self.assertIn(
            "app-page-root.is-host-dialog-page", built, "构建产物应含弹窗根规则"
        )
        self.assertIn(
            f"height:calc(100dvh - {DIALOG_CHROME_PX}px)", built,
            "构建产物弹窗根高度应是 calc(100dvh - 80px)",
        )
        self.assertNotRegex(built, r"app-page-root\.is-host-dialog-page\[[^\]]+\]\{height:100dvh")

    def test_built_dashboard_entry_css_has_dialog_fix(self):
        built = _dist_css(
            r"__federation_expose_AppPageDashboard-[A-Za-z0-9_-]+\.css",
            "AppPageDashboard expose CSS",
        )
        self.assertIn(
            f"height:calc(100dvh - {DIALOG_CHROME_PX}px)", built,
            "构建产物仪表盘入口弹窗根高度应是 calc(100dvh - 80px)",
        )
        self.assertNotRegex(built, r"app-page-dashboard-root\.is-host-dialog-page\[[^\]]+\]\{height:100dvh")


class TestDockGeometryInvariant(unittest.TestCase):
    """几何不变量：Dock 高 55px，弹窗超出的高度必须为 0，按钮才落在窗口内。"""

    def test_footer_height_is_55px_from_theme(self):
        # footer 高 = padding 上 10 + 按钮 min-height 34 + padding 下 10 + border 1。
        # 3.8.2 的超高是 48px < 55px，所以整个 Dock 都在裁剪区里；修后超高为 0。
        theme = _read(THEME_CSS)
        footer = _rule_block(theme, ".csx-window-footer")
        self.assertIn("padding: 10px 18px", footer)
        self.assertIn("border-top: 1px solid", footer)
        button = _rule_block(theme, ".csx-btn")
        self.assertIn("min-height: 34px", button)
        footer_height = 10 + 34 + 10 + 1
        self.assertEqual(footer_height, 55)
        self.assertGreater(DIALOG_CHROME_PX, footer_height, "80px 预留 > 55px Dock，避免底边被宿主弹窗裁切且空隙最小")

    def test_window_height_chain_has_no_other_100dvh_root(self):
        # 窗口本身 height:100% 取弹窗根的高度；弹窗根修好后，弹窗规则体里
        # 除了 calc(100dvh - 48px) 不应再出现裸 100dvh。
        for path in (APP_PAGE, APP_PAGE_DASHBOARD):
            style = _style_text(_read(path))
            dialog_block = re.search(r"\.is-host-dialog-page\s*\{([^}]*)\}", style)
            self.assertIsNotNone(dialog_block, f"{path} 应有弹窗根规则")
            body = dialog_block.group(1).replace(
                f"calc(100dvh - {DIALOG_CHROME_PX}px)", ""
            )
            self.assertNotIn("100dvh", body, f"{path} 弹窗规则里不得残留裸 100dvh")


if __name__ == "__main__":
    unittest.main()
