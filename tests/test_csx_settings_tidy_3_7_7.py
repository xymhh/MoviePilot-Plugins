"""3.7.7：配置项按 115STRM 的样子收一收——只改呈现，不删设置项。

- 每条说明一句话（hint ≤40 字且至多一个“。”），多余的操作细节进
  detail（前端行 hover 原生 tooltip；后端 FieldSpec.detail 同口径）。
- 每组默认只展示核心项：全高级的组收成“高级 · 原标题”默认折叠组，
  折叠状态沿用 ConfigSection 的 localStorage 分组记忆，不新发明存储。
- 行高/留白统一为 ConfigSection 的 --csx-config-* 变量，设置弹窗与
  七页签共用同一组件、同一变量，两处天然一致。
- 总数不变：静态 232（TASK_COUNTS）+ 动态 8（#46 移入 v3 p115
  definition.py 的上传字段）= 240，一个不少；key/默认值/类型全不动。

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
VERSION_PY = os.path.join(
    REPO_ROOT, "plugins.v3", "cloudsubscribex", "version.py"
)
PACKAGE_V3 = os.path.join(REPO_ROOT, "package.v3.json")

TASK_COUNTS = {
    "tracking": 91,
    "transfer": 75,
    "playback": 18,
    "notify": 18,
    "channels": 23,
    "drive": 7,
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

# 每组全高级 → 收成的“高级”组（标题与 defaultCollapsed 由
# fields.js 的 markAdvancedGroups 产出）。设置弹窗与七页签分开列——
# 两边有同名 value（如 channels），期望不同。
EXPECTED_ADVANCED_GROUPS_DIALOG = {
    "transfer": ("整理范围", "定时整理", "洗版功能", "入库择优（按体积）", "洗版范围", "洗版参数"),
    "playback": ("生成设置", "增量补齐", "全量校准", "反代设置"),
    "notify": ("签到详情", "统一调度"),
}
EXPECTED_ADVANCED_GROUPS_TABS = {
    "subscribe": ("洗版功能", "入库择优（按体积）", "洗版范围", "洗版参数"),
    "organize": ("整理范围", "定时整理"),
    "strm": ("生成设置", "增量补齐", "全量校准", "反代设置"),
    "channels": ("签到详情", "统一调度"),
}

# 必须留在外面可见的核心项抽查（高频/必需：开关总闸、定时、目标盘等）。
CORE_KEYS_MUST_STAY_VISIBLE = (
    "enabled",
    "cloud_drive",
    "cron",
    "cross_transfer_enabled",
    "funnel_enabled",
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
    "funnel_enabled": "kill-switch",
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
    """总数不变：静态 232 + 动态 8 = 240，一个不少；key 无重叠、无丢失。"""

    def test_static_total_still_232_with_same_task_counts(self):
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
        self.assertEqual(len(all_keys), 232)
        self.assertEqual(len(set(all_keys)), 232)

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
        # 七页签字段并集 + TAB_CONFIG_ONLY_KEYS（9 键，只留设置页）= 232
        # 静态；页签本身不新增字段（见 tabFields.js 头注释）。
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
        self.assertEqual(len(tab_keys | dialog_keys), 232)
        self.assertEqual(len(tab_keys), 232 - 9)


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
        for tree in ("plugins.v2", "plugins.v3"):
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


class TestAdvancedGroupsCollapsed(unittest.TestCase):
    """每组默认只展示核心项：全高级组收进“高级 · 原标题”，默认折叠。"""

    def test_advanced_groups_collapsed_by_default(self):
        data = _assembly_data()
        for section in data["sections"]:
            expected = EXPECTED_ADVANCED_GROUPS_DIALOG.get(section["value"], ())
            got = tuple(
                g["title"][len("高级 · "):]
                for g in section["groups"]
                if g["defaultCollapsed"]
            )
            self.assertEqual(
                got,
                expected,
                f"设置弹窗 {section['value']} 的高级组与预期不符",
            )
        for tab in data["tabs"]:
            expected = EXPECTED_ADVANCED_GROUPS_TABS.get(tab["value"], ())
            got = tuple(
                g["title"][len("高级 · "):]
                for g in tab["groups"]
                if g["defaultCollapsed"]
            )
            self.assertEqual(
                got,
                expected,
                f"页签 {tab['value']} 的高级组与预期不符",
            )
        for section in data["sections"] + data["tabs"]:
            for group in section["groups"]:
                if group["defaultCollapsed"]:
                    self.assertTrue(
                        group["title"].startswith("高级 · "),
                        f"折叠组标题应带“高级 · ”前缀：{group['title']}",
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

    def test_all_advanced_fields_inside_advanced_groups(self):
        data = _assembly_data()
        for section in data["sections"] + data["tabs"]:
            for group in section["groups"]:
                for field in group["fields"]:
                    if field["advanced"]:
                        self.assertTrue(
                            group["defaultCollapsed"],
                            f"高级字段 {field['key']} 不在折叠组里",
                        )
                    else:
                        self.assertFalse(
                            group["defaultCollapsed"],
                            f"核心字段 {field['key']} 被收进了折叠组",
                        )

    def test_advanced_field_count_unchanged(self):
        # 划分口径不变：36 个高级字段（organize 8 + upgrade 11 +
        # strm 9 + emby 4 + checkin 4），只改呈现，不改判定。
        data = _assembly_data()
        advanced = {
            f["key"]
            for section in data["sections"]
            for g in section["groups"]
            for f in g["fields"]
            if f["advanced"]
        }
        self.assertEqual(len(advanced), 36)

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
        # detail 不新发明弹窗：行 hover 时原生 title tooltip 展示。
        source = _read(SECTION_VUE)
        self.assertIn(':title="field.detail || undefined"', source)
        self.assertIn(':title="group.detail || undefined"', source)


class TestRowMetricsUnified(unittest.TestCase):
    """行高/留白统一：--csx-config-* 变量是唯一来源，两处共用。"""

    def test_row_metrics_come_from_shared_variables(self):
        source = _read(SECTION_VUE)
        for var in (
            "--csx-config-row-pad-y:",
            "--csx-config-row-gap:",
            "--csx-config-row-label-gap:",
            "--csx-config-group-gap:",
            "--csx-config-divider-margin:",
            "--csx-config-row-pad-y-mobile:",
            "--csx-config-row-gap-mobile:",
        ):
            self.assertIn(var, source, f"缺统一变量：{var}")
        for selector, expected in (
            (".config-field-row", "padding: var(--csx-config-row-pad-y) 0"),
            (".config-field-row", "gap: var(--csx-config-row-gap)"),
            (".config-field-label", "gap: var(--csx-config-row-label-gap)"),
            (".config-group", "margin-bottom: var(--csx-config-group-gap)"),
            (
                ".config-group-divider",
                "margin: var(--csx-config-divider-margin)",
            ),
        ):
            block = re.search(
                re.escape(selector) + r"\s*\{([^}]*)\}", source, re.S
            )
            self.assertIsNotNone(block, f"找不到样式块：{selector}")
            self.assertIn(expected, block.group(1))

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
        # 注意：origin/main（9b8001e）上两处都是 3.7.5——3.7.6 的
        # 标签已打但升版提交的 diff 里没带上版本文件，这是基线就有的
        # 出入，不归本分支修；协调员整合时以标签为准统一升版。
        version_py = _read(VERSION_PY)
        match = re.search(r'^VERSION = "([^"]+)"', version_py, re.M)
        self.assertIsNotNone(match, "version.py 里找不到 VERSION")
        package = json.loads(_read(PACKAGE_V3))
        json_version = package["CloudSubscribeX"]["version"]
        self.assertEqual(match.group(1), json_version)


if __name__ == "__main__":
    unittest.main()
