"""3.8.3 深色主题同步修复测试：深色宿主下插件卡片不再恒为浅色。

根因（3.8.2 真机验证：MP 切深色后宿主侧栏变深，插件卡片仍是白色/
浅色，暗色 token surface 22,32,47 / 文字 241,245,249 全未生效）：
- 信号错：3.8.2 只读 document.documentElement/body 的 dataset.theme
  （html[data-theme]），但 MP 根本不写 data-theme。MP 核心 clone
  （jxxghp/MoviePilot，HEAD 0caa7fc）是纯后端 Python 仓库，app/ 下
  grep "theme" 只有 Vuetify 渲染模式等零星提及，全仓无 data-theme、
  无 v-theme--dark、无主题名存储——html[data-theme] 是未经证实的假设。
  真信号是 Vuetify 3：主题对象 useTheme().global.current.value.dark /
  .name + html/body 上的 v-theme--dark 类（115STRM 的 useThemeAdapter
  在同一台宿主上实测跟随正常，读的就是这三重信号）。
- 重绘漏：3.8.2 的 observer 回调只更新响应式 _state，从不把
  data-csx-theme 重写到已挂载的 scope 根元素上（applyToRoot 只在
  onMounted 跑一次），挂载后切主题卡片永远不重绘；且 observer 只监听
  data-theme（+ body 的 class），Vuetify 只换类（v-theme--dark）的
  切换必然漏掉。

修法（照抄 115STRM 三重信号，优先级 Vuetify > data-theme > class
子串；observer 监听 html 的 data-theme/class/style + body 的
data-theme/class；每次同步后把属性重写到所有已挂根元素）：
- 行为级测试：node 下用最小 DOM 桩 + 可控 Vuetify 桩执行真实的
  useCsxHostTheme.js（tests/cs383_theme_harness/run.mjs），模拟宿主
  主题信号变化，断言 data-csx-theme / data-csx-transparent /
  dialogContentClass 跟着切换。反向验证过：对 3.8.2 旧版 composable
  跑同一 harness，19 项里 14 项失败（含 Vuetify dark 未检出、只换类
  未检出、根属性从未写入）。
- 其余只做静态断言（读源码文本 + 已构建的 dist，不启动构建、不碰
  线上实例）。dist 断言读已构建产物（plugins.v3/cloudsubscribex/dist）：
  发版流程先 `pnpm build` 再跑全量单测；本地未构建时相关用例会明确
  失败并提示先构建（不静默跳过）。

本任务只修缺陷 2（深色同步），不碰 Dock / PluginWorkbench #footer；
版本号由协调员在集成时统一升 3.8.3，本文件不含版本一致断言。

运行：``cd <repo> && python -m unittest tests.test_csx_theme_3_8_3 -v``
"""

from __future__ import annotations

import os
import re
import subprocess
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(REPO_ROOT, "frontend", "cloudsubscribex", "src")
COMPONENTS = os.path.join(SRC, "components")
DIST = os.path.join(REPO_ROOT, "plugins.v3", "cloudsubscribex", "dist", "assets")

THEME_CSS = os.path.join(SRC, "styles", "csx-theme.css")
HOST_THEME = os.path.join(SRC, "composables", "useCsxHostTheme.js")
VITE_CONFIG = os.path.join(REPO_ROOT, "frontend", "cloudsubscribex", "vite.config.js")
HARNESS = os.path.join(REPO_ROOT, "tests", "cs383_theme_harness", "run.mjs")


def _read(path: str) -> str:
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def _src(relpath: str) -> str:
    return _read(os.path.join(SRC, relpath))


def _dist_theme_css() -> str:
    """remoteEntry.js 暴露清单里引用的 csx-theme 构建产物。"""
    remote_entry = os.path.join(DIST, "remoteEntry.js")
    assert os.path.isfile(remote_entry), (
        "dist 未构建：先跑 pnpm build（frontend/cloudsubscribex），"
        "再跑本测试（发版流程亦然）"
    )
    manifest = _read(remote_entry)
    match = re.search(r"csx-theme-[A-Za-z0-9_-]+\.css", manifest)
    assert match, "remoteEntry.js 的暴露清单应引用 csx-theme CSS"
    path = os.path.join(DIST, match.group(0))
    assert os.path.isfile(path), f"remoteEntry 引用的主题产物不存在：{path}"
    return _read(path)


class TestHostThemeSignals(unittest.TestCase):
    """信号源：三重信号缺一不可，且 Vuetify 优先。"""

    def test_reads_vuetify_theme_first(self):
        composable = _read(HOST_THEME)
        self.assertIn('import { useTheme } from "vuetify"', composable)
        self.assertIn("useTheme()", composable, "应调宿主 Vuetify 的 useTheme()")
        self.assertIn("global", composable)
        self.assertIn("current", composable)
        self.assertIn(".dark", composable, "应读 global.current.value.dark")
        self.assertIn("name", composable, "透明判定应读 global.name.value")

    def test_vuetify_call_is_guarded(self):
        # 联邦外/无宿主 Vuetify 上下文时 useTheme() 会抛错，必须兜底，
        # 不能让整个插件页白屏（与 115STRM 的 try/catch 同款）。
        composable = _read(HOST_THEME)
        self.assertRegex(
            composable,
            r"try\s*\{\s*_vuetifyTheme = useTheme\(\);\s*\} catch",
            "useTheme() 调用应包在 try/catch 里",
        )

    def test_reads_dom_data_theme_and_class_substrings(self):
        composable = _read(HOST_THEME)
        self.assertIn("getAttribute", composable, "应读 DOM data-theme")
        self.assertIn('"data-theme"', composable, "应读 DOM data-theme 属性")
        self.assertIn("theme--dark", composable, "应查 class 子串 theme--dark")
        self.assertIn("theme--purple", composable, "紫色暗色主题也应判 dark")
        self.assertIn("theme--transparent", composable, "应查 class 子串 theme--transparent")

    def test_vuetify_is_a_shared_singleton(self):
        # useTheme() 只有拿到宿主那一个 Vuetify 实例才有意义：联邦共享
        # 必须是单例（与 115STRM 的 vite.config 同款配置）。
        config = _read(VITE_CONFIG)
        match = re.search(r"vuetify:\s*\{([^}]*)\}", config)
        self.assertIsNotNone(match, "vite.config 应共享 vuetify")
        self.assertIn("singleton: true", match.group(1), "共享 vuetify 应是单例")
        self.assertIn("generate: false", match.group(1), "共享 vuetify 不应由远程生成")

    def test_no_html_selector_reintroduced(self):
        # 联邦 CSS 过滤会删掉 html[...] 开头的选择器（3.8.0 dist 实测
        # 教训）；主题继续走 .csx-scope[data-csx-theme="dark"] 方案。
        # 注释里的文字提及不算：先剥掉 JS 注释再断言。
        code = re.sub(r"/\*.*?\*/", "", _read(HOST_THEME), flags=re.DOTALL)
        code = re.sub(r"(?m)^\s*//.*$", "", code)
        self.assertNotRegex(code, r"html\[data-theme", "不得重新引入 html[data-theme] 选择器")
        css = re.sub(r"/\*.*?\*/", "", _read(THEME_CSS), flags=re.DOTALL)
        self.assertNotRegex(css, r"(?<![\w-])html\s*\[", "主题 CSS 不得含 html[ 选择器")


class TestObserverAndReapply(unittest.TestCase):
    """监听与重绘：只换类的切换不能漏，挂载后切主题必须重写根属性。"""

    def test_observer_watches_class_and_style_on_html(self):
        composable = _read(HOST_THEME)
        match = re.search(
            r"_observer\.observe\(document\.documentElement,\s*\{([^}]*)\}",
            composable,
            flags=re.DOTALL,
        )
        self.assertIsNotNone(match, "observer 应监听 documentElement")
        filters = match.group(1)
        for attr in ("data-theme", "class", "style"):
            self.assertIn(f'"{attr}"', filters, f"html 监听应含 {attr}")

    def test_observer_watches_body_class(self):
        composable = _read(HOST_THEME)
        match = re.search(
            r"_observer\.observe\(document\.body,\s*\{([^}]*)\}",
            composable,
            flags=re.DOTALL,
        )
        self.assertIsNotNone(match, "observer 应监听 body")
        for attr in ("data-theme", "class"):
            self.assertIn(f'"{attr}"', match.group(1), f"body 监听应含 {attr}")

    def test_sync_reapplies_to_all_registered_roots(self):
        # 3.8.2 漏掉的一步：observer 回调只改 _state 不改 DOM。本版每次
        # 同步后把属性重写到所有已挂 rootRef 的根元素上。
        composable = _read(HOST_THEME)
        self.assertIn("_roots", composable, "应登记所有挂了 rootRef 的根元素")
        self.assertIn("applyToAllRoots", composable)
        sync_body = re.search(
            r"function syncStateFromDom\(\) \{(.*?)\n\}", composable, flags=re.DOTALL
        )
        self.assertIsNotNone(sync_body, "应有 syncStateFromDom")
        self.assertIn("applyToAllRoots()", sync_body.group(1), "每次同步后应重写全部根属性")

    def test_unmount_unregisters_root_but_keeps_shared_observer(self):
        composable = _read(HOST_THEME)
        self.assertIn("_roots.delete(rootRef)", composable, "卸载应注销本组件的根元素")
        self.assertNotIn("_observer.disconnect()", composable, "共享 observer 不得随单个组件卸载断开")

    def test_public_api_unchanged(self):
        composable = _read(HOST_THEME)
        # 3.8.5：签名多了一个可选第二参 hostSdk（显式传入的官方 SDK），
        # 其余返回值不变；旧断言认的字面量随之更新，理由见任务说明。
        self.assertIn("export function useCsxHostTheme(rootRef, hostSdk = null)", composable)
        for name in ("syncCsxHostTheme", "isDark", "isTransparent", "dialogContentClass"):
            self.assertIn(name, composable, f"对外 API 应保留 {name}")
        self.assertIn("themeMode", composable, "应新增与 115STRM 同名的 themeMode")


class TestBehaviorWithDomStub(unittest.TestCase):
    """行为级：node 下最小 DOM 桩 + 可控 Vuetify 桩跑真实 composable。"""

    def test_host_theme_signals_drive_tokens(self):
        self.assertTrue(os.path.isfile(HARNESS), "行为 harness 应存在")
        result = subprocess.run(
            ["node", HARNESS],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=120,
        )
        self.assertEqual(
            result.returncode,
            0,
            f"node harness 应全过：\n{result.stdout}\n{result.stderr}",
        )
        self.assertIn("ALL PASS", result.stdout)
        self.assertNotIn("FAIL", result.stdout)


class TestFederationEntriesThemeSync(unittest.TestCase):
    """五个联邦入口：每页的 scope 根都必须同步宿主主题。

    三处直接挂 rootRef（AppPage 渠道分支 / AppPageChannels / Config），
    两处经总渲染的子组件挂（AppPageDashboard → CsxWindow 的 windowRef；
    AppPageTgMonitor → TgMonitor 的 scopeRef）——子组件总渲染，
    覆盖是实的，不是“调了 composable 就算”。"""

    def test_entries_have_theme_sync(self):
        # 3.8.5：入口调用多了可选第二参 props.hostSdk（显式传入官方 SDK），
        # 标记改用正则，允许有或无第二参；AppPageDashboard 无 scope 根，
        # 改调 useCsxHostTheme(null, props.hostSdk)。
        entries = {
            "components/AppPage.vue": (
                r"useCsxHostTheme\(\s*channelsScopeRef(\s*,\s*props\.hostSdk)?\s*\)",
                None,
            ),
            "components/AppPageChannels.vue": (
                r"useCsxHostTheme\(\s*channelsScopeRef(\s*,\s*props\.hostSdk)?\s*\)",
                None,
            ),
            "components/Config.vue": (
                r"useCsxHostTheme\(\s*configRootRef(\s*,\s*props\.hostSdk)?\s*\)",
                None,
            ),
            "components/AppPageDashboard.vue": (
                r"useCsxHostTheme\(\s*null\s*,\s*props\.hostSdk\s*\)",
                ("components/CsxWindow.vue", r"useCsxHostTheme\(\s*windowRef(\s*,\s*props\.hostSdk)?\s*\)"),
            ),
            "components/AppPageTgMonitor.vue": (
                "<TgMonitor",
                ("components/TgMonitor.vue", r"useCsxHostTheme\(\s*scopeRef(\s*,\s*props\.hostSdk)?\s*\)"),
            ),
        }
        for relpath, (marker, via_child) in entries.items():
            source = _src(relpath)
            if marker.startswith("useCsxHostTheme"):
                self.assertRegex(source, marker, f"{relpath} 应挂主题同步（{marker}）")
            else:
                self.assertIn(marker, source, f"{relpath} 应挂主题同步（{marker}）")
            if via_child:
                child_path, child_marker = via_child
                self.assertRegex(
                    _src(child_path),
                    child_marker,
                    f"{relpath} 经 {child_path} 挂主题同步（{child_marker}）",
                )

    def test_entries_import_theme_css(self):
        # 主题进联邦图的前提：五个入口都 import theme.js（3.8.1 的教训）。
        for relpath in (
            "components/AppPage.vue",
            "components/AppPageDashboard.vue",
            "components/AppPageChannels.vue",
            "components/AppPageTgMonitor.vue",
            "components/Config.vue",
        ):
            self.assertIn(
                'import "../theme.js"',
                _src(relpath),
                f"{relpath} 应 import theme.js",
            )


class TestBuiltDarkTokens(unittest.TestCase):
    """暗色 token 确实进了构建产物：源码里有不等于构建后有（3.8.0 的教训）。"""

    def test_built_css_has_dark_scope_tokens(self):
        built = _dist_theme_css()
        # 构建产物会压缩掉属性选择器的引号：.csx-scope[data-csx-theme=dark]。
        self.assertIn(".csx-scope[data-csx-theme=", built, "构建产物应含暗色 scope 规则")
        self.assertIn(
            "--v-theme-surface:22,32,47",
            built.replace(" ", ""),
            "构建产物暗色 surface 应是自己的 22,32,47",
        )
        self.assertIn(
            "--v-theme-on-surface:241,245,249",
            built.replace(" ", ""),
            "构建产物暗色文字应写死自己的值",
        )
        self.assertNotRegex(built, r"html\[", "构建产物不得含 html[ 选择器")


if __name__ == "__main__":
    unittest.main()
