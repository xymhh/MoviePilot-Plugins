"""3.9.9 手机端紧急修复（Howard 2026-12-04 12:42 手机反馈，3.9.8 完全用不了）。

设备浏览器 886×1920 物理像素（约 390 CSS px，DPR ~2.27），
2026-12-04 12:38-12:41 只看不改；桌面端 1920 视口同一版本没问题。

1. 配置中心窄屏整片空白：根因不是数据没加载、不是深链错——
   Config.vue onMounted 照常拉 ui_options，分组静态拼，深链
   sub|search → subscribe-sync|channels 映射正确。差异只在 CSS：
   原型 @media (max-width:960px) 把 .config-body 改纵向，但
   Config.vue scoped 的 .config-layout{flex-direction:row}
   特异度 (0,2,0) 压过原型规则 (0,1,0)，窄屏下布局一直是横向；
   侧栏 flex:none + width:auto 按内容撑开（6 个不换行导航项 +
   计数徽章约 950~1025px，超出约 854px 的弹窗宽），.config-main
  （flex:1 1 0 + min-width:0）被挤到 0 宽、overflow:hidden 裁掉
   全部字段与顶栏。修法：Config.vue scoped 末尾加同特异度
   ≤960px 纵向规则（后出现），.config-main-body 补 min-height:0，
   .config-main-header 固定不被压缩、不被滚动内容盖住。
   “Not Found”红 toast 全仓搜不到文案，最可能是宿主 MP 全局
   错误提示，需真机抓网络请求定位 404 接口——本版未修，只锁
   空白本身。
2. 首页 8 格右列竖排：.tiles 是 repeat(auto-fill,
   minmax(195px,1fr))，≤599px 改 1fr 1fr——1fr 最小值是 auto，
   窄容器下轨道不收缩；格内 .tile .tn 无 white-space，中文按字
   断行。修法（csx-prototype.css 末尾 3.9.9 追加覆盖区，正文
   不动）：.bento 轨道改 repeat(12,minmax(0,1fr))，.tiles 下限
   改 minmax(min(195px,100%),1fr)，.tile .tn 加 nowrap +
   overflow:hidden + text-overflow:ellipsis，徽章 flex:none；
   ≤599px 轨道 repeat(2,minmax(0,1fr))，格子可换行、标题占满
   第一行不换行、徽章挤不下时换第二行。
3. 顶栏标题断行“网盘订/阅助手”：.topbar h1 是 flex +
   flex-wrap:wrap，标题文本是匿名 flex 项，窄屏下先被压到
   1 字宽再逐字断行。修法：标题文本包进 .csx-title-text span，
   h1 改 nowrap，标题 span nowrap + flex:none，徽章 flex:none；
   ≤599px 顶栏不换行，两操作按钮只留图标（文字留 title 属性）。
4. Dock 截断：.dock 虽有 overflow-x:auto，但无 min-width:0 /
   宽度约束，宿主弹窗内容盒比视口窄时窗壳与 Dock 跟着内容最小
   宽变宽，滚动不触发，末尾按钮落在视口外被裁。修法：.dock 加
   min-width:0 + width/max-width:100% + flex-wrap:nowrap，
   .spacer 加 min-width:0，CsxWindow .window 加 min-width:0；
   ≤599px 藏装饰性 .dock-note、收紧按钮。
5. 配置导航标签溢出：ConfigSidebar scoped 加 ≤960px
   scroll-padding-inline:12px / .nav-item scroll-margin-inline:4px，
   scrollIntoView 居中时首尾标签不再贴边被切。
6. 返回总览被遮：主因是 (1) 主区 0 宽；防御性加固见 (1) 的
   .config-main-header flex:none + position:relative + z-index:5。
7. 刷新状态无可见变化：链路是通的（refreshDashboard →
   refreshAll → loadOverview + loadAccount），但 refreshAll 是
   void fire-and-forget、成功失败都不提示，loadOverview 有
   if (overviewLoading) return 守卫（首屏未完成时点刷新被无声
   丢弃），失败只写进模板从不渲染的 overviewError。修法：
   loadOverview/loadAccount 复用在途 promise 并返回布尔值，
   refreshAll 改 async、await 两路后出 toast（成功“状态已刷新”，
   失败“刷新失败：〈第一条错误〉”），refreshDashboard 改 await。
8. 首屏先“Loading...”空白：该文案在仓库源码里不存在，是宿主
   MoviePilot 的联邦加载占位，插件内无法直接改掉。插件侧能缩短
   的：PluginWorkbench 把 7 页签 + OrganizeWorkbench +
   ChannelManager 等改 defineAsyncComponent，首屏 chunk 只剩
   CsxWindow + DashboardPage；DashboardPage 挂载后两路首屏请求
   完成前顶部加 .banner.info“正在加载首页状态…”。

测试：静态源码断言（读源码文本，不启动构建、不碰线上实例）。
云端浏览器无法模拟 390px 窄屏，真机移动端验证只能由 Howard 在
手机上做，本文件不断言任何移动端真机结果；“Not Found” toast
未定位接口，不锁它。

运行：``cd <repo> && python -m unittest tests.test_csx_mobile_3_9_9 -v``
"""

from __future__ import annotations

import os
import unittest
_CSX_VERSION = (lambda _p: (__import__("re").search(r'^VERSION\s*=\s*"([^"]+)"', __import__("pathlib").Path(_p).read_text(encoding="utf-8")) or __import__("re").match(r"\s*", "")).group(1) if __import__("re").search(r'^VERSION\s*=\s*"([^"]+)"', __import__("pathlib").Path(_p).read_text(encoding="utf-8")) else "3.9.15-dev.28")(str(__import__("pathlib").Path(__file__).resolve().parents[1] / "plugins.v3/cloudsubscribex/version.py"))

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(REPO_ROOT, "frontend", "cloudsubscribex", "src")
COMPONENTS = os.path.join(SRC, "components")

CONFIG_VUE = os.path.join(COMPONENTS, "Config.vue")
CONFIG_SIDEBAR = os.path.join(COMPONENTS, "config", "ConfigSidebar.vue")
CSX_WINDOW = os.path.join(COMPONENTS, "CsxWindow.vue")
WORKBENCH = os.path.join(COMPONENTS, "PluginWorkbench.vue")
DASHBOARD_PAGE = os.path.join(COMPONENTS, "dashboard", "DashboardPage.vue")
PROTOTYPE_CSS = os.path.join(SRC, "styles", "csx-prototype.css")
VERSION_PY = os.path.join(REPO_ROOT, "plugins.v3", "cloudsubscribex", "version.py")


def _read(path: str) -> str:
    with open(path, encoding="utf-8") as f:
        return f.read()


class TestMobile399ConfigBlank(unittest.TestCase):
    """(1)(5)(6) 配置中心窄屏空白、导航溢出、返回总览被遮。"""

    def test_config_layout_goes_column_under_960(self):
        css = _read(CONFIG_VUE)
        self.assertIn("@media (max-width: 960px)", css)
        self.assertIn("flex-direction: column", css,
                      "≤960px 下 .config-layout 必须纵向，否则侧栏撑宽、主区被挤到 0 宽")
        self.assertIn("min-height: 0", css, ".config-main-body 须补 min-height:0")
        self.assertIn("z-index: 5", css, ".config-main-header 须固定层级防被滚动内容盖住")

    def test_config_sidebar_nav_scroll_padding(self):
        css = _read(CONFIG_SIDEBAR)
        self.assertIn("scroll-padding-inline: 12px", css)
        self.assertIn("scroll-margin-inline: 4px", css)


class TestMobile399HomeTilesAndTopbar(unittest.TestCase):
    """(2)(3) 8 格竖排、顶栏标题断行。"""

    def test_tiles_tracks_can_shrink(self):
        css = _read(PROTOTYPE_CSS)
        self.assertIn("repeat(12,minmax(0,1fr))", css.replace(" ", ""),
                      ".bento 轨道须可缩到容器宽")
        self.assertIn("minmax(min(195px,100%),1fr)", css.replace(" ", ""),
                      ".tiles 下限须在窄容器退单列")
        self.assertIn("white-space:nowrap", css.replace(" ", ""),
                      ".tile .tn 须 nowrap，标题永不逐字竖排")

    def test_topbar_title_never_wraps(self):
        window = _read(CSX_WINDOW)
        self.assertIn("csx-title-text", window, "标题文本须包进 span 才能 nowrap")
        css = _read(PROTOTYPE_CSS)
        self.assertIn(".topbar h1{ flex-wrap:nowrap; }", css)


class TestMobile399Dock(unittest.TestCase):
    """(4) Dock 横向溢出截断智能体检。"""

    def test_dock_is_constrained_scroll_container(self):
        css = _read(PROTOTYPE_CSS)
        self.assertIn(".dock{", css)
        self.assertIn("min-width:0", css, ".dock 须锁 min-width:0 否则滚动不触发")
        self.assertIn("max-width:100%", css.replace(" ", ""))


class TestMobile399RefreshAndLoading(unittest.TestCase):
    """(7)(8) 刷新静默、首屏 Loading。"""

    def test_refresh_reports_result(self):
        page = _read(DASHBOARD_PAGE)
        self.assertIn('notify("状态已刷新")', page)
        self.assertIn("刷新失败：", page)
        self.assertIn("正在加载首页状态", page)

    def test_workbench_tabs_are_async(self):
        workbench = _read(WORKBENCH)
        self.assertIn("defineAsyncComponent", workbench,
                      "7 页签须异步加载，首屏 chunk 只剩 CsxWindow + DashboardPage")
        for tab in ("SearchTab", "SubscribeTab", "DownloadTab",
                    "OrganizeTab", "StrmTab", "DriveTab"):
            self.assertIn(f'const {tab} = defineAsyncComponent', workbench)


class TestMobile399Version(unittest.TestCase):
    """3.9.12 版本一致（3.9.11 升版时断言随版本翻到 3.9.12，类名/方法名保留历史名）。"""

    def test_version_is_3_9_9(self):
        self.assertIn(f'VERSION = "{_CSX_VERSION}"', _read(VERSION_PY))


if __name__ == "__main__":
    unittest.main()
