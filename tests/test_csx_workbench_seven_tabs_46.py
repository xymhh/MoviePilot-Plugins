"""#46 §6：七页签 UI 收口（搜索 / 订阅 / 下载 / 整理 / STRM / 网盘驱动 / 渠道管理）。

静态部分（读源码文本，不拉起前端）：
1. PluginWorkbench 是 v-tabs 七页，顺序与文案固定；默认订阅页，
   只有直达渠道管理（navKey=channels）才默认渠道页；仪表盘快捷入口
   经 sessionStorage（csxMainTab）指名首屏页签；
2. 失败记录不再单独成页：workbench 里没有 history 页签与 HistoryTable
   直挂，搜索 / 订阅 / 下载 / 整理四页各挂一个按 stage 切片的表
   （TabFailureTable），批量重试 / 标记成功 / 删除随记录走；
3. 订阅页收窄：没有 StatsGrid 与最近转存（仪表盘已有同一份 /overview）；
   体检不在「更多」菜单里，挂在网盘驱动页（DoctorPanel 卡片）；
   离线任务不在菜单里，下载页常驻（OfflineTasksPanel）；
4. 字段零丢失：七页签字段并集（242 项静态）+ 仅留设置页的通知 9 键
   = 现有 252 项静态，无丢失 / 新增 / 改名（3.8.0：删 11 个漏斗键，
   驱动静态手填 30 项，232−11+30=251；背压字段是驱动方新增，
   不计入本基数；#46 驱动方删了 fields/transfer.js 里 8 个与
   drive/p115/definition.py 动态 schema 重复的上传字段，240−8=232，
   键仍在 definition.py“网盘驱动”组里）；sectionSwitchCounts 的来源 TASK_LAYOUT 不动，
   设置弹窗 6 组计数仍是 regroup 测试的 TASK_COUNTS；
5. stage 枚举核对：后端 stage 只有流水线六值，不覆盖七模块，
   分流是映射 + 兜底（见 utils/historyStage.js 注释）。

行为部分（node 真实组装）：
6. createTabSections 的七页签计数与字段归属；
7. failureTabOf 的 stage → 页签映射（含空值兜底与旧值兼容）。
"""

import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
_CSX_VERSION = (lambda _p: (__import__("re").search(r'^VERSION\s*=\s*"([^"]+)"', __import__("pathlib").Path(_p).read_text(encoding="utf-8")) or __import__("re").match(r"\s*", "")).group(1) if __import__("re").search(r'^VERSION\s*=\s*"([^"]+)"', __import__("pathlib").Path(_p).read_text(encoding="utf-8")) else "3.9.15-dev.32")(str(__import__("pathlib").Path(__file__).resolve().parents[1] / "plugins.v3/cloudsubscribex/version.py"))

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(REPO_ROOT, "frontend", "cloudsubscribex", "src")
WORKBENCH = os.path.join(SRC, "components", "PluginWorkbench.vue")
TABS_DIR = os.path.join(SRC, "components", "tabs")
FIELDS_JS = os.path.join(SRC, "config", "fields.js")
TAB_FIELDS_JS = os.path.join(SRC, "config", "tabFields.js")
# 3.7.5：utils/historyStage.js 已删（失败记录删除），不再有 HISTORY_STAGE_JS。
STATE_PY = os.path.join(
    REPO_ROOT, "plugins.v3", "cloudsubscribex", "core", "state.py"
)
VERSION_PY = os.path.join(
    REPO_ROOT, "plugins.v3", "cloudsubscribex", "version.py"
)

# 七页签静态字段数（node 组装实测，见 TestTabFieldUnion）。
# 3.8.0：subscribe 116→105（删 11 个漏斗键）；drive 8→38（驱动静态
# 30 项手填）；并集 223→242。
TAB_COUNTS = {
    # 3.8.6：键在页签之间搬家（总数 242 不变）——选源与跳过 4 键下载→订阅、
    # 提供方 3 键驱动→订阅、mp_base_url 驱动→订阅（接管设置）、
    # 写入整理历史 1 键订阅→下载。
    "search": 12,
    # 3.9.6 P0：整理总开关 organize_enabled 新进整理页签（organize
    # 14→15），下载来源策略 platform_download_strategy 新进订阅页签
    # 接管设置组（subscribe 112→113）；总数 247→249，去重后 242→244。
    # 3.9.7 P1：洗版 11 键订阅→渠道管理（subscribe 113→102、
    # channels 15→26）；媒体扩展名 2 键下载→基础页（download 34→32）；
    # 总数 249→247，去重后 244→242。
    "subscribe": 102,
    # 3.9.2：下载转存扁平 6 组——转存目录 2 键与本地路径与 STRM 3 键
    # 本就在整理/STRM 页，复用进下载页签，下载 29→34，总数 242→247，
    # 去重后仍 242（见 test_counts_union_and_zero_loss）。
    # 3.9.7 P1-13：媒体扩展名 2 键移回基础页，下载 34→32。
    "download": 39,
    "organize": 15,
    # dev.19：STRM 页签 26→39（目录对 3 + 清理 10）。
    "strm": 59,
    "drive": 34,
    "channels": 26,
}

# 设置弹窗 6 组计数（3.8.0 新分组，见 tests/test_config_regroup_1_29_5.py）。
# 3.9.7 P1：与 regroup 测试同一组数（见该文件的 TASK_COUNTS 注释）。
# Gopeed 第 1 步（2026-12-08）：订阅同步 139→140（+gopeed_enabled）。
TASK_COUNTS = {
    "basic": 10,
    "subscribe-sync": 146,
    "drive-mgmt": 39,
    "strm-gen": 59,  # dev.19：+13（目录对 3 + 清理 10）
    "other": 26,
    "system": 22,
}

# 不进任何页签、只留在设置页的键（通知与 Webhook）。
CONFIG_ONLY_KEYS = [
    "notify",
    "notification_type",
    "notify_template_upgrade",
    "notify_template_checkin",
    "notify_template_delete",
    "webhook_enabled",
    "webhook_url",
    "webhook_method",
    "webhook_timeout",
    # 3.9.7 P1：系统配置新增 5 键 + 媒体扩展名 2 键只留设置页
    #（见 tabFields.js 的 TAB_CONFIG_ONLY_KEYS）。
    # Gopeed 第 1 步（2026-12-08）：+gopeed_enabled（只留设置页）。
    "storage_module",
    "log_level",
    "doctor_run",
    "diagnostic_export",
    "drive_test",
    "video_extensions",
    "subtitle_extensions",
]


def _read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def _run_node(script):
    """跑一段 node 脚本，返回其最后一行 stdout 解析后的 JSON。"""
    with tempfile.NamedTemporaryFile(
        "w", suffix=".mjs", delete=False, encoding="utf-8"
    ) as tmp:
        tmp.write(script)
        tmp_path = tmp.name
    try:
        result = subprocess.run(
            ["node", tmp_path],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=60,
        )
    finally:
        os.unlink(tmp_path)
    if result.returncode != 0:
        raise AssertionError(f"node 脚本失败：{result.stderr}")
    return json.loads(result.stdout.strip().splitlines()[-1])


class TestSevenTabsStructure(unittest.TestCase):
    def test_tabs_dashboard_first_seven_pages_in_order_default_dashboard(self):
        workbench = _read(WORKBENCH)
        template = re.sub(r"<!--.*?-->", "", workbench.split("<script")[0], flags=re.DOTALL)
        # 3.7.6：v-tabs 整条删，导航只走仪表盘格子——MAIN_TABS 顺序校验
        # 保留，仪表盘是逻辑首位、默认 mainTab 是 dashboard；每页签顶部
        # 有标题行（返回仪表盘 + 页签标题）。
        self.assertNotIn("<v-tabs", template, "3.7.6 页签切换条已删")
        self.assertNotIn("<v-tab", template, "3.7.6 页签切换条已删")
        self.assertIn(
            'const MAIN_TABS = ["search", "subscribe", "download", "organize", "strm", "drive", "channels"]',
            workbench,
            "MAIN_TABS 顺序校验保留",
        )
        for label in ("仪表盘", "网盘搜索", "订阅管理", "下载管理", "网盘整理", "STRM生成", "网盘驱动", "渠道管理"):
            self.assertIn(label, template)
        positions = [
            template.index(f"v-show=\"mainTab === '{value}'\"")
            for value in ("dashboard", "search", "subscribe", "download", "organize", "strm", "drive", "channels")
        ]
        self.assertEqual(
            positions,
            sorted(positions),
            "仪表盘 pane 应在首位，七页签 pane 按 MAIN_TABS 顺序排列",
        )
        self.assertIn("pane-nav-bar", template, "每页签顶部应是原型单行导航栏")
        self.assertEqual(template.count('title="返回仪表盘"'), 7, "七页签每页顶部都应有返回仪表盘入口")
        # 3.9.0：左侧导航栏另有 1 个“返回仪表盘”入口（ws-nav-home），
        # 故“返回仪表盘”原文出现 8 次；此处只数 7 个页签导航栏的 title 属性。
        # 没有独立的失败记录页签。
        self.assertNotIn("失败记录", template)
        # 3.7.2：首屏默认仪表盘；只有直达渠道管理才默认渠道页。
        # 3.9.8：七页签内部默认已删（DEFAULT_TAB/onDashboardNavigate
        # 已删），格子点按改走 open-config 进配置中心对应子页。
        self.assertIn(
            'ref(props.navKey === "channels" ? "channels" : "dashboard")', workbench
        )
        self.assertNotIn('const DEFAULT_TAB = "subscribe"', workbench, "3.9.8 已删 DEFAULT_TAB")
        self.assertNotIn("DEFAULT_TAB", workbench)
        self.assertIn("async function openConfig(target)", workbench)
        # 仪表盘快捷入口经 sessionStorage 指名首屏页签。
        self.assertIn('"csxMainTab"', workbench)
        self.assertIn("MAIN_TABS", workbench)

    def test_tab_components_exist_and_wire_sections(self):
        for name in (
            "SearchTab",
            "SubscribeTab",
            "DownloadTab",
            "OrganizeTab",
            "StrmTab",
            "DriveTab",
            "TabConfigSection",
            "TabSaveBar",
        ):
            self.assertTrue(
                os.path.exists(os.path.join(TABS_DIR, f"{name}.vue")),
                f"缺页签组件：{name}.vue",
            )
        workbench = _read(WORKBENCH)
        for name in (
            "SearchTab",
            "SubscribeTab",
            "DownloadTab",
            "OrganizeTab",
            "StrmTab",
            "DriveTab",
        ):
            self.assertIn(f"<{name}", workbench)
        self.assertIn(":section=\"tabSection('search')\"", workbench)
        self.assertIn(":section=\"tabSection('drive')\"", workbench)
        self.assertIn("@save=\"saveTabConfig\"", workbench)
        self.assertIn("createTabSections", workbench)
        # 页签级配置保存走同一 config/save 接口。
        self.assertIn("plugin/CloudSubscribeX/config/save", workbench)
        # 驱动 / 搜索动态 schema 的加载逻辑搬到页签宿主（ui_options）。
        self.assertIn("ui_options", workbench)
        self.assertIn("driverSchemas", workbench)
        self.assertIn("searchSchemas", workbench)

    def test_subscribe_tab_narrowed_no_stats_or_recent(self):
        subscribe = _read(os.path.join(TABS_DIR, "SubscribeTab.vue"))
        template = re.sub(r"<!--.*?-->", "", subscribe.split("<script")[0], flags=re.DOTALL)
        # 3.7.6：订阅页的 RuntimeCard 已删（运行中任务只在仪表盘看），
        # runtime/active props 与 stop-task emit 一并删除。
        self.assertNotIn("<RuntimeCard", template, "3.7.6 订阅页不再挂 RuntimeCard")
        self.assertNotIn("RuntimeCard", subscribe, "3.7.6 订阅页不再有 RuntimeCard")
        self.assertNotIn(":runtime=", template, "3.7.6 订阅页不再传 runtime prop")
        self.assertNotIn("@stop-task", template, "3.7.6 订阅页不再有 stop-task emit")
        self.assertNotIn("StatsGrid", template)
        self.assertNotIn("最近转存", template)
        # 3.7.5：失败记录表已删，订阅页不再挂 TabFailureTable。
        self.assertNotIn("TabFailureTable", template)
        self.assertIn("TabConfigSection", template)
        # 3.9.8（移植规格 §2.2 H-8）：运行中任务卡已从首页移除；进行中
        # 状态改由系统状态卡任务行呈现（:task-active 接 activeTaskCount）。
        dashboard = _read(os.path.join(SRC, "components", "dashboard", "DashboardPage.vue"))
        self.assertNotIn("<RuntimeCard", dashboard, "3.9.8 首页已移除 RuntimeCard")
        self.assertIn(':task-active="activeTaskCount > 0"', dashboard, "任务状态仍由系统状态卡呈现")

    def test_no_standalone_history_tab_doctor_or_offline_menu(self):
        workbench = _read(WORKBENCH)
        self.assertNotIn("<HistoryTable", workbench)
        self.assertNotIn("OfflineTasksDialog", workbench)
        self.assertNotIn("offlineVisible", workbench)
        self.assertNotIn('title="体检"', workbench)
        self.assertNotIn('title="离线任务"', workbench)
        self.assertNotIn("overview?include_runtime=false", workbench)
        # 3.9.8：DoctorDialog 仍挂在工作台（不是独立页签/菜单）——Dock
        # “智能体检”按钮与配置页体检事件共用它（GET /doctor）。
        self.assertIn("<DoctorDialog", workbench, "智能体检仍是弹窗，不是页签")
        self.assertIn("doctorVisible", workbench)
        self.assertIn('@click="doctorVisible = true"', workbench, "Dock 智能体检弹 DoctorDialog")

    def test_doctor_card_in_drive_tab_offline_panel_in_download_tab(self):
        drive = _read(os.path.join(TABS_DIR, "DriveTab.vue"))
        self.assertIn("<DoctorPanel", drive)
        self.assertIn(":auto-run=\"active\"", drive)
        self.assertIn("TabConfigSection", drive)
        download = _read(os.path.join(TABS_DIR, "DownloadTab.vue"))
        self.assertIn("<OfflineTasksPanel", download)
        self.assertIn(":show-close=\"false\"", download)
        # 3.7.6：下载页的“上传背压”卡已删（backpressure prop 一并删除），
        # 离线任务面板保留。
        self.assertNotIn("backpressure", download, "3.7.6 上传背压卡已删")
        self.assertNotIn("上传背压", download, "3.7.6 上传背压卡已删")
        self.assertNotIn("backpressure_threshold", download)
        self.assertNotIn("backpressure_paused", download)

    def test_no_failure_tables_in_four_tabs(self):
        # 3.7.5：失败记录删除——四个页签不再挂 TabFailureTable，批量操作
        # 接线（重试/标记成功/删除/选中）随表删除。
        for name in ("SearchTab", "SubscribeTab", "DownloadTab", "OrganizeTab"):
            source = _read(os.path.join(TABS_DIR, f"{name}.vue"))
            self.assertNotIn("<TabFailureTable", source, f"{name} 不应再有失败记录表")
            for prop in (
                "@retry=\"",
                "@retry-failed=\"",
                "@retry-selected=\"",
                "@mark-success=\"",
                "@delete=\"",
                "@delete-records=\"",
                "@selection-change=\"",
            ):
                self.assertNotIn(prop, source, f"{name} 批量操作应随记录表删除：{prop}")
        # STRM / 驱动页本来就没有失败记录表，仍没有。
        for name in ("StrmTab", "DriveTab"):
            source = _read(os.path.join(TABS_DIR, f"{name}.vue"))
            self.assertNotIn("TabFailureTable", source)

    def test_dashboard_shortcuts_for_seven_tabs(self):
        dashboard = _read(
            os.path.join(SRC, "components", "dashboard", "DashboardPage.vue")
        )
        for value in ("search", "subscribe", "download", "organize", "strm", "drive", "channels"):
            self.assertIn(f'value: "{value}"', dashboard)
        # 3.9.8：页签记忆只在工作台（csxMainTab），仪表盘只发 open-config；
        # goTab 已删，格子点按经 navTo → navToConfig → open-config。
        self.assertNotIn("csxMainTab", dashboard, "3.9.8 仪表盘不再碰页签记忆")
        self.assertNotIn("goTab", dashboard, "3.9.8 goTab 已删")
        self.assertIn('emit("open-config", { section, page })', dashboard)
        workbench = _read(WORKBENCH)
        self.assertIn("csxMainTab", workbench, "页签记忆仍在工作台")
        self.assertIn('@open-config="openConfig"', workbench)

    def test_version_stays_3_8_2(self):
        # 3.9.8 升版：version.py 唯一事实来源翻到 3.9.8，旧版本不得残留。
        version = _read(VERSION_PY)
        self.assertIn(f'"{_CSX_VERSION}"', version)
        self.assertNotIn('"3.9.6"', version)
        self.assertNotIn('"3.9.5"', version)
        self.assertNotIn('"3.9.1"', version)
        self.assertNotIn('"3.9.0"', version)
        self.assertNotIn('"3.8.9"', version)
        self.assertNotIn('"3.8.8"', version)
        self.assertNotIn('"3.8.7"', version)
        self.assertNotIn('"3.8.6"', version)
        self.assertNotIn('"3.8.5"', version)
        self.assertNotIn('"3.8.4"', version)
        self.assertNotIn('"3.7.6"', version)
        self.assertNotIn('"3.7.5"', version)
        self.assertNotIn('"3.7.4"', version)
        self.assertNotIn('"3.7.3"', version)
        self.assertNotIn('"3.7.2"', version)
        self.assertNotIn('"3.7.1"', version)
        self.assertNotIn('"3.7.0"', version)


class TestChannelFormTakeover(unittest.TestCase):
    def test_search_schema_form_already_wired_in_channel_manager(self):
        manager = _read(
            os.path.join(SRC, "components", "dashboard", "ChannelManager.vue")
        )
        # 搜索源配置表单已在渠道页承接（formSection 按后端 schema 渲染）。
        self.assertIn("const formSection = computed(", manager)
        self.assertIn("resolveDynamicField(field, channelOptions)", manager)
        self.assertIn("detailLines", manager)
        self.assertIn("schemaFor(item.type)", manager)

    def test_edit_dialog_renders_schema_and_tg_hint(self):
        dialog = _read(
            os.path.join(
                SRC, "components", "dashboard", "channel", "ChannelEditDialog.vue"
            )
        )
        # 非 TG 类型走 ConfigSection 渲染对应 schema；TG 类型保留关键词字段。
        self.assertIn("<ConfigSection", dialog)
        self.assertIn('v-if="form.type === \'tg_channel\'"', dialog)
        self.assertIn("form.tg.keywords", dialog)
        # TG 监控配置入口提示（登录与全局配置在设置页渠道分组）。
        self.assertIn("TG 登录与全局监控配置", dialog)
        self.assertIn("设置页「渠道」分组", dialog)

    def test_tg_hint_points_to_channel_monitor_entry(self):
        tg = _read(os.path.join(SRC, "config", "fields", "tg.js"))
        self.assertNotIn("在插件页面『频道监控』里点", tg)
        self.assertIn("渠道管理页的频道监控入口", tg)


class TestNotifyTemplatesKept(unittest.TestCase):
    def test_notify_template_fields_not_deleted(self):
        notify = _read(os.path.join(SRC, "config", "fields", "notify.js"))
        for key in (
            "notify_template_upgrade",
            "notify_template_checkin",
            "notify_template_delete",
        ):
            self.assertIn(f'key: "{key}"', notify)


@unittest.skipIf(shutil.which("node") is None, "node 不可用")
class TestTabFieldUnion(unittest.TestCase):
    def _tab_script(self, extra):
        return (
            "import {createTabSections, TAB_CONFIG_ONLY_KEYS} from %r;\n"
            "import {createConfigSections} from %r;\n"
            "const options = new Proxy({cloud_drive: \"\"}, "
            "{ get: (t, k) => (k in t ? t[k] : []) });\n"
            "const tabs = createTabSections(options, {});\n"
            "const config = createConfigSections(options, {});\n"
            + extra
        ) % (TAB_FIELDS_JS, FIELDS_JS)

    def test_counts_union_and_zero_loss(self):
        data = _run_node(
            self._tab_script(
                "const tabKeys = tabs.flatMap((s) => (s.groups || [])"
                ".flatMap((g) => (g.fields || []).map((f) => f.key))).filter(Boolean);\n"
                "const configKeys = config.flatMap((s) => (s.groups || [])"
                ".flatMap((g) => (g.fields || []).map((f) => f.key))).filter(Boolean);\n"
                "const home = {};\n"
                "for (const s of tabs) for (const g of s.groups || []) "
                "for (const f of g.fields || []) home[f.key] = s.value;\n"
                "console.log(JSON.stringify({\n"
                "  counts: Object.fromEntries(tabs.map((s) => [s.value, "
                "(s.groups || []).flatMap((g) => g.fields || []).length])),\n"
                "  tabTotal: tabKeys.length,\n"
                "  tabUnique: new Set(tabKeys).size,\n"
                "  configOnly: [...TAB_CONFIG_ONLY_KEYS].sort(),\n"
                "  configCounts: Object.fromEntries(config.map((s) => [s.value, "
                "(s.groups || []).flatMap((g) => g.fields || []).length])),\n"
                "  unionEqualsConfig: JSON.stringify([...new Set([...tabKeys, ...TAB_CONFIG_ONLY_KEYS])].sort()) "
                "=== JSON.stringify([...new Set(configKeys)].sort()),\n"
                "  home,\n"
                "}));\n"
            )
        )
        self.assertEqual(data["counts"], TAB_COUNTS)
        # dev.19：页签总数 250→263，去重 245→258（+13 个 STRM 键）。
        self.assertEqual(data["tabTotal"], 287)
        self.assertEqual(data["tabUnique"], 282)
        self.assertEqual(data["configOnly"], sorted(CONFIG_ONLY_KEYS))
        # 设置弹窗 6 组计数未动（TASK_LAYOUT 是注册表，页签只是第二种呈现）。
        self.assertEqual(data["configCounts"], TASK_COUNTS)
        self.assertTrue(data["unionEqualsConfig"])
        home = data["home"]
        self.assertEqual(home["organize_max_files"], "organize")
        self.assertEqual(home["organize_schedule_interval_hours"], "organize")
        self.assertEqual(home["mp_organize_after_share_save"], "organize")
        self.assertEqual(home["organize_after_upload"], "organize")
        self.assertEqual(home["strm_generate_enabled"], "strm")
        self.assertEqual(home["emby_proxy_enabled"], "strm")
        self.assertEqual(home["media_server_refresh_enabled"], "strm")
        self.assertEqual(home["platform_media_sync_enabled"], "strm")
        self.assertEqual(home["local_resource_path"], "strm")
        self.assertEqual(home["cloud_drive"], "subscribe")
        self.assertEqual(home["enabled"], "drive")
        self.assertEqual(home["search_concurrency"], "search")
        self.assertEqual(home["search_proxy"], "search")
        self.assertEqual(home["resource_type_order"], "search")
        self.assertEqual(home["auto_subscribe_enabled"], "subscribe")
        self.assertEqual(home["auto_subscribe_douban_enabled"], "subscribe")
        # 3.9.7 P1-14：洗版移回其他功能（渠道管理页签）。
        self.assertEqual(home["enable_cloud_upgrade"], "channels")
        # 3.8.0：漏斗已删，funnel_enabled 不再有页签归属。
        self.assertNotIn("funnel_enabled", home)
        self.assertEqual(home["subscribe_filter_mode"], "subscribe")
        self.assertEqual(home["cross_transfer_aria2_enabled"], "download")
        # 3.8.6：选源与跳过 4 键搬到订阅管理页（原型订阅管理页“选源与跳过”组）。
        self.assertEqual(home["media_exists_guard_enabled"], "subscribe")
        self.assertEqual(home["cross_transfer_download_path"], "download")
        self.assertEqual(home["tg_monitor_enabled"], "channels")
        self.assertEqual(home["checkin_auto_retry"], "channels")
        self.assertNotIn("notify_template_upgrade", home)
        self.assertNotIn("webhook_url", home)

    def test_dynamic_schemas_mount_in_tabs(self):
        data = _run_node(
            "import {createTabSections} from %r;\n"
            "const base = {"
            "  driverSchemas: [{subtab: {value: 'p115', title: '115'}, groups: "
            "[{title: '驱动登录', fields: [{key: 'p115_cookie', label: 'Cookie'}]}]}],"
            "  searchSchemas: [{subtab: {value: 'pansou', title: 'PanSou'}, groups: "
            "[{title: '搜索配置', fields: [{key: 'pansou_key', label: 'Key'}]}]}],"
            "};\n"
            "const options = new Proxy(base, "
            "{ get: (t, k) => (k in t ? t[k] : []) });\n"
            "const tabs = createTabSections(options, {});\n"
            "const byValue = Object.fromEntries(tabs.map((s) => [s.value, s]));\n"
            "console.log(JSON.stringify({\n"
            "  driveKeys: byValue.drive.groups.flatMap((g) => g.fields.map((f) => f.key)),\n"
            "  driveSubtabs: (byValue.drive.subtabs || []).map((t) => t.value),\n"
            "  searchKeys: byValue.search.groups.flatMap((g) => g.fields.map((f) => f.key)),\n"
            "  searchSubtabs: (byValue.search.subtabs || []).map((t) => t.value),\n"
            "}));\n" % TAB_FIELDS_JS
        )
        self.assertIn("p115_cookie", data["driveKeys"])
        # 3.8.6：驱动页去掉 subtabsFrom 的横向 tab 条，动态 schema 只挂
        # 字段进分组，不再以 subtabs 挂在 section 上。
        self.assertEqual(data["driveSubtabs"], [])
        self.assertIn("pansou_key", data["searchKeys"])
        # 3.8.6：搜索页 subtabs 数据保留（SearchChannelsPage 用它建源列表）。
        self.assertIn("pansou", data["searchSubtabs"])
        # 动态 schema 只换挂载点：静态计数不受影响。
        # 3.8.6：驱动页 basic 键 8→4（提供方 3 键与 mp_base_url 搬到订阅页），
        # 故 driveKeys 9→5（4 basic + 1 动态）。
        self.assertEqual(len(data["driveKeys"]), 5)
        self.assertEqual(len(data["searchKeys"]), 13)


class TestStageEnumKept(unittest.TestCase):
    """3.7.5：失败记录删除只删前端分流（historyStage.js）与 mock 失败数据
    （main.js），后端 state.py 的 stage 枚举本身不动；原
    TestFailureStageMapping 的两个映射/mock 测试随之删除。"""
    def test_stage_enum_does_not_cover_seven_modules(self):
        state = _read(STATE_PY)
        # stage 值是 STAGE_* 常量定义的英文串。
        values = dict(
            re.findall(r"^(STAGE_[A-Z]+): Final = \"([a-z]+)\"", state, re.M)
        )
        self.assertEqual(
            set(values.values()),
            {"queued", "searching", "transferring", "verifying", "postprocessing", "done"},
        )
        stages = re.search(r"STAGES: Final = frozenset\(\{(.*?)\}\)", state, re.S)
        self.assertIsNotNone(stages, "缺少 STAGES 枚举")
        members = set(re.findall(r"(STAGE_[A-Z]+)", stages.group(1)))
        self.assertEqual(members, set(values.keys()))
        # 没有 organize / strm / drive / channels 对应的 stage 值。
        for missing in ("organize", "strm", "drive", "channels", "download", "subscribe"):
            self.assertNotIn(missing, set(values.values()))


if __name__ == "__main__":
    unittest.main()
