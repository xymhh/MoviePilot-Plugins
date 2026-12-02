"""3.7.0 §8.3 联邦 CSS 合规的静态门禁测试。

官方文档 Plugin_Development.md §8.3 要求联邦插件不得打包/发布
Vuetify、MDI 全局基础样式。本文件只做静态断言（读源码文本与已提交的
dist），不启动构建、不碰线上实例。

(a) dist 下不存在 __federation_shared_vuetify/styles-*.css；
(b) src 里除 main.js 的 DEV 守卫动态 import 外，无 vuetify/styles 静态
    import，也无 @mdi 全量样式 import；
(c) vite.config.js 含官方推荐的 PostCSS vuetify-filter；
(d) 跑官方检查脚本 .github/scripts/check_federation_css.py，断言退出 0。

检查脚本本身是全仓库扫描（v2 与 v3 的 dist 都会被发现），所以 (a)
同时覆盖 plugins.v2 与 plugins.v3 的 dist。
"""

from __future__ import annotations

import glob
import os
import re
import subprocess
import sys
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FRONTEND = os.path.join(REPO_ROOT, "frontend", "cloudsubscribex")
SRC = os.path.join(FRONTEND, "src")
VITE_CONFIG = os.path.join(FRONTEND, "vite.config.js")
CHECK_SCRIPT = os.path.join(REPO_ROOT, ".github", "scripts", "check_federation_css.py")

# §8.3 禁止进入远程组件依赖图的全量样式（静态 import / CSS @import）。
BANNED_SPECIFIERS = ("vuetify/styles", "@mdi/font")

STATIC_IMPORT_RE = re.compile(
    r"""^\s*import\s+(?:[^'";]+\s+from\s+)?['"]([^'"]+)['"]""", re.MULTILINE
)
CSS_IMPORT_RE = re.compile(r"""@import\s+['"]([^'"]+)['"]""")
DEV_GUARDED_DYNAMIC_IMPORT_RE = re.compile(
    r"""if\s*\(\s*import\.meta\.env\.DEV\s*\)\s*\{[^}]*"""
    r"""import\(\s*['"]vuetify/styles['"]\s*\)""",
    re.DOTALL,
)
DYNAMIC_IMPORT_RE = re.compile(r"""import\(\s*['"]([^'"]+)['"]\s*\)""")


def _read(path: str) -> str:
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def _iter_source_files():
    for dirpath, _dirnames, filenames in os.walk(SRC):
        for filename in filenames:
            if filename.endswith((".js", ".vue", ".css", ".ts")):
                yield os.path.join(dirpath, filename)


class TestFederationSharedStylesAbsent(unittest.TestCase):
    def test_no_shared_vuetify_styles_in_dist(self):
        """(a) v2/v3 dist 下都不存在共享基础样式产物。"""
        for generation in ("plugins.v2", "plugins.v3"):
            dist = os.path.join(
                REPO_ROOT, generation, "cloudsubscribex", "dist"
            )
            matches = glob.glob(
                os.path.join(
                    dist, "**", "__federation_shared_vuetify", "styles-*.css"
                ),
                recursive=True,
            )
            self.assertEqual(
                matches,
                [],
                f"{generation} dist 仍含 Vuetify 共享基础样式：{matches}",
            )

    def test_remote_entry_still_built(self):
        """门禁的前提：remoteEntry.js 存在，检查脚本才能发现联邦插件。"""
        for generation in ("plugins.v2", "plugins.v3"):
            remote_entry = os.path.join(
                REPO_ROOT,
                generation,
                "cloudsubscribex",
                "dist",
                "assets",
                "remoteEntry.js",
            )
            self.assertTrue(
                os.path.isfile(remote_entry),
                f"{generation} 缺少已构建的 remoteEntry.js：{remote_entry}",
            )


class TestNoStaticGlobalStyleImport(unittest.TestCase):
    def test_no_static_vuetify_or_mdi_style_import(self):
        """(b) src 里无全量样式静态 import；main.js 只有 DEV 守卫动态 import。"""
        for path in _iter_source_files():
            source = _read(path)
            relpath = os.path.relpath(path, REPO_ROOT)
            for match in STATIC_IMPORT_RE.finditer(source):
                specifier = match.group(1)
                self.assertFalse(
                    any(
                        specifier == banned or specifier.startswith(banned + "/")
                        for banned in BANNED_SPECIFIERS
                    ),
                    f"{relpath} 静态导入了全量样式：{specifier}",
                )
            for match in CSS_IMPORT_RE.finditer(source):
                specifier = match.group(1)
                self.assertFalse(
                    any(
                        specifier == banned or specifier.startswith(banned + "/")
                        for banned in BANNED_SPECIFIERS
                    ),
                    f"{relpath} @import 了全量样式：{specifier}",
                )
            dynamic = [
                match.group(1) for match in DYNAMIC_IMPORT_RE.finditer(source)
            ]
            if os.path.basename(path) == "main.js":
                self.assertEqual(
                    [spec for spec in dynamic if spec == "vuetify/styles"],
                    ["vuetify/styles"],
                    "main.js 应恰好有一处 DEV 守卫的 vuetify/styles 动态 import",
                )
                self.assertRegex(
                    source,
                    DEV_GUARDED_DYNAMIC_IMPORT_RE,
                    "main.js 的 vuetify/styles 动态 import 必须包在 "
                    "if (import.meta.env.DEV) 里，生产构建才能 tree-shake 掉",
                )
            else:
                self.assertEqual(
                    [
                        spec
                        for spec in dynamic
                        if any(
                            spec == banned or spec.startswith(banned + "/")
                            for banned in BANNED_SPECIFIERS
                        )
                    ],
                    [],
                    f"{relpath} 动态导入了全量样式：{dynamic}",
                )

    def test_vuetify_styles_shared_is_generate_false(self):
        """shared 的 vuetify/styles 必须 generate: false（§8.3 第 2 条）。"""
        config = _read(VITE_CONFIG)
        match = re.search(
            r"""['"]vuetify/styles['"]\s*:\s*\{([^}]*)\}""", config, re.DOTALL
        )
        self.assertIsNotNone(match, "vite.config.js 缺 shared.vuetify/styles")
        self.assertIn("generate: false", match.group(1))


class TestVuetifyFilterConfigured(unittest.TestCase):
    def test_vite_config_has_vuetify_filter(self):
        """(c) vite.config.js 含官方推荐的 PostCSS vuetify-filter。"""
        config = _read(VITE_CONFIG)
        self.assertIn("vuetify-filter", config)
        self.assertIn("postcssPlugin", config)
        self.assertIn("/node_modules/vuetify/", config)
        self.assertIn("/node_modules/@mdi/", config)
        self.assertIn("css:", config)
        self.assertIn("postcss", config)

    def test_vuetify_filter_anchored_not_substring(self):
        """filter 只删裸全局选择器，不剥 scoped :deep() 覆盖。

        官方推荐 filter 是“选择器含 .v- 就删”，会连 §8.3 第 5 条明确认可的
        scoped :deep() 局部覆盖（如 [data-v-xxx] .v-icon）一并剥掉；
        本仓库有 65 处此类覆盖。改用与门禁脚本 GLOBAL_SELECTOR_PATTERN
        同义的锚定正则（只看选择器开头），裸 .v- 开头的规则照删，
        scoped 覆盖保留。"""
        config = _read(VITE_CONFIG)
        self.assertIn("GLOBAL_SELECTOR_RE", config)
        self.assertNotIn(
            'rule.selector.includes(".v-")',
            config,
            "不得用子串匹配删规则，会误删 scoped :deep() 覆盖",
        )
        self.assertNotIn(
            'rule.selector.includes(".mdi-")',
            config,
            "不得用子串匹配删规则，会误删 scoped :deep() 覆盖",
        )


    def test_vuetify_filter_unwraps_global(self):
        """filter 判定前必须解包 :global(...)。

        PostCSS 跑在 Vue SFC 的 scoped 改写之前，此时选择器还是
        :global(.v-...) 包裹形态；不解包就漏网（实测不解包时 7 条
        裸 .v- 规则残留进 dist，见 test_dist_css_has_no_global_selectors）。
        """
        config = _read(VITE_CONFIG)
        self.assertIn("unwrapGlobal", config)
        self.assertIn(":global(", config)


class TestDistCssHasNoGlobalSelectors(unittest.TestCase):
    # 与 .github/scripts/check_federation_css.py 的
    # GLOBAL_SELECTOR_PATTERN 同义：只看选择器开头。
    GLOBAL_SELECTOR_RE = re.compile(
        r"^(html\b|body\b|:root\b|\*\s*(?:$|[,>+~.#[:])"
        r"|\.v-|\.mdi-|\.rounded(?:\b|-)"
        r"|\.elevation-\d+\b)"
    )

    def test_dist_css_has_no_global_selectors(self):
        """已构建的 v3 dist CSS 里不得有裸全局选择器。

        这是门禁脚本在 remoteEntry.js 引用 CSS 上的检查在 dist 全量
        上的等价断言；scoped [data-v-xxx] 覆盖不在此列（开头是属性
        选择器，不命中本正则）。
        """
        dist = os.path.join(
            REPO_ROOT, "plugins.v3", "cloudsubscribex", "dist", "assets"
        )
        css_files = glob.glob(os.path.join(dist, "*.css"))
        self.assertTrue(css_files, "v3 dist 下没有任何 CSS，构建产物缺失？")
        offenders = []
        for css_file in css_files:
            text = _read(css_file)
            text = re.sub(r"/\*.*?\*/", "", text, flags=re.DOTALL)
            for chunk in text.split("{"):
                selector_group = chunk.rsplit("}", 1)[-1]
                for part in selector_group.split(","):
                    normalized = re.sub(r"\s+", " ", part).strip()
                    if normalized and self.GLOBAL_SELECTOR_RE.match(normalized):
                        offenders.append(f"{os.path.basename(css_file)}: {normalized[:100]}")
        self.assertEqual(offenders, [], f"dist CSS 仍含裸全局选择器：{offenders[:5]}")


class TestCheckFederationCssScript(unittest.TestCase):
    def test_check_script_passes(self):
        """(d) 官方检查脚本从仓库根跑，退出 0 且打印通过。"""
        self.assertTrue(
            os.path.isfile(CHECK_SCRIPT),
            f"缺少检查脚本：{CHECK_SCRIPT}",
        )
        result = subprocess.run(
            [sys.executable, CHECK_SCRIPT],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=120,
        )
        self.assertEqual(
            result.returncode,
            0,
            f"check_federation_css.py 退出 {result.returncode}："
            f"{result.stdout}{result.stderr}",
        )
        self.assertIn("门禁通过", result.stdout)


if __name__ == "__main__":
    unittest.main()
