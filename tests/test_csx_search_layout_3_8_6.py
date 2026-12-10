"""3.8.6 网盘搜索页按复刻原型重做。

Howard 2026-12-03 手机截图：线上 3.8.5 的网盘搜索子页仍是横向源 tab 条
（通用设置 / PanSou / HDHive / … / 更多 (16)）+ 下方分组，与复刻原型
不像。根因：ConfigSection 只要 section.subtabs 存在就渲染横向 subtab 条，
tabFields.js 的 TAB_LAYOUT 给 search 页挂了 subtabsFrom: "search"，
工作台 SearchTab → TabConfigSection → ConfigSection 全是 tab 条形态；
SearchChannelsPage（原型形态）只在设置页 configSubView === 'channels'
时挂载，默认 'list' 根本看不到。

修法（布局形态以原型为准，键名以后端为准）：
- SearchTab 改挂 SearchChannelsPage（扁平 6 组 + 源行 SHEET），不再走
  TabConfigSection；search 页 subtabsFrom 保留——SearchChannelsPage
  用 section.subtabs 建源列表、section.groups 建各源配置，只改渲染不删数据。
- SearchChannelsPage：搜索缓存独立成组（后端 search_cache_enabled 有
  对应字段）；源行带启用开关（接渠道库）+ 配置项数，点行开 v-dialog
  SHEET（启用开关卡 + 各配置组 + 测试搜索 / 关闭 / 保存）；TG 频道
  点开给原型 toast + 去频道监控；底部测试全部渠道；搜索顺序 12 行开关
  + 当前优先级附注；通用设置组顺序与原型一致。
- Config.vue：订阅同步默认子视图 'list' → 'channels'。
- DownloadTransferPage：7 盘凭证行内展开改 v-dialog 弹层（含扫码登录
  + 二维码占位）；DownloadTab 同步挂上 DownloadTransferPage。
- 订阅管理 / 网盘驱动去掉 subtabsFrom 的横向 tab 条（榜单源改可折叠
  详情组），分组按原型拆齐：订阅接管 / 接管设置 / 订阅行为 / 订阅范围 /
  选源与跳过 / 提供方、上传引擎 / 上传调参 / 熔断与退避 / 上传代理、
  Emby反代 / 媒体信息、频道监控。
- 不许改坏：3.8.5 的 SDK environment 主题信号、深色卡片、Dock、
  毛玻璃、顶栏；工作台窗格 chrome；保存/脏状态/恢复默认值行为不变。

3.9.1 原型还原（本文件断言随之翻新）：
- “高级 · ”改名与默认折叠撤掉，分组恢复原名（整理范围/定时整理/
  115账号/上传引擎/上传调参/熔断与退避/上传代理/Emby反代/签到详情）；
  strm.js“生成设置”拆成“STRM 生成”+“生成设置”。
- 搜索页代理/性能/熔断是三个独立扁平组，不再收进“通用设置”；
  搜索顺序兜底标题改原型全名，未配过时默认只开 6 个。
- 设置弹窗订阅同步 segbar 改成原型 4 页（订阅管理/榜单自动订阅/
  搜索渠道/下载转存），默认订阅管理；“配置列表”删掉。
- 下载转存页组顺序改回 下载与直存/链接直达转存/下载支持的网盘，
  115 标注改“直存目标”，扫码区改 SVG 二维码占位图。
"""

import json
import os
import re
import subprocess
import tempfile
import unittest
_CSX_VERSION = (lambda _p: (__import__("re").search(r'^VERSION\s*=\s*"([^"]+)"', __import__("pathlib").Path(_p).read_text(encoding="utf-8")) or __import__("re").match(r"\s*", "")).group(1) if __import__("re").search(r'^VERSION\s*=\s*"([^"]+)"', __import__("pathlib").Path(_p).read_text(encoding="utf-8")) else "3.9.15-dev.32")(str(__import__("pathlib").Path(__file__).resolve().parents[1] / "plugins.v3/cloudsubscribex/version.py"))

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(REPO_ROOT, "frontend", "cloudsubscribex", "src")
CONFIG_DIR = os.path.join(SRC, "components", "config")
TABS_DIR = os.path.join(SRC, "components", "tabs")
TAB_FIELDS_JS = os.path.join(SRC, "config", "tabFields.js")
SEARCH_TAB = os.path.join(TABS_DIR, "SearchTab.vue")
DOWNLOAD_TAB = os.path.join(TABS_DIR, "DownloadTab.vue")
CHANNELS_PAGE = os.path.join(CONFIG_DIR, "SearchChannelsPage.vue")
TRANSFER_PAGE = os.path.join(CONFIG_DIR, "DownloadTransferPage.vue")
CONFIG_VUE = os.path.join(SRC, "components", "Config.vue")
WORKBENCH = os.path.join(SRC, "components", "PluginWorkbench.vue")
VERSION_PY = os.path.join(REPO_ROOT, "plugins.v3", "cloudsubscribex", "version.py")
PACKAGE_V3 = os.path.join(REPO_ROOT, "package.v3.json")

# 3.8.6：键在页签之间搬家（总数 242 不变）——选源与跳过 4 键下载→订阅、
# 提供方 3 键驱动→订阅、写入整理历史 1 键订阅→下载。
# 3.9.2：下载页签 29 → 34 键——本地路径与 STRM 组新进 STRM 3 键
# （local_resource_path / nfo / image_scrape，同时在 STRM 页）、
# 转存目录组新进 organize_staging_path / organize_staging_cleanup
# （同时在整理页）；去重后总数仍 242，见
# tests/test_csx_download_flat_3_9_2.py。
TAB_COUNTS_386 = {
    # 3.9.7 P1：洗版 11 键订阅→渠道管理（subscribe 113→102、
    # channels 15→26）；媒体扩展名 2 键下载→基础页（download 34→32）。
    "search": 12,
    "subscribe": 102,
    "download": 39,
    "organize": 15,
    # dev.19：STRM 页签 26→39（目录对 3 + 清理 10）。
    "strm": 59,
    "drive": 34,
    "channels": 26,
}

EXPECTED_TAB_GROUPS = {
    "search": ["搜索缓存", "搜索顺序", "搜索代理", "搜索性能", "故障熔断"],
    "subscribe": [
        "订阅接管",
        "接管设置",
        "订阅行为",
        "订阅范围",
        "选源与跳过",
        "提供方",
        # 3.9.7 P1-16：榜单恢复独立组（只有启用开关），排在提供方之后、
        # 运行设置之前。
        "榜单自动订阅",
        "运行设置",
        "代理服务器",
    ],
    # 3.9.2：下载转存页改原型扁平 6 组，页签侧后 3 组为转存控制 /
    # 本地路径与 STRM / 转存目录（前 3 组在 DownloadTransferPage）。
    "download": ["转存控制", "本地路径与 STRM", "转存目录"],
    # 3.9.1：“高级 · ”改名与默认折叠已撤，组名恢复原名。
    # 3.9.6 P0：整理总开关新进首组“网盘整理”。
    "organize": ["网盘整理", "整理范围", "定时整理", "整理开关"],
    "strm": [
        "STRM 生成",
        "生成设置",
        # dev.19：新增“同步目录范围”（目录对 3 键）与“清理无效 STRM”（清理 10 键）。
        "同步目录范围",
        "增量补齐",
        "全量校准",
        "清理无效 STRM",
        "STRM2 目录镜像",
        "Emby反代",
        "反代设置",
        "媒体库",
        "入库通知",
        "媒体信息",
        "媒体库通知",
        "本地媒体与刮削",
    ],
    "drive": [
        "运行设置",
        "115账号",
        "上传引擎",
        "上传调参",
        "熔断与退避",
        "上传代理",
        "请求超时",
    ],
    # 3.9.7 P1-14：洗版 5 组移回渠道管理页签（网盘洗版独立组 + 其余 4 组）。
    "channels": ["频道监控", "TG账号", "监控频道", "画质偏好（全局）", "签到详情", "统一调度", "网盘洗版", "洗版功能", "入库择优（按体积）", "洗版范围", "洗版参数"],
}


def _read(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def _template(source):
    return re.sub(r"<!--.*?-->", "", source.split("<script")[0], flags=re.DOTALL)


def _script(source):
    return source.split("<script", 1)[1] if "<script" in source else ""


def _emits(source):
    match = re.search(r"defineEmits\(\[(.*?)\]\)", _script(source), flags=re.DOTALL)
    if not match:
        return []
    return re.findall(r'"([^"]+)"', match.group(1))


def _run_node(script):
    """跑一段 node 脚本，返回其最后一行 stdout 解析后的 JSON。"""
    with tempfile.NamedTemporaryFile("w", suffix=".mjs", delete=False, encoding="utf-8") as tmp:
        tmp.write(script)
        tmp_path = tmp.name
    try:
        result = subprocess.run(
            ["node", tmp_path],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
    finally:
        os.unlink(tmp_path)
    if result.returncode != 0:
        raise AssertionError(f"node 脚本失败：{result.stderr}")
    return json.loads(result.stdout.strip().splitlines()[-1])


def _tab_sections_script(extra):
    return (
        "import {createTabSections} from %r;\n"
        "const options = new Proxy({cloud_drive: \"\"}, "
        "{ get: (t, k) => (k in t ? t[k] : []) });\n"
        "const tabs = createTabSections(options, {});\n"
        "const byValue = Object.fromEntries(tabs.map((s) => [s.value, s]));\n"
        + extra
    ) % TAB_FIELDS_JS


class TestSearchTabMountsChannelsPage(unittest.TestCase):
    """工作台网盘搜索页改挂 SearchChannelsPage，不再走横向 tab 条。"""

    def test_search_tab_mounts_channels_page_not_tab_config(self):
        template = _template(_read(SEARCH_TAB))
        self.assertIn("<SearchChannelsPage", template)
        self.assertIn("<TabSaveBar", template)
        self.assertNotIn("<TabConfigSection", template)
        self.assertNotIn("subtab", template)
        self.assertNotIn("更多 (", template)
        self.assertIn('<section aria-label="网盘搜索配置"', template)

    def test_search_tab_emits_save_and_goto_tg_monitor(self):
        self.assertEqual(_emits(_read(SEARCH_TAB)), ["save", "goto-tg-monitor"])
        source = _read(SEARCH_TAB)
        self.assertIn("tabHandlers.settingsNotice('test-source')", source)
        self.assertIn("tabHandlers.settingsNotice('scan')", source)
        self.assertIn('@save="emit(\'save\')"', _template(source))

    def test_search_entry_card_still_gone(self):
        template = _template(_read(SEARCH_TAB))
        for gone in (
            "搜索入口",
            "手动添加",
            "立即搜索",
            "mdi-link-variant-plus",
            "mdi-magnify",
            "<v-card",
        ):
            self.assertNotIn(gone, template, f"SearchTab 不得再有搜索入口卡：{gone}")


class TestSearchChannelsPagePrototypeShape(unittest.TestCase):
    """SearchChannelsPage 与原型搜索页形态一致：扁平 6 组 + 源 SHEET。"""

    def test_group_order_matches_prototype(self):
        template = _template(_read(CHANNELS_PAGE))
        # 3.9.1：代理/性能/熔断是三个独立扁平组，不再收进“通用设置”。
        order = ["搜索缓存", "搜索渠道", "搜索顺序", "搜索代理", "搜索性能", "故障熔断"]
        positions = [template.index(title) for title in order]
        self.assertEqual(positions, sorted(positions), "分组顺序应为搜索缓存/搜索渠道/搜索顺序/搜索代理/搜索性能/故障熔断")
        self.assertNotIn("通用设置", template)
        script = _script(_read(CHANNELS_PAGE))
        self.assertIn('"搜索缓存"', script)
        self.assertIn('g?.title === "搜索缓存"', script)
        for group in ("proxyGroups", "perfGroups", "breakerGroups"):
            self.assertIn(group, script, f"缺少 {group} 分组计算属性")

    def test_no_inline_subtray_anymore(self):
        source = _read(CHANNELS_PAGE)
        self.assertNotIn("subtray", source)
        self.assertNotIn("openSource =", source)
        self.assertNotIn('"收起"', source)

    def test_source_rows_have_switch_count_and_chevron(self):
        template = _template(_read(CHANNELS_PAGE))
        self.assertIn("项配置", _script(_read(CHANNELS_PAGE)))
        # 3.9.8：行尾 chevron 是原型 .chev（内联 SVG 箭头），开关是原生
        # .switch，不再用 mdi/v-switch。
        self.assertIn('class="chev"', template)
        self.assertIn("M9 5l7 7-7 7", template)
        self.assertNotIn("mdi-chevron-right", template)
        self.assertIn('class="switch"', template)
        self.assertNotIn("v-switch", template)
        self.assertIn("测试全部渠道", template)
        self.assertIn("channels/${record.id}/test", _script(_read(CHANNELS_PAGE)))

    def test_source_sheet_dialog(self):
        template = _template(_read(CHANNELS_PAGE))
        # 3.9.8：源配置弹层是原型 SHEET（.overlay/.sheet，非 v-dialog）。
        self.assertIn('class="sheet wide"', template)
        self.assertIn('role="dialog"', template)
        self.assertNotIn("<v-dialog", template)
        self.assertNotIn("dialogContentClass", template)
        self.assertIn("搜索源配置", template)
        self.assertIn("已启用", template)
        self.assertIn("已停用", template)
        self.assertIn("测试搜索", template)
        # 2026-12-09：SHEET 保存改成作用域内保存（saveSheetSource），
        # 不再 emit('save') 触发插件全局保存；按钮文案随保存态切换。
        self.assertIn("saveSheetSource", template)
        self.assertIn('"保存中…"', template)
        self.assertIn('"保存"', template)
        script = _script(_read(CHANNELS_PAGE))
        self.assertIn("openSourceRow", script)
        self.assertIn("sheetVisible", script)
        self.assertIn("async function saveSheetSource()", script)

    def test_tg_channel_toast_and_monitor_link(self):
        source = _read(CHANNELS_PAGE)
        self.assertIn("TG 频道没有独立配置，频道列表在「频道监控 / TG 账号」分组维护", source)
        self.assertIn("去频道监控", source)
        self.assertIn('"goto-tg-monitor"', source)

    def test_search_order_twelve_rows_with_switches(self):
        script = _script(_read(CHANNELS_PAGE))
        fallback = re.search(r"const FALLBACK_TYPES = \[(.*?)\n\]", script, flags=re.DOTALL)
        self.assertIsNotNone(fallback, "缺少 FALLBACK_TYPES")
        values = re.findall(r'value: "([^"]+)"', fallback.group(1))
        self.assertEqual(len(values), 12, "搜索顺序应为 12 种资源类型")
        for expected in ("115", "123", "quark", "alipan", "baidu", "magnet"):
            self.assertIn(expected, values)
        # 3.9.1：兜底标题是原型全名（与后端 RESOURCE_TYPE_DISPLAY 一致），
        # 未配过顺序时默认只开 6 个，不再默认全开。
        titles = re.findall(r'title: "([^"]+)"', fallback.group(1))
        self.assertEqual(
            titles,
            [
                "115网盘", "123网盘", "夸克网盘", "阿里云盘", "百度网盘", "UC网盘",
                "天翼云盘", "移动云盘", "光鸭网盘", "迅雷网盘", "磁力链接", "电驴链接",
            ],
        )
        enabled = re.search(r"const FALLBACK_ENABLED = \[(.*?)\]", script, flags=re.DOTALL)
        self.assertIsNotNone(enabled, "缺少 FALLBACK_ENABLED")
        self.assertEqual(
            re.findall(r'"([^"]+)"', enabled.group(1)),
            ["115", "123", "quark", "alipan", "baidu", "magnet"],
        )
        template = _template(_read(CHANNELS_PAGE))
        self.assertIn("当前参与搜索（按优先级）", template)
        self.assertIn("请先在搜索顺序中选择至少一种资源类型", template)

    def test_channel_store_wiring(self):
        script = _script(_read(CHANNELS_PAGE))
        for fragment in (
            "plugin/${props.pluginId}/channels`",
            "channels/${record.id}`",
            "channels`, {",
        ):
            self.assertIn(fragment, script, f"源启用开关应接渠道库端点：{fragment}")
        self.assertIn("toggleSource", script)
        self.assertIn("loadChannels", script)


class TestConfigDefaultSubView(unittest.TestCase):
    """3.9.1：设置页订阅同步是原型 4 页 segbar，默认进订阅管理。"""

    def test_default_subview_is_manage(self):
        config = _read(CONFIG_VUE)
        # 3.9.8：默认子页改由 firstSubViewFor 算——订阅同步的第一页仍是
        # manage（原型 section 的第一页），切分组时 onNavClick 同样置 manage。
        self.assertIn('const configSubView = ref(initialDeepLink.page || firstSubViewFor(activeTab.value))', config)
        self.assertIn('if (sectionValue === "subscribe-sync") return "manage"', config)
        self.assertNotIn('configSubView.value = "list"', config)
        self.assertNotIn("配置列表", config)
        # 3.9.2：segbar 定义从 Config.vue 搬到 tabFields.js 共享常量
        # SUBSCRIBE_SYNC_SUBVIEWS，设置弹窗与工作台共用同一份。
        shared = _read(TAB_FIELDS_JS)
        for view in ("manage", "rank", "channels", "transfer"):
            self.assertIn(f'value: "{view}"', shared, f"segbar 缺少 {view} 页")
        self.assertIn('@save="save"', config)

    def test_workbench_goto_tg_monitor_switches_to_channels(self):
        workbench = _read(WORKBENCH)
        self.assertIn('@goto-tg-monitor="mainTab = \'channels\'"', workbench)


class TestDownloadTransferSheet(unittest.TestCase):
    """下载转存页 7 盘凭证行改弹层；工作台下载管理页同步挂上。"""

    def test_drive_rows_open_sheet_not_subtray(self):
        source = _read(TRANSFER_PAGE)
        self.assertNotIn("subtray", source)
        self.assertNotIn("openDrive =", source)
        self.assertIn("openDriveSheet", source)
        # 3.9.8：网盘凭证弹层是原型 SHEET（.overlay/.sheet，非 v-dialog）。
        self.assertIn('class="sheet wide"', source)
        self.assertIn('role="dialog"', source)
        self.assertNotIn("<v-dialog", source)
        self.assertNotIn("dialogContentClass", source)
        self.assertIn("凭证配置", source)
        self.assertIn("扫码登录", source)
        self.assertIn("sheetQrSvg", source, "扫码区是 SVG 二维码占位图")
        self.assertIn("save", _emits(source))
        # 3.9.1：下载与直存两开关 + 直存目标标注 + SVG 二维码占位图。
        template = _template(source)
        order = ["下载与直存", "链接直达转存", "下载支持的网盘"]
        positions = [template.index(title) for title in order]
        self.assertEqual(positions, sorted(positions), "分组顺序应为下载与直存/链接直达转存/下载支持的网盘")
        self.assertIn("直存目标", source)
        # 3.9.8：凭证页文案明确写“115 是分享直存目标盘”，目标盘一词
        # 已是新版合法文案，不再禁用。
        self.assertIn("分享直存目标盘", source)
        self.assertNotIn('title="下载到本地"', template)
        script = _script(source)
        # 两开关在模板里绑 config 键（组件本地控件，无字段定义）。
        self.assertIn("download_non115_to_local", source)
        self.assertIn("share_direct_to_staging", source)
        self.assertIn("qrPlaceholderSvg", script)
        self.assertIn('aria-label="二维码占位图"', script)

    def test_download_tab_mounts_transfer_page(self):
        template = _template(_read(DOWNLOAD_TAB))
        self.assertIn("<DownloadTransferPage", template)
        self.assertIn('<section aria-label="下载转存"', template)
        # 3.9.4：后 3 组已收进 DownloadTransferPage（内层 ConfigSection
        # 按 section 渲染），不再另挂 TabConfigSection；“下载管理配置”
        # 子区标题不得再出现（注释里提及不算，以去注释后的模板为准）。
        self.assertNotIn("下载管理配置", template)
        self.assertNotIn('aria-label="下载管理配置"', template)
        self.assertIn(':section="section"', template)
        self.assertIn("<TabSaveBar", template)
        self.assertNotIn("<TabConfigSection", template)


class TestTabSectionsPrototypeGroups(unittest.TestCase):
    """node 跑真实 tabFields：分组、计数、tab 条消除、键归属。"""

    def test_counts_and_total_unchanged(self):
        data = _run_node(
            _tab_sections_script(
                "const tabKeys = tabs.flatMap((s) => (s.groups || [])"
                ".flatMap((g) => (g.fields || []).map((f) => f.key))).filter(Boolean);\n"
                "console.log(JSON.stringify({\n"
                "  counts: Object.fromEntries(tabs.map((s) => [s.value, "
                "(s.groups || []).flatMap((g) => g.fields || []).length])),\n"
                "  tabTotal: tabKeys.length,\n"
                "  tabUnique: new Set(tabKeys).size,\n"
                "}));\n"
            )
        )
        self.assertEqual(data["counts"], TAB_COUNTS_386)
        # 3.9.2：下载页签复用 5 键（STRM 3 + 整理 2），总数 242 → 247，
        # 去重后仍 242。3.9.6 P0：organize_enabled + platform_download_strategy
        # 各新进 1 键，总数 247 → 249，去重后 242 → 244。
        # 3.9.7 P1：洗版 11 键订阅→渠道管理、媒体扩展名 2 键下载→基础页，
        # 总数 249 → 247，去重后 244 → 242。
        # dev.19：页签总数 250→263，去重 245→258（+13 个 STRM 键）。
        self.assertEqual(data["tabTotal"], 287)
        self.assertEqual(data["tabUnique"], 282)

    def test_group_titles_match_prototype(self):
        data = _run_node(
            _tab_sections_script(
                "console.log(JSON.stringify({groups: Object.fromEntries("
                "tabs.map((s) => [s.value, (s.groups || []).map((g) => g.title)]))}));\n"
            )
        )
        for value, titles in EXPECTED_TAB_GROUPS.items():
            actual = data["groups"][value]
            if value == "subscribe":
                # 订阅页除原型 8 组外还有榜单各源详情组与洗版组，只断言前缀顺序。
                self.assertEqual(actual[: len(titles)], titles, f"{value} 分组与原型不一致")
            else:
                self.assertEqual(actual, titles, f"{value} 分组与原型不一致")
        # 榜单源组仍在订阅页内（可折叠详情组，非 tab 条）。
        subscribe_titles = data["groups"]["subscribe"]
        self.assertIn("豆瓣推荐与测试", subscribe_titles)
        self.assertIn("TMDB 榜单设置", subscribe_titles)
        self.assertIn("Mikan 连接与测试", subscribe_titles)

    def test_subtab_bars_removed_except_search_data(self):
        data = _run_node(
            _tab_sections_script(
                "console.log(JSON.stringify({subtabs: Object.fromEntries("
                "tabs.map((s) => [s.value, (s.subtabs || []).map((t) => t.value)]))}));\n"
            )
        )
        # 订阅 / 驱动不再有 subtabs 数据，ConfigSection 的横向 tab 条无从渲染。
        self.assertEqual(data["subtabs"]["subscribe"], [])
        self.assertEqual(data["subtabs"]["drive"], [])
        # 搜索页 subtabs 数据保留（SearchChannelsPage 用它建源列表），只改渲染。
        self.assertIn("common", data["subtabs"]["search"])

    def test_moved_field_homes(self):
        data = _run_node(
            _tab_sections_script(
                "const home = {};\n"
                "for (const s of tabs) for (const g of s.groups || []) "
                "for (const f of g.fields || []) home[f.key] = s.value;\n"
                "const groupOf = {};\n"
                "for (const s of tabs) for (const g of s.groups || []) "
                "for (const f of g.fields || []) groupOf[f.key] = g.title;\n"
                "console.log(JSON.stringify({home, groupOf}));\n"
            )
        )
        home = data["home"]
        group_of = data["groupOf"]
        self.assertEqual(home["cloud_drive"], "subscribe")
        self.assertEqual(group_of["cloud_drive"], "提供方")
        self.assertEqual(home["media_exists_guard_enabled"], "subscribe")
        self.assertEqual(group_of["media_exists_guard_enabled"], "选源与跳过")
        self.assertEqual(home["anime_pack_preferred"], "subscribe")
        self.assertEqual(home["platform_transfer_history_enabled"], "download")
        self.assertEqual(group_of["platform_transfer_history_enabled"], "转存控制")
        self.assertEqual(home["period_episode_rules"], "subscribe")
        self.assertEqual(home["upload_engine"], "drive")
        self.assertEqual(group_of["upload_engine"], "上传引擎")
        self.assertEqual(home["cross_transfer_upload_proxy"], "drive")
        self.assertEqual(group_of["cross_transfer_upload_proxy"], "上传代理")
        self.assertEqual(home["emby_proxy_enabled"], "strm")
        self.assertEqual(group_of["emby_proxy_enabled"], "Emby反代")
        self.assertEqual(home["emby_mediainfo_enabled"], "strm")
        self.assertEqual(group_of["emby_mediainfo_enabled"], "媒体信息")
        self.assertEqual(home["tg_monitor_enabled"], "channels")
        self.assertEqual(group_of["tg_monitor_enabled"], "频道监控")


class TestVersion392(unittest.TestCase):
    def test_version_consistent(self):
        version_py = _read(VERSION_PY)
        match = re.search(r'VERSION = "([^"]+)"', version_py)
        self.assertIsNotNone(match)
        self.assertEqual(match.group(1), _CSX_VERSION)
        package = json.loads(_read(PACKAGE_V3))
        entry = package["CloudSubscribeX"]
        self.assertEqual(entry["version"], _CSX_VERSION)
        note = entry["history"]["v3.9.2"]
        self.assertNotIn("'", note, "history notes 不得含英文单引号")
        self.assertNotIn("`", note, "history notes 不得含反引号")
        self.assertNotIn("$(", note, "history notes 不得含 $(")


if __name__ == "__main__":
    unittest.main()
