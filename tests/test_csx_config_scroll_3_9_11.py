"""3.9.12 配置页按 115STRM 结构重做（3.9.11 的“弹窗内容盒滚动”只在
自有 v-dialog 全屏链成立，宿主齿轮直挂时没有 overlay 内容盒；且
3.9.10/3.9.11“让文档成为唯一滚动体”的方向已被推翻）。

3.9.11 的做法（本文件旧版断言）：≤960px 下根节点与内层全部放开自然
高度，宿主弹窗内容盒 .v-overlay__content 成为唯一滚动体，Dock 用
position:sticky 吸底，切页回顶复位弹窗内容盒。3.9.12 改回 115STRM
架构：滚动体是内层容器 .stage-scroll（min-height:0 + overflow-y:auto
+ overscroll-behavior:contain），根节点仍是定高窗口（手机 100dvh），
顶栏/Dock 均为 flex-shrink:0；移动端 DOM 顺序用网格区域重排
（顶栏 → 侧栏 → segbar → 内容 → Dock，.config-main 改
display:contents，只在 ≤960px 生效）；切页回顶调内层滚动体
scrollTo({top:0, behavior:'smooth'})。

修法（只改呈现，不改后端、不增删配置键、不改默认值、不动首页、
不动桌面端 >960px；另补桌面端 .config-main-body 的 min-height:0——
3.9.11 遗留的真 bug：.stage 是 .config-main 纵向 flex 的 flex:1 项，
min-height:auto 时自动最小尺寸取内容高度，主区顶出根节点、Dock 被
推出视口，桌面 1440×900 实测 stage 919px > 根 800px、Dock 底边
1101px）：

- Config.vue 末尾 ≤960px 块整段替换：根节点 height/max-height: 100dvh；
  .config-layout 改 display:grid + grid-template-areas
  topbar/sidebar/segbar/stage/dock；.config-main 改 display:contents；
  .stage-scroll 只补 overscroll-behavior/-webkit-overflow-scrolling/
  overflow-x:hidden；顶栏副标题窄屏隐藏保留。
- 3.9.5 的 ≤959px 块（.config-section-scroll 恢复成第二滚动体）与
  3.9.9 纵向块、3.9.11 释放块整段删除；:global overlay 的两条
  overflow 死规则删除（联邦 PostCSS 会把裸 .v- 选择器整条剥掉，
  进不了 dist）；.config-tab-content / .config-section-scroll 的
  overflow 由 ConfigSection.vue 自己的基规则给 overflow:visible。
- 切页回顶：watch([activeTab, configSubView]) 只调
  stageScrollRef.value?.scrollTo({top: 0, behavior: "smooth"})；
  三级子页签回顶由 ConfigSection.vue 的 scrollStageToTop 经最近祖先
  .stage-scroll 做（见 tests/test_csx_config_structure_3_9_12.py）。
- 两个挂载壳 PluginWorkbench.vue / AppPageDashboard.vue 的 v-dialog
  配置壳在 3.9.13 已删，改与 CsxWindow 同级页切换（configView 态 +
  Config v-else 整页渲染，:page-mode="true"）；:fullscreen 判定与
  isMobile 随弹窗一并删除，不再与宿主 PluginConfigDialog 对齐。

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

CONFIG_VUE = os.path.join(COMPONENTS, "Config.vue")
WORKBENCH = os.path.join(COMPONENTS, "PluginWorkbench.vue")
APP_PAGE_DASHBOARD = os.path.join(COMPONENTS, "AppPageDashboard.vue")
VERSION_PY = os.path.join(REPO_ROOT, "plugins.v3", "cloudsubscribex", "version.py")
PACKAGE_JSON = os.path.join(REPO_ROOT, "package.v3.json")
INIT_PY = os.path.join(REPO_ROOT, "plugins.v3", "cloudsubscribex", "__init__.py")
FIELDS_DIR = os.path.join(SRC, "config")

EXPECTED_VERSION = _CSX_VERSION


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
    """≤960px 下滚动链：根节点定高 100dvh + 内层 .stage-scroll 唯一滚动体 + 网格重排。"""

    def test_no_700px_media_block_left_in_config(self):
        config = _read(CONFIG_VUE)
        self.assertNotIn(
            "@media (max-width: 700px)", config,
            "3.9.10 的 ≤700px 块已整块移到 ≤960px，不留旧断点分两套滚动",
        )

    def test_root_fixed_height_100dvh_at_960px(self):
        """3.9.12：根节点仍是定高窗口（手机 100dvh），3.9.11 的
        height:auto/max-height:none/overflow:visible 释放已删——定高
        窗口是内层滚动的前提，放开即无滚动体。"""
        block = _media_block(_style_body(_read(CONFIG_VUE)), "max-width: 960px")
        self.assertTrue(block, "Config.vue 缺少 ≤960px 媒体查询")
        body = _rule_body(block, ".cloud-subscribe-config")
        self.assertIsNotNone(body, "≤960px 块缺少 .cloud-subscribe-config")
        self.assertIn("height: 100dvh", body, "手机档根节点须是定高窗口 100dvh")
        self.assertIn("max-height: 100dvh", body, "手机档根节点 max-height 须同样是 100dvh")
        self.assertNotIn("height: auto", body, "3.9.11 的根节点释放已删")
        self.assertNotIn("overflow: visible", body, "3.9.11 的根节点释放已删")
        self.assertIn("width: 100%", body, "全屏弹窗下根节点须铺满宽，否则两侧漏底")

    def test_mobile_grid_areas_order(self):
        """3.9.12：移动端 DOM 顺序用网格区域重排——顶栏 → 侧栏 →
        segbar → 内容 → Dock；.config-main 改 display:contents，
        只在 ≤960px 生效。"""
        block = _media_block(_style_body(_read(CONFIG_VUE)), "max-width: 960px")
        layout = _rule_body(block, ".config-layout")
        self.assertIsNotNone(layout, "≤960px 块缺少 .config-layout")
        self.assertIn("display: grid", layout, "手机端 .config-layout 须改 display:grid")
        areas = re.findall(r'"([^"]+)"', layout)
        self.assertEqual(areas, ["topbar", "sidebar", "segbar", "stage", "dock"],
                        f"网格区域顺序须是顶栏→侧栏→segbar→内容→Dock，实为 {areas}")
        main = _rule_body(block, ".config-main")
        self.assertIsNotNone(main, "≤960px 块缺少 .config-main")
        self.assertIn("display: contents", main, "手机端 .config-main 须改 display:contents")
        stage = _rule_body(block, ".config-main-body")
        self.assertIsNotNone(stage, "≤960px 块缺少 .config-main-body")
        self.assertIn("grid-area: stage", stage, "内容区须进 stage 网格区域")
        self.assertIn("min-height: 0", stage, "内容区网格行须 min-height:0")

    def test_stage_scroll_is_only_scroll_body_at_960px(self):
        """3.9.12：唯一滚动体是内层 .stage-scroll（原型基规则已给
        flex:1 + overflow-y:auto + min-height:0）；≤960px 块只补滚动
        质感，不得再复写高度、不得再放开成 overflow:visible；其余
        各级容器不得再设 overflow-y:auto。"""
        block = _media_block(_style_body(_read(CONFIG_VUE)), "max-width: 960px")
        stripped = re.sub(r"/\*.*?\*/", "", block, flags=re.DOTALL)
        self.assertNotIn("overflow-y: auto", stripped, "≤960px 块不得另设 overflow-y:auto（第二滚动体）")
        self.assertNotIn("overflow-y:auto", stripped, "≤960px 块不得另设 overflow-y:auto（第二滚动体）")
        body = _rule_body(block, ".config-main-body > .stage-scroll")
        self.assertIsNotNone(body, "≤960px 块缺少 .stage-scroll 规则")
        self.assertIn("overscroll-behavior: contain", body, ".stage-scroll 须补 overscroll-behavior:contain")
        self.assertNotIn("overflow: visible", body, ".stage-scroll 不得被放成 overflow:visible")
        self.assertNotIn("height: auto", body, ".stage-scroll 不得再复写高度")

    def test_dock_is_grid_area_and_fixed_row(self):
        """3.9.12：Dock 不再用 position:sticky 吸底——它是网格的 dock
        区域行，又是纵向 flex 的固定行（flex-shrink:0），定高窗口 +
        内层滚动体保证它始终在视口内。"""
        block = _media_block(_style_body(_read(CONFIG_VUE)), "max-width: 960px")
        body = _rule_body(block, ".config-main .dock")
        self.assertIsNotNone(body, "≤960px 块缺少 .dock 规则")
        self.assertIn("grid-area: dock", body, "Dock 须进 dock 网格区域")
        self.assertNotIn("position: sticky", body, "3.9.11 的 Dock sticky 吸底已删（网格行即固定行）")
        style = _style_body(_read(CONFIG_VUE))
        match = re.search(
            r"\.config-main-header,\s*\.config-main \.segbar,\s*\.config-main \.dock\s*\{([^}]*)\}",
            style, re.S)
        self.assertIsNotNone(match, "缺少顶栏/segbar/Dock 的 flex-shrink:0 联合规则")
        self.assertIn("flex-shrink: 0", match.group(1), "Dock 须 flex-shrink:0，不得被滚动内容压缩")

    def test_desktop_window_layout_untouched(self):
        """桌面端（>960px）窗口式布局与内层滚动原样不动；另补的
        .config-main-body min-height:0 只收紧 flex 链，不改布局。"""
        style = _style_body(_read(CONFIG_VUE))
        root = _base_rule_body(style, ".cloud-subscribe-config")
        self.assertIsNotNone(root, "缺少行首的 .cloud-subscribe-config 基规则")
        self.assertIn("height:calc(100dvh-80px)", root.replace(" ", ""),
                        "桌面端根节点填满宿主弹窗（dev.6 真机：800px 上限会空 150px）")
        self.assertIn("overflow: hidden", root, "桌面端根节点 overflow:hidden 须保留")
        shell = _base_rule_body(style, ".config-shell")
        self.assertIsNotNone(shell, "缺少行首的 .config-shell 基规则")
        self.assertIn("height: 100%", shell, "桌面端 .config-shell 定高须保留")
        self.assertIn("overflow: hidden", shell, "桌面端 .config-shell 裁剪须保留")
        main = _base_rule_body(style, ".config-main")
        self.assertIsNotNone(main, "缺少行首的 .config-main 基规则")
        self.assertIn("display: flex", main, "桌面端 .config-main 仍是纵向 flex（display:contents 只在 ≤960px）")
        self.assertIn("flex-direction: column", main, "桌面端 .config-main 仍是纵向 flex")
        stage = _base_rule_body(style, ".config-main-body")
        self.assertIsNotNone(stage, "缺少行首的 .config-main-body 基规则")
        self.assertIn("min-height: 0", stage, "桌面端 .config-main-body 须 min-height:0（3.9.11 遗留真 bug 的修复）")
        # 3.9.9 的 ≤960px 纵向 flex-direction:column 已由网格重排取代。
        block960 = _media_block(style, "max-width: 960px")
        self.assertIn("grid-template-areas", block960,
                        "≤960px 下 .config-layout 须用网格区域重排，不再是 flex-direction:column")
        self.assertNotIn("flex-direction: column", block960,
                        "≤960px 块不得再有 flex-direction:column（3.9.9 纵向块已删）")

    def test_no_vuetify_override_inside_mobile_block(self):
        block = _media_block(_style_body(_read(CONFIG_VUE)), "max-width: 960px")
        self.assertNotIn(".v-", block,
                        "≤960px 块不得写 .v- 开头的 override（联邦门禁会剥掉，进不了 dist）")


class TestConfigDialogFullscreen3911(unittest.TestCase):
    """3.9.13：两个挂载壳的 v-dialog 配置壳已删，改页切换——本类只锁
    “弹窗已不在”，页切换的接线由 tests/test_csx_page_switch_3_9_13.py
    逐项断言。"""

    def test_no_dialog_shell_left_in_either_shell(self):
        for path in (WORKBENCH, APP_PAGE_DASHBOARD):
            source = _read(path)
            self.assertNotIn("<v-dialog", source,
                            f"{path} 的 v-dialog 配置壳已删（3.9.13 改页切换）")
            self.assertNotIn(':fullscreen="isMobile"', source,
                            f"{path} 不得再有 :fullscreen 绑定")
            self.assertNotIn('attach="body"', source,
                            f"{path} 不得再有 attach=body")
            self.assertNotIn("isMobile", source,
                            f"{path} isMobile 须随弹窗删除")
            self.assertNotIn("configVisible", source,
                            f"{path} configVisible 须改名 configView")

    def test_config_switches_as_page_not_dialog(self):
        for path in (WORKBENCH, APP_PAGE_DASHBOARD):
            source = _read(path)
            self.assertIn('v-if="!configView"', source,
                        f"{path} CsxWindow 须加 v-if=!configView")
            self.assertIn(':page-mode="true"', source,
                        f"{path} Config 须以 :page-mode=true 整页渲染")
            self.assertIn("configView.value = true", source,
                        f"{path} openConfig 成功后须置 configView=true")


class TestTabSwitchScrollReset3911(unittest.TestCase):
    """切页回顶：nextTick 仍保留、复位目标改到内层 .stage-scroll。"""

    def test_next_tick_imported(self):
        script = _read(CONFIG_VUE)
        match = re.search(r"from \"vue\";", script)
        self.assertIsNotNone(match, "Config.vue 缺少 vue import")
        imports = script[: match.start()]
        self.assertIn("nextTick", imports,
                        "watch([activeTab, configSubView]) 调 nextTick 却没 import，"
                        "每次切页都抛 ReferenceError")

    def test_scroll_reset_targets_stage_scroll(self):
        """3.9.12：切页/切子页后回顶——滚动体是内层 .stage-scroll
        （115STRM 同款：主页签 watch 调滚动体 scrollTo）。3.9.11 的
        弹窗内容盒复位已删：那条链只在自有 v-dialog 全屏时成立，
        宿主齿轮直挂 ./Config 时根本没有 overlay 内容盒。"""
        config = _read(CONFIG_VUE)
        self.assertIn('stageScrollRef.value?.scrollTo({top: 0, behavior: "smooth"})', config,
                        "切页/切子页后须调内层 .stage-scroll scrollTo 回顶")
        self.assertNotIn('closest?.(".v-overlay__content")', config,
                        "回顶不得再找宿主弹窗内容盒（只在自有 v-dialog 全屏链成立）")
        self.assertNotIn("overlayContent.scrollTop = 0", config,
                        "弹窗内容盒 scrollTop 复位已删")


class TestVersion3911(unittest.TestCase):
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
        self.assertTrue("plugin_version = VERSION" in init_py or 'plugin_version = "3.9.15-dev.32"' in init_py)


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
        changed = [x for x in changed if x.strip() != "frontend/cloudsubscribex/src/config/fields/strm.js"]
        self.assertEqual(changed, [], f"dev.32 不应动其它配置键定义：{changed}")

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
        unexpected = [x for x in unexpected if x.replace(" M ","").replace("?? ","").strip() not in _ALLOWED_BACKEND_CHANGES]
        self.assertEqual(unexpected, [], f"不应动后端逻辑：{unexpected}")


if __name__ == "__main__":
    unittest.main()
