"""3.8.2 主题隔离测试：MP 主题颜色不再渗进 CSX。

根因（Howard 2026-12-03 亲自诊断）：复刻原型是独立页面自己管颜色，
线上插件嵌在 MP 里，MP 主题色渗进来打架。隔离做法照抄 115STRM：
全部 token 定义在 `.csx-scope` 上、不用 `:root`；Vuetify 变量在
scope 内重写，且 `.csx-scope.csx-scope *`（特异度 0,2,0）再写一遍；
暗色是自己的完整 token 集，文字写死自己的 rgba，surface 带自己的值；
弹层用 `.csx-dialog-overlay` 另起 scope 兜住。

3.8.1 只做了骨架（scope + data-csx-theme 同步），细节全漏：
- 主题只定义了 primary/secondary/info，但组件样式 300+ 处直接引用
  --v-theme-surface / on-surface / success / warning / error 等，
  均无 fallback，全由宿主透进来；
- `.csx-dialog-overlay` 的规则写了，却没有任何弹层挂这个类，
  22 个 v-dialog 全 teleport 到 scope 之外的 body 下；
- ChannelManager / TgMonitor / CheckinDashboard / Dashboard widget
  四个独立挂载点根节点根本没有 .csx-scope。

本文件只做静态断言（读源码文本 + 已构建的 dist，不启动构建、不碰
线上实例）。dist 断言读已构建产物（plugins.v3/cloudsubscribex/dist）：
发版流程先 `pnpm build` 再跑全量单测；本地未构建时相关用例会明确
失败并提示先构建（不静默跳过）。

运行：``cd <repo> && python -m unittest tests.test_csx_theme_isolation_3_8_2 -v``
"""

from __future__ import annotations

import json
import os
import re
import unittest
_CSX_VERSION = (lambda _p: (__import__("re").search(r'^VERSION\s*=\s*"([^"]+)"', __import__("pathlib").Path(_p).read_text(encoding="utf-8")) or __import__("re").match(r"\s*", "")).group(1) if __import__("re").search(r'^VERSION\s*=\s*"([^"]+)"', __import__("pathlib").Path(_p).read_text(encoding="utf-8")) else "3.9.15-dev.30")(str(__import__("pathlib").Path(__file__).resolve().parents[1] / "plugins.v3/cloudsubscribex/version.py"))

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(REPO_ROOT, "frontend", "cloudsubscribex", "src")
DIST = os.path.join(REPO_ROOT, "plugins.v3", "cloudsubscribex", "dist", "assets")
VERSION_PY = os.path.join(REPO_ROOT, "plugins.v3", "cloudsubscribex", "version.py")

THEME_CSS = os.path.join(SRC, "styles", "csx-theme.css")
HOST_THEME = os.path.join(SRC, "composables", "useCsxHostTheme.js")

# Vuetify 主题变量全集：组件样式里消费到的每一个 --v-theme-* 都必须
# 在此列出，且四档规则块（浅色/浅色 */深色/深色 *）里都要定义。
REQUIRED_V_THEME_VARS = (
    "primary",
    "on-primary",
    "secondary",
    "on-secondary",
    "info",
    "on-info",
    "surface",
    "on-surface",
    "surface-variant",
    "on-surface-variant",
    "background",
    "on-background",
    "success",
    "on-success",
    "warning",
    "on-warning",
    "error",
    "on-error",
)

# Vuetify 边框/强调变量：组件样式 60 余处直接引用（无 fallback），
# 同样是宿主值，取值按 Vuetify 默认（边框不透明度 0.12、强调 0.87），
# 颜色走 CSX 自己的 on-surface。
REQUIRED_V_UTILITY_VARS = (
    "border-color",
    "border-opacity",
    "high-emphasis-opacity",
)

# 含 v-dialog 的文件：相对路径 -> useCsxHostTheme 的相对 import。
# 3.9.10：ConfigAutoSubscribeTestDialog 等 6 个弹层已换成原型 SHEET
#（见 SHEET_DIALOG_FILES_3910），只剩这 4 个文件仍用 v-dialog（共 4 个）。
# 3.9.13：AppPageDashboard 与 PluginWorkbench 的 v-dialog 配置壳已删
#（改页切换），只剩 2 个文件仍用 v-dialog（共 2 个）。
DIALOG_FILES = {
    "components/dashboard/channel/ChannelEditDialog.vue": "../../../composables/useCsxHostTheme.js",
    "components/dashboard/ChannelManager.vue": "../../composables/useCsxHostTheme.js",
}

# 3.9.10 换成原型 SHEET 的弹层：相对路径 -> useCsxHostTheme 的相对
# import -> 自研弹层 .sheet 的专属类名。形态同 3.9.8 的 SHEET：Teleport
# 到 body，.overlay 自带 csx-scope + data-csx-theme（themeMode 同步）。
SHEET_DIALOG_FILES_3910 = {
    "components/config/ConfigAutoSubscribeTestDialog.vue": (
        "../../composables/useCsxHostTheme.js",
        "auto-subscribe-test-sheet",
    ),
    "components/config/ConfigResourcePreviewDialog.vue": (
        "../../composables/useCsxHostTheme.js",
        "source-preview-sheet",
    ),
    "components/config/ConfigSourceTestDialog.vue": (
        "../../composables/useCsxHostTheme.js",
        "source-test-sheet",
    ),
    "components/config/ConfigUnlockDialog.vue": (
        "../../composables/useCsxHostTheme.js",
        "unlock-sheet",
    ),
    "components/config/RegionMediaMapField.vue": (
        "../../composables/useCsxHostTheme.js",
        "edit-rule-sheet",
    ),
    "components/config/MultiSelectDialogField.vue": (
        "../../composables/useCsxHostTheme.js",
        "multi-select-sheet",
    ),
}

# 已换成原型 SHEET 的弹层：相对路径 -> useCsxHostTheme 的相对 import。
# 形态：Teleport 到 body，.overlay 自带 csx-scope + data-csx-theme
#（与 dialogContentClass 同款隔离，只是换成了原型弹层）。
SHEET_DIALOG_FILES = {
    "components/dialogs/ConfirmDialog.vue": "../../composables/useCsxHostTheme.js",
    "components/dialogs/QrCodeDialog.vue": "../../composables/useCsxHostTheme.js",
    "components/dialogs/DirectoryDialog.vue": "../../composables/useCsxHostTheme.js",
    "components/dialogs/DoctorDialog.vue": "../../composables/useCsxHostTheme.js",
    "components/dialogs/ManualResourceDialog.vue": "../../composables/useCsxHostTheme.js",
    "components/dialogs/OfflineTasksDialog.vue": "../../composables/useCsxHostTheme.js",
    "components/dialogs/OfflineTasksPanel.vue": "../../composables/useCsxHostTheme.js",
    "components/dialogs/CsxDirSelectorDialog.vue": "../../composables/useCsxHostTheme.js",
    "components/TgMonitor.vue": "../composables/useCsxHostTheme.js",
}

# 独立挂载点：根节点必须在 .csx-scope 内并同步宿主主题。渠道管理
# 本身保持上游 plain（test_csx_channels_upstream_3_5_2 的零 csx- 红线），
# 作用域由挂载壳 AppPage / AppPageChannels 提供；其余三处根节点自带。
STANDALONE_SCOPE_ROOTS = (
    ("components/AppPage.vue", 'ref="channelsScopeRef" class="csx-scope"'),
    ("components/AppPageChannels.vue", 'ref="channelsScopeRef" class="cloud-channels-page csx-scope"'),
    ("components/TgMonitor.vue", 'class="tg-monitor csx-scope"'),
    ("components/dashboard/CheckinDashboard.vue", 'class="checkin-dashboard csx-scope"'),
    ("components/Dashboard.vue", 'class="cloud-dashboard csx-scope"'),
)


def _read(path: str) -> str:
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def _src(relpath: str) -> str:
    return _read(os.path.join(SRC, relpath))


def _strip_css_comments(css: str) -> str:
    return re.sub(r"/\*.*?\*/", "", css, flags=re.DOTALL)


def _theme_block(selector_pattern: str) -> str:
    css = _strip_css_comments(_read(THEME_CSS))
    match = re.search(selector_pattern + r"\s*\{(.*?)\}", css, flags=re.DOTALL)
    assert match, f"主题缺少规则块：{selector_pattern}"
    return match.group(1)


def _dialog_tag_spans(text: str):
    """所有 <v-dialog ...> 开标签跨度（正确处理属性值引号内的 >）。"""
    spans = []
    idx = 0
    while True:
        start = text.find("<v-dialog", idx)
        if start < 0:
            return spans
        i = start + len("<v-dialog")
        quote = None
        while i < len(text):
            ch = text[i]
            if quote:
                if ch == quote:
                    quote = None
            elif ch in ("\"", "'"):
                quote = ch
            elif ch == ">":
                spans.append((start, i + 1))
                break
            i += 1
        else:
            raise ValueError("未闭合的 <v-dialog")
        idx = i + 1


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


class TestThemeVarsComplete(unittest.TestCase):
    """隔离规则 1：Vuetify 主题变量在 scope 上一次定义全，宿主值进不来。"""

    def test_four_rule_blocks_define_full_v_theme_set(self):
        blocks = {
            "浅色": _theme_block(r"\.csx-scope,\s*\.csx-dialog-overlay"),
            "浅色 *": _theme_block(
                r"\.csx-scope\.csx-scope \*,\s*\.csx-dialog-overlay\.csx-dialog-overlay \*"
            ),
            "深色": _theme_block(
                r"\.csx-scope\[data-csx-theme=\"dark\"\],\s*\.csx-dialog-overlay\.csx-mode-dark"
            ),
            "深色 *": _theme_block(
                r"\.csx-scope\[data-csx-theme=\"dark\"\] \*,\s*\.csx-dialog-overlay\.csx-mode-dark \*"
            ),
        }
        for label, body in blocks.items():
            for name in REQUIRED_V_THEME_VARS:
                self.assertIn(
                    f"--v-theme-{name}:",
                    body,
                    f"{label}档应定义 --v-theme-{name}",
                )
            for name in REQUIRED_V_UTILITY_VARS:
                self.assertIn(
                    f"--v-{name}:",
                    body,
                    f"{label}档应定义 --v-{name}",
                )

    def test_dark_values_are_own_not_host(self):
        # 暗色文字写死自己的 rgba 值，surface 写死自己的深色值；
        # 暗色档不得出现无回落的 var(--v-theme-*)（回落也只许是自己的 RGB）。
        dark = _theme_block(
            r"\.csx-scope\[data-csx-theme=\"dark\"\],\s*\.csx-dialog-overlay\.csx-mode-dark"
        )
        self.assertIn("--v-theme-surface: 22, 32, 47", dark, "暗色 surface 应是自己的 22,32,47")
        self.assertIn("--v-theme-on-surface: 241, 245, 249", dark, "暗色文字应写死自己的值")
        self.assertIn("--csx-text-primary: #f1f5f9", dark, "暗色主文字应写死 #f1f5f9")
        self.assertNotIn("var(--v-theme-surface)", dark, "暗色档不得直接取宿主 surface")
        self.assertNotIn("var(--v-theme-on-surface)", dark, "暗色档不得直接取宿主文字色")

    def test_every_consumed_v_theme_var_is_defined_on_scope(self):
        # 源码里消费到的每个 --v-theme-* / --v-border-* / --v-high-*，
        # 都必须在主题四档里有定义（动态 var(--v-theme-on-${...}) 除外，
        # 其候选 on-success/on-warning/on-error/on-info 已在全集里）。
        defined = set()
        for pattern in (
            r"\.csx-scope,\s*\.csx-dialog-overlay",
            r"\.csx-scope\.csx-scope \*,\s*\.csx-dialog-overlay\.csx-dialog-overlay \*",
            r"\.csx-scope\[data-csx-theme=\"dark\"\],\s*\.csx-dialog-overlay\.csx-mode-dark",
            r"\.csx-scope\[data-csx-theme=\"dark\"\] \*,\s*\.csx-dialog-overlay\.csx-mode-dark \*",
        ):
            body = _theme_block(pattern)
            defined.update(re.findall(r"--(v-theme-[a-z-]+|v-border-[a-z-]+|v-high-[a-z-]+):", body))
        consumed = set()
        for dirpath, _dirnames, filenames in os.walk(SRC):
            if "node_modules" in dirpath:
                continue
            for filename in filenames:
                if not filename.endswith((".vue", ".js", ".css")):
                    continue
                text = _read(os.path.join(dirpath, filename))
                for prefix in ("v-theme-", "v-border-", "v-high-"):
                    for token in re.findall(r"var\(--" + prefix + r"([^)]*)\)", text):
                        if "$" in token:
                            # 动态 var(--v-theme-on-${...})：候选 on-success /
                            # on-warning / on-error / on-info 已在全集里断言。
                            continue
                        name = re.match(r"[a-z]+(?:-[a-z]+)*", token)
                        if name:
                            consumed.add(prefix + name.group(0))
        missing = sorted(consumed - defined)
        self.assertEqual(missing, [], f"源码消费但主题未定义的宿主变量：{missing}")

    def test_theme_still_has_no_global_selectors(self):
        # §8.3 门禁：新增变量不得带回 html/body/:root/.v- 选择器。
        css = _strip_css_comments(_read(THEME_CSS))
        self.assertNotRegex(css, r"(?<![\w-])html\s*\[", "主题不得含 html[ 选择器")
        self.assertNotRegex(css, r"(?<![\w-])body\b", "主题不得含 body 选择器")
        self.assertNotRegex(css, r":root\b", "主题不得含 :root 选择器")
        self.assertNotRegex(css, r"\.v-[a-z]", "主题不得含 .v- 选择器")
        self.assertNotRegex(css, r"\.mdi-", "主题不得含 .mdi- 选择器")


class TestDialogOverlayScope(unittest.TestCase):
    """隔离规则 2：teleport 到 scope 外的弹层用 .csx-dialog-overlay 兜住。"""

    def test_host_theme_composable_exposes_dialog_content_class(self):
        composable = _src("composables/useCsxHostTheme.js")
        self.assertIn("dialogContentClass", composable)
        self.assertIn("csx-dialog-overlay", composable)
        self.assertIn("csx-mode-dark", composable)
        self.assertIn("csx-mode-light", composable)
        self.assertIn("csx-mode-transparent", composable)
        self.assertIn("data-csx-theme", composable, "宿主主题同步仍应写 data-csx-theme")
        self.assertIn("data-csx-transparent", composable, "透明主题同步仍应写 data-csx-transparent")

    def test_every_dialog_has_overlay_content_class(self):
        # 3.9.10：6 个弹层已换原型 SHEET（Teleport + .overlay/.sheet，
        # 不再是 v-dialog），只剩 4 个文件仍用 v-dialog。3.9.13：两壳的
        # v-dialog 配置壳已删（改页切换），只剩 2 个文件仍用 v-dialog。
        # 两边各按自家形态断言隔离：v-dialog 仍挂 dialogContentClass；SHEET 弹层
        # 用自带 csx-scope + data-csx-theme 的 .overlay 壳兜住。
        total = 0
        for relpath, import_path in DIALOG_FILES.items():
            source = _src(relpath)
            spans = _dialog_tag_spans(source)
            self.assertGreater(len(spans), 0, f"{relpath} 应含 v-dialog")
            for start, end in spans:
                total += 1
                tag = source[start:end]
                self.assertIn(
                    "dialogContentClass",
                    tag,
                    f"{relpath} 的 v-dialog 应挂 :content-class=\"dialogContentClass\"",
                )
                self.assertNotRegex(tag, r'(?<![\w:-])content-class="', f"{relpath} 不得用静态 content-class")
            self.assertIn(
                f'import {{ useCsxHostTheme }} from "{import_path}"',
                source,
                f"{relpath} 应 import useCsxHostTheme",
            )
            self.assertIn(
                "const { dialogContentClass } = useCsxHostTheme",
                source,
                f"{relpath} 应解构 dialogContentClass",
            )
        self.assertEqual(total, 2, "v-dialog 总数应是 2 个（3.9.10 另 6 个已换原型 SHEET，3.9.13 两壳的配置壳已删）")
        for relpath, (import_path, sheet_class) in SHEET_DIALOG_FILES_3910.items():
            source = _src(relpath)
            self.assertNotIn("<v-dialog", source, f"{relpath} 已换原型 SHEET，不应再有 v-dialog")
            self.assertIn('Teleport to="body"', source, f"{relpath} 弹层应 Teleport 到 body")
            self.assertIn("overlay csx-scope", source, f"{relpath} 弹层应有自带 csx-scope 的 .overlay 壳")
            self.assertIn(
                f'class="sheet {sheet_class}"',
                source,
                f"{relpath} 弹层应有自己的 .sheet（{sheet_class}）",
            )
            self.assertIn(':data-csx-theme="themeMode"', source, f"{relpath} 弹层应同步宿主主题")
            self.assertIn('role="dialog"', source, f"{relpath} 弹层应有 dialog 角色")
            self.assertIn(
                f'import {{ useCsxHostTheme }} from "{import_path}"',
                source,
                f"{relpath} 应 import useCsxHostTheme",
            )
            self.assertIn(
                "const { themeMode } = useCsxHostTheme",
                source,
                f"{relpath} 应解构 themeMode",
            )

    def test_sheet_dialogs_carry_own_scope(self):
        # 3.9.8：换成原型 SHEET 的弹层不再 teleport 出 scope 靠
        # dialogContentClass 兜底——Teleport 到 body 的 .overlay 根节点
        # 自带 csx-scope + data-csx-theme（themeMode 同步），同款隔离。
        for relpath, import_path in SHEET_DIALOG_FILES.items():
            source = _src(relpath)
            self.assertNotIn("<v-dialog", source, f"{relpath} 已换原型 SHEET，不应再有 v-dialog")
            self.assertIn('Teleport to="body"', source, f"{relpath} 弹层应 Teleport 到 body")
            self.assertIn("overlay csx-scope", source, f"{relpath} 弹层根节点应自带 csx-scope")
            self.assertIn(':data-csx-theme="themeMode"', source, f"{relpath} 弹层应同步宿主主题")
            self.assertIn('role="dialog"', source, f"{relpath} 弹层应有 dialog 角色")
            self.assertIn(
                f'import {{ useCsxHostTheme }} from "{import_path}"',
                source,
                f"{relpath} 应 import useCsxHostTheme",
            )
            self.assertIn(
                "const { themeMode } = useCsxHostTheme",
                source,
                f"{relpath} 应解构 themeMode",
            )

    def test_dialog_overlay_dark_rules_exist_in_theme(self):
        theme = _read(THEME_CSS)
        self.assertIn(".csx-dialog-overlay.csx-mode-dark", theme, "主题应有弹层暗色规则")
        self.assertIn(".csx-dialog-overlay.csx-mode-transparent", theme, "主题应有弹层透明规则")
        dark_star = _theme_block(
            r"\.csx-scope\[data-csx-theme=\"dark\"\] \*,\s*\.csx-dialog-overlay\.csx-mode-dark \*"
        )
        self.assertIn("--v-theme-surface:", dark_star, "弹层暗色 * 覆盖应含 surface")


class TestStandaloneScopeRoots(unittest.TestCase):
    """隔离规则 3：独立挂载点根节点自己挂 .csx-scope 并同步宿主主题。"""

    def test_standalone_roots_have_scope_and_sync(self):
        for relpath, scope_snippet in STANDALONE_SCOPE_ROOTS:
            source = _src(relpath)
            self.assertIn(
                scope_snippet,
                source,
                f"{relpath} 应有主题作用域根 {scope_snippet}",
            )
            self.assertIn("useCsxHostTheme", source, f"{relpath} 应同步宿主主题")

    def test_window_and_config_keep_scope(self):
        self.assertIn("csx-scope", _src("components/CsxWindow.vue"))
        self.assertIn("useCsxHostTheme", _src("components/CsxWindow.vue"))
        self.assertIn("csx-scope", _src("components/Config.vue"))
        self.assertIn("useCsxHostTheme", _src("components/Config.vue"))


class TestBentoNoStretchBlank(unittest.TestCase):
    """卡片空白底：原型等高拉伸下系统卡约 40px 空白，线上两卡都空；
    修法是 bento 不再等高拉伸，两卡各按内容高度贴顶，不加填充内容。"""

    def test_bento_does_not_stretch_cards(self):
        theme = _read(THEME_CSS)
        bento = theme.split(".csx-bento {")[1].split("}")[0]
        self.assertIn("align-items: start", bento, "bento 不得等高拉伸（align-items: start）")

    def test_system_card_no_longer_claims_blank_is_kept(self):
        card = _read(os.path.join(SRC, "components/dashboard/SystemStatusCard.vue"))
        self.assertNotIn("按原型保留，不加填充内容", card, "系统卡不得再称空白是原型固有而保留")
        # 3.9.8：修法说明随卡片注释一起退役，修法本身仍在主题的
        # .csx-bento 规则里（bento 取消拉伸）。
        theme = _read(THEME_CSS)
        bento = theme.split(".csx-bento {")[1].split("}")[0]
        self.assertIn("align-items: start", bento, "bento 不得等高拉伸（align-items: start）")


class TestBuiltThemeCss(unittest.TestCase):
    """隔离规则确实进了构建产物：源码里有不等于构建后有（3.8.0 的教训）。"""

    def test_built_css_has_dark_surface_and_v_theme_overrides(self):
        built = _dist_theme_css()
        self.assertIn(".csx-scope[data-csx-theme", built, "构建产物应含暗色 scope 规则")
        self.assertIn("--v-theme-surface:22,32,47", built.replace(" ", ""), "构建产物暗色 surface 应是自己的值")
        self.assertIn(".csx-dialog-overlay.csx-mode-dark", built, "构建产物应含弹层暗色规则")
        self.assertIn(".csx-scope.csx-scope *", built, "构建产物应含 0,2,0 的 * 覆盖规则")
        self.assertIn("align-items:start", built.replace(" ", ""), "构建产物 bento 应取消拉伸")
        self.assertNotRegex(built, r"html\[", "构建产物不得含 html[ 选择器")


class TestVersion383Consistent(unittest.TestCase):
    def test_version_3_8_3_consistent(self):
        # 3.8.6：沿 3.8.5 的先例（旧文件版本断言跟当前版本走，名不变），
        # 值与发版说明键改为 3.8.6；断言词改为 3.8.6 说明里实际有的词。
        version_py = _read(VERSION_PY)
        self.assertIn(f'VERSION = "{_CSX_VERSION}"', version_py)
        with open(os.path.join(REPO_ROOT, "package.v3.json"), encoding="utf-8") as handle:
            package = json.load(handle)
        entry = package["CloudSubscribeX"]
        self.assertEqual(entry["version"], _CSX_VERSION)
        notes = entry["history"]["v3.8.6"]
        self.assertNotRegex(notes, r"['`$]", "发版说明不得含英文单引号、反引号、$")
        self.assertIn("复刻原型", notes)
        self.assertIn("测试全部渠道", notes)


if __name__ == "__main__":
    unittest.main()
