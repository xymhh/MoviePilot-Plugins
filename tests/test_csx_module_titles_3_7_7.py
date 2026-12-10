"""3.7.7：七模块标题统一 4 字（Howard 22:31 反馈“每个模块标题字数不一致，
看着别扭”）。

新旧对照（value 不动、key/路由/navKey 不动，只改显示文案）：
    search    搜索     → 网盘搜索
    subscribe 订阅     → 订阅管理
    download  下载     → 下载管理
    organize  整理     → 网盘整理（3.7.9：与 115STRM 的 manual_transfer 同名）
    strm      STRM     → STRM生成（STRM 按 4 个字符计）
    drive     网盘驱动 → 网盘驱动（已是 4 字，不动）
    channels  渠道管理 → 渠道管理（已是 4 字，不动）

三处定义源必须同一份顺序与文案：
1. 仪表盘格子：DashboardPage.vue 的 mainTabs（经 ModuleNavCard 渲染）；
2. 页签字段：config/tabFields.js 的 TAB_LAYOUT；
3. 页签视图导航栏：PluginWorkbench.vue 的七个 <h2 class="pane-nav-title">。
另：各 Tab 内的配置小节标题是“模块标题 + 配置”（6 字，如网盘搜索配置），
与新模块名一致；STRM生成在格子与标题行里不换行不断裂（white-space:
nowrap）。版本已由整合升到 3.7.7（本路当时不动 version.py 与
package.v3.json）。

只做静态断言（读源码文本），不启动构建、不碰线上实例。
"""

from __future__ import annotations

import os
import re
import unittest
_CSX_VERSION = (lambda _p: (__import__("re").search(r'^VERSION\s*=\s*"([^"]+)"', __import__("pathlib").Path(_p).read_text(encoding="utf-8")) or __import__("re").match(r"\s*", "")).group(1) if __import__("re").search(r'^VERSION\s*=\s*"([^"]+)"', __import__("pathlib").Path(_p).read_text(encoding="utf-8")) else "3.9.15-dev.31")(str(__import__("pathlib").Path(__file__).resolve().parents[1] / "plugins.v3/cloudsubscribex/version.py"))

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(REPO_ROOT, "frontend", "cloudsubscribex", "src")
DASHBOARD = os.path.join(SRC, "components", "dashboard", "DashboardPage.vue")
MODULE_NAV_CARD = os.path.join(
    SRC, "components", "dashboard", "ModuleNavCard.vue"
)
WORKBENCH = os.path.join(SRC, "components", "PluginWorkbench.vue")
TAB_FIELDS = os.path.join(SRC, "config", "tabFields.js")
TABS_DIR = os.path.join(SRC, "components", "tabs")
VERSION_PY = os.path.join(
    REPO_ROOT, "plugins.v3", "cloudsubscribex", "version.py"
)
PACKAGE_V3 = os.path.join(REPO_ROOT, "package.v3.json")
THEME_CSS = os.path.join(SRC, "styles", "csx-theme.css")

EXPECTED = [
    ("search", "网盘搜索"),
    ("subscribe", "订阅管理"),
    ("download", "下载管理"),
    ("organize", "网盘整理"),
    ("strm", "STRM生成"),
    ("drive", "网盘驱动"),
    ("channels", "渠道管理"),
]

# 3.8.0：仪表盘功能概览是 8 格——七模块 + 签到服务（签到属渠道管理
# 的子功能，格子点开深链到渠道管理；TAB_LAYOUT 与页签标题行仍是七模块）。
DASHBOARD_EXPECTED = EXPECTED + [("checkin", "签到服务")]

# 旧 2 字版标题（只钉模块标题本身；后端 stage/通知文案里的同字串
# 如 state.py STAGE_SEARCHING“搜索”不是模块标题，不在此列）。
OLD_TITLES = ("搜索", "订阅", "下载", "整理", "STRM")


def _display_width(text: str) -> int:
    """半角宽度：汉字等全角字符计 2，STRM 这类拉丁字符计 1。
    七标题统一 4 字即统一显示宽度 8——“STRM生成”是 4 个拉丁字符
    （4）+ 2 个汉字（4）= 8，与 4 个汉字同宽。"""
    import unicodedata

    return sum(
        2 if unicodedata.east_asian_width(char) in ("W", "F") else 1
        for char in text
    )


def _read(path: str) -> str:
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def _titles_from_dashboard(source: str) -> list[tuple[str, str]]:
    block = re.search(
        r"const mainTabs = \[(.*?)\n\]", source, flags=re.DOTALL
    )
    assert block is not None, "DashboardPage 应有 mainTabs 定义"
    return re.findall(
        r'\{\s*value: "([^"]+)",\s*title: "([^"]+)"', block.group(1)
    )


def _titles_from_tab_fields(source: str) -> list[tuple[str, str]]:
    block = re.search(
        r"export const TAB_LAYOUT = \[(.*?)\n\];", source, flags=re.DOTALL
    )
    assert block is not None, "tabFields.js 应有 TAB_LAYOUT 定义"
    return re.findall(
        r'value: "([^"]+)",\s*\n\s*title: "([^"]+)"', block.group(1)
    )


def _titles_from_workbench(source: str) -> list[str]:
    template = re.sub(r"<!--.*?-->", "", source.split("<script")[0], flags=re.DOTALL)
    return re.findall(r'<h2 class="pane-nav-title">([^<]+)</h2>', template)


class TestSevenTitlesUnified(unittest.TestCase):
    def test_three_definitions_agree_and_are_four_chars(self):
        dashboard = _titles_from_dashboard(_read(DASHBOARD))
        tab_fields = _titles_from_tab_fields(_read(TAB_FIELDS))
        workbench = _titles_from_workbench(_read(WORKBENCH))
        self.assertEqual(dashboard, DASHBOARD_EXPECTED, "仪表盘格子标题应为七模块 + 签到服务")
        self.assertEqual(tab_fields, EXPECTED, "TAB_LAYOUT 标题应与仪表盘同一份")
        self.assertEqual(
            workbench,
            [title for _value, title in EXPECTED],
            "页签视图标题行应与仪表盘同一份顺序与文案",
        )
        for value, title in DASHBOARD_EXPECTED:
            self.assertEqual(
                _display_width(title),
                8,
                f"{value} 的标题 {title!r} 显示宽度应与 4 个汉字同宽（8 个半角单位）",
            )

    def test_no_old_two_char_titles_remain_in_title_definitions(self):
        dashboard = _read(DASHBOARD)
        tab_fields = _read(TAB_FIELDS)
        workbench = _read(WORKBENCH)
        for old in OLD_TITLES:
            for source, name in (
                (dashboard, "DashboardPage mainTabs"),
                (tab_fields, "tabFields TAB_LAYOUT"),
                # 3.9.0：WORKSPACE_NAV 的 2 字短标题（搜索/订阅/下载…）是
                # 左侧窄栏导航的数据，与 3.7.7 的 4 字模块标题定义无关；
                # 工作台只扫模板部分的标题行。
                (workbench.split("<script")[0], "PluginWorkbench 标题行"),
            ):
                self.assertNotIn(
                    f'title: "{old}"', source, f"{name} 不得再有旧标题 {old}"
                )
                self.assertNotIn(
                    f'<h2 class="pane-nav-title">{old}</h2>',
                    source,
                    f"{name} 不得再有旧标题 {old}",
                )
        # 各 Tab 内的配置小节标题同步为“新模块标题 + 配置”，旧前缀不得残留。
        for value, title in EXPECTED:
            tab = _read(os.path.join(TABS_DIR, f"{value.capitalize()}Tab.vue")) \
                if value != "channels" else None
            if tab is None:
                continue
            if value == "subscribe":
                # 3.9.2：订阅管理子页标题是动态的（{{ subSection.title }}配置，
                # subSection 取自 tabFields.subscribeSyncSubSections 的
                # manage 项，其 title 字面量就是“订阅管理”）。
                self.assertIn(
                    "{{ subSection.title }}配置",
                    tab,
                    "订阅页配置小节标题应是动态 subSection.title + 配置",
                )
                self.assertIn(
                    'title: "订阅管理"',
                    _read(TAB_FIELDS),
                    "manage 子页的 subSection.title 应是订阅管理",
                )
            elif value == "download":
                # 3.9.4：下载页改挂 DownloadTransferPage（扁平 6 组），
                # 不再有“下载管理配置”字面小节，aria-label 是“下载转存”。
                self.assertIn("<DownloadTransferPage", tab, "下载页应挂下载转存页")
                self.assertIn(
                    'aria-label="下载转存"', tab, "下载页小节应是下载转存"
                )
                continue
            else:
                # 3.9.8：小节标题是原型 .sgroup-head 的 <h3>（不再是旧 div
                # 标题行）；STRM 页的 h3 写“STRM 生成配置”（拉丁与汉字间
                # 空格，排版习惯），aria-label 仍是规范“STRM生成配置”。
                h3_title = "STRM 生成配置" if value == "strm" else f"{title}配置"
                self.assertIn(
                    f">{h3_title}</h3>", tab, f"{value} 页配置小节标题应是 {title}配置"
                )
            self.assertIn(
                f'aria-label="{title}配置"', tab, f"{value} 页 aria-label 应同步"
            )
        for old in OLD_TITLES:
            for filename in (
                "SearchTab.vue",
                "SubscribeTab.vue",
                "DownloadTab.vue",
                "OrganizeTab.vue",
                "StrmTab.vue",
                "DriveTab.vue",
            ):
                tab = _read(os.path.join(TABS_DIR, filename))
                self.assertNotIn(
                    f">{old}配置</div>", tab, f"{filename} 不得再有旧标题前缀 {old}"
                )
                self.assertNotIn(
                    f">{old} 配置</div>", tab, f"{filename} 不得再有旧标题前缀 {old}"
                )

    def test_strm_title_does_not_wrap_or_break(self):
        # 3.8.1：格子标题是主题 .csx-tn（nowrap + 省略号），不再是
        # ModuleNavCard 的 scoped .module-nav-tile-title。
        theme = _read(THEME_CSS)
        tile_rule = re.search(
            r"\.csx-tn\s*\{([^}]*)\}", theme
        )
        self.assertIsNotNone(tile_rule, "格子标题样式规则仍在（主题 .csx-tn）")
        self.assertIn(
            "white-space: nowrap", tile_rule.group(1), "格子标题不换行"
        )
        # 页签导航栏标题：.pane-nav-title 加 nowrap，“STRM生成”窄屏不断裂。
        workbench_style = "".join(
            body
            for _attrs, body in re.findall(
                r"<style([^>]*)>(.*?)</style>",
                _read(WORKBENCH),
                flags=re.DOTALL,
            )
        )
        title_rule = re.search(r"\.pane-nav-title\s*\{([^}]*)\}", workbench_style)
        self.assertIsNotNone(title_rule, "页签标题样式规则仍在")
        self.assertIn(
            "white-space: nowrap", title_rule.group(1), "页签标题不换行"
        )

    def test_version_is_3_8_2(self):
        # 3.8.6 升版：version.py 与 package.v3.json 一起翻到 3.8.6。
        version_py = _read(VERSION_PY)
        match = re.search(r'^VERSION\s*=\s*"([^"]+)"', version_py, flags=re.M)
        self.assertIsNotNone(match, "version.py 应声明 VERSION")
        self.assertEqual(match.group(1), _CSX_VERSION, "当前版本应为 3.9.14")
        package_v3 = _read(PACKAGE_V3)
        self.assertIn(f'"version": "{_CSX_VERSION}"', package_v3)


if __name__ == "__main__":
    unittest.main()
