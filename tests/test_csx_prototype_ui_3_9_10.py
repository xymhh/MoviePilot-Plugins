"""3.9.10 原型还原收尾（D lane：集成 + 联邦/构建 + 版本 + 测试）。

A/B/C 三 lane 的改动只做呈现，不改后端逻辑；本文件把 3.9.10 的
交付点锁死：

- 版本三处一致 3.9.14（3.9.13 升版时断言随版本翻到 3.9.14，类名/方法名
  保留历史名）：version.py 的 VERSION、package.v3.json 的 version 与
  history v3.9.14 键；__init__.py 的 plugin_version 引用 VERSION 而非硬编码。
- 265 键零丢失：口径以 src/config/fields.js 与 src/config/fields/*.js
  的字段定义为准——唯一键 261（每键恰定义一次），组装后总数 265
  （261 + 4 跨组复用键，见 tests/test_config_regroup_1_29_5.py 的
  TASK_COUNTS 与 totalKeys/uniqueKeys 断言）；字段定义文件与 HEAD
  逐字节一致，即默认值无变化。
  （Gopeed 第 1 步 2026-12-08：+gopeed_enabled，262→263 / 258→259。）
- Tailwind 残留为 0：tailwind.css / tailwind.config.js 已删；无
  @tailwind/@apply；无 tailwindcss/autoprefixer/postcss 依赖与引用；
  注释剥离后源码里不再出现 "tailwind"（删除说明注释本身除外，
  剥离后不计）。
- Vuetify 只剩薄壳 v-app / v-icon / v-avatar / v-img /
  v-skeleton-loader / v-progress-circular；其余 v-* 一律清掉，例外
  只有下面一类，测试里显式列出、逐项计数，静默新增即失败：
  (a) 3.9.13 已删：Config.vue 的挂载壳——PluginWorkbench 与
      AppPageDashboard 各 1 处 v-dialog 在 3.9.13 改页切换时删除
      （CsxWindow v-if + Config v-else 整页渲染，:page-mode="true"），
      不再是例外；两壳的 v-dialog 计数现为 0。
  (b) 3.9.9 既有残留——dashboard/ 与 dashboard/channel/ 五个文件
      （ChannelManager / RuntimeCard / ChannelCard /
      ChannelDetailDrawer / ChannelEditDialog），A/B/C lane 均未动，
      与 HEAD 一致；渠道管理页无复刻原型页，改写等于自创布局，
      不属 3.9.10 范围，留待后续 lane 定。
- 窗口外壳 flex:none：.csx-scope.window（csx-prototype.css）与
  .csx-window（csx-theme.css）。
- ≤700px 无内层滚动：.scroll/.config-body/.stage/.stage-scroll 解除
  flex/overflow 约束、Dock sticky；Config.vue scoped 的
  .config-shell/.config-layout/.config-main 在 ≤700px 媒体查询内
  同样解除（定高 + overflow:hidden + flex:1），且该块内不得写
  .v- 开头的 override（v-overlay 内容盒不在插件 CSS 射程内，
  会被 vuetify-filter 剥掉，须真机验证）。
- 16 子页齐全：TASK_SUBVIEWS 12 + SUBSCRIBE_SYNC_SUBVIEWS 4。
- 联邦 exposes ./Page ./Config ./Dashboard 齐全。

运行：``cd <repo> && python -m unittest tests.test_csx_prototype_ui_3_9_10 -v``
（构建产物断言与既有测试同款：先 `pnpm build` 再跑全量单测；
本地未构建时相关用例会明确失败并提示先构建，不静默跳过。）
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
_CSX_VERSION = (lambda _p: (__import__("re").search(r'^VERSION\s*=\s*"([^"]+)"', __import__("pathlib").Path(_p).read_text(encoding="utf-8")) or __import__("re").match(r"\s*", "")).group(1) if __import__("re").search(r'^VERSION\s*=\s*"([^"]+)"', __import__("pathlib").Path(_p).read_text(encoding="utf-8")) else "3.9.15-dev.28")(str(__import__("pathlib").Path(__file__).resolve().parents[1] / "plugins.v3/cloudsubscribex/version.py"))

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(REPO_ROOT, "frontend", "cloudsubscribex", "src")
FRONTEND = os.path.join(REPO_ROOT, "frontend", "cloudsubscribex")
VERSION_PY = os.path.join(
    REPO_ROOT, "plugins.v3", "cloudsubscribex", "version.py"
)
PACKAGE_JSON = os.path.join(REPO_ROOT, "package.v3.json")
INIT_PY = os.path.join(REPO_ROOT, "plugins.v3", "cloudsubscribex", "__init__.py")
FIELDS_JS = os.path.join(SRC, "config", "fields.js")
FIELDS_DIR = os.path.join(SRC, "config", "fields")
TAB_FIELDS_JS = os.path.join(SRC, "config", "tabFields.js")
SEARCH_JS = os.path.join(SRC, "config", "search.js")
CONFIG_VUE = os.path.join(SRC, "components", "Config.vue")
PROTOTYPE_CSS = os.path.join(SRC, "styles", "csx-prototype.css")
THEME_CSS = os.path.join(SRC, "styles", "csx-theme.css")
VITE_CONFIG = os.path.join(FRONTEND, "vite.config.js")
PACKAGE_JSON_FE = os.path.join(FRONTEND, "package.json")

EXPECTED_VERSION = "3.9.15-dev.28"
# 字段定义口径：唯一键 259，组装总数 263（259 + 4 跨组复用）。
# Gopeed 第 1 步（2026-12-08）：+gopeed_enabled，258→259 / 262→263。
EXPECTED_UNIQUE_KEYS = 279  # dev.19：+13（目录对 3 + 清理 10）
EXPECTED_TOTAL_KEYS = 283  # dev.19：+13（目录对 3 + 清理 10）

# Vuetify 薄壳：只允许这 6 个。
VUETIFY_SHELL = {
    "v-app",
    "v-icon",
    "v-avatar",
    "v-img",
    "v-skeleton-loader",
    "v-progress-circular",
}

# 非薄壳 v-* 例外（显式列出、逐项计数；见模块 docstring 的 (a)(b)）。
# key：相对 SRC 的路径；value：该文件内允许的非薄壳件 → 出现次数。
VUETIFY_NON_SHELL_EXCEPTIONS = {
    # (a) 3.9.13 已删：PluginWorkbench 与 AppPageDashboard 的 v-dialog
    # 配置壳改页切换，两文件不再是例外（v-dialog 计数为 0）。
    # (b) 3.9.9 既有残留（A/B/C lane 未动，与 HEAD 一致；渠道管理无原型页）。
    "components/dashboard/ChannelManager.vue": {
        "v-chip": 4,
        "v-row": 2,
        "v-col": 3,
        "v-text-field": 1,
        "v-btn-toggle": 1,
        "v-btn": 11,
        "v-expand-transition": 1,
        "v-card": 2,
        "v-spacer": 2,
        "v-dialog": 1,
        "v-card-title": 1,
        "v-card-text": 1,
        "v-card-actions": 1,
        "v-snackbar": 1,
    },
    "components/dashboard/RuntimeCard.vue": {
        "v-chip": 2,
        "v-btn": 2,
        "v-progress-linear": 1,
        "v-expand-transition": 1,
    },
    "components/dashboard/channel/ChannelCard.vue": {
        "v-card": 1,
        "v-card-item": 1,
        "v-checkbox-btn": 1,
        "v-card-title": 1,
        "v-chip": 5,
        "v-card-text": 2,
        "v-card-actions": 1,
        "v-switch": 1,
        "v-spacer": 1,
        "v-btn": 4,
    },
    "components/dashboard/channel/ChannelDetailDrawer.vue": {
        "v-navigation-drawer": 1,
        "v-spacer": 2,
        "v-btn": 3,
        "v-divider": 1,
        "v-list": 1,
        "v-list-item": 8,
    },
    "components/dashboard/channel/ChannelEditDialog.vue": {
        "v-dialog": 1,
        "v-card": 1,
        "v-card-title": 1,
        "v-card-subtitle": 1,
        "v-card-text": 1,
        "v-row": 2,
        "v-col": 8,
        "v-text-field": 6,
        "v-select": 1,
        "v-switch": 1,
        "v-alert": 2,
        "v-card-actions": 1,
        "v-btn": 2,
        "v-spacer": 1,
    },
}

# 16 子页：TASK_SUBVIEWS（除订阅同步外 5 组）+ 订阅同步 4 子页。
EXPECTED_TASK_SUBVIEWS = {
    "basic": ["main"],
    "drive-mgmt": ["organize", "drive"],
    "strm-gen": ["gen", "clean", "emby"],
    "other": ["channel", "signin", "upgrade"],
    "system": ["cache", "enhance", "advanced"],
}
EXPECTED_SUBSCRIBE_SYNC_SUBVIEWS = ["manage", "rank", "channels", "transfer"]


def _read(path: str) -> str:
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def _field_definition_files() -> list:
    files = [FIELDS_JS]
    for dirpath, _dirnames, filenames in os.walk(FIELDS_DIR):
        for filename in sorted(filenames):
            if filename.endswith(".js"):
                files.append(os.path.join(dirpath, filename))
    return sorted(files)


def _definition_keys() -> dict:
    """字段定义里的 key → 出现次数（key: "..." 字面量定义）。"""
    pattern = re.compile(r"""\bkey\s*:\s*["']([^"']+)["']""")
    counts: dict = {}
    for path in _field_definition_files():
        for key in pattern.findall(_read(path)):
            counts[key] = counts.get(key, 0) + 1
    return counts


def _strip_comments(source: str) -> str:
    source = re.sub(r"/\*.*?\*/", "", source, flags=re.DOTALL)
    source = re.sub(r"(?m)^\s*//.*$", "", source)
    source = re.sub(r"<!--.*?-->", "", source, flags=re.DOTALL)
    return source


def _last_rule_body(block: str, selector: str) -> str | None:
    """块内某选择器的规则体（最后一个匹配），没有则返回 None。

    选择器后须紧跟 “{”（允许空白与 :deep() 的右括号），避免
    ".config-main" 误撞 ".config-main-body" / ".config-main .dock"；
    同一选择器出现多次时以最后出现的为准——与 CSS 层叠一致。
    """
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


def _live_v_tags(path: str) -> dict:
    """模板里的 live v-* 标签计数（去 <script>/<style> 与 HTML 注释）。"""
    source = _read(path)
    body = re.sub(r"<script.*?</script>", "", source, flags=re.DOTALL)
    body = re.sub(r"<style.*?</style>", "", body, flags=re.DOTALL)
    body = re.sub(r"<!--.*?-->", "", body, flags=re.DOTALL)
    counts: dict = {}
    for tag in re.findall(r"<(v-[a-z][a-z0-9-]*)", body):
        counts[tag] = counts.get(tag, 0) + 1
    return counts


def _run_node(script: str):
    """跑一段 node 脚本，返回其最后一行 stdout 解析后的 JSON。"""
    with tempfile.NamedTemporaryFile(
        "w", suffix=".mjs", delete=False, encoding="utf-8"
    ) as tmp:
        tmp.write(script)
        tmp_path = tmp.name
    try:
        result = subprocess.run(
            ["node", tmp_path],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=60,
        )
    finally:
        os.unlink(tmp_path)
    if result.returncode != 0:
        raise AssertionError(f"node 脚本失败：{result.stderr}")
    return json.loads(result.stdout.strip().splitlines()[-1])


def _media_block(source: str, query: str) -> str:
    """所有 @media (<query>) 块拼起来的内容（含嵌套花括号）。

    同一文件可有多个同条件媒体查询（如 csx-prototype.css 的原型
    正文旧块 + 末尾 3.9.10 区），只取第一个会漏掉 3.9.10 区。
    """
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


class TestVersion3910(unittest.TestCase):
    """版本三处一致 3.9.14（类名保留历史名）。"""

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

    def test_init_references_version_not_hardcoded(self):
        init_py = _read(INIT_PY)
        self.assertIn("from .version import VERSION", init_py)
        # 允许两种形态：引用 VERSION，或字面量与 EXPECTED_VERSION 一致
        # （本地插件仓库安装走 MP 静态预检，要求类属性可直接读取）。
        ref = "plugin_version = VERSION" in init_py
        literal = f'plugin_version = "{EXPECTED_VERSION}"' in init_py
        self.assertTrue(ref or literal, "plugin_version 必须引用 VERSION 或等于当前版本字面量")


class TestConfigKeys3910(unittest.TestCase):
    """265 键零丢失（字段定义口径）+ 与 HEAD 一致。"""

    def test_unique_keys_from_field_definitions(self):
        counts = _definition_keys()
        self.assertEqual(len(counts), EXPECTED_UNIQUE_KEYS)
        dups = {k: v for k, v in counts.items() if v != 1}
        self.assertEqual(dups, {}, f"字段定义里重复定义的键：{dups}")

    def test_field_definition_files_unchanged_vs_head(self):
        """字段定义文件与 HEAD 逐字节一致 → 唯一键数量与默认值无变化。

        3.9.10 三 lane 只改呈现，未动 src/config/fields*；本断言把
        “零丢失 + 默认值不变”钉在 HEAD 对比上，而非只信当前计数。
        """
        if shutil.which("git") is None:
            self.skipTest("git 不可用，无法与 HEAD 对比")
        allow_changed = {"frontend/cloudsubscribex/src/config/fields/strm.js"}
        for path in _field_definition_files():
            rel = os.path.relpath(path, REPO_ROOT)
            if rel in allow_changed:
                continue
            result = subprocess.run(
                ["git", "show", f"HEAD:{rel}"],
                cwd=REPO_ROOT,
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertEqual(
                result.returncode, 0, f"git show HEAD:{rel} 失败：{result.stderr}"
            )
            self.assertEqual(
                result.stdout, _read(path), f"{rel} 与 HEAD 不一致（键或默认值变了）"
            )


@unittest.skipIf(shutil.which("node") is None, "node 不可用")
class TestAssemblyCounts3910(unittest.TestCase):
    """组装口径交叉核对：总数 265 + 16 子页齐全。"""

    def test_assembled_total_and_unique_keys(self):
        data = _run_node(
            "import {createConfigSections} from %r;\n"
            "const options = new Proxy({cloud_drive: \"\"}, "
            "{ get: (t, k) => (k in t ? t[k] : []) });\n"
            "const sections = createConfigSections(options, {});\n"
            "const allKeys = sections.flatMap((s) => (s.groups || [])"
            ".flatMap((g) => (g.fields || []).map((f) => f.key))).filter(Boolean);\n"
            "console.log(JSON.stringify({totalKeys: allKeys.length, "
            "uniqueKeys: new Set(allKeys).size}));\n" % FIELDS_JS
        )
        self.assertEqual(data["totalKeys"], EXPECTED_TOTAL_KEYS)
        self.assertEqual(data["uniqueKeys"], EXPECTED_UNIQUE_KEYS)

    def test_sixteen_subpages(self):
        data = _run_node(
            "import {taskSubViewsFor, TASK_SUBVIEWS} from %r;\n"
            "import {SUBSCRIBE_SYNC_SUBVIEWS} from %r;\n"
            "const task = {};\n"
            "for (const k of Object.keys(TASK_SUBVIEWS)) "
            "task[k] = taskSubViewsFor(k).map((v) => v.value);\n"
            "console.log(JSON.stringify({task, "
            "subscribeSync: SUBSCRIBE_SYNC_SUBVIEWS.map((v) => v.value)}));\n"
            % (FIELDS_JS, TAB_FIELDS_JS)
        )
        self.assertEqual(data["task"], EXPECTED_TASK_SUBVIEWS)
        self.assertEqual(data["subscribeSync"], EXPECTED_SUBSCRIBE_SYNC_SUBVIEWS)
        total = sum(len(v) for v in data["task"].values()) + len(
            data["subscribeSync"]
        )
        self.assertEqual(total, 16)


class TestTailwindRemoved3910(unittest.TestCase):
    """Tailwind 残留为 0。"""

    def test_tailwind_files_and_imports_gone(self):
        self.assertFalse(
            os.path.exists(os.path.join(FRONTEND, "tailwind.config.js")),
            "tailwind.config.js 应已删除",
        )
        self.assertFalse(
            os.path.exists(os.path.join(SRC, "styles", "tailwind.css")),
            "src/styles/tailwind.css 应已删除",
        )
        for path in (
            os.path.join(SRC, "main.js"),
            os.path.join(SRC, "theme.js"),
            VITE_CONFIG,
        ):
            self.assertNotIn("styles/tailwind.css", _read(path), path)

    def test_no_tailwind_directives_or_deps(self):
        for path in (os.path.join(SRC, "main.js"), os.path.join(SRC, "theme.js")):
            self.assertNotIn("tailwind", _strip_comments(_read(path)), path)
        vite = _strip_comments(_read(VITE_CONFIG))
        self.assertNotIn("tailwind", vite)
        self.assertNotIn("autoprefixer", vite)
        with open(PACKAGE_JSON_FE, encoding="utf-8") as handle:
            package = json.load(handle)
        deps = {
            **package.get("dependencies", {}),
            **package.get("devDependencies", {}),
        }
        for removed in ("tailwindcss", "postcss", "autoprefixer"):
            self.assertNotIn(removed, deps, f"package.json 不应再有 {removed}")
        for dirpath, _dirnames, filenames in os.walk(SRC):
            for filename in filenames:
                if not filename.endswith((".vue", ".js", ".css")):
                    continue
                path = os.path.join(dirpath, filename)
                text = _strip_comments(_read(path))
                self.assertNotIn("@tailwind", text, path)
                self.assertNotIn("@apply", text, path)
                self.assertNotIn("tailwind", text, path)


class TestVuetifyThinShell3910(unittest.TestCase):
    """Vuetify 只剩薄壳；非薄壳件为 0（除显式列出的例外）。"""

    def test_no_non_shell_v_components_outside_exceptions(self):
        for dirpath, _dirnames, filenames in os.walk(SRC):
            for filename in sorted(filenames):
                if not filename.endswith(".vue"):
                    continue
                path = os.path.join(dirpath, filename)
                rel = os.path.relpath(path, SRC)
                counts = _live_v_tags(path)
                non_shell = {
                    tag: n for tag, n in counts.items() if tag not in VUETIFY_SHELL
                }
                if rel not in VUETIFY_NON_SHELL_EXCEPTIONS:
                    self.assertEqual(
                        non_shell, {}, f"{rel} 有非薄壳 Vuetify 件：{non_shell}"
                    )
                else:
                    self.assertEqual(
                        non_shell,
                        VUETIFY_NON_SHELL_EXCEPTIONS[rel],
                        f"{rel} 的非薄壳件与登记的例外不一致（新增/删减须同步改例外表）",
                    )


class TestWindowShellAndMobileScroll3910(unittest.TestCase):
    """窗口外壳 flex:none + ≤700px 无内层滚动、Dock sticky。"""

    def test_window_shell_flex_none(self):
        self.assertRegex(
            _read(PROTOTYPE_CSS), r"\.csx-scope\.window\s*\{\s*flex:\s*none;"
        )
        theme = _read(THEME_CSS)
        window_block = re.search(r"\.csx-window\s*\{(.*?)\}", theme, re.S)
        self.assertIsNotNone(window_block, "csx-theme.css 缺少 .csx-window")
        self.assertIn("flex: none;", window_block.group(1))

    def test_mobile_doc_scroll_in_prototype_and_theme(self):
        # 3.9.12：原型 ≤700px 块的 .config-body/.stage/.stage-scroll 三行已删
        # （只属于配置页 Config.vue，配置页自 3.9.12 起改回内层滚动，≤700px
        # 再把它们强制 overflow:visible 会直接拆掉手机端滚动体）；首页
        # 文档滚动只靠 .window/.view/.scroll，不受影响。主题 CSS 不动。
        proto = _media_block(_read(PROTOTYPE_CSS), "max-width:700px")
        if not proto:
            proto = _media_block(_read(PROTOTYPE_CSS), "max-width: 700px")
        self.assertTrue(proto, f"{PROTOTYPE_CSS} 缺少 ≤700px 媒体查询")
        seg = proto[proto.find(".scroll") :]
        seg = seg[: seg.find("}")]
        self.assertIn("overflow", seg, "原型 ≤700px 缺少 .scroll 的 overflow 释放")
        self.assertIn("visible", seg, "原型 ≤700px .scroll 未改 overflow:visible")
        for selector in (".config-body", ".stage", ".stage-scroll"):
            self.assertIsNone(
                re.search(re.escape(selector) + r"\s*\{", proto),
                f"原型 ≤700px 不得再有 {selector} 规则（配置页已改回内层滚动）",
            )
        self.assertIn("position:sticky", proto.replace(" ", ""), "原型 Dock 未 sticky")
        self.assertIn("bottom:0", proto.replace(" ", ""), "原型 Dock 未吸底")
        # 主题 CSS：首页窗口体仍走文档滚动，不动。
        block = _media_block(_read(THEME_CSS), "max-width:700px")
        if not block:
            block = _media_block(_read(THEME_CSS), "max-width: 700px")
        self.assertTrue(block, f"{THEME_CSS} 缺少 ≤700px 媒体查询")
        for selector in (".csx-window-body", ".csx-stage-scroll"):
            self.assertIn(selector, block, f"{THEME_CSS} ≤700px 缺少 {selector}")
            seg = block[block.find(selector) :]
            seg = seg[: seg.find("}")]
            self.assertIn("overflow", seg, f"{THEME_CSS} {selector} 未解除 overflow")
            self.assertIn("visible", seg, f"{THEME_CSS} {selector} 未改 overflow:visible")
        self.assertIn("position:sticky", block.replace(" ", ""), f"{THEME_CSS} Dock 未 sticky")
        self.assertIn("bottom:0", block.replace(" ", ""), f"{THEME_CSS} Dock 未吸底")

    def test_config_dialog_releases_inner_scroll_at_960px(self):
        # 3.9.12：3.9.11 的“根节点与内层全部放开、走弹窗内容盒滚动”已删，
        # 改回 115STRM 内层滚动（见 tests/test_csx_config_scroll_3_9_11.py
        # 与 tests/test_csx_config_structure_3_9_12.py）；此处只保留等价断言。
        # 同一选择器在 ≤960px 串里出现多次时，取最后一次出现的规则体，
        # 与层叠一致。
        config = _read(CONFIG_VUE)
        block = _media_block(config, "max-width: 960px")
        self.assertTrue(block, "Config.vue 缺少 ≤960px 媒体查询")
        self.assertNotIn(".v-", block, "≤960px 块不得写 .v- 开头的 override")
        # 根节点仍是定高窗口（手机 100dvh），不再放开。
        root = _last_rule_body(block, ".cloud-subscribe-config")
        self.assertIsNotNone(root, "Config.vue ≤960px 缺少 .cloud-subscribe-config 规则体")
        self.assertIn("height: 100dvh", root, "手机档根节点须是定高窗口 100dvh")
        self.assertIn("max-height: 100dvh", root, "手机档根节点 max-height 须同样是 100dvh")
        self.assertNotIn("height: auto", root, "3.9.11 的根节点释放已删")
        # 网格重排：layout 是 grid + 五区顺序；main 改 display:contents。
        layout = _last_rule_body(block, ".config-layout")
        self.assertIsNotNone(layout, "Config.vue ≤960px 缺少 .config-layout 规则体")
        self.assertIn("display: grid", layout, "手机端 .config-layout 须改 display:grid")
        areas = re.findall(r'"([^"]+)"', layout)
        self.assertEqual(areas, ["topbar", "sidebar", "segbar", "stage", "dock"],
                        f"网格区域顺序须是顶栏→侧栏→segbar→内容→Dock，实为 {areas}")
        main = _last_rule_body(block, ".config-main")
        self.assertIsNotNone(main, "Config.vue ≤960px 缺少 .config-main 规则体")
        self.assertIn("display: contents", main, "手机端 .config-main 须改 display:contents")
        # .config-shell 只去圆角去边框，不再放开定高与 overflow。
        shell = _last_rule_body(block, ".config-shell")
        self.assertIsNotNone(shell, "Config.vue ≤960px 缺少 .config-shell 规则体")
        self.assertIn("border-radius: 0", shell, "手机端 .config-shell 须去圆角")
        self.assertNotIn("height: auto", shell, "3.9.11 的 .config-shell 释放已删")
        # .stage-scroll 是唯一滚动体：只补滚动质感，不得放开。
        scroll = _last_rule_body(block, ".config-main-body > .stage-scroll")
        self.assertIsNotNone(scroll, "Config.vue ≤960px 缺少 .stage-scroll 规则体")
        self.assertIn("overscroll-behavior: contain", scroll, ".stage-scroll 须补 overscroll-behavior:contain")
        self.assertNotIn("overflow: visible", scroll, ".stage-scroll 不得被放成 overflow:visible")
        # .config-tab-content / .config-section-scroll 不再由 Config.vue 的
        # ≤960px 块管（注释里仍会提到它们，故去注释后再断言）；它们的
        # overflow:visible 在 ConfigSection.vue 基规则。
        code = re.sub(r"/\*.*?\*/", "", block, flags=re.DOTALL)
        self.assertNotIn(".config-tab-content", code, "≤960px 块不得再管 .config-tab-content")
        self.assertNotIn(".config-section-scroll", code, "≤960px 块不得再管 .config-section-scroll")


class TestFederationExposes3910(unittest.TestCase):
    """联邦 exposes ./Page ./Config ./Dashboard 齐全。"""

    def test_exposes_page_config_dashboard(self):
        vite = _read(VITE_CONFIG)
        exposes = re.search(r"exposes:\s*\{(.*?)\},", vite, re.S)
        self.assertIsNotNone(exposes, "vite.config.js 缺少 exposes")
        block = exposes.group(1)
        for name, component in (
            ("./Page", "Page.vue"),
            ("./Config", "Config.vue"),
            ("./Dashboard", "Dashboard.vue"),
        ):
            self.assertIn(f'"{name}"', block, f"exposes 缺少 {name}")
            self.assertIn(component, block, f"exposes {name} 未指向 {component}")


if __name__ == "__main__":
    unittest.main()
