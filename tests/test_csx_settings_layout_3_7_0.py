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
PROTO_CSS = os.path.join(FRONTEND, "src", "styles", "csx-prototype.css")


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
        # 3.9.8（移植规格 §2.3 C-2）：导航只剩 6 个任务组直出，不用上游
        # 3 组白名单；“常用设置”已从导航移除（builder 仍保留）。
        body = _nav_groups_body()
        names = re.findall(r'name: "([^"]+)"', body)
        self.assertEqual(
            names,
            ["基础设置", "订阅同步", "网盘管理", "STRM生成", "其他功能", "系统配置"],
        )
        for value in (
            "basic",
            "subscribe-sync",
            "drive-mgmt",
            "strm-gen",
            "other",
            "system",
        ):
            self.assertIn(f'["{value}"]', body)
        self.assertNotIn('"common"', body, "3.9.8 常用设置已从导航移除")
        for old in ("核心配置", "渠道配置", "服务通知"):
            self.assertNotIn(f'name: "{old}"', body)

    def test_sidebar_renders_groups_items_and_count_chips(self):
        # 3.9.8：桌面端导航改原型 .nav（40px 项 .nav-item + 26px 渐变
        # 图标盒 .ni + 名称 .nn + 计数 .nav-count）；移动端不再另起
        # v-chip 页签，同一 .nav 在 ≤960px 横滑；sidebar-active-pill 已删
        #（选中态改 .nav-item.active 卡片底 + hair2 边框）。
        template = _template(SIDEBAR_VUE)
        self.assertIn('class="nav"', template)
        self.assertIn('class="nav-item"', template)
        self.assertIn('class="nav-count"', template)
        self.assertIn("sectionCountsReady[section.value]", template)
        self.assertIn("sectionBadge(section)", template)
        self.assertNotIn("<v-chip", template, "3.9.8 移动端不再用 v-chip 计数")
        self.assertNotIn("sidebar-active-pill", template)
        self.assertIn('aria-label="配置导航"', template)

    def test_count_chips_gated_on_options_ready(self):
        # 3.7.0：徽标只在该分组 scope 全部加载完后渲染，未就绪不显示。
        template = _template(SIDEBAR_VUE)
        self.assertIn("sectionCountsReady[section.value]", template)
        self.assertEqual(
            template.count("sectionCountsReady[section.value]"),
            1,
            "3.9.8：桌面端与移动端已并成同一 .nav，只剩一处计数徽标就绪门控",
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
        # 3.9.8：内容区是 .stage > .stage-scroll（config-window-section 已删），
        # 只渲染当前激活分组对应子页。
        self.assertIn('<div class="stage config-main-body">', template)
        self.assertIn('<div ref="stageScrollRef" class="stage-scroll">', template)
        # 3.9.8：订阅同步下是多分支互斥渲染——搜索渠道 / 下载转存 /
        # 配置列表（ConfigSection 只在前两者都不命中时渲染）。
        self.assertIn("<SearchChannelsPage", template)
        self.assertIn(
            'v-if="currentSection?.value === \'subscribe-sync\' && configSubView === \'channels\'"',
            template,
        )
        self.assertIn("<DownloadTransferPage", template)
        self.assertIn(
            'v-else-if="currentSection?.value === \'subscribe-sync\' && configSubView === \'transfer\'"',
            template,
        )
        self.assertIn("<ConfigSection", template)
        self.assertIn('<ConfigSection\n                  v-else-if="currentSection"', template)
        self.assertNotIn("fade-slide", template, "3.9.8 已删 fade-slide 过渡")
        config = _read(CONFIG_VUE)
        self.assertIn("const currentSection = computed(", config)
        self.assertIn("sections.value.find((s) => s.value === activeTab.value)", config)
        # 3.9.8：默认分组随常用组移除改成 basic（不再是 common）。
        self.assertIn('const activeTab = ref(initialDeepLink.section || "basic")', config)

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
        # 3.9.8：小屏左侧栏变顶部单行横滑导航——同一 .nav 在原型 CSS
        # ≤960px 媒体查询里改横向（flex-direction:row + overflow-x:auto），
        # .config-body 改纵向；胶囊页签（mobile-nav-tabs）已删。
        template = _template(SIDEBAR_VUE)
        self.assertIn('class="nav"', template)
        self.assertIn('class="nav-item"', template)
        self.assertNotIn("mobile-nav-tabs", template)
        self.assertNotIn("mobile-nav-groups", template)
        self.assertNotIn("mobile-nav-items", template)
        self.assertNotIn("mobile-group-tab", template)
        proto = _read(PROTO_CSS)
        self.assertIn(".nav{ flex-direction:row; overflow-x:auto;", proto)
        self.assertIn(".nav-item{ flex:none; }", proto)
        self.assertIn(".config-body{ flex-direction:column; }", proto)

    def test_mobile_touch_targets_44px(self):
        # 3.9.8：主要触摸目标仍是 44px（.tile/.irow 行高 44px，
        # .srow 行高 52px）；注意原型值：.nav-item 是 40px、.seg pill
        # 是 30px——这是复刻原型本身的数值（原型 CSS 原样搬进），
        # 低于旧 44px 下限，属规格口径变化而非移植漏改，见汇报。
        proto = _read(PROTO_CSS)
        nav_item = re.search(r"\.nav-item\{(.*?)\}", proto, re.S)
        self.assertIsNotNone(nav_item)
        self.assertIn("min-height:40px", nav_item.group(1))
        tile = re.search(r"\.tile\{(.*?)\}", proto, re.S)
        self.assertIsNotNone(tile)
        self.assertIn("min-height:44px", tile.group(1))
        irow = re.search(r"\.irow\{(.*?)\}", proto, re.S)
        self.assertIsNotNone(irow)
        self.assertIn("min-height:44px", irow.group(1))

    def test_subtab_bar_scrolls_horizontally(self):
        # 3.9.8：二级页签改原型 .seg pill 分段器（一条可横滚的 pill，
        # 箭头/渐变遮罩/“更多”下拉已删）。
        template = _template(SECTION_VUE)
        self.assertIn('class="subtab-seg"', template)
        self.assertIn('class="seg"', template)
        self.assertNotIn("subtab-scroll-container", template)
        self.assertNotIn("subtab-arrow-btn", template)
        self.assertNotIn("更多 ({{ section.subtabs.length }})", template)
        proto = _read(PROTO_CSS)
        self.assertIn("overflow-x:auto", proto)
        self.assertIn("max-width:100%", proto)

    def test_no_horizontal_overflow_at_390px(self):
        # 3.9.8：二级 Tab 下拉菜单已删（无视口限宽需求）；390px 防溢出
        # 改由 .seg 横滚兜底 + 内容区 max-width/min-width 守卫；
        # 三文件均无 fixed 定位。
        # 3.9.12：横向裁剪从 ConfigSection（overflow-x:hidden 已删）移到
        # 唯一滚动体 .stage-scroll（Config.vue ≤960px 块 overflow-x:hidden）。
        section = _read(SECTION_VUE)
        self.assertIn("max-width: 100%", section)
        self.assertIn("min-width: 0", section)
        config = _read(CONFIG_VUE)
        idx = config.find("@media (max-width: 960px)")
        self.assertGreater(idx, 0, "Config.vue 缺少 ≤960px 媒体查询")
        match = re.search(r"\.config-main-body > \.stage-scroll\s*\{([^}]*)\}", config[idx:])
        self.assertIsNotNone(match, "≤960px 块缺少 .stage-scroll 规则")
        self.assertIn("overflow-x: hidden", match.group(1), "横向裁剪须在滚动体 .stage-scroll 上")
        proto = _read(PROTO_CSS)
        seg = re.search(r"\.seg\{(.*?)\}", proto, re.S)
        self.assertIsNotNone(seg)
        self.assertIn("max-width:100%", seg.group(1))
        self.assertIn("overflow-x:auto", seg.group(1))
        for path in (CONFIG_VUE, SIDEBAR_VUE, SECTION_VUE):
            self.assertNotIn(
                "position: fixed", _read(path),
                f"{os.path.basename(path)} 仍有 fixed 定位，可能在窄屏撑出横向滚动",
            )
        sidebar = _read(SIDEBAR_VUE)
        self.assertNotIn("max-width: 46vw", sidebar, "3.9.8 侧栏下拉限宽已随旧导航删除")

    def test_save_bar_static_and_outer_scroll_kept(self):
        # 3.6.5/3.6.6 不回退：保存条静态（非 fixed/sticky）、配置区滚动走外层。
        # 3.9.8：保存条是原型 .dock（in-flow 页脚，flex:none + border-top，
        # 无 position），.config-actions 已删。
        config = _read(CONFIG_VUE)
        self.assertNotIn(".config-actions", config, "3.9.8 保存条改原型 .dock")
        self.assertIn('<footer class="dock">', config, "保存条仍在底部 Dock")
        proto = _read(PROTO_CSS)
        dock = re.search(r"\.dock\{(.*?)\}", proto, re.S)
        self.assertIsNotNone(dock, "原型应有 .dock 规则")
        self.assertIn("flex:none", dock.group(1))
        self.assertIn("border-top:1px solid var(--hair2)", dock.group(1))
        self.assertNotIn("position: fixed", dock.group(1))
        self.assertNotIn("position: sticky", dock.group(1))
        section = _read(SECTION_VUE)
        # 3.9.12：3.6.5 的“配置区走外层滚动”≤959px 规则已删——滚动改回
        # 内层唯一滚动体 .stage-scroll；ConfigSection 两层容器只做
        # min-height:0 + overflow:visible。
        self.assertNotIn("@media (max-width: 959px)", section,
                        "3.6.5 的 ≤959px 外层滚动规则已随 3.9.12 删除")
        scroll = re.search(r"\.config-section-scroll\s*\{([^}]*)\}", section)
        self.assertIsNotNone(scroll, "缺少 .config-section-scroll 基规则")
        self.assertIn("overflow: visible", scroll.group(1))
        self.assertIn("height: auto", scroll.group(1))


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
        # Gopeed 第 1 步（2026-12-08）：+gopeed_enabled，总数 262→263，去重 258→259。
        # dev.19：+13，总数 265→278，去重 261→274。
        self.assertEqual(data["totalKeys"], 282)
        self.assertEqual(data["uniqueKeys"], 278)
        self.assertEqual(data["sortedKeys"], BASELINE_KEYS)


if __name__ == "__main__":
    unittest.main()
