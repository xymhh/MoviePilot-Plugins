"""3.7.5 已取代本文件的卡片断言：设置组按 115STRM 截图改回扁平列表
（见 tests/test_csx_settings_flat_list_3_7_5.py）；本文件保留折叠、
窄屏、结构断言，卡片相关断言随结构翻转（3.7.4“旧断言随结构翻转”先例）。

3.7.3：设置页重做——配置项按组渲染为卡片，可折叠，默认展开。

改前（3.7.2）：ConfigSection 的 `.config-group` 只是 plain 分组外框
（margin-bottom + 标题 + 组间 v-divider），不是卡片；折叠默认只展开
首组与有修改的组（1.10.5 的 seedExpandedGroups）。
改后：每组是卡片（边框 + 底色 + 圆角 + 内边距），组间不再画 divider；
无手动折叠记录时默认全部展开，用户手动折叠的选择仍记 localStorage。

只改呈现：设置结构不动（6 任务组、常用、搜索、⌘S/⌘K、脏态徽标全
保留），不改字段、不改后端、不加新功能；429 字段不在范围内，
Config.vue / ConfigSection.vue 前后端一行不碰 429。
桌面端左侧边栏 + 右侧内容、移动端两行顶部导航均已是现状，本文件
只锁定不回归，不重写。

窄屏（390px）兜底：云浏览器测不了窄屏，用构建产物 + 代码审查 +
本文件静态断言兜底——设置内容区与卡片左右留白 ≥12px、无横向溢出
的样式源头（max-width/min-width/box-sizing/overflow-x）逐项锁定。

运行：``cd <repo> && python -m unittest tests.test_csx_settings_cards_3_7_3 -v``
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
PROTO_CSS = _read(os.path.join("styles", "csx-prototype.css"))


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


class TestSettingsGroupCards(unittest.TestCase):
    """3.7.5：每组是扁平列表（无卡片样式），组间画分隔线（3.7.3 卡片作废）。"""

    def test_group_renders_as_flat_list(self):
        # 3.9.8：每组是原型 .sgroup 扁平列表（只有 margin-bottom:22px 组距，
        # 无卡片样式），组头在行之上。
        self.assertIn('<section v-else class="sgroup"', SECTION)  # 3.9.15：空组用 v-show 隐藏，标签前缀不变
        self.assertNotIn('<section class="config-group">', SECTION)
        self.assertIn(".sgroup{ margin-bottom:22px; }", PROTO_CSS, "组间只有 22px 间距，无卡片样式")

    def test_divider_between_groups(self):
        # 3.9.8：组间不再画 v-divider 分隔——组与组之间 22px 间距
        #（原型 .sgroup margin-bottom），分隔线与 .config-group-divider 一并删除。
        self.assertNotIn("<v-divider", SECTION)
        self.assertNotIn("config-group-divider", SECTION)
        self.assertIn(".sgroup{ margin-bottom:22px; }", PROTO_CSS)

    def test_no_global_css_added(self):
        # §8.3 合规：只允许 scoped/局部覆盖，不新增全局 CSS。
        styles = re.findall(r"<style[^>]*>", SECTION)
        self.assertTrue(styles)
        for tag in styles:
            self.assertIn("scoped", tag)
        self.assertNotIn(":global(", SECTION)


class TestGroupFoldDefaultExpanded(unittest.TestCase):
    """可折叠：默认展开核心组、“高级”组默认折叠；手动选择仍记 localStorage。"""

    def test_default_expands_all_groups(self):
        seed = _function_body(SECTION, "seedExpandedGroups")
        # 3.7.7：无存储记录时默认展开核心组；“高级”组（defaultCollapsed）
        # 默认折叠，用户点开后按标题记入 localStorage，下次照旧。
        self.assertIn("!group.defaultCollapsed", seed)
        self.assertIn("for (const group of visibleGroups.value)", seed)
        # 1.10.5 的“只展开首组与有修改的组”已作废，不得再出现。
        self.assertNotIn("visible[0].title", seed)
        self.assertNotIn("groupHasChanges(group)", seed)

    def test_manual_fold_choice_still_persisted(self):
        seed = _function_body(SECTION, "seedExpandedGroups")
        self.assertIn("readStoredFoldState()", seed)
        self.assertIn("new Set(stored || [])", seed)
        self.assertIn("saveFoldState()", SECTION)
        self.assertIn(
            'const GROUP_FOLD_STORAGE_PREFIX = "csx-config-expanded-groups:"',
            SECTION,
        )

    def test_heading_toggles_and_fields_collapse(self):
        self.assertIn("group-heading--collapsible", SECTION)
        self.assertIn('role="button"', SECTION)
        self.assertIn(':aria-expanded="isGroupExpanded(group)"', SECTION)
        self.assertIn('@click="toggleGroup(group)"', SECTION)
        # 3.9.8：字段行是原型 .srow（AppleSettingsRow），组折叠只 v-show
        # 包一层 div，不再有 v-row 字段行。
        self.assertIn(
            '<div v-show="isGroupExpanded(group)">',
            SECTION,
        )
        self.assertIn("<AppleSettingsRow", SECTION)
        self.assertNotIn("config-fields-row", SECTION)
        self.assertIn(
            ':icon="isGroupExpanded(group)? \'mdi-chevron-down\': \'mdi-chevron-right\'"',
            SECTION,
        )

    def test_fold_toolbar_removed_3_9_12(self):
        # 3.9.12：group-fold-toolbar 已删（原型之外）；“全部展开/全部收起”
        # 按钮与两个函数随之删除；逐组折叠（toggleGroup）仍在。
        # 源码注释里仍有删除说明文字，故用函数定义、元素 class 与按钮
        # 文本断言，不用整词断言。
        self.assertNotIn("function expandAllGroups()", SECTION)
        self.assertNotIn("function collapseAllGroups()", SECTION)
        self.assertNotIn(">全部展开<", SECTION)
        self.assertNotIn(">全部收起<", SECTION)
        self.assertNotIn('class="group-fold-toolbar"', SECTION)
        self.assertIn("function toggleGroup(group)", SECTION)

    def test_headingless_groups_stay_expanded(self):
        # 无标题分组（hideHeading，如驱动 schema 的账号组）没有可点的
        # 折叠头，必须始终展开，否则整块卡片会是空白。
        expanded = _function_body(SECTION, "isGroupExpanded")
        self.assertIn("if (group.hideHeading) return true", expanded)


class TestNarrowScreenNoOverflow(unittest.TestCase):
    """390px 窄屏：设置内容左右留白、无横向溢出（静态断言兜底）。"""

    def test_mobile_content_padding_keeps_side_margin(self):
        # 3.9.8：窄屏内容区留白在原型 CSS——≤960px 时 .stage-scroll
        # padding 14px 12px 22px，左右各 12px，不贴边；Dock 700px 下
        # padding 10px 12px。
        self.assertIn(".stage-scroll{ padding:14px 12px 22px; }", PROTO_CSS)
        self.assertIn(".dock{ padding:10px 12px; }", PROTO_CSS)
        self.assertIn('class="search-box"', SIDEBAR, "侧栏搜索框仍在")

    def test_mobile_group_has_no_card_padding(self):
        # 3.9.8：.sgroup 在任何宽度下都没有卡片内边距——原型 CSS 里它
        # 只有 margin-bottom:22px；字段离视口边只剩内容区 12px。
        self.assertIn(".sgroup{ margin-bottom:22px; }", PROTO_CSS)
        self.assertNotIn("padding: 12px 12px 14px", PROTO_CSS)

    def test_no_horizontal_overflow_sources(self):
        # 内容区与卡片不得撑出父级宽度。
        # 3.9.12：滚动体是 Config.vue 的内层 .stage-scroll——横向收敛在
        # 它（≤960px 时 overflow-x:hidden）与 .config-tab-content 的
        # min-width:0；.config-tab-content / .config-section-scroll 按
        # 115STRM 架构只做 min-height:0 + overflow:visible，不再自己裁剪
        #（否则内层滚动体被截断）。
        tab_content = _style_block(SECTION, ".config-tab-content")
        self.assertIn("max-width: 100%", tab_content)
        self.assertIn("min-width: 0", tab_content)
        self.assertIn("overflow: visible", tab_content)
        section_scroll = _style_block(SECTION, ".config-section-scroll")
        self.assertIn("overflow: visible", section_scroll)
        mobile = _media_block(CONFIG, "@media (max-width: 960px)")
        stage_scroll = _style_block(mobile, ".config-main-body > .stage-scroll")
        self.assertIn("overflow-x: hidden", stage_scroll)
        # 3.9.8：v-row 字段行已删（无 -4px 负边距源头），字段列与渠道
        # 下拉一并删除；segbar 自带横向滚动兜底。
        self.assertNotIn("<v-row", SECTION)
        self.assertNotIn("<v-col", SECTION)
        self.assertNotIn("config-fields-row", SECTION)
        self.assertNotIn("config-field-col", SECTION)
        self.assertNotIn("subtab-dropdown-menu", SECTION)
        self.assertIn(".seg{", PROTO_CSS)
        self.assertIn("overflow-x:auto", PROTO_CSS)

    def test_mobile_nav_not_lost(self):
        # 3.9.8：移动端胶囊页签（mobile-nav-tabs）已删，导航就是侧栏
        # .nav——≤960px 时原型 CSS 把它改成单行横滑（flex-direction:row +
        # overflow-x:auto），导航不得在窄屏下丢失。
        self.assertIn('class="nav"', SIDEBAR)
        self.assertIn('class="nav-item"', SIDEBAR)
        self.assertNotIn("mobile-nav-tabs", SIDEBAR)
        self.assertNotIn("mobile-nav-groups", SIDEBAR)
        self.assertNotIn("mobile-nav-items", SIDEBAR)
        self.assertNotIn("mobile-group-tab", SIDEBAR)
        self.assertIn(".nav{ flex-direction:row; overflow-x:auto;", PROTO_CSS)
        self.assertIn(".nav-item{ flex:none; }", PROTO_CSS)


class TestSettingsStructureUnchanged(unittest.TestCase):
    """结构不动：6 任务组、常用、搜索、⌘S/⌘K、脏态徽标全保留。"""

    def test_desktop_sidebar_plus_content_layout(self):
        # 桌面端左侧边栏 + 右侧内容：flex 行布局，侧栏 236px 固定宽
        # （3.8.0 复刻原型：左栏 236px，宽度在原型 CSS .sidebar 里）。
        layout = _style_block(CONFIG, ".config-layout")
        self.assertIn("flex-direction: row", layout)
        self.assertIn("width:236px; flex:none;", PROTO_CSS, "侧栏 236px 固定宽")
        self.assertIn('<main class="config-main">', CONFIG)

    def test_nav_groups_and_common_kept(self):
        # 3.9.8（移植规格 §2.3 C-2）：导航只剩 6 个任务组（基础设置/
        # 订阅同步/网盘管理/STRM生成/其他功能/系统配置），“常用设置”
        # 已从导航移除；buildCommonSection 仍保留（供可能恢复时用），
        # 不再进导航。
        for name in ("基础设置", "订阅同步", "网盘管理", "STRM生成", "其他功能", "系统配置"):
            self.assertIn(f'name: "{name}"', CONFIG)
        self.assertNotIn('name: "常用设置"', CONFIG, "3.9.8 常用设置已从导航移除")
        self.assertIn("buildCommonSection", CONFIG, "常用组 builder 仍保留")
        self.assertIn('value: "common"', CONFIG)

    def test_search_and_shortcuts_kept(self):
        # 3.9.8：搜索框改原型 .search-box（侧栏顶部，ConfigSidebar），
        # 占位“搜索功能、路径或配置 (⌘K)”；与 Config.vue 共用同一个
        # searchQuery，结果由 searchResults 计算下拉；⌘K 聚焦侧栏搜索框。
        self.assertIn('class="search-box"', SIDEBAR)
        self.assertIn('placeholder="搜索功能、路径或配置 (⌘K)"', SIDEBAR)
        self.assertNotIn("config-search-bar", CONFIG)
        self.assertIn("searchQuery", CONFIG)
        self.assertIn("searchResults", CONFIG)
        self.assertNotIn("isSearching", CONFIG, "3.9.8 整区搜索已改侧栏下拉")
        shortcuts = _function_body(CONFIG, "handleConfigShortcuts")
        self.assertIn('key === "s"', shortcuts)
        self.assertIn('key === "k"', shortcuts)
        self.assertIn("sidebarRef.value?.focusSearch?.()", shortcuts)

    def test_dirty_badge_kept_and_advanced_toggle_removed(self):
        self.assertIn("有未保存修改", CONFIG)
        self.assertIn("已同步", CONFIG)
        self.assertIn("restoreConfig", CONFIG)
        self.assertIn("isDirty", CONFIG)
        # 3.7.7：全局“显示高级设置”开关已删——高级字段改随所在组收进
        # “高级 · 原标题”默认折叠组（fields.js 的 markAdvancedGroups）。
        self.assertNotIn('label="显示高级设置"', SIDEBAR)
        self.assertNotIn("showAdvanced", CONFIG)
        self.assertNotIn("showAdvanced", SIDEBAR)

    def test_rate_limit_429_fields_untouched_in_settings_files(self):
        # 429 字段不在 3.7.3 范围内：设置页两个文件前后端一行不碰 429。
        self.assertNotIn("429", SECTION)
        self.assertNotIn("429", CONFIG)


if __name__ == "__main__":
    unittest.main()
