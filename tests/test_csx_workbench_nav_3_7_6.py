"""3.7.6：工作台壳瘦身——顶栏只留头像 + 标题 + 已启用 chip，删整条 v-tabs
页签切换条，每页签视图顶部加干净标题行（返回仪表盘 + 标题 + 本页独有操作）。

3.8.0 修订：顶栏瘦身部分被复刻原型取代——顶栏改走 115STRM 式毛玻璃
窗口壳 CsxWindow（标题 + 已启用/任务运行中徽标 + 副标题，右侧刷新状态 /
配置中心 / 关闭），dashboardRef 与刷新按钮随之恢复；v-tabs 删除、页签
标题行、顶部留白等其余约定不变（见本文件其余测试）。

只做静态断言（读源码文本），不启动构建、不碰线上实例：

根因（Howard 手机验 3.7.5，图 1000010709_3_di95 / 1000010710_4_5klo /
1000010711_5_ptn9）：
- 顶栏一行挤着返回箭头、云图标、被截断成“网盘…”的标题、已启用 chip、
  搜索/刷新/更多三个圆按钮（≤600px 时手动添加与配置中心按钮被
  display:none，只剩三个圆按钮）。
- 同一条 v-tabs 页签切换条（带左右箭头，窄屏下名称截断成“下”“整”“S”），
  在仪表盘上出现在页面最底部，在页签视图里 sticky 在顶部。
- .cloud-app-page 没有任何 padding，≤959px 时 gap: 0，.app-header 只有
  padding-inline、没有 padding-top——顶栏直接贴着页面顶边；.workspace-pane
  顶部只有 4px，页签视图顶部顶着。

只改 PluginWorkbench.vue（首页卡片内容与各页签内部归另两路，不管）：
- 顶栏按钮全删（手动添加 / 立即搜索·停止全部 / 刷新状态 / 配置中心 /
  更多菜单），标题去截断；isHostDialogPage 的返回箭头保留。
- 页面顶部加真实留白（.cloud-app-page padding-top：桌面 16px、≤959px 12px）；
  .workspace-pane 顶部 4px → 16px（≤959px 12px），与 .dashboard-page 同档。
- v-tabs 整条删，导航只走仪表盘格子；MAIN_TABS 顺序校验、mainTab、
  watch(mainTab) 滚动置顶、openConfig 接线保留。
- 每页签标题行：左“‹ 返回仪表盘”（点回 mainTab='dashboard'），中页签标题，
  右本页独有操作——搜索页手动添加、下载页暂停/恢复转存，其余页签只有
  返回 + 标题。

被搬走的入口的新家（功能不删，只搬入口）：
- 手动添加 → 搜索页标题行（调现有 openManualDialog）。
- 立即搜索 → 只剩首页底部快捷行（DashboardPage @immediate-search 发给
  工作台确认框）；停止全部 → 首页路在 DashboardPage 里发 @stop-all，
  工作台接 confirmStopSync。
- 刷新状态 → 删除，无新家（仪表盘数据随 DashboardPage 自加载，页签数据
  随页签加载；顶栏刷新按钮调的 refreshAll 其 defineExpose 仍在
  DashboardPage，归首页路管）。
- 配置中心 → 首页路在 DashboardPage 里发 @open-config，工作台接 openConfig。
- 更多菜单里的暂停转存 → 下载页标题行（调现有 toggleTransferPause）；
  更多菜单里的清理缓存 → 首页底部快捷行已有“清理缓存”（DashboardPage
  @open-cache → cacheVisible = true），菜单里的重复入口删除。

跨路约定（与另两路对好）：
- SearchTab 不再传 @manual-add 与 @immediate-search。
- SubscribeTab 不再传 :runtime、:active、@stop-task（页签路删里面的
  RuntimeCard，运行中任务只在仪表盘“进行中任务”卡里看）。
- DownloadTab 不再传 :backpressure（页签路删上传背压卡）。
"""

from __future__ import annotations

import os
import re
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
COMPONENTS = os.path.join(
    REPO_ROOT, "frontend", "cloudsubscribex", "src", "components"
)
WORKBENCH = os.path.join(COMPONENTS, "PluginWorkbench.vue")
CSX_WINDOW = os.path.join(COMPONENTS, "CsxWindow.vue")
PROTO_CSS = os.path.join(
    REPO_ROOT, "frontend", "cloudsubscribex", "src", "styles", "csx-prototype.css"
)

# 3.7.7：七模块标题统一 4 字（Howard 22:31 反馈标题字数不一看着别扭）。
TAB_TITLES = {
    "search": "网盘搜索",
    "subscribe": "订阅管理",
    "download": "下载管理",
    "organize": "网盘整理",
    "strm": "STRM生成",
    "drive": "网盘驱动",
    "channels": "渠道管理",
}


def _read(path: str) -> str:
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def _template(source: str) -> str:
    return re.sub(r"<!--.*?-->", "", source.split("<script")[0], flags=re.DOTALL)


def _style(source: str) -> str:
    return "".join(
        body
        for _attrs, body in re.findall(
            r"<style([^>]*)>(.*?)</style>", source, flags=re.DOTALL
        )
    )


def _header(template: str) -> str:
    return template.split("</header>")[0]


def _pane_body(template: str, value: str) -> str:
    start = template.index(f"v-show=\"mainTab === '{value}'\"")
    return template[start:]


class TestHeaderCsxWindow(unittest.TestCase):
    def test_header_is_csx_window_with_badges_and_two_actions(self):
        # 3.9.8：顶栏改走 115STRM 式毛玻璃窗口壳 CsxWindow（复刻原型）：
        # 圆角图标 + 标题 + 已启用徽标 + 副标题；右侧只留
        # 刷新状态 / 配置中心两个操作；关闭由 CsxWindow 的 on-close 接管。
        # “任务运行中”徽标已按移植规格 §2.2 H-1 删除（taskRunning 接线一并删）。
        workbench = _read(WORKBENCH)
        template = _template(workbench)
        self.assertIn("<CsxWindow", template, "工作台应挂 CsxWindow 窗口壳")
        self.assertIn('title="网盘订阅助手"', template, "标题完整显示")
        self.assertIn(
            'subtitle="点击任意状态或功能模块即可直达对应配置分组"', template
        )
        self.assertNotIn(':task-running="taskRunning"', template, "3.9.8 顶栏已删任务运行中徽标")
        self.assertNotIn("taskRunning", workbench, "3.9.8 taskRunning 接线已删")
        # 已启用徽标由 CsxWindow 渲染（enabled 默认开）；任务运行中徽标已删
        #（只剩头注释里 H-1 删除记录一行说明，模板里不再渲染）。
        window = _read(os.path.join(COMPONENTS, "CsxWindow.vue"))
        self.assertIn("已启用", window, "已启用徽标保留")
        self.assertNotIn("任务运行中", _template(window), "3.9.8 任务运行中徽标已删")
        actions = template.split("<template #actions>", 1)[1].split(
            "</template>", 1
        )[0]
        self.assertIn('title="刷新状态"', actions)
        self.assertIn('@click="refreshDashboard"', actions)
        self.assertIn('title="配置中心"', actions)
        self.assertIn('@click="openConfig"', actions)
        self.assertEqual(
            actions.count("<button"), 2, "顶栏 actions 槽只剩两个按钮"
        )
        # 3.7.6 删掉的顶栏入口不得回来：手动添加、立即搜索/停止全部、
        # 更多菜单（含 v-menu 整块）。
        for marker in (
            "manual-action",
            "sync-action",
            "more-action",
            "v-menu",
            "mdi-dots-vertical",
            "mdi-stop-circle-outline",
            "openImmediateSearchConfirm",
            "confirmStopSync",
            "refreshTopBar",
        ):
            self.assertNotIn(marker, actions, f"顶栏不得再有 {marker}")

    def test_host_dialog_close_kept(self):
        # 3.8.0：宿主弹窗关闭走 CsxWindow 的 on-close（isHostDialogPage
        # 时调 closeHostDialog），不再是顶栏里的返回箭头 v-btn。
        workbench = _read(WORKBENCH)
        self.assertIn(
            ':on-close="isHostDialogPage ? closeHostDialog : null"',
            workbench,
        )
        self.assertIn("function closeHostDialog()", workbench)
        # 3.9.5：mdi-arrow-left 只出现在七页签导航栏的返回仪表盘按钮
        # 里，顶栏（workspace-body 之前）仍不得有返回箭头。
        header = _template(workbench).split('class="workspace-body"')[0]
        self.assertNotIn(
            'icon="mdi-arrow-left"',
            header,
            "顶栏返回箭头已随 CsxWindow 壳移除",
        )

    def test_title_no_longer_truncated(self):
        # 3.9.10：标题已搬进 CsxWindow 的原型顶栏（header.topbar），
        # 不再是工作台 scoped 的 .app-identity h1。防截断的方向也
        # 反过来了：旧行为是标题可换行、不得省略；新行为是标题文本
        # 包进 .csx-title-text 后强制 nowrap + flex:none（窄屏下
        # 也不逐字竖排），徽章/操作区换行承接宽度——标题本身仍不
        # 省略：.csx-title-text 与 .topbar h1 里都没有 ellipsis。
        workbench = _read(WORKBENCH)
        self.assertNotIn("text-truncate", workbench, "标题截断类已去掉")
        window = _read(CSX_WINDOW)
        self.assertIn(
            '<span class="csx-title-text">', _template(window), "顶栏标题应包在 .csx-title-text 里"
        )
        proto = _read(PROTO_CSS)
        title_rule = re.search(r"\.csx-title-text\s*\{([^}]*)\}", proto)
        self.assertIsNotNone(title_rule, "原型应有 .csx-title-text 规则")
        self.assertIn("white-space:nowrap", title_rule.group(1), "标题不换行（防逐字竖排）")
        self.assertIn("flex:none", title_rule.group(1), "标题不被顶栏 flex 压扁")
        self.assertNotIn("text-overflow", title_rule.group(1), "标题不省略")
        self.assertNotIn("overflow:hidden", title_rule.group(1), "标题不裁切")
        h1_rules = re.findall(r"\.topbar h1\s*\{([^}]*)\}", proto)
        self.assertTrue(h1_rules, "原型应有 .topbar h1 规则")
        wrap_rules = [body for body in h1_rules if "flex-wrap" in body]
        self.assertTrue(wrap_rules, "原型应有 .topbar h1 的 flex-wrap 规则")
        self.assertIn(
            "flex-wrap:nowrap",
            wrap_rules[-1],
            "标题行最后生效的 flex-wrap 应是不换行（防逐字竖排）",
        )
        self.assertTrue(
            all("text-overflow" not in body for body in h1_rules),
            "标题行任何一档都不省略",
        )
        # 3.9.5：七页签导航栏标题（.pane-nav-title）按设计省略，与顶栏
        # 标题不截断是两回事，不再全文件禁 ellipsis。

    def test_header_button_dead_styles_cleaned(self):
        workbench = _read(WORKBENCH)
        style = _style(workbench)
        for marker in (
            ".app-actions",
            ".action-label",
            ".manual-action",
            ".settings-action",
            ".sync-action",
        ):
            self.assertNotIn(marker, style, f"死样式应随按钮清掉：{marker}")
        self.assertNotIn("min-width: 32px", style, "≤600px 圆按钮规则已清掉")


class TestPageTopPadding(unittest.TestCase):
    def test_cloud_app_page_has_real_top_padding(self):
        # 3.8.1：.cloud-app-page 不再叠加 gap/padding-top——它直接落在
        # .csx-window 根元素上，顶部留白改由主题 .csx-window-header
        #（14px 18px 10px）+ .csx-window-body（6px 16px 16px）给。
        workbench = _read(WORKBENCH)
        style = _style(workbench)
        page_rule = re.search(r"\.cloud-app-page\s*\{([^}]*)\}", style)
        self.assertIsNotNone(page_rule)
        self.assertNotIn("padding-top", page_rule.group(1), "3.8.1 .cloud-app-page 不再叠加顶部留白")
        self.assertNotIn("padding", page_rule.group(1), "3.8.1 .cloud-app-page 不再写 padding")
        # ≤959px 窄屏同样不再叠加。
        narrow = re.search(
            r"@media \(max-width: 959px\) \{\s*\.cloud-app-page\s*\{([^}]*)\}",
            style,
        )
        self.assertIsNone(narrow, "≤959px 不应再有 .cloud-app-page 规则")

    def test_workspace_pane_top_padding_matches_dashboard(self):
        workbench = _read(WORKBENCH)
        style = _style(workbench)
        pane_rule = re.search(r"\.workspace-pane\s*\{([^}]*)\}", style)
        self.assertIsNotNone(pane_rule)
        # 3.8.1：横向留白由 .csx-window-body 的 16px 给，pane 只补纵向
        #（顶 10px + 窗体 6px = 16px，与仪表盘同档；底 8px + 窗体 16px = 24px）。
        self.assertIn(
            "padding: 10px 0 8px",
            pane_rule.group(1),
            "页签视图只补纵向留白",
        )
        self.assertNotIn("padding: 16px 16px 24px", style, "旧横向 padding 不得回来")
        self.assertNotIn("padding: 4px", style, "4px 顶部不得回来")


class TestTabsBarDeleted(unittest.TestCase):
    def test_no_v_tabs_bar(self):
        workbench = _read(WORKBENCH)
        for marker in (
            "v-tabs",
            "v-tab",
            "workspace-tabs-wrap",
            "show-arrows",
            "v-slide-group",
        ):
            self.assertNotIn(marker, workbench, f"页签切换条已删：{marker}")
        style = _style(workbench)
        # 3.9.0 左侧导航栏（.workspace-sidebar）本身是 sticky 定位，
        # 不是页签栏；先去掉它再断言页签栏 sticky 已删。
        style_no_sidebar = re.sub(
            r"\.workspace-sidebar\s*\{[^}]*\}", "", style
        )
        self.assertNotIn(
            "position: sticky", style_no_sidebar, "页签栏 sticky 规则随之删除"
        )
        self.assertNotIn("height: 44px", style, "页签 44px 触控规则随之删除")

    def test_active_task_count_deleted_with_tab_badge(self):
        # activeTaskCount 只在订阅 v-tab 角标里用，角标随页签栏一起删。
        workbench = _read(WORKBENCH)
        self.assertNotIn("activeTaskCount", workbench)
        # DashboardPage 自己的 activeTaskCount 不动（归首页路管）。
        page = _read(os.path.join(COMPONENTS, "dashboard", "DashboardPage.vue"))
        self.assertIn("activeTaskCount", page)

    def test_dashboard_ref_kept_with_refresh_button(self):
        # 3.8.1：顶栏刷新状态按钮在工作台（CsxWindow actions 槽），
        # dashboardRef + refreshDashboard 随之恢复；DashboardPage 的
        # defineExpose 含 refreshAll/refreshing 与 Dock 接线。
        workbench = _read(WORKBENCH)
        self.assertIn("dashboardRef", workbench)
        self.assertIn("function refreshDashboard()", workbench)
        self.assertIn("dashboardRef.value?.refreshAll?.()", workbench)
        page = _read(os.path.join(COMPONENTS, "dashboard", "DashboardPage.vue"))
        self.assertIn(
            "defineExpose({ refreshAll, refreshing, navTo, navToConfig, fullStrm, fullStrmRunning, requestImmediateSearch })",
            page,
        )

    def test_main_tabs_order_and_navigation_kept(self):
        workbench = _read(WORKBENCH)
        self.assertIn(
            'const MAIN_TABS = ["search", "subscribe", "download", "organize", "strm", "drive", "channels"]',
            workbench,
            "MAIN_TABS 顺序校验保留",
        )
        # 3.9.8：格子导航改走 open-config（DashboardPage navTo →
        # emit("open-config") → 工作台 openConfig 置 configInitialSection/Page），
        # 不再切工作台页签（onDashboardNavigate/DEFAULT_TAB 已删）。
        self.assertNotIn("function onDashboardNavigate(value)", workbench)
        self.assertNotIn("DEFAULT_TAB", workbench)
        self.assertIn("async function openConfig(target)", workbench)
        self.assertIn('configInitialSection.value = String(target?.section', workbench)
        watch_body = workbench.split("watch(mainTab, (tab, prev) => {")[1].split("\n})")[0]
        self.assertIn('tab === "dashboard" || prev === "dashboard"', watch_body)
        self.assertIn("workspaceBodyRef.value.scrollTop = 0", watch_body)


class TestPaneNavBars(unittest.TestCase):
    def test_every_tab_pane_has_nav_bar_with_back_button(self):
        # 3.9.5：七页签顶栏统一换成原型单行导航栏（Brand 栏：圆角图标 +
        # 标题 … 本页操作 + 返回仪表盘 primary sm），旧的左侧返回 +
        # 居中标题 grid（.pane-title-row）清掉。
        workbench = _read(WORKBENCH)
        template = _template(workbench)
        self.assertEqual(
            template.count('class="pane-nav-bar"'),
            7,
            "七个页签视图各有一个单行导航栏",
        )
        self.assertEqual(
            template.count('title="返回仪表盘"'),
            7,
            "每页签导航栏都有返回仪表盘入口（按钮带 title + 文字两处，数 title 才准）",
        )
        for value, title in TAB_TITLES.items():
            pane = _pane_body(template, value)
            bar = re.search(
                r'<div class="pane-nav-bar">(.*?)</div>',
                pane,
                flags=re.DOTALL,
            )
            self.assertIsNotNone(bar, f"{value} 页应有导航栏")
            bar_html = bar.group(1)
            self.assertIn(
                f'<h2 class="pane-nav-title">{title}</h2>',
                bar_html,
                f"{value} 页标题应是{title}",
            )
            self.assertIn(
                "@click=\"mainTab = 'dashboard'\"",
                bar_html,
                f"{value} 页返回按钮应点回 mainTab='dashboard'",
            )
            # 3.9.8：导航栏图标是原型 .ni（ico() 描边 SVG），返回按钮是
            # 原型 .btn primary sm（文字按钮，无 mdi-arrow-left）。
            self.assertIn('class="ni ', bar_html, f"{value} 页应有原型图标盒")
            self.assertIn(
                'class="btn primary sm"',
                bar_html,
                f"{value} 页返回仪表盘应为 primary sm",
            )
            self.assertNotIn("mdi-arrow-left", bar_html, f"{value} 页返回按钮不再用 mdi 箭头")
            self.assertNotIn("csx-squircle-icon", bar_html, "3.9.8 已删圆角图标类")

    def test_search_nav_bar_has_manual_add(self):
        workbench = _read(WORKBENCH)
        pane = _pane_body(_template(workbench), "search")
        bar = re.search(
            r'<div class="pane-nav-bar">(.*?)</div>', pane, flags=re.DOTALL
        ).group(1)
        self.assertIn("手动添加", bar, "手动添加搬到搜索页导航栏")
        self.assertIn('@click="openManualDialog()"', bar)
        self.assertEqual(
            _template(workbench).count("手动添加"),
            1,
            "手动添加只剩搜索页导航栏一处",
        )

    def test_download_nav_bar_has_pause_toggle(self):
        workbench = _read(WORKBENCH)
        pane = _pane_body(_template(workbench), "download")
        bar = re.search(
            r'<div class="pane-nav-bar">(.*?)</div>', pane, flags=re.DOTALL
        ).group(1)
        self.assertIn("暂停转存", bar, "下载页导航栏有暂停转存")
        self.assertIn("恢复转存", bar, "文案随 transferPaused 状态切换")
        self.assertIn('@click="toggleTransferPause"', bar)
        self.assertIn("transferPaused", bar)
        self.assertIn(":disabled=\"transferPauseLoading\"", bar)

    def test_other_nav_bars_have_no_action_button(self):
        workbench = _read(WORKBENCH)
        template = _template(workbench)
        for value in ("subscribe", "organize", "strm", "drive", "channels"):
            pane = _pane_body(template, value)
            bar = re.search(
                r'<div class="pane-nav-bar">(.*?)</div>', pane, flags=re.DOTALL
            ).group(1)
            self.assertNotIn(
                "pane-nav-action-btn", bar, f"{value} 页导航栏只有标题 + 返回仪表盘"
            )
            self.assertNotIn(
                "pane-title-spacer", bar, f"{value} 页旧顶栏的空位占位应清掉"
            )

    def test_nav_bar_styles_hardcoded_scoped(self):
        workbench = _read(WORKBENCH)
        style = _style(workbench)
        bar_rule = re.search(r"\.pane-nav-bar\s*\{([^}]*)\}", style)
        self.assertIsNotNone(bar_rule, "导航栏样式写死在 scoped 里")
        self.assertIn("display: flex", bar_rule.group(1))
        self.assertIn("flex-wrap: nowrap", bar_rule.group(1), "导航栏单行不换行")
        title_rule = re.search(r"\.pane-nav-title\s*\{([^}]*)\}", style)
        self.assertIsNotNone(title_rule)
        self.assertIn("text-overflow: ellipsis", title_rule.group(1))
        for _attrs in re.findall(r"<style([^>]*)>", workbench):
            self.assertIn("scoped", _attrs, "样式必须 scoped")


class TestDashboardWiring(unittest.TestCase):
    def test_dashboard_stop_all_and_open_config_wired(self):
        workbench = _read(WORKBENCH)
        dashboard_tag = re.search(
            r"<DashboardPage\b[^>]*>", workbench, flags=re.DOTALL
        ).group(0)
        self.assertIn('@stop-all="confirmStopSync"', dashboard_tag)
        self.assertIn('@open-config="openConfig"', dashboard_tag)
        # 既有接线不动；@navigate 已随 onDashboardNavigate 删除（格子导航
        # 改走 open-config）。
        self.assertNotIn('@navigate="onDashboardNavigate"', dashboard_tag)
        self.assertIn('@open-cache="cacheVisible = true"', dashboard_tag)
        self.assertIn('@immediate-search="openImmediateSearchConfirm"', dashboard_tag)

    def test_retained_dialogs_and_handlers(self):
        workbench = _read(WORKBENCH)
        for marker in (
            "<ManualResourceDialog",
            "<ConfirmDialog",
            "<DirectoryDialog",
            "<Config",
            "cacheVisible",
            "clearCache",
            "function openManualDialog()",
            "async function openConfig(target)",
            "function confirmStopSync()",
            "function stopConfirmed()",
            "function toggleTransferPause()",
            "function loadTransferPause()",
            "function openImmediateSearchConfirm()",
        ):
            self.assertIn(marker, workbench, f"保留并接线：{marker}")
        # loadTransferPause 的 onMounted 调用保留（更多菜单的调用已随菜单删掉，
        # 下载页标题行的暂停按钮靠首屏这次加载拿到初始状态）。
        mounted = workbench.split("onMounted(() => {")[1].split("\n})")[0]
        self.assertIn("void loadTransferPause()", mounted)
        self.assertNotIn("handleMoreMenu", workbench, "更多菜单的回调随菜单删掉")


class TestCrossRoadBindings(unittest.TestCase):
    def test_search_tab_no_longer_gets_manual_add_or_immediate_search(self):
        workbench = _read(WORKBENCH)
        tag = re.search(r"<SearchTab\b[^>]*/>", workbench, flags=re.DOTALL).group(0)
        self.assertNotIn("@manual-add", tag, "手动添加搬到搜索页标题行")
        self.assertNotIn("@immediate-search", tag, "立即搜索只在首页底部快捷行")
        for attr in (
            ':api="api"',
            ':plugin-id="pluginId"',
            ':config="tabConfig"',
            ':options="tabOptions"',
            ':section="tabSection(\'search\')"',
            '@save="saveTabConfig"',
        ):
            self.assertIn(attr, tag, f"SearchTab 其余绑定不动：{attr}")

    def test_subscribe_tab_no_longer_gets_runtime_or_stop_task(self):
        workbench = _read(WORKBENCH)
        tag = re.search(r"<SubscribeTab\b[^>]*/>", workbench, flags=re.DOTALL).group(0)
        self.assertNotIn(":runtime", tag, "页签路删 RuntimeCard")
        self.assertNotIn(":active", tag, "页签路删 RuntimeCard")
        self.assertNotIn("@stop-task", tag, "页签路删 RuntimeCard")
        for attr in (
            ':api="api"',
            ':plugin-id="pluginId"',
            ':config="tabConfig"',
            ':section="tabSection(\'subscribe\')"',
            '@save="saveTabConfig"',
        ):
            self.assertIn(attr, tag, f"SubscribeTab 其余绑定不动：{attr}")

    def test_download_tab_no_longer_gets_backpressure(self):
        workbench = _read(WORKBENCH)
        tag = re.search(r"<DownloadTab\b[^>]*/>", workbench, flags=re.DOTALL).group(0)
        self.assertNotIn(":backpressure", tag, "页签路删上传背压卡")
        for attr in (
            ':api="api"',
            ':plugin-id="pluginId"',
            ':active="mainTab === \'download\'"',
            ':offline-supported="offlineSupported"',
            ':config="tabConfig"',
            '@save="saveTabConfig"',
        ):
            self.assertIn(attr, tag, f"DownloadTab 其余绑定不动：{attr}")


class TestNavigationPath(unittest.TestCase):
    def test_tiles_enter_tab_and_back_returns_to_dashboard(self):
        workbench = _read(WORKBENCH)
        # 3.9.8：格子进配置——DashboardPage navTo → emit("open-config") →
        # 工作台 openConfig 置 configInitialSection/Page 并打开配置中心；
        # 返回按钮置回 dashboard。
        self.assertIn("async function openConfig(target)", workbench)
        self.assertIn('configInitialSection.value = String(target?.section', workbench)
        self.assertNotIn("function onDashboardNavigate(value)", workbench)
        template = _template(workbench)
        # 3.9.0 左侧导航栏另有 1 个同样的 @click（ws-nav-home），故原文
        # 出现 8 次；此处只数 7 个页签导航栏的 title 属性。
        self.assertEqual(
            template.count('title="返回仪表盘"'),
            7,
            "七个页签导航栏都能点回仪表盘",
        )
        self.assertIn(
            'ref(props.navKey === "channels" ? "channels" : "dashboard")',
            workbench,
            "首屏默认仪表盘",
        )
        for value in TAB_TITLES:
            self.assertIn(
                f"v-show=\"mainTab === '{value}'\"",
                template,
                f"{value} 页签 pane 仍按 mainTab 互斥显示",
            )


if __name__ == "__main__":
    unittest.main()
