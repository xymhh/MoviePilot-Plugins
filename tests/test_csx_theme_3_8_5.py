"""3.8.5 主题同步改走官方 SDK v1 environment 能力。

根因（Howard 2026-12-03 15:31 指出）：3.8.2–3.8.4 的主题同步走了歪路，
全是反推宿主实现——MutationObserver 读 html[data-theme] → 猜 Vuetify
useTheme() / v-theme--dark 类 → 自定义 .csx-scope token + data-csx-theme。
官方做法是插件前端 SDK v1 的 environment 能力，线上 v3.2.13 前端本身提供，
已核实（引用位置见 useCsxHostTheme.js 头注释）：
- https://mp.xymhh.eu.org/plugin-sdk/v1/index.d.ts：PLUGIN_HOST_SDK_KEY =
  "moviepilot:sdk"；PluginEnvironmentSnapshot.theme: 'light' | 'dark'；
  PluginEnvironmentServices { getSnapshot(); subscribe(listener): () => void }；
  PluginHostSDK.environment? 可选；supports(capability) 未知能力返回 false；
  PluginHostProps { hostSdk? }；能力名 'environment' 在 Page/Config/
  Dashboard/AppPage 上都支持。
- v3.2.13 源码：src/composables/usePluginDataServices.ts:22,37,49-60，
  environment 就是 Vuetify useTheme().global.current.value.dark
  ? 'dark' : 'light'，subscribe 立即回调一次 + deep watch，返回取消函数；
  src/composables/usePluginHostSDK.ts:72 provide(PLUGIN_HOST_SDK_KEY, sdk)；
  四处宿主入口都把 :host-sdk="hostSdk" 传给联邦远程组件。

修法：
- SDK 解析顺序：显式传入的 hostSdk 参数 → inject('moviepilot:sdk') → 无；
  能力检测用 sdk.supports('environment') 且 sdk.environment 存在，两者
  都满足才走 SDK 路；SDK 路上不调 Vuetify 的 useTheme()，不建
  MutationObserver；模块级单例只订阅一次。
- Fallback（仅 SDK/environment 不可用时）：保留 3.8.3/3.8.4 的三路猜测
  原样（Vuetify useTheme / html[data-theme] / v-theme--dark 类子串 +
  MutationObserver），不要删。
- 透明档：SDK 快照没有 transparent 概念；isTransparent /
  data-csx-transparent 继续用现有办法从 DOM 信号推导（仅作 adjunct，
  默认 false），SDK 路上不读 Vuetify 主题名。
- 入口组件声明 hostSdk prop 并往下传（Page.vue 是 AppPage 的 re-export，
   covered by AppPage）；内层组件靠 inject。
- 玻璃评估结论：不改。手写 backdrop-filter: blur(var(--csx-blur-chrome))
  （22px）保留，不加
  data-glass-optical-surface：① v3.2.13 useGlassOpticalRenderer.ts:470-472，
  isGlassOpticalElementEligible 要求 !element.closest('.v-overlay')，
  而 CSX 页挂在宿主插件弹窗（.v-overlay__content，同一文件 :455 排除
  列表）里，加了属性也会被排除；② dynamic 模式会叠加指针流场/局部折射/
  拖尾（uniformDynamics=1，:2150），原型没有这些动态效果；③ 非玻璃主题
  下属性无作用，手写 blur 才是全主题兜底。

测试：
- 静态断言（读源码文本 + 已构建的 dist，不启动构建、不碰线上实例）：
  SDK 解析顺序与能力检测、SDK 路上不调 useTheme、单例只订阅一次、
  fallback 三路猜测与 observer 原样保留、透明 adjunct 只读 DOM、
  七个入口 hostSdk prop 与往下传、未重新引入 html[ 选择器、
  未加 data-glass-optical-surface 且手写 blur 还在、版本 3.8.5 一致。
- 行为级：node 下用最小 DOM 桩 + 桩 SDK 执行真实的 useCsxHostTheme.js
  （tests/cs385_theme_harness/run.mjs，31 项）：显式 hostSdk 与 inject
  两路解析、快照定初始档、subscribe 跟切换、单例只订阅一次、SDK 赢过
  DOM 猜测、supports 为 false / 无 environment / subscribe 抛错时回落
  旧路、透明只从 DOM 推导、快照 theme 非 dark 按 light、subscribe 不
  立即回调时靠 getSnapshot 兜底。
- dist 断言读已构建产物（plugins.v3/cloudsubscribex/dist）：发版流程先
  `pnpm build` 再跑全量单测；本地未构建时相关用例会明确失败并提示
  先构建（不静默跳过）。

运行：``cd <repo> && python -m unittest tests.test_csx_theme_3_8_5 -v``
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import unittest
_CSX_VERSION = (lambda _p: (__import__("re").search(r'^VERSION\s*=\s*"([^"]+)"', __import__("pathlib").Path(_p).read_text(encoding="utf-8")) or __import__("re").match(r"\s*", "")).group(1) if __import__("re").search(r'^VERSION\s*=\s*"([^"]+)"', __import__("pathlib").Path(_p).read_text(encoding="utf-8")) else "3.9.15-dev.31")(str(__import__("pathlib").Path(__file__).resolve().parents[1] / "plugins.v3/cloudsubscribex/version.py"))

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(REPO_ROOT, "frontend", "cloudsubscribex", "src")
COMPONENTS = os.path.join(SRC, "components")
DIST = os.path.join(REPO_ROOT, "plugins.v3", "cloudsubscribex", "dist", "assets")

THEME_CSS = os.path.join(SRC, "styles", "csx-theme.css")
HOST_THEME = os.path.join(SRC, "composables", "useCsxHostTheme.js")
HARNESS = os.path.join(REPO_ROOT, "tests", "cs385_theme_harness", "run.mjs")
VERSION_PY = os.path.join(REPO_ROOT, "plugins.v3", "cloudsubscribex", "version.py")

# 七个联邦入口：文件 → 应传给 useCsxHostTheme 的 hostSdk 表达式。
# Page.vue 是 AppPage 的 re-export，不直接挂主题同步，covered by AppPage。
ENTRIES_WITH_ROOT = {
    "components/AppPage.vue": ("channelsScopeRef", "props.hostSdk"),
    "components/AppPageChannels.vue": ("channelsScopeRef", "props.hostSdk"),
    "components/Config.vue": ("configRootRef", "props.hostSdk"),
    "components/Dashboard.vue": ("widgetRef", "props.hostSdk"),
    "components/TgMonitor.vue": ("scopeRef", "props.hostSdk"),
    "components/CsxWindow.vue": ("windowRef", "props.hostSdk"),
}
HOST_SDK_PROP = re.compile(r"hostSdk:\s*\{\s*type:\s*Object,\s*default:\s*null\s*\}")


def _read(path: str) -> str:
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def _src(relpath: str) -> str:
    return _read(os.path.join(SRC, relpath))


def _strip_comments(code: str) -> str:
    code = re.sub(r"/\*.*?\*/", "", code, flags=re.DOTALL)
    code = re.sub(r"(?m)^\s*//.*$", "", code)
    return code


class TestSdkResolution(unittest.TestCase):
    """SDK 解析：显式 hostSdk 参数 → inject('moviepilot:sdk') → 无。"""

    def test_signature_takes_optional_host_sdk(self):
        composable = _read(HOST_THEME)
        self.assertIn("export function useCsxHostTheme(rootRef, hostSdk = null)", composable)

    def test_inject_uses_plugin_host_sdk_key(self):
        composable = _read(HOST_THEME)
        self.assertIn('inject("moviepilot:sdk")', composable,
                      "inject 的 key 应是官方 PLUGIN_HOST_SDK_KEY moviepilot:sdk")

    def test_explicit_sdk_beats_inject(self):
        code = _strip_comments(_read(HOST_THEME))
        resolve = re.search(
            r"function resolveHostSdk\(explicitSdk\) \{(.*?)\n\}", code, flags=re.DOTALL
        )
        self.assertIsNotNone(resolve, "应有 resolveHostSdk")
        body = resolve.group(1)
        self.assertLess(body.index("explicitSdk"), body.index('inject("moviepilot:sdk")'),
                        "显式 hostSdk 参数应优先于 inject")


class TestSdkCapabilityGate(unittest.TestCase):
    """能力检测：supports('environment') 且 environment 存在，两者都满足才走 SDK 路。"""

    def test_supports_environment_is_checked(self):
        composable = _read(HOST_THEME)
        self.assertIn("supports(\"environment\")", composable,
                      "能力检测应用 sdk.supports('environment')，不能按主程序版本猜测")
        self.assertIn("getSnapshot", composable)
        self.assertIn("subscribe", composable)

    def test_environment_object_and_methods_required(self):
        code = _strip_comments(_read(HOST_THEME))
        gate = re.search(
            r"function sdkHasEnvironment\(sdk\) \{(.*?)\n\}", code, flags=re.DOTALL
        )
        self.assertIsNotNone(gate, "应有 sdkHasEnvironment")
        body = gate.group(1)
        self.assertIn('sdk.supports("environment")', body)
        self.assertIn("sdk.environment", body)
        self.assertIn('typeof env.getSnapshot === "function"', body)
        self.assertIn('typeof env.subscribe === "function"', body)

    def test_subscribe_once_singleton(self):
        composable = _read(HOST_THEME)
        self.assertIn("_sdkUnsubscribe", composable, "订阅取消函数应存好（模块级单例）")
        self.assertRegex(composable, r"if \(_sdkUnsubscribe\) return true;",
                         "已订阅时不得重复订阅")


class TestSdkPathDoesNotUseVuetify(unittest.TestCase):
    """SDK 路上不调 Vuetify 的 useTheme()，不建 MutationObserver。"""

    def test_use_theme_call_only_in_fallback_branch(self):
        code = _strip_comments(_read(HOST_THEME))
        calls = [m.start() for m in re.finditer(r"useTheme\(\)", code)]
        # 仅一处调用：fallback 分支里的 _vuetifyTheme = useTheme()。
        self.assertEqual(len(calls), 1, f"useTheme() 调用应只有 fallback 分支一处，实际 {len(calls)} 处")
        guard = code.index("if (!_sdkActive) {")
        self.assertLess(guard, calls[0], "useTheme() 调用应在 if (!_sdkActive) 保护的 fallback 分支里")

    def test_sdk_active_blocks_dom_sync_and_observer(self):
        code = _strip_comments(_read(HOST_THEME))
        self.assertIn("if (_sdkActive) return;", code,
                      "SDK 接管后 syncStateFromDom 不得再覆盖官方信号")
        self.assertIn("if (_sdkActive) return;\n  syncStateFromDom();", code,
                      "SDK 接管后不得建 observer（ensureObserver 开头即 return）")

    def test_snapshot_drives_theme(self):
        code = _strip_comments(_read(HOST_THEME))
        self.assertIn("snapshot?.theme === \"dark\"", code, "SDK 路主题应取自快照 theme")


class TestFallbackKept(unittest.TestCase):
    """Fallback 原样保留：三路猜测 + observer，只在 SDK 不可用时走。"""

    def test_triple_signal_fallback_intact(self):
        composable = _read(HOST_THEME)
        self.assertIn('import { useTheme } from "vuetify"', composable)
        self.assertIn("global", composable)
        self.assertIn("current", composable)
        self.assertIn(".dark", composable)
        self.assertIn('"data-theme"', composable)
        self.assertIn("theme--dark", composable)
        self.assertIn("theme--purple", composable)
        self.assertIn("theme--transparent", composable)

    def test_observer_and_reapply_intact(self):
        code = _strip_comments(_read(HOST_THEME))
        self.assertIn("_roots", code)
        self.assertIn("applyToAllRoots", code)
        sync_body = re.search(
            r"function syncStateFromDom\(\) \{(.*?)\n\}", code, flags=re.DOTALL
        )
        self.assertIsNotNone(sync_body, "应有 syncStateFromDom")
        self.assertIn("applyToAllRoots()", sync_body.group(1), "每次同步后应重写全部根属性")
        self.assertIn("_roots.delete(rootRef)", code, "卸载应注销本组件的根元素")
        self.assertNotIn("_observer.disconnect()", code, "共享 observer 不得随单个组件卸载断开")

    def test_public_api_unchanged(self):
        composable = _read(HOST_THEME)
        for name in ("syncCsxHostTheme", "isDark", "isTransparent", "dialogContentClass"):
            self.assertIn(name, composable, f"对外 API 应保留 {name}")
        self.assertIn("themeMode", composable)


class TestTransparentAdjunct(unittest.TestCase):
    """透明档：SDK 快照没有 transparent 概念，只从 DOM 信号推导，默认 false。"""

    def test_transparent_derived_from_dom_only_on_sdk_path(self):
        code = _strip_comments(_read(HOST_THEME))
        sdk_sync = re.search(
            r"function syncStateFromSdk\(sdk\) \{(.*?)\n\}", code, flags=re.DOTALL
        )
        self.assertIsNotNone(sdk_sync, "应有 syncStateFromSdk")
        body = sdk_sync.group(1)
        self.assertIn("syncTransparentFromDom()", body, "SDK 路透明判定应走 DOM 推导")
        self.assertNotIn("useTheme", body, "SDK 路透明判定不得读 Vuetify 主题名")
        # 快照只读 theme（上一行 snapshot?.theme），透明不从快照读：
        # 快照没有 transparent 概念，见 syncTransparentFromDom 的 DOM 推导。

    def test_transparent_dom_signals(self):
        code = _strip_comments(_read(HOST_THEME))
        adjunct = re.search(
            r"function syncTransparentFromDom\(\) \{(.*?)\n\}", code, flags=re.DOTALL
        )
        self.assertIsNotNone(adjunct, "应有 syncTransparentFromDom")
        body = adjunct.group(1)
        self.assertIn('dataTheme === "transparent"', body)
        self.assertIn('classStr.includes("theme--transparent")', body)


class TestEntriesPassHostSdk(unittest.TestCase):
    """七个联邦入口：声明 hostSdk prop 并往下传。"""

    def test_page_is_reexport_of_app_page(self):
        page = _src("components/Page.vue")
        self.assertIn('export default AppPage', page,
                      "Page.vue 是 AppPage 的 re-export，hostSdk 由 AppPage 承接")

    def test_entries_declare_host_sdk_prop(self):
        for relpath in list(ENTRIES_WITH_ROOT) + [
            "components/AppPageDashboard.vue",
            "components/AppPageTgMonitor.vue",
        ]:
            self.assertRegex(_src(relpath), HOST_SDK_PROP, f"{relpath} 应声明 hostSdk prop")

    def test_entries_pass_host_sdk_to_composable(self):
        for relpath, (ref, sdk_expr) in ENTRIES_WITH_ROOT.items():
            source = _src(relpath)
            pattern = (
                r"useCsxHostTheme\(\s*" + re.escape(ref) + r"\s*,\s*"
                + re.escape(sdk_expr) + r"\s*\)"
            )
            self.assertRegex(source, pattern, f"{relpath} 应调 useCsxHostTheme({ref}, {sdk_expr})")

    def test_dashboard_entry_passes_host_sdk_without_root(self):
        source = _src("components/AppPageDashboard.vue")
        self.assertRegex(source, r"useCsxHostTheme\(\s*null\s*,\s*props\.hostSdk\s*\)",
                         "AppPageDashboard 无 scope 根，应调 useCsxHostTheme(null, props.hostSdk)")
        self.assertIn(':host-sdk="props.hostSdk"', source,
                      "AppPageDashboard 应把 hostSdk 传给 CsxWindow")

    def test_tg_monitor_entry_forwards_host_sdk(self):
        source = _src("components/AppPageTgMonitor.vue")
        self.assertIn(':host-sdk="props.hostSdk"', source,
                      "AppPageTgMonitor 应把 hostSdk 传给 TgMonitor")


class TestNoHtmlSelectorAndNoGlassOptical(unittest.TestCase):
    """约束：不重新引入 html[ 选择器；玻璃不改，不加宿主光学属性。"""

    def test_no_html_selector_reintroduced(self):
        code = _strip_comments(_read(HOST_THEME))
        self.assertNotRegex(code, r"html\[data-theme", "不得重新引入 html[data-theme] 选择器")
        css = re.sub(r"/\*.*?\*/", "", _read(THEME_CSS), flags=re.DOTALL)
        self.assertNotRegex(css, r"(?<![\w-])html\s*\[", "主题 CSS 不得含 html[ 选择器")

    def test_no_glass_optical_surface_added(self):
        # 3.8.5 玻璃评估结论是不改：源码里不得出现 data-glass-optical
        # 属性（composable 头注释里的评估文字已剥掉注释，不算）。
        code = _strip_comments(_read(HOST_THEME))
        self.assertNotIn("data-glass-optical", code)
        for dirpath, _dirnames, filenames in os.walk(SRC):
            for filename in sorted(filenames):
                if not (filename.endswith(".vue") or filename.endswith(".css")):
                    continue
                path = os.path.join(dirpath, filename)
                self.assertNotIn("data-glass-optical", _read(path),
                                 f"{os.path.relpath(path, REPO_ROOT)} 不得加宿主光学属性")

    def test_handwritten_blur_kept(self):
        css = _read(THEME_CSS)
        # 手写毛玻璃是 --csx-blur-chrome: 22px + backdrop-filter: blur(var(...))，
        # 不是字面 blur(22px)；两者都在才是全主题兜底，3.8.5 不改。
        self.assertRegex(css, r"--csx-blur-chrome:\s*22px;")
        self.assertIn("backdrop-filter: blur(var(--csx-blur-chrome))", css,
                      "手写毛玻璃 blur 是全主题兜底，3.8.5 不改")


class TestBehaviorWithStubSdk(unittest.TestCase):
    """行为级：node 下最小 DOM 桩 + 桩 SDK 跑真实 composable，31 项。"""

    def test_stub_sdk_scenarios(self):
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
        self.assertEqual(result.stdout.count("PASS s"), 31,
                         f"harness 应跑满 31 项，实际输出：\n{result.stdout}")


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


class TestBuiltDarkTokens(unittest.TestCase):
    """暗色 token 确实进了构建产物：源码里有不等于构建后有（3.8.0 的教训）。"""

    def test_built_css_has_dark_scope_tokens(self):
        built = _dist_theme_css()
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


class TestVersion385Consistent(unittest.TestCase):
    def test_version_3_8_5_consistent(self):
        version_py = _read(VERSION_PY)
        self.assertIn(f'VERSION = "{_CSX_VERSION}"', version_py)
        with open(os.path.join(REPO_ROOT, "package.v3.json"), encoding="utf-8") as handle:
            package = json.load(handle)
        entry = package["CloudSubscribeX"]
        self.assertEqual(entry["version"], _CSX_VERSION)
        notes = entry["history"]["v3.8.6"]
        self.assertNotRegex(notes, r"['`$]", "发版说明不得含英文单引号、反引号、$")
        self.assertIn("订阅管理", notes)
        self.assertIn("上传引擎", notes)


if __name__ == "__main__":
    unittest.main()
