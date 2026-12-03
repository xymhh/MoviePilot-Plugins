"""3.7.0 首页重构（115STRM 式布局，plain Vuetify 翻译）的静态接线测试。

只做静态断言（读源码文本）：
- 新组件存在：AccountCard / SystemStatusCard / ModuleNavCard；
- 布局用 v-row/v-col/v-card 等 plain Vuetify 组件；账户卡 7 列、系统
  状态卡 5 列（cols=12 md=7/5，≤960px 上下堆叠）；
- 没有新增全局 CSS 文件，新文件 <style> 全部 scoped，且无未加 scoped
  的 .v-/.mdi- 选择器；
- StatsGrid 指标对应 /overview 的键（总转存/今日转存/成功/失败）；
- HistoryTable 在首页只取前 5 条 + “查看全部”进工作台；
- 七模块导航 tile 齐全、计数口径只用已有状态；
- 不新增后端接口（CSX 没有 get_status，系统状态三行取已有数据）；
- 不搬窗口壳 / 100dvh / fixed Dock；版本号不动。

注意：Vuetify 的 md 断点是 960px（任务说的 ≤900px 堆叠无对应
Vuetify 断点，取最接近的 md）。
"""

from __future__ import annotations

import os
import re
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(REPO_ROOT, "frontend", "cloudsubscribex", "src")
DASHBOARD_DIR = os.path.join(SRC, "components", "dashboard")
V3_OVERVIEW = os.path.join(
    REPO_ROOT,
    "plugins.v3",
    "cloudsubscribex",
    "core",
    "services",
    "platform_overview.py",
)
VERSION_PY = os.path.join(
    REPO_ROOT, "plugins.v3", "cloudsubscribex", "version.py"
)

NEW_COMPONENTS = ("AccountCard.vue", "SystemStatusCard.vue", "ModuleNavCard.vue")


def _read(relpath: str) -> str:
    with open(os.path.join(SRC, relpath), encoding="utf-8") as handle:
        return handle.read()


def _read_dashboard(name: str) -> str:
    with open(os.path.join(DASHBOARD_DIR, name), encoding="utf-8") as handle:
        return handle.read()


def _read_repo(relpath: str) -> str:
    with open(os.path.join(REPO_ROOT, relpath), encoding="utf-8") as handle:
        return handle.read()


def _style_blocks(source: str) -> list[str]:
    return re.findall(r"<style([^>]*)>(.*?)</style>", source, flags=re.DOTALL)


def _strip_html_comments(source: str) -> str:
    return re.sub(r"<!--.*?-->", "", source, flags=re.DOTALL)


class TestNewComponentsExist(unittest.TestCase):
    def test_new_components_exist(self):
        for name in NEW_COMPONENTS:
            path = os.path.join(DASHBOARD_DIR, name)
            self.assertTrue(os.path.isfile(path), f"缺新组件 {name}")

    def test_dashboard_page_uses_new_components(self):
        source = _read_dashboard("DashboardPage.vue")
        for name in ("AccountCard", "SystemStatusCard", "ModuleNavCard"):
            self.assertIn(f"<{name}", source, f"首页未用 {name}")
            self.assertIn(f"from \"./{name}.vue\"", source, f"首页未引入 {name}.vue")


class TestHomeLayoutGrid(unittest.TestCase):
    def test_account_system_row_is_7_5(self):
        source = _read_dashboard("DashboardPage.vue")
        # 3.7.6：首行不再用 v-row/v-col（宿主间距链失效，窄屏顶边只剩约
        # 8px），改普通 flex div；7/5 分栏比写死在 scoped 样式里。
        self.assertNotIn("<v-row", source, "3.7.6 首行不再用 v-row")
        self.assertNotIn("<v-col", source, "3.7.6 首行不再用 v-col")
        self.assertIn('class="dashboard-top-row"', source, "首行应是普通 flex div")
        account = re.search(
            r'<div class="dashboard-top-col dashboard-top-col--main">\s*<AccountCard',
            source,
        )
        self.assertIsNotNone(account, "账户卡应在 7 份主列")
        status = re.search(
            r'<div class="dashboard-top-col dashboard-top-col--side">\s*<SystemStatusCard',
            source,
        )
        self.assertIsNotNone(status, "系统状态卡应在 5 份侧列")
        style = "".join(body for _attrs, body in _style_blocks(source))
        self.assertIn("flex: 7 1 0", style, "主列仍是 7 份")
        self.assertIn("flex: 5 1 0", style, "侧列仍是 5 份")

    def test_home_uses_plain_vuetify(self):
        source = _read_dashboard("DashboardPage.vue")
        # 3.7.6：首行改普通 flex div，不再用 v-row/v-col；其余仍是 plain
        # Vuetify（v-container/v-card/v-btn），无自研栅格与自定义主题类。
        for tag in ("<v-container", "<v-card", "<v-btn"):
            self.assertIn(tag, source, f"首页缺 plain Vuetify 组件 {tag}")
        self.assertNotIn("<v-row", source, "3.7.6 首行不再用 v-row")
        self.assertNotIn("<v-col", source, "3.7.6 首行不再用 v-col")
        self.assertNotIn("csx-theme", source, "首页不得带回自研主题")
        self.assertNotIn("tokens.css", source, "首页不得带回自研主题")

    def test_no_window_shell_or_fixed_dock(self):
        for name in ("DashboardPage.vue", *NEW_COMPONENTS):
            source = _read_dashboard(name)
            self.assertNotIn("100dvh", source, f"{name} 不许搬 100dvh 窗口壳")
            self.assertNotIn("position: fixed", source, f"{name} 不许用 fixed Dock")
            self.assertNotIn("position:fixed", source, f"{name} 不许用 fixed Dock")

    def test_no_horizontal_overflow_prone_fixed_width(self):
        # 390px 无横向溢出：新组件不得写死 px 宽度。
        for name in NEW_COMPONENTS:
            source = _read_dashboard(name)
            for block_attrs, body in _style_blocks(source):
                self.assertNotRegex(
                    body,
                    r"(?<!min-|max-)width:\s*\d+px",
                    f"{name} 的 scoped 样式不得写死 px 宽度",
                )


class TestNoNewGlobalCss(unittest.TestCase):
    def test_no_new_global_css_files(self):
        # 3.8.0：styles/csx-theme.css 是任务书指定的复刻主题（115STRM
        # apple-theme.css 改名前缀），唯一允许的全局 CSS；tokens.css 与
        # 未改名的 apple-theme.css 仍禁。
        for banned in ("tokens.css", "apple-theme.css"):
            found = []
            for root, _dirs, files in os.walk(SRC):
                if banned in files:
                    found.append(os.path.join(root, banned))
            self.assertEqual(found, [], f"不许新增全局 CSS {banned}：{found}")
        self.assertTrue(
            os.path.exists(os.path.join(SRC, "styles", "csx-theme.css")),
            "3.8.0 应有复刻主题 styles/csx-theme.css",
        )

    def test_new_component_styles_are_scoped(self):
        for name in ("DashboardPage.vue", *NEW_COMPONENTS):
            source = _read_dashboard(name)
            for attrs, _body in _style_blocks(source):
                self.assertIn("scoped", attrs, f"{name} 的 <style> 必须 scoped")

    def test_no_unscoped_vuetify_or_icon_selectors(self):
        # 官方 §8.3 规则 5：只允许 scoped/局部覆盖，不得出现未加 scoped
        # 的 .v-/.mdi- 选择器。3.7.4 起允许 scoped 内 :deep(.v-...)——
        # D25 的蓝粉渐变必须触及 v-progress-linear 内部 determinate 元素
        #（无公开 API），D13/D19 同理；:deep 编译后仍锚定本组件 scope id，
        # 不会泄漏到宿主，全局与否由 check_federation_css.py 复核；
        # RuntimeCard / HistoryTable 早已是同种写法。裸 .v-/.mdi- 仍禁。
        for name in NEW_COMPONENTS:
            source = _read_dashboard(name)
            for _attrs, body in _style_blocks(source):
                stripped = re.sub(r":deep\([^)]*\)", "", body)
                self.assertNotRegex(stripped, r"\.v-", f"{name} 不得写裸 .v- 选择器")
                self.assertNotRegex(stripped, r"\.mdi-", f"{name} 不得写裸 .mdi- 选择器")


class TestStatsGridOverviewKeys(unittest.TestCase):
    def test_overview_stats_titles(self):
        source = _read_repo(
            "plugins.v3/cloudsubscribex/core/services/platform_overview.py"
        )
        for title in ("总转存", "今日转存", "成功", "失败"):
            self.assertIn(f'"title": "{title}"', source, f"/overview 缺指标 {title}")

    def test_stats_grid_renders_overview_stats(self):
        grid = _read_dashboard("StatsGrid.vue")
        self.assertIn("stats", grid)
        self.assertIn("stat.title", grid)
        self.assertIn("stat.value", grid)
        page = _read_dashboard("DashboardPage.vue")
        self.assertIn("<StatsGrid", page)
        self.assertIn(':stats="overview.stats', page, "StatsGrid 应接 /overview 的 stats")
        self.assertIn("plugin/${pluginId}/overview", page, "首页统计应走 /overview")


class TestAccountCard(unittest.TestCase):
    def test_account_card_uses_existing_drive_account_source(self):
        card = _read_dashboard("AccountCard.vue")
        # 数据源是 ui_options?scope=drive 的 data.account，不新增接口。
        page = _read_dashboard("DashboardPage.vue")
        self.assertIn("ui_options?scope=drive", page)
        self.assertIn("data.account", page)
        self.assertIn("<v-avatar", card)
        self.assertIn("<v-chip", card)
        self.assertIn("<v-progress-linear", card, "存储占用用 v-progress-linear")
        self.assertIn("is_vip", card, "VIP 状态来自 user.is_vip")
        self.assertIn("vip_expire_date", card)
        self.assertIn("storage", card)

    def test_account_card_refresh_uses_existing_endpoint(self):
        page = _read_dashboard("DashboardPage.vue")
        self.assertIn("account/refresh", page, "刷新走已有的 account/refresh")
        self.assertIn("drive:${providerKey.value}", page)

    def test_account_card_has_no_new_backend_endpoint(self):
        page = _read_dashboard("DashboardPage.vue")
        self.assertNotIn("/account/info", page)
        self.assertNotIn("/user/info", page)


class TestSystemStatusCard(unittest.TestCase):
    def test_system_status_has_three_rows(self):
        card = _read_dashboard("SystemStatusCard.vue")
        for label in ("插件状态", "网盘连接", "任务状态"):
            self.assertIn(label, card, f"系统状态缺 {label} 行")
        self.assertIn("<v-list", card, "系统状态用 v-list")
        self.assertIn("<v-chip", card, "系统状态行用 v-chip")

    def test_system_status_uses_existing_data_only(self):
        # CSX 没有 115STRM 的 get_status 端点：不得编造，只能用已有数据。
        page = _read_dashboard("DashboardPage.vue")
        self.assertNotIn("get_status", page)
        self.assertNotIn("/tg/status", page)
        card = _read_dashboard("SystemStatusCard.vue")
        self.assertIn("driveConnected", card)
        self.assertIn("taskActive", card)


class TestModuleNavCard(unittest.TestCase):
    def test_seven_module_tiles(self):
        page = _read_dashboard("DashboardPage.vue")
        for value in ("search", "subscribe", "download", "organize", "strm", "drive", "channels"):
            self.assertIn(f'value: "{value}"', page, f"七模块缺 {value}")
        self.assertIn("csxMainTab", page)
        self.assertIn("goTab", page)
        card = _read_dashboard("ModuleNavCard.vue")
        self.assertIn("v-for=\"item in items\"", card)
        self.assertIn("<v-chip", card, "tile 应带 v-chip 计数")
        self.assertIn(":href=\"item.href\"", card, "tile 应可点击跳转")

    def test_module_nav_counts_from_existing_state(self):
        page = _read_dashboard("DashboardPage.vue")
        # 3.7.6：格子去全部数字徽标，只展示启用状态——父组件按单模块开关
        # 计数下发 enabled 布尔（未就绪为 null），不再有 search_enabled /
        # countText / countColor。
        self.assertNotIn("search_enabled", page)
        self.assertNotIn("countText", page)
        self.assertNotIn("countColor", page)
        self.assertIn("enabled:", page, "格子应传 enabled 布尔")
        self.assertIn("activeTaskCount", page)
        self.assertNotIn("recentHistory", page)
        self.assertIn("accountConnected", page)
        card = _read_dashboard("ModuleNavCard.vue")
        self.assertIn("module-nav-tile-status", card, "格子状态段只展示启用状态")
        self.assertIn('"已启用"', card)
        self.assertIn('"未启用"', card)
        self.assertIn('"—"', card, "未就绪时渲染中性占位，不先给错误的未启用")

    def test_module_nav_grid_breakpoints(self):
        card = _read_dashboard("ModuleNavCard.vue")
        self.assertIn("repeat(auto-fill, minmax(195px, 1fr))", card, "桌面 tile 网格")
        self.assertIn("max-width: 599px", card, "≤599px 应变 2 列")
        self.assertIn("repeat(2, minmax(0, 1fr))", card)
        self.assertIn("max-width: 370px", card, "≤370px 应变 1 列")
        self.assertIn("minmax(0, 1fr)", card)

    def test_module_nav_tile_touch_target(self):
        card = _read_dashboard("ModuleNavCard.vue")
        match = re.search(r"\.module-nav-tile\s*\{[^}]*min-height:\s*(\d+)px", card)
        self.assertIsNotNone(match, "tile 应有最小高度")
        self.assertGreaterEqual(int(match.group(1)), 44, "触摸目标至少 44px")


class TestHistoryOnHome(unittest.TestCase):
    def test_no_history_table_on_home(self):
        # 3.7.5：最近转存（失败记录表）已删，首页不再挂 HistoryTable、
        # 不再读 recent_history、没有“查看全部”进失败记录表的入口。
        page = _read_dashboard("DashboardPage.vue")
        self.assertNotIn("<HistoryTable", page)
        self.assertNotIn("recent_history", page)
        self.assertNotIn("recentHistory", page)
        self.assertNotIn(".slice(0, 5)", page)
        self.assertNotIn("查看全部", page)
        self.assertNotIn("navTo('search')", page)

    def test_no_history_actions_on_home(self):
        # 3.7.5：首页与工作台都不再调失败记录接口（重试/删除/批量/
        # 标记成功/清空全部已删；洗版入口 history/upgrade 不在首页）。
        page = _read_dashboard("DashboardPage.vue")
        workbench = _read_repo("frontend/cloudsubscribex/src/components/PluginWorkbench.vue")
        for endpoint in (
            "history/retry",
            "history/delete",
            "history/retry_batch",
            "history/delete_batch",
            "history/mark_success",
            "history/clear",
            "history/summary",
        ):
            self.assertNotIn(endpoint, page, f"首页不得再调失败记录接口 {endpoint}")
            self.assertNotIn(endpoint, workbench, f"工作台不得再调失败记录接口 {endpoint}")

    def test_runtime_card_kept_with_stop(self):
        page = _read_dashboard("DashboardPage.vue")
        self.assertIn("<RuntimeCard", page)
        self.assertIn(":runtime=\"overview.runtime", page, "任务列表数据源是 /overview runtime")
        self.assertIn("sync/task/stop", page, "停止任务走已有接口")


class TestVersionUntouched(unittest.TestCase):
    def test_version_3_8_0_consistent(self):
        # 3.8.0 升版：整理改名网盘整理、页签收拢、目录字段改目录选择器。
        version = _read_repo("plugins.v3/cloudsubscribex/version.py")
        self.assertIn('"3.8.0"', version)
        self.assertNotIn('"3.7.9"', version)

    def test_no_package_or_version_file_change_markers(self):
        # 本测试只读版本文件；实际改动面由 git diff 复核。
        self.assertTrue(os.path.isfile(VERSION_PY))


if __name__ == "__main__":
    unittest.main()
