"""1.10.5：设置 UI 优化——榜单源拆分组 + 分组折叠。

* 订阅源拆分：豆瓣/猫眼/TMDB/Mikan/Bangumi/AniList/Netflix 7 个榜单
  源从“榜单订阅”拆成独立分组「订阅源」（新文件 fields/subsources.js，
  21 组 67 个字段）；订阅只留运行设置与代理（2 组 13 个字段）。
  字段 key 一个不少、无重叠；向导只按 key 取字段，不受影响；
  测试榜单的提供方名改从“订阅源”的 subtabs 取。
* 分组折叠：ConfigSection 每组默认只展开首组与有修改的组，点标题
  切换；有修改的组标题旁有圆点；展开状态按 section 记 localStorage；
  另加全部展开/收起。恢复默认值改用后端下发的默认值表（以前
  options.defaults 从没赋值过，文本框会被错恢复成空串）。
  3.7.3：默认改为全部展开（见 tests/test_csx_settings_cards_3_7_3.py），
  本文件的折叠接线断言（函数名、标题可点、字段行 v-show）仍有效。

运行：``cd <repo> && python -m pytest tests/test_config_settings_ui_1_10_5.py -q``

v1.29.5：13 个技术分组按任务重排为 6 组——订阅源 subtabs 随 subsources
并入任务组“追更”，订阅运行设置同组；本文件的拆分断言（订阅 13 项 /
订阅源 67 项、key 无重叠）仍按源文件校验，组装断言改为 6 组 233 项；v1.29.8 阶段 2 再加 1 个漏斗键，总数 234；v1.29.9 阶段 3 再加 1 个漏斗键，总数 235。
"""

import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read(rel_path: str) -> str:
    with open(os.path.join(REPO_ROOT, rel_path), encoding="utf-8") as f:
        return f.read()


def _keys(source: str):
    return re.findall(r'key:\s*"([^"]+)"', source)


class TestSubsourcesSplit(unittest.TestCase):
    def test_subscribe_keeps_only_global_groups(self):
        source = _read("frontend/cloudsubscribex/src/config/fields/subscribe.js")
        self.assertNotIn("subtabs", source)
        titles = re.findall(r'        title: "([^"]+)",', source)
        self.assertEqual(titles, ["运行设置", "代理服务器"])
        keys = _keys(source)
        self.assertEqual(len(keys), 13)
        self.assertIn("auto_subscribe_enabled", keys)
        self.assertIn("auto_subscribe_proxy", keys)
        self.assertNotIn("auto_subscribe_douban_enabled", keys)
        self.assertNotIn("monthItems", source)
        self.assertNotIn("netflixCountries", source)

    def test_subsources_has_all_providers(self):
        source = _read("frontend/cloudsubscribex/src/config/fields/subsources.js")
        self.assertIn("export function createSubsourcesSection()", source)
        self.assertIn('value: "subsources"', source)
        self.assertIn('title: "订阅源"', source)
        for provider in ("douban", "maoyan", "tmdb", "mikan", "bangumi", "anilist", "netflix"):
            self.assertIn(f'value: "{provider}"', source)
        self.assertNotIn('value: "global"', source)
        titles = re.findall(r'        title: "([^"]+)",', source)
        self.assertEqual(len(titles), 21)
        keys = _keys(source)
        self.assertEqual(len(keys), 67)
        self.assertTrue(all(k.startswith("auto_subscribe_") for k in keys))
        for key in (
            "auto_subscribe_douban_enabled",
            "auto_subscribe_tmdb_ranks",
            "auto_subscribe_bangumi_enabled",
            "auto_subscribe_anilist_ranks",
            "auto_subscribe_maoyan_base_url",
            "auto_subscribe_netflix_global",
            "auto_subscribe_mikan_base_urls",
        ):
            self.assertIn(key, keys)

    def test_no_key_lost_or_duplicated_by_split(self):
        sub = _read("frontend/cloudsubscribex/src/config/fields/subscribe.js")
        src = _read("frontend/cloudsubscribex/src/config/fields/subsources.js")
        sub_keys = set(_keys(sub))
        src_keys = set(_keys(src))
        self.assertEqual(sub_keys & src_keys, set())
        self.assertEqual(len(sub_keys) + len(src_keys), 80)

    def test_fields_registers_subsources_after_subscribe(self):
        source = _read("frontend/cloudsubscribex/src/config/fields.js")
        self.assertIn(
            'import {createSubsourcesSection} from "./fields/subsources.js";',
            source,
        )
        self.assertLess(
            source.index("createSubscribeSection(options),"),
            source.index("createSubsourcesSection(),"),
        )
        self.assertLess(
            source.index("createSubsourcesSection(),"),
            source.index("createCheckinSection(options),"),
        )
        advanced = re.search(
            r"ADVANCED_FIELD_ORIGINS = new Set\(\[(.*?)\]\)", source, re.S
        ).group(1)
        self.assertNotIn("subsources", advanced)

    def test_config_nav_and_provider_names_follow_split(self):
        source = _read("frontend/cloudsubscribex/src/components/Config.vue")
        # 3.8.0：导航是常用设置 + 6 个新任务组直出，不再有 13 个技术分组。
        for value in (
            "common",
            "basic",
            "subscribe-sync",
            "drive-mgmt",
            "strm-gen",
            "other",
            "system",
        ):
            self.assertIn(f'"{value}"', source)
        # 旧 13 个技术分组的 section value 不再出现在导航/取数逻辑里
        #（"search"/"checkin" 仍是后端 ui_options scope 名，见
        # optionScopeByTab 与 onMounted 的 loadOptions("search")，不在此列；
        # "basic" 3.8.0 起是任务组名，不在此列）。
        for value in (
            '"organize"',
            '"subscribe"',
            '"subsources"',
            '"upgrade"',
            '"tg"',
            '"strm"',
            '"emby"',
        ):
            self.assertNotIn(value, source)
        provider_names = re.search(
            r"const autoSubscribeProviderNames = computed\(\(\) => \{(.*?)\n\}\);",
            source,
            re.S,
        )
        self.assertIsNotNone(provider_names)
        body = provider_names.group(1)
        self.assertIn('s.value === "subscribe-sync"', body)
        self.assertNotIn('s.value === "subsources"', body)
        self.assertNotIn('s.value === "subscribe"', body)

    def test_config_stores_backend_defaults(self):
        source = _read("frontend/cloudsubscribex/src/components/Config.vue")
        self.assertIn("defaults: {},", source)
        self.assertIn("options.defaults = data.defaults", source)


@unittest.skipIf(shutil.which("node") is None, "node 不可用")
class TestSectionAssemblyRuntime(unittest.TestCase):
    """真实跑一遍 createConfigSections：6 个任务分组、251 项、key 无重叠。

    v1.29.9 阶段 3 在转存组“整理队列”再加 funnel_phase3_enabled，
    转存组 73→74、总数 234→235；v1.32.0 在转存组加
    cross_transfer_real_name_retention_hours，转存组 74→75、总数 235→236
    （高级字段数不变，本键不 advanced）。
    3.8.0：6 组改名重组（基础设置/订阅同步/网盘管理/STRM生成/其他功能/
    系统配置），232 − 11 漏斗键 + 驱动静态 30 = 251；高级字段 36 + 30 = 66。
    """

    def test_sections_assemble(self):
        script = (
            "import {createConfigSections} from %r;\n"
            "const options = new Proxy({cloud_drive: \"\"}, "
            "{ get: (t, k) => (k in t ? t[k] : []) });\n"
            "const sections = createConfigSections(options, {});\n"
            "const byValue = Object.fromEntries(sections.map((s) => [s.value, s]));\n"
            "const allKeys = sections.flatMap((s) => (s.groups || [])"
            ".flatMap((g) => (g.fields || []).map((f) => f.key))).filter(Boolean);\n"
            "const advancedKeys = sections.flatMap((s) => (s.groups || [])"
            ".flatMap((g) => (g.fields || []).filter((f) => f.advanced).map((f) => f.key)));\n"
            "console.log(JSON.stringify({\n"
            "  sections: sections.length,\n"
            "  values: sections.map((s) => s.value),\n"
            "  valuesUnique: new Set(sections.map((s) => s.value)).size === sections.length,\n"
            "  counts: Object.fromEntries(sections.map((s) => [s.value, "
            "(s.groups || []).flatMap((g) => g.fields || []).length])),\n"
            "  trackingSubtabs: (byValue[\"subscribe-sync\"].subtabs || []).map((t) => t.value),\n"
            "  otherSubtabs: (byValue.other.subtabs || []).map((t) => t.value),\n"
            "  totalKeys: allKeys.length,\n"
            "  uniqueKeys: new Set(allKeys).size,\n"
            "  advancedKeys: advancedKeys.length,\n"
            "}));\n"
            % (
                os.path.join(
                    REPO_ROOT,
                    "frontend/cloudsubscribex/src/config/fields.js",
                )
            )
        )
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
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(result.stdout.strip().splitlines()[-1])
        self.assertEqual(data["sections"], 6)
        self.assertEqual(
            data["values"],
            ["basic", "subscribe-sync", "drive-mgmt", "strm-gen", "other", "system"],
        )
        self.assertTrue(data["valuesUnique"])
        self.assertEqual(
            data["counts"],
            {
                # 3.8.0：6 组重组，232 − 11 漏斗键 + 驱动静态 30 = 251。
                # 3.9.7 P1：总数 253→262（见 test_config_regroup_1_29_5.py
                # 的 TASK_COUNTS 注释）。
                # Gopeed 第 1 步（2026-12-08）：订阅同步 139→140（+gopeed_enabled）。
                # dev.19：STRM生成 26→39（+13：目录对 3 + 清理 10）。
                "basic": 10,
                "subscribe-sync": 146,
                "drive-mgmt": 39,
                "strm-gen": 59,
                "other": 26,
                "system": 22,
            },
        )
        self.assertEqual(
            data["trackingSubtabs"],
            ["common", "douban", "maoyan", "tmdb", "mikan", "bangumi", "anilist", "netflix"],
        )
        self.assertEqual(data["otherSubtabs"], [])
        # Gopeed 第 1 步（2026-12-08）：+gopeed_enabled，总数 262→263，去重 258→259。
        # dev.19：+13（目录对 3 + 清理 10），总数 265→278，去重 261→274。
        self.assertEqual(data["totalKeys"], 302)
        self.assertEqual(data["uniqueKeys"], 298)
        # 静态高级字段：organize 8（v1.30.0 阶段 4 删 organize_source_path）
        # + upgrade 11 + strm 9 + emby 4 + checkin 4 + 3.8.0 驱动静态 30。
        # 3.9.7 P1：67→71——账号凭证 2 键与直链与 STRM 2 键跨组复用
        #（基础页 + 驱动/STRM 页各出现一次），advanced 各多计一次。
        # dev.19：+13——strm 来源的高级字段 9→22，71→84。
        self.assertEqual(data["advancedKeys"], 104)


class TestGroupFolding(unittest.TestCase):
    def test_fold_state_and_toggle(self):
        source = _read(
            "frontend/cloudsubscribex/src/components/config/ConfigSection.vue"
        )
        self.assertIn(
            'const GROUP_FOLD_STORAGE_PREFIX = "csx-config-expanded-groups:"',
            source,
        )
        self.assertIn("const expandedGroups = ref(new Set())", source)
        self.assertIn("function seedExpandedGroups()", source)
        self.assertIn("function isGroupExpanded(group)", source)
        self.assertIn("function toggleGroup(group)", source)
        # 3.9.12：group-fold-toolbar 已删（原型之外），“全部展开/全部收起”
        # 两个函数随之删除；逐组折叠（toggleGroup）仍在。
        self.assertNotIn("function expandAllGroups()", source)
        self.assertNotIn("function collapseAllGroups()", source)
        self.assertIn("function groupHasChanges(group)", source)
        self.assertIn("function fieldDefaultValue(field)", source)
        # 恢复默认值与“有修改”圆点共用同一默认值口径。
        reset = re.search(
            r"function executeResetSubtab\(\) \{(.*?)\n\}",
            source,
            re.S,
        )
        self.assertIsNotNone(reset)
        self.assertIn("fieldDefaultValue(field)", reset.group(1))
        self.assertNotIn("let defVal = field.default;", reset.group(1))

    def test_heading_toggles_and_fields_collapse(self):
        source = _read(
            "frontend/cloudsubscribex/src/components/config/ConfigSection.vue"
        )
        self.assertIn("group-heading--collapsible", source)
        self.assertIn('role="button"', source)
        self.assertIn('@click="toggleGroup(group)"', source)
        self.assertIn('@click.stop="promptResetSubtab"', source)
        # 3.9.8：字段行外层改原型 .sgroup（v-row + csx-bezel 已删；
        # 折叠仍由同一 v-show 控制，行是原型 .srow，由 AppleSettingsRow 渲染）。
        self.assertIn(
            '<div v-show="isGroupExpanded(group)">',
            source,
        )
        self.assertIn("group-modified-dot", source)
        self.assertIn("group-field-count", source)
        # 3.9.12：group-fold-toolbar 已删——断言功能件消失（源码注释里仍
        # 有“group-fold-toolbar/全部展开/全部收起”的删除说明文字，故用
        # 元素 class 与按钮文本断言，不用整词断言）。
        self.assertNotIn('class="group-fold-toolbar"', source)
        self.assertNotIn(">全部展开<", source)
        self.assertNotIn(">全部收起<", source)
        self.assertIn(
            ':icon="isGroupExpanded(group)? \'mdi-chevron-down\': \'mdi-chevron-right\'"',
            source,
        )

    def test_first_group_opens_on_first_subtab_visit(self):
        source = _read(
            "frontend/cloudsubscribex/src/components/config/ConfigSection.vue"
        )
        self.assertIn("function ensureFirstGroupExpanded()", source)
        self.assertIn("visitedSubtabs", source)


if __name__ == "__main__":
    unittest.main()
