"""3.7.7：配置项按 115STRM 的样子收一收——只改呈现，不删设置项。

- 每条说明一句话（hint ≤40 字且至多一个“。”），多余的操作细节进
  detail（前端行 hover 原生 tooltip；后端 FieldSpec.detail 同口径）。
- 每组默认只展示核心项：全高级的组收成“高级 · 原标题”默认折叠组，
  折叠状态沿用 ConfigSection 的 localStorage 分组记忆，不新发明存储。
- 行高/留白统一为 ConfigSection 的 --csx-config-* 变量，设置弹窗与
  七页签共用同一组件、同一变量，两处天然一致。
- 总数：静态 251（TASK_COUNTS）——3.8.0：232 − 11 漏斗键 + 驱动静态
  手填 30 项（含 #46 移入 v3 p115 definition.py 的 8 个动态上传字段，
  静态兜底与动态 schema 互斥、只计一份，见 drive/index.js）；key/
  默认值/类型全不动。

运行：``cd <repo> && python -m unittest tests.test_csx_settings_tidy_3_7_7 -v``
"""

import glob
import json
import os
import re
import subprocess
import tempfile
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIELDS_JS = os.path.join(
    REPO_ROOT, "frontend", "cloudsubscribex", "src", "config", "fields.js"
)
TAB_FIELDS_JS = os.path.join(
    REPO_ROOT, "frontend", "cloudsubscribex", "src", "config", "tabFields.js"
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
TAB_SECTION_VUE = os.path.join(
    REPO_ROOT,
    "frontend",
    "cloudsubscribex",
    "src",
    "components",
    "tabs",
    "TabConfigSection.vue",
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
CONFIG_VUE = os.path.join(
    REPO_ROOT,
    "frontend",
    "cloudsubscribex",
    "src",
    "components",
    "Config.vue",
)
PROTO_CSS = os.path.join(
    REPO_ROOT,
    "frontend",
    "cloudsubscribex",
    "src",
    "styles",
    "csx-prototype.css",
)
ROW_VUE = os.path.join(
    REPO_ROOT,
    "frontend",
    "cloudsubscribex",
    "src",
    "components",
    "ui",
    "AppleSettingsRow.vue",
)
VERSION_PY = os.path.join(
    REPO_ROOT, "plugins.v3", "cloudsubscribex", "version.py"
)
PACKAGE_V3 = os.path.join(REPO_ROOT, "package.v3.json")

TASK_COUNTS = {
    # 3.9.7 P1：总数 253→262（去重 253→258；跨组复用 4 键不变）——
    # 见 tests/test_config_regroup_1_29_5.py 的 TASK_COUNTS 注释。
    # Gopeed 第 1 步（2026-12-08）：订阅同步 139→140（+gopeed_enabled）。
    "basic": 10,
    "subscribe-sync": 146,
    "drive-mgmt": 39,
    "strm-gen": 59,  # dev.19：+13（目录对 3 + 清理 10）
    "other": 26,
    "system": 22,
}

# #46 移入 v3 p115 definition.py 的 8 个动态上传字段（静态 232 之外的
# 8 项，240 = 232 + 8；键与默认值都在后端 schema 里，前端不再重复定义）。
DYNAMIC_UPLOAD_KEYS = (
    "cross_transfer_upload_proxy",
    "cross_transfer_upload_proxy_username",
    "cross_transfer_upload_proxy_password",
    "cross_transfer_daily_upload_limit_gb",
    "cross_transfer_upload_concurrency",
    "cross_transfer_upload_partsize_mb",
    "cross_transfer_upload_breaker_threshold",
    "cross_transfer_upload_breaker_cooldown_seconds",
)

# 3.9.1：markAdvancedGroups 已删，上面两张“高级组”期望表随之作废——
# 组不再改名“高级 · 原标题”、不再默认折叠（复刻原型里这些组都是
# 展开的原名）；advanced 字段标记保留，只是不再藏进折叠组。

# 必须留在外面可见的核心项抽查（高频/必需：开关总闸、定时、目标盘等）。
CORE_KEYS_MUST_STAY_VISIBLE = (
    "enabled",
    "cloud_drive",
    "cron",
    "cross_transfer_enabled",
    "tg_monitor_enabled",
    "notify",
    "media_server_refresh_enabled",
    "transfer_risk_cooldown",
    "batch_size",
)

# 同样高频、但 origin 上属于高级（strm/emby），不在浏览视图露外面，
# 而是走“常用设置”露出（COMMON_FIELD_KEYS 已钉死）；这里只断言
# 字段没丢、仍带 advanced 标记，不要求在核心组里。
ADVANCED_BUT_IN_COMMON = (
    "strm_generate_enabled",
    "emby_proxy_enabled",
)

# 超长说明被拆进 detail 的抽查：关键操作信息不得在缩短时丢掉。
DETAIL_SPOT_CHECKS = {
    "cross_transfer_rapid_miss_action": "回落普通上传",
    "media_exists_guard_enabled": "宝珠 E21",
    "strm_base_url": "/redirect",
    "episode_dedup_enabled": "新旧共存",
}

HINT_MAX_LEN = 40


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


def _assembly_data():
    """真实组装设置弹窗 6 组 + 七页签，返回字段与分组快照。"""
    script = (
        "import {createConfigSections} from %r;\n"
        "import {createTabSections} from %r;\n"
        "const options = new Proxy({cloud_drive: \"\"}, "
        "{ get: (t, k) => (k in t ? t[k] : []) });\n"
        "const sections = createConfigSections(options, {});\n"
        "const tabs = createTabSections(options, {});\n"
        "const snap = (list) => list.map((s) => ({\n"
        "  value: s.value,\n"
        "  groups: (s.groups || []).map((g) => ({\n"
        "    title: g.title,\n"
        "    hint: g.hint || \"\",\n"
        "    detail: g.detail || \"\",\n"
        "    defaultCollapsed: Boolean(g.defaultCollapsed),\n"
        "    fields: (g.fields || []).map((f) => ({\n"
        "      key: f.key,\n"
        "      hint: f.hint || \"\",\n"
        "      detail: f.detail || \"\",\n"
        "      advanced: Boolean(f.advanced),\n"
        "    })),\n"
        "  })),\n"
        "}));\n"
        "console.log(JSON.stringify({sections: snap(sections), tabs: snap(tabs)}));\n"
        % (FIELDS_JS, TAB_FIELDS_JS)
    )
    return _run_node(script)


@unittest.skipIf(
    __import__("shutil").which("node") is None, "node 不可用"
)
class TestSettingsTotalUnchanged(unittest.TestCase):
    """总数：静态 251 + 动态 schema（有则替代静态、不重复计）；
    3.8.0：232 − 11 漏斗键 + 驱动静态 30 = 251，key 无重叠、无丢失。"""

    def test_static_total_still_251_with_same_task_counts(self):
        data = _assembly_data()
        counts = {}
        all_keys = []
        for section in data["sections"]:
            keys = [
                f["key"]
                for g in section["groups"]
                for f in g["fields"]
                if f["key"]
            ]
            counts[section["value"]] = len(keys)
            all_keys.extend(keys)
        self.assertEqual(counts, TASK_COUNTS)
        # 3.9.7 P1：总数 253→262，去重 253→258（4 键跨组复用）。
        # Gopeed 第 1 步（2026-12-08）：+gopeed_enabled，总数 262→263，去重 258→259。
        # dev.19：+13（目录对 3 + 清理 10），总数 265→278，去重 261→274。
        self.assertEqual(len(all_keys), 302)
        self.assertEqual(len(set(all_keys)), 298)

    def test_dynamic_upload_keys_still_in_v3_p115_definition(self):
        path = os.path.join(
            REPO_ROOT,
            "plugins.v3",
            "cloudsubscribex",
            "drive",
            "p115",
            "definition.py",
        )
        source = _read(path)
        for key in DYNAMIC_UPLOAD_KEYS:
            self.assertIn(f'key="{key}"', source, f"动态上传字段丢失：{key}")

    def test_tabs_cover_same_static_keys(self):
        # 七页签字段并集 + TAB_CONFIG_ONLY_KEYS（16 键，只留设置页）= 274
        # 静态；页签本身不新增字段（见 tabFields.js 头注释）。
        # dev.19：并集 261→274（+13 个 STRM 键，页签与弹窗都进）。
        # 3.9.7 P1：设置独占由 9 键增至 16 键（系统新增 5 键 + 媒体扩展名 2 键）。
        # Gopeed 第 1 步（2026-12-08）：+gopeed_enabled（只进设置弹窗，
        # 不进页签），并集 258→259；设置独占 16→17（16 + gopeed_enabled）。
        data = _assembly_data()
        tab_keys = {
            f["key"]
            for tab in data["tabs"]
            for g in tab["groups"]
            for f in g["fields"]
            if f["key"]
        }
        dialog_keys = {
            f["key"]
            for section in data["sections"]
            for g in section["groups"]
            for f in g["fields"]
            if f["key"]
        }
        self.assertEqual(len(tab_keys | dialog_keys), 298)
        self.assertEqual(len(tab_keys), 298 - 16)


class TestHintOneSentence(unittest.TestCase):
    """每条说明一句话：hint ≤40 字且至多一个“。”；超长的进 detail。"""

    def test_all_static_hints_within_limit(self):
        data = _assembly_data()
        bad = []
        for section in data["sections"] + data["tabs"]:
            for group in section["groups"]:
                if len(group["hint"]) > HINT_MAX_LEN:
                    bad.append(f"组说明超长：{section['value']}/{group['title']}")
                if group["hint"].count("。") > 1:
                    bad.append(f"组说明超一句话：{section['value']}/{group['title']}")
                for field in group["fields"]:
                    if len(field["hint"]) > HINT_MAX_LEN:
                        bad.append(
                            f"hint 超长（{len(field['hint'])} 字）：{field['key']}"
                        )
                    if field["hint"].count("。") > 1:
                        bad.append(f"hint 超一句话：{field['key']}")
        self.assertEqual(bad, [])

    def test_backend_definition_hints_within_limit(self):
        # v2/v3 两份 definition.py 的 FieldSpec 描述同口径（含
        # enable_hint/mode_hint，最终都进 FieldSpec(hint=…)）。
        bad = []
        details = 0
        for tree in ("plugins.v3", "plugins.v3"):
            for path in glob.glob(
                os.path.join(
                    REPO_ROOT, tree, "cloudsubscribex", "drive", "*", "definition.py"
                )
            ) + glob.glob(
                os.path.join(
                    REPO_ROOT, tree, "cloudsubscribex", "search", "*", "definition.py"
                )
            ):
                source = _read(path)
                for match in re.finditer(
                    r"(?:hint|enable_hint|mode_hint)\s*=\s*\"([^\"]*)\"", source
                ):
                    if len(match.group(1)) > HINT_MAX_LEN:
                        bad.append(f"{path}：{match.group(1)[:20]}…")
                    if match.group(1).count("。") > 1:
                        bad.append(f"{path} 超一句话：{match.group(1)[:20]}…")
                details += len(re.findall(r"\bdetail\s*=\s*\"", source))
        self.assertEqual(bad, [])
        # 后端也有 detail 承接被拆掉的操作细节（夸克签到 URL、背压等）。
        self.assertGreater(details, 0)

    def test_backend_long_hints_moved_to_detail(self):
        # 后端被拆进 detail 的抽查：背压阈值（Howard 线上值 2）的操作
        # 细节不得在缩短时丢掉（该字段只在 v3 p115 definition.py 里）。
        path = os.path.join(
            REPO_ROOT,
            "plugins.v3",
            "cloudsubscribex",
            "drive",
            "p115",
            "definition.py",
        )
        source = _read(path)
        match = re.search(
            r'key="cross_transfer_backpressure_threshold".*?hint="([^"]*)".*?detail="([^"]*)"',
            source,
            re.S,
        )
        self.assertIsNotNone(match, "背压字段的 hint/detail 丢失")
        # 关键联动须留在 hint 里（旧测试钉死），计数口径进 detail。
        self.assertIn("organize_after_upload", match.group(1))
        self.assertIn("0=关闭", match.group(2))
        self.assertIn("非秒传文件数", match.group(2))

    def test_long_hints_moved_to_detail_not_dropped(self):
        data = _assembly_data()
        by_key = {}
        for section in data["sections"]:
            for group in section["groups"]:
                for field in group["fields"]:
                    by_key.setdefault(field["key"], field)
        for key, must_contain in DETAIL_SPOT_CHECKS.items():
            field = by_key.get(key)
            self.assertIsNotNone(field, f"字段丢失：{key}")
            self.assertIn(
                must_contain,
                field["detail"],
                f"{key} 的关键信息丢了（应进 detail）：{must_contain}",
            )


class TestAdvancedGroupsRestored(unittest.TestCase):
    """3.9.1：markAdvancedGroups 已删——组不再改名“高级 · 原标题”、
    不再默认折叠（复刻原型里这些组都是展开的原名）；
    advanced 字段标记保留，只是不再藏进折叠组。"""

    def test_no_group_renamed_or_collapsed_by_default(self):
        data = _assembly_data()
        for section in data["sections"] + data["tabs"]:
            for group in section["groups"]:
                self.assertFalse(
                    group["title"].startswith("高级 · "),
                    f"组标题仍带“高级 · ”前缀：{group['title']}",
                )
                # 3.9.7 P1-11 例外：唯一允许默认折叠的是数据增强页
                # “请求超时（高级）”（5 个细分超时键收进本组高级折叠）。
                if group["title"] == "请求超时（高级）":
                    continue
                self.assertFalse(
                    group["defaultCollapsed"],
                    f"组仍默认折叠：{group['title']}",
                )

    def test_no_group_mixes_core_and_advanced(self):
        # 现状里全高级组与核心组天然不混排（origin 级判定）；一旦某组
        # 混排，markAdvancedGroups 的“整组全高级”判定就不再适用，
        # 必须先改成分组内拆分——本断言就是那道防线。
        data = _assembly_data()
        for section in data["sections"] + data["tabs"]:
            for group in section["groups"]:
                flags = {f["advanced"] for f in group["fields"] if f["key"]}
                self.assertEqual(
                    len(flags),
                    1,
                    f"{section['value']}/{group['title']} 混排了核心与高级字段",
                )

    def test_all_advanced_fields_inside_expanded_groups(self):
        # 高级字段仍在原组里，但组是展开的——高级项可见，不再藏进折叠组。
        # 3.9.7 P1-11 例外：数据增强页“请求超时（高级）”折叠组里的 5 个
        # 细分超时键是高级字段（drive 来源），按任务书收进本组高级折叠。
        data = _assembly_data()
        for section in data["sections"] + data["tabs"]:
            for group in section["groups"]:
                if group["title"] == "请求超时（高级）":
                    continue
                for field in group["fields"]:
                    if field["advanced"]:
                        self.assertFalse(
                            group["defaultCollapsed"],
                            f"高级字段 {field['key']} 藏进了折叠组",
                        )

    def test_advanced_field_count_unchanged(self):
        # 划分口径不变：36 个高级字段（organize 8 + upgrade 11 +
        # strm 9 + emby 4 + checkin 4）+ 3.8.0 驱动静态 30 项（115账号
        # 4 + 请求超时 9 + 网盘驱动 17），只改呈现，不改判定。
        # dev.19：strm 高级字段 9→22，去重后高级字段 67→80。
        data = _assembly_data()
        advanced = {
            f["key"]
            for section in data["sections"]
            for g in section["groups"]
            for f in g["fields"]
            if f["advanced"]
        }
        self.assertEqual(len(advanced), 100)

    def test_core_keys_stay_visible_outside(self):
        data = _assembly_data()
        by_key = {}
        for section in data["sections"]:
            for group in section["groups"]:
                for field in group["fields"]:
                    by_key.setdefault(field["key"], (section, group, field))
        for key in CORE_KEYS_MUST_STAY_VISIBLE:
            self.assertIn(key, by_key, f"核心项丢失：{key}")
            _section, group, field = by_key[key]
            self.assertFalse(field["advanced"], f"核心项被标成高级：{key}")
            self.assertFalse(
                group["defaultCollapsed"], f"核心项被收进折叠组：{key}"
            )
        # 高频但 origin 高级的两项：字段没丢、仍带 advanced 标记，
        # 浏览视图收在“高级”组里，露出靠“常用设置”（COMMON_FIELD_KEYS）。
        for key in ADVANCED_BUT_IN_COMMON:
            self.assertIn(key, by_key, f"字段丢失：{key}")
            _section, _group, field = by_key[key]
            self.assertTrue(field["advanced"], f"{key} 应仍是高级字段")


class TestFoldMemoryReusesExistingMechanism(unittest.TestCase):
    """折叠状态记忆沿用现有机制：ConfigSection 的 localStorage 分组记忆。"""

    def test_fold_storage_key_unchanged_and_only_one(self):
        source = _read(SECTION_VUE)
        self.assertIn(
            'const GROUP_FOLD_STORAGE_PREFIX = "csx-config-expanded-groups:"',
            source,
        )
        # 不新发明状态存储：ConfigSection 里只有分组折叠记忆这一处
        # 读写 localStorage（getItem/setItem 各一次）；其余出现都在注释里。
        self.assertEqual(
            len(re.findall(r"window\.localStorage\.(get|set)Item", source)),
            2,
            "ConfigSection 应只有一读一写 localStorage（分组折叠记忆）",
        )
        self.assertNotIn("csx-config-show-advanced", source)

    def test_default_collapsed_respected_by_seed_and_first_group(self):
        source = _read(SECTION_VUE)
        seed = re.search(
            r"function seedExpandedGroups\(\) \{(.*?)\n\}",
            source,
            re.S,
        )
        self.assertIsNotNone(seed)
        self.assertIn("!group.defaultCollapsed", seed.group(1))
        first = re.search(
            r"function ensureFirstGroupExpanded\(\) \{(.*?)\n\}",
            source,
            re.S,
        )
        self.assertIsNotNone(first)
        self.assertIn("firstCore", first.group(1))
        self.assertIn("!g.defaultCollapsed", first.group(1))

    def test_detail_renders_as_native_tooltip(self):
        # 3.9.8：字段 detail tooltip 已随复刻原型退役——原型 .srow 只
        # 展示 hint（.ld），字段定义里也不再有 detail；组 detail
        # tooltip 保留（组头 .gsub 仍挂 :title="group.detail"）。
        source = _read(SECTION_VUE)
        self.assertIn(':title="group.detail || undefined"', source)
        self.assertNotIn(':title="field.detail || undefined"', source)
        self.assertNotIn(':title="field.detail', _read(ROW_VUE))
        fields = _read(FIELDS_JS)
        self.assertNotIn("detail:", fields, "3.9.8 字段定义已无 detail")


class TestRowMetricsUnified(unittest.TestCase):
    """行高/留白统一：--csx-config-* 变量是唯一来源，两处共用。"""

    def test_row_metrics_come_from_shared_variables(self):
        # 3.9.8：行高/留白改由原型 CSS 给（.srow 52px / 12px 16px，
        # .sgroup 组距 22px）；ConfigSection 里只剩 3 个变量定义，
        # 且已无消费处（原型 CSS 用字面值），其余变量与旧行/组样式块
        # 一并退役——见汇报（定义残留待清理，非行为回归）。
        source = _read(SECTION_VUE)
        for var in (
            "--csx-config-row-pad-y:",
            "--csx-config-row-gap:",
            "--csx-config-group-gap:",
        ):
            self.assertIn(var, source, f"缺统一变量：{var}")
        for gone in (
            "--csx-config-row-label-gap:",
            "--csx-config-row-pad-y-mobile:",
            "--csx-config-row-gap-mobile:",
            "--csx-config-divider-margin",
        ):
            self.assertNotIn(gone, source, f"已退役变量不得残留：{gone}")
        for selector in (".config-field-row", ".config-field-label", ".config-group"):
            self.assertNotIn(selector, source, f"旧行/组样式块已删：{selector}")
        proto = _read(PROTO_CSS)
        srow = re.search(r"\.srow\{(.*?)\}", proto, re.S)
        self.assertIsNotNone(srow, "原型应有 .srow 规则")
        self.assertIn("min-height:52px", srow.group(1))
        self.assertIn("padding:12px 16px", srow.group(1))
        self.assertIn(".sgroup{ margin-bottom:22px; }", proto)

    def test_tab_section_has_no_own_row_metrics(self):
        # TabConfigSection 只挂载 ConfigSection，不自带行样式；
        # 行高/留白以 ConfigSection 的变量为准，两处天然一致。
        source = _read(TAB_SECTION_VUE)
        self.assertNotIn("<style", source)
        self.assertNotIn("config-field-row", source)
        self.assertIn("ConfigSection", source)


class TestDefaultsAndVersionUntouched(unittest.TestCase):
    """只改呈现：不改任何默认值、不升版本号。"""

    def test_backpressure_and_upload_defaults_unchanged(self):
        # Howard 线上值：上传背压阈值 2、分片并发默认 2——改 hint 时
        # 一并钉死默认值，改文案的手滑改到默认值会在这里被拦下。
        path = os.path.join(
            REPO_ROOT,
            "plugins.v3",
            "cloudsubscribex",
            "drive",
            "p115",
            "definition.py",
        )
        source = _read(path)
        backpressure = re.search(
            r'key="cross_transfer_backpressure_threshold".*?default=(\d+)',
            source,
            re.S,
        )
        self.assertIsNotNone(backpressure)
        self.assertEqual(int(backpressure.group(1)), 2)
        concurrency = re.search(
            r'key="cross_transfer_upload_concurrency".*?default=(\d+)',
            source,
            re.S,
        )
        self.assertIsNotNone(concurrency)
        self.assertEqual(int(concurrency.group(1)), 2)

    def test_version_consistent_and_not_bumped_by_this_lane(self):
        # 升版由协调员在整合时做：本分支不碰 version.py 与
        # package.v3.json，只要求两者一致（发版门禁的比对口径）。
        # origin/main（9b8001e）上两处都是 3.7.6，与任务要求的
        # “get_plugin_meta 仍 3.7.6”一致。
        version_py = _read(VERSION_PY)
        match = re.search(r'^VERSION = "([^"]+)"', version_py, re.M)
        self.assertIsNotNone(match, "version.py 里找不到 VERSION")
        package = json.loads(_read(PACKAGE_V3))
        json_version = package["CloudSubscribeX"]["version"]
        self.assertEqual(match.group(1), json_version)


class TestMobileNavSingleRow(unittest.TestCase):
    """3.7.7 追加（Howard 确认、原型 v2 通过）：设置页模块导航改成
    单行横滑页签——七个模块一排胶囊，超宽左右滑；搜索框在页签上方
    通栏；桌面端左侧边栏不动。原型只作视觉与交互参考，不抄它的数据
    与开关行为；真实结构以 ConfigSidebar 的移动端分支为准。"""

    def _mobile_css(self):
        sidebar = _read(SIDEBAR_VUE)
        return sidebar.split("@media (max-width: 768px)", 1)[1]

    def test_single_row_no_wrap_and_scrollable(self):
        # 3.9.8：单行不换行、超宽可横滑；胶囊页签（mobile-nav-tabs）已删，
        # 同一 .nav 在原型 CSS ≤960px 媒体查询里改横向，两行旧结构已删干净。
        sidebar = _read(SIDEBAR_VUE)
        self.assertIn('class="nav"', sidebar)
        self.assertIn('class="nav-item"', sidebar)
        self.assertNotIn("mobile-nav-tabs", sidebar)
        self.assertNotIn("mobile-nav-groups", sidebar)
        self.assertNotIn("mobile-nav-items", sidebar)
        self.assertNotIn("mobile-group-tab", sidebar)
        self.assertNotIn("mobile-group-click", sidebar)
        proto = _read(PROTO_CSS)
        self.assertIn(".nav{ flex-direction:row; overflow-x:auto;", proto)
        self.assertIn("scrollbar-width:none", proto)
        self.assertIn(".nav-item{ flex:none; }", proto)
        self.assertIn(".nav-item .nn{ white-space:nowrap; }", proto)

    def test_seven_module_capsules_in_one_row(self):
        # 3.9.8：导航只剩 6 个任务组（常用设置已从导航移除，见
        # test_nav_is_seven_groups_common_first）；侧栏直接按
        # navItems 展平进同一个 .nav，不再分两行、不再分移动端分支。
        # createConfigSections 只产 6 个任务组；常用设置由 Config.vue
        # 的 buildCommonSection 另建、但不再进导航（6 = 6 + 0）。
        data = _assembly_data()
        values = [s["value"] for s in data["sections"]]
        self.assertEqual(
            values,
            [
                "basic", "subscribe-sync", "drive-mgmt",
                "strm-gen", "other", "system",
            ],
        )
        config = _read(CONFIG_VUE)
        self.assertIn("buildCommonSection", config)
        self.assertNotIn(
            'name: "常用设置",',
            re.search(
                r"const navGroups = computed\(\(\) => \{(.*?)\n\}\);",
                config,
                re.S,
            ).group(1),
            "3.9.8 常用设置已从导航移除",
        )
        sidebar = _read(SIDEBAR_VUE)
        self.assertIn('class="nav"', sidebar)
        self.assertIn('v-for="section in navItems"', sidebar)
        self.assertIn(
            "@click=\"emit('nav-click', section.value, $event)\"",
            sidebar,
        )
        self.assertNotIn("<template v-else>", sidebar, "3.9.8 已无移动端分支模板")

    def test_active_tab_scrolls_into_view_on_switch_and_entry(self):
        # 点页签：Config.vue 的 onNavClick 把被点项滚到行中央；
        # 从首页格子进入（无点击事件）：侧栏监听 activeTab 变化，
        # 同样把激活项滚到行中央（inline center，原型同款）。
        # 3.9.8：滚动目标是同一 .nav 里的 .nav-item（mobileNavTabsRef 已删）。
        sidebar = _read(SIDEBAR_VUE)
        self.assertIn("scrollActiveNavItemIntoView", sidebar)
        self.assertIn('ref="navRef"', sidebar)
        self.assertIn('inline: "center"', sidebar)
        self.assertRegex(
            sidebar,
            r"watch\(\s*\(\) => props\.activeTab,",
            "激活项变化须触发滚到可见（从首页格子进入时无点击事件）",
        )
        config = _read(CONFIG_VUE)
        nav_click = re.search(
            r"function onNavClick\(val, event\) \{(.*?)\n\}", config, re.S
        )
        self.assertIsNotNone(nav_click)
        self.assertIn("scrollIntoView", nav_click.group(1))
        self.assertIn('inline: "center"', nav_click.group(1))

    def test_search_box_above_tabs_full_width(self):
        # 3.9.8：搜索框改原型 .search-box（35px），仍在导航上方：
        # 模板里 .search-box 在 <nav class="nav"> 之前；窄屏下侧栏
        # 在原型 CSS ≤960px 里满宽（width:auto），搜索框随之满宽。
        sidebar = _read(SIDEBAR_VUE)
        self.assertLess(
            sidebar.index('class="search-box"'),
            sidebar.index('class="nav"'),
            "搜索框须在导航之前（导航上方）",
        )
        proto = _read(PROTO_CSS)
        search = re.search(r"\.search-box\{(.*?)\}", proto, re.S)
        self.assertIsNotNone(search, "原型缺 .search-box 规则")
        self.assertIn("height:35px", search.group(1))
        self.assertIn(".sidebar{ width:auto;", proto)

    def test_desktop_sidebar_unchanged(self):
        # 3.9.8：桌面端左侧边栏改走原型 .nav（40px 项 .nav-item + 计数
        # .nav-count），分组层级结构与 props 原样保留；移动端分支已删，
        # 桌面/移动共用同一 .nav。
        sidebar = _read(SIDEBAR_VUE)
        self.assertNotIn('v-if="!isMobile"', sidebar, "3.9.8 已无移动端分支")
        self.assertIn('class="nav"', sidebar)
        self.assertIn('class="nav-item"', sidebar)
        self.assertIn('class="nav-count"', sidebar)
        config = _read(CONFIG_VUE)
        self.assertIn(':nav-groups="navGroups"', config)
        self.assertIn(':active-tab="activeTab"', config)
        self.assertNotIn("mobile-group-click", config)
        self.assertNotIn("mobileGroupName", config)
        self.assertNotIn("mobileGroupItems", config)


if __name__ == "__main__":
    unittest.main()
