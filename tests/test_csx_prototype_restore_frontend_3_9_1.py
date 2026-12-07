"""3.9.1 原型还原——前端回归（真实数据断言）。

3.8.6 的教训：对 mock 行数断言能过，线上却不一样。本文件只断言
真实数据，不用 mock 行数自证：
- 搜索顺序：前端 createResourceTypeItems 的输入是真实后端
  search/types.py 的 resource_type_catalog()（测试里用 importlib
  直载该文件，不走插件宿主）；输出必须是原型 12 行、顺序一致、
  标题取后端值，且与目标盘无关（115 / 夸克两种 cloudDrives 下
  结果相同）。
- 兜底表：SearchChannelsPage 的 FALLBACK_TYPES 与后端
  RESOURCE_TYPE_ORDER / RESOURCE_TYPE_DISPLAY 逐项一致。
- 搜索源数量：数 search/*/definition.py 的真实文件数（15），
  TG 后端名“频道监控”与前端显示“TG 频道”分开断言。
- 订阅同步 segbar 切片：node 跑真实 createTabSections，按
  Config.vue 里同一份 6 组标题切片，管理 6 组 22 键、榜单
  27 组 91 键，无重叠、并集 113 键。
- 常用设置：Config.vue 的 COMMON_FIELD_KEYS（19 项）在 6 个
  任务分组里逐项都有重复（删区不丢字段的验证前提）。
其余是各页模板标记断言（组名、键名、端点、文案取自原型/后端）。
"""

import importlib.util
import json
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(REPO_ROOT, "frontend", "cloudsubscribex", "src")
CONFIG_DIR = os.path.join(SRC, "components", "config")
TABS_DIR = os.path.join(SRC, "components", "tabs")
HELPERS_JS = os.path.join(SRC, "config", "fields", "helpers.js")
TAB_FIELDS_JS = os.path.join(SRC, "config", "tabFields.js")
FIELDS_JS = os.path.join(SRC, "config", "fields.js")
SEARCH_TYPES_PY = os.path.join(REPO_ROOT, "plugins.v3", "cloudsubscribex", "domain", "types.py")
SEARCH_DIR = os.path.join(REPO_ROOT, "plugins.v3", "cloudsubscribex", "search_core")
CHANNELS_PAGE = os.path.join(CONFIG_DIR, "SearchChannelsPage.vue")
TRANSFER_PAGE = os.path.join(CONFIG_DIR, "DownloadTransferPage.vue")
CONFIG_VUE = os.path.join(SRC, "components", "Config.vue")
WORKBENCH = os.path.join(SRC, "components", "PluginWorkbench.vue")
ORGANIZE_WORKBENCH = os.path.join(SRC, "components", "organize", "OrganizeWorkbench.vue")
DRIVE_TAB = os.path.join(TABS_DIR, "DriveTab.vue")
STRM_TAB = os.path.join(TABS_DIR, "StrmTab.vue")
DOCTOR_PANEL = os.path.join(SRC, "components", "dialogs", "DoctorPanel.vue")
CLEANUP_SECTION = os.path.join(CONFIG_DIR, "ShareCleanupSection.vue")

# 复刻原型搜索顺序（后端 search/types.py 的 RESOURCE_TYPE_ORDER，
# 测试里再与真实后端值逐项比对一次，不只信这份字面量）。
CONTRACT_ORDER = [
    "115", "123", "quark", "alipan", "baidu", "uc",
    "tianyi", "yun139", "guangya", "xunlei", "magnet", "ed2k",
]
CONTRACT_ENABLED = ["115", "123", "quark", "alipan", "baidu", "magnet"]


def _read(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def _load_search_types():
    """直载真实 search/types.py（纯标准库，无宿主依赖）。"""
    spec = importlib.util.spec_from_file_location("csx_search_types_391", SEARCH_TYPES_PY)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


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


class TestRealResourceTypeOrder(unittest.TestCase):
    """搜索顺序行来自真实后端目录，不是前端 mock。"""

    def test_backend_catalog_first_twelve_are_contract_order(self):
        types = _load_search_types()
        self.assertEqual(list(types.RESOURCE_TYPE_ORDER), CONTRACT_ORDER)
        self.assertEqual(list(types.DEFAULT_ENABLED_RESOURCE_TYPES), CONTRACT_ENABLED)
        catalog = types.resource_type_catalog()
        self.assertEqual([item["value"] for item in catalog[:12]], CONTRACT_ORDER)
        # 目录尾项（pikpak/torrent/cloud/share/other/unknown）不在 12 行里。
        self.assertEqual(
            [item["value"] for item in catalog[12:]],
            ["pikpak", "torrent", "cloud", "share", "other", "unknown"],
        )

    def test_create_resource_type_items_uses_real_catalog(self):
        types = _load_search_types()
        catalog = types.resource_type_catalog()
        script = (
            "import {createResourceTypeItems} from " + repr(HELPERS_JS) + ";\n"
            "const catalog = " + json.dumps(catalog, ensure_ascii=False) + ";\n"
            "const a = createResourceTypeItems({resourceTypes: catalog, cloudDrives: [{value: '115', resource_types: ['115', 'ed2k', 'magnet']}]});\n"
            "const b = createResourceTypeItems({resourceTypes: catalog, cloudDrives: [{value: 'quark', resource_types: ['quark', 'ed2k', 'magnet']}]});\n"
            "const empty = createResourceTypeItems({resourceTypes: []});\n"
            "console.log(JSON.stringify({a, b, empty}));\n"
        )
        data = _run_node(script)
        self.assertEqual([item["value"] for item in data["a"]], CONTRACT_ORDER)
        # 标题取后端 RESOURCE_TYPE_DISPLAY 的 name，不是前端手写。
        expected_titles = [types.RESOURCE_TYPE_DISPLAY[value]["name"] for value in CONTRACT_ORDER]
        self.assertEqual([item["title"] for item in data["a"]], expected_titles)
        # 与目标盘无关：115 与夸克两种驱动下结果相同（旧过滤会砍成 9 行）。
        self.assertEqual(data["a"], data["b"])
        # 后端没下发时返回空数组，SearchChannelsPage 用 FALLBACK_TYPES 兜底。
        self.assertEqual(data["empty"], [])

    def test_fallback_types_match_backend(self):
        types = _load_search_types()
        script = _read(CHANNELS_PAGE).split("<script", 1)[1]
        fallback = re.search(r"const FALLBACK_TYPES = \[(.*?)\n\]", script, flags=re.DOTALL)
        self.assertIsNotNone(fallback, "缺少 FALLBACK_TYPES")
        values = re.findall(r'value: "([^"]+)"', fallback.group(1))
        titles = re.findall(r'title: "([^"]+)"', fallback.group(1))
        self.assertEqual(values, CONTRACT_ORDER)
        self.assertEqual(
            titles, [types.RESOURCE_TYPE_DISPLAY[value]["name"] for value in CONTRACT_ORDER]
        )
        enabled = re.search(r"const FALLBACK_ENABLED = \[(.*?)\]", script, flags=re.DOTALL)
        self.assertIsNotNone(enabled, "缺少 FALLBACK_ENABLED")
        self.assertEqual(re.findall(r'"([^"]+)"', enabled.group(1)), CONTRACT_ENABLED)


class TestSearchSourceCount(unittest.TestCase):
    """搜索源真实数量：数注册表，不信 20:13 的 21 行。"""

    def test_fifteen_source_definitions(self):
        definitions = sorted(Path(SEARCH_DIR).glob("*/definition.py"))
        ids = sorted(path.parent.name for path in definitions)
        self.assertEqual(len(ids), 15, f"搜索源应为 15 个，实际：{ids}")
        self.assertEqual(
            ids,
            [
                "animegarden", "dian115", "hdhaven", "hdhive", "juying", "mikan",
                "online_docs", "pansou", "pianku", "pinglian", "piratebay",
                "seedhub", "tgchannels", "uindex", "woniu",
            ],
        )

    def test_tg_backend_name_vs_frontend_label(self):
        tg_definition = _read(os.path.join(SEARCH_DIR, "tgchannels", "definition.py"))
        # 后端值仍是“频道监控”，前端只改显示，不改后端值。
        self.assertIn('name = "频道监控"', tg_definition)
        channels = _read(CHANNELS_PAGE)
        self.assertIn('if (isTgSource(value)) return "TG 频道"', channels)
        self.assertIn("displaySourceTitle(source.value)", channels)


class TestSubscribeSyncSlices(unittest.TestCase):
    """订阅同步管理/榜单两页是订阅页签的分组切片（真实 tabFields 数据）。"""

    def test_manage_and_rank_slices_cover_subscribe_tab(self):
        script = (
            "import {createTabSections} from " + repr(TAB_FIELDS_JS) + ";\n"
            "const options = new Proxy({cloud_drive: ''}, { get: (t, k) => (k in t ? t[k] : []) });\n"
            "const sub = createTabSections(options, {}).find((s) => s.value === 'subscribe');\n"
            "const MANAGE = ['订阅接管', '接管设置', '订阅行为', '订阅范围', '选源与跳过', '提供方'];\n"
            "const manage = sub.groups.filter((g) => MANAGE.includes(g.title));\n"
            "const rank = sub.groups.filter((g) => !MANAGE.includes(g.title));\n"
            "const mk = manage.flatMap((g) => g.fields.map((f) => f.key));\n"
            "const rk = rank.flatMap((g) => g.fields.map((f) => f.key));\n"
            "console.log(JSON.stringify({groups: sub.groups.length, manageGroups: manage.map((g) => g.title), "
            "manageKeys: mk.length, rankGroups: rank.length, rankKeys: rk.length, "
            "overlap: mk.filter((k) => rk.includes(k)), union: new Set([...mk, ...rk]).size}));\n"
        )
        data = _run_node(script)
        # 3.9.7 P1-14：洗版 4 组移出订阅页签（33→30）；rank 键 91→80、
        # 并集 113→102（manage 22 键不变）。
        self.assertEqual(data["groups"], 30)
        self.assertEqual(
            data["manageGroups"],
            ["订阅接管", "接管设置", "订阅行为", "订阅范围", "选源与跳过", "提供方"],
        )
        self.assertEqual(data["manageKeys"], 22)
        self.assertEqual(data["rankGroups"], 24)
        self.assertEqual(data["rankKeys"], 80)
        self.assertEqual(data["overlap"], [])
        self.assertEqual(data["union"], 102)

    def test_config_mounts_slices_not_full_section(self):
        config = _read(CONFIG_VUE)
        # 切片逻辑在 tabFields.js 的 subscribeSyncSubSections 里
        #（Config.vue 里不得出现 "subscribe" 字面量，见
        # tests/test_config_settings_ui_1_10_5.py）。
        self.assertIn("subscribeSyncSubSections", config)
        self.assertIn("subscribeSubSection", config)
        self.assertNotIn('"subscribe"', config)
        self.assertIn("tabDownloadSection", config)
        self.assertIn('currentSection?.value === \'subscribe-sync\' && configSubView === \'transfer\'', config)


class TestCommonSettingsKept(unittest.TestCase):
    """常用设置保留：19 个字段在 6 个任务分组里都有重复。"""

    def test_all_common_keys_exist_in_task_sections(self):
        config = _read(CONFIG_VUE)
        match = re.search(
            r"const COMMON_FIELD_KEYS = Object\.freeze\(\[(.*?)\]\)",
            config,
            flags=re.DOTALL,
        )
        self.assertIsNotNone(match, "缺少 COMMON_FIELD_KEYS")
        keys = re.findall(r'"([^"]+)"', match.group(1))
        self.assertEqual(len(keys), 19, f"常用设置应为 19 项，实际：{keys}")
        script = (
            "import {createConfigSections} from " + repr(FIELDS_JS) + ";\n"
            "const options = new Proxy({cloud_drive: ''}, { get: (t, k) => (k in t ? t[k] : []) });\n"
            "const sections = createConfigSections(options, {});\n"
            "const all = new Set(sections.flatMap((s) => (s.groups || []).flatMap((g) => (g.fields || []).map((f) => f.key))));\n"
            "console.log(JSON.stringify({missing: " + json.dumps(keys) + ".filter((k) => !all.has(k))}));\n"
        )
        data = _run_node(script)
        self.assertEqual(data["missing"], [], "常用设置的字段必须在任务分组里有重复")


class TestOrganizeWorkbenchGroup(unittest.TestCase):
    """整理页“待整理与未识别目录”组。"""

    def test_pending_dirs_group(self):
        source = _read(ORGANIZE_WORKBENCH)
        self.assertIn("待整理与未识别目录", source)
        self.assertIn("organize_quarantine_dir", source)
        self.assertIn("auto_execute: true", source)
        self.assertIn("/organize/scan", source)
        self.assertIn("未识别文件会先移动到未识别目录，不会直接删除。", source)
        self.assertIn("待整理目录与媒体库目录不要重叠，重叠会造成重复扫描。", source)
        self.assertIn("＋ 添加待整理路径", source)

    def test_workbench_dedups_legacy_organize_tab(self):
        workbench = _read(WORKBENCH)
        self.assertIn("organizeTabSection", workbench)
        self.assertIn("ORGANIZE_WORKBENCH_FIELD_KEYS", workbench)
        self.assertIn('"定时整理"', workbench)
        self.assertIn("organize_include_subtitles", workbench)
        self.assertIn("organize_staging_path", workbench)
        self.assertIn("organize_staging_cleanup", workbench)


class TestDriveAndStrmGroups(unittest.TestCase):
    """驱动测试组与分享清理组。"""

    def test_drive_test_group_reuses_doctor_panel(self):
        drive = _read(DRIVE_TAB)
        self.assertIn("驱动测试", drive)
        self.assertIn("测试驱动", drive)
        self.assertIn("模拟一次连通性与读写测试", drive)
        self.assertIn("runAndExpand", drive)
        doctor = _read(DOCTOR_PANEL)
        self.assertIn("defineExpose({run, runAndExpand})", doctor)
        self.assertIn("collapsed.value = false", doctor)

    def test_share_cleanup_section_mounted_both_faces(self):
        section = _read(CLEANUP_SECTION)
        for key in (
            "share_strm_cleanup_enabled",
            "share_strm_cleanup_cron",
            "share_strm_cleanup_paths",
            "share_strm_cleanup_delete_mode",
            "share_strm_cleanup_delete_nfo",
            "share_strm_cleanup_delete_empty_dirs",
            "share_strm_cleanup_delete_organize_records",
            "share_strm_cleanup_register_missing_media",
        ):
            self.assertIn(key, section, f"清理设置缺少 {key}")
        self.assertIn("分享 STRM 失效清理", section)
        self.assertIn("清理设置", section)
        # 组里的立即扫描/立即执行清理只发事件，由挂载方调它自己挂的
        # ShareStrmCleaner（slot 里）；清理卡片只挂一份。
        self.assertIn("emit('scan-cleanup')", section)
        self.assertIn("emit('execute-cleanup')", section)
        self.assertIn("<slot />", section)
        self.assertIn("useCsxHostTheme(shareCleanupScopeRef)", section)
        self.assertIn("<ShareStrmCleaner", _read(STRM_TAB))
        self.assertIn("<ShareStrmCleaner", _read(CONFIG_VUE))
        self.assertIn("<ShareCleanupSection", _read(STRM_TAB))
        self.assertIn("<ShareCleanupSection", _read(CONFIG_VUE))
        self.assertIn("currentSection?.value === 'strm-gen'", _read(CONFIG_VUE))


class TestNoAdvancedPrefixLeft(unittest.TestCase):
    """3.9.1：组名里不再有“高级 · ”前缀，也不默认折叠。"""

    def test_no_advanced_prefix_in_tab_or_task_sections(self):
        script = (
            "import {createTabSections} from " + repr(TAB_FIELDS_JS) + ";\n"
            "import {createConfigSections} from " + repr(FIELDS_JS) + ";\n"
            "const options = new Proxy({cloud_drive: ''}, { get: (t, k) => (k in t ? t[k] : []) });\n"
            "const all = [...createTabSections(options, {}), ...createConfigSections(options, {})];\n"
            "const prefixed = all.flatMap((s) => (s.groups || []).filter((g) => (g.title || '').startsWith('高级 · ')).map((g) => g.title));\n"
            "const collapsed = all.flatMap((s) => (s.groups || []).filter((g) => g.defaultCollapsed).map((g) => g.title));\n"
            "console.log(JSON.stringify({prefixed, collapsed}));\n"
        )
        data = _run_node(script)
        self.assertEqual(data["prefixed"], [])
        # 3.9.7 P1-11 例外：唯一一处默认折叠是数据增强页“请求超时（高级）”
        #（5 个细分超时键收进本组高级折叠）；系统“高级配置”是原型原名
        #（高级配置页），不是 3.7.7 的“高级 · 原标题”改名机制。
        self.assertEqual(data["collapsed"], ["请求超时（高级）"])


if __name__ == "__main__":
    unittest.main()
