"""3.3.0 方案 B 修订版阶段 0 + 阶段 1 的静态接线测试。

取代 tests/test_csx_ui_redesign_3_1_8.py（随自研设计系统一并删除）：
阶段 0 删 csx-theme.css / tokens.css / useThemeAdapter.js 与全部引用，
AppPage 与 AppPageChannels 去窗壳改成 plain v-container，PluginWorkbench
的 html/body 全局滚动锁删除；阶段 1 侧边栏只留“网盘订阅仪表盘”入口，
新增 DashboardPage，渠道管理从侧边栏撤下但直达路由保留。

3.8.0 修订：csx-theme.css 按任务书复刻回来（115STRM apple-theme.css
改名 .csx-*，唯一入口 main.js，不得含 .v- 选择器）；tokens.css 与
useThemeAdapter.js 仍保持删除。其余接线（plain 容器、侧边栏、路由）
不变。

3.8.1 修订：复刻主题改由 src/theme.js 进联邦图（五个联邦入口
AppPage / AppPageDashboard / AppPageChannels / AppPageTgMonitor /
Config 各 import 一次，main.js 只覆盖本地预览）；DashboardPage 的
自带标题行与底部快捷操作行删除（标题进 CsxWindow 顶栏，快捷操作
进工作台 #footer Dock）；其余接线不变。

只做静态断言（读源码文本）。注意：tests/test_sidebar_channels_1_9_89.py
测的是 plugins.v3 的旧版注册表（v2 冻结不动），本文件测 plugins.v3。
"""

from __future__ import annotations

import json
import os
import re
import unittest
_CSX_VERSION = (lambda _p: (__import__("re").search(r'^VERSION\s*=\s*"([^"]+)"', __import__("pathlib").Path(_p).read_text(encoding="utf-8")) or __import__("re").match(r"\s*", "")).group(1) if __import__("re").search(r'^VERSION\s*=\s*"([^"]+)"', __import__("pathlib").Path(_p).read_text(encoding="utf-8")) else "3.9.15-dev.31")(str(__import__("pathlib").Path(__file__).resolve().parents[1] / "plugins.v3/cloudsubscribex/version.py"))

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(REPO_ROOT, "frontend", "cloudsubscribex", "src")
V3_REGISTRATION = os.path.join(
    REPO_ROOT, "plugins.v3", "cloudsubscribex", "core", "api", "registration.py"
)

# MP 后端 sidebar 投影的白名单（见 test_sidebar_channels_1_9_89.py）：
# dashboard 入口的分区与权限必须落在里面。
VALID_SECTIONS = {"start", "discovery", "subscribe", "organize", "system"}
VALID_PERMISSIONS = {"subscribe", "discovery", "search", "manage", "admin"}


def _read(relpath: str) -> str:
    with open(os.path.join(SRC, relpath), encoding="utf-8") as handle:
        return handle.read()


def _read_repo(relpath: str) -> str:
    with open(os.path.join(REPO_ROOT, relpath), encoding="utf-8") as handle:
        return handle.read()


def _strip_html_comments(source: str) -> str:
    return re.sub(r"<!--.*?-->", "", source, flags=re.DOTALL)


def _sidebar_nav_body() -> str:
    """取 v3 registration.py 里 get_sidebar_nav 的函数体。"""
    with open(V3_REGISTRATION, encoding="utf-8") as handle:
        source = handle.read()
    match = re.search(
        r"def get_sidebar_nav\(self\)[^:]*:(.*?)\n    def get_actions",
        source,
        flags=re.DOTALL,
    )
    assert match, "v3 registration.py 缺 get_sidebar_nav"
    return match.group(1)


class TestDesignSystemRemoved(unittest.TestCase):
    def test_theme_files_are_gone(self):
        # 3.8.0 修订：csx-theme.css 回来了——按任务书复用 115STRM 的
        # apple-theme.css（.p115-* 改名 .csx-*）；tokens.css 与
        # useThemeAdapter.js 仍是 3.3.0 删掉的状态，不得回来。
        self.assertTrue(
            os.path.exists(os.path.join(SRC, "styles", "csx-theme.css")),
            "3.8.0 应有复刻主题：styles/csx-theme.css",
        )
        for relpath in (
            os.path.join("styles", "tokens.css"),
            os.path.join("composables", "useThemeAdapter.js"),
        ):
            self.assertFalse(
                os.path.exists(os.path.join(SRC, relpath)),
                f"3.3.0 阶段 0 应删除：{relpath}",
            )

    def test_no_source_imports_theme_system(self):
        # 3.8.1 修订：复刻主题改由 src/theme.js 进联邦图——五个联邦入口
        #（AppPage / AppPageDashboard / AppPageChannels / AppPageTgMonitor /
        # Config）各 import 一次 theme.js；main.js 只覆盖本地预览（仍
        # import csx-theme.css，另有单测锁定）；tokens.css / useThemeAdapter
        # 不得再被 import；csx-theme.css 本身不得含 .v- 选择器（§8.3
        # 联邦 CSS 门禁）。
        pattern = re.compile(
            r"^\s*(?:import|@import)\s+[^;\n]*(?:tokens\.css|useThemeAdapter)",
            re.MULTILINE,
        )
        for root, _dirs, files in os.walk(SRC):
            for name in files:
                if not name.endswith((".vue", ".js")):
                    continue
                path = os.path.join(root, name)
                with open(path, encoding="utf-8") as handle:
                    self.assertIsNone(
                        pattern.search(handle.read()),
                        f"仍在 import 已删的自研设计系统：{os.path.relpath(path, SRC)}",
                    )
        main = _read("main.js")
        self.assertIn("styles/csx-theme.css", main, "main.js 应导入复刻主题")
        for relpath in (
            "components/AppPage.vue",
            "components/AppPageDashboard.vue",
            "components/AppPageChannels.vue",
            "components/AppPageTgMonitor.vue",
            "components/Config.vue",
        ):
            self.assertIn(
                '"../theme.js"',
                _read(relpath),
                f"3.8.1 联邦入口 {relpath} 应 import theme.js（主题进联邦图）",
            )
        theme = _read(os.path.join("styles", "csx-theme.css"))
        self.assertNotRegex(
            theme, r"\.v-[a-z]", "复刻主题不得含 .v- 选择器（§8.3 门禁）"
        )

    def test_app_page_has_plain_container_and_keeps_split(self):
        template = _strip_html_comments(_read("components/AppPage.vue"))
        # 3.9.8：v-container 已换成普通 div（宿主 Vuetify 容器样式在生产
        # 构建里不可靠）；分流逻辑不变。
        self.assertIn("app-page-root", template, "AppPage 应是普通 div 根")
        self.assertNotIn("<v-container", template, "3.9.8 AppPage 不再用 v-container")
        self.assertNotIn("csx-window", template, "AppPage 不得再有窗壳")
        self.assertNotIn("csx-aurora", template, "AppPage 不得再有顶部光晕")
        self.assertNotIn("csx-page-host", template, "AppPage 不得再有窗壳宿主")
        self.assertRegex(
            template, r'''<ChannelManager\s+v-if="navKey === 'channels'"'''
        )
        self.assertRegex(template, r"<PluginWorkbench\s+v-else")

    def test_workbench_global_scroll_lock_removed(self):
        source = _read("components/PluginWorkbench.vue")
        self.assertNotIn(
            "@import \"../styles/tokens.css\"",
            source,
            "PluginWorkbench 不得再 @import tokens.css",
        )
        self.assertNotIn(
            "html:has(.cloud-app-page)",
            source,
            "PluginWorkbench 不得再锁 html 滚动",
        )
        self.assertNotIn(
            "body:has(.cloud-app-page)",
            source,
            "PluginWorkbench 不得再锁 body 滚动",
        )
        self.assertNotIn(
            "overflow: hidden !important",
            source,
            "PluginWorkbench 不得再有全局 overflow 锁",
        )


class TestSidebarNavDashboard(unittest.TestCase):
    def test_sidebar_nav_returns_only_dashboard(self):
        body = _sidebar_nav_body()
        self.assertIn('"nav_key": "dashboard"', body)
        self.assertIn('"title": "网盘订阅仪表盘"', body)
        self.assertIn('"icon": "mdi-view-dashboard"', body)
        self.assertIn('"section": "start"', body)
        self.assertIn('"permission": "subscribe"', body)
        self.assertIn('"order": 11', body)
        self.assertEqual(
            body.count('"nav_key"'),
            1,
            "侧栏只能有一个入口（网盘订阅仪表盘）",
        )
        self.assertNotIn(
            '"nav_key": "channels"',
            body,
            "渠道管理必须从侧栏删除",
        )

    def test_dashboard_entry_in_host_whitelist(self):
        body = _sidebar_nav_body()
        section = re.search(r'"section":\s*"([^"]+)"', body).group(1)
        permission = re.search(r'"permission":\s*"([^"]+)"', body).group(1)
        self.assertIn(section, VALID_SECTIONS)
        self.assertIn(permission, VALID_PERMISSIONS)

    def test_sidebar_guards_kept(self):
        body = _sidebar_nav_body()
        self.assertIn("if not self._enabled or not self._show_sidebar_nav:", body)
        self.assertIn("return []", body)


class TestDashboardPage(unittest.TestCase):
    def test_vite_exposes_app_page_dashboard(self):
        vite = _read_repo("frontend/cloudsubscribex/vite.config.js")
        self.assertIn(
            '"./AppPageDashboard": "./src/components/AppPageDashboard.vue"',
            vite,
            "vite 必须暴露 ./AppPageDashboard，宿主才有优先加载的目标",
        )

    def test_app_page_dashboard_renders_dashboard_page(self):
        source = _read("components/AppPageDashboard.vue")
        self.assertIn("DashboardPage", source)
        self.assertIn(':api="api"', source)
        self.assertIn(':plugin-id="pluginId"', source)

    def test_dashboard_page_has_overview_and_links(self):
        source = _read("components/dashboard/DashboardPage.vue")
        # 3.8.1：标题行已删——标题进 CsxWindow 顶栏（工作台与独立仪表盘
        # 入口各传 title="网盘订阅助手"）；首页只留 Bento 内容区。
        self.assertNotIn("dashboard-page__title", source, "3.8.1 首页不得再自带标题行")
        self.assertNotIn("网盘订阅仪表盘", source, "3.8.1 首页标题应由窗口顶栏承载")
        workbench = _read("components/PluginWorkbench.vue")
        self.assertIn('title="网盘订阅助手"', workbench, "工作台顶栏标题应是网盘订阅助手")
        # 3.7.0 首页重构：转存概览不再嵌 Dashboard 小组件，改为直接用
        # StatsGrid（/overview 的 stats）+ RuntimeCard 拼首页；Dashboard.vue
        # 只留作 MP 仪表盘小组件。3.7.5：HistoryTable 随失败记录表删除。
        # 3.9.8（移植规格 §2.2 H-8）：StatsGrid 与 RuntimeCard 已从首页移除；
        # 数据仍走 /overview（loadOverview/loadAccount），入口改走 navTo →
        # open-config，不再是 #/plugin-app 字面链接。
        self.assertNotIn("<StatsGrid", source, "3.9.8 首页已移除 StatsGrid")
        self.assertNotIn("<RuntimeCard", source, "3.9.8 首页已移除 RuntimeCard")
        self.assertNotIn("<HistoryTable", source, "3.7.5 最近转存已删")
        # 3.7.6：渠道摘要卡已删，汇总加载随之删除——channels/summary 与
        # loadSummary 不再是 DashboardPage 的数据来源；数据只剩
        # loadOverview + loadAccount 两路。
        self.assertNotIn("channels/summary", source)
        self.assertNotIn("loadSummary", source)
        self.assertIn("loadOverview", source, "转存概览仍走 /overview")
        self.assertIn("loadAccount", source, "账户卡仍走 ui_options?scope=drive")
        # 3.9.8：入口不再是 #/plugin-app 字面链接，改走 navTo →
        # open-config 进配置中心对应子页。
        self.assertNotIn("#/plugin-app/CloudSubscribeX/main", source, "3.9.8 首页入口改走 open-config")
        self.assertNotIn("#/plugin-app/CloudSubscribeX/channels", source, "3.9.8 首页入口改走 open-config")
        self.assertIn('emit("open-config", { section, page })', source, "入口应进配置中心对应子页")
        # 仪表盘页只做概览与链接，不放操作按钮。
        # 3.8.1：底部快捷操作行已删——快捷操作进工作台 CsxWindow 的
        # #footer Dock（in-flow 页脚）；本页只 expose navTo / fullStrm /
        # requestImmediateSearch 供 Dock 调用（立即搜索仍发
        # immediate-search 给工作台确认框，不直接调搜索接口）。
        self.assertNotIn("dashboard-quick-row", source, "3.8.1 底部快捷操作行已删")
        self.assertIn('emit("immediate-search")', source)
        self.assertNotIn("openImmediateSearch", source)
        self.assertIn("defineExpose({ refreshAll, refreshing, navTo, navToConfig, fullStrm", source)
        self.assertIn("requestImmediateSearch", source)
        self.assertIn("手动网盘整理", workbench, "工作台 Dock 应有手动网盘整理")
        self.assertIn("全量生成STRM", workbench, "工作台 Dock 应有全量生成STRM")
        self.assertIn("智能体检", workbench, "工作台 Dock 应有智能体检")
        # 失败要显示错误文案，不许空白。3.7.6：“状态加载失败”字面量已随
        # 汇总加载删除，错误仍经 overviewError 由 v-alert 显示。
        self.assertIn("overviewError", source)
        self.assertIn("overviewError.value", source)

    def test_dashboard_page_uses_existing_api_only(self):
        # CSX v3 没有 /tg/status 端点（只有 v2 旧版有）：仪表盘页不得编造
        # 不存在的端点，频道/渠道状态只能走已有的 /channels/summary。
        source = _read("components/dashboard/DashboardPage.vue")
        self.assertNotIn("/tg/status", source)
        self.assertNotIn("/tg/items", source)


class TestChannelsRouteKept(unittest.TestCase):
    def test_vite_still_exposes_app_page_channels(self):
        vite = _read_repo("frontend/cloudsubscribex/vite.config.js")
        self.assertIn(
            '"./AppPageChannels": "./src/components/AppPageChannels.vue"',
            vite,
            "渠道直达路由依赖 ./AppPageChannels 暴露，3.3.0 不得删",
        )

    def test_app_page_channels_still_renders_channel_manager(self):
        source = _read("components/AppPageChannels.vue")
        self.assertIn("ChannelManager", source)
        self.assertIn(':active="true"', source)

    def test_app_page_fallback_still_routes_channels_by_nav_key(self):
        template = _strip_html_comments(_read("components/AppPage.vue"))
        self.assertRegex(
            template,
            r'''<ChannelManager\s+v-if="navKey === 'channels'"''',
            "回退到 AppPage 时 navKey=channels 必须渲染 ChannelManager",
        )
        self.assertRegex(
            template,
            r"<PluginWorkbench\s+v-else",
            "回退到 AppPage 时非 channels 必须渲染 PluginWorkbench 首页",
        )


class TestVersion330Consistent(unittest.TestCase):
    # 3.8.4：深色卡片修复升版，断言随之翻转。
    def test_version_3_8_0_consistent(self):
        with open(
            os.path.join(REPO_ROOT, "plugins.v3", "cloudsubscribex", "version.py"),
            encoding="utf-8",
        ) as handle:
            version_py = handle.read()
        self.assertIn(f'VERSION = "{_CSX_VERSION}"', version_py)
        with open(os.path.join(REPO_ROOT, "package.v3.json"), encoding="utf-8") as handle:
            package = json.load(handle)
        entry = package["CloudSubscribeX"]
        self.assertEqual(entry["version"], _CSX_VERSION)
        notes = entry["history"]["v3.8.6"]
        self.assertNotRegex(notes, r"['`$]", "发版说明不得含英文单引号、反引号、$")


if __name__ == "__main__":
    unittest.main()
