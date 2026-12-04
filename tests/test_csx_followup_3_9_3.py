"""3.9.3 跟进修复（真实代码/真实数据断言，不用 mock 自证）。

第 1 项：驱动测试组“未见”——核查位置不对，不是回归，不改代码。
- “驱动测试”组只在工作台网盘驱动页签（PluginWorkbench 的 drive
  pane → DriveTab.vue），从不在设置页“网盘管理”列表里：后者走
  tabFields.js 的 drive sources（115账号 / 上传引擎 / 上传调参 /
  熔断与退避 / 上传代理），注释写明“驱动测试无独立后端端点，由
  DriveTab 顶部的体检面板覆盖”。
- 3.9.1→3.9.2 没有任何提交动过 DriveTab.vue 及其挂载（bfa7d45 只动
  了 PluginWorkbench 的订阅 pane，658f9bd 只动订阅；3d634ce 的驱动
  上传 4 组改名只动折叠记忆迁移）。本文件把这条证据链钉成测试：
  挂载在、组在、设置列表里没有它是设计如此——以后再报“未见”先查
  位置，不复制一组到设置列表。

第 2 项：下载转存页 115 行点不开凭证弹层——真回归，根因不在 3.9.2
的 83fae33（只删外壳 + 改注释），在 3.9.1 的 fb566f0：补 sheetQrSvg
计算属性时删掉了 `const sheetVisible = ref(false)` /
`const sheetDrive = ref(null)` 两行声明。此后 openDriveSheet 一点
就报 ReferenceError: sheetDrive is not defined，行点击无反应、弹层
打不开、扫码占位图不见；模板的 v-model="sheetVisible" /
v-if="sheetDrive" 同样取不到它们。3.9.3 把两行声明补回原位。
本文件用 @vue/compiler-sfc 对真实组件跑 compileScript，断言这两
个名字确为 setup 绑定（不是正则找字面量——未声明时模板里照样有
这些字面量，照样编译通过、照样点不开），再断言行点击 → 打开函数
→ 弹层 → 占位图的整条链都在真实源码里。

第 3 项：定时整理间隔 24 小时未见——设置列表面的字段被 show 条件
藏起来了，不是回归到整理台：OrganizeWorkbench 的间隔框一直常渲染、
开关关时只 :disabled；设置列表 organize.js 的间隔字段带
show: enabled("organize_schedule_enabled")，开关关（Howard 现存值
就是未勾选）时直接隐藏。3.9.3 只改间隔字段这一个：删 show、加
disabled: (config) => !config.organize_schedule_enabled（与
upgrade.js / transfer.js 已有的 disabled 写法同款），key、默认值
24、min/max、Howard 的开关值都不动；auto_execute / notify 的显隐
不动。另补一处渲染器缺口：ConfigSection.vue 的 number 分支是唯一
没接 :disabled 的分支（switch / select / textarea 等分支都有），
只加字段不接渲染器等于没修——本文件同时断言 number 分支接上了。
"""

import json
import os
import re
import subprocess
import tempfile
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(REPO_ROOT, "frontend", "cloudsubscribex", "src")
FRONTEND_DIR = os.path.join(REPO_ROOT, "frontend", "cloudsubscribex")
TRANSFER_PAGE = os.path.join(SRC, "components", "config", "DownloadTransferPage.vue")
DRIVE_TAB = os.path.join(SRC, "components", "tabs", "DriveTab.vue")
WORKBENCH = os.path.join(SRC, "components", "PluginWorkbench.vue")
TAB_FIELDS_JS = os.path.join(SRC, "config", "tabFields.js")
ORGANIZE_FIELDS_JS = os.path.join(SRC, "config", "fields", "organize.js")
CONFIG_SECTION = os.path.join(SRC, "components", "config", "ConfigSection.vue")
ORGANIZE_WORKBENCH = os.path.join(
    SRC, "components", "organize", "OrganizeWorkbench.vue"
)


def _read(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def _template(source):
    return re.sub(r"<!--.*?-->", "", source.split("<script")[0], flags=re.DOTALL)


def _script(source):
    match = re.search(
        r"<script setup>(.*?)</script>", source, flags=re.DOTALL
    )
    assert match, "找不到 <script setup>"
    return match.group(1)


def _run_node(script, cwd=None):
    """跑一段 node 脚本，返回其最后一行 stdout 解析后的 JSON。"""
    with tempfile.NamedTemporaryFile(
        "w", suffix=".mjs", delete=False, encoding="utf-8",
        dir=cwd or REPO_ROOT,
    ) as tmp:
        tmp.write(script)
        tmp_path = tmp.name
    try:
        result = subprocess.run(
            ["node", tmp_path],
            cwd=cwd or REPO_ROOT,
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


def _compiler_sfc_available():
    """@vue/compiler-sfc 是否能从 frontend 目录解析。

    CI 不装前端依赖（node_modules 不存在）时返回 False，调用方应
    skip 而不是失败——该环境的回归由同文件的正则断言兜底。
    """
    probe = "import('@vue/compiler-sfc').then(() => process.exit(0)).catch(() => process.exit(1));\n"
    with tempfile.NamedTemporaryFile(
        "w", suffix=".mjs", delete=False, encoding="utf-8", dir=FRONTEND_DIR,
    ) as tmp:
        tmp.write(probe)
        tmp_path = tmp.name
    try:
        result = subprocess.run(
            ["node", tmp_path],
            cwd=FRONTEND_DIR,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    finally:
        os.unlink(tmp_path)
    return result.returncode == 0


def _run_frontend_node(script):
    """在 frontend 目录跑 node（@vue/compiler-sfc 只能从这里解析）。"""
    return _run_node(script, cwd=FRONTEND_DIR)


def _tab_data():
    script = (
        "import {createTabSections} from " + repr(TAB_FIELDS_JS) + ";\n"
        "const options = new Proxy({cloud_drive: ''}, { get: (t, k) => (k in t ? t[k] : []) });\n"
        "const tabs = createTabSections(options, {});\n"
        "const drive = tabs.find((s) => s.value === 'drive');\n"
        "console.log(JSON.stringify({driveTitles: drive.groups.map((g) => g.title)}));\n"
    )
    return _run_node(script)


def _organize_field_data():
    """跑真实 createOrganizeSection，返回定时整理组各字段的 show/disabled 实测值。"""
    script = (
        "import {createOrganizeSection} from " + repr(ORGANIZE_FIELDS_JS) + ";\n"
        "const section = createOrganizeSection();\n"
        "const group = section.groups.find((g) => g.title === '定时整理');\n"
        "const out = {};\n"
        "for (const f of group.fields) {\n"
        "  out[f.key] = {\n"
        "    type: f.type, def: f.default ?? null, min: f.min ?? null, max: f.max ?? null,\n"
        "    hasShow: 'show' in f,\n"
        "    showOff: typeof f.show === 'function' ? f.show({organize_schedule_enabled: false}) : null,\n"
        "    showOn: typeof f.show === 'function' ? f.show({organize_schedule_enabled: true}) : null,\n"
        "    hasDisabled: typeof f.disabled === 'function',\n"
        "    disabledOff: typeof f.disabled === 'function' ? f.disabled({organize_schedule_enabled: false}) : null,\n"
        "    disabledOn: typeof f.disabled === 'function' ? f.disabled({organize_schedule_enabled: true}) : null,\n"
        "  };\n"
        "}\n"
        "console.log(JSON.stringify(out));\n"
    )
    return _run_node(script)


class TestDriveTestGroupLocation(unittest.TestCase):
    """第 1 项：驱动测试组在驱动页签，不在设置网盘管理列表——位置不对，不是回归。"""

    def test_drive_tab_still_mounted_in_workbench_drive_pane(self):
        workbench = _read(WORKBENCH)
        pane = re.search(
            r"<div v-show=\"mainTab === 'drive'\".*?</div>\s*</div>",
            workbench,
            flags=re.DOTALL,
        )
        self.assertIsNotNone(pane, "工作台应有 mainTab === 'drive' 的 pane")
        self.assertIn("<DriveTab", pane.group(0), "驱动 pane 应挂载 DriveTab")
        self.assertIn("网盘驱动", pane.group(0))

    def test_drive_test_group_unconditional_in_drive_tab(self):
        template = _template(_read(DRIVE_TAB))
        # 3.9.8：最后一组“驱动测试”是原型 .sgroup/.srow（<h3>驱动测试</h3> +
        # 测试驱动按钮），不再是 AppleSettingsGroup 组件。
        self.assertIn("<h3>驱动测试</h3>", template, "DriveTab 应有“驱动测试”组")
        pos = template.index("<h3>驱动测试</h3>")
        start = template.rindex('<div class="sgroup">', 0, pos)
        block = template[start:pos]
        # 组标签本身不带 v-if / v-show：不是被条件隐藏，是常渲染。
        self.assertNotIn("v-if", block)
        self.assertNotIn("v-show", block)
        self.assertIn("测试驱动", template, "组内应有“测试驱动”按钮")

    def test_drive_test_group_absent_from_settings_drive_list_by_design(self):
        data = _tab_data()
        self.assertNotIn(
            "驱动测试", data["driveTitles"],
            "设置网盘管理列表（tabFields drive sources）本就不含“驱动测试”组",
        )
        tab_fields = _read(TAB_FIELDS_JS)
        self.assertIn(
            "驱动测试无独立后端端点，由 DriveTab",
            tab_fields,
            "tabFields 应写明驱动测试由 DriveTab 覆盖，不在设置列表重复",
        )


class TestDownloadSheetState(unittest.TestCase):
    """第 2 项：115 行点击 → openDriveSheet → 凭证弹层 → 扫码占位图，整条链通。"""

    def test_sheet_refs_are_real_setup_bindings(self):
        # 关键断言：compileScript 的 bindings 里必须有这两个名字。
        # 3.9.1/3.9.2 的坏状态下模板与脚本里到处是 sheetDrive /
        # sheetVisible 字面量，但 bindings 里没有——点击即 ReferenceError。
        # CI 不装前端依赖时跳过（由 test_sheet_refs_declared_as_refs 兜底）。
        if not _compiler_sfc_available():
            self.skipTest("@vue/compiler-sfc 未安装（CI 未装前端依赖）")
        script = (
            "import { parse, compileScript } from '@vue/compiler-sfc';\n"
            "import fs from 'node:fs';\n"
            "const src = fs.readFileSync(" + repr(TRANSFER_PAGE) + ", 'utf-8');\n"
            "const { descriptor } = parse(src, { filename: 'DownloadTransferPage.vue' });\n"
            "const { bindings } = compileScript(descriptor, { id: 'csx-393-test' });\n"
            "console.log(JSON.stringify({\n"
            "  sheetDrive: 'sheetDrive' in bindings,\n"
            "  sheetVisible: 'sheetVisible' in bindings,\n"
            "  openDriveSheet: 'openDriveSheet' in bindings,\n"
            "  sheetQrSvg: 'sheetQrSvg' in bindings,\n"
            "}));\n"
        )
        bindings = _run_frontend_node(script)
        self.assertTrue(bindings["sheetDrive"], "sheetDrive 必须是 setup 绑定")
        self.assertTrue(bindings["sheetVisible"], "sheetVisible 必须是 setup 绑定")
        self.assertTrue(bindings["openDriveSheet"], "openDriveSheet 必须是 setup 绑定")
        self.assertTrue(bindings["sheetQrSvg"], "sheetQrSvg 必须是 setup 绑定")

    def test_sheet_refs_declared_as_refs(self):
        script = _script(_read(TRANSFER_PAGE))
        self.assertRegex(script, r"const sheetVisible = ref\(false\)")
        self.assertRegex(script, r"const sheetDrive = ref\(null\)")

    def test_drive_row_click_opens_sheet(self):
        source = _read(TRANSFER_PAGE)
        template = _template(source)
        # 115 行在“下载支持的网盘”组里，且该组行带点击处理。
        group_pos = template.index("下载支持的网盘")
        click_pos = template.index('@click="openDriveSheet(drive.value)"')
        self.assertLess(group_pos, click_pos, "点击处理应在“下载支持的网盘”组内")
        script = _script(source)
        open_fn = re.search(
            r"function openDriveSheet\(value\) \{(.*?)\n\}",
            script, flags=re.DOTALL,
        )
        self.assertIsNotNone(open_fn, "应定义 openDriveSheet")
        body = open_fn.group(1)
        self.assertIn("sheetDrive.value =", body, "打开时应先选中该盘")
        self.assertIn("drives.value.find", body, "应按 value 在 drives 里找该盘")
        self.assertIn("sheetVisible.value = true", body, "选中后应打开弹层")

    def test_sheet_dialog_renders_qr_placeholder(self):
        source = _read(TRANSFER_PAGE)
        template = _template(source)
        # 3.9.8：凭证弹层是原型 SHEET（Teleport + .overlay/.sheet，非 v-dialog），
        # 由 sheetVisible && sheetDrive 控制。
        self.assertIn('v-if="sheetVisible && sheetDrive"', template, "弹层应由 sheetVisible/sheetDrive 控制")
        self.assertIn('<div class="sheet wide" role="dialog"', template, "弹层应是原型 SHEET")
        self.assertNotIn("<v-dialog", template, "3.9.8 已不用 v-dialog")
        self.assertNotIn("<v-card", template, "3.9.8 已不用 v-card")
        dialog_pos = template.index('v-if="sheetVisible && sheetDrive"')
        qr_pos = template.index('v-html="sheetQrSvg"')
        self.assertLess(dialog_pos, qr_pos, "扫码占位图应在凭证弹层内")
        self.assertIn("sheetQrSvg", template, "占位图应由 sheetQrSvg 渲染")
        # 占位 svg 本身由脚本里的 qrPlaceholderSvg 生成（带定位方块），
        # 不是模板里的静态 svg。
        self.assertIn(
            'aria-label="二维码占位图"', _script(source),
            "qrPlaceholderSvg 应生成带“二维码占位图”标记的占位 svg",
        )
        # 115 行确实存在：DRIVES 里有 115，行才能被点开。
        self.assertRegex(
            _script(source),
            r"value: \"115\",\s*\n\s*title: \"115网盘\"",
            "DRIVES 应含 115 行",
        )


class TestOrganizeIntervalAlwaysRendered(unittest.TestCase):
    """第 3 项：开关关时设置列表的间隔字段仍在，且为禁用态。"""

    def test_interval_field_present_and_disabled_when_switch_off(self):
        data = _organize_field_data()
        interval = data["organize_schedule_interval_hours"]
        self.assertEqual(interval["type"], "number")
        self.assertEqual(interval["def"], 24, "默认值仍是 24，不改")
        self.assertEqual(interval["min"], 1)
        self.assertEqual(interval["max"], 168)
        self.assertFalse(interval["hasShow"], "间隔字段不应再有 show 条件（否则开关关时直接消失）")
        self.assertTrue(interval["hasDisabled"], "间隔字段应有 disabled 函数")
        self.assertTrue(interval["disabledOff"], "开关关时应禁用")
        self.assertFalse(interval["disabledOn"], "开关开时应可用")

    def test_sibling_fields_visibility_unchanged(self):
        data = _organize_field_data()
        # 3.9.6 P0-8：auto_execute / notify 与间隔字段同款——show 改 disabled，
        # 开关关时仍在工作台可见（置灰），否则 Howard 现存值（定时未勾选）
        # 下它们直接消失，P0-8 等于没修。
        for key in ("organize_schedule_auto_execute", "organize_schedule_notify"):
            self.assertFalse(data[key]["hasShow"], f"{key} 不应再有 show 条件（否则开关关时直接消失）")
            self.assertTrue(data[key]["hasDisabled"], f"{key} 应有 disabled 函数")
            self.assertTrue(data[key]["disabledOff"], f"{key} 开关关时应禁用")
            self.assertFalse(data[key]["disabledOn"], f"{key} 开关开时应可用")

    def test_number_branch_wires_disabled_in_renderer(self):
        # 只改字段定义不够：ConfigSection 的 number 分支此前是唯一没接
        # :disabled 的分支，字段的 disabled 会被静默忽略。
        # 3.9.8：number 分支是原生 input（.num-wrap 内），仍接 :disabled。
        source = _read(CONFIG_SECTION)
        number_branch = re.search(
            r"<div v-else-if=\"field\.type === 'number'\" class=\"num-wrap\">(.*?)</div>",
            source, flags=re.DOTALL,
        )
        self.assertIsNotNone(number_branch, "ConfigSection 应有 number 分支")
        self.assertIn(
            ':disabled="Boolean(field.disabled?.(config))"',
            number_branch.group(1),
            "number 分支应与 switch/select 分支一样接 field.disabled",
        )

    def test_organize_workbench_interval_matches(self):
        # 与整理台行为一致的另一半：整理台间隔框常渲染、开关关时只禁用。
        template = _template(_read(ORGANIZE_WORKBENCH))
        self.assertIn("organize_schedule_interval_hours", template)
        self.assertIn(
            ':disabled="!config.organize_schedule_enabled"',
            template,
            "整理台间隔框开关关时应为禁用态（本项的对齐基准）",
        )


if __name__ == "__main__":
    unittest.main()
