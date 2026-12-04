"""3.9.2 跟进修复——驱动上传 4 组默认展开 + 扫码占位图核实（真实数据断言）。

第 3 项（驱动上传 4 组默认全展开）：21:13 真机驱动页上传引擎/
上传调参展开、熔断与退避/上传代理收起。根因不是默认折叠，是旧折叠
记忆：3.9.1 去掉“高级 · ”前缀并取消 defaultCollapsed，但
ConfigSection 的折叠记忆按分组标题存在 localStorage
（csx-config-expanded-groups:drive），改名后旧标题对不上新标题，
存过的展开状态就丢了。本文件断言：
- node 跑真实 createTabSections / createConfigSections：驱动页签与
  设置弹窗网盘管理的 4 组都是原名、无 defaultCollapsed（代码默认
  就是展开；另用 3.9.0 工作树对照：4 组当时全是“高级 · X”+
  defaultCollapsed，见手工核实记录，不在测试里硬编旧版本号）。
- ConfigSection.vue 里真实的 migrateDriveUploadGroups 函数源码
  （从文件抽出、在 node 里原样执行，不重写逻辑自证）：3.9.0 时代
  的旧记忆（含“高级 · 上传引擎”等）与 3.9.1 时代的旧记忆（只有
  前两组原名）两种存量下，迁移后 4 组全展开、旧标题清掉、标记写进
  同一条折叠记忆（不另开 localStorage 键）；标记打过后再次 seed
  不再覆盖（用户手动折叠照常记忆）；非驱动 section 不触发迁移。

第 4 项（扫码占位图——只核实，不改代码）：3.9.1 移植的原型 SVG
占位图挂在 DownloadTransferPage.vue 的网盘凭证 SHEET 里（打开
弹层即见，与点不点扫码按钮无关）；驱动页 115“扫码登录”按钮按
设计只给提示（TabConfigSection 把 @scan 交给 settingsNotice，
文案“扫码登录请在设置页完成”）；真码在设置弹窗的 QrCodeDialog
里（openQrCode）。本文件只断言这条链路的位置，不改实现。
"""

import json
import os
import re
import subprocess
import tempfile
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(REPO_ROOT, "frontend", "cloudsubscribex", "src")
CONFIG_DIR = os.path.join(SRC, "components", "config")
TABS_DIR = os.path.join(SRC, "components", "tabs")
TAB_FIELDS_JS = os.path.join(SRC, "config", "tabFields.js")
FIELDS_JS = os.path.join(SRC, "config", "fields.js")
CONFIG_SECTION = os.path.join(CONFIG_DIR, "ConfigSection.vue")
TRANSFER_PAGE = os.path.join(CONFIG_DIR, "DownloadTransferPage.vue")
TAB_CONFIG_SECTION = os.path.join(TABS_DIR, "TabConfigSection.vue")
CONFIG_VUE = os.path.join(SRC, "components", "Config.vue")
WORKBENCH = os.path.join(SRC, "components", "PluginWorkbench.vue")
DRIVE_TAB = os.path.join(TABS_DIR, "DriveTab.vue")
DOWNLOAD_TAB = os.path.join(TABS_DIR, "DownloadTab.vue")
QR_DIALOG = os.path.join(SRC, "components", "dialogs", "QrCodeDialog.vue")
P115_DEFINITION = os.path.join(
    REPO_ROOT, "plugins.v3", "cloudsubscribex", "drive", "p115", "definition.py"
)

DRIVE_UPLOAD_TITLES = ["上传引擎", "上传调参", "熔断与退避", "上传代理"]


def _read(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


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
        )
    finally:
        os.unlink(tmp_path)
    assert result.returncode == 0, f"node 失败：{result.stderr.strip()}"
    return json.loads(result.stdout.strip().splitlines()[-1])


def _drive_section_groups():
    """node 跑真实 createTabSections + createConfigSections，取驱动两面的分组。"""
    script = (
        "import {createTabSections} from " + repr(TAB_FIELDS_JS) + ";\n"
        "import {createConfigSections} from " + repr(FIELDS_JS) + ";\n"
        "const options = new Proxy({cloud_drive: ''}, { get: (t, k) => (k in t ? t[k] : []) });\n"
        "const tab = createTabSections(options, {}).find((s) => s.value === 'drive');\n"
        "const mgmt = createConfigSections(options, {}).find((s) => s.value === 'drive-mgmt');\n"
        "const pick = (s) => (s.groups || []).map((g) => ({title: g.title, "
        "defaultCollapsed: g.defaultCollapsed ?? null, fields: g.fields.length}));\n"
        "console.log(JSON.stringify({tab: pick(tab), mgmt: pick(mgmt)}));\n"
    )
    return _run_node(script)


def _extract_migration_source():
    """从 ConfigSection.vue 抽出迁移相关的真实源码（常量 + 函数），供 node 原样执行。"""
    source = _read(CONFIG_SECTION)
    consts = []
    for name in (
        "DRIVE_UPLOAD_GROUP_TITLES",
        "DRIVE_UPLOAD_GROUP_SECTIONS",
        "DRIVE_UPLOAD_MIGRATION_MARKER",
    ):
        # 注意：.vue 里这些 const 声明没有分号，结尾不要硬要 `;`，
        # 否则 `\[.*?\]` 会越过本行去找远处的 `];`（曾抽出 3600 字符）。
        match = re.search(
            r"const " + name + r" = (\[.*?\]|\".*?\")", source, flags=re.DOTALL
        )
        assert match is not None, f"ConfigSection.vue 缺少 {name}"
        consts.append(f"const {name} = {match.group(1)};")
    start = source.index("function migrateDriveUploadGroups(next) {")
    # 该函数后紧跟 groupFoldStorageKey（函数内有模板字符串，数括号
    # 会误判，直接按下一顶层函数切分）。
    end = source.index("\nfunction groupFoldStorageKey()", start)
    return "\n".join(consts) + "\n" + source[start:end]


class TestDriveUploadGroupsDefaultExpanded(unittest.TestCase):
    """第 3 项：驱动上传 4 组默认展开（真实分组数据）。"""

    def test_drive_tab_four_groups_plain_titles_no_default_collapsed(self):
        data = _drive_section_groups()
        titles = [g["title"] for g in data["tab"]]
        for title in DRIVE_UPLOAD_TITLES:
            self.assertIn(title, titles, f"驱动页签缺少分组：{title}")
        for group in data["tab"]:
            if group["title"] in DRIVE_UPLOAD_TITLES:
                self.assertIsNone(
                    group["defaultCollapsed"],
                    f"分组 {group['title']} 不应有 defaultCollapsed，"
                    "否则代码默认就是收起",
                )
        self.assertEqual(
            [g["fields"] for g in data["tab"] if g["title"] in DRIVE_UPLOAD_TITLES],
            [4, 5, 5, 3],
            "4 组字段数应与 3.9.1 一致（引擎 4 / 调参 5 / 熔断 5 / 代理 3）",
        )
        self.assertEqual(
            [t for t in titles if t.startswith("高级 · ")],
            [],
            "驱动页签不应再有“高级 · ”前缀分组",
        )

    def test_drive_mgmt_settings_same_four_groups(self):
        data = _drive_section_groups()
        titles = [g["title"] for g in data["mgmt"]]
        for title in DRIVE_UPLOAD_TITLES:
            self.assertIn(title, titles, f"设置弹窗网盘管理缺少分组：{title}")
        for group in data["mgmt"]:
            if group["title"] in DRIVE_UPLOAD_TITLES:
                self.assertIsNone(
                    group["defaultCollapsed"], f"设置弹窗分组 {group['title']} 不应默认折叠"
                )

    def test_migration_source_matches_real_group_titles(self):
        """迁移常量里的 4 个标题必须与真实分组标题逐字一致（不对 mock 自证）。"""
        source = _read(CONFIG_SECTION)
        match = re.search(
            r"const DRIVE_UPLOAD_GROUP_TITLES = \[(.*?)\]", source, flags=re.DOTALL
        )
        self.assertIsNotNone(match, "缺少 DRIVE_UPLOAD_GROUP_TITLES")
        titles = re.findall(r'"([^"]+)"', match.group(1))
        self.assertEqual(titles, DRIVE_UPLOAD_TITLES)
        data = _drive_section_groups()
        tab_titles = [g["title"] for g in data["tab"]]
        for title in titles:
            self.assertIn(title, tab_titles)

    def test_seed_calls_migration_and_saves(self):
        source = _read(CONFIG_SECTION)
        self.assertIn("const migrated = migrateDriveUploadGroups(next)", source)
        self.assertIn("if (migrated) saveFoldState()", source)
        self.assertIn("DRIVE_UPLOAD_GROUP_SECTIONS", source)
        self.assertIn('"drive", "drive-mgmt"', source)
        # 迁移只针对这 4 组：不得清空整条折叠记忆，也不得改其它组的记忆键。
        self.assertNotIn("localStorage.clear()", source)
        self.assertNotIn("removeItem(groupFoldStorageKey()", source)
        # 手动折叠记忆逻辑原样保留：toggle 后仍存回。
        self.assertIn("function toggleGroup(group)", source)
        self.assertIn("saveFoldState()", source)

    def test_migration_repairs_stale_fold_memory(self):
        """原样执行真实迁移函数：两种存量旧记忆都要修成 4 组全展开，且只迁一次。"""
        migration_source = _extract_migration_source()
        script = (
            migration_source + "\n"
            "import {createTabSections} from " + repr(TAB_FIELDS_JS) + ";\n"
            "const options = new Proxy({cloud_drive: ''}, { get: (t, k) => (k in t ? t[k] : []) });\n"
            "const tab = createTabSections(options, {}).find((s) => s.value === 'drive');\n"
            "const visibleTitles = tab.groups.map((g) => g.title);\n"
            "const store = new Map();\n"
            "const window = { localStorage: {\n"
            "  getItem: (k) => (store.has(k) ? store.get(k) : null),\n"
            "  setItem: (k, v) => store.set(k, v),\n"
            "} };\n"
            "const props = { section: { value: 'drive' } };\n"
            "const visibleGroups = { value: visibleTitles.map((t) => ({ title: t })) };\n"
            "const FOUR = " + json.dumps(DRIVE_UPLOAD_TITLES) + ";\n"
            "const run = (stored) => {\n"
            "  const next = new Set(stored);\n"
            "  const migrated = migrateDriveUploadGroups(next);\n"
            "  return { migrated, expanded: FOUR.every((t) => next.has(t)),\n"
            "    legacyLeft: [...next].filter((t) => FOUR.map((x) => '高级 · ' + x).includes(t)),\n"
            "    titles: [...next] };\n"
            "};\n"
            "// 场景 A：3.9.0 时代旧记忆（高级 · 标题，只展开过前两组）。\n"
            "const a = run(['全局运行', '高级 · 115账号', '高级 · 上传引擎', '高级 · 上传调参']);\n"
            "store.clear(); // 场景 B 是另一台浏览器的存量记忆，标记也要 fresh。\n"
            "// 场景 B：3.9.1 时代旧记忆（21:13 真机状态：前两组原名已展开，后两组缺失）。\n"
            "const b = run(['运行设置', '115账号', '上传引擎', '上传调参']);\n"
            "store.clear(); // 一次性检查也从 fresh 标记开始。\n"
            "// 一次性：迁过后用户手动收起熔断与退避，再 seed 不得重新展开。\n"
            "const next = new Set(['运行设置', '115账号', '上传引擎', '上传调参', '熔断与退避', '上传代理']);\n"
            "migrateDriveUploadGroups(next);\n"
            "next.delete('熔断与退避');\n"
            "const again = migrateDriveUploadGroups(next);\n"
            "// 非驱动 section 不触发迁移。\n"
            "props.section = { value: 'subscribe' };\n"
            "const other = migrateDriveUploadGroups(new Set(['订阅接管']));\n"
            "console.log(JSON.stringify({ a, b,\n"
            "  once: { migratedAgain: again, breakerStillCollapsed: !next.has('熔断与退避') },\n"
            "  otherSectionMigrated: other }));\n"
        )
        data = _run_node(script)
        for name in ("a", "b"):
            self.assertTrue(data[name]["migrated"], f"场景 {name} 应执行迁移")
            self.assertTrue(data[name]["expanded"], f"场景 {name} 迁移后 4 组应全展开")
            self.assertEqual(data[name]["legacyLeft"], [], f"场景 {name} 不应残留这 4 组的旧高级 · 标题")
        self.assertFalse(data["once"]["migratedAgain"], "打过迁移标记后不得再次迁移")
        self.assertTrue(
            data["once"]["breakerStillCollapsed"], "迁过后用户手动收起的组不得被重新展开"
        )
        self.assertFalse(data["otherSectionMigrated"], "非驱动 section 不应触发迁移")


class TestQrPlaceholderLocation(unittest.TestCase):
    """第 4 项：扫码占位图核实——位置与到达路径（只核实，不改代码）。"""

    def test_placeholder_lives_in_download_transfer_credential_sheet(self):
        page = _read(TRANSFER_PAGE)
        # 占位图在凭证 SHEET（原型 .overlay/.sheet，经 openDriveSheet 打开）
        # 里，不在驱动页。
        self.assertIn("qrPlaceholderSvg", page)
        self.assertIn('aria-label="二维码占位图"', page)
        self.assertIn("drive-qr", page)
        self.assertIn('v-html="sheetQrSvg"', page)
        self.assertIn("<h3>扫码登录</h3>", page)
        self.assertIn("openDriveSheet(drive.value)", page)
        # 21×21 种子伪随机格 + 3 个定位方块（原型移植口径）。
        self.assertIn("y < 21", page)
        self.assertIn("x < 21", page)
        self.assertIn("11 + Math.max(index, 0) * 37", page)
        # 到达路径：下载支持的网盘组点行开弹层，弹层内扫码登录组即见占位图。
        self.assertIn("<h3>下载支持的网盘</h3>", page)
        self.assertIn('@click="openDriveSheet(drive.value)"', page)

    def test_drive_tab_scan_button_only_notifies_by_design(self):
        # 驱动页 115 Cookie 字段的扫码按钮来自后端 scan_provider。
        backend = _read(P115_DEFINITION)
        self.assertIn('scan_provider="115"', backend)
        section = _read(CONFIG_SECTION)
        self.assertIn("field.scanProvider", section)
        self.assertIn("@click=\"emit('scan', field.scanProvider)\"", section)
        # 页签内 @scan 只给提示，不挂任何二维码图。
        tab_section = _read(TAB_CONFIG_SECTION)
        self.assertIn("@scan=\"tabHandlers.settingsNotice('scan')\"", tab_section)
        workbench = _read(WORKBENCH)
        # 提示是模板拼接的：label 取自 SETTINGS_NOTICE_LABELS 的 scan 项。
        self.assertIn('scan: "扫码登录"', workbench)
        self.assertIn("`${label}请在设置页完成`", workbench)
        self.assertNotIn("qrPlaceholderSvg", _read(DRIVE_TAB))
        self.assertNotIn("二维码占位图", _read(DRIVE_TAB))

    def test_settings_popup_scan_opens_real_qr_dialog(self):
        # 设置弹窗里扫码走真码 QrCodeDialog（后端下发二维码图片），与占位图是两回事。
        config = _read(CONFIG_VUE)
        self.assertIn('@scan="openQrCode"', config)
        self.assertIn("function openQrCode(provider)", config)
        self.assertIn("qrVisible.value = true", config)
        self.assertIn("QrCodeDialog", config)
        dialog = _read(QR_DIALOG)
        self.assertIn(':src="qrCode"', dialog)
        # 下载转存页签里弹层的扫码按钮同样只提示（DownloadTab 挂载口径）。
        download_tab = _read(DOWNLOAD_TAB)
        self.assertIn("@scan=\"tabHandlers.settingsNotice('scan')\"", download_tab)


if __name__ == "__main__":
    unittest.main()
