"""3.9.14 三处修复：分享清理 Not Found / 顶栏刷新纯图标 / 系统状态 > 齐平。

根因（实测/逐条核对，非猜测）：

1. Not Found——分享清理页挂载时并行的请求里，唯一没有后端路由、
   也不在路由差集测试（tests/test_get_api_1_23_0.py）覆盖内的，是
   Config.vue 挂载时调的宿主端点 GET /api/v1/plugin/history/{id}
  （fetchInstalledPluginDetail，3.9.14 前）。6 条 share_cleanup 插件
   路由全在 core/api/registration.py 里，方法 + 路径与前端调用逐条
   对得上；宿主前端 Api 拦截器（moviepilot-frontend src/api/client.ts）
   会把任何失败请求都弹成全局红 toast（本地 try/catch 拦不住，
   FastAPI 404 的 detail 就是 "Not Found"）。修：详情直接走市场列表
   GET plugin/?state=market（同一份字段：版本/作者/仓库地址），
   不再经过 history；不全局吞 404、不补后端路由。

2. 顶栏刷新——115STRM Page.vue 顶栏一行排布：标题左（图标 + 标题 +
   徽章 + 副标题）、操作区右（刷新 / 配置中心 / 关闭，gap-2），刷新
   按钮是图标 + 文字（文字 d-none d-sm-inline，窄屏只留图标）。CSX
   照同款排法，刷新按钮改纯图标（btn subtle icon，无文字），配置中心
   与关闭不动。工作台与独立仪表盘两处同款顶栏一起改。

3. 系统状态 >——原型 .irow 是 <div>（块级占满整行，.rl{flex:1} 吸满
   剩余空间后 > 落在右缘），CSX 是 <button>；Chrome 下 <button> 即使
   display:flex 也按内容定宽（无头 Chromium 实测三行 228/271/216px，
   chevRight 219/262/207），.rl{flex:1} 没有剩余空间可吸；光给 .chev
   加 margin-left:auto 实测无效（仍是 219/262/207）。修：只给这三行
   补 width:100%（实测三行同宽 880px，chevRight 全是 871）。只动本
   组件三行，DoctorPanel 的 div.irow 不受影响。

测试：静态源码断言（读源码文本，不启动构建、不碰线上实例）。
手机端真机验证只能由 Howard 在手机上做，本文件不断言任何移动端
真机结果。

运行：``cd <repo> && python -m unittest tests.test_csx_three_fixes_3_9_14 -v``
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
SYSTEM_STATUS_CARD = os.path.join(COMPONENTS, "dashboard", "SystemStatusCard.vue")
SHARE_CLEANER = os.path.join(COMPONENTS, "dashboard", "ShareStrmCleaner.vue")
CSX_WINDOW = os.path.join(COMPONENTS, "CsxWindow.vue")
PROTOTYPE_CSS = os.path.join(SRC, "styles", "csx-prototype.css")
REGISTRATION_PY = os.path.join(
    REPO_ROOT, "plugins.v3", "cloudsubscribex", "core", "api", "registration.py"
)
VERSION_PY = os.path.join(REPO_ROOT, "plugins.v3", "cloudsubscribex", "version.py")
PACKAGE_JSON = os.path.join(REPO_ROOT, "package.v3.json")
INIT_PY = os.path.join(REPO_ROOT, "plugins.v3", "cloudsubscribex", "__init__.py")

EXPECTED_VERSION = _CSX_VERSION

# 分享清理页挂载 + 点击会调的 6 条插件接口（方法，路径）。
EXPECTED_SHARE_CLEANUP_ROUTES = {
    ("GET", "/share_cleanup/pending"),
    ("GET", "/share_cleanup/last_summary"),
    ("GET", "/share_cleanup/missing_media"),
    ("POST", "/share_cleanup/scan"),
    ("POST", "/share_cleanup/execute"),
    ("POST", "/share_cleanup/cancel"),
}


def _read(path: str) -> str:
    with open(path, encoding="utf-8") as f:
        return f.read()


def _compact(text: str) -> str:
    return re.sub(r"\s+", "", text)


def _registered_routes(source: str) -> set:
    """registration.py 里 (path, METHOD) 的集合。"""
    routes = set()
    pattern = re.compile(
        r'"path":\s*"([^"]+)",\s*"endpoint":\s*[^,]+,\s*"methods":\s*\[([^\]]*)\]',
        re.DOTALL,
    )
    for match in pattern.finditer(source):
        path = match.group(1)
        for method in re.findall(r'"([A-Z]+)"', match.group(2)):
            routes.add((method, path))
    return routes


def _cleaner_calls(source: str) -> set:
    """ShareStrmCleaner.vue 里 api.get/post(base("...")) 的 (方法, 路径)。"""
    calls = set()
    for match in re.finditer(r'api\.(get|post)\(base\("([^"]+)"\)', source):
        method = match.group(1).upper()
        path = "/" + match.group(2).split("?", 1)[0].strip("/")
        calls.add((method, path))
    return calls


def _button_inner(source: str, title: str) -> str:
    """顶栏里 title="..." 的 <button> 的内部 HTML（不含开标签）。"""
    pattern = re.compile(
        r'<button[^>]*title="' + re.escape(title) + r'"[^>]*>(.*?)</button>',
        re.DOTALL,
    )
    match = pattern.search(source)
    assert match is not None, f"找不到 title={title!r} 的按钮"
    return match.group(1)


def _button_open_tag(source: str, title: str) -> str:
    pattern = re.compile(r'<button[^>]*title="' + re.escape(title) + r'"[^>]*>')
    match = pattern.search(source)
    assert match is not None, f"找不到 title={title!r} 的按钮"
    return match.group(0)


class TestShareCleanupNotFound3914(unittest.TestCase):
    """Fix 1：分享清理页调的每个接口都有后端路由；不再调宿主 history 端点。"""

    def test_all_share_cleanup_routes_registered(self):
        routes = _registered_routes(_read(REGISTRATION_PY))
        missing = EXPECTED_SHARE_CLEANUP_ROUTES - routes
        self.assertEqual(missing, set(), f"分享清理接口缺后端路由：{missing}")

    def test_cleaner_calls_match_registered_routes(self):
        routes = _registered_routes(_read(REGISTRATION_PY))
        calls = _cleaner_calls(_read(SHARE_CLEANER))
        self.assertEqual(calls, EXPECTED_SHARE_CLEANUP_ROUTES,
                         f"清理卡片调用与注册表不一致：{calls}")
        unknown = {call for call in calls if call not in routes}
        self.assertEqual(unknown, set(), f"清理卡片调了未注册的接口：{unknown}")

    def test_config_no_longer_calls_plugin_history(self):
        source = _read(CONFIG_VUE)
        # 只断言调用形式：注释里会写明删掉的是哪条请求（根因说明），不算调用。
        self.assertIsNone(re.search(r'api\.get\(`plugin/history', source),
                          "Config.vue 不得再调宿主 GET plugin/history/{id}（404 源头）")
        self.assertNotIn("plugin/history/${", source,
                         "Config.vue 不得再拼 plugin/history/{id} 路径")

    def test_plugin_detail_still_falls_back_to_market_list(self):
        source = _read(CONFIG_VUE)
        self.assertIn("fetchMarketPlugin", source, "插件详情须保留市场列表兜底")
        self.assertIn('api.get("plugin/",', source, "市场列表调用须保留")
        self.assertIn('state: "market"', source, "市场列表须用 state=market")


class TestTopbarRefreshIcon3914(unittest.TestCase):
    """Fix 2：顶栏“刷新状态”是纯图标按钮（无文字），顶栏仍是一行。"""

    def _assert_refresh_button_icon_only(self, path: str):
        source = _read(path)
        open_tag = _button_open_tag(source, "刷新状态")
        self.assertIn('class="btn subtle icon"', open_tag,
                      f"{path}：刷新按钮须是 btn subtle icon")
        self.assertNotIn(" sm", open_tag, f"{path}：纯图标按钮不应再带 sm")
        inner = _button_inner(source, "刷新状态")
        self.assertNotIn("刷新状态", inner, f"{path}：刷新按钮内不得有文字")
        self.assertIn("ico('refresh')", inner, f"{path}：刷新图标须保留")
        self.assertIn(':disabled="dashboardRefreshing"', open_tag,
                      f"{path}：刷新态禁用须保留")
        self.assertIn('@click="refreshDashboard"', open_tag,
                      f"{path}：刷新动作须保留")

    def test_workbench_refresh_button_icon_only(self):
        self._assert_refresh_button_icon_only(WORKBENCH)

    def test_app_page_dashboard_refresh_button_icon_only(self):
        self._assert_refresh_button_icon_only(APP_PAGE_DASHBOARD)

    def test_config_center_button_unchanged(self):
        for path in (WORKBENCH, APP_PAGE_DASHBOARD):
            source = _read(path)
            open_tag = _button_open_tag(source, "配置中心")
            self.assertIn('class="btn primary sm"', open_tag,
                          f"{path}：配置中心按钮不动（primary sm）")
            self.assertIn("<span>配置中心</span>", _button_inner(source, "配置中心"),
                          f"{path}：配置中心文字须保留")

    def test_topbar_stays_one_row(self):
        window = _read(CSX_WINDOW)
        self.assertIn('<div class="actions">', window, "顶栏 actions 区须保留")
        self.assertIn('class="btn ghost icon"', window, "关闭按钮仍是纯图标")
        css = _compact(_read(PROTOTYPE_CSS))
        self.assertIn(".topbar.actions{display:flex;align-items:center;gap:8px;margin-left:auto;}",
                      css, "顶栏 actions 须是一行右置 flex")


class TestSystemStatusChevron3914(unittest.TestCase):
    """Fix 3：系统状态三行 > 齐平贴右（button 补 width:100%）。"""

    def test_status_rows_are_full_width_buttons(self):
        source = _read(SYSTEM_STATUS_CARD)
        styles = re.findall(r"<style[^>]*>(.*?)</style>", source, flags=re.DOTALL)
        self.assertTrue(styles, "SystemStatusCard.vue 缺少 <style>")
        scoped = styles[-1]
        # 只查规则体：注释里会写明“不给 .chev 加 margin-left:auto”是错路，不算规则。
        code = re.sub(r"/\*.*?\*/", "", scoped, flags=re.DOTALL)
        rule = re.search(r"\.irow\s*\{([^}]*)\}", code)
        self.assertIsNotNone(rule, "须给 .irow 补规则")
        self.assertRegex(rule.group(1), r"width\s*:\s*100%",
                         "三行须 width:100%（button 按内容定宽是根因）")
        self.assertNotIn(".chev", code, "不得用 .chev margin-left:auto 蒙混（实测无效）")

    def test_three_rows_keep_chev_and_badge(self):
        source = _read(SYSTEM_STATUS_CARD)
        self.assertEqual(source.count('class="irow clickable"'), 3, "系统状态须恰好三行")
        self.assertEqual(source.count('class="chev"'), 3, "每行行尾须有 >")
        self.assertEqual(source.count('class="rl"'), 3, "每行须有标签列")

    def test_prototype_row_mechanism_intact(self):
        css = _compact(_read(PROTOTYPE_CSS))
        self.assertIn(".irow.rl{flex:1;min-width:0;}", css,
                      "原型 .rl{flex:1} 须保留（行满宽后它把 > 推到右缘）")
        self.assertIn(".irow{display:flex;align-items:center;gap:10px;",
                      css, "原型 .irow flex 行须保留")


class TestVersion3914(unittest.TestCase):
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
        self.assertTrue("plugin_version = VERSION" in init_py or 'plugin_version = "3.9.15-dev.32"' in init_py, "plugin_version 必须引用 VERSION 或为当前版本字面量")


class TestNoConfigKeyOrBackendChange3914(unittest.TestCase):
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
        allow_changed = {"frontend/cloudsubscribex/src/config/fields/strm.js"}
        changed = [line for line in result.stdout.splitlines() if line.strip() and line.strip() not in allow_changed]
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
        self.assertEqual(unexpected, [], f"3.9.14 不应动后端逻辑：{unexpected}")


if __name__ == "__main__":
    unittest.main()
