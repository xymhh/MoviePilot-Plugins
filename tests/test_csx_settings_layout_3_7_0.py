"""3.7.0：设置页左侧导航 + 右侧选项卡（上游 Config.vue 做法，CSX 叠加层保留）。

现状核查结论（动手前已逐项读过 Config.vue / ConfigSidebar.vue /
ConfigSection.vue / fields.js / tabFields.js 与上游 1.7.14 对照）：
上游的骨架——162px 左侧栏（分组标题 + 图标 + 标题 + 激活 pill）、右侧
只渲染当前激活分组（fade-slide 过渡）、二级 Tab（横向滚动 + 箭头 +
“更多 (N)”下拉）、小屏侧栏变顶部横向滚动条——CSX 在 3.5.0/1.7.108
已全部具备，不是本次重构的增量。本次的真实增量只有三处：

1. 计数徽标等 options 加载完再算：动态字段（签到各渠道开关、搜索源
   开关、驱动 schema 开关）要等后端 ui_options 按 scope 下发后才进
   sections，没加载完就按可见字段算，早期数字会偏小（3.5.1 曾出现
   4→9，早期 4 是未加载完的状态）。3.7.0 用 sectionCountsReady 门控，
   未就绪不渲染徽标，并空闲时后台预拉剩余 scope 让计数尽早齐全。
2. 移动端触摸目标 44px：两行导航按钮（30px/40px）与二级页签（31px/
   “更多”触发器 30px）此前低于下限。
3. 390px 防横向溢出：二级 Tab 下拉菜单按视口限宽、长标题省略。

有意不做的两处（与任务书字面不同，均有既有测试锁死）：
- 不把导航改回上游的 3 组（核心配置/渠道配置/服务通知）：v1.29.5 已
  决定“导航不再用 4 组白名单，6 个任务组直出”，tests/
  test_config_regroup_1_29_5.py 的 TestNavGroups 锁死 7 组名且禁
  止出现旧组名；改回去会造出新失败，且与“保留 6 个任务组”冲突。
- 移动端不改回上游单行平铺：CSX 两行（分组行 + 子项行）是 1.7.108
  为修“横向滑不到、标题被截断、层级丢失”特意做的，仍是顶部横向
  选择器；单行会把这三个问题带回来。

验收红线：6 个任务组 + 常用设置、232 项零丢失（BASELINE_KEYS 与
TASK_COUNTS 直接从 tests/test_csx_settings_upstream_3_5_0.py import，
不另抄一份）、⌘S/⌘K/脏态徽标/搜索、drive tab 17 项不动、七页签
工作台不动、3.6.3–3.6.6 移动端修复不回退（保存条静态 + safe-area、
配置区滚动走外层）。
"""

import importlib.util
import os
import re
import shutil
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FRONTEND = os.path.join(REPO_ROOT, "frontend", "cloudsubscribex")
CONFIG_VUE = os.path.join(FRONTEND, "src", "components", "Config.vue")
SIDEBAR_VUE = os.path.join(
    FRONTEND, "src", "components", "config", "ConfigSidebar.vue"
)
SECTION_VUE = os.path.join(
    FRONTEND, "src", "components", "config", "ConfigSection.vue"
)


def _load_upstream_baseline():
    """复用 3.5.0 测试的基线（232 个 key + 各组计数 + node 组装助手），不另抄一份。"""
    path = os.path.join(
        REPO_ROOT, "tests", "test_csx_settings_upstream_3_5_0.py"
    )
    spec = importlib.util.spec_from_file_location(
        "test_csx_settings_upstream_3_5_0", path
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_UPSTREAM = _load_upstream_baseline()
BASELINE_KEYS = _UPSTREAM.BASELINE_KEYS
TASK_COUNTS = _UPSTREAM.TASK_COUNTS
_run_node = _UPSTREAM._run_node
_sections_script = _UPSTREAM._sections_script


def _read(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def _template(path):
    """只取 <template> 部分：注释里提到的旧类名不算残留。"""
    source = _read(path)
    return source.split("<script", 1)[0]


def _nav_groups_body():
    config = _read(CONFIG_VUE)
    nav = re.search(
        r"const navGroups = computed\(\(\) => \{(.*?)\n\}\);", config, re.S
    )
    assert nav is not None, "Config.vue 缺少 navGroups computed"
    return nav.group(1)


class TestLeftNavStructure(unittest.TestCase):
    def test_nav_is_seven_groups_common_first(self):
        # 3.8.0：常用设置 + 6 个新任务组直出，不用上游 3 组白名单。
        body = _nav_groups_body()
        names = re.findall(r'name: "([^"]+)"', body)
        self.assertEqual(
            names,
            ["常用设置", "基础设置", "订阅同步", "网盘管理", "STRM生成", "其他功能", "系统配置"],
        )
        for value in (
            "common",
            "basic",
            "subscribe-sync",
            "drive-mgmt",
            "strm-gen",
            "other",
            "system",
        ):
            self.assertIn(f'["{value}"]', body)
        for old in ("核心配置", "渠道配置", "服务通知"):
            self.assertNotIn(f'name: "{old}"', body)

    def test_sidebar_renders_groups_items_and_count_chips(self):
        # 3.8.1：桌面端导航改主题 .csx-nav（分组标题 .csx-nav-group-title
        # + 40px 项 .csx-nav-item + pill 计数 .csx-nav-count）；移动端
        # 页签仍用 v-chip 计数；sidebar-active-pill 已删（选中态改
        # .csx-nav-item--active 卡片底 + hair2 边框）。
        template = _template(SIDEBAR_VUE)
        self.assertIn("csx-nav-group-title", template)
        self.assertIn("csx-nav-item", template)
        self.assertIn("csx-nav-count", template)
        self.assertIn("sectionCounts[section.value]", template)
        self.assertIn("<v-chip", template, "移动端页签仍用 v-chip 计数")
        self.assertNotIn("sidebar-active-pill", template)
        self.assertIn('aria-label="配置导航"', template)

    def test_count_chips_gated_on_options_ready(self):
        # 3.7.0：徽标只在该分组 scope 全部加载完后渲染，未就绪不显示。
        template = _template(SIDEBAR_VUE)
        self.assertIn("sectionCountsReady[section.value]", template)
        self.assertEqual(
            template.count("sectionCountsReady[section.value]"),
            2,
            "桌面端与移动端两处计数徽标都要受就绪门控",
        )
        config = _read(CONFIG_VUE)
        self.assertIn(":section-counts-ready=\"sectionCountsReady\"", config)
        self.assertIn("const sectionCountsReady = computed(", config)
        self.assertIn("loadedOptionScopes.value.has(scope)", config)
        self.assertIn("const loadedOptionScopes = ref(new Set())", config)

    def test_remaining_scopes_preloaded_idle(self):
        # 未就绪的分组不能永远等用户点过去才有计数：空闲时后台预拉剩余 scope。
        config = _read(CONFIG_VUE)
        self.assertIn("preloadRemainingScopes", config)
        for scope in ("subscriptions", "notify", "checkin", "drive"):
            self.assertIn(f'"{scope}"', config)
        self.assertIn("requestIdleCallback", config)
        self.assertIn("Promise.allSettled", config)


class TestSingleSectionRendering(unittest.TestCase):
    def test_only_active_section_renders(self):
        template = _template(CONFIG_VUE)
        self.assertIn('<div :key="activeTab" class="config-window-section">', template)
        self.assertIn("<ConfigSection", template)
        # 3.8.0：订阅同步下是三分支互斥渲染——搜索渠道 / 下载转存 /
        # 配置列表（ConfigSection 只在前两者都不命中时渲染）。
        self.assertIn(
            '<SearchChannelsPage\n                  v-if="currentSection?.value === \'subscribe-sync\' && configSubView === \'channels\'"',
            template,
        )
        self.assertIn(
            '<DownloadTransferPage\n                  v-else-if="currentSection?.value === \'subscribe-sync\' && configSubView === \'transfer\'"',
            template,
        )
        self.assertIn('<ConfigSection\n                  v-else-if="currentSection"', template)
        self.assertIn('<transition v-else name="fade-slide" mode="out-in">', template)
        config = _read(CONFIG_VUE)
        self.assertIn("const currentSection = computed(", config)
        self.assertIn("sections.value.find((s) => s.value === activeTab.value)", config)
        self.assertIn('const activeTab = ref("common")', config)

    def test_csx_overlay_kept(self):
        # CSX 叠加层（上游没有）：⌘S 保存、⌘K 搜索、脏态徽标、搜索框。
        config = _read(CONFIG_VUE)
        self.assertIn("handleConfigShortcuts", config)
        self.assertIn('key === "s"', config)
        self.assertIn('key === "k"', config)
        self.assertIn("有未保存修改", config)
        self.assertIn("已同步", config)
        # 3.7.5：搜索框按 115STRM 截图移到侧栏顶部，与 Config.vue 共用 searchQuery。
        self.assertIn(':search-query="searchQuery"', config)
        self.assertIn("function restoreConfig()", config)


class TestMobileLayout(unittest.TestCase):
    def test_mobile_nav_is_horizontal_selector(self):
        # 小屏：左侧栏变顶部单行横滑页签（3.7.7 原型定版）——七个模块
        # 一排胶囊，不换行、超宽左右滑；分组行/子项行两行已并掉。
        template = _template(SIDEBAR_VUE)
        self.assertIn("mobile-nav-tabs", template)
        self.assertNotIn("mobile-nav-groups", template)
        self.assertNotIn("mobile-nav-items", template)
        self.assertNotIn("mobile-group-tab", template)
        sidebar = _read(SIDEBAR_VUE)
        self.assertIn("@media (max-width: 768px)", sidebar)
        mobile = sidebar.split("@media (max-width: 768px)", 1)[1]
        self.assertIn("overflow-x: auto", mobile)
        self.assertIn("flex-wrap: nowrap", mobile)
        self.assertIn("width: 100% !important", mobile)
        config = _read(CONFIG_VUE)
        self.assertIn("flex-direction: column !important", config)

    def test_mobile_touch_targets_44px(self):
        # 3.7.0：移动端触摸目标 44px（导航胶囊、二级页签、“更多”触发器）。
        # 3.7.7：分组 tab 已并入单行横滑页签，不再单独存在。
        sidebar = _read(SIDEBAR_VUE)
        mobile_item = re.search(
            r"\.sidebar-nav-item--mobile \{(.*?)\}", sidebar, re.S
        )
        self.assertIsNotNone(mobile_item)
        self.assertIn("height: 44px;", mobile_item.group(1))
        section = _read(SECTION_VUE)
        subtab_heights = re.findall(
            r"\.subtab-item \{(.*?)\}", section, re.S
        )
        self.assertTrue(
            any("height: 44px;" in block for block in subtab_heights),
            "移动端 .subtab-item 应为 44px",
        )
        trigger_heights = re.findall(
            r"\.subtab-menu-trigger \{(.*?)\}", section, re.S
        )
        self.assertTrue(
            any("height: 44px;" in block for block in trigger_heights),
            "移动端 .subtab-menu-trigger 应为 44px",
        )

    def test_subtab_bar_scrolls_horizontally(self):
        template = _template(SECTION_VUE)
        self.assertIn("subtab-scroll-container", template)
        self.assertIn("subtab-arrow-btn", template)
        self.assertIn("更多 ({{ section.subtabs.length }})", template)
        section = _read(SECTION_VUE)
        self.assertIn("overflow-x: auto", section)
        self.assertIn("scrollBy({left: delta", section)

    def test_no_horizontal_overflow_at_390px(self):
        # 390px：下拉菜单按视口限宽、长标题省略；三文件均无 fixed 定位。
        section = _read(SECTION_VUE)
        self.assertIn("max-width: calc(100vw - 24px);", section)
        title_blocks = re.findall(
            r"\.subtab-dropdown-title \{(.*?)\}", section, re.S
        )
        self.assertTrue(
            any("text-overflow: ellipsis" in block for block in title_blocks)
        )
        for path in (CONFIG_VUE, SIDEBAR_VUE, SECTION_VUE):
            self.assertNotIn(
                "position: fixed", _read(path),
                f"{os.path.basename(path)} 仍有 fixed 定位，可能在窄屏撑出横向滚动",
            )
        sidebar = _read(SIDEBAR_VUE)
        self.assertIn("max-width: 46vw", sidebar)

    def test_save_bar_static_and_outer_scroll_kept(self):
        # 3.6.5/3.6.6 不回退：保存条静态（非 fixed/sticky）、配置区滚动走外层。
        config = _read(CONFIG_VUE)
        actions = re.search(r"\.config-actions \{(.*?)\}", config, re.S)
        self.assertIsNotNone(actions)
        self.assertIn("position: relative", actions.group(1))
        self.assertNotIn("position: sticky", actions.group(1))
        section = _read(SECTION_VUE)
        outer = re.search(
            r"@media \(max-width: 959px\) \{(.*?)\}\n</style>", section, re.S
        )
        self.assertIsNotNone(outer, "缺少 3.6.5 配置区走外层滚动的 ≤959px 规则")
        self.assertIn("overflow: visible", outer.group(1))


@unittest.skipIf(shutil.which("node") is None, "node 不可用")
class TestSettingsZeroLoss(unittest.TestCase):
    def test_251_keys_intact(self):
        # 与 3.5.0 测试同一口径：node 真实组装 createConfigSections。
        # 3.8.0：232 − 11 漏斗键 + 驱动静态 30 = 251。
        data = _run_node(
            _sections_script(
                "const allKeys = sections.flatMap((s) => (s.groups || [])"
                ".flatMap((g) => (g.fields || []).map((f) => f.key))).filter(Boolean);\n"
                "console.log(JSON.stringify({\n"
                "  counts: Object.fromEntries(sections.map((s) => [s.value, "
                "(s.groups || []).flatMap((g) => g.fields || []).length])),\n"
                "  totalKeys: allKeys.length,\n"
                "  uniqueKeys: new Set(allKeys).size,\n"
                "  sortedKeys: [...new Set(allKeys)].sort(),\n"
                "}));\n"
            )
        )
        self.assertEqual(data["counts"], TASK_COUNTS)
        self.assertEqual(data["totalKeys"], 262)
        self.assertEqual(data["uniqueKeys"], 258)
        self.assertEqual(data["sortedKeys"], BASELINE_KEYS)


if __name__ == "__main__":
    unittest.main()
