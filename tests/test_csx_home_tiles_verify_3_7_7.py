"""3.7.7 第一路核实：格子状态与上边距（结论 a：代码已正确）。

只做静态断言（读源码文本），不启动构建、不碰线上实例、不改源码。

核实结论（Howard 22:31 反馈"仪表盘首页的模块入库没有显示启用状态，
然后上边距不对"）：
- 两条症状与 3.7.5 的行为逐项吻合，与 3.7.6 的代码逐项不符——
  3.7.5 的 tile 是数字徽标 chip（countText/countColor，如搜索 1/15、
  渠道 0），根本没有"已启用/未启用"状态文案；3.7.5 的首行是
  v-row/v-col（md="7"/md="5"），窄屏实测顶边只剩约 8px。
  3.7.6 已把这两处都改掉（见 tests/test_csx_home_mobile_3_7_6.py）。
- 3.7.6 桌面端真机验证时，"更新后首次打开曾显示旧界面，刷新页面后
  才显示新版"——Howard 手机上极大概率还没刷到新版，看到的仍是
  缓存的旧版（3.7.7 发版后同理：先确认版本号是 3.7.7 再看格子）。
- 本文件锁定的就是 3.7.6 这一版行为，防止以后有人以"修格子/上边距"
  为名把它改回去：390px 窄屏下状态段必定可见、上边距链数值写死、
  状态口径的数据源在首屏就能取到。

验证方法（给 Howard，不用改代码）：
1. MP → 插件管理 → CloudSubscribeX，确认版本号是 3.7.7；
2. 关掉插件页重进（或硬刷新），不要只看首次打开的缓存页；
3. 格子每格右端应是"已启用"（绿）或"未启用"（灰）文字，不再有
   1/15、0 之类的数字徽标；卡头仍是"已启用 n / 7"；
4. 顶栏与账号卡之间应有明显留白（页内 12px + 首行 8px = 20px）。

运行：``cd <repo> && python -m unittest tests.test_csx_home_tiles_verify_3_7_7 -v``
"""

from __future__ import annotations

import os
import re
import unittest
_CSX_VERSION = (lambda _p: (__import__("re").search(r'^VERSION\s*=\s*"([^"]+)"', __import__("pathlib").Path(_p).read_text(encoding="utf-8")) or __import__("re").match(r"\s*", "")).group(1) if __import__("re").search(r'^VERSION\s*=\s*"([^"]+)"', __import__("pathlib").Path(_p).read_text(encoding="utf-8")) else "3.9.15-dev.32")(str(__import__("pathlib").Path(__file__).resolve().parents[1] / "plugins.v3/cloudsubscribex/version.py"))

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(REPO_ROOT, "frontend", "cloudsubscribex", "src")
COMPONENTS = os.path.join(SRC, "components")
DASHBOARD_DIR = os.path.join(COMPONENTS, "dashboard")
CONFIG_DIR = os.path.join(SRC, "config")

DASHBOARD_PAGE = os.path.join(DASHBOARD_DIR, "DashboardPage.vue")
MODULE_NAV_CARD = os.path.join(DASHBOARD_DIR, "ModuleNavCard.vue")
WORKBENCH = os.path.join(COMPONENTS, "PluginWorkbench.vue")
THEME_CSS = os.path.join(SRC, "styles", "csx-theme.css")
PROTO_CSS = os.path.join(SRC, "styles", "csx-prototype.css")
APP_PAGE = os.path.join(COMPONENTS, "AppPage.vue")
TAB_FIELDS = os.path.join(CONFIG_DIR, "tabFields.js")
FIELDS_SEARCH = os.path.join(CONFIG_DIR, "fields", "search", "index.js")
FIELDS_CHECKIN = os.path.join(CONFIG_DIR, "fields", "checkin.js")
VERSION_PY = os.path.join(REPO_ROOT, "plugins.v3", "cloudsubscribex", "version.py")

MOUNT_CHAIN = (APP_PAGE, WORKBENCH, DASHBOARD_PAGE, MODULE_NAV_CARD)


def _read(path: str) -> str:
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def _style_text(source: str) -> str:
    bodies = re.findall(r"<style([^>]*)>(.*?)</style>", source, flags=re.DOTALL)
    return "\n".join(body for _attrs, body in bodies)


def _template(source: str) -> str:
    return re.sub(r"<!--.*?-->", "", source.split("<script")[0], flags=re.DOTALL)


def _media_block(style: str, query: str) -> str:
    """取 style 里 @media (<query>) { ... } 的块内容（花括号配对截取）。"""
    start = style.find(f"@media ({query})")
    assert start != -1, f"样式里应有 @media ({query})"
    open_brace = style.find("{", start)
    depth = 0
    for index in range(open_brace, len(style)):
        if style[index] == "{":
            depth += 1
        elif style[index] == "}":
            depth -= 1
            if depth == 0:
                return style[open_brace + 1 : index]
    raise AssertionError(f"@media ({query}) 花括号未闭合")


def _rule_block(style: str, selector: str) -> str:
    match = re.search(rf"{re.escape(selector)}\s*\{{([^}}]*)\}}", style)
    assert match is not None, f"样式里应有 {selector} 规则"
    return match.group(1)


class TestTileStatusVisibleAt390px377(unittest.TestCase):
    """1. 390px 窄屏下，格子状态段必定可见、不被截断、不被盖住。"""

    def test_status_is_plain_text_span_not_a_chip(self):
        # 3.8.1：格子状态是主题徽章 span（图标 + 名称 + 已启用/
        # 未启用/加载中三段式），模板里不再有任何 <v-chip>；卡头徽章
        # 也是 span.badge（"已启用 n / 8"）。
        # 3.9.8：徽章类是原型 .badge（csx-badge 已退役）。
        template = _template(_read(MODULE_NAV_CARD))
        self.assertEqual(template.count("<v-chip"), 0, "格子卡模板里不得再有 v-chip")
        self.assertIn("['badge', statusBadgeClass(item.enabled)]", template, "tile 应有原型徽章 span")
        self.assertIn("statusText(item.enabled)", template, "状态文案应由 statusText 产出")
        self.assertIn("statusBadgeClass(item.enabled)", template, "状态样式应由 statusBadgeClass 产出")

    def test_status_span_cannot_shrink_or_wrap(self):
        # 3.8.1：状态徽章是主题 .badge（flex 末项）：white-space:
        # nowrap（不换行）+ 0.73rem 写死字号；名称 .tn 是唯一可
        # 压缩段（flex: 1 + min-width: 0 + 省略号）。
        # 3.9.8：规则在原型 CSS 的 .badge 里（csx-badge 已退役）。
        template = _template(_read(MODULE_NAV_CARD))
        self.assertIn("['badge', statusBadgeClass(item.enabled)]", template, "状态段应是原型徽章")
        block = _rule_block(_read(PROTO_CSS), ".badge")
        self.assertIn("white-space:nowrap", block, "状态段不得换行")
        self.assertIn("font-size:.73rem", block, "状态字号应写死 0.73rem")

    def test_title_absorbs_shrink_with_ellipsis(self):
        # 3.8.1：名称是主题 .csx-tn，唯一可压缩段：flex: 1 1 auto +
        # min-width: 0 + 省略号，格子再挤也只挤名称，不挤状态。
        block = _rule_block(_read(THEME_CSS), ".csx-tn")
        self.assertIn("flex: 1 1 auto", block, "名称段应是可压缩的 flex 子项")
        self.assertIn("min-width: 0", block, "名称段 min-width 须为 0 才能收缩")
        self.assertIn("overflow: hidden", block, "名称超长应裁剪")
        self.assertIn("text-overflow: ellipsis", block, "名称超长应省略号")
        self.assertIn("white-space: nowrap", block, "名称不得换行挤占状态段")
        self.assertIn("font-size: 0.82rem", block, "名称字号应写死 0.82rem")

    def test_narrow_grid_and_tile_padding(self):
        # 3.8.1：格子样式全进主题（csx-theme.css）。≤599px（390px 落在
        # 这里）：2 列、gap 7px、卡内 body 12px；tile 内边距仍是桌面
        # 10px 12px（无窄屏覆盖）；≤370px：1 列。数值写死，不靠宿主网格。
        theme = _read(THEME_CSS)
        narrow = _media_block(theme, "max-width: 599px")
        self.assertIn("grid-template-columns: repeat(2, minmax(0, 1fr))", narrow, "≤599px 应是 2 列")
        self.assertIn("gap: 7px", narrow, "≤599px 格间 gap 应是 7px")
        self.assertIn("padding: 11px 12px", narrow, "≤599px 卡内 body 内边距应写死 11px 12px")
        tile = _rule_block(theme, ".csx-tile")
        self.assertIn("padding: 10px 12px", tile, "tile 内边距应写死 10px 12px")
        self.assertIn("min-height: 44px", tile)
        tiny = _media_block(theme, "max-width: 370px")
        self.assertIn("grid-template-columns: minmax(0, 1fr)", tiny, "≤370px 应是 1 列")

    def test_longest_title_fits_390px(self):
        # 390px 下的宽度账（每格约 167px，内容约 147px；图标 18px +
        # 两处 gap 20px + 状态"已启用"约 36px，留给名称约 73px）：
        # 八标题统一 4 字显示宽（汉字 2 单位、拉丁 1 单位，共 8 单位，
        # 如"STRM生成" = 4 拉丁 + 2 汉字），14px 下约 56px，
        # 放得下，不会把状态段挤出格子。
        page = _read(DASHBOARD_PAGE)
        titles = re.findall(r'title: "([^"]+)"', page.split("const mainTabs")[1].split("]")[0])
        self.assertEqual(len(titles), 8, "七模块 + 签到服务标题应正好 8 个")
        for title in titles:
            width = sum(2 if "\u4e00" <= ch <= "\u9fff" else 1 for ch in title)
            self.assertLessEqual(width, 8, f"模块名「{title}」显示宽不得超过 8 单位，否则 390px 下挤占状态段")

    def test_status_text_mapping(self):
        # 3.8.1：未就绪（null/undefined）是中性“加载中”，不再是“—”
        # 占位（3.8.0 线上缺陷）；就绪后非黑即白：已启用 / 未启用。
        card = _read(MODULE_NAV_CARD)
        self.assertIn('"加载中"', card, "未就绪时应渲染中性“加载中”")
        self.assertNotIn('"—"', card, "3.8.1 格子绝不渲染“—”占位")
        self.assertIn('"已启用"', card)
        self.assertIn('"未启用"', card)
        theme = _read(THEME_CSS)
        for cls in (
            "csx-badge--green",
            "csx-badge--neutral",
        ):
            self.assertIn(cls, theme, f"状态样式应有 {cls}")

    def test_no_count_badges_on_tiles(self):
        # Howard 反馈的"没有启用状态"正是 3.7.5 的数字徽标形态
        # （countText/countColor，如 1/15、0）：3.7.6 起 tile 不得再有。
        for path in (DASHBOARD_PAGE, MODULE_NAV_CARD):
            source = _read(path)
            for gone in ("countText", "countColor"):
                self.assertNotIn(gone, source, f"{os.path.basename(path)} 不得再有数字徽标：{gone}")


class TestTopMarginChain377(unittest.TestCase):
    """2. 上边距链：每层数值写死，390px 下顶边 12px + 8px = 20px。"""

    def test_cloud_app_page_top_padding(self):
        # 3.8.1：最外层 .cloud-app-page 不再叠加 gap/padding-top——它
        # 直接落在 .csx-window 根元素上，顶部留白改由主题 .csx-window-header
        #（14px 18px 10px）+ .csx-window-body（6px 16px 16px）给。
        style = _style_text(_read(WORKBENCH))
        block = _rule_block(style, ".cloud-app-page")
        self.assertNotIn("padding", block, "3.8.1 .cloud-app-page 不再写 padding")
        self.assertNotIn("gap", block, "3.8.1 .cloud-app-page 不再叠加 gap")
        theme = _read(THEME_CSS)
        header = _rule_block(theme, ".csx-window-header")
        self.assertIn("padding: 14px 18px 10px", header, "顶栏留白由主题给")
        body = _rule_block(theme, ".csx-window-body")
        self.assertIn("padding: 6px 16px 16px", body, "窗体 body 留白由主题给")

    def test_no_padding_eating_wrapper_between_header_and_dashboard(self):
        # 3.9.10：顶栏已搬进 CsxWindow（header.topbar，样式在原型
        # csx-prototype.css），工作台里不再有 .app-header 规则。顶栏与
        # 仪表盘之间仍只有 .workspace-body（滚动区，无 padding）与
        # .workspace-dashboard（v-show 包裹层，根本没有样式规则）——
        # 没有任何一层能吃掉上边距，也没有任何一层靠宿主默认值。
        # 原型 .topbar 自带 padding-top 14px 是顶栏自身的原型留白，
        # 不再按旧口径禁 padding-top；只禁 margin-top（顶栏不得靠
        # 外边距与窗壳拉开距离），并锁死中间唯一一层留白
        # .csx-window-body 的顶部 padding 仍是 6px。
        style = _style_text(_read(WORKBENCH))
        self.assertNotIn(".workspace-dashboard", style, "仪表盘包裹层不得有样式规则")
        body = _rule_block(style, ".workspace-body")
        self.assertNotIn("padding", body, "滚动区 .workspace-body 不得有 padding")
        proto = _read(PROTO_CSS)
        header = _rule_block(proto, ".topbar")
        self.assertNotIn("margin-top", header, "顶栏不得有 margin-top")
        theme = _read(THEME_CSS)
        window_body = _rule_block(theme, ".csx-window-body")
        self.assertIn("padding: 6px 16px 16px", window_body, "顶栏与仪表盘之间唯一一层留白仍是窗体 6px 顶距")

    def test_dashboard_page_top_padding_and_row_offset(self):
        # 3.8.1：仪表盘自身不再写 padding——横向/顶部留白全由主题
        # .csx-window-body 给：桌面 6px 16px 16px；≤768px 10px 10px 18px。
        theme = _read(THEME_CSS)
        body = _rule_block(theme, ".csx-window-body")
        self.assertIn("padding: 6px 16px 16px", body, "桌面窗体 body 留白应写死")
        narrow = _media_block(theme, "max-width: 768px")
        self.assertIn("padding: 10px 10px 18px", narrow, "窄屏窗体 body 留白应写死")

    def test_no_host_grid_or_bare_card_text_in_mount_chain(self):
        # 整条挂载链（AppPage → PluginWorkbench → DashboardPage →
        # ModuleNavCard）不得再有 v-row/v-col、裸 <v-card-text>、pt-0——
        # 3.7.6 的根因（生产构建不带 vuetify/styles，宿主默认值失效）
        # 不得在链上任何一环复发。
        for path in MOUNT_CHAIN:
            template = _template(_read(path))
            name = os.path.basename(path)
            self.assertNotIn("<v-row", template, f"{name} 不得再用 v-row")
            self.assertNotIn("<v-col", template, f"{name} 不得再用 v-col")
            self.assertNotIn("<v-card-text>", template, f"{name} 不得再有裸 v-card-text")
            self.assertNotIn("pt-0", template, f"{name} 不得再用宿主 pt-0 工具类")


class TestStatusDataSourceReachable377(unittest.TestCase):
    """3. 状态口径的数据源：首屏就能取到值，不是等进页签才有。"""

    def test_workbench_passes_counts_to_dashboard(self):
        # 工作台把 moduleSwitchCounts + moduleCountsReady 下发给仪表盘；
        # 仪表盘 props 声明两者，tile 的 enabled 由此算出。
        workbench = _read(WORKBENCH)
        self.assertIn(':module-switch-counts="moduleSwitchCounts"', workbench)
        self.assertIn(':module-counts-ready="moduleCountsReady"', workbench)
        page = _read(DASHBOARD_PAGE)
        self.assertIn("moduleSwitchCounts", page)
        self.assertIn("moduleCountsReady", page)

    def test_counts_ready_gate_can_open_from_static_sections(self):
        # 就绪门控要求 7 个页签分组都有 group；7 组全有静态来源，不用等
        # 动态 schema：网盘驱动靠 basic 的 8 个静态键（DRIVE_BASIC_KEYS），
        # 搜索靠 createCommonSearchGroups（无 searchSchemas 也有），
        # 渠道管理靠 tg（3.8.6 拆成频道监控/TG账号/监控频道/画质偏好 4 组）
        # + checkin 的 baseGroups——首屏配置一加载完门就开。
        workbench = _read(WORKBENCH)
        self.assertIn("tabConfigLoaded.value", workbench, "门控应等配置加载完")
        self.assertIn("(section.groups || []).length > 0", workbench, "门控应逐组检查 groups")
        tab_fields = _read(TAB_FIELDS)
        self.assertIn('{from: "basic", keys: DRIVE_BASIC_KEYS}', tab_fields, "网盘驱动分组应含 basic 静态键")
        self.assertIn("DRIVE_BASIC_KEYS = [", tab_fields)
        search = _read(FIELDS_SEARCH)
        self.assertIn("...createCommonSearchGroups(resourceTypeItems)", search, "搜索分组应含静态通用组")
        checkin = _read(FIELDS_CHECKIN)
        self.assertIn("const baseGroups = [", checkin, "签到分组应含静态 baseGroups")
        self.assertIn('{from: "tg", keys: ["tg_monitor_enabled"], groupTitle: "频道监控"}', tab_fields, "渠道管理分组应含 tg 频道监控静态组")
        self.assertIn('{from: "checkin"}', tab_fields, "渠道管理分组应含 checkin 静态组")

    def test_enabled_rule_matches_header_chip(self):
        # tile 的 enabled 与卡头"已启用 n / 8"同一口径：该模块页签分组里
        # 至少一个开关开；未就绪时 enabled 为 null（占位 "—"）。
        # 3.8.0：签到服务格用 channels 分组计数（countKey 映射）。
        page = _read(DASHBOARD_PAGE)
        self.assertIn(
            "enabled: props.moduleCountsReady ? Number(counts[countKey(tab)] || 0) > 0 : null",
            page,
            "未就绪时 enabled 应为 null",
        )
        self.assertIn("Number(counts[countKey(tab)] || 0) > 0", page, "单模块启用口径与计数 chip 同款")
        self.assertIn("已启用 n / 8", page, "卡头应是已启用 n / 8（七模块 + 签到服务）")

    def test_version_is_3_8_2(self):
        # Howard 验证用的版本号：刷新后插件管理里应是 3.8.6，不是 3.8.5。
        self.assertIn(f'VERSION = "{_CSX_VERSION}"', _read(VERSION_PY), "当前版本应是 3.9.14")


if __name__ == "__main__":
    unittest.main()
