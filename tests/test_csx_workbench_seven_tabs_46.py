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
4. 字段零丢失：七页签字段并集（223 项静态）+ 仅留设置页的通知 9 键
   = 现有 232 项静态，无丢失 / 新增 / 改名（背压字段是驱动方新增，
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

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(REPO_ROOT, "frontend", "cloudsubscribex", "src")
WORKBENCH = os.path.join(SRC, "components", "PluginWorkbench.vue")
TABS_DIR = os.path.join(SRC, "components", "tabs")
FIELDS_JS = os.path.join(SRC, "config", "fields.js")
TAB_FIELDS_JS = os.path.join(SRC, "config", "tabFields.js")
HISTORY_STAGE_JS = os.path.join(SRC, "utils", "historyStage.js")
STATE_PY = os.path.join(
    REPO_ROOT, "plugins.v3", "cloudsubscribex", "core", "state.py"
)
VERSION_PY = os.path.join(
    REPO_ROOT, "plugins.v3", "cloudsubscribex", "version.py"
)

# 七页签静态字段数（node 组装实测，见 TestTabFieldUnion）。
# #46：download 40→32（fields/transfer.js 删 8 个与 definition.py 重复的上传字段），并集 231→223。
TAB_COUNTS = {
    "search": 12,
    "subscribe": 116,
    "download": 32,
    "organize": 14,
    "strm": 26,
    "drive": 8,
    "channels": 15,
}

# 设置弹窗 6 组计数（未动，见 tests/test_config_regroup_1_29_5.py）。
# #46：transfer 83→75（同上 8 个重复上传字段），总数 240→232。
TASK_COUNTS = {
    "tracking": 91,
    "transfer": 75,
    "playback": 18,
    "notify": 18,
    "channels": 23,
    "drive": 7,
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
        self.assertIn("<v-tabs v-model=\"mainTab\"", template)
        values = re.findall(r'<v-tab value="([^"]+)">', template)
        self.assertEqual(
            values,
            ["dashboard", "search", "subscribe", "download", "organize", "strm", "drive", "channels"],
        )
        for label in ("仪表盘", "搜索", "订阅", "下载", "整理", "STRM", "网盘驱动", "渠道管理"):
            self.assertIn(label, template)
        # 没有独立的失败记录页签。
        self.assertNotIn('<v-tab value="history">', template)
        self.assertNotIn("失败记录", template.split("<v-tabs")[1].split("</v-tabs>")[0])
        # 3.7.2：首屏默认仪表盘；只有直达渠道管理才默认渠道页。
        # 七页签内部默认仍是订阅页（DEFAULT_TAB，见 onDashboardNavigate）。
        self.assertIn(
            'ref(props.navKey === "channels" ? "channels" : "dashboard")', workbench
        )
        self.assertIn('const DEFAULT_TAB = "subscribe"', workbench)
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
            "TabFailureTable",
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
        self.assertIn("<RuntimeCard", template)
        self.assertNotIn("StatsGrid", template)
        self.assertNotIn("最近转存", template)
        self.assertIn("TabFailureTable", template)
        self.assertIn("TabConfigSection", template)

    def test_no_standalone_history_tab_doctor_or_offline_menu(self):
        workbench = _read(WORKBENCH)
        self.assertNotIn("<HistoryTable", workbench)
        self.assertNotIn("DoctorDialog", workbench)
        self.assertNotIn("OfflineTasksDialog", workbench)
        self.assertNotIn("doctorVisible", workbench)
        self.assertNotIn("offlineVisible", workbench)
        self.assertNotIn('title="体检"', workbench)
        self.assertNotIn('title="离线任务"', workbench)
        self.assertNotIn("overview?include_runtime=false", workbench)

    def test_doctor_card_in_drive_tab_offline_panel_in_download_tab(self):
        drive = _read(os.path.join(TABS_DIR, "DriveTab.vue"))
        self.assertIn("<DoctorPanel", drive)
        self.assertIn(":auto-run=\"active\"", drive)
        self.assertIn("TabConfigSection", drive)
        download = _read(os.path.join(TABS_DIR, "DownloadTab.vue"))
        self.assertIn("<OfflineTasksPanel", download)
        self.assertIn(":show-close=\"false\"", download)
        # 背压只读展示，不另加阈值配置字段。
        self.assertIn("backpressure", download)
        self.assertIn("上传背压", download)
        self.assertNotIn("backpressure_threshold", download)
        self.assertNotIn("backpressure_paused", download)

    def test_failure_tables_follow_records_in_four_tabs(self):
        for name in ("SearchTab", "SubscribeTab", "DownloadTab", "OrganizeTab"):
            source = _read(os.path.join(TABS_DIR, f"{name}.vue"))
            self.assertIn("<TabFailureTable", source, f"{name} 缺失败记录表")
            for prop in (
                "@retry=\"",
                "@retry-failed=\"",
                "@retry-selected=\"",
                "@mark-success=\"",
                "@delete=\"",
                "@delete-records=\"",
                "@selection-change=\"",
            ):
                self.assertIn(prop, source, f"{name} 批量操作未随记录走：{prop}")
        # STRM / 驱动页没有失败记录表（无对应 stage，见 stage 核对）。
        for name in ("StrmTab", "DriveTab"):
            source = _read(os.path.join(TABS_DIR, f"{name}.vue"))
            self.assertNotIn("TabFailureTable", source)

    def test_dashboard_shortcuts_for_seven_tabs(self):
        dashboard = _read(
            os.path.join(SRC, "components", "dashboard", "DashboardPage.vue")
        )
        for value in ("search", "subscribe", "download", "organize", "strm", "drive", "channels"):
            self.assertIn(f'value: "{value}"', dashboard)
        self.assertIn("csxMainTab", dashboard)
        self.assertIn("goTab", dashboard)

    def test_version_stays_3_7_4(self):
        version = _read(VERSION_PY)
        self.assertIn('"3.7.4"', version)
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
        self.assertEqual(data["tabTotal"], 223)
        self.assertEqual(data["tabUnique"], 223)
        self.assertEqual(data["configOnly"], sorted(CONFIG_ONLY_KEYS))
        # 设置弹窗 6 组计数未动（TASK_LAYOUT 是注册表，页签只是第二种呈现）。
        self.assertEqual(data["configCounts"], TASK_COUNTS)
        self.assertTrue(data["unionEqualsConfig"])
        home = data["home"]
        self.assertEqual(home["organize_max_files"], "organize")
        self.assertEqual(home["organize_schedule_cron"], "organize")
        self.assertEqual(home["mp_organize_after_share_save"], "organize")
        self.assertEqual(home["organize_after_upload"], "organize")
        self.assertEqual(home["strm_generate_enabled"], "strm")
        self.assertEqual(home["emby_proxy_enabled"], "strm")
        self.assertEqual(home["media_server_refresh_enabled"], "strm")
        self.assertEqual(home["platform_media_sync_enabled"], "strm")
        self.assertEqual(home["local_resource_path"], "strm")
        self.assertEqual(home["cloud_drive"], "drive")
        self.assertEqual(home["enabled"], "drive")
        self.assertEqual(home["search_concurrency"], "search")
        self.assertEqual(home["search_proxy"], "search")
        self.assertEqual(home["resource_type_order"], "search")
        self.assertEqual(home["auto_subscribe_enabled"], "subscribe")
        self.assertEqual(home["auto_subscribe_douban_enabled"], "subscribe")
        self.assertEqual(home["enable_cloud_upgrade"], "subscribe")
        self.assertEqual(home["funnel_enabled"], "subscribe")
        self.assertEqual(home["subscribe_filter_mode"], "subscribe")
        self.assertEqual(home["cross_transfer_aria2_enabled"], "download")
        self.assertEqual(home["media_exists_guard_enabled"], "download")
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
        self.assertIn("p115", data["driveSubtabs"])
        self.assertIn("pansou_key", data["searchKeys"])
        self.assertIn("pansou", data["searchSubtabs"])
        # 动态 schema 只换挂载点：静态计数不受影响。
        self.assertEqual(len(data["driveKeys"]), 9)
        self.assertEqual(len(data["searchKeys"]), 13)


@unittest.skipIf(shutil.which("node") is None, "node 不可用")
class TestFailureStageMapping(unittest.TestCase):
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

    def test_failure_tab_of_mapping(self):
        data = _run_node(
            "import {failureTabOf, filterFailuresByTab} from %r;\n"
            "const stages = ['searching', 'queued', 'transferring', 'verifying',"
            " 'postprocessing', 'done', '', 'transfer', 'finalize', 'bogus'];\n"
            "const records = stages.map((stage, i) => ({record_id: String(i), stage}));\n"
            "console.log(JSON.stringify({\n"
            "  mapped: Object.fromEntries(stages.map((s) => [s || '<empty>', failureTabOf({stage: s})])),\n"
            "  search: filterFailuresByTab(records, 'search').map((r) => r.record_id),\n"
            "  subscribe: filterFailuresByTab(records, 'subscribe').map((r) => r.record_id),\n"
            "  download: filterFailuresByTab(records, 'download').map((r) => r.record_id),\n"
            "  organize: filterFailuresByTab(records, 'organize').map((r) => r.record_id),\n"
            "  strm: filterFailuresByTab(records, 'strm').map((r) => r.record_id),\n"
            "}));\n" % HISTORY_STAGE_JS
        )
        self.assertEqual(
            data["mapped"],
            {
                "searching": "search",
                "queued": "subscribe",
                "transferring": "download",
                "verifying": "download",
                "postprocessing": "organize",
                "done": "subscribe",
                "<empty>": "subscribe",
                "transfer": "download",
                "finalize": "organize",
                "bogus": "subscribe",
            },
        )
        # 每条记录恰好进一页，不丢不重。
        grouped = data["search"] + data["subscribe"] + data["download"] + data["organize"] + data["strm"]
        self.assertEqual(len(grouped), 10)
        self.assertEqual(len(set(grouped)), 10)
        self.assertEqual(data["strm"], [])

    def test_mock_failures_use_backend_stages(self):
        main_js = _read(os.path.join(SRC, "main.js"))
        stages = re.findall(r'stage: "([a-z_]+)"', main_js)
        self.assertTrue(stages)
        for stage in stages:
            self.assertIn(
                stage,
                {"queued", "searching", "transferring", "verifying", "postprocessing", "done"},
                f"mock stage 非后端枚举值：{stage}",
            )


if __name__ == "__main__":
    unittest.main()
