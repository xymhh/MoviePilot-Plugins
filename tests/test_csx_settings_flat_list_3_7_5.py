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
        # 3.8.1：搜索框改原生 .csx-search-box（input + 放大镜图标，
        # 不再是 Vuetify v-text-field），仍在品牌栏之下、导航之上。
        template = _template_of(SIDEBAR)
        self.assertIn('class="csx-search-box"', template)
        self.assertIn('placeholder="搜索设置 (⌘K)"', SIDEBAR)
        self.assertIn("<input", SIDEBAR)
        self.assertNotIn('prepend-inner-icon="mdi-magnify"', SIDEBAR)
        self.assertLess(
            template.index("csx-search-box"), template.index("csx-nav")
        )
        self.assertLess(
            template.index("sidebar-brand"), template.index("csx-search-box")
        )

    def test_sidebar_search_shares_query_with_config(self):
        self.assertIn("searchQuery: { type: String, default: \"\" }", SIDEBAR)
        self.assertIn('"update:searchQuery"', SIDEBAR)
        self.assertIn(
            ':search-query="searchQuery"', CONFIG,
        )
        self.assertIn('@update:search-query="searchQuery = $event"', CONFIG)
        # 搜索状态仍由 Config.vue 持有，搜索结果区不动。
        self.assertIn('const searchQuery = ref("")', CONFIG)
        self.assertIn("const isSearching = computed(", CONFIG)
        self.assertIn('class="config-search-results"', CONFIG)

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
        # 3.8.1：桌面端导航改主题 .csx-nav（分组标题 .csx-nav-group-title
        # + 40px 项 .csx-nav-item + 26px 渐变图标盒 .csx-ni + pill 计数
        # .csx-nav-count）；sidebar-active-pill 已删（选中态改
        # .csx-nav-item--active 卡片底 + hair2 边框）。
        template = _template_of(SIDEBAR)
        self.assertIn("csx-nav-group-title", template)
        self.assertIn("csx-nav-item", template)
        self.assertIn("csx-nav-count", template)
        self.assertIn(':icon="section.icon"', template)
        # 计数徽标：该分类下已开启的开关数，0 不显示。
        self.assertIn("sectionCounts[section.value]", SIDEBAR)
        self.assertIn("sectionCountsReady[section.value]", SIDEBAR)
        self.assertIn("csx-nav-item--active", template)
        self.assertNotIn("sidebar-active-pill", template)

    def test_sidebar_width_kept_236px(self):
        # 3.8.0：左栏 236px（复刻原型），不再是 162px。
        sidebar = _style_block(SIDEBAR, ".config-sidebar")
        self.assertIn("width: 236px", sidebar)
        self.assertIn("flex: 0 0 236px", sidebar)


class TestFlatGroupList(unittest.TestCase):
    """右侧扁平分组列表：分组标题带图标，无卡片样式，组间分隔线。"""

    def test_group_has_no_card_styles(self):
        self.assertIn('<section class="config-group">', SECTION)
        card = _style_block(SECTION, ".config-group")
        self.assertIn("background: transparent", card)
        self.assertIn("border: none", card)
        self.assertIn("border-radius: 0", card)
        self.assertIn("padding: 0", card)
        self.assertNotIn("rgba(var(--v-theme-on-surface), 0.02)", card)
        self.assertNotIn("border: 1px solid", card)
        self.assertNotIn("border-radius: 12px", card)
        # 整个 ConfigSection 样式里不再有 12px 卡片圆角。
        styles = re.findall(r"<style[^>]*>(.*?)</style>", SECTION, re.DOTALL)
        self.assertNotIn("border-radius: 12px", "\n".join(styles))

    def test_divider_between_groups(self):
        # 3.8.1：组间不再画 v-divider 分隔——组与组之间 22px 间距
        #（--csx-config-group-gap），分隔线与 .config-group-divider 一并删除。
        self.assertNotIn("<v-divider", SECTION)
        self.assertNotIn("config-group-divider", SECTION)
        group = _style_block(SECTION, ".config-group")
        self.assertIn("margin-bottom: var(--csx-config-group-gap)", group)

    def test_group_heading_has_icon_and_title(self):
        self.assertIn("group-heading-icon", SECTION)
        self.assertIn("group-title", SECTION)
        self.assertIn(':icon="group.icon"', SECTION)
        self.assertIn("{{ group.title }}", SECTION)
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
        self.assertIn('<div v-if="isRowField(field)" class="config-field-row">', SECTION)
        self.assertIn('<div class="config-field-label">', SECTION)
        self.assertIn('<span class="config-field-title">{{ field.label }}</span>', SECTION)
        self.assertIn('<span v-if="field.hint" class="config-field-hint">{{ field.hint }}</span>', SECTION)
        self.assertIn('<div class="config-field-control">', SECTION)

    def test_row_css_title_left_control_right(self):
        row = _style_block(SECTION, ".config-field-row")
        self.assertIn("display: flex", row)
        self.assertIn("align-items: center", row)
        # 3.8.1：行间分隔改 border-top（首行无顶边），替代旧 border-bottom。
        self.assertIn("border-top: 1px solid var(--csx-border-hair-2", row)
        self.assertNotIn("border-bottom: 1px solid rgba(var(--v-border-color), 0.08)", row)
        label = _style_block(SECTION, ".config-field-label")
        self.assertIn("flex: 1 1 auto", label)
        title = _style_block(SECTION, ".config-field-title")
        self.assertIn("font-size: 0.875rem", title)
        hint = _style_block(SECTION, ".config-field-hint")
        self.assertIn("font-size: 0.76rem", hint)
        control = _style_block(SECTION, ".config-field-control")
        self.assertIn("flex: 0 0 320px", control)
        self.assertIn("justify-content: flex-end", control)
        # 开关不撑满控件列，贴右对齐。
        switch = _style_block(SECTION, ".config-field-control > .config-switch")
        self.assertIn("width: auto", switch)
        self.assertIn("margin-left: auto", switch)

    def test_single_column_full_width(self):
        self.assertIn(':cols="12"', SECTION)
        self.assertNotIn(':sm="field.cols || 6"', SECTION)
        self.assertNotIn(':md="field.cols || 6"', SECTION)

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
        # 多选弹窗触发框用 hide-label（弹窗标题仍用 field.label）。
        self.assertIn("hide-label", SECTION)
        self.assertIn("hideLabel: {", MULTI_SELECT)
        self.assertIn(":label=\"hideLabel ? undefined : field.label\"", MULTI_SELECT)

    def test_panel_fields_still_render_full_row(self):
        self.assertIn("<template v-else>", SECTION)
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
        footer = template[template.index('<footer class="config-actions">'):]
        footer = footer[: footer.index("</footer>")]
        # 3.8.1：底栏是 Dock——左侧粉色智能体检 / 中间 spacer / 右侧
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
        actions = _style_block(CONFIG, ".config-actions")
        self.assertIn("position: relative", actions)
        self.assertIn("border-top: 1px solid", actions)
        self.assertNotIn("position: fixed", actions)
        self.assertNotIn("position: sticky", actions)


class TestNarrowScreenFlatList(unittest.TestCase):
    """390px 窄屏：扁平列表无卡片内边距，行上下堆叠，不贴边。"""

    def test_mobile_group_has_no_card_padding(self):
        mobile = _media_block(SECTION, "@media (max-width: 720px)")
        group = _style_block(mobile, ".config-group")
        self.assertIn("padding: 0", group)
        self.assertIn("border-radius: 0", group)
        self.assertNotIn("padding: 12px 12px 14px", group)

    def test_mobile_rows_stack(self):
        mobile = _media_block(SECTION, "@media (max-width: 720px)")
        row = _style_block(mobile, ".config-field-row")
        self.assertIn("flex-direction: column", row)
        control = _style_block(mobile, ".config-field-control")
        self.assertIn("max-width: none", control)

    def test_mobile_content_padding_keeps_side_margin(self):
        mobile = _media_block(CONFIG, "@media (max-width: 768px)")
        window_section = _style_block(mobile, ".config-window-section")
        # 左右各 12px：390px 屏上内容离视口边 12px，不贴边。
        self.assertIn("padding: 8px 12px 16px", window_section)
        actions = _style_block(mobile, ".config-actions")
        self.assertIn("padding-inline: 12px", actions)
        # 3.8.1：搜索框改原生 .csx-search-box（主题样式）。
        sidebar = _media_block(SIDEBAR, "@media (max-width: 768px)")
        self.assertIn("csx-search-box", sidebar)

    def test_mobile_nav_not_lost(self):
        # 移动端不用抽屉：单行横滑页签（3.7.7 原型定版）保留。
        self.assertIn("mobile-nav-tabs", SIDEBAR)
        self.assertNotIn("mobile-nav-groups", SIDEBAR)
        self.assertNotIn("mobile-nav-items", SIDEBAR)
        self.assertNotIn("mobile-group-tab", SIDEBAR)
        mobile_sidebar = _media_block(SIDEBAR, "@media (max-width: 768px)")
        self.assertIn(".mobile-nav-tabs", mobile_sidebar)
        self.assertNotIn(".mobile-nav-groups", mobile_sidebar)
        self.assertNotIn(".mobile-nav-items", mobile_sidebar)

    def test_no_horizontal_overflow_sources(self):
        tab_content = _style_block(SECTION, ".config-tab-content")
        self.assertIn("max-width: 100%", tab_content)
        self.assertIn("min-width: 0", tab_content)
        self.assertIn("overflow: hidden", tab_content)
        section_scroll = _style_block(SECTION, ".config-section-scroll")
        self.assertIn("overflow-x: hidden", section_scroll)
        # 3.8.1：字段行外层即主题 .csx-bezel，v-row dense 的 -4px 横向
        # 负边距已收掉（margin-inline: 0），卡片不再比容器宽 8px。
        fields_row = _style_block(SECTION, ".config-fields-row")
        self.assertIn("margin-inline: 0", fields_row)
        self.assertIn("width: 100%", fields_row)
        self.assertIn(':cols="12"', SECTION)
        field_col = _style_block(SECTION, ".config-field-col")
        self.assertIn("min-width: 0", field_col)
        dropdown = _style_block(SECTION, ".subtab-dropdown-menu")
        self.assertIn("max-width: calc(100vw - 24px)", dropdown)


class TestSettingsStructureUnchanged(unittest.TestCase):
    """结构不动：6 任务组、常用、搜索、⌘S/⌘K、脏态徽标全保留。"""

    def test_desktop_sidebar_plus_content_layout(self):
        layout = _style_block(CONFIG, ".config-layout")
        self.assertIn("flex-direction: row", layout)
        self.assertIn('<main class="config-main">', CONFIG)

    def test_nav_groups_and_common_kept(self):
        # 3.8.0：6 个任务组改名重组（基础设置/订阅同步/网盘管理/
        # STRM生成/其他功能/系统配置），常用设置仍排第一。
        for name in ("常用设置", "基础设置", "订阅同步", "网盘管理", "STRM生成", "其他功能", "系统配置"):
            self.assertIn(f'name: "{name}"', CONFIG)
        self.assertIn('value: "common"', CONFIG)

    def test_search_and_shortcuts_kept(self):
        self.assertIn("searchQuery", CONFIG)
        self.assertIn("isSearching", CONFIG)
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
