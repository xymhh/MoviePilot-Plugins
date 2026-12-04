"""3.9.11 配置中心手机滚动修复（Howard 2026-12-04 15:12 反馈 3.9.10“还是无法上下滚动”）。

真机 886×1920 物理像素 ≈ 390 CSS px（DPR ~2.27，见
tests/test_csx_mobile_3_9_9.py）。3.9.10 的 ≤700px“文档滚动”在宿主
弹窗语境下是死路，根因（2026-12-04 头less Chromium 实测，
本地 vite 预览 + 宿主同款 Vuetify 3.12 VOverlay/VDialog CSS 注入，
390×844 与 886×1920 两档）：

1. 文档根本滚不动：弹窗打开时 Vuetify 的 block 策略给 <html> 加
   v-overlay-scroll-blocked（html{position:fixed}），文档被冻住；
   “文档成为唯一滚动体”在弹窗里不可能成立。
2. 3.9.10 只释放了内层（.config-shell/.config-layout/.config-main /
   .config-tab-content/.config-section-scroll），漏了最外层
   .cloud-subscribe-config——它仍是 height:min(800px,100dvh-56px)
   （≤768px 时 height:100%）+ overflow:hidden 的定高裁剪盒。
   390×844 实测：根节点 scrollHeight 1246px 被裁；内层滚动体全是
   overflow:visible（scrollTop 置 600 纹丝不动）；弹窗内容盒
   scrollHeight == 自身高度 844（无物可滚）；四层锁死，页面停顶部、
   上下都不动、Dock 截断末行。
3. 断点分裂：:fullscreen 用 display.xs（<600px），≤700px 块只覆盖
   手机窄档；600–960px 档（折叠屏/平板）弹窗仍是居中非全屏、内容盒
   overflow:visible、无物可滚；宿主自己的 PluginConfigDialog 是
   !mdAndUp（<960px）全屏。

修法（只改呈现，不改后端、不增删配置键、不改默认值、不动首页、
不动桌面端 >960px）：

- Config.vue 末尾媒体查询从 ≤700px 改为 ≤960px，并补上根节点释放
  （.cloud-subscribe-config height:auto + max-height:none +
  overflow:visible，宽铺满），内层（shell/layout/main/stage-scroll/
  tab-content/section-scroll）全部放开自然高度，Dock
  position:sticky bottom:0 吸底。内容自然撑开后，宿主弹窗内容盒
  .v-overlay__content（全屏时 overflow-y:auto、height:100%）成为
  唯一滚动体；桌面端（>960px）窗口式布局与内层滚动原样不动。
- 两个挂载壳 PluginWorkbench.vue / AppPageDashboard.vue 的
  :fullscreen 判定从 display.xs 改为 smAndDown（<960px），与宿主
  PluginConfigDialog 的 !mdAndUp 对齐；只有全屏模式下 Vuetify 才
  给内容盒 overflow-y:auto。
- 切页回顶修两处：(a) Config.vue 的 watch([activeTab,
  configSubView]) 调 nextTick 却没 import，每次切页抛
  ReferenceError（开发模式下还会把同批渲染任务冲掉，视图停在旧页），
  回顶从未执行过；(b) 复位目标 .stage-scroll 在移动端根本不是滚动
  体，旧页滚过的位置会带到新页（“切换后卡中部”的另一半原因）；
  现改为 nextTick 后把宿主弹窗内容盒（configRootRef.closest 找到，
  不越界查全局）scrollTop 置 0，.stage-scroll 的复位保留。

测试：静态源码断言（读源码文本，不启动构建、不碰线上实例）。
手机端真机验证只能由 Howard 在手机上做，本文件不断言任何移动端
真机结果。

运行：``cd <repo> && python -m unittest tests.test_csx_config_scroll_3_9_11 -v``
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(REPO_ROOT, "frontend", "cloudsubscribex", "src")
COMPONENTS = os.path.join(SRC, "components")

CONFIG_VUE = os.path.join(COMPONENTS, "Config.vue")
WORKBENCH = os.path.join(COMPONENTS, "PluginWorkbench.vue")
APP_PAGE_DASHBOARD = os.path.join(COMPONENTS, "AppPageDashboard.vue")
VERSION_PY = os.path.join(REPO_ROOT, "plugins.v3", "cloudsubscribex", "version.py")
PACKAGE_JSON = os.path.join(REPO_ROOT, "package.v3.json")
INIT_PY = os.path.join(REPO_ROOT, "plugins.v3", "cloudsubscribex", "__init__.py")
FIELDS_DIR = os.path.join(SRC, "config")

EXPECTED_VERSION = "3.9.11"


def _read(path: str) -> str:
    with open(path, encoding="utf-8") as f:
        return f.read()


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
    """块内某选择器的规则体（最后一个匹配），没有则返回 None。

    选择器后须紧跟 “{”（允许空白与 :deep() 的右括号），避免
    ".config-main" 误撞 ".config-main-body" / ".config-main .dock"；
    同一选择器出现多次时以最后出现的为准——与 CSS 层叠一致。"""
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


class TestConfigDialogScrollChain3911(unittest.TestCase):
    """≤960px 下滚动链：根节点释放 + 内层全放开 + Dock 吸底。"""

    def test_no_700px_media_block_left_in_config(self):
        config = _read(CONFIG_VUE)
        self.assertNotIn(
            "@media (max-width: 700px)", config,
            "3.9.10 的 ≤700px 块已整块移到 ≤960px，不留旧断点分两套滚动",
        )

    def test_root_released_at_960px(self):
        block = _media_block(_style_body(_read(CONFIG_VUE)), "max-width: 960px")
        self.assertTrue(block, "Config.vue 缺少 ≤960px 媒体查询")
        body = _rule_body(block, ".cloud-subscribe-config")
        self.assertIsNotNone(body, "≤960px 块缺少 .cloud-subscribe-config（3.9.10 漏掉的根节点）")
        for prop in ("height: auto", "max-height: none", "overflow: visible"):
            self.assertIn(prop, body, f"根节点未解除 {prop}：定高裁剪盒会把超高内容裁掉且无滚动体")
        self.assertIn("width: 100%", body, "全屏弹窗下根节点须铺满宽，否则两侧漏底")

    def test_inner_layers_released_at_960px(self):
        block = _media_block(_style_body(_read(CONFIG_VUE)), "max-width: 960px")
        for selector in (".config-shell", ".config-layout", ".config-main"):
            body = _rule_body(block, selector)
            self.assertIsNotNone(body, f"≤960px 块缺少 {selector}")
            for prop in ("height: auto", "overflow: visible", "flex: none"):
                self.assertIn(prop, body, f"{selector} 未解除 {prop}")
        for selector in (".stage-scroll", ".config-tab-content", ".config-section-scroll"):
            body = _rule_body(block, selector)
            self.assertIsNotNone(body, f"≤960px 块缺少 {selector}")
            self.assertIn("overflow: visible", body, f"{selector} 未释放内层滚动")
            self.assertIn("height: auto", body, f"{selector} 未解除定高")

    def test_dock_sticks_to_bottom_at_960px(self):
        block = _media_block(_style_body(_read(CONFIG_VUE)), "max-width: 960px")
        body = _rule_body(block, ".dock")
        self.assertIsNotNone(body, "≤960px 块缺少 .dock 吸底规则")
        self.assertIn("position: sticky", body, "Dock 未 sticky，末行内容会被它截断")
        self.assertIn("bottom: 0", body, "Dock 未吸底")

    def test_desktop_window_layout_untouched(self):
        """桌面端（>960px）窗口式布局与内层滚动原样不动。"""
        style = _style_body(_read(CONFIG_VUE))
        root = _base_rule_body(style, ".cloud-subscribe-config")
        self.assertIsNotNone(root, "缺少行首的 .cloud-subscribe-config 基规则")
        self.assertIn("height:min(800px", root.replace(" ", ""),
                      "桌面端根节点定高须保留")
        self.assertIn("overflow: hidden", root, "桌面端根节点 overflow:hidden 须保留")
        shell = _base_rule_body(style, ".config-shell")
        self.assertIsNotNone(shell, "缺少行首的 .config-shell 基规则")
        self.assertIn("height: 100%", shell, "桌面端 .config-shell 定高须保留")
        self.assertIn("overflow: hidden", shell, "桌面端 .config-shell 裁剪须保留")
        # 3.9.9 的 ≤960px 纵向布局仍在（侧栏变顶条、主区独占整宽）。
        block960 = _media_block(style, "max-width: 960px")
        self.assertIn("flex-direction: column", block960,
                      "≤960px 下 .config-layout 仍须纵向")

    def test_no_vuetify_override_inside_mobile_block(self):
        block = _media_block(_style_body(_read(CONFIG_VUE)), "max-width: 960px")
        self.assertNotIn(".v-", block,
                         "≤960px 块不得写 .v- 开头的 override（联邦门禁会剥掉，进不了 dist）")


class TestConfigDialogFullscreen3911(unittest.TestCase):
    """两个挂载壳全屏断点与宿主对齐到 <960px。"""

    def test_fullscreen_uses_sm_and_down_not_xs(self):
        for path in (WORKBENCH, APP_PAGE_DASHBOARD):
            source = _read(path)
            self.assertIn(':fullscreen="isMobile"', source,
                          f"{path} 配置弹窗须保留 :fullscreen 绑定")
            self.assertIn("smAndDown", source,
                          f"{path} isMobile 须用 smAndDown（<960px），xs 只覆盖 <600px")
            self.assertNotIn("display.xs.value", source,
                             f"{path} isMobile 不得再只用 display.xs")
            self.assertIn("window.innerWidth <= 960", source,
                          f"{path} 全屏断点须覆盖正好 960px 的 1px 缝")

    def test_dialog_shell_unchanged(self):
        for path in (WORKBENCH, APP_PAGE_DASHBOARD):
            source = _read(path)
            self.assertIn('attach="body"', source, "弹窗仍 teleport 到 body")
            self.assertIn('max-width="62rem"', source, "弹窗 62rem 定宽不动")


class TestTabSwitchScrollReset3911(unittest.TestCase):
    """切页回顶：nextTick 补 import、复位目标改到弹窗内容盒。"""

    def test_next_tick_imported(self):
        script = _read(CONFIG_VUE)
        match = re.search(r"from \"vue\";", script)
        self.assertIsNotNone(match, "Config.vue 缺少 vue import")
        imports = script[: match.start()]
        self.assertIn("nextTick", imports,
                      "watch([activeTab, configSubView]) 调 nextTick 却没 import，"
                      "每次切页都抛 ReferenceError")

    def test_scroll_reset_targets_overlay_content(self):
        config = _read(CONFIG_VUE)
        self.assertIn('closest?.(".v-overlay__content")', config,
                      "回顶须找到宿主弹窗内容盒（移动端唯一滚动体），"
                      "而不是只复位 .stage-scroll")
        self.assertIn("overlayContent.scrollTop = 0", config,
                      "切页/切子页后弹窗内容盒须回顶，否则新页继承旧页滚动位置")
        self.assertIn("stageScrollRef.value.scrollTop = 0", config,
                      ".stage-scroll 的复位保留（桌面端仍是滚动链上的一环）")


class TestVersion3911(unittest.TestCase):
    """版本三处一致 3.9.11。"""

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
        self.assertIn("plugin_version = VERSION", init_py)
        self.assertNotRegex(init_py, r'plugin_version\s*=\s*"3\.9')


class TestNoConfigKeyOrBackendChange3911(unittest.TestCase):
    """只修滚动：配置键定义与后端逻辑不动。"""

    def test_field_definition_files_unchanged_vs_head(self):
        """src/config/fields* 与 HEAD 逐字节一致 → 键与默认值无变化。"""
        if shutil.which("git") is None:
            self.skipTest("git 不可用，无法与 HEAD 对比")
        result = subprocess.run(
            ["git", "diff", "--name-only", "HEAD", "--", "src/config"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(result.returncode, 0, f"git diff 失败：{result.stderr}")
        changed = [line for line in result.stdout.splitlines() if line.strip()]
        self.assertEqual(changed, [], f"3.9.11 不应动配置键定义：{changed}")

    def test_no_backend_logic_files_changed(self):
        """本版只改前端三处 + 版本 + 测试，后端目录须干净。"""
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
        self.assertEqual(unexpected, [], f"3.9.11 不应动后端逻辑：{unexpected}")


if __name__ == "__main__":
    unittest.main()
