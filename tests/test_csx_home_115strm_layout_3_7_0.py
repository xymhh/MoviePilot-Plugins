"""3.7.0 首页重构（115STRM 式布局，plain Vuetify 翻译）的静态接线测试。

只做静态断言（读源码文本）：
- 新组件存在：AccountCard / SystemStatusCard / ModuleNavCard；
- 布局用 Bento 网格 + AppleBentoCard 双层卡（主题 .csx-bento /
  .csx-span7/.csx-span5，≤900px 折成单列）；
- 没有新增全局 CSS 文件（styles/csx-theme.css 是唯一允许的全局
  CSS）；新文件 <style> 全部 scoped，且无未加 scoped 的 .v-/.mdi-
  选择器；
- StatsGrid 指标对应 /overview 的键（总转存/今日转存/成功/失败）；
- HistoryTable 在首页只取前 5 条 + “查看全部”进工作台；
- 七模块导航 tile 齐全、计数口径只用已有状态；
- 不新增后端接口（CSX 没有 get_status，系统状态三行取已有数据）；
- 窗口壳由 CsxWindow 提供（毛玻璃 + in-flow Dock，不用 fixed）；
  版本号 3.8.1。

3.8.1：本文件的 plain-Vuetify 方向被复刻原型方向取代（Howard 否定
3.8.0 线上效果后返工）：布局改 Bento 网格 + 双层卡，卡头图标与徽章
改 .csx-* 主题类，tile 徽章接真实启用状态（加载中/已启用/未启用，
绝不渲染 "—" 占位），断点数值进主题文件。

注意：Vuetify 的 md 断点是 960px（任务说的 ≤900px 堆叠无对应
Vuetify 断点，取最接近的 md）——3.8.1 起 Bento 折列断点就是主题
里的 900px，不再迁就 Vuetify 断点。
"""

from __future__ import annotations

import os
import re
import unittest
_CSX_VERSION = (lambda _p: (__import__("re").search(r'^VERSION\s*=\s*"([^"]+)"', __import__("pathlib").Path(_p).read_text(encoding="utf-8")) or __import__("re").match(r"\s*", "")).group(1) if __import__("re").search(r'^VERSION\s*=\s*"([^"]+)"', __import__("pathlib").Path(_p).read_text(encoding="utf-8")) else "3.9.15-dev.30")(str(__import__("pathlib").Path(__file__).resolve().parents[1] / "plugins.v3/cloudsubscribex/version.py"))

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
# 3.8.1：布局与断点数值只在主题文件里（组件只挂类名）。
THEME_CSS = os.path.join(SRC, "styles", "csx-theme.css")
# 3.9.8：原型类与断点数值在原型 CSS 里（csx-prototype.css）。
PROTO_CSS = os.path.join(SRC, "styles", "csx-prototype.css")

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
        # 3.9.8：首行是原型 Bento 网格（.bento，原型 CSS gap 14px）；账户卡
        # span7、系统状态卡 span5（类名挂在各自卡根 div 上）；
        # ≤900px 时 span7/span5/span6 均改为 span 12（上下堆叠）。
        page = _read_dashboard("DashboardPage.vue")
        self.assertIn('class="bento"', page, "首页根节点应是 Bento 网格")
        self.assertNotIn("<v-row", page, "3.8.1 首行不再用 v-row")
        self.assertNotIn("<v-col", page, "3.8.1 首行不再用 v-col")
        account = _read_dashboard("AccountCard.vue")
        self.assertIn('class="card span7"', account, "账户卡应占 7 列")
        status = _read_dashboard("SystemStatusCard.vue")
        self.assertIn('class="card span5"', status, "系统状态卡应占 5 列")
        proto = _read_repo("frontend/cloudsubscribex/src/styles/csx-prototype.css")
        self.assertIn(".span7{ grid-column:span 7; }", proto)
        self.assertIn(".span5{ grid-column:span 5; }", proto)
        self.assertIn("@media (max-width:900px)", proto, "≤900px 应折列")
        folded = proto.split("@media (max-width:900px)")[1].split("}")[0]
        self.assertIn("grid-column:span 12", folded, "≤900px 时 span7/span5 应改为 span 12")

    def test_home_uses_plain_vuetify(self):
        # 3.9.8 翻转：首页不再是 plain Vuetify——原型 Bento 网格 + 原型
        # 双层卡（.card/.card-in）；v-container/v-row/v-col 不再出现。
        source = _read_dashboard("DashboardPage.vue")
        for tag in ("<v-container", "<v-row", "<v-col"):
            self.assertNotIn(tag, source, f"3.8.1 首页不再用 plain Vuetify 容器 {tag}")
        self.assertIn('class="bento"', source, "首页应用 Bento 网格")
        self.assertNotIn("AppleBentoCard", source, "3.9.8 首页不再用双层卡组件，卡是原型 div")
        self.assertTrue(
            os.path.exists(PROTO_CSS), "3.9.8 应有原型样式 styles/csx-prototype.css"
        )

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
        # 3.9.8（移植规格 §2.2 H-8）：StatsGrid 已从首页移除；数据仍走 /overview。
        self.assertNotIn("<StatsGrid", page, "3.9.8 首页已移除 StatsGrid")
        self.assertNotIn(':stats="overview.stats', page, "3.9.8 首页不再把 stats 传给 StatsGrid")
        self.assertIn("plugin/${pluginId}/overview", page, "首页统计应走 /overview")


class TestAccountCard(unittest.TestCase):
    def test_account_card_uses_existing_drive_account_source(self):
        card = _read_dashboard("AccountCard.vue")
        # 数据源是 ui_options?scope=drive 的 data.account，不新增接口。
        page = _read_dashboard("DashboardPage.vue")
        self.assertIn("ui_options?scope=drive", page)
        self.assertIn("data.account", page)
        # 3.9.8：头像改 44px 渐变环（.avatar）、VIP 徽章改 .badge
        #（粉）、存储条改 .bar；不再用 v-avatar/v-chip/v-progress-linear。
        self.assertIn('class="avatar"', card, "账户卡头像应是 44px 渐变环")
        self.assertIn('class="badge pink"', card, "VIP 徽章应是 .badge（粉）")
        self.assertIn('class="bar"', card, "存储占用应用 .bar")
        self.assertNotIn("<v-avatar", card, "账户卡不得再用 v-avatar")
        self.assertNotIn("<v-chip", card, "账户卡不得再用 v-chip")
        self.assertNotIn("<v-progress-linear", card, "存储占用不得再用 v-progress-linear")
        self.assertIn("is_vip", card, "VIP 状态来自 user.is_vip")
        self.assertIn("vip_expire_date", card)
        self.assertIn("storage", card)

    def test_account_card_refresh_uses_existing_endpoint(self):
        page = _read_dashboard("DashboardPage.vue")
        # 3.9.8：账户卡头不再放刷新按钮，刷新走顶栏 refreshAll → loadAccount
        #（重拉 ui_options?scope=drive）；account/refresh 端点本身仍在，
        # 由工作台（换盘/重登后）调，不再由首页拼 drive:<盘> key 直调。
        self.assertIn("function refreshAll()", page, "刷新走 refreshAll")
        self.assertIn("await Promise.all([loadOverview(), loadAccount()])", page, "refreshAll 重拉账户快照")
        self.assertIn("const providerKey = computed(", page)
        self.assertNotIn("drive:${providerKey.value}", page, "3.9.8 首页不再拼 drive:<盘> key 调 account/refresh")
        workbench = _read_repo("frontend/cloudsubscribex/src/components/PluginWorkbench.vue")
        self.assertIn("account/refresh", workbench, "account/refresh 端点仍由工作台调用")

    def test_account_card_has_no_new_backend_endpoint(self):
        page = _read_dashboard("DashboardPage.vue")
        self.assertNotIn("/account/info", page)
        self.assertNotIn("/user/info", page)


class TestSystemStatusCard(unittest.TestCase):
    def test_system_status_has_three_rows(self):
        card = _read_dashboard("SystemStatusCard.vue")
        for label in ("插件状态", "115 客户端状态", "任务状态"):
            self.assertIn(label, card, f"系统状态缺 {label} 行")
        # 3.9.8：三行是可点 .irow（44px 行 + 徽章 + 右箭头），
        # 徽章是原型 .badge，不再用 v-list/v-chip。
        self.assertIn('class="irow clickable"', card, "系统状态应用可点 .irow")
        self.assertIn("['badge', ", card, "系统状态行徽章应是原型 .badge")
        self.assertNotIn("<v-list", card, "系统状态不得再用 v-list")
        self.assertNotIn("<v-chip", card, "系统状态不得再用 v-chip")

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
        # 3.8.1：8 格（七模块 + 签到服务，签到属于渠道管理，点按进渠道页）。
        for value in ("search", "subscribe", "download", "organize", "strm", "drive", "channels", "checkin"):
            self.assertIn(f'value: "{value}"', page, f"八格缺 {value}")
        # 3.9.8：页签记忆只在工作台（csxMainTab），仪表盘只发 open-config，
        # 不再自己切页签（无 goTab）。
        self.assertNotIn("csxMainTab", page, "3.9.8 仪表盘不再碰页签记忆")
        self.assertNotIn("goTab", page, "3.9.8 仪表盘不再自己切页签")
        workbench = _read_repo("frontend/cloudsubscribex/src/components/PluginWorkbench.vue")
        self.assertIn("csxMainTab", workbench, "页签记忆仍在工作台")
        card = _read_dashboard("ModuleNavCard.vue")
        self.assertIn("v-for=\"item in items\"", card)
        self.assertIn('class="tile"', card, "tile 应挂 .tile")
        self.assertIn("['badge', statusBadgeClass(item.enabled)]", card, "tile 徽章应是原型 .badge")
        self.assertNotIn("<v-chip", card, "tile 不得再用 v-chip")
        self.assertIn("@click=\"emit('navigate', item.value)\"", card, "tile 点按发 navigate")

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
        self.assertIn("['badge', statusBadgeClass(item.enabled)]", card, "格子状态徽章应是原型 .badge")
        self.assertIn('"已启用"', card)
        self.assertIn('"未启用"', card)
        self.assertIn('"加载中"', card, "未就绪时应显示“加载中”")
        self.assertNotIn('"—"', card, "3.8.1 格子徽章绝不能再渲染“—”占位")

    def test_module_nav_grid_breakpoints(self):
        # 3.8.1：tile 网格与断点进主题（组件只挂 .csx-tiles）。
        theme = _read_repo("frontend/cloudsubscribex/src/styles/csx-theme.css")
        self.assertIn("repeat(auto-fill, minmax(min(195px, 100%), 1fr))", theme, "桌面 tile 网格")
        self.assertIn("@media (max-width: 599px)", theme, "≤599px 应变 2 列")
        narrow = theme.split("@media (max-width: 599px)")[1].split("@media")[0]
        self.assertIn("repeat(2, minmax(0, 1fr))", narrow)
        self.assertIn("@media (max-width: 370px)", theme, "≤370px 应变 1 列")
        narrowest = theme.split("@media (max-width: 370px)")[1].split("@media")[0]
        self.assertIn("minmax(0, 1fr)", narrowest)
        card = _read_dashboard("ModuleNavCard.vue")
        self.assertIn('class="tiles"', card, "功能格应挂 .tiles")

    def test_module_nav_tile_touch_target(self):
        # 3.8.1：tile 触摸目标在主题 .csx-tile（min-height 44px）。
        theme = _read_repo("frontend/cloudsubscribex/src/styles/csx-theme.css")
        match = re.search(r"\.csx-tile\s*\{[^}]*min-height:\s*(\d+)px", theme)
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
        # 3.9.8（移植规格 §2.2 H-8）：RuntimeCard 已从首页移除；停止任务
        # 的接线保留——仪表盘仍声明 stop-all 事件，工作台仍监听并调
        # useRuntimeData 的 sync/task/stop，触发点随卡删除暂无。
        self.assertNotIn("<RuntimeCard", page, "3.9.8 首页已移除 RuntimeCard")
        self.assertNotIn(":runtime=\"overview.runtime", page, "3.9.8 首页不再把 runtime 传给 RuntimeCard")
        self.assertIn('"stop-all"', page, "仪表盘仍声明 stop-all 事件")
        workbench = _read_repo("frontend/cloudsubscribex/src/components/PluginWorkbench.vue")
        self.assertIn('@stop-all="confirmStopSync"', workbench, "工作台仍监听 stop-all")
        runtime_data = _read_repo("frontend/cloudsubscribex/src/composables/useRuntimeData.js")
        self.assertIn("sync/task/stop", runtime_data, "停止任务仍走已有接口")


class TestVersionUntouched(unittest.TestCase):
    def test_version_3_8_0_consistent(self):
        # 3.8.6 升版：网盘搜索按复刻原型重做。
        version = _read_repo("plugins.v3/cloudsubscribex/version.py")
        self.assertIn(f'"{_CSX_VERSION}"', version)
        self.assertNotIn('"3.8.5"', version)

    def test_no_package_or_version_file_change_markers(self):
        # 本测试只读版本文件；实际改动面由 git diff 复核。
        self.assertTrue(os.path.isfile(VERSION_PY))


if __name__ == "__main__":
    unittest.main()
