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
    def test_bento_is_scroll_region_on_desktop(self):
        value = _effective_overflow_y(STYLE, ".csx-workbench-bento", 1200)
        self.assertIn(
            value,
            ("auto", "scroll"),
            f"桌面端 Bento 必须是滚动区（overflow-y: auto/scroll），现为 {value}",
        )

    def test_bento_is_scroll_region_on_mobile(self):
        value = _effective_overflow_y(STYLE, ".csx-workbench-bento", 500)
        self.assertIn(
            value,
            ("auto", "scroll"),
            f"移动端 Bento 必须是滚动区（overflow-y: auto/scroll），现为 {value}",
        )

    def test_bento_rows_are_content_sized(self):
        # 三行全 auto：卡片摞成 4 行时也不再有 1fr 行被挤压/溢出截断。
        for width in (1200, 500):
            rows = _effective_prop(STYLE, ".csx-workbench-bento", "grid-template-rows", width)
            self.assertIsNotNone(rows, f"{width}px 下 Bento 缺 grid-template-rows")
            self.assertNotIn("1fr", rows, f"{width}px 下 Bento 行模板不得含 1fr：{rows}")

    def test_history_bezel_keeps_usable_height(self):
        # 失败记录区被压到 0 高是 3.1.8 的死法之一：给最小高度保底。
        value = _effective_prop(STYLE, ".csx-history-bezel", "min-height", 1200)
        self.assertIsNotNone(value, "失败记录区缺 min-height")
        px = int(re.match(r"(\d+)", value).group(1))
        self.assertGreaterEqual(px, 400, f"失败记录区最小高度不足：{value}")

    def test_no_rule_reintroduces_hidden_scroll_trap(self):
        # 任何一条 Bento 规则都不得再写 overflow: hidden / visible：
        # 前者截断溢出、后者把溢出交给同样 overflow: hidden 的父级——都是死路。
        for media, body in _rules(STYLE, ".csx-workbench-bento"):
            props = _declarations(body)
            for prop in ("overflow", "overflow-y"):
                self.assertNotIn(
                    props.get(prop),
                    ("hidden", "visible"),
                    f"Bento 不得再有 {prop}: {props.get(prop)}（位于 {'@media ' + media if media else '基准规则'}）",
                )

    def test_header_stays_outside_scroll_region(self):
        # 顶栏是 Bento 的 flex 兄弟、固定在外层列里，不跟内容一起滚走。
        template = WORKBENCH.split("<script")[0]
        self.assertLess(
            template.index("<header"),
            template.index("csx-workbench-bento"),
            "顶栏应在 Bento 之前（同级），不得包进滚动区",
        )

    def test_app_page_renders_workbench_without_window_shell(self):
        # 3.3.0 阶段 0：AppPage 去 .csx-window 窗壳，改成 plain v-container；
        # 分流逻辑不变，仍渲染 PluginWorkbench。注释里提窗壳名不算。
        template = re.sub(r"<!--.*?-->", "", APP_PAGE, flags=re.DOTALL)
        self.assertIn("<v-container", template)
        self.assertNotIn("csx-window", template)
        self.assertNotIn("csx-aurora", template)
        self.assertIn("<PluginWorkbench", template)


if __name__ == "__main__":
    unittest.main()
