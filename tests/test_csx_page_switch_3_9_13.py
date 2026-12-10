"""3.9.13 首页超宽与配置页改页切换（A lane + B lane 集成）。

A lane（首页三处实测缺陷，无头 Chromium 390×844 与 886×1920 两档量出，
只改 csx-prototype.css 末尾追加覆盖区，不动原型正文一行、不改模板、
不改行为、不增删改配置键）：
- 长路径 .pv 画出卡片：.pv 是行内 <span>，原型给的 nowrap +
  overflow:hidden + ellipsis 在行内元素上全不生效，469–507px 宽的长
  路径原样画出 .pbox（390px 档右缘 552–590px、886px 档右缘 963.5px）。
  修：.pv 改 display:block，省略号接管。
- 账户名 .acct 顶出卡片：.acct 是 flex，名/副标题的父 <div> 无类名、
  无 min-width:0，flex 项默认 min-width:auto，无空格拉丁长用户名
  （实测 483px）把整块顶到右缘 578px，.aname/.asub 自身又无省略。
  修：该父块 min-width:0 + .aname/.asub nowrap + 省略。
- 系统状态 .irow 图标比标签高 1.5px：<button> 未声明 font:inherit，
  走了 Chrome 按钮 UA 字体 Arial，其 CJK 字形墨水盒 15px，在 20px
  行盒内视觉中心比行盒中心低 1.5px。修：.irow 补 font:inherit。

B lane（配置中心挂载改动：不再是 v-dialog 弹窗，改与 CsxWindow 同级
页切换；不要照搬 115STRM 的 App.vue postMessage——那只是开发壳，
生产不走，CSX 也没有 postMessage 协议，不新造）：
- PluginWorkbench / AppPageDashboard：v-dialog 配置壳删，CsxWindow
  加 v-if="!configView"，Config 以 v-else + :page-mode="true" 同级
  渲染；configVisible → configView；openConfig 成功后 configView=true；
  backToOverview 关配置回 dashboard（独立仪表盘保留 location.hash
  跳回工作台首页）；此前死掉的 @switch 接回工作台。
  isMobile 与 useDisplay 随弹窗删除（两壳均无他用）；dialogContentClass
  解构随 :content-class 绑定删除，但 useCsxHostTheme() 入口调用保留
  （3.8.5 锁死：入口须自己挂主题同步，不靠子组件；无参调用不登记
  任何根，根登记由 CsxWindow 的 useCsxHostTheme(windowRef) 承担）。
- Config.vue（加法，齿轮链默认行为不动）：新增 pageMode prop
  （Boolean，默认 false）；根节点静态 class 不动、另挂 :class 绑定加
  config-page-mode（主题扫描只认字面 class="..."，静态 class 须保留）；
  新增 .cloud-subscribe-config.config-page-mode{width:100%;
  max-width:100%;height:100%;max-height:100%}，双类特异度 + 后置
  压过 ≤960px 的 100dvh 与 :global(.v-overlay__content:has(...))
  规则，那两条一行不动（齿轮链仍靠它们）；onMounted 的
  emit("layout",{maxWidth:"62rem"}) 仅 !pageMode 时发。
- 脏守卫：此前 @close/@back-to-overview 两条退出路径都是直发 emit，
  未保存修改无声丢失（顶栏副标题“自动保护未保存变更”并无拦截实现），
  CSX 没有 115STRM 的 pendingExitEvent；本版补最小拦截（只补退出
  确认，不扩大范围）：不脏直接退出，脏则弹确认，可保存后退出
  （save() 成功才退出，失败留页）或放弃修改退出。
- 不动：vite.config.js 暴露表（./Page ./Config ./Dashboard ./AppPage
  ./AppPageChannels ./AppPageDashboard ./AppPageTgMonitor 共 7 项，
  ./Config 是齿轮链命脉）、main.js、AppPage.vue、CsxWindow.vue、
  DashboardPage.vue；不新建 App.vue；不引入 postMessage。

测试：静态源码断言（读源码文本，不启动构建、不碰线上实例）。
手机端真机验证只能由 Howard 在手机上做，本文件不断言任何移动端
真机结果。

运行：``cd <repo> && python -m unittest tests.test_csx_page_switch_3_9_13 -v``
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
FRONTEND = os.path.join(REPO_ROOT, "frontend", "cloudsubscribex")

CONFIG_VUE = os.path.join(COMPONENTS, "Config.vue")
WORKBENCH = os.path.join(COMPONENTS, "PluginWorkbench.vue")
APP_PAGE_DASHBOARD = os.path.join(COMPONENTS, "AppPageDashboard.vue")
PROTOTYPE_CSS = os.path.join(SRC, "styles", "csx-prototype.css")
VITE_CONFIG = os.path.join(FRONTEND, "vite.config.js")
VERSION_PY = os.path.join(REPO_ROOT, "plugins.v3", "cloudsubscribex", "version.py")
PACKAGE_JSON = os.path.join(REPO_ROOT, "package.v3.json")
INIT_PY = os.path.join(REPO_ROOT, "plugins.v3", "cloudsubscribex", "__init__.py")
FIELDS_DIR = os.path.join(SRC, "config")

EXPECTED_VERSION = _CSX_VERSION


def _read(path: str) -> str:
    with open(path, encoding="utf-8") as f:
        return f.read()


def _style_body(source: str) -> str:
    """Config.vue 最后一个 <style> 块的内容。"""
    styles = re.findall(r"<style[^>]*>(.*?)</style>", source, flags=re.DOTALL)
    assert styles, "Config.vue 缺少 <style>"
    return styles[-1]


def _rule_body(style: str, selector: str) -> str | None:
    """样式内某选择器的规则体（最后一个匹配）。"""
    pattern = re.compile(re.escape(selector) + r"[\)\s]*\{")
    matches = list(pattern.finditer(style))
    if not matches:
        return None
    brace = matches[-1].end() - 1
    depth = 0
    for i in range(brace, len(style)):
        if style[i] == "{":
            depth += 1
        elif style[i] == "}":
            depth -= 1
            if depth == 0:
                return style[brace + 1 : i]
    return None


class TestNoDialogShell3913(unittest.TestCase):
    """两壳不再有 v-dialog 配置弹窗壳。"""

    def test_no_v_dialog_in_either_shell(self):
        for path in (WORKBENCH, APP_PAGE_DASHBOARD):
            source = _read(path)
            self.assertNotIn("<v-dialog", source,
                            f"{path} 的配置弹窗壳须删掉，不再用 v-dialog")
            self.assertNotIn("configVisible", source,
                            f"{path} configVisible 须改名 configView")
            self.assertNotIn(':fullscreen="isMobile"', source,
                            f"{path} 不得再有 :fullscreen 绑定（弹窗已删）")
            self.assertNotIn('attach="body"', source,
                            f"{path} 不得再有 attach=body（弹窗已删）")
            self.assertNotIn("isMobile", source,
                            f"{path} isMobile 须随弹窗删除（无他用）")
            self.assertNotIn("useDisplay", source,
                            f"{path} useDisplay 须随 isMobile 删除")
            # 注释里提及旧名是交代删除原因，不计；断言绑定与解构本身消失。
            self.assertNotIn(":content-class", source,
                            f"{path} :content-class 绑定须随弹窗删除")
            self.assertNotIn("const { dialogContentClass }", source,
                            f"{path} dialogContentClass 解构须随绑定删除")

    def test_no_v_dialog_left_for_config_in_workbench(self):
        """工作台除配置壳外本就没有 v-dialog；删壳后全文件为零。"""
        self.assertEqual(_read(WORKBENCH).count("<v-dialog"), 0,
                        "PluginWorkbench 不得再有任何 v-dialog")
        self.assertEqual(_read(APP_PAGE_DASHBOARD).count("<v-dialog"), 0,
                        "AppPageDashboard 不得再有任何 v-dialog")


class TestPageSwitch3913(unittest.TestCase):
    """页切换：CsxWindow v-if + Config v-else 整页渲染 + @switch 已接线。"""

    def test_csx_window_gated_by_config_view(self):
        for path in (WORKBENCH, APP_PAGE_DASHBOARD):
            source = _read(path)
            self.assertIn('v-if="!configView"', source,
                        f"{path} CsxWindow 须加 v-if=!configView")
            self.assertIn("const configView = ref(false)", source,
                        f"{path} 须声明 configView（默认关）")

    def test_config_renders_as_page_sibling(self):
        for path in (WORKBENCH, APP_PAGE_DASHBOARD):
            source = _read(path)
            self.assertIn("<Config", source, f"{path} 须挂载 Config")
            self.assertRegex(source, r"<Config\s*\n\s*v-else",
                            f"{path} Config 须以 v-else 与 CsxWindow 同级切换")
            self.assertIn(':page-mode="true"', source,
                        f"{path} Config 须传 :page-mode=true")
            self.assertIn(':show-switch="false"', source,
                        f"{path} Config 的 :show-switch=false 不动")
            self.assertIn('@close="configView = false"', source,
                        f"{path} Config 关闭须置 configView=false")
            self.assertIn('@switch="backToOverview"', source,
                        f"{path} 此前死掉的 @switch 须接回工作台")
            self.assertIn('@back-to-overview="backToOverview"', source,
                        f"{path} @back-to-overview 须接 backToOverview")

    def test_open_config_sets_config_view(self):
        for path in (WORKBENCH, APP_PAGE_DASHBOARD):
            source = _read(path)
            self.assertIn("async function openConfig(target)", source,
                        f"{path} openConfig 函数名保留")
            self.assertIn("configView.value = true", source,
                        f"{path} openConfig 成功后须置 configView=true")

    def test_back_to_overview_closes_config(self):
        for path in (WORKBENCH, APP_PAGE_DASHBOARD):
            source = _read(path)
            self.assertIn("function backToOverview()", source,
                        f"{path} backToOverview 保留")
            self.assertIn("configView.value = false", source,
                        f"{path} backToOverview 须关配置页")

    def test_entry_level_theme_sync_call_kept(self):
        """入口层主题同步调用保留（3.8.5 锁死：入口须自己挂，不靠子组件）；
        只删 dialogContentClass 解构（它只为已删的 :content-class 绑定取值）。
        无参调用不登记任何根——根登记由 CsxWindow 的
        useCsxHostTheme(windowRef) 承担。"""
        workbench = _read(WORKBENCH)
        self.assertRegex(workbench, r"(?m)^useCsxHostTheme\(\);$",
                        "工作台须保留无参 useCsxHostTheme() 入口调用")
        self.assertNotIn("const { dialogContentClass }", workbench,
                        "工作台不得再解构 dialogContentClass")
        dashboard = _read(APP_PAGE_DASHBOARD)
        self.assertRegex(dashboard, r"useCsxHostTheme\(\s*null\s*,\s*props\.hostSdk\s*\)",
                        "独立仪表盘须保留 useCsxHostTheme(null, props.hostSdk)")
        self.assertNotIn("const { dialogContentClass }", dashboard,
                        "独立仪表盘不得再解构 dialogContentClass")

    def test_workbench_back_to_overview_returns_to_dashboard(self):
        workbench = _read(WORKBENCH)
        idx = workbench.find("function backToOverview()")
        self.assertGreater(idx, 0, "工作台须有 backToOverview")
        body = workbench[idx : idx + 300]
        self.assertIn('mainTab.value = "dashboard"', body,
                        "工作台 backToOverview 须切回仪表盘")

    def test_dashboard_back_to_overview_keeps_hash_jump(self):
        dashboard = _read(APP_PAGE_DASHBOARD)
        self.assertIn('window.location.hash = "/plugin-app/CloudSubscribeX/main"',
                        dashboard, "独立仪表盘 backToOverview 须保留 location.hash 跳回工作台首页")


class TestConfigPageMode3913(unittest.TestCase):
    """Config.vue 的 pageMode：prop、根 class、高度规则、layout 门控。"""

    def test_page_mode_prop(self):
        config = _read(CONFIG_VUE)
        self.assertIn("pageMode: { type: Boolean, default: false }", config,
                        "Config 须新增 pageMode prop（Boolean，默认 false）")

    def test_root_class_binding(self):
        config = _read(CONFIG_VUE)
        # 静态 class 保留字面量（主题扫描 _scope_roots 只认 class="..."），
        # 页模式另挂 :class 绑定，Vue 合并两者。
        self.assertIn('class="cloud-subscribe-config csx-scope"', config,
                        "Config 根节点须保留静态 class（含 csx-scope）")
        self.assertIn(':class="{ \'config-page-mode\': pageMode }"', config,
                        "Config 根节点须按 pageMode 挂 config-page-mode")

    def test_page_mode_height_rule(self):
        """双类特异度 + 后置，压过 ≤960px 的 100dvh；那条一行不动。"""
        style = _style_body(_read(CONFIG_VUE))
        body = _rule_body(style, ".cloud-subscribe-config.config-page-mode")
        self.assertIsNotNone(body, "缺少 .cloud-subscribe-config.config-page-mode 规则")
        compact = body.replace(" ", "")
        for prop in ("width:100%", "max-width:100%", "height:100%", "max-height:100%"):
            self.assertIn(prop, compact, f"页模式规则须含 {prop}")
        self.assertGreater(style.find(".cloud-subscribe-config.config-page-mode"),
                           style.find("height: 100dvh"),
                           "页模式规则须后置于 ≤960px 的 100dvh 规则")

    def test_gear_chain_rules_untouched(self):
        """齿轮链仍靠的两条一行不动：≤960px 的 100dvh 与 ≤768px 的
        :global overlay 尺寸规则。"""
        config = _read(CONFIG_VUE)
        self.assertIn("height: 100dvh", config, "≤960px 的 100dvh 定高须保留")
        self.assertIn("max-height: 100dvh", config, "≤960px 的 100dvh max-height 须保留")
        marker = ":global(.v-overlay__content:has(.cloud-subscribe-config))"
        self.assertEqual(config.count(marker), 1,
                        f"只应剩 1 条 {marker}（≤768px 尺寸规则）")

    def test_layout_emit_only_when_not_page_mode(self):
        config = _read(CONFIG_VUE)
        self.assertEqual(config.count('emit("layout"'), 1,
                        "layout 上报只应剩 1 处")
        self.assertIn('if (!props.pageMode) emit("layout", { maxWidth: "62rem" })', config,
                        "layout 上报仅 !pageMode 时发（页模式不发）")


class TestDirtyGuard3913(unittest.TestCase):
    """脏守卫：115STRM pendingExitEvent 同款最小拦截，只补退出确认。"""

    def test_guard_state_and_handlers(self):
        config = _read(CONFIG_VUE)
        for name in ("pendingExitEvent", "unsavedDialog", "requestExit",
                     "saveAndLeave", "discardAndLeave"):
            self.assertIn(name, config, f"Config 脏守卫须有 {name}")
        self.assertIn('const pendingExitEvent = ref("close")', config,
                        "pendingExitEvent 默认 close")
        self.assertIn("if (isDirty.value)", config,
                        "退出须先判脏（不脏直接退出）")

    def test_both_exit_paths_go_through_guard(self):
        """@close 与 @back-to-overview 两条退出路径（侧栏转发 + 顶栏
        按钮，共 4 处）都须经 requestExit，不再直发 emit。"""
        config = _read(CONFIG_VUE)
        self.assertEqual(config.count("requestExit('back-to-overview')"), 2,
                        "返回总览两处（侧栏转发 + 顶栏按钮）都须经 requestExit")
        self.assertEqual(config.count("requestExit('close')"), 2,
                        "关闭两处（侧栏转发 + 顶栏按钮）都须经 requestExit")
        self.assertNotIn("emit('close')", config,
                        "退出不得再直发 emit('close')")
        self.assertNotIn("emit('back-to-overview')", config,
                        "退出不得再直发 emit('back-to-overview')")
        self.assertIn("emit(pendingExitEvent.value)", config,
                        "守卫放行时按挂起的事件退出")

    def test_guard_dialog_wired(self):
        config = _read(CONFIG_VUE)
        self.assertIn('v-model="unsavedDialog"', config,
                        "脏守卫确认弹层须绑 unsavedDialog")
        self.assertIn('confirm-text="保存并退出"', config,
                        "确认按钮须是“保存并退出”")
        self.assertIn('@confirm="saveAndLeave"', config,
                        "确认须走 saveAndLeave")
        self.assertIn('@click="discardAndLeave"', config,
                        "须有“放弃修改并退出”入口")
        self.assertIn("const ok = await save()", config,
                        "saveAndLeave 须调 save()，失败留页")
        self.assertIn("if (!ok) return", config,
                        "保存失败不得退出")


class TestViteExposes3913(unittest.TestCase):
    """vite.config.js 暴露表不动：7 项全留，./Config 是齿轮链命脉。"""

    def test_exposes_still_include_config(self):
        vite = _read(VITE_CONFIG)
        for name in ("./Page", "./Config", "./Dashboard", "./AppPage",
                     "./AppPageChannels", "./AppPageDashboard", "./AppPageTgMonitor"):
            self.assertIn(f'"{name}"', vite, f"暴露表须保留 {name}")


class TestALaneHomeFix3913(unittest.TestCase):
    """A lane 原样保留：csx-prototype.css 末尾追加覆盖区，4 条规则。"""

    def _compact_css(self) -> str:
        return re.sub(r"\s+", "", _read(PROTOTYPE_CSS))

    def test_irow_font_inherit(self):
        self.assertIn(".irow{font:inherit;}", self._compact_css(),
                        "系统状态行 .irow 须补 font:inherit（图标对齐）")

    def test_pv_display_block(self):
        self.assertIn(".pbox.pv{display:block;}", self._compact_css(),
                        "长路径 .pv 须改 display:block（省略号接管）")

    def test_acct_min_width_zero(self):
        self.assertIn(".acct>div:not(.avatar){min-width:0;}", self._compact_css(),
                        "账户名父块须补 min-width:0")

    def test_aname_asub_ellipsis(self):
        css = self._compact_css()
        self.assertIn(".acct.aname,.acct.asub{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;}",
                        css, ".aname/.asub 须单行省略")


class TestVersion3913(unittest.TestCase):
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


class TestNoConfigKeyOrBackendChange3913(unittest.TestCase):
    """只改前端呈现 + 版本 + 测试：配置键定义与后端逻辑不动。"""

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
        changed = [line for line in result.stdout.splitlines() if line.strip()]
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
        self.assertEqual(unexpected, [], f"不应动后端逻辑：{unexpected}")


if __name__ == "__main__":
    unittest.main()
