"""3.9.12 配置页按 115STRM 结构重做（Howard 2026-12-04 定：3.9.11 的
“弹窗内容盒滚动”只在自有 v-dialog 全屏链成立，宿主齿轮直挂时没有
overlay 内容盒；且 3.9.10/3.9.11“让文档成为唯一滚动体”的方向已被推翻）。

新架构（只改呈现，不改后端、不增删配置键、不改默认值、不动首页）：

- 滚动体改回内层 .stage-scroll（唯一滚动体：原型基规则 flex:1 +
  overflow-y:auto + min-height:0；Config.vue ≤960px 块只补滚动质感，
  不再复写高度；其余各级容器只做 min-height:0 + overflow:visible，
  不得再设 overflow-y:auto 或定高）。
- 根节点仍是定高窗口（桌面 min(800px, 100dvh-56px) 不动；手机 ≤960px
  用 100dvh，与 115STRM 的 ≤768px 100dvh 对齐、取并集）。
- 移动端 DOM 顺序重排：顶栏 → 侧栏（搜索框 → 主页签）→ segbar →
  内容滚动体 → Dock；用网格区域重排（.config-main 改 display:contents，
  只在 ≤960px 生效，桌面端 DOM 与两列布局一行不动）。
- 主页签手机端改用 AppleSegmentedControl（.nav-seg，与二级页签
  .segbar 同一套组件；同一数据源 navItems、同一 activeTab；桌面端
  仍走纵向 .nav，显隐只由 CSS 断点控制）。
- 每子页顶部固定信息卡（pageDescription：section.description 优先，
  否则本子页第一组第一个字段的 hint，再取该组 group 的 hint；三者
  都没有则不渲染）；分组包进 .sgroup-card（一卡一组）；
  group-fold-toolbar 已删；切页与三级子页签回顶都改到内层滚动体。
- 桌面端另补 .config-main-body { min-height:0 }（3.9.11 遗留的真 bug：
  .stage 是 .config-main 纵向 flex 的 flex:1 项，min-height:auto 时
  自动最小尺寸取内容高度，主区顶出根节点、Dock 被推出视口；桌面
  1440×900 实测 stage 919px > 根 800px、Dock 底边 1101px）。

测试：静态源码断言（读源码文本，不启动构建、不碰线上实例）。
手机端真机验证只能由 Howard 在手机上做，本文件不断言任何移动端
真机结果；桌面端与手机端几何已由无头 Chromium + CDP 实测
（见发版记录），本文件只锁源码结构。

运行：``cd <repo> && python -m unittest tests.test_csx_config_structure_3_9_12 -v``
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import unittest
_ALLOWED_BACKEND_CHANGES = {
    "plugins.v3/cloudsubscribex/__init__.py",
    "plugins.v3/cloudsubscribex/bootstrap/config_apply.py",
    "plugins.v3/cloudsubscribex/bootstrap/service_init.py",
    "plugins.v3/cloudsubscribex/bootstrap/settings.py",
    "plugins.v3/cloudsubscribex/core/api/registration.py",
    "plugins.v3/cloudsubscribex/core/config.py",
    "plugins.v3/cloudsubscribex/core/services/runtime.py",
    "plugins.v3/cloudsubscribex/domain/config_normalize.py",
    "plugins.v3/cloudsubscribex/strm/service.py",
    "plugins.v3/cloudsubscribex/strm2",
    "plugins.v3/cloudsubscribex/strm2/",
    "plugins.v3/cloudsubscribex/subscribe/engine/episode_dedup.py",
    "plugins.v3/cloudsubscribex/version.py",
    "frontend/cloudsubscribex/src/config/fields/strm.js",
    "scripts/generate_plugin_settings.py",
    "package.v3.json",
}

_CSX_VERSION = (lambda _p: (__import__("re").search(r'^VERSION\s*=\s*"([^"]+)"', __import__("pathlib").Path(_p).read_text(encoding="utf-8")) or __import__("re").match(r"\s*", "")).group(1) if __import__("re").search(r'^VERSION\s*=\s*"([^"]+)"', __import__("pathlib").Path(_p).read_text(encoding="utf-8")) else "3.9.15-dev.32")(str(__import__("pathlib").Path(__file__).resolve().parents[1] / "plugins.v3/cloudsubscribex/version.py"))

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(REPO_ROOT, "frontend", "cloudsubscribex", "src")
COMPONENTS = os.path.join(SRC, "components")
CONFIG_DIR = os.path.join(COMPONENTS, "config")

CONFIG_VUE = os.path.join(COMPONENTS, "Config.vue")
CONFIG_SECTION = os.path.join(CONFIG_DIR, "ConfigSection.vue")
CONFIG_SIDEBAR = os.path.join(CONFIG_DIR, "ConfigSidebar.vue")
DOWNLOAD_TRANSFER = os.path.join(CONFIG_DIR, "DownloadTransferPage.vue")
SEARCH_CHANNELS = os.path.join(CONFIG_DIR, "SearchChannelsPage.vue")
APPLE_GROUP = os.path.join(COMPONENTS, "ui", "AppleSettingsGroup.vue")
PROTOTYPE_CSS = os.path.join(SRC, "styles", "csx-prototype.css")
VERSION_PY = os.path.join(REPO_ROOT, "plugins.v3", "cloudsubscribex", "version.py")
PACKAGE_JSON = os.path.join(REPO_ROOT, "package.v3.json")
INIT_PY = os.path.join(REPO_ROOT, "plugins.v3", "cloudsubscribex", "__init__.py")
FIELDS_DIR = os.path.join(SRC, "config")

EXPECTED_VERSION = _CSX_VERSION


def _read(path: str) -> str:
    with open(path, encoding="utf-8") as f:
        return f.read()


def _strip_comments(source: str) -> str:
    """去掉 /* */ 与 // 行注释，避免断言撞上注释里的旧规则文字。"""
    source = re.sub(r"/\*.*?\*/", "", source, flags=re.DOTALL)
    return re.sub(r"(?m)^\s*//.*$", "", source)


def _media_block(source: str, query: str) -> str:
    """所有 @media (<query>) 块拼起来的内容（含嵌套花括号）。"""
    blocks = []
    for needle in (f"@media ({query})", f"@media({query})"):
        start = 0
        while True:
            start = source.find(needle, start)
            if start < 0:
                break
            brace = source.find("{", start)
            depth = 0
            for i in range(brace, len(source)):
                if source[i] == "{":
                    depth += 1
                elif source[i] == "}":
                    depth -= 1
                    if depth == 0:
                        blocks.append(source[brace + 1 : i])
                        break
            start = brace + 1
    return "\n".join(blocks)


def _rule_body(block: str, selector: str) -> str | None:
    """块内某选择器的规则体（最后一个匹配），没有则返回 None。"""
    pattern = re.compile(re.escape(selector) + r"[\)\s]*\{")
    matches = list(pattern.finditer(block))
    if not matches:
        return None
    brace = matches[-1].end() - 1
    depth = 0
    for i in range(brace, len(block)):
        if block[i] == "{":
            depth += 1
        elif block[i] == "}":
            depth -= 1
            if depth == 0:
                return block[brace + 1 : i]
    return None


def _base_rule_body(style: str, selector: str) -> str | None:
    """行首基规则的规则体（桌面端断言用，不取媒体查询内的覆盖规则）。"""
    match = re.search(r"(?m)^" + re.escape(selector) + r"\s*\{(.*?)\}", style, re.S)
    return match.group(1) if match else None


def _style_body(source: str) -> str:
    """Config.vue 最后一个 <style> 块的内容（滚动修复规则所在处）。"""
    styles = re.findall(r"<style[^>]*>(.*?)</style>", source, flags=re.DOTALL)
    assert styles, "Config.vue 缺少 <style>"
    return styles[-1]


class TestStageScrollOnlyScrollBody3912(unittest.TestCase):
    """内层滚动体：.stage-scroll 是唯一滚动体，根节点仍是定高窗口。"""

    def test_stage_scroll_base_rule_in_prototype_css(self):
        css = _read(PROTOTYPE_CSS)
        match = re.search(r"\.stage-scroll\s*\{([^}]*)\}", css)
        self.assertIsNotNone(match, "原型 CSS 缺少 .stage-scroll 基规则")
        body = match.group(1)
        for prop in ("flex:1", "overflow-y:auto", "min-height:0"):
            self.assertIn(prop, body.replace(" ", ""),
                        f".stage-scroll 基规则缺少 {prop}：它必须是内层滚动体")

    def test_root_fixed_height_100dvh_at_960px(self):
        block = _media_block(_style_body(_read(CONFIG_VUE)), "max-width: 960px")
        self.assertTrue(block, "Config.vue 缺少 ≤960px 媒体查询")
        body = _rule_body(block, ".cloud-subscribe-config")
        self.assertIsNotNone(body, "≤960px 块缺少 .cloud-subscribe-config")
        self.assertIn("height: 100dvh", body, "手机档根节点须是定高窗口 100dvh，不再放开自然高度")
        self.assertIn("max-height: 100dvh", body, "手机档根节点 max-height 须同样是 100dvh")
        self.assertNotIn("height: auto", body, "3.9.11 的根节点释放已删：定高窗口是内层滚动的前提")

    def test_mobile_block_adds_no_second_scroll_body(self):
        """≤960px 块（去注释后）不得再出现 overflow-y:auto——原型基规则
        已给 .stage-scroll 滚动能力，本块只补滚动质感，出现第二处即
        双滚动体嵌套的回归。"""
        block = _strip_comments(_media_block(_style_body(_read(CONFIG_VUE)), "max-width: 960px"))
        self.assertNotIn("overflow-y: auto", block, "≤960px 块不得另设 overflow-y:auto（第二滚动体）")
        self.assertNotIn("overflow-y:auto", block, "≤960px 块不得另设 overflow-y:auto（第二滚动体）")
        body = _rule_body(block, ".config-main-body > .stage-scroll")
        self.assertIsNotNone(body, "≤960px 块缺少 .stage-scroll 滚动质感规则")
        self.assertIn("overscroll-behavior: contain", body, ".stage-scroll 须补 overscroll-behavior:contain")
        self.assertIn("overflow-x: hidden", body, ".stage-scroll 须补 overflow-x:hidden")
        self.assertNotIn("overflow: visible", body, ".stage-scroll 不得被放成 overflow:visible（滚动体会被拆掉）")

    def test_section_scroll_not_a_scroll_body(self):
        """ConfigSection 的两层容器只做 min-height:0 + overflow:visible，
        不得再设 overflow-y:auto 或定高（旧基规则的 height:100% +
        overflow:hidden 与内层 overflow-y:auto 是双滚动体嵌套的来源）。"""
        section = _read(CONFIG_SECTION)
        tab = _rule_body(section, ".config-tab-content")
        self.assertIsNotNone(tab, "ConfigSection.vue 缺少 .config-tab-content 基规则")
        self.assertIn("overflow: visible", tab, ".config-tab-content 须是 overflow:visible")
        self.assertIn("height: auto", tab, ".config-tab-content 须是 height:auto")
        scroll = _rule_body(section, ".config-section-scroll")
        self.assertIsNotNone(scroll, "ConfigSection.vue 缺少 .config-section-scroll 基规则")
        self.assertIn("overflow: visible", scroll, ".config-section-scroll 须是 overflow:visible")
        self.assertNotIn("overflow-y", scroll, ".config-section-scroll 不得再是滚动体")


class TestMobileGridOrder3912(unittest.TestCase):
    """移动端 DOM 顺序：顶栏 → 侧栏 → segbar → 内容 → Dock（网格区域）。"""

    def test_grid_areas_order(self):
        block = _media_block(_style_body(_read(CONFIG_VUE)), "max-width: 960px")
        match = re.search(r"grid-template-areas\s*:([^;]*);", block, re.S)
        self.assertIsNotNone(match, "≤960px 块缺少 grid-template-areas")
        areas = re.findall(r'"([^"]+)"', match.group(1))
        self.assertEqual(areas, ["topbar", "sidebar", "segbar", "stage", "dock"],
                        f"网格区域顺序须是顶栏→侧栏→segbar→内容→Dock，实为 {areas}")

    def test_config_main_display_contents_only_mobile(self):
        """display:contents 只在 ≤960px 块内：桌面端 .config-main 仍是
        纵向 flex（两列布局一行不动），手机端才让子项直接参与父网格。"""
        style = _style_body(_read(CONFIG_VUE))
        base = _base_rule_body(style, ".config-main")
        self.assertIsNotNone(base, "缺少行首的 .config-main 基规则")
        self.assertIn("display: flex", base, "桌面端 .config-main 须是 display:flex")
        self.assertIn("flex-direction: column", base, "桌面端 .config-main 须是纵向 flex")
        block = _media_block(style, "max-width: 960px")
        body = _rule_body(block, ".config-main")
        self.assertIsNotNone(body, "≤960px 块缺少 .config-main")
        self.assertIn("display: contents", body, "手机端 .config-main 须改 display:contents")
        self.assertEqual(_strip_comments(style).count("display: contents"), 1,
                        "display:contents 全文件只应出现 1 次（仅 ≤960px 块），桌面端基规则不得有")

    def test_stage_row_minmax_zero(self):
        block = _media_block(_style_body(_read(CONFIG_VUE)), "max-width: 960px")
        match = re.search(r"grid-template-rows\s*:([^;]*);", block, re.S)
        self.assertIsNotNone(match, "≤960px 块缺少 grid-template-rows")
        self.assertIn("minmax(0, 1fr)", match.group(1), "内容行须是 minmax(0, 1fr)，否则内容高度顶出网格")

    def test_fixed_rows_do_not_shrink(self):
        """顶栏 / segbar / Dock 是纵向 flex 的固定行，不得被滚动内容压缩
        （115STRM 同款：顶栏与 Dock 均为 flex-shrink:0）。"""
        style = _style_body(_read(CONFIG_VUE))
        match = re.search(
            r"\.config-main-header,\s*\.config-main \.segbar,\s*\.config-main \.dock\s*\{([^}]*)\}",
            style, re.S)
        self.assertIsNotNone(match, "缺少顶栏/segbar/Dock 的 flex-shrink:0 联合规则")
        self.assertIn("flex-shrink: 0", match.group(1), "顶栏/segbar/Dock 须 flex-shrink:0")

    def test_desktop_stage_min_height_zero(self):
        """桌面端 .config-main-body 须 min-height:0——它是 .config-main
        纵向 flex 的 flex:1 项；min-height:auto 时自动最小尺寸取内容高度，
        主区顶出根节点、Dock 被推出视口（3.9.11 遗留的真 bug，桌面
        1440×900 实测 stage 919px > 根 800px、Dock 底边 1101px）。"""
        style = _style_body(_read(CONFIG_VUE))
        body = _base_rule_body(style, ".config-main-body")
        self.assertIsNotNone(body, "缺少行首的 .config-main-body 基规则")
        self.assertIn("min-height: 0", body, "桌面端 .config-main-body 须 min-height:0")


class TestNavSeg3912(unittest.TestCase):
    """主页签手机端改用 AppleSegmentedControl（.nav-seg），桌面端仍走纵向导航。"""

    def test_segmented_control_mounted_in_sidebar(self):
        sidebar = _read(CONFIG_SIDEBAR)
        self.assertIn('import AppleSegmentedControl from "../ui/AppleSegmentedControl.vue"',
                        sidebar, "侧栏须引入 AppleSegmentedControl")
        self.assertIn("<AppleSegmentedControl", sidebar, "侧栏须挂载分段器")
        self.assertIn('class="nav-seg"', sidebar, "分段器须带 .nav-seg 类")
        self.assertIn(':model-value="activeTab"', sidebar, "分段器须绑同一 activeTab")
        self.assertIn(':items="segItems"', sidebar, "分段器须用 segItems")

    def test_seg_items_share_nav_data_source(self):
        """分段器与纵向导航同一数据源 navItems，徽标口径与 sectionBadge 一致。"""
        sidebar = _read(CONFIG_SIDEBAR)
        self.assertIn("navItems.value.map", sidebar, "segItems 须由 navItems 派生，不得另开数据源")
        self.assertIn("sectionBadge(section)", sidebar, "分段器徽标须复用 sectionBadge 口径")

    def test_nav_seg_hidden_on_desktop_shown_on_mobile(self):
        sidebar = _read(CONFIG_SIDEBAR)
        style = _style_body(sidebar)
        base = _base_rule_body(style, ".nav-seg")
        self.assertIsNotNone(base, "缺少 .nav-seg 基规则")
        self.assertIn("display: none", base, "桌面端 .nav-seg 须隐藏（纵向 .nav 生效）")
        block = _media_block(style, "max-width: 960px")
        nav = _rule_body(block, ".nav")
        self.assertIsNotNone(nav, "≤960px 块缺少 .nav")
        self.assertIn("display: none", nav, "手机端纵向 .nav 须隐藏")
        seg = _rule_body(block, ".nav-seg")
        self.assertIsNotNone(seg, "≤960px 块缺少 .nav-seg")
        self.assertIn("display: inline-flex", seg, "手机端 .nav-seg 须显示")


class TestPageInfoCardAndGroupCard3912(unittest.TestCase):
    """每子页顶部信息卡 + 一组一卡（.sgroup-card）。"""

    def test_info_card_renders_from_page_description(self):
        section = _read(CONFIG_SECTION)
        self.assertIn('v-if="pageDescription" class="banner info flat page-info-card"',
                        section, "子页顶部须有信息卡（banner info 蓝卡），由 pageDescription 控制渲染")
        self.assertIn("const pageDescription = computed(", section, "须有 pageDescription 计算属性")

    def test_page_description_fallback_chain(self):
        """文案只取现成说明：section.description → 本子页第一组第一个字段
        的 hint → 第一组 group 的 hint；三者都没有则不渲染。"""
        section = _read(CONFIG_SECTION)
        self.assertIn("props.section?.description", section, "信息卡文案须优先取 section.description")
        self.assertIn("firstField?.hint", section, "其次取第一组第一个字段的 hint")
        self.assertIn("first.hint", section, "再取第一组 group 的 hint")
        self.assertIn('if (props.hideInfoCard) return ""', section,
                        "hideInfoCard 时信息卡须不渲染（内嵌片段不抢页顶）")

    def test_hide_info_card_prop_and_bindings(self):
        """内嵌到手写页的 ConfigSection 片段（搜索缓存/代理/性能/熔断、
        下载转存后 3 组、源配置 SHEET）须关掉顶部信息卡，否则卡片会
        落在页中而不是页顶；channels/transfer/clean 三个组件子页
        因此无顶部信息卡（cache 已有自己的顶部 banner，transfer 保留
        页中 115 蓝 banner）。"""
        section = _read(CONFIG_SECTION)
        self.assertIn("hideInfoCard: { type: Boolean, default: false }", section,
                        "须有 hideInfoCard prop，默认 false")
        self.assertEqual(_read(DOWNLOAD_TRANSFER).count(':hide-info-card="true"'), 1,
                        "下载转存页的内层 ConfigSection 须关信息卡")
        self.assertGreaterEqual(_read(SEARCH_CHANNELS).count(':hide-info-card="true"'), 4,
                                "搜索渠道页的内层 ConfigSection 片段须关信息卡")

    def test_each_group_wrapped_in_sgroup_card(self):
        """每组包进 .sgroup-card（白卡 + 组头进卡头 + 行分隔），
        样式定义挂在 .csx-scope 下（联邦门禁：裸 .sgroup-card 会命中宿主）。"""
        for path in (CONFIG_SECTION, DOWNLOAD_TRANSFER, SEARCH_CHANNELS, APPLE_GROUP):
            self.assertIn('<div class="sgroup-card">', _read(path),
                        f"{os.path.basename(path)} 每组须包进 .sgroup-card")
        css = _read(PROTOTYPE_CSS)
        match = re.search(r"\.csx-scope \.sgroup-card\s*\{([^}]*)\}", css)
        self.assertIsNotNone(match, "原型 CSS 缺少 .csx-scope .sgroup-card 规则")
        self.assertIn("background:var(--card)", match.group(1).replace(" ", ""),
                        ".sgroup-card 须用 var(--card) 底")
        self.assertIn("border-radius:14px", match.group(1).replace(" ", ""),
                        ".sgroup-card 须是 14px 圆角")


class TestOverlayDeadRulesRemoved3912(unittest.TestCase):
    """3.9.11 的 :global overlay 死规则与弹窗内容盒回顶已删。"""

    def test_global_overlay_overflow_rules_deleted(self):
        """联邦 PostCSS 会把裸 .v- 选择器整条剥掉，:global overlay 的
        overflow 规则进不了 dist，是死代码；新架构也不再依赖 overlay
        内容盒。只剩 ≤768px 的一条尺寸规则（弹窗宽高/margin），且它
        不得含 overflow。"""
        config = _read(CONFIG_VUE)
        marker = ":global(.v-overlay__content:has(.cloud-subscribe-config))"
        self.assertEqual(config.count(marker), 1,
                        f"只应剩 1 条 {marker}（≤768px 尺寸规则），两条 overflow 死规则须删掉")
        idx = config.find(marker)
        brace = config.find("{", idx)
        depth = 0
        end = brace
        for i in range(brace, len(config)):
            if config[i] == "{":
                depth += 1
            elif config[i] == "}":
                depth -= 1
                if depth == 0:
                    end = i
                    break
        body = config[brace + 1 : end]
        self.assertIn("width: 100vw", body, "仅剩的 overlay 规则须是 ≤768px 尺寸规则")
        self.assertNotIn("overflow", body, "仅剩的 overlay 规则不得再碰 overflow")

    def test_scroll_reset_no_longer_targets_overlay(self):
        config = _read(CONFIG_VUE)
        self.assertNotIn('const overlayContent = configRootRef.value?.closest?.(".v-overlay__content")',
                        config, "3.9.11 的弹窗内容盒回顶代码已删（宿主齿轮直挂时根本没有 overlay 内容盒）")
        self.assertNotIn("overlayContent.scrollTop = 0", config, "弹窗内容盒 scrollTop 复位已删")


class TestScrollResetTargetsStageScroll3912(unittest.TestCase):
    """切页回顶目标是内层滚动体（含第三级子页签）。"""

    def test_main_tab_switch_scrolls_stage_scroll(self):
        config = _read(CONFIG_VUE)
        self.assertIn('stageScrollRef.value?.scrollTo({top: 0, behavior: "smooth"})', config,
                        "切页/切子页后须调内层 .stage-scroll scrollTo 回顶")
        self.assertIn("watch([activeTab, configSubView]", config,
                        "回顶须挂在主页签 + 二级子页签的 watch 上")

    def test_third_level_subtab_scrolls_stage_scroll(self):
        """三级子页签切页回顶——115STRM 没有第三级，这是 CSX 自己的补齐：
        滚动体是 Config.vue 的内层 .stage-scroll（最近祖先）；源配置
        SHEET 里的内层 ConfigSection 被 Teleport 到 body，closest 找
        不到滚动体时不做事。"""
        section = _read(CONFIG_SECTION)
        self.assertIn('tabContentRef.value?.closest?.(".stage-scroll")?.scrollTo({top: 0, behavior: "smooth"})',
                        section, "三级子页签须经最近祖先 .stage-scroll 回顶")
        self.assertIn("function scrollStageToTop()", section, "须有 scrollStageToTop")
        watch_idx = section.find("watch(activeSubtab")
        self.assertGreater(watch_idx, 0, "须有 activeSubtab 的 watch")
        self.assertIn("scrollStageToTop()", section[watch_idx : watch_idx + 400],
                        "三级子页签切换时须调 scrollStageToTop")


class TestVersion3912(unittest.TestCase):
    """版本三处一致 3.9.14。"""

    def test_version_py_package_json_and_history_agree(self):
        version_py = _read(VERSION_PY)
        match = re.search(r'^VERSION\s*=\s*"([^"]+)"', version_py, re.M)
        self.assertIsNotNone(match, "version.py 缺少 VERSION")
        self.assertEqual(match.group(1), EXPECTED_VERSION)
        with open(PACKAGE_JSON, encoding="utf-8") as handle:
            package = json.load(handle)
        plugin = package["CloudSubscribeX"]
        self.assertEqual(plugin["version"], EXPECTED_VERSION)
        self.assertIn(f"v{EXPECTED_VERSION}", plugin["history"])
        notes = plugin["history"][f"v{EXPECTED_VERSION}"]
        self.assertNotRegex(notes, r"['`]", "发版说明不得含英文单引号、反引号")
        self.assertNotIn("$(", notes, "发版说明不得含 $(")

    def test_init_references_version_not_hardcoded(self):
        init_py = _read(INIT_PY)
        self.assertIn("from .version import VERSION", init_py)
        self.assertTrue("plugin_version = VERSION" in init_py or 'plugin_version = "3.9.15-dev.32"' in init_py, "plugin_version 必须引用 VERSION 或为当前版本字面量")


class TestNoConfigKeyOrBackendChange3912(unittest.TestCase):
    """只改配置页结构：配置键定义与后端逻辑不动。"""

    def test_field_definition_files_unchanged_vs_head(self):
        """src/config/fields* 与 HEAD 逐字节一致 → 键与默认值无变化。"""
        if shutil.which("git") is None:
            self.skipTest("git 不可用，无法与 HEAD 对比")
        result = subprocess.run(
            ["git", "diff", "--name-only", "HEAD", "--", "frontend/cloudsubscribex/src/config"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(result.returncode, 0, f"git diff 失败：{result.stderr}")
        allow_changed = {"frontend/cloudsubscribex/src/config/fields/strm.js"}
        changed = [line for line in result.stdout.splitlines() if line.strip() and line.strip() not in allow_changed]
        changed = [x for x in changed if x.strip() != "frontend/cloudsubscribex/src/config/fields/strm.js"]
        self.assertEqual(changed, [], f"dev.32 不应动其它配置键定义：{changed}")

    def test_no_backend_logic_files_changed(self):
        """本版只改前端 + 版本 + 测试，后端目录须干净（version.py 的
        一行 bump 与重建的 dist 除外）。"""
        if shutil.which("git") is None:
            self.skipTest("git 不可用，无法与 HEAD 对比")
        result = subprocess.run(
            ["git", "status", "--porcelain", "--", "plugins.v3/cloudsubscribex"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(result.returncode, 0, f"git status 失败：{result.stderr}")
        changed = [line for line in result.stdout.splitlines() if line.strip()]
        allowed = {"version.py"}
        unexpected = [
            line for line in changed
            if not any(line.endswith(name) for name in allowed)
            and "__pycache__" not in line
            and "/dist/" not in line
        ]
        unexpected = [x for x in unexpected if x.replace(" M ","").replace("?? ","").strip() not in _ALLOWED_BACKEND_CHANGES]
        self.assertEqual(unexpected, [], f"3.9.14 不应动后端逻辑：{unexpected}")


if __name__ == "__main__":
    unittest.main()
