"""3.7.5：设置页按 115STRM 设置页截图重做——扁平分组列表。

改前（3.7.3）：每组是卡片（边框 + 底色 + 圆角 12px + 内边距），组间
靠卡片边框分隔；字段两列排布；搜索框在主区顶部。
改后（截图为准）：左侧边栏顶部 ⌘K 搜索框；右侧扁平分组列表——无卡片
样式，组间画分隔线；字段单列成行（标题 + 说明在左，控件在右）；
底部通栏只放已有的保存配置。3.7.3“卡片”的说法以截图为准作废。

只改呈现：设置结构不动（6 任务组、常用、搜索、⌘S/⌘K、脏态徽标全
保留），不改字段、不改后端、不加新功能；429 字段不在范围内。
桌面端左栏 162px + 右内容、移动端两行顶部导航均已是现状，只锁定不回归。
底部通栏不发明新按钮（截图的捐赠/授权、全量同步不进 CSX）。

运行：``cd <repo> && python -m unittest tests.test_csx_settings_flat_list_3_7_5 -v``
"""

import os
import re
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(REPO_ROOT, "frontend", "cloudsubscribex", "src")


def _read(rel_path: str) -> str:
    with open(os.path.join(SRC, rel_path), encoding="utf-8") as f:
        return f.read()


SECTION = _read(os.path.join("components", "config", "ConfigSection.vue"))
CONFIG = _read(os.path.join("components", "Config.vue"))
SIDEBAR = _read(os.path.join("components", "config", "ConfigSidebar.vue"))
MULTI_SELECT = _read(os.path.join("components", "config", "MultiSelectDialogField.vue"))
# 3.9.8：原型类（.sidebar/.sgroup/.srow/.switch/.dock/.nav/.seg 等）与
# 原型值住在 csx-prototype.css；行壳是 AppleSettingsRow（原型 .srow）。
PROTO_CSS = _read(os.path.join("styles", "csx-prototype.css"))
APPLE_ROW = _read(os.path.join("components", "ui", "AppleSettingsRow.vue"))


def _style_block(source: str, selector: str) -> str:
    """取 scoped 样式里某选择器的第一个样式块正文。"""
    match = re.search(
        re.escape(selector) + r"\s*\{([^}]*)\}", source, re.DOTALL
    )
    assert match is not None, f"找不到样式块：{selector}"
    return match.group(1)


def _media_block(source: str, query: str) -> str:
    """取某 @media 块的完整正文（按花括号配对截取）。"""
    start = source.index(query)
    brace = source.index("{", start)
    depth = 0
    for i in range(brace, len(source)):
        if source[i] == "{":
            depth += 1
        elif source[i] == "}":
            depth -= 1
            if depth == 0:
                return source[brace + 1 : i]
    raise AssertionError(f"@media 块未闭合：{query}")


def _function_body(source: str, name: str) -> str:
    """取某 function 的函数体正文（按花括号配对截取）。"""
    match = re.search(r"function " + re.escape(name) + r"\([^)]*\)\s*\{", source)
    assert match is not None, f"找不到函数：{name}"
    start = match.end() - 1
    depth = 0
    for i in range(start, len(source)):
        if source[i] == "{":
            depth += 1
        elif source[i] == "}":
            depth -= 1
            if depth == 0:
                return source[start + 1 : i]
    raise AssertionError(f"函数体未闭合：{name}")


def _template_of(source: str) -> str:
    """去掉注释的模板部分（script 之前）。"""
    return re.sub(r"<!--.*?-->", "", source.split("<script")[0], flags=re.DOTALL)


class TestSidebarSearch(unittest.TestCase):
    """左栏顶部 ⌘K 搜索框（115STRM 截图为准）：与主区搜索同一查询。"""

    def test_sidebar_has_cmdk_search_box(self):
        # 3.9.8：搜索框改原型 .search-box（35px，原型 CSS 给；input + 放大镜
        # 图标，不再是 Vuetify v-text-field），仍在导航之上；品牌头已按原型删。
        template = _template_of(SIDEBAR)
        self.assertIn('class="search-box"', template)
        self.assertIn('placeholder="搜索功能、路径或配置 (⌘K)"', SIDEBAR)
        self.assertIn("<input", SIDEBAR)
        self.assertNotIn('prepend-inner-icon="mdi-magnify"', SIDEBAR)
        self.assertLess(template.index("search-box"), template.index('class="nav"'))
        self.assertNotIn("sidebar-brand", SIDEBAR)
        search_box = _style_block(PROTO_CSS, ".search-box")
        self.assertIn("height:35px", search_box)

    def test_sidebar_search_shares_query_with_config(self):
        self.assertIn("searchQuery: { type: String, default: \"\" }", SIDEBAR)
        self.assertIn('"update:searchQuery"', SIDEBAR)
        self.assertIn(
            ':search-query="searchQuery"', CONFIG,
        )
        self.assertIn('@update:search-query="searchQuery = $event"', CONFIG)
        # 3.9.8：搜索结果不再是主区整区替换（isSearching 与
        # .config-search-results 已删），改左栏下拉定位：Config 计算
        # searchResults（按标题子串过滤，最多 9 条）下发给侧栏。
        self.assertIn('const searchQuery = ref("")', CONFIG)
        self.assertIn("const searchResults = computed(", CONFIG)
        self.assertIn(".slice(0, 9)", CONFIG)
        self.assertIn(':search-results="searchResults"', CONFIG)
        self.assertIn('class="search-results"', SIDEBAR)
        self.assertIn("searchResults: { type: Array, default: () => [] }", SIDEBAR)

    def test_main_search_bar_removed(self):
        # 主区搜索框已移到侧栏顶部，不留第二个搜索框。
        self.assertNotIn("config-search-bar", CONFIG)
        self.assertNotIn("searchInputRef", CONFIG)

    def test_cmdk_focuses_sidebar_search(self):
        self.assertIn("function focusSearch()", SIDEBAR)
        self.assertIn("defineExpose({ focusSearch })", SIDEBAR)
        self.assertIn('ref="sidebarRef"', CONFIG)
        shortcuts = _function_body(CONFIG, "handleConfigShortcuts")
        self.assertIn('key === "k"', shortcuts)
        self.assertIn("sidebarRef.value?.focusSearch?.()", shortcuts)


class TestSidebarGroupsIconsCounts(unittest.TestCase):
    """左栏分组带图标与计数（CSX 自己的分组与计数，不照搬截图的分组名）。"""

    def test_nav_groups_items_icons_and_count_chips(self):
        # 3.9.8：桌面端导航改原型 .sidebar/.nav（6 个 .nav-item 平铺，组头不单行；
        # 26px 渐变图标盒 .ni + 名称 .nn + 计数 .nav-count；选中态是
        # .nav-item.active 白底卡片）；sidebar-active-pill 已删。
        template = _template_of(SIDEBAR)
        self.assertIn('class="nav"', template)
        self.assertIn('class="nav-item"', template)
        self.assertIn("nav-count", template)
        self.assertIn(':icon="section.icon"', template)
        # 计数徽标：该分类下已开启的开关数，0 也显示（原型口径）。
        self.assertIn("sectionCounts[section.value]", SIDEBAR)
        self.assertIn("sectionCountsReady[section.value]", SIDEBAR)
        self.assertIn("active: activeTab === section.value", template)
        self.assertIn("const navItems = computed(", SIDEBAR)
        self.assertNotIn("sidebar-active-pill", template)
        self.assertNotIn("csx-nav-group-title", template)
        self.assertNotIn("csx-nav-item", template)

    def test_sidebar_width_kept_236px(self):
        # 3.9.8：左栏 236px（复刻原型），宽度由 csx-prototype.css 的 .sidebar 给
        #（scoped 样式已删）；原型写 flex:none 而非 flex: 0 0 236px。
        sidebar = _style_block(PROTO_CSS, ".sidebar")
        self.assertIn("width:236px", sidebar)
        self.assertIn("flex:none", sidebar)


class TestFlatGroupList(unittest.TestCase):
    """右侧扁平分组列表：分组标题带图标，无卡片样式，组间分隔线。"""

    def test_group_has_no_card_styles(self):
        self.assertIn('<section v-else class="sgroup"', SECTION)  # 3.9.15：空组用 v-show 隐藏，标签前缀不变
        group = _style_block(PROTO_CSS, ".sgroup")
        # 原型 .sgroup 只有组距，没有任何卡片样式（无底色/边框/圆角/内边距）。
        self.assertIn("margin-bottom:22px", group)
        self.assertNotIn("background", group)
        self.assertNotIn("border", group)
        self.assertNotIn("border-radius", group)
        self.assertNotIn("padding", group)
        # 整个 ConfigSection 样式里不再有 12px 卡片圆角。
        styles = re.findall(r"<style[^>]*>(.*?)</style>", SECTION, re.DOTALL)
        self.assertNotIn("border-radius: 12px", "\n".join(styles))

    def test_divider_between_groups(self):
        # 3.9.8：组间仍无 v-divider 分隔——组与组之间 22px 间距
        #（--csx-config-group-gap），分隔线与 .config-group-divider 一并删除；
        # 组距由原型 .sgroup 的 margin-bottom 给，与变量值一致。
        self.assertNotIn("<v-divider", SECTION)
        self.assertNotIn("config-group-divider", SECTION)
        group = _style_block(PROTO_CSS, ".sgroup")
        self.assertIn("margin-bottom:22px", group)
        tab = _style_block(SECTION, ".config-tab-content")
        self.assertIn("--csx-config-group-gap: 22px", tab)

    def test_group_heading_has_icon_and_title(self):
        self.assertIn('class="sgroup-head group-heading group-heading--collapsible"', SECTION)
        self.assertIn('class="gi"', SECTION)
        self.assertIn(':icon="group.icon"', SECTION)
        self.assertIn("{{ group.title}}", SECTION)
        # 可折叠与修改圆点保留。
        self.assertIn("group-heading--collapsible", SECTION)
        self.assertIn("group-modified-dot", SECTION)
        self.assertIn("group-field-count", SECTION)

    def test_no_global_css_added(self):
        # §8.3 合规：只允许 scoped/局部覆盖，不新增全局 CSS。
        for source, name in ((SECTION, "ConfigSection"), (SIDEBAR, "ConfigSidebar")):
            styles = re.findall(r"<style[^>]*>", source)
            self.assertTrue(styles, name)
            for tag in styles:
                self.assertIn("scoped", tag, name)
            self.assertNotIn(":global(", source, name)


class TestFieldRows(unittest.TestCase):
    """字段行：标题 + 说明在左，控件在右；单列满宽。"""

    def test_row_shell_label_and_control(self):
        # 3.9.8：行壳改 AppleSettingsRow（原型 .srow）：标题/说明经 :title/
        # :description 传入，行内是左 .meta（标题 .lt + 说明 .ld）右 .ctl。
        self.assertIn("<AppleSettingsRow", SECTION)
        self.assertIn('v-if="isRowField(field)"', SECTION)
        self.assertIn(':title="field.label"', SECTION)
        self.assertIn(':description="field.hint"', SECTION)
        self.assertIn('class="srow"', APPLE_ROW)
        self.assertIn('class="meta"', APPLE_ROW)
        self.assertIn('class="lt"', APPLE_ROW)
        self.assertIn('class="ld"', APPLE_ROW)
        self.assertIn('class="ctl"', APPLE_ROW)

    def test_row_css_title_left_control_right(self):
        # 3.9.8：行样式由原型 CSS 的 .srow/.meta/.lt/.ld/.ctl/.switch 给——
        # 标题左、控件右（.meta 占满剩余宽，.ctl 贴右）；行间分隔是 border-top，
        # 首行无顶边（.srow:first-child）。
        row = _style_block(PROTO_CSS, ".srow")
        self.assertIn("display:flex", row)
        self.assertIn("align-items:center", row)
        self.assertIn("border-top:1px solid var(--hair2)", row)
        self.assertNotIn("border-bottom", row)
        self.assertIn(".srow:first-child{ border-top:none; }", PROTO_CSS)
        label = _style_block(PROTO_CSS, ".srow .meta")
        self.assertIn("flex:1", label)
        title = _style_block(PROTO_CSS, ".srow .lt")
        self.assertIn("font-size:.875rem", title)
        hint = _style_block(PROTO_CSS, ".srow .ld")
        self.assertIn("font-size:.76rem", hint)
        control = _style_block(PROTO_CSS, ".srow .ctl")
        self.assertIn("flex:none", control)
        self.assertIn("align-items:center", control)
        # 开关是原型 .switch（46×28 固定尺寸），由 .ctl 贴右，不撑满控件列。
        switch = _style_block(PROTO_CSS, ".switch")
        self.assertIn("width:46px", switch)
        self.assertIn("height:28px", switch)

    def test_single_column_full_width(self):
        # 3.9.8：不再用 v-row/v-col 两列栅格——每字段一行 AppleSettingsRow，
        # 单列满宽是结构本身，不再由 :cols 保证。
        self.assertNotIn(':cols="12"', SECTION)
        self.assertNotIn(':sm="field.cols || 6"', SECTION)
        self.assertNotIn(':md="field.cols || 6"', SECTION)
        self.assertNotIn("<v-row", SECTION)
        self.assertNotIn("<v-col", SECTION)
        self.assertIn("<AppleSettingsRow", SECTION)

    def test_row_field_partition(self):
        body = _function_body(SECTION, "isRowField")
        self.assertIn("ROW_EXCLUDED_FIELD_TYPES.has(field?.type)", body)
        for excluded in (
            '"account"', '"info"', '"media-library-webhook"',
            '"test-source"', '"test-auto-subscribe"', '"hdhive-oauth"',
            '"cleanup-residue"', '"checkin-timeline"',
            '"region-media-map"', '"priority-order"', '"online-documents"',
        ):
            self.assertIn(excluded, SECTION)

    def test_row_controls_do_not_repeat_label_hint(self):
        # 行标题就是 label：行内控件不再自带 :label/:hint，避免重复。
        self.assertNotIn(':label="field.label"', SECTION)
        self.assertNotIn(':hint="field.hint"', SECTION)
        # 多选弹窗触发框用 hide-label（触发框本身不画 label，弹窗标题仍用 field.label）。
        self.assertIn("hide-label", SECTION)
        self.assertIn("hideLabel: {", MULTI_SELECT)
        self.assertIn("<h3>{{ field.label }}</h3>", MULTI_SELECT)

    def test_panel_fields_still_render_full_row(self):
        # 3.9.8：面板型字段改 v-else-if 链（不再包一层 <template v-else>），
        # 仍整行渲染、不进 .srow：排在 AppleSettingsRow 的 v-if 之后。
        self.assertLess(
            SECTION.index('v-if="isRowField(field)"'),
            SECTION.index("field.type === 'account'"),
        )
        for marker in (
            "field.type === 'account'",
            "field.type === 'info'",
            "field.type === 'media-library-webhook'",
            "field.type === 'checkin-timeline'",
            "field.type === 'online-documents'",
        ):
            self.assertIn(marker, SECTION)


class TestBottomBarSave(unittest.TestCase):
    """底部通栏放保存配置：只放已有的保存相关操作，不发明新按钮。"""

    def test_footer_has_save_config(self):
        template = _template_of(CONFIG)
        footer = template[template.index('<footer class="dock">'):]
        footer = footer[: footer.index("</footer>")]
        # 3.9.8：底栏是原型 .dock——左侧粉色智能体检 / 中间 spacer / 右侧
        # tonal 全量生成STRM + primary #btn-save 保存配置（全页唯一保存入口）。
        self.assertIn("智能体检", footer)
        self.assertIn('@click="doctorVisible = true"', footer)
        self.assertIn("全量生成STRM", footer)
        self.assertIn('@click="fullStrm"', footer)
        self.assertIn(':disabled="fullStrmRunning"', footer)
        self.assertIn("保存配置", footer)
        self.assertIn('id="btn-save"', footer)
        self.assertIn('@click="save"', footer)
        self.assertIn(':disabled="saving"', footer)
        # 旧 Dock 的全量同步与清理缓存不保留；捐赠不进 CSX。
        self.assertNotIn("全量同步", footer)
        self.assertNotIn("fullSync", footer)
        self.assertNotIn("清理缓存", footer)
        self.assertNotIn("捐赠", footer)

    def test_footer_is_static_full_width_bar(self):
        # 3.9.8：底栏是原型 .dock（in-flow 静态通栏：无 position，不 fixed/sticky，
        # 顶边 hair2 分隔，玻璃底 blur(18px) saturate(160%)）。
        dock = _style_block(PROTO_CSS, ".dock")
        self.assertIn("border-top:1px solid var(--hair2)", dock)
        self.assertIn("backdrop-filter:blur(18px) saturate(160%)", dock)
        self.assertIn("flex:none", dock)
        self.assertNotIn("position: fixed", dock)
        self.assertNotIn("position: sticky", dock)
        self.assertNotIn("position: absolute", dock)


class TestNarrowScreenFlatList(unittest.TestCase):
    """390px 窄屏：扁平列表无卡片内边距，行上下堆叠，不贴边。"""

    def test_mobile_group_has_no_card_padding(self):
        # 3.9.12：一卡一组是 intentional——每组包进 .sgroup-card（白卡 +
        # 组头进卡头，样式在原型 CSS 的 .csx-scope .sgroup-card）；.sgroup
        # 本身仍只有组距，不加内边距；ConfigSection 的 ≤959px 释放块已删。
        group = _style_block(PROTO_CSS, ".sgroup")
        self.assertNotIn("padding", group)
        self.assertNotIn("border-radius", group)
        self.assertNotIn("@media (max-width: 959px)", SECTION, "ConfigSection 的 ≤959px 释放块已删")
        card = _style_block(PROTO_CSS, ".csx-scope .sgroup-card")
        self.assertIn("border-radius:14px", card.replace(" ", ""), "每组白卡须是 14px 圆角")
        self.assertIn("background:var(--card)", card.replace(" ", ""), "每组白卡须用 var(--card) 底")

    def test_mobile_rows_stack(self):
        # 3.9.8：窄屏行堆叠走原型 .srow.wide（≤599px 时宽行控件占满整行，
        # flex-wrap 换行）与 AppleSettingsRow 的 .srow--vertical（纵向行上下堆叠）。
        wide = _style_block(PROTO_CSS, ".srow.wide")
        self.assertIn("flex-wrap:wrap", wide)
        self.assertIn(".srow.wide .ctl{ margin-left:0; max-width:none; flex-basis:100%; }", PROTO_CSS)
        vertical = _style_block(APPLE_ROW, ".srow--vertical")
        self.assertIn("flex-direction: column", vertical)

    def test_mobile_content_padding_keeps_side_margin(self):
        # 3.9.8：窄屏左右各留 12px 边距——原型 CSS：≤960px 时 .stage-scroll
        # padding 左右 12px，≤700px 时 .dock 左右 12px；弹窗壳在 ≤768px 全屏。
        self.assertIn(".stage-scroll{ padding:14px 12px 22px; }", PROTO_CSS)
        self.assertIn(".dock{ padding:10px 12px; }", PROTO_CSS)
        self.assertIn(".sidebar{ width:auto; border-right:none;", PROTO_CSS)

    def test_mobile_nav_not_lost(self):
        # 3.9.8：移动端不用抽屉也不用胶囊页签——同一份 .nav 在 ≤960px 时变横条
        #（原型 CSS 媒体查询：.nav 横向可滚，.nav-item 不压缩）。
        self.assertIn('class="nav"', SIDEBAR)
        self.assertIn('class="nav-item"', SIDEBAR)
        self.assertNotIn("mobile-nav-tabs", SIDEBAR)
        self.assertNotIn("mobile-nav-groups", SIDEBAR)
        self.assertNotIn("mobile-nav-items", SIDEBAR)
        self.assertNotIn("mobile-group-tab", SIDEBAR)
        self.assertIn(".nav{ flex-direction:row; overflow-x:auto; scrollbar-width:none; padding-bottom:2px; }", PROTO_CSS)
        self.assertIn(".nav-item{ flex:none; }", PROTO_CSS)

    def test_no_horizontal_overflow_sources(self):
        tab_content = _style_block(SECTION, ".config-tab-content")
        self.assertIn("max-width: 100%", tab_content)
        self.assertIn("min-width: 0", tab_content)
        # 3.9.12：横向裁剪从 .config-tab-content（overflow:hidden）移到
        # 唯一滚动体 .stage-scroll（Config.vue ≤960px 块 overflow-x:hidden）；
        # .config-tab-content 改 overflow:visible，不得再裁剪。
        self.assertIn("overflow: visible", tab_content)
        self.assertNotIn("overflow: hidden", tab_content)
        section_scroll = _style_block(SECTION, ".config-section-scroll")
        self.assertIn("overflow: visible", section_scroll)
        self.assertNotIn("overflow-x", section_scroll)
        block960 = _media_block(CONFIG, "@media (max-width: 960px)")
        stage_scroll = _style_block(block960, ".config-main-body > .stage-scroll")
        self.assertIn("overflow-x: hidden", stage_scroll, "横向裁剪须在滚动体 .stage-scroll 上")
        # 3.9.8：v-row dense 的 -4px 横向负边距已随栅格删除；子页切换改原型
        # .seg（横向可滚、不撑宽容器），下拉菜单已删。
        self.assertNotIn("<v-row", SECTION)
        self.assertNotIn("<v-col", SECTION)
        self.assertNotIn("subtab-dropdown-menu", SECTION)
        seg = _style_block(PROTO_CSS, ".seg")
        self.assertIn("max-width:100%", seg)
        self.assertIn("overflow-x:auto", seg)


class TestSettingsStructureUnchanged(unittest.TestCase):
    """结构不动：6 任务组、常用、搜索、⌘S/⌘K、脏态徽标全保留。"""

    def test_desktop_sidebar_plus_content_layout(self):
        layout = _style_block(CONFIG, ".config-layout")
        self.assertIn("flex-direction: row", layout)
        self.assertIn('<main class="config-main">', CONFIG)

    def test_nav_groups_and_common_kept(self):
        # 3.9.8：左栏按原型只有 6 个任务组（常用设置组按原型删出导航）；
        # 常用设置本身仍保留：buildCommonSection 还在，allSections 里仍排第一。
        for name in ("基础设置", "订阅同步", "网盘管理", "STRM生成", "其他功能", "系统配置"):
            self.assertIn(f'name: "{name}"', CONFIG)
        self.assertNotIn('name: "常用设置"', CONFIG)
        self.assertIn("function buildCommonSection(", CONFIG)
        self.assertIn('value: "common"', CONFIG)
        self.assertIn("const allSections = computed(() => [commonSection.value,", CONFIG)

    def test_search_and_shortcuts_kept(self):
        self.assertIn("searchQuery", CONFIG)
        self.assertIn("searchResults", CONFIG)
        self.assertIn("onSearchSelect", CONFIG)
        shortcuts = _function_body(CONFIG, "handleConfigShortcuts")
        self.assertIn('key === "s"', shortcuts)
        self.assertIn('key === "k"', shortcuts)
        self.assertIn("sidebarRef", CONFIG)

    def test_dirty_badge_kept_and_advanced_toggle_removed(self):
        self.assertIn("有未保存修改", CONFIG)
        self.assertIn("已同步", CONFIG)
        self.assertIn("restoreConfig", CONFIG)
        self.assertIn("isDirty", CONFIG)
        # 3.7.7：全局“显示高级设置”开关已删——高级字段改随所在组收进
        # “高级 · 原标题”默认折叠组（fields.js 的 markAdvancedGroups）。
        self.assertNotIn('label="显示高级设置"', SIDEBAR)
        self.assertNotIn("showAdvanced", CONFIG)

    def test_rate_limit_429_fields_untouched_in_settings_files(self):
        # 429 字段不在 3.7.5 范围内：设置页文件前后端一行不碰 429。
        for source in (SECTION, CONFIG, SIDEBAR, MULTI_SELECT):
            self.assertNotIn("429", source)


if __name__ == "__main__":
    unittest.main()
