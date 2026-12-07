"""3.9.2 跟进修复——订阅管理顶部 4 页 + 搜索顺序小换位核实。

第 1 项（订阅管理顶部 4 页）：3.9.1 只在设置弹窗 Config.vue 里加了
订阅同步 segbar，工作台订阅页签（SubscribeTab.vue）没有，真机打开
订阅管理页看不到 4 页切换。本文件断言：
- 4 页定义只有一份（tabFields.js 的 SUBSCRIBE_SYNC_SUBVIEWS），
  设置弹窗与工作台订阅页签共用，不两处手抄；
- 工作台订阅页签挂 segbar（默认订阅管理），4 页内容复用现有组件：
  管理/榜单走 subscribeSyncSubSections 切片，搜索渠道走
  SearchChannelsPage，下载转存走 DownloadTransferPage + 下载页签分组；
- 工作台接线：两个 section 透传、去频道监控、标题跟子页走。

第 5 项（搜索顺序小换位）：真机实测 115/夸克/123/…，原型为
115/123/夸克/…。本文件沿渲染链核实，不改代码：
- 后端 RESOURCE_TYPE_ORDER / resource_type_catalog() 是原型顺序；
- configured_resource_types() 保持输入顺序、不重排；
- 前端 orderedTypes = 已保存顺序在前、其余按目录顺序在后；
- 用真实默认配置值跑这条链，磁力落在第 6 位——与真机实测的第 11 位
  对不上，因此换位只能来自 Howard 机器上已保存的
  resource_type_order 配置值，不是代码默认值或某段代码在重排。
  结论：不改代码；要改回原型顺序只需在搜索顺序页把 123 拖回第 2 位
  后保存（或由 Howard 定是否清掉已保存值）。
"""

import importlib.util
import json
import os
import re
import subprocess
import tempfile
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(REPO_ROOT, "frontend", "cloudsubscribex", "src")
TABS_DIR = os.path.join(SRC, "components", "tabs")
CONFIG_DIR = os.path.join(SRC, "components", "config")
TAB_FIELDS_JS = os.path.join(SRC, "config", "tabFields.js")
CONFIG_VUE = os.path.join(SRC, "components", "Config.vue")
WORKBENCH = os.path.join(SRC, "components", "PluginWorkbench.vue")
SUBSCRIBE_TAB = os.path.join(TABS_DIR, "SubscribeTab.vue")
SEARCH_TAB = os.path.join(TABS_DIR, "SearchTab.vue")
DOWNLOAD_TAB = os.path.join(TABS_DIR, "DownloadTab.vue")
CHANNELS_PAGE = os.path.join(CONFIG_DIR, "SearchChannelsPage.vue")
SEARCH_TYPES_PY = os.path.join(
    REPO_ROOT, "plugins.v3", "cloudsubscribex", "domain", "types.py"
)
PLUGIN_CONFIG_PY = os.path.join(
    REPO_ROOT, "plugins.v3", "cloudsubscribex", "core", "config.py"
)

# 复刻原型搜索顺序（后端 search/types.py 的 RESOURCE_TYPE_ORDER，
# 测试里再与真实后端值逐项比对一次，不只信这份字面量）。
CONTRACT_ORDER = [
    "115", "123", "quark", "alipan", "baidu", "uc",
    "tianyi", "yun139", "guangya", "xunlei", "magnet", "ed2k",
]
CONTRACT_ENABLED = ["115", "123", "quark", "alipan", "baidu", "magnet"]
# 21:13 真机实测的搜索顺序（前两项换位，磁力第 11 位、电驴第 12 位）。
REAL_MACHINE_ORDER = [
    "115", "quark", "123", "alipan", "baidu", "uc",
    "tianyi", "yun139", "guangya", "xunlei", "magnet", "ed2k",
]
# 原型订阅同步 4 子页（csx-fu-ke-yuan-xing.html 约 848–1000 行）。
CONTRACT_SUBVIEWS = [
    ("manage", "订阅管理", "mdi-format-list-bulleted"),
    ("rank", "榜单自动订阅", "mdi-trophy-outline"),
    ("channels", "搜索渠道", "mdi-magnify"),
    ("transfer", "下载转存", "mdi-cloud-download-outline"),
]
MANAGE_GROUP_TITLES = [
    "订阅接管", "接管设置", "订阅行为", "订阅范围", "选源与跳过", "提供方",
]


def _read(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def _load_search_types():
    """直载真实 search/types.py（纯标准库，无宿主依赖）。"""
    spec = importlib.util.spec_from_file_location("csx_search_types_392", SEARCH_TYPES_PY)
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


class TestSubscribeSyncSubViewsShared(unittest.TestCase):
    """4 页定义只有一份，两处共用。"""

    def test_shared_subviews_match_prototype(self):
        script = (
            "import {SUBSCRIBE_SYNC_SUBVIEWS} from " + repr(TAB_FIELDS_JS) + ";\n"
            "console.log(JSON.stringify(SUBSCRIBE_SYNC_SUBVIEWS));\n"
        )
        data = _run_node(script)
        self.assertEqual(
            [(item["value"], item["label"], item["icon"]) for item in data],
            CONTRACT_SUBVIEWS,
        )
        self.assertEqual(data[0]["value"], "manage", "默认页为订阅管理")

    def test_config_uses_shared_subviews_not_local_copy(self):
        config = _read(CONFIG_VUE)
        self.assertIn("SUBSCRIBE_SYNC_SUBVIEWS", config)
        # 3.9.7 P1-10：segbar 通用化——:items 绑 currentSubViews 计算属性；
        # 订阅同步时它返回共用的 SUBSCRIBE_SYNC_SUBVIEWS（仍无本地手抄）。
        self.assertIn(':items="currentSubViews"', config)
        self.assertIn(
            'if (currentSection.value?.value === "subscribe-sync") return SUBSCRIBE_SYNC_SUBVIEWS',
            config,
        )
        self.assertNotIn("const CONFIG_SUBVIEWS", config)
        # 仍不得出现 "subscribe" 字面量（见
        # tests/test_config_settings_ui_1_10_5.py）。
        self.assertNotIn('"subscribe"', config)

    def test_subscribe_tab_uses_shared_subviews(self):
        tab = _read(SUBSCRIBE_TAB)
        self.assertIn("SUBSCRIBE_SYNC_SUBVIEWS", tab)
        # 3.9.8：segbar 是原生 .seg 按钮组（v-for 直接遍历共用定义，
        # 不再是 :items 绑定的分段控件）。
        self.assertIn('v-for="item in SUBSCRIBE_SYNC_SUBVIEWS"', tab)
        self.assertIn("subscribeSyncSubSections", tab)


class TestWorkbenchSubscribeSegbar(unittest.TestCase):
    """工作台订阅页签挂 segbar，4 页内容复用现有组件。"""

    def test_segbars_mounted_with_manage_default(self):
        tab = _read(SUBSCRIBE_TAB)
        # 3.9.8：segbar 是原型 .seg 原生按钮组（role=tablist），不再是
        # AppleSegmentedControl；切换是 @click 赋值，不是 v-model。
        #（文件头注释仍提旧组件名，只查模板部分。）
        template = re.sub(r"<!--.*?-->", "", tab.split("<script")[0], flags=re.DOTALL)
        self.assertNotIn("AppleSegmentedControl", template)
        self.assertIn('<div class="seg" role="tablist">', tab)
        self.assertIn('@click="subView = item.value"', tab)
        self.assertIn(':class="{ active: subView === item.value }"', tab)
        self.assertIn('const subView = ref("manage")', tab)
        self.assertIn('class="segbar"', tab)

    def test_manage_and_rank_reuse_slices(self):
        tab = _read(SUBSCRIBE_TAB)
        self.assertIn("subscribeSyncSubSections", tab)
        self.assertIn("subSections.value.rank", tab)
        self.assertIn("subSections.value.manage", tab)
        self.assertIn("v-if=\"subView === 'manage' || subView === 'rank'\"", tab)
        self.assertIn(":section=\"subSection\"", tab)

    def test_channels_reuses_search_channels_page(self):
        tab = _read(SUBSCRIBE_TAB)
        search = _read(SEARCH_TAB)
        self.assertIn("<SearchChannelsPage", tab)
        self.assertIn(":section=\"searchSection\"", tab)
        self.assertIn("v-else-if=\"subView === 'channels'\"", tab)
        self.assertIn("<TabSaveBar", tab)
        # 与搜索页签同一套接线（扫码/源测试/榜单测试/HDHive 走设置页提示）。
        for snippet in (
            "@scan=\"tabHandlers.settingsNotice('scan')\"",
            "@test-source=\"tabHandlers.settingsNotice('test-source')\"",
            "@goto-tg-monitor=\"emit('goto-tg-monitor')\"",
        ):
            self.assertIn(snippet, tab, f"搜索渠道页缺少接线：{snippet}")
            self.assertIn(snippet, search, f"搜索页签缺少接线：{snippet}")

    def test_transfer_reuses_download_transfer_page(self):
        tab = _read(SUBSCRIBE_TAB)
        download = _read(DOWNLOAD_TAB)
        self.assertIn("<DownloadTransferPage", tab)
        self.assertIn("v-else-if=\"subView === 'transfer'\"", tab)
        self.assertIn(":section=\"downloadSection\"", tab)
        for snippet in (
            "@scan=\"tabHandlers.settingsNotice('scan')\"",
            "@notify=\"tabHandlers.notify\"",
        ):
            self.assertIn(snippet, tab, f"下载转存页缺少接线：{snippet}")
            self.assertIn(snippet, download, f"下载页签缺少接线：{snippet}")

    def test_workbench_wiring(self):
        workbench = _read(WORKBENCH)
        self.assertIn(":search-section=\"tabSection('search')\"", workbench)
        self.assertIn(":download-section=\"tabSection('download')\"", workbench)
        self.assertIn("@goto-tg-monitor=\"mainTab = 'channels'\"", workbench)
        # 3.9.2：工作台 pane 标题固定“订阅管理”（七页签标题统一 4 字），
        # 不跟 segbar 子页走；子页名由 segbar 选中态与组内小标题标示。
        self.assertIn('<h2 class="pane-nav-title">订阅管理</h2>', workbench)
        self.assertNotIn("subscribeTitle", workbench)
        self.assertNotIn("sub-view-change", workbench)
        tab = _read(SUBSCRIBE_TAB)
        self.assertNotIn("sub-view-change", tab)

    def test_slices_match_config_dialog(self):
        """工作台与设置弹窗的管理/榜单切片是同一函数、同一结果。"""
        script = (
            "import {createTabSections, subscribeSyncSubSections} from " + repr(TAB_FIELDS_JS) + ";\n"
            "const options = new Proxy({cloud_drive: ''}, { get: (t, k) => (k in t ? t[k] : []) });\n"
            "const sub = subscribeSyncSubSections(createTabSections(options, {}));\n"
            "console.log(JSON.stringify({manage: sub.manage.groups.map((g) => g.title), "
            "rankGroups: sub.rank.groups.length, "
            "manageKeys: sub.manage.groups.flatMap((g) => g.fields.map((f) => f.key)).length, "
            "rankKeys: sub.rank.groups.flatMap((g) => g.fields.map((f) => f.key)).length}));\n"
        )
        data = _run_node(script)
        self.assertEqual(data["manage"], MANAGE_GROUP_TITLES)
        # 3.9.7 P1-14/P1-16：洗版 4 组移出订阅页签（rank 27→24），
        # 榜单自动订阅组单拆（已在 rank 内，组数不变）；rank 键 91→80。
        self.assertEqual(data["rankGroups"], 24)
        self.assertEqual(data["manageKeys"], 22)
        self.assertEqual(data["rankKeys"], 80)


class TestSearchOrderSwapSource(unittest.TestCase):
    """搜索顺序换位来源核实：代码默认值与渲染链都不重排。"""

    def test_backend_order_is_prototype_order(self):
        types = _load_search_types()
        self.assertEqual(list(types.RESOURCE_TYPE_ORDER), CONTRACT_ORDER)
        self.assertEqual(list(types.DEFAULT_ENABLED_RESOURCE_TYPES), CONTRACT_ENABLED)
        catalog = types.resource_type_catalog()
        self.assertEqual([item["value"] for item in catalog[:12]], CONTRACT_ORDER)

    def test_configured_resource_types_preserves_input_order(self):
        types = _load_search_types()
        # 输入夸克在前就原样返回夸克在前；输入原型顺序就原样返回原型顺序。
        self.assertEqual(
            types.configured_resource_types(REAL_MACHINE_ORDER), REAL_MACHINE_ORDER
        )
        self.assertEqual(
            types.configured_resource_types(CONTRACT_ORDER), CONTRACT_ORDER
        )
        # 空配置退回全部支持类型，且是原型顺序。
        self.assertEqual(types.configured_resource_types([]), CONTRACT_ORDER)
        self.assertEqual(types.configured_resource_types(None), CONTRACT_ORDER)

    def test_no_code_default_puts_quark_before_123(self):
        types = _load_search_types()
        for name in ("RESOURCE_TYPE_ORDER", "DEFAULT_ENABLED_RESOURCE_TYPES"):
            values = list(getattr(types, name))
            self.assertLess(
                values.index("123"), values.index("quark"),
                f"{name} 里 123 应在夸克之前",
            )
        config_py = _read(PLUGIN_CONFIG_PY)
        match = re.search(
            r'"resource_type_order":\s*\[([^\]]+)\]', config_py
        )
        self.assertIsNotNone(match, "core/config.py 缺少默认 resource_type_order")
        default = re.findall(r'"([^"]+)"', match.group(1))
        self.assertEqual(default, CONTRACT_ENABLED)
        self.assertLess(default.index("123"), default.index("quark"))

    def test_render_chain_with_code_defaults_cannot_produce_real_machine_order(self):
        """用真实默认配置值跑前端 orderedTypes 算法，磁力落在第 6 位。

        前端 SearchChannelsPage.vue 的 orderedTypes：已保存顺序在前
        （head），其余按目录顺序在后（tail）。代码默认值只有 6 项，
        显示顺序应为 115/123/夸克/阿里/百度/磁力/UC/…——与真机实测
        （磁力第 11 位）对不上；只有已保存的 12 项顺序本身是
        115/夸克/123/… 时才会显示成真机那样。因此换位来自已保存的
        配置值，不是代码。
        """
        page = _read(CHANNELS_PAGE)
        # 渲染链形状是真实代码里的，不是测试里编的。
        self.assertIn("const head = enabledOrder.value.map((v) => byValue.get(v)).filter(Boolean)", page)
        self.assertIn("const tail = allTypes.value.filter((t) => !enabled.has(t.value))", page)
        self.assertIn("return [...head, ...tail]", page)
        # 真实兜底表（后端未下发时用它）：原型顺序。
        match = re.search(
            r"const FALLBACK_TYPES = \[(.*?)\n\]",
            page,
            flags=re.DOTALL,
        )
        self.assertIsNotNone(match, "缺少 FALLBACK_TYPES")
        fallback = re.findall(r'value: "([^"]+)"', match.group(1))
        self.assertEqual(fallback, CONTRACT_ORDER)
        # 真实默认配置值（core/config.py）。
        config_py = _read(PLUGIN_CONFIG_PY)
        default = re.findall(
            r'"([^"]+)"',
            re.search(r'"resource_type_order":\s*\[([^\]]+)\]', config_py).group(1),
        )
        # 按 orderedTypes 算法跑一遍。
        enabled = set(default)
        by_value = {value: value for value in fallback}
        head = [by_value[v] for v in default if v in by_value]
        tail = [value for value in fallback if value not in enabled]
        displayed = head + tail
        self.assertEqual(
            displayed,
            ["115", "123", "quark", "alipan", "baidu", "magnet",
             "uc", "tianyi", "yun139", "guangya", "xunlei", "ed2k"],
        )
        self.assertEqual(displayed.index("magnet"), 5, "代码默认值下磁力是第 6 位")
        self.assertNotEqual(displayed, REAL_MACHINE_ORDER)
        # 反向验证：已保存值是真机顺序时，算法确实复现真机显示。
        enabled_real = set(REAL_MACHINE_ORDER)
        head_real = [v for v in REAL_MACHINE_ORDER if v in by_value]
        tail_real = [v for v in fallback if v not in enabled_real]
        self.assertEqual(head_real + tail_real, REAL_MACHINE_ORDER)


if __name__ == "__main__":
    unittest.main()
