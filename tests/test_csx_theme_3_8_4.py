"""3.8.4 深色卡片修复测试：嵌套 scope 根必须向主题同步注册。

根因（3.8.3 真机验证：深色宿主下窗口外框与 Dock 变深了，卡片表面
仍是白色、文字仍是深色）：
- 卡片表面由 background: var(--csx-bg-card) 绘制，--csx-bg-card 是
  继承型 CSS 变量；暗色值 #16202f 与暗色文字 #f1f5f9 只声明在
  `.csx-scope[data-csx-theme="dark"]` 上，靠继承往下传。
- DashboardPage.vue:12 的根是 `<div class="csx-bento csx-scope">`——
  一个嵌套在 CsxWindow scope 里的第二层 scope，且没有 ref、没有调
  useCsxHostTheme，于是它永远拿不到 data-csx-theme="dark"，反而在
  自身重声明了浅色 token，把从窗口根继承来的暗色值遮住；它里面的
  所有卡片（账号卡、系统状态卡、功能格、路径拓扑盒）因此继承白色
  表面 + 深色文字。同款隐患另有 3 处：OrganizeWorkbench.vue、
  SearchChannelsPage.vue、DownloadTransferPage.vue。

修法（照既有正确范式：CheckinDashboard / TgMonitor /
AppPageChannels / Config / Dashboard 都是“根 ref +
useCsxHostTheme(ref)”）：4 个文件根 div 各加 ref 并注册进模块级
单例；useCsxHostTheme.js、csx-theme.css、CsxWindow.vue 与后端不动。

测试：
- 静态回归锁：全仓扫一遍，每一个根元素带 csx-scope class 的 .vue
  文件，都必须同时含 useCsxHostTheme(<该根的 ref>) 调用，一个都
  不能漏。
- 行为级：node 下用最小 DOM 桩 + 可控 Vuetify 桩执行真实的
  useCsxHostTheme.js（tests/cs384_theme_harness/run.mjs，与 3.8.3
  harness 同款 stub 做法，可在无 node_modules 的 CI 里跑），模拟
  宿主深色时四个嵌套根都拿到 data-csx-theme="dark"，再按
  csx-theme.css 的规则算一次 token（暗色根下 --csx-bg-card 解析为
  #16202f、--csx-text-primary 为 #f1f5f9；浅色宿主下仍为 #ffffff /
  #0f172a）。
- 其余只做静态断言（读源码文本 + 已构建的 dist，不启动构建、不碰
  线上实例）。dist 断言读已构建产物（plugins.v3/cloudsubscribex/dist）：
  发版流程先 `pnpm build` 再跑全量单测；本地未构建时相关用例会明确
  失败并提示先构建（不静默跳过）。

运行：``cd <repo> && python -m unittest tests.test_csx_theme_3_8_4 -v``
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import unittest
_CSX_VERSION = (lambda _p: (__import__("re").search(r'^VERSION\s*=\s*"([^"]+)"', __import__("pathlib").Path(_p).read_text(encoding="utf-8")) or __import__("re").match(r"\s*", "")).group(1) if __import__("re").search(r'^VERSION\s*=\s*"([^"]+)"', __import__("pathlib").Path(_p).read_text(encoding="utf-8")) else "3.9.15-dev.29")(str(__import__("pathlib").Path(__file__).resolve().parents[1] / "plugins.v3/cloudsubscribex/version.py"))

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(REPO_ROOT, "frontend", "cloudsubscribex", "src")
COMPONENTS = os.path.join(SRC, "components")
DIST = os.path.join(REPO_ROOT, "plugins.v3", "cloudsubscribex", "dist", "assets")

THEME_CSS = os.path.join(SRC, "styles", "csx-theme.css")
HARNESS = os.path.join(REPO_ROOT, "tests", "cs384_theme_harness", "run.mjs")
VERSION_PY = os.path.join(REPO_ROOT, "plugins.v3", "cloudsubscribex", "version.py")

# 3.8.4 修的 4 个文件：相对路径 → 根 ref 名。
FIXED_ROOTS = {
    "components/dashboard/DashboardPage.vue": "dashboardScopeRef",
    "components/organize/OrganizeWorkbench.vue": "organizeScopeRef",
    "components/config/SearchChannelsPage.vue": "searchChannelsScopeRef",
    "components/config/DownloadTransferPage.vue": "downloadTransferScopeRef",
}

# 3.8.4 之前就已正确的 scope 根（回归锁全仓扫到时一并覆盖，数对不上
# 即扫描本身漏了或有人新增未注册的根）。
# 3.9.7 P1-11：缓存清理页 CacheCleanupSection 新增 1 个 csx-scope 根。
# 3.9.8：新增 19 个——Teleport 弹层根 13 个（8 个 dialogs SHEET +
# TgMonitor ×2 + DownloadTransferPage + SearchChannelsPage 的 .overlay，
# 各自绑 :data-csx-theme="themeMode"）与工作台 6 个页签根（.tab-pane，
# 工作台 scope 内的普通子节点，靠继承同步）。总数 13 + 19 = 32。
# 3.9.10（D lane 复核）：32 → 39，增量 7 个全部来自 B lane 的 config/*
# Teleport 根（ConfigAutoSubscribeTestDialog、ConfigResourcePreviewDialog、
# ConfigSourceTestDialog、ConfigUnlockDialog、MultiSelectDialogField 各 1，
# RegionMediaMapField 2——主弹层 + 字幕组规则编辑子弹窗）；逐文件对 HEAD
# 复核过，无其他来源。B lane 6 个弹层由 v-dialog/v-card 改 Teleport +
# .overlay/.sheet 后，各自根须自带 csx-scope 并调 useCsxHostTheme 同步主题。
EXPECTED_SCOPE_ROOT_COUNT = 40  # 3.9.15：CronPicker 新增一个 Teleport 层 csx-scope 根（定时点选弹层）


def _read(path: str) -> str:
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def _src(relpath: str) -> str:
    return _read(os.path.join(SRC, relpath))


def _scope_roots(source: str) -> list:
    """返回文件里所有带 csx-scope class 的标签：(ref 名或 None, class 列表)。"""
    # 注释里的示例标签不算：先剥掉 HTML 注释。
    source = re.sub(r"<!--.*?-->", "", source, flags=re.DOTALL)
    roots = []
    for tag in re.finditer(r"<[A-Za-z][^>]*>", source, flags=re.DOTALL):
        text = tag.group(0)
        class_match = re.search(r'class="([^"]*)"', text)
        if not class_match:
            continue
        if "csx-scope" not in class_match.group(1).split():
            continue
        ref_match = re.search(r'ref="([^"]+)"', text)
        roots.append((ref_match.group(1) if ref_match else None, class_match.group(1).split()))
    return roots


class TestNestedScopeRootsRegistered(unittest.TestCase):
    """回归锁：每个 csx-scope 根都必须调 useCsxHostTheme(<该根 ref>)。"""

    def test_every_scope_root_registers_with_host_theme(self):
        unregistered = []
        total = 0
        for dirpath, _dirnames, filenames in os.walk(SRC):
            for filename in sorted(filenames):
                if not filename.endswith(".vue"):
                    continue
                path = os.path.join(dirpath, filename)
                source = _read(path)
                for ref, classes in _scope_roots(source):
                    total += 1
                    relpath = os.path.relpath(path, REPO_ROOT)
                    if not ref:
                        # 3.9.8：无 ref 的根有两类。Teleport 弹层（.overlay）
                        # 靠本文件调 useCsxHostTheme()（有参无参皆可）并给根绑
                        # :data-csx-theme="themeMode" 同步；工作台页签根
                        #（.tab-pane）是工作台 scope 内的普通子节点，靠继承
                        # 同步，不另注册。
                        if "tab-pane" in classes:
                            continue
                        if (
                            "useCsxHostTheme(" in source
                            and ':data-csx-theme="themeMode"' in source
                        ):
                            continue
                        unregistered.append(
                            f"{relpath}：无 ref 的 csx-scope 根未同步主题"
                        )
                        continue
                    # 3.8.5：入口调用多了可选第二参 props.hostSdk（显式传入
                    # 官方 SDK），正则允许有或无第二参；内层根仍是单参调用。
                    pattern = r"useCsxHostTheme\(\s*" + re.escape(ref) + r"(\s*,[^)]*)?\s*\)"
                    if not re.search(pattern, source):
                        unregistered.append(
                            f"{relpath}：根 ref {ref} 未调 useCsxHostTheme({ref})"
                        )
        self.assertEqual(
            total,
            EXPECTED_SCOPE_ROOT_COUNT,
            f"扫到的 csx-scope 根应是 {EXPECTED_SCOPE_ROOT_COUNT} 个，实际 {total} 个"
            "（新增根请同步更新本数；减少请核查扫描是否漏扫）",
        )
        self.assertEqual(unregistered, [], "以下 csx-scope 根未注册主题同步：\n" + "\n".join(unregistered))

    def test_four_fixed_files_register_their_roots(self):
        for relpath, ref in FIXED_ROOTS.items():
            source = _src(relpath)
            self.assertIn(
                f'ref="{ref}"',
                source,
                f"{relpath} 根元素应挂 ref=\"{ref}\"",
            )
            self.assertRegex(
                source,
                r"useCsxHostTheme\(\s*" + re.escape(ref) + r"\s*\)",
                f"{relpath} 应调 useCsxHostTheme({ref})",
            )
            self.assertIn(
                'import { useCsxHostTheme } from "../../composables/useCsxHostTheme.js"',
                source,
                f"{relpath} 应 import useCsxHostTheme",
            )

    def test_dialog_only_calls_do_not_count_as_root_registration(self):
        # 只拿 dialogContentClass 的 useCsxHostTheme()（无参调用）不能
        # 冒充根注册：回归锁认的是带 ref 的调用，上面的全仓扫描已覆盖；
        # 这里只锁死 DashboardPage 没有无参调用残留（它没有弹层需求，
        # 3.8.4 之前它根本没调过该 composable，见任务说明勘误）。
        self.assertNotIn("useCsxHostTheme()", _src("components/dashboard/DashboardPage.vue"))


class TestBehaviorWithDomStub(unittest.TestCase):
    """行为级：node 下最小 DOM 桩跑真实 composable，四个嵌套根跟随宿主。"""

    def test_nested_roots_follow_dark_host_and_tokens_resolve_dark(self):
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


class TestCardTokens(unittest.TestCase):
    """token 口径：暗色根下卡片表面与文字确为暗色值，浅色根下不变。"""

    def _block(self, css: str, selector: str) -> str:
        match = re.search(re.escape(selector) + r"\s*\{([^}]*)\}", css, flags=re.DOTALL)
        self.assertIsNotNone(match, f"主题 CSS 应有 {selector} 规则块")
        return match.group(1)

    def test_dark_and_light_token_values(self):
        css = _read(THEME_CSS)
        light = self._block(css, ".csx-scope,\n.csx-dialog-overlay")
        dark = self._block(css, '.csx-scope[data-csx-theme="dark"],\n.csx-dialog-overlay.csx-mode-dark')
        self.assertRegex(light, r"--csx-bg-card:\s*#ffffff;")
        self.assertRegex(light, r"--csx-text-primary:\s*#0f172a;")
        self.assertRegex(dark, r"--csx-bg-card:\s*#16202f;")
        self.assertRegex(dark, r"--csx-text-primary:\s*#f1f5f9;")

    def test_cards_paint_from_bg_card_variable(self):
        css = _read(THEME_CSS)
        self.assertIn(
            "background: var(--csx-bg-card)",
            css,
            "卡片表面应由 var(--csx-bg-card) 绘制，否则根因链不成立",
        )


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


class TestVersion384Consistent(unittest.TestCase):
    def test_version_3_8_4_consistent(self):
        # 3.8.6：沿 3.8.5 的先例（旧文件版本断言跟当前版本走，名不变），
        # 值与发版说明键改为 3.8.6；断言词改为 3.8.6 说明里实际有的词。
        # 3.9.7：值翻到 3.9.7；发版说明键仍取 v3.8.6（词“搜索顺序”在内）。
        version_py = _read(VERSION_PY)
        self.assertIn(f'VERSION = "{_CSX_VERSION}"', version_py)
        with open(os.path.join(REPO_ROOT, "package.v3.json"), encoding="utf-8") as handle:
            package = json.load(handle)
        entry = package["CloudSubscribeX"]
        self.assertEqual(entry["version"], _CSX_VERSION)
        notes = entry["history"]["v3.8.6"]
        self.assertNotRegex(notes, r"['`$]", "发版说明不得含英文单引号、反引号、$")
        self.assertIn("搜索顺序", notes)
        self.assertIn("扫码登录", notes)


if __name__ == "__main__":
    unittest.main()
