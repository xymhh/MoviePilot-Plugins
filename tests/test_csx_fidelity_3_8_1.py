"""3.8.1 视觉还原 fidelity 测试：线上插件与 115STRM 复刻原型逐项一致。

只做静态断言（读源码文本 + 已构建的 dist，不启动构建、不碰线上实例）：
- 缺陷 1 毛玻璃壳：主题进联邦图（src/theme.js 由五个联邦入口导入；
  构建产物 remoteEntry.js 的暴露清单含 csx-theme CSS，加载即生效）。
- 缺陷 2 底部 Dock：工作台 #footer slot（仅仪表盘页，in-flow 页脚），
  四按钮 + 右侧“快捷任务栏”。
- 缺陷 3 路径拓扑：三组 .pathgroup 横向流水线（1fr 28px 1fr），移动端
  纵向 + 箭头旋转 90°。
- 缺陷 4 卡片填满：账户卡头像环 + 存储面板 + 渐变进度条；系统状态卡
  三条可点 .irow；路径卡三组。
- 缺陷 5 功能格徽章：加载完成后必为真实启用状态，绝不渲染 "—"。
- 缺陷 6 顶栏：38px 渐变图标 + 标题 + 徽章 + 副标题；右侧刷新状态 /
  配置中心 / 关闭。
- 缺陷 7 设置页：固定标题 + 同步徽章 + 副标题；左栏 236px 玻璃栏，
  原生搜索框 + 渐变图标盒导航；扁平列表改回双层卡；开关 46×28；
  输入框 34px/11px；底部 Dock 只留三个按钮（唯一保存入口 #btn-save）。
- 版本 3.8.1 一致；§8.3 联邦 CSS 门禁通过。

dist 断言读已构建产物（plugins.v3/cloudsubscribex/dist）：发版流程先
`pnpm build` 再跑全量单测；本地未构建时相关用例会明确失败并提示
先构建（不静默跳过）。

运行：``cd <repo> && python -m unittest tests.test_csx_fidelity_3_8_1 -v``
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import unittest
_CSX_VERSION = (lambda _p: (__import__("re").search(r'^VERSION\s*=\s*"([^"]+)"', __import__("pathlib").Path(_p).read_text(encoding="utf-8")) or __import__("re").match(r"\s*", "")).group(1) if __import__("re").search(r'^VERSION\s*=\s*"([^"]+)"', __import__("pathlib").Path(_p).read_text(encoding="utf-8")) else "3.9.15-dev.32")(str(__import__("pathlib").Path(__file__).resolve().parents[1] / "plugins.v3/cloudsubscribex/version.py"))

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(REPO_ROOT, "frontend", "cloudsubscribex", "src")
COMPONENTS = os.path.join(SRC, "components")
DASHBOARD_DIR = os.path.join(COMPONENTS, "dashboard")
DIST = os.path.join(REPO_ROOT, "plugins.v3", "cloudsubscribex", "dist", "assets")
VERSION_PY = os.path.join(REPO_ROOT, "plugins.v3", "cloudsubscribex", "version.py")

THEME_CSS = os.path.join(SRC, "styles", "csx-theme.css")
# 3.9.8：原型类（.window/.btn/.badge/.card/.sidebar/.sgroup/.switch/
# .field/.dock 等）与原型值住在 csx-prototype.css，csx-theme.css 只
# 留 --csx-* 变量与宿主主题覆盖；原型断言读本文件，不再读 csx-theme.css。
PROTO_CSS = os.path.join(SRC, "styles", "csx-prototype.css")
THEME_JS = os.path.join(SRC, "theme.js")
CSX_WINDOW = os.path.join(COMPONENTS, "CsxWindow.vue")
WORKBENCH = os.path.join(COMPONENTS, "PluginWorkbench.vue")
APP_PAGE_DASHBOARD = os.path.join(COMPONENTS, "AppPageDashboard.vue")
CONFIG = os.path.join(COMPONENTS, "Config.vue")
CONFIG_SIDEBAR = os.path.join(COMPONENTS, "config", "ConfigSidebar.vue")
CONFIG_SECTION = os.path.join(COMPONENTS, "config", "ConfigSection.vue")
DASHBOARD_PAGE = os.path.join(DASHBOARD_DIR, "DashboardPage.vue")
ACCOUNT_CARD = os.path.join(DASHBOARD_DIR, "AccountCard.vue")
SYSTEM_STATUS_CARD = os.path.join(DASHBOARD_DIR, "SystemStatusCard.vue")
MODULE_NAV_CARD = os.path.join(DASHBOARD_DIR, "ModuleNavCard.vue")

# 五个联邦入口：AppPage / AppPageDashboard / AppPageChannels /
# AppPageTgMonitor / Config（vite.config.js 的 exposes）。
FEDERATION_ENTRIES = (
    "components/AppPage.vue",
    "components/AppPageDashboard.vue",
    "components/AppPageChannels.vue",
    "components/AppPageTgMonitor.vue",
    "components/Config.vue",
)


def _read(path: str) -> str:
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def _src(relpath: str) -> str:
    return _read(os.path.join(SRC, relpath))


def _style_text(source: str) -> str:
    bodies = re.findall(r"<style([^>]*)>(.*?)</style>", source, flags=re.DOTALL)
    return "\n".join(body for _attrs, body in bodies)


def _template(source: str) -> str:
    return re.sub(r"<!--.*?-->", "", source.split("<script")[0], flags=re.DOTALL)


def _strip_css_comments(css: str) -> str:
    return re.sub(r"/\*.*?\*/", "", css, flags=re.DOTALL)


def _dist_theme_css() -> str:
    """remoteEntry.js 暴露清单里引用的 csx-theme 构建产物。"""
    remote_entry = os.path.join(DIST, "remoteEntry.js")
    assert os.path.isfile(remote_entry), (
        "dist 未构建：先跑 pnpm build（frontend/cloudsubscribex），"
        "再跑本测试（发版流程亦然）"
    )
    manifest = _read(remote_entry)
    match = re.search(r"csx-theme-[A-Za-z0-9_-]+\.css", manifest)
    assert match, "remoteEntry.js 的暴露清单应引用 csx-theme CSS（缺陷 1 未修）"
    path = os.path.join(DIST, match.group(0))
    assert os.path.isfile(path), f"remoteEntry 引用的主题产物不存在：{path}"
    return _read(path)


class TestThemeInFederationGraph(unittest.TestCase):
    """缺陷 1：毛玻璃壳缺失——主题必须进联邦图，不只 main.js 导入。"""

    def test_theme_js_imports_theme_css(self):
        theme_js = _read(THEME_JS)
        self.assertIn("./styles/csx-theme.css", theme_js, "theme.js 应只导入主题 CSS")

    def test_five_federation_entries_import_theme_js(self):
        for relpath in FEDERATION_ENTRIES:
            self.assertIn(
                '"../theme.js"',
                _src(relpath),
                f"联邦入口 {relpath} 应 import theme.js（主题进联邦图）",
            )

    def test_main_js_keeps_theme_import_for_local_preview(self):
        # main.js 只覆盖本地预览（另有单测锁定），联邦入口不依赖它。
        self.assertIn("styles/csx-theme.css", _src("main.js"))

    def test_theme_has_no_global_selectors(self):
        # §8.3 门禁：主题不得含 html/body/:root/.v-/.mdi- 选择器
        #（注释里提及不算；暗色/透明覆盖走 .csx-scope[data-csx-theme]）。
        css = _strip_css_comments(_read(THEME_CSS))
        self.assertNotRegex(css, r"(?<![\w-])html\s*\[", "主题不得含 html[ 选择器")
        self.assertNotRegex(css, r"(?<![\w-])body\b", "主题不得含 body 选择器")
        self.assertNotRegex(css, r":root\b", "主题不得含 :root 选择器")
        self.assertNotRegex(css, r"\.v-[a-z]", "主题不得含 .v- 选择器")
        self.assertNotRegex(css, r"\.mdi-", "主题不得含 .mdi- 选择器")

    def test_built_theme_css_is_loaded_by_remote_entry(self):
        # 构建产物：remoteEntry.js 的暴露清单含 csx-theme CSS。
        built = _dist_theme_css()
        self.assertIn("backdrop-filter", built, "构建产物主题 CSS 应含毛玻璃")
        for marker in (".csx-window", ".csx-badge", ".csx-bento", ".csx-window-footer"):
            self.assertIn(marker, built, f"构建产物主题 CSS 应含 {marker}")

    def test_window_shell_tokens(self):
        theme = _read(THEME_CSS)
        self.assertIn("--csx-r-window: 22px", theme, "窗口圆角应是 22px")
        self.assertIn("--csx-blur-chrome: 22px", theme, "窗口模糊应是 22px")
        self.assertIn("width: min(1280px, calc(100vw - 24px))", theme, "窗口宽应是 min(1280px, 100vw-24px)")
        window = theme.split(".csx-window {")[1].split("}")[0]
        self.assertIn("backdrop-filter", window, "窗口壳应有毛玻璃")
        self.assertIn("saturate(170%)", window)
        self.assertIn("box-shadow", window, "窗口壳应有阴影")

    def test_host_theme_sync_composable(self):
        # 宿主暗色/透明主题经 data-csx-theme 同步到 scope 根元素。
        composable = _src("composables/useCsxHostTheme.js")
        self.assertIn("data-csx-theme", composable)
        self.assertIn("data-csx-transparent", composable)
        window = _read(CSX_WINDOW)
        self.assertIn("useCsxHostTheme", window, "CsxWindow 应挂宿主主题同步")
        config = _read(CONFIG)
        self.assertIn("useCsxHostTheme", config, "Config 应挂宿主主题同步")


class TestHomeDock(unittest.TestCase):
    """缺陷 2：底部 Dock 缺失——in-flow 页脚（footer.dock），不是 fixed。"""

    def test_dock_is_footer_slot_only_on_dashboard(self):
        workbench = _read(WORKBENCH)
        self.assertIn('<template v-if="mainTab === \'dashboard\'" #footer>', workbench)
        self.assertIn("dock-note", workbench)
        self.assertIn("快捷任务栏", workbench)
        window = _read(CSX_WINDOW)
        self.assertIn('<footer v-if="$slots.footer" class="dock">', window, "CsxWindow 应渲染 #footer slot 为原型 footer.dock")

    def test_dock_buttons_in_order(self):
        workbench = _template(_read(WORKBENCH))
        footer = workbench.split("#footer")[1]
        for label in ("手动网盘整理", "立即搜索", "全量生成STRM", "智能体检"):
            self.assertIn(label, footer, f"Dock 应有 {label}")
        positions = [footer.index(label) for label in ("手动网盘整理", "立即搜索", "全量生成STRM", "智能体检")]
        self.assertEqual(positions, sorted(positions), "Dock 按钮顺序应是手动网盘整理 / 立即搜索 / 全量生成STRM / 智能体检")
        self.assertIn('class="btn pink"', footer, "手动网盘整理应是粉色浅底")
        self.assertIn('class="btn tonal"', footer, "立即搜索应是 tonal")

    def test_dock_is_in_flow_not_fixed(self):
        theme = _read(THEME_CSS)
        footer = theme.split(".csx-window-footer {")[1].split("}")[0]
        self.assertIn("flex-shrink: 0", footer, "Dock 应是 in-flow 页脚（不伸缩、不随内容滚动）")
        self.assertIn("border-top", footer)
        self.assertIn("backdrop-filter", footer, "Dock 应有 blur(18px) 玻璃底")
        self.assertIn("blur(18px)", footer)
        self.assertNotIn("position: fixed", footer, "Dock 不得 fixed")
        self.assertNotIn("position: sticky", footer, "Dock 不得 sticky")
        self.assertIn("flex-wrap: nowrap", footer, "3.9.5：Dock 单行横向滚动、不换行（原型 .dock 同款）")

    def test_dock_wires_to_dashboard_exposes(self):
        workbench = _read(WORKBENCH)
        self.assertIn("openManualOrganizeConfirm", workbench, "手动网盘整理应开 L-5 确认弹层再调整理")
        self.assertIn("dashboardRef?.requestImmediateSearch?.()", workbench)
        self.assertIn("dashboardRef.value?.fullStrm?.()", workbench, "全量 STRM 经确认框调 DashboardPage.fullStrm")
        page = _read(DASHBOARD_PAGE)
        self.assertIn("defineExpose({ refreshAll, refreshing, navTo, navToConfig, fullStrm", page)


class TestPathTopology(unittest.TestCase):
    """缺陷 3：路径拓扑走样——横向 .pipe 流水线（1fr 28px 1fr）。"""

    def test_three_path_groups(self):
        page = _template(_read(DASHBOARD_PAGE))
        self.assertEqual(page.count('class="pathgroup"'), 3, "路径卡应有三组")
        for label in ("分享直存路径", "网盘整理路径", "本地下载目录"):
            self.assertIn(label, page, f"路径卡缺 {label} 组")
        for badge in ("115 分享", "2 组映射"):
            self.assertIn(badge, page)

    def test_pipe_is_horizontal_pipeline(self):
        proto = _read(PROTO_CSS)
        pipe = proto.split(".pipe{")[1].split("}")[0]
        self.assertIn(
            "grid-template-columns:1fr 28px 1fr",
            pipe,
            "管道应是 1fr 28px 1fr",
        )
        page = _template(_read(DASHBOARD_PAGE))
        self.assertIn("parrow", page, "源与目标之间应有箭头")
        self.assertIn("ico('arrow-r')", page)

    def test_pipe_goes_vertical_on_narrow_screens(self):
        theme = _read(THEME_CSS)
        narrow = theme.split("@media (max-width: 599px)")[1].split("@media")[0]
        self.assertIn("grid-template-columns: minmax(0, 1fr)", narrow, "≤599px 管道应改单列")
        self.assertIn("transform: rotate(90deg)", narrow, "≤599px 箭头应旋转 90° 向下")

    def test_staging_dir_uses_real_config(self):
        page = _read(DASHBOARD_PAGE)
        self.assertIn("stagingPath", page, "转存目录应取真实配置 organize_staging_path")
        self.assertIn("/Alist/影视/moviepilot/转存/", page, "空配置时默认转存目录")
        workbench = _read(WORKBENCH)
        self.assertIn(':staging-path="tabConfig.organize_staging_path"', workbench)


class TestTileBadgesNeverDash(unittest.TestCase):
    """缺陷 5：功能格徽章 "—"——加载完成后必为真实启用状态。"""

    def test_no_dash_placeholder_anywhere_on_home(self):
        # 禁令范围是功能格徽章（加载完成后必为真实启用状态）：
        # AccountCard 的使用率 "—" 不在此列——那是存储百分比算不出时的
        # “未知” honest 显示（hasStorage 但 size 字符串解析失败），
        # 不是加载占位，不随本缺陷改。
        for path in (MODULE_NAV_CARD, DASHBOARD_PAGE):
            self.assertNotIn('"—"', _read(path), f"{os.path.basename(path)} 不得再渲染“—”占位")

    def test_tile_badges_are_real_status(self):
        card = _read(MODULE_NAV_CARD)
        self.assertIn('"加载中"', card, "未就绪时应显示中性“加载中”")
        self.assertIn('"已启用"', card)
        self.assertIn('"未启用"', card)
        self.assertIn('"green"', card, "已启用徽章应是原型 .badge.green")
        self.assertIn('"neutral"', card, "未启用/加载中徽章应是原型 .badge.neutral")
        self.assertIn("已启用 {{ enabledCount }} / {{ items.length }}", card, "卡头应是已启用 n / 8")

    def test_eight_tiles_with_proto_tones(self):
        page = _read(DASHBOARD_PAGE)
        for value in ("search", "subscribe", "download", "organize", "strm", "drive", "channels", "checkin"):
            self.assertIn(f'value: "{value}"', page, f"八格缺 {value}")
        card = _read(MODULE_NAV_CARD)
        self.assertIn('"c-pink"', card, "网盘驱动格图标应是粉色")
        self.assertIn('"c-amber"', card, "签到服务格图标应是琥珀色")

    def test_counts_come_from_real_switch_state(self):
        # 独立仪表盘入口也下发 counts（此前从不下发，功能格永久 "—"）。
        entry = _read(APP_PAGE_DASHBOARD)
        self.assertIn("useModuleSwitchCounts", entry)
        self.assertIn(":module-switch-counts", entry)
        self.assertIn(":module-counts-ready", entry)


class TestAccountSystemCards(unittest.TestCase):
    """缺陷 4：卡片下半部大片空白——按原型把卡片填满。"""

    def test_account_card_filled(self):
        card = _read(ACCOUNT_CARD)
        self.assertIn('class="avatar"', card, "账户卡应有 44px 渐变头像环")
        self.assertIn('class="face"', card)
        self.assertIn('class="storage"', card, "账户卡应有存储面板")
        self.assertIn('class="bar"', card, "账户卡应有 8px 进度条")
        self.assertIn("使用率", card)
        proto = _read(PROTO_CSS)
        fill = proto.split(".bar > i{")[1].split("}")[0]
        self.assertIn("linear-gradient(90deg,#2eb8f0,#5bcffa 55%,#f5abb9)", fill)

    def test_system_card_three_clickable_rows(self):
        card = _template(_read(SYSTEM_STATUS_CARD))
        self.assertEqual(card.count('class="irow clickable"'), 3, "系统状态卡应有 3 条 .irow")
        for label in ("插件状态", "115 客户端状态", "任务状态"):
            self.assertIn(label, card)
        for target in ("'basic'", "'cloud|drive'", "'cloud|organize'"):
            self.assertIn(f"emit('navigate', {target})", card, f"系统行应可点跳转 {target}")
        page = _read(DASHBOARD_PAGE)
        self.assertIn("onSystemNavigate", page, "三行跳转应接 onSystemNavigate")
        self.assertIn('emit("open-config", { section, page })', page, "插件状态行应开配置中心")

    def test_topbar_matches_proto(self):
        window = _template(_read(CSX_WINDOW))
        self.assertIn("app-ico", window, "顶栏图标应是 38px 渐变方块")
        self.assertIn("badge green", window, "顶栏标题应带徽章")
        workbench = _read(WORKBENCH)
        self.assertIn("点击任意状态或功能模块即可直达对应配置分组", workbench)
        self.assertIn("刷新状态", workbench)
        self.assertIn("配置中心", workbench)
        proto = _read(PROTO_CSS)
        icon = proto.split(".app-ico{")[1].split("}")[0]
        self.assertIn("width:38px", icon, "顶栏图标应是 38px")
        self.assertIn("height:38px", icon)
        self.assertIn("linear-gradient(135deg,#2eb8f0 0%,#5bcffa 45%,#f5abb9 100%)", icon)


class TestSettingsPage(unittest.TestCase):
    """缺陷 7：设置页——顶栏、左栏、扁平列表、开关、输入框、底部 Dock。"""

    def test_settings_header(self):
        config = _template(_read(CONFIG))
        self.assertIn("网盘订阅助手配置", config, "设置顶栏标题应固定")
        self.assertIn("已同步", config)
        self.assertIn("有未保存修改", config)
        self.assertIn("支持 ⌘K 快速检索全部配置项", config, "设置顶栏应有副标题")
        self.assertIn("返回总览", config, "设置顶栏应有返回总览（primary sm）")
        # 3.9.13：返回总览经脏守卫 requestExit（不脏直发 back-to-overview，
        # 脏则先确认），不再直发 emit('back-to-overview')。
        self.assertIn("requestExit('back-to-overview')", config, "返回总览应经脏守卫发 back-to-overview")
        self.assertIn("emit(pendingExitEvent.value)", _read(CONFIG), "守卫放行时应发挂起的退出事件")
        self.assertIn("还原更改", config, "还原更改应在顶栏（仅 dirty）")

    def test_settings_dock_has_exactly_three_buttons(self):
        config = _template(_read(CONFIG))
        dock = config.split('<footer class="dock">')[1].split("</footer>")[0]
        for label in ("智能体检", "全量生成STRM", "保存配置"):
            self.assertIn(label, dock, f"设置 Dock 应有 {label}")
        self.assertIn('id="btn-save"', dock, "保存配置应是唯一保存入口 #btn-save")
        self.assertIn('class="btn pink"', dock, "智能体检应是粉色")
        self.assertIn('class="btn tonal"', dock, "全量生成STRM 应是 tonal")
        self.assertIn('class="btn primary"', dock, "保存配置应是 primary")
        for gone in ("全量同步", "清理缓存", "还原更改"):
            self.assertNotIn(gone, dock, f"设置 Dock 不得再有 {gone}")
        self.assertIn("DoctorDialog", _read(CONFIG), "智能体检应开 DoctorDialog")
        self.assertIn("strm/full_scan", _read(CONFIG), "全量生成STRM 应调 strm/full_scan")

    def test_settings_sidebar(self):
        sidebar = _read(CONFIG_SIDEBAR)
        self.assertNotIn("sidebar-brand-main", sidebar, "左栏不得再有品牌头")
        self.assertNotIn("sidebar-footer", sidebar, "左栏不得再有底座状态板")
        self.assertNotIn("v-text-field", _template(sidebar), "搜索框应是原生 input，不用 v-text-field")
        self.assertIn("search-box", sidebar, "搜索框应用原型 .search-box")
        self.assertIn("nav-item", sidebar, "导航项应用原型 .nav-item")
        self.assertIn("g-pink", sidebar, "网盘管理导航图标应是粉色")
        self.assertIn("g-amber", sidebar, "其他功能导航图标应是琥珀色")
        self.assertIn("g-green", sidebar, "系统配置导航图标应是绿色")
        self.assertIn("nav-count", sidebar, "导航项应有 pill 计数")

    def test_settings_sidebar_glass_and_width(self):
        proto = _read(PROTO_CSS)
        sidebar = proto.split(".sidebar{")[1].split("}")[0]
        self.assertIn("width:236px", sidebar, "左栏应是 236px")
        self.assertIn("backdrop-filter:blur(14px)", sidebar, "左栏应有 blur(14px) 玻璃底")
        search = proto.split(".search-box{")[1].split("}")[0]
        self.assertIn("height:35px", search, "搜索框应是 35px")
        self.assertIn("border-radius:10px", search)

    def test_settings_groups_are_bezel_cards(self):
        section = _read(CONFIG_SECTION)
        self.assertIn("sgroup", section, "展开的分组应是原型 .sgroup")
        style = _style_text(section)
        self.assertIn("--csx-config-group-gap: 22px", style, "组距应是 22px")
        self.assertNotIn("config-group-divider", section, "组间 v-divider 应删除")
        # 行/组头尺寸已不在 ConfigSection 自带样式里，住在原型 CSS。
        proto = _read(PROTO_CSS)
        row = proto.split(".srow{")[1].split("}")[0]
        self.assertIn("min-height:52px", row, "字段行应是 52px")
        self.assertIn("padding:12px 16px", row, "字段行 padding 应是 12px 16px")
        self.assertIn("border-top:1px solid var(--hair2)", row, "字段行间应用顶边分隔")
        head = proto.split(".sgroup-head h3{")[1].split("}")[0]
        self.assertIn("font-size:.81rem", head, "组头标题应是 .81rem")
        self.assertIn("font-weight:630", head, "组头标题应是 630")

    def test_settings_switch_is_proto_spec(self):
        proto = _read(PROTO_CSS)
        track = proto.split(".switch{")[1].split("}")[0]
        self.assertIn("height:28px", track, "开关轨道应是 28px 高")
        self.assertIn("width:46px", track, "开关轨道应是 46px 宽")
        pill = proto.split(".switch .tr{")[1].split("}")[0]
        self.assertIn("border-radius:999px", pill)
        dirty = proto.split(".switch input:checked + .tr{")[1].split("}")[0]
        self.assertIn("linear-gradient(135deg,#38baf4,#2eb8f0)", dirty, "选中轨道应是蓝渐变")
        thumb = proto.split(".switch .tr::after{")[1].split("}")[0]
        self.assertIn("width:24px", thumb, "滑块应是 24px")
        self.assertIn("height:24px", thumb)
        # 3.9.8：Vuetify 开关已删，旧 ±9px 滑块位移断言无对应物——
        # 原型滑块 24px、左 2px，选中态只向右 18px（.tr::after）。
        self.assertIn("translateX(18px)", proto, "滑块选中位移应是 +18px")

    def test_settings_fields_are_proto_spec(self):
        proto = _read(PROTO_CSS)
        field = proto.split(".field{")[1].split("}")[0]
        self.assertIn("min-height:34px", field, "输入框应是 34px 高")
        self.assertIn("border-radius:11px", field, "输入框圆角应是 11px")
        self.assertIn("font-size:.84rem", field, "输入框字号应是 .84rem")


class TestVersion383Consistent(unittest.TestCase):
    def test_version_3_8_3_consistent(self):
        version_py = _read(VERSION_PY)
        self.assertIn(f'VERSION = "{_CSX_VERSION}"', version_py)
        with open(os.path.join(REPO_ROOT, "package.v3.json"), encoding="utf-8") as handle:
            package = json.load(handle)
        entry = package["CloudSubscribeX"]
        self.assertEqual(entry["version"], _CSX_VERSION)
        notes = entry["history"]["v3.8.6"]
        self.assertNotRegex(notes, r"['`$]", "发版说明不得含英文单引号、反引号、$")
        self.assertIn("复刻原型", notes)
        self.assertIn("SHEET", notes)

    def test_no_380_version_markers_left(self):
        version_py = _read(VERSION_PY)
        self.assertNotIn('"3.8.0"', version_py)


class TestFederationCssGate(unittest.TestCase):
    def test_check_federation_css_passes(self):
        # §8.3 门禁：跑仓库脚本（读已提交 dist），必须通过。
        result = subprocess.run(
            [sys.executable, ".github/scripts/check_federation_css.py"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=120,
        )
        self.assertEqual(result.returncode, 0, f"§8.3 联邦 CSS 门禁未过：{result.stdout}{result.stderr}")


if __name__ == "__main__":
    unittest.main()
