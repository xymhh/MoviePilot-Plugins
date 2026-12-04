"""3.1.9 插件首页滚动修复的静态接线测试。

根因（3.1.8）：首页没有滚动区——CSS 里定义的 .csx-window-body（115STRM
的“主体唯一滚动区”范式）至今没有组件渲染；AppPage.vue 把 PluginWorkbench
直接放在 overflow: hidden 的 .csx-window 里，.cloud-app-page 与
.csx-workbench-bento 也都是 overflow: hidden，且 html/body 滚动被本页
全局规则锁住；唯一能滚的是 HistoryTable 内部。Bento 用三行
auto/auto/minmax(0,1fr)：视口矮时 1fr 行被压到 0、auto 行溢出被截断；
≤960px 卡片摞成 4 行、1fr 落到瓷片行、失败记录行溢出容器——都不可达。
另：≤600px 媒体查询里写过 .csx-workbench-bento { overflow: visible;
grid-template-rows: none }，但基准规则在文件更后面、同等特异度下把它
覆盖掉，覆盖从未生效。

修复：Bento 本身就是滚动区（overflow-y: auto，三行全 auto，失败记录区
min-height 560px），顶栏固定在外层 flex 列里；移动端不再写会失效的覆盖。
本文件只做静态断言（读源码文本），按源码顺序模拟层叠取最后生效值。

3.4.0（方案 B 阶段 2）：Bento 已删除，滚动区改成 .workspace-body（顶栏与
Tab 栏固定在外层），本文件对应断言随之改写——不再要求 Bento 存在，只要求
工作区主体是唯一滚动区、顶栏在其外、没有全局滚动锁。
"""

from __future__ import annotations

import os
import re
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(REPO_ROOT, "frontend", "cloudsubscribex", "src")


def _read(relpath: str) -> str:
    with open(os.path.join(SRC, relpath), encoding="utf-8") as handle:
        return handle.read()


WORKBENCH = _read(os.path.join("components", "PluginWorkbench.vue"))
APP_PAGE = _read(os.path.join("components", "AppPage.vue"))
# 3.8.1：唯一滚动区是主题 .csx-window-body（注释去掉，避免类名干扰解析）。
THEME = re.sub(
    r"/\*.*?\*/", "", _read(os.path.join("styles", "csx-theme.css")), flags=re.DOTALL
)


def _style_block(source: str) -> str:
    """取 <style scoped> 块并去掉块注释，避免注释里的类名干扰解析。"""
    match = re.search(r"<style[^>]*>(.*)</style>", source, flags=re.DOTALL)
    assert match, "PluginWorkbench.vue 缺 <style> 块"
    return re.sub(r"/\*.*?\*/", "", match.group(1), flags=re.DOTALL)


def _media_spans(css: str) -> list:
    """返回 [(condition, start, end)]：顶层 @media 块的起止偏移。"""
    spans = []
    for match in re.finditer(r"@media\s*\(([^)]*)\)\s*\{", css):
        depth = 1
        index = match.end()
        while index < len(css) and depth > 0:
            if css[index] == "{":
                depth += 1
            elif css[index] == "}":
                depth -= 1
            index += 1
        spans.append((match.group(1).strip(), match.start(), index))
    return spans


def _rules(css: str, selector: str) -> list:
    """按源码顺序返回某选择器的全部规则：[(media_condition_or_None, body)]。

    media_condition 为 None 表示基准规则；否则为该 @media 的条件串。
    """
    spans = _media_spans(css)
    rules = []
    for match in re.finditer(re.escape(selector) + r"\s*\{", css):
        depth = 1
        index = match.end()
        while index < len(css) and depth > 0:
            if css[index] == "{":
                depth += 1
            elif css[index] == "}":
                depth -= 1
            index += 1
        body = css[match.end():index - 1]
        media = None
        for condition, start, end in spans:
            if start <= match.start() < end:
                media = condition
                break
        rules.append((media, body))
    return rules


def _media_matches(condition: str | None, width: int) -> bool:
    if condition is None:
        return True
    max_match = re.search(r"max-width\s*:\s*(\d+)px", condition)
    if max_match:
        return width <= int(max_match.group(1))
    min_match = re.search(r"min-width\s*:\s*(\d+)px", condition)
    if min_match:
        return width >= int(min_match.group(1))
    return False


def _declarations(body: str) -> dict:
    props = {}
    for name, value in re.findall(r"([\w-]+)\s*:\s*([^;]+);", body):
        props[name.strip()] = value.strip()
    return props


def _effective_overflow_y(css: str, selector: str, width: int) -> str | None:
    """层叠后生效的 overflow-y（无则回落到 overflow 简写）。"""
    value = None
    for media, body in _rules(css, selector):
        if not _media_matches(media, width):
            continue
        props = _declarations(body)
        if "overflow-y" in props:
            value = props["overflow-y"]
        elif "overflow" in props:
            value = props["overflow"]
    return value


def _effective_prop(css: str, selector: str, prop: str, width: int) -> str | None:
    value = None
    for media, body in _rules(css, selector):
        if not _media_matches(media, width):
            continue
        props = _declarations(body)
        if prop in props:
            value = props[prop]
    return value


STYLE = _style_block(WORKBENCH)


class HomeScrollTests(unittest.TestCase):
    def test_window_body_is_scroll_region_on_desktop(self):
        # 3.8.1：唯一滚动区是主题 .csx-window-body（桌面 1200px 下
        # overflow-y: auto）；.workspace-body 只撑开（visible），不再内滚。
        value = _effective_overflow_y(THEME, ".csx-window-body", 1200)
        self.assertIn(
            value,
            ("auto", "scroll"),
            f"桌面端唯一滚动区必须是 overflow-y: auto/scroll，现为 {value}",
        )
        self.assertEqual(
            _effective_overflow_y(STYLE, ".workspace-body", 1200),
            "visible",
            "桌面端工作区主体只撑开，不内滚",
        )

    def test_window_body_is_scroll_region_on_mobile(self):
        # 3.9.10（C lane，原型空间验证版）：移动端 ≤700px 改走文档滚动，
        # 内层滚动区全部解除——.csx-window-body 与 .csx-stage-scroll 在
        # 500px 下都是 overflow: visible，文档是唯一滚动区；桌面端
        # （1200px）内层滚动不变，仍是 overflow-y: auto。
        self.assertEqual(
            _effective_overflow_y(THEME, ".csx-window-body", 500),
            "visible",
            "移动端 ≤700px 下窗体内容区解除内层滚动，文档滚动",
        )
        self.assertEqual(
            _effective_overflow_y(THEME, ".csx-stage-scroll", 500),
            "visible",
            "移动端 ≤700px 下设置滚动区解除内层滚动",
        )
        self.assertEqual(
            _effective_overflow_y(STYLE, ".workspace-body", 500),
            "visible",
            "移动端工作区主体只撑开，不内滚",
        )
        self.assertEqual(
            _effective_overflow_y(THEME, ".csx-window-body", 1200),
            "auto",
            "桌面端内层滚动不变，唯一滚动区仍是 .csx-window-body",
        )

    def test_no_bento_scroll_region_remains(self):
        # 3.4.0：Bento 与失败记录 bezel 已删，不应再有以它们为滚动区的规则。
        self.assertNotIn(".csx-workbench-bento", STYLE)
        self.assertNotIn(".csx-history-bezel", STYLE)
        self.assertNotIn("csx-workbench-bento", WORKBENCH)

    def test_no_rule_reintroduces_hidden_scroll_trap(self):
        # 3.8.1：不许恢复 html/body 全局滚动锁与 overflow: hidden !important；
        # .workspace-body 的 overflow: visible 是刻意的（唯一滚动区已搬进
        # 主题 .csx-window-body），不再视为滚动陷阱；但 hidden 仍禁。
        self.assertNotIn("overflow: hidden !important", STYLE)
        self.assertNotIn("html:has", STYLE)
        self.assertNotIn("body:has", STYLE)
        for media, body in _rules(STYLE, ".workspace-body"):
            props = _declarations(body)
            for prop in ("overflow", "overflow-y"):
                self.assertNotEqual(
                    props.get(prop),
                    "hidden",
                    f"工作区主体不得再有 {prop}: hidden（位于 {'@media ' + media if media else '基准规则'}）",
                )
        self.assertEqual(
            _effective_overflow_y(THEME, ".csx-window-body", 1200),
            "auto",
            "唯一滚动区仍是主题 .csx-window-body",
        )

    def test_header_stays_outside_scroll_region(self):
        # 3.7.6：页签切换条已删，不再断言页签栏位置与 sticky；顶栏仍是
        # 滚动区的外层 flex 兄弟、固定不动。3.8.0：顶栏搬进 CsxWindow
        # 壳（<header class="topbar"> 在 .csx-window-body
        # 之前），工作台只挂 CsxWindow；.workspace-body 只撑开不内滚，
        # 唯一滚动区是主题 .csx-window-body。
        # 3.9.8：body div 另挂原型 .scroll 类（class="csx-window-body scroll"）。
        window = _read(os.path.join("components", "CsxWindow.vue"))
        template = window.split("<template>", 1)[1]
        self.assertLess(
            template.index("<header"),
            template.index('class="csx-window-body scroll"'),
            "顶栏应在滚动区之前（同级），不得包进滚动区",
        )
        workbench = WORKBENCH.split("<script")[0]
        self.assertIn("<CsxWindow", workbench, "工作台应挂 CsxWindow 窗口壳")
        self.assertIn('class="workspace-body"', workbench)
        self.assertNotIn("workspace-tabs-wrap", workbench, "3.7.6 页签切换条已删")
        self.assertNotIn("position: sticky", STYLE, "3.7.6 不再有页签栏 sticky")
        self.assertIn("overflow: visible", STYLE, "内容容器只撑开，不内滚")
        self.assertEqual(
            _effective_overflow_y(THEME, ".csx-window-body", 1200),
            "auto",
            "唯一滚动区是主题 .csx-window-body",
        )

    def test_app_page_renders_workbench_without_window_shell(self):
        # 3.3.0 阶段 0：AppPage 去 .csx-window 窗壳，改成 plain v-container；
        # 3.9.8：v-container 已换成普通 div（宿主 Vuetify 容器样式在生产
        # 构建里不可靠，3.7.3 已有教训）；分流逻辑不变，仍渲染 PluginWorkbench。
        # 注释里提窗壳名不算。
        template = re.sub(r"<!--.*?-->", "", APP_PAGE, flags=re.DOTALL)
        self.assertIn("app-page-root", template)
        self.assertNotIn("<v-container", template, "3.9.8 AppPage 不再用 v-container")
        self.assertNotIn("csx-window", template)
        self.assertNotIn("csx-aurora", template)
        self.assertIn("<PluginWorkbench", template)


if __name__ == "__main__":
    unittest.main()
