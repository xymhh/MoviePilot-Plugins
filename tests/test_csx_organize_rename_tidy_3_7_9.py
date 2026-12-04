"""3.7.9 工作流 A：整理页签改名 + 精简收拢。

改名（只改显示文案，不动配置键/模块键/接口/功能）：
- “整理管理”→“网盘整理”，与 115STRM 的 manual_transfer 同名
  （DDSRem 原版 p115strmhelper/__init__.py:990
  ``{"key": "manual_transfer", "name": "网盘整理"}``）。
- 三处定义源必须一致：仪表盘格子（DashboardPage.vue mainTabs）、
  页签字段（tabFields.js TAB_LAYOUT）、页签视图标题行
  （PluginWorkbench.vue 的 <h2 class="pane-nav-title">）；另 OrganizeTab.vue
  内的小节标题同步为“网盘整理配置”。
- 源码（frontend/cloudsubscribex/src）不得再有“整理管理”残留；
  dist 构建产物不查，随构建重建；package.v3.json 里 v3.7.7 的历史
  changelog 文案不动。

精简（按 115STRM 的样子收拢，只改呈现，不删功能、不改默认值）：
- 核实结论：3.7.7 的 markAdvancedGroups（fields.js）已把整理页签收成
  建议分法——外面只留 6 项“整理开关”（展开），“整理范围”4 项 +
  “定时整理”4 项收进“高级 · …”默认折叠组；折叠记忆复用
  ConfigSection 的 localStorage（按 section value + 组标题记，
  TabConfigSection 复用同一组件）。本任务不再动分组，只补唯一缺口：
  外面的“整理开关”组原来没有一句话说明（hint 为空），经 tabFields.js
  的 groupHint（fields.js assembleTaskSection 支持）补上。
- 项数一分不少：整理页签共 14 项（6 + 4 + 4），与改名前一致。

运行：``cd <repo> && python -m unittest tests.test_csx_organize_rename_tidy_3_7_9 -v``
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(REPO_ROOT, "frontend", "cloudsubscribex", "src")
TAB_FIELDS_JS = os.path.join(SRC, "config", "tabFields.js")
FIELDS_JS = os.path.join(SRC, "config", "fields.js")
DASHBOARD = os.path.join(
    SRC, "components", "dashboard", "DashboardPage.vue"
)
WORKBENCH = os.path.join(SRC, "components", "PluginWorkbench.vue")
ORGANIZE_TAB = os.path.join(SRC, "components", "tabs", "OrganizeTab.vue")
TAB_SECTION_VUE = os.path.join(
    SRC, "components", "tabs", "TabConfigSection.vue"
)
CONFIG_SECTION_VUE = os.path.join(
    SRC, "components", "config", "ConfigSection.vue"
)

OLD_TITLE = "整理管理"
NEW_TITLE = "网盘整理"

# 精简前后对照：14 项，一项不少，只收拢不删除。
OUTSIDE_KEYS = (
    "mp_organize_after_share_save",
    "organize_subtitles",
    "subtitle_traditional_to_simplified",
    "organize_after_upload",
    "organize_staging_path",
    "organize_staging_cleanup",
)
SCOPE_KEYS = (
    "organize_max_files",
    "organize_max_depth",
    "organize_include_subtitles",
    "organize_conflict_policy",
)
SCHEDULE_KEYS = (
    "organize_schedule_enabled",
    "organize_schedule_interval_hours",
    "organize_schedule_auto_execute",
    "organize_schedule_notify",
)

HINT_MAX_LEN = 40


def _read(path: str) -> str:
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def _run_node(script: str):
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


def _organize_tab_and_dialog():
    """真实组装七页签 + 设置弹窗，返回整理页签与转存任务组快照。"""
    script = (
        "import {createTabSections} from %r;\n"
        "import {createConfigSections} from %r;\n"
        "const options = new Proxy({cloud_drive: \"\"}, "
        "{ get: (t, k) => (k in t ? t[k] : []) });\n"
        "const tabs = createTabSections(options, {});\n"
        "const org = tabs.find((t) => t.value === \"organize\");\n"
        "const dlg = createConfigSections(options, {}).find((s) => s.value === \"drive-mgmt\");\n"
        "const snap = (s) => ({ value: s.value, title: s.title, groups: (s.groups || []).map((g) => ({"
        " title: g.title, hint: g.hint || \"\", defaultCollapsed: Boolean(g.defaultCollapsed),"
        " fields: (g.fields || []).map((f) => ({ key: f.key, hint: f.hint || \"\" })) })) });\n"
        "console.log(JSON.stringify({ tab: snap(org), dialogDriveMgmt: snap(dlg) }));\n"
        % (TAB_FIELDS_JS, FIELDS_JS)
    )
    return _run_node(script)


class TestOrganizeRename(unittest.TestCase):
    """改名：三处定义源 + 页签内小节标题一致为“网盘整理”；源码无残留。"""

    def test_three_definitions_agree_on_new_title(self):
        dashboard = _read(DASHBOARD)
        block = re.search(
            r"const mainTabs = \[(.*?)\n\]", dashboard, flags=re.DOTALL
        )
        assert block is not None, "DashboardPage 应有 mainTabs 定义"
        titles = dict(
            re.findall(
                r'\{\s*value: "([^"]+)",\s*title: "([^"]+)"', block.group(1)
            )
        )
        self.assertEqual(titles.get("organize"), NEW_TITLE, "仪表盘格子标题")

        tab_fields = _read(TAB_FIELDS_JS)
        block = re.search(
            r"export const TAB_LAYOUT = \[(.*?)\n\];",
            tab_fields,
            flags=re.DOTALL,
        )
        assert block is not None, "tabFields.js 应有 TAB_LAYOUT 定义"
        titles = dict(
            re.findall(
                r'value: "([^"]+)",\s*\n\s*title: "([^"]+)"', block.group(1)
            )
        )
        self.assertEqual(titles.get("organize"), NEW_TITLE, "TAB_LAYOUT 标题")

        workbench = _read(WORKBENCH)
        template = re.sub(
            r"<!--.*?-->", "", workbench.split("<script")[0], flags=re.DOTALL
        )
        pane = re.search(
            r"v-show=\"mainTab === 'organize'\".*?<h2 class=\"pane-nav-title\">([^<]+)</h2>",
            template,
            flags=re.DOTALL,
        )
        assert pane is not None, "工作台应有 organize 页签标题行"
        self.assertEqual(pane.group(1), NEW_TITLE, "页签视图标题行")

    def test_organize_tab_section_title(self):
        template = _read(ORGANIZE_TAB).split("<script")[0]
        self.assertIn(
            f'<section aria-label="{NEW_TITLE}配置"', template
        )
        # 3.9.8：标题是原型 .sgroup-head 的 <h3>（不再是旧 div 标题行）。
        self.assertIn(f"{NEW_TITLE}配置</h3>", template)

    def test_no_old_title_left_in_frontend_src(self):
        # 只查源码（frontend/cloudsubscribex/src）；dist 构建产物不查，
        # 随构建重建；package.v3.json 的历史 changelog 文案也不在此列。
        bad = []
        for root, _dirs, files in os.walk(SRC):
            for name in files:
                if not name.endswith((".vue", ".js")):
                    continue
                path = os.path.join(root, name)
                if OLD_TITLE in _read(path):
                    bad.append(os.path.relpath(path, REPO_ROOT))
        self.assertEqual(bad, [], f"源码仍有“{OLD_TITLE}”残留：{bad}")


@unittest.skipIf(
    __import__("shutil").which("node") is None, "node 不可用"
)
class TestOrganizeTidy(unittest.TestCase):
    """精简：15 项一分不少；外面 6 项 + 整理范围/定时整理原名展开；说明一句话。

    3.9.1：markAdvancedGroups 已删，整理范围/定时整理不再改名
    “高级 · …”也不再默认折叠（复刻原型里这些组都是展开的原名）。
    3.9.6 P0-9：新进首组“网盘整理”（整理总开关 1 键），14→15。
    """

    def test_fourteen_items_unchanged(self):
        data = _organize_tab_and_dialog()
        tab = data["tab"]
        self.assertEqual(tab["value"], "organize", "模块键 value 不动")
        self.assertEqual(tab["title"], NEW_TITLE)
        groups = {g["title"]: g for g in tab["groups"]}
        self.assertEqual(
            set(groups), {"网盘整理", "定时整理", "整理范围", "整理开关"}
        )
        self.assertEqual(
            [f["key"] for f in groups["整理开关"]["fields"]],
            list(OUTSIDE_KEYS),
            "外面只留 6 项整理开关",
        )
        self.assertEqual(
            [f["key"] for f in groups["整理范围"]["fields"]],
            list(SCOPE_KEYS),
        )
        self.assertEqual(
            [f["key"] for f in groups["定时整理"]["fields"]],
            list(SCHEDULE_KEYS),
        )
        total = sum(len(g["fields"]) for g in tab["groups"])
        self.assertEqual(total, 15, "精简前后都是 15 项，只收拢不删除")

    def test_no_groups_collapsed_by_default(self):
        # 3.9.1：整理页签三组一律原名展开，不再有“高级 · ”前缀与默认折叠。
        data = _organize_tab_and_dialog()
        groups = {g["title"]: g for g in data["tab"]["groups"]}
        for title in ("网盘整理", "整理范围", "定时整理", "整理开关"):
            self.assertIn(title, groups, f"整理页签丢了原名组：{title}")
            self.assertFalse(
                groups[title]["defaultCollapsed"], f"{title} 应默认展开"
            )

    def test_group_and_field_hints_are_one_sentence(self):
        data = _organize_tab_and_dialog()
        bad = []
        for group in data["tab"]["groups"]:
            hint = group["hint"]
            if not hint:
                bad.append(f"组缺一句话说明：{group['title']}")
            if len(hint) > HINT_MAX_LEN:
                bad.append(f"组说明超长：{group['title']}")
            if hint.count("。") > 1:
                bad.append(f"组说明超一句话：{group['title']}")
            for field in group["fields"]:
                if len(field["hint"]) > HINT_MAX_LEN:
                    bad.append(f"hint 超长：{field['key']}")
                if field["hint"].count("。") > 1:
                    bad.append(f"hint 超一句话：{field['key']}")
        self.assertEqual(bad, [])

    def test_collapse_memory_mechanism_still_wired(self):
        # 3.7.7 的折叠记忆：ConfigSection 按 section value + 组标题记
        # localStorage，defaultCollapsed 的组默认不展开；页签复用同一组件。
        section = _read(CONFIG_SECTION_VUE)
        self.assertIn("groupFoldStorageKey", section)
        self.assertIn("localStorage", section)
        self.assertIn("defaultCollapsed", section)
        tab_section = _read(TAB_SECTION_VUE)
        self.assertIn("ConfigSection", tab_section)

    def test_dialog_drive_mgmt_organize_groups_untouched(self):
        # 3.9.1：设置弹窗网盘管理里的同两组随 markAdvancedGroups 删除，
        # 恢复原名展开（键一分不少）。
        data = _organize_tab_and_dialog()
        groups = {g["title"]: g for g in data["dialogDriveMgmt"]["groups"]}
        for title, keys in (
            ("整理范围", SCOPE_KEYS),
            ("定时整理", SCHEDULE_KEYS),
        ):
            self.assertIn(title, groups)
            self.assertFalse(groups[title]["defaultCollapsed"])
            self.assertEqual(
                [f["key"] for f in groups[title]["fields"]], list(keys)
            )


if __name__ == "__main__":
    unittest.main()
