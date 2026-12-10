"""v1.29.5：设置页按任务重排（6 组 + 常用设置 20 项 + 搜索框 + 字段级高级折叠）。

分组表：~/workspace/figma-settings-redesign/GROUPING.md（227 项零丢失零新增）。
3.8.0：设置页按 115STRM 风格重排为 6 组（基础设置 / 订阅同步 /
网盘管理 / STRM生成 / 其他功能 / 系统配置）；漏斗 11 键删、驱动
静态兜底 30 项入、定时 cron 改间隔键，总数 232→251。
静态接线测试 + node 真实组装/搜索测试；不拼 UI 行为，行为由 vite 构建 +
全量套件保证。
"""

import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIELDS_JS = os.path.join(
    REPO_ROOT, "frontend", "cloudsubscribex", "src", "config", "fields.js"
)
SEARCH_JS = os.path.join(
    REPO_ROOT, "frontend", "cloudsubscribex", "src", "config", "search.js"
)
CONFIG_VUE = os.path.join(
    REPO_ROOT, "frontend", "cloudsubscribex", "src", "components", "Config.vue"
)
SIDEBAR_VUE = os.path.join(
    REPO_ROOT,
    "frontend",
    "cloudsubscribex",
    "src",
    "components",
    "config",
    "ConfigSidebar.vue",
)
SECTION_VUE = os.path.join(
    REPO_ROOT,
    "frontend",
    "cloudsubscribex",
    "src",
    "components",
    "config",
    "ConfigSection.vue",
)

TASK_COUNTS = {
    # 3.8.0：漏斗 11 键删、驱动静态兜底 30 项入、定时 cron 改间隔键净 0，
    # 总数 232→251。订阅同步含搜索（12）+ 榜单源 + 转存控制等。
    # 3.9.7 P1：总数 253→262（去重 253→258；跨组复用 4 键不变）——
    # 基础 7→10（+账号凭证 2、+直链与 STRM 2、+媒体扩展名 2、
    # −提供方 3）；订阅同步 149→139（−洗版 11、−媒体扩展名 2、
    # +提供方 3）；网盘管理 47→39（−请求超时 9、+驱动测试 1）；
    # 其他 15→26（+洗版 11）；系统 9→22（+存储模块 1、+请求超时 9、
    # +日志级别 1、+体检 1、+诊断导出 1）。
    # Gopeed 第 1 步（2026-12-08）：订阅同步 139→140（+gopeed_enabled 开关）。
    "basic": 10,
    "subscribe-sync": 146,
    "drive-mgmt": 39,
    "strm-gen": 59,  # dev.19：+13（目录对 3 + 清理 10）
    "other": 26,
    "system": 22,
}

TASK_TITLES = {
    "basic": "基础设置",
    "subscribe-sync": "订阅同步",
    "drive-mgmt": "网盘管理",
    "strm-gen": "STRM生成",
    "other": "其他功能",
    "system": "系统配置",
}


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


def _sections_script(extra):
    return (
        "import {createConfigSections} from %r;\n"
        "import {filterConfigSections, buildSearchResultSection,"
        " matchesConfigSearch} from %r;\n"
        "const options = new Proxy({cloud_drive: \"\"}, "
        "{ get: (t, k) => (k in t ? t[k] : []) });\n"
        "const sections = createConfigSections(options, {});\n"
        + extra
    ) % (FIELDS_JS, SEARCH_JS)


class TestTaskGroupLayout(unittest.TestCase):
    def test_six_task_groups_with_exact_values_and_titles(self):
        source = _read(FIELDS_JS)
        layout = re.search(
            r"const TASK_LAYOUT = \[(.*?)\n\];", source, re.S
        )
        self.assertIsNotNone(layout, "缺少 TASK_LAYOUT")
        body = layout.group(1)
        self.assertEqual(len(re.findall(r'value: "', body)), 6)
        for value, title in TASK_TITLES.items():
            self.assertIn(f'value: "{value}"', body)
            self.assertIn(f'title: "{title}"', body)

    def test_split_sources_list_keys_without_duplicates(self):
        # 跨组拆分的源（basic / notify）按 key 挑字段：同一源内各任务组
        # 的 key 列表无重叠、无重复，合起来等于该源的全部静态 key。
        # 3.8.0：key 列表可以是字面量，也可以是 fields.js 里定义的
        # 常量（BASIC_SETUP_KEYS 等），后者按常量定义展开再计。
        source = _read(FIELDS_JS)
        constants = {}
        for name, body in re.findall(
            r"const ([A-Z_]+) = \[(.*?)\];", source, re.S
        ):
            constants[name] = re.findall(r'"([a-z_0-9]+)"', body)
        basic_keys = []
        notify_keys = []
        for match in re.finditer(
            r'\{\s*from: "(basic|notify)",\s*keys: (\[(.*?)\]|([A-Z_]+))[,}]',
            source,
            re.S,
        ):
            if match.group(3) is not None:
                keys = re.findall(r'"([a-z_0-9]+)"', match.group(3))
            else:
                keys = constants.get(match.group(4), [])
            if match.group(1) == "basic":
                basic_keys.extend(keys)
            else:
                notify_keys.extend(keys)
        self.assertEqual(len(basic_keys), len(set(basic_keys)))
        self.assertEqual(len(notify_keys), len(set(notify_keys)))
        # 3.9.7 P1-13：BASIC_SETUP_KEYS 7→4，但提供方 3 键另立
        # SUBSCRIBE_PROVIDER_KEYS（订阅同步“提供方”组），basic 源键表
        # 总数仍是 21；三键在 basic 源内只出现一次，无重复。
        self.assertEqual(len(basic_keys), 21)
        # 阶段 E：notify 组 21→18（3 个无后端消费的模板字段已删）。
        self.assertEqual(len(notify_keys), 18)

    def test_no_section_level_advanced_flag(self):
        # v1.29.5：折叠是字段级，不再有 section 级 advanced 标记。
        source = _read(FIELDS_JS)
        self.assertNotIn("advanced: ADVANCED", source)
        self.assertIn("ADVANCED_FIELD_ORIGINS", source)
        self.assertIn("advanced: true", source)


class TestCommon20(unittest.TestCase):
    # #46：常用 20→19（每日上传上限随 transfer.js 去重改到网盘驱动页动态
    # schema，不再进常用）；类名 TestCommon20 是历史名，留着不改名。
    # 3.8.0：漏斗两键改回整理开关（定时整理启用 + 执行间隔）。
    def test_common_has_20_keys_in_grouping_order(self):
        config = _read(CONFIG_VUE)
        keys_block = re.search(
            r"const COMMON_FIELD_KEYS = Object\.freeze\(\[(.*?)\]\)",
            config,
            re.S,
        )
        self.assertIsNotNone(keys_block, "缺少 COMMON_FIELD_KEYS")
        found = re.findall(r'"([a-z_]+)"', keys_block.group(1))
        self.assertEqual(
            found,
            [
                "enabled",
                "cloud_drive",
                "cron",
                "platform_download_policy",
                "cross_transfer_enabled",
                "organize_schedule_enabled",
                "organize_schedule_interval_hours",
                "enable_cloud_upgrade",
                "tg_monitor_enabled",
                "strm_generate_enabled",
                "notify",
                "auto_subscribe_enabled",
                "media_server_refresh_enabled",
                "emby_proxy_enabled",
                "search_concurrency",
                "transfer_risk_cooldown",
                "upgrade_episode_limit",
                "checkin_auto_retry",
                "batch_size",
            ],
        )

    def test_common_groups_cover_all_20_keys(self):
        config = _read(CONFIG_VUE)
        picks = re.findall(r"pick\(\[(.*?)\]\)", config, re.S)
        covered = []
        for block in picks:
            covered.extend(re.findall(r'"([a-z_]+)"', block))
        self.assertEqual(len(covered), 19)
        self.assertEqual(len(set(covered)), 19)


class TestSearchBox(unittest.TestCase):
    def test_search_input_and_results_wiring(self):
        config = _read(CONFIG_VUE)
        sidebar = _read(SIDEBAR_VUE)
        # 3.7.5：搜索框按 115STRM 截图移到侧栏顶部，与 Config.vue 共用
        # 同一个 searchQuery；主区只留搜索结果，不再另设输入框。
        # 3.9.8：全区搜索改侧栏下拉（searchResults computed，最多 9 条，
        # 点按定位）；isSearching / searchResultSection /
        # buildSearchResultSection 调用已删（search.js 导出仍在，见
        # test_search_helper_exports）。
        self.assertIn(':search-query="searchQuery"', config)
        self.assertIn('@update:search-query="searchQuery = $event"', config)
        self.assertIn('placeholder="搜索功能、路径或配置 (⌘K)"', sidebar)
        self.assertIn("const searchQuery = ref(\"\")", config)
        self.assertNotIn("const isSearching = computed(", config)
        self.assertNotIn("const searchResultSection = computed(", config)
        self.assertNotIn("buildSearchResultSection(baseSections.value, searchQuery.value)", config)
        self.assertIn("const searchResults = computed(", config)
        self.assertIn(".slice(0, 9)", config)
        self.assertNotIn('class="config-search-bar"', config)
        self.assertIn('class="search-results"', sidebar)
        self.assertIn("没有找到相关设置", sidebar)

    def test_search_helper_exports(self):
        source = _read(SEARCH_JS)
        for name in (
            "matchesConfigSearch",
            "filterConfigSections",
            "buildSearchResultSection",
        ):
            self.assertIn(f"export function {name}", source)
        self.assertIn('value === "common"', source)


class TestFieldLevelFolding(unittest.TestCase):
    """3.7.7：全局“显示高级设置”开关已删——高级字段不再经字段级隐藏，
    而是随所在组收进“高级 · 原标题”默认折叠组（fields.js 的
    markAdvancedGroups），折叠状态由 ConfigSection 按组记忆。"""

    def test_no_global_advanced_toggle(self):
        config = _read(CONFIG_VUE)
        sidebar = _read(SIDEBAR_VUE)
        self.assertNotIn("function filterAdvancedFields(section)", config)
        self.assertNotIn("filterAdvancedFields", config)
        self.assertNotIn("showAdvanced", config)
        self.assertNotIn("csx-config-show-advanced", config)
        self.assertNotIn('label="显示高级设置"', sidebar)
        self.assertNotIn("update:showAdvanced", sidebar)
        self.assertNotIn("sidebar-advanced-toggle", sidebar)

    def test_advanced_groups_built_in_fields_js(self):
        # 3.9.1：markAdvancedGroups 已删除——组不再改名“高级 · 原标题”、
        # 不再默认折叠（复刻原型里这些组都是展开的原名）。锁死删除，
        # 防止有人把改名加折叠机制悄悄加回来。
        # 3.9.7 P1-11 例外：唯一一处 defaultCollapsed: true 是数据增强页
        # “请求超时（高级）”折叠组（5 个细分超时键收进本组高级折叠，
        # 原型 4 项之外的细分项），不是 3.7.7 的改名加折叠机制。
        source = _read(FIELDS_JS)
        self.assertNotIn("function markAdvancedGroups(groups)", source)
        self.assertNotIn("高级 · ${group.title}", source)
        self.assertEqual(source.count("defaultCollapsed: true"), 1)
        self.assertIn('groupTitle: "请求超时（高级）"', source)


class TestNavGroups(unittest.TestCase):
    def test_nav_is_common_plus_six_task_groups(self):
        config = _read(CONFIG_VUE)
        nav = re.search(
            r"const navGroups = computed\(\(\) => \{(.*?)\n\}\);", config, re.S
        )
        self.assertIsNotNone(nav)
        body = nav.group(1)
        # 3.9.8（移植规格 §2.3 C-2）：常用设置已从导航移除，只剩 6 组。
        for name in ("基础设置", "订阅同步", "网盘管理", "STRM生成", "其他功能", "系统配置"):
            self.assertIn(f'name: "{name}"', body)
        self.assertNotIn('name: "常用设置"', body)
        for old in ("核心配置", "渠道配置", "播放与媒体", "服务通知"):
            self.assertNotIn(f'name: "{old}"', body)
        self.assertEqual(len(re.findall(r"name: ", body)), 6)


class TestOptionScopes(unittest.TestCase):
    def test_option_scopes_follow_new_tabs(self):
        config = _read(CONFIG_VUE)
        mapping = re.search(
            r"const optionScopeByTab = Object\.freeze\(\{(.*?)\}\)", config, re.S
        )
        self.assertIsNotNone(mapping)
        body = mapping.group(1)
        for tab in ("common", "basic", "subscribe-sync", "drive-mgmt", "strm-gen", "other", "system"):
            # 含连字符的键在 Config.vue 里是引用的（"subscribe-sync":）。
            self.assertTrue(f"{tab}:" in body or f'"{tab}":' in body, tab)
        self.assertIn('other: ["notify", "checkin"]', body)
        # 3.9.7 P1-10/P1-13：基础设置与系统配置也挂了 115 驱动字段
        #（账号凭证复制、驱动测试按钮），再加 "drive" scope。
        self.assertIn('basic: ["base", "drive"]', body)
        self.assertIn('system: ["notify", "drive"]', body)
        self.assertIn("function optionScopesForTab(", config)
        self.assertNotIn("function optionScopeForTab(", config)


class TestSectionValueFollowUp(unittest.TestCase):
    def test_source_names_read_channels(self):
        config = _read(CONFIG_VUE)
        # 3.8.0：搜索渠道与榜单源 subtabs 都随 search/subsources 并入“订阅同步”。
        self.assertIn('s.value === "subscribe-sync"', config)
        self.assertNotIn('s.value === "channels"', config)
        self.assertNotIn('s.value === "tracking"', config)

    def test_config_section_search_check_follows_channels(self):
        section = _read(SECTION_VUE)
        self.assertIn('props.section?.value === "subscribe-sync"', section)
        self.assertNotIn('props.section?.value === "search"', section)


@unittest.skipIf(shutil.which("node") is None, "node 不可用")
class TestAssemblyRuntime(unittest.TestCase):
    def test_counts_and_uniqueness(self):
        data = _run_node(
            _sections_script(
                "const allKeys = sections.flatMap((s) => (s.groups || [])"
                ".flatMap((g) => (g.fields || []).map((f) => f.key))).filter(Boolean);\n"
                "const groupTitles = Object.fromEntries(sections.map((s) => [s.value, "
                "(s.groups || []).map((g) => g.title)]));\n"
                "const advanced = sections.flatMap((s) => (s.groups || [])"
                ".flatMap((g) => (g.fields || []).filter((f) => f.advanced).map((f) => f.key)));\n"
                "console.log(JSON.stringify({\n"
                "  counts: Object.fromEntries(sections.map((s) => [s.value, "
                "(s.groups || []).flatMap((g) => g.fields || []).length])),\n"
                "  totalKeys: allKeys.length,\n"
                "  uniqueKeys: new Set(allKeys).size,\n"
                "  groupTitles,\n"
                "  advancedCount: advanced.length,\n"
                "}));\n"
            )
        )
        self.assertEqual(data["counts"], TASK_COUNTS)
        # Gopeed 第 1 步（2026-12-08）：+gopeed_enabled，总数 262→263，去重 258→259。
        # dev.19：+13（目录对 3 + 清理 10），总数 265→278，去重 261→274。
        self.assertEqual(data["totalKeys"], 302)
        self.assertEqual(data["uniqueKeys"], 298)
        # 3.8.0：advanced 36→66——驱动静态兜底 30 项（drive 来源）与
        # 整理/签到/STRM/洗版组随重排进新分组，advanced 口径不变。
        # 3.9.7 P1：67→71——账号凭证 2 键与直链与 STRM 2 键跨组复用
        #（基础页 + 驱动/STRM 页各出现一次），advanced 各多计一次。
        # dev.19：+13——strm 来源本就在 ADVANCED_FIELD_ORIGINS 里，
        # 13 个新 STRM 键全打 advanced，71→84。
        self.assertEqual(data["advancedCount"], 104)
        # 同一任务组内子分组标题不重复（ConfigSection 用标题做 v-for key 与折叠键）。
        for value, titles in data["groupTitles"].items():
            self.assertEqual(len(titles), len(set(titles)), f"{value} 有重复子分组标题")
        self.assertEqual(
            data["groupTitles"]["subscribe-sync"].count("运行设置"), 1
        )

    def test_spot_check_field_homes(self):
        data = _run_node(
            _sections_script(
                "const home = {};\n"
                "for (const s of sections) for (const g of s.groups || []) "
                "for (const f of g.fields || []) home[f.key] = s.value;\n"
                "console.log(JSON.stringify({home}));\n"
            )
        )
        home = data["home"]
        # 分歧已定项与跨组移动项的归属（3.8.0 六组新归属）。
        self.assertEqual(home["platform_download_policy"], "subscribe-sync")
        self.assertEqual(home["cloud_drive"], "drive-mgmt")
        self.assertEqual(home["media_servers"], "strm-gen")
        self.assertEqual(home["media_server_refresh_enabled"], "strm-gen")
        self.assertEqual(home["emby_mediainfo_enabled"], "strm-gen")
        self.assertEqual(home["media_server_path_mappings"], "strm-gen")
        self.assertEqual(home["checkin_auto_retry"], "other")
        self.assertEqual(home["checkin_timeline"], "other")
        self.assertEqual(home["tg_monitor_enabled"], "other")
        self.assertEqual(home["search_concurrency"], "subscribe-sync")
        self.assertEqual(home["enabled"], "basic")
        self.assertEqual(home["cron"], "subscribe-sync")
        # 3.9.7 P1-14：洗版移回其他功能。
        self.assertEqual(home["enable_cloud_upgrade"], "other")
        # 3.9.7 P1-13：提供方 3 键从基础页搬到订阅同步“提供方”组。
        self.assertEqual(home["mp_base_url"], "subscribe-sync")
        self.assertEqual(home["period_episode_rules"], "subscribe-sync")
        self.assertEqual(home["media_server_ignore_paths"], "subscribe-sync")
        # 3.9.7 P1-11：系统配置新增键的归属。
        self.assertEqual(home["storage_module"], "system")
        self.assertEqual(home["log_level"], "system")
        self.assertEqual(home["timeout_enabled"], "system")
        self.assertEqual(home["doctor_run"], "system")
        self.assertEqual(home["diagnostic_export"], "system")
        # 3.9.7 P1-15：驱动测试按钮归网盘管理。
        self.assertEqual(home["drive_test"], "drive-mgmt")
        self.assertEqual(home["auto_subscribe_douban_enabled"], "subscribe-sync")
        self.assertEqual(home["strm_generate_enabled"], "strm-gen")
        # 3.8.0 新入项：驱动静态兜底与间隔键。
        self.assertEqual(home["upload_engine"], "drive-mgmt")
        self.assertEqual(home["cookies"], "drive-mgmt")
        self.assertEqual(home["organize_schedule_interval_hours"], "drive-mgmt")
        self.assertNotIn("organize_schedule_cron", home)
        self.assertNotIn("funnel_enabled", home)


@unittest.skipIf(shutil.which("node") is None, "node 不可用")
class TestSearchRuntime(unittest.TestCase):
    def test_label_key_hint_hits(self):
        data = _run_node(
            _sections_script(
                "const keys = (q) => filterConfigSections(sections, q)"
                ".flatMap((s) => s.groups.flatMap((g) => g.fields.map((f) => f.key)));\n"
                "console.log(JSON.stringify({\n"
                "  labelHit: keys(\"洗版\"),\n"
                "  keyHit: keys(\"cron\"),\n"
                "  keyHitUpper: keys(\"CRON\"),\n"
                "  hintOnlyHit: keys(\"24 小时\"),\n"
                "  noHit: filterConfigSections(sections, \"不存在的设置xyz\"),\n"
                "  blankHit: filterConfigSections(sections, \"   \"),\n"
                "}));\n"
            )
        )
        # label 命中：洗版相关字段 8 项（3.8.0：漏斗 phase3 键已删，
        # 命中由 9 回落至 8）。
        self.assertEqual(len(data["labelHit"]), 8)
        self.assertIn("enable_cloud_upgrade", data["labelHit"])
        self.assertIn("notify_template_upgrade", data["labelHit"])
        self.assertNotIn("funnel_phase3_enabled", data["labelHit"])
        # key 命中（大小写不敏感；3.8.0：organize_schedule_cron 已删，
        # 改由 organize_schedule_interval_hours 接替）。
        self.assertEqual(
            sorted(data["keyHit"]),
            [
                "auto_subscribe_cron",
                "checkin_cron",
                "cron",
                "strm2_full_cron",
                "strm2_increment_cron",
            ],
        )
        self.assertEqual(data["keyHitUpper"], data["keyHit"])
        # hint 命中：cross_transfer_rapid_miss_action 与新增的
        # organize_schedule_interval_hours 的 hint 都含“24 小时”。
        self.assertEqual(
            data["hintOnlyHit"],
            ["cross_transfer_rapid_miss_action", "organize_schedule_interval_hours"],
        )
        self.assertEqual(data["noHit"], [])
        self.assertEqual(data["blankHit"], [])

    def test_common_not_double_counted_and_result_section(self):
        data = _run_node(
            _sections_script(
                "const found = buildSearchResultSection(sections, \"启用插件\");\n"
                "const strm = buildSearchResultSection(sections, \"strm\");\n"
                "console.log(JSON.stringify({\n"
                "  pluginKeys: found ? found.groups.flatMap((g) => g.fields.map((f) => f.key)) : [],\n"
                "  strmValue: strm ? strm.value : null,\n"
                "  strmMatchCount: strm ? strm.matchCount : 0,\n"
                "  strmMatchGroupCount: strm ? strm.matchGroupCount : 0,\n"
                "  strmGroupTitles: strm ? strm.groups.map((g) => g.title) : [],\n"
                "  noneResult: buildSearchResultSection(sections, \"不存在的设置xyz\"),\n"
                "}));\n"
            )
        )
        # “启用插件”只在任务组“基础设置”出现一次，不因常用设置复用而翻倍。
        self.assertEqual(data["pluginKeys"], ["enabled"])
        self.assertEqual(data["strmValue"], "search-results")
        # 3.8.0：漏斗 phase2 键已删，strm 命中由 13 回落至 12；
        # 3.9.7 P1-13：基础页新增“直链与 STRM”组（strm_base_url /
        # strm_url_template 各多计一次）+ 提供方键 media_server_ignore_paths
        # 随搬家改在订阅同步“提供方”组命中，命中 12→14；分组仍按
        # section 计（基础设置 / 订阅同步 / 网盘管理 / STRM生成 = 4 个）。
        # dev.19：新增 13 个 strm_* 键，命中 14→27。
        self.assertEqual(data["strmMatchCount"], 48)
        self.assertEqual(data["strmMatchGroupCount"], 4)
        for title in data["strmGroupTitles"]:
            self.assertIn(" · ", title)
            self.assertTrue(
                title.startswith("STRM生成 · ")
                or title.startswith("网盘管理 · ")
                or title.startswith("基础设置 · ")
                or title.startswith("订阅同步 · "),
                title,
            )
        self.assertIsNone(data["noneResult"])


if __name__ == "__main__":
    unittest.main()
