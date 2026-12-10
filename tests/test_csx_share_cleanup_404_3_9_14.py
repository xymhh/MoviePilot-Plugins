"""3.9.14 第二轮：分享清理 Not Found——页模式 Config 没传 plugin-id。

根因（实测，非猜测）：

1. 页模式两处挂载（工作台 PluginWorkbench.vue 与独立仪表盘
   AppPageDashboard.vue 的 <Config :page-mode="true">）都不传
   :plugin-id，Config.vue 的 pluginId prop 默认 ""。
2. Config.vue 模板此前把裸 pluginId 直传给子组件；分享清理卡片
   ShareStrmCleaner 据此拼出 plugin//share_cleanup/pending（双斜杠），
   宿主 FastAPI 回 404 {"detail": "Not Found"}，宿主 Api 拦截器弹全局
   红 toast——桌面真机 3 次稳定复现。
3. 只在分享清理页出现：它是唯一在挂载时就用裸 pluginId 拼请求的子页
   （ShareStrmCleaner.onMounted → loadState 的 3 条 GET）；其余子页
   要么用写死的 plugin/CloudSubscribeX/... 路径，要么已有
   `pluginId || 'CloudSubscribeX'` 兜底；首页工作台自己的 pluginId
   默认就是 "CloudSubscribeX"，所以首页不弹；齿轮链宿主直传
   :plugin-id="props.plugin?.id"，也不弹。
4. 6 条 share_cleanup 后端路由本身没问题：方法 + 路径与前端调用逐条
   对得上（见 test_get_api_1_23_0.py 的差集测试与本文件的挂载级复现），
   挂载后 6 条全是 200——404 的是双斜杠 URL，不是缺路由。

修：Config.vue 集中解析一次
resolvedPluginId = props.pluginId || props.sourcePluginId || "CloudSubscribeX"，
模板 7 处 :plugin-id 全传解析值；两处页模式挂载再显式传 :plugin-id。
仓库源码的 plugin_version = VERSION 定义不动（测试包副本的字面量化
只在打包时做，见打包说明）；版本仍是 3.9.14，不升版。

运行：``cd <repo> && python -m unittest tests.test_csx_share_cleanup_404_3_9_14 -v``
挂载级复现需真实 fastapi + httpx，未安装时跳过（静态断言照常跑）。
"""

from __future__ import annotations

import importlib.util
import os
import re
import subprocess
import sys
import tempfile
import textwrap
import unittest
_CSX_VERSION = (lambda _p: (__import__("re").search(r'^VERSION\s*=\s*"([^"]+)"', __import__("pathlib").Path(_p).read_text(encoding="utf-8")) or __import__("re").match(r"\s*", "")).group(1) if __import__("re").search(r'^VERSION\s*=\s*"([^"]+)"', __import__("pathlib").Path(_p).read_text(encoding="utf-8")) else "3.9.15-dev.29")(str(__import__("pathlib").Path(__file__).resolve().parents[1] / "plugins.v3/cloudsubscribex/version.py"))

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read(rel_path: str) -> str:
    with open(os.path.join(REPO_ROOT, rel_path), encoding="utf-8") as handle:
        return handle.read()


CONFIG_VUE = "frontend/cloudsubscribex/src/components/Config.vue"
WORKBENCH = "frontend/cloudsubscribex/src/components/PluginWorkbench.vue"
APP_PAGE_DASHBOARD = "frontend/cloudsubscribex/src/components/AppPageDashboard.vue"
REGISTRATION_PY = "plugins.v3/cloudsubscribex/core/api/registration.py"

# 分享清理页挂载 + 点击会调的 6 条插件接口（方法，路径）。
EXPECTED_SHARE_CLEANUP_ROUTES = {
    ("GET", "/share_cleanup/pending"),
    ("GET", "/share_cleanup/last_summary"),
    ("GET", "/share_cleanup/missing_media"),
    ("POST", "/share_cleanup/scan"),
    ("POST", "/share_cleanup/execute"),
    ("POST", "/share_cleanup/cancel"),
}

_MOUNT_REPRO = textwrap.dedent(
    '''\
    """挂载级复现：按宿主 FastAPIDynamicRouteRegistry 的逻辑挂真实 get_api() 路由。
    只做本地复现，不改仓库源码。"""
    import os, sys, tempfile
    from fastapi import FastAPI
    from fastapi.routing import APIRoute
    from fastapi.testclient import TestClient
    REPO = os.path.expanduser("~/workspace/moviepilot-plugins")
    os.chdir(REPO)
    sys.path.insert(0, os.path.join(REPO, "tests"))
    import test_organize_strm_api_phase_c as org
    state = org._ensure_loaded()
    plugin_module = state["plugin"]
    registration_module = state["registration"]
    plugin = org._make_bare_plugin(plugin_module, tempfile.mkdtemp())
    class FakeCleaner:
        def pending(self): return None
        def last_summary(self): return None
        def missing_media(self, limit=100): return []
        def scan(self, roots=None): return {"success": True}
        def execute(self, batch_id): return {"success": True}
        def cancel(self, batch_id): return {"success": True}
    plugin._get_share_strm_cleaner = lambda: FakeCleaner()
    cleanup_api = plugin_module.ShareCleanupApi(plugin)
    class _Owner:
        def __getattr__(self, name):
            if name.startswith("api_share_cleanup_"):
                return getattr(cleanup_api, name)
            return lambda *args, **kwargs: {"success": True}
    registration = registration_module.MoviePilotRegistration(_Owner())
    entries = registration.get_api()
    app = FastAPI()
    prefix = "/api/v1/plugin/CloudSubscribeX"
    for src in entries:
        api = dict(src)
        api["dependencies"] = list(src.get("dependencies") or ())
        api_path = f"{prefix}{api.get('path', '')}"
        api["path"] = api_path
        api.pop("allow_anonymous", False)
        api.pop("auth", "apikey")
        api.setdefault("route_class_override", APIRoute)
        app.router.add_api_route(**api, tags=["plugin"])
    client = TestClient(app, raise_server_exceptions=False)
    for method, url, body in [
        ("GET", "/api/v1/plugin/CloudSubscribeX/share_cleanup/pending", None),
        ("GET", "/api/v1/plugin/CloudSubscribeX/share_cleanup/last_summary", None),
        ("GET", "/api/v1/plugin/CloudSubscribeX/share_cleanup/missing_media?limit=100", None),
        ("GET", "/api/v1/plugin//share_cleanup/pending", None),
        ("GET", "/api/v1/plugin//share_cleanup/last_summary", None),
        ("POST", "/api/v1/plugin/CloudSubscribeX/share_cleanup/scan", {}),
        ("POST", "/api/v1/plugin/CloudSubscribeX/share_cleanup/execute", {"batch_id": "b1"}),
        ("POST", "/api/v1/plugin/CloudSubscribeX/share_cleanup/cancel", {"batch_id": "b1"}),
    ]:
        resp = client.request(method, url, json=body)
        print(method, url, "->", resp.status_code)
    '''
)


class ResolvedPluginIdTest(unittest.TestCase):
    """静态断言：空 pluginId 到不了拼 URL 的子组件。"""

    def test_resolved_plugin_id_defined_with_fallback_chain(self):
        source = _read(CONFIG_VUE)
        self.assertRegex(
            source,
            re.compile(
                r"const resolvedPluginId = computed\(\(\) => "
                r"props\.pluginId \|\| props\.sourcePluginId \|\| \"CloudSubscribeX\"\)"
            ),
            "Config.vue 须集中解析 resolvedPluginId（pluginId || sourcePluginId || CloudSubscribeX）",
        )

    def test_no_template_binding_passes_bare_plugin_id(self):
        source = _read(CONFIG_VUE)
        self.assertNotIn(
            ':plugin-id="pluginId"',
            source,
            "模板不得再把裸 pluginId（页模式下是空串）直传给子组件",
        )
        self.assertNotIn(
            ':plugin-id="pluginId ||',
            source,
            "模板不得再用各处手写兜底，应统一传 resolvedPluginId",
        )

    def test_share_cleanup_children_receive_resolved_id(self):
        source = _read(CONFIG_VUE)
        self.assertIn(
            '<ShareCleanupSection',
            source,
        )
        section = re.search(
            r"<ShareCleanupSection[^>]*:plugin-id=\"resolvedPluginId\"",
            source,
            re.DOTALL,
        )
        self.assertIsNotNone(section, "ShareCleanupSection 须收 resolvedPluginId")
        cleaner = re.search(
            r"<ShareStrmCleaner[^>]*:plugin-id=\"resolvedPluginId\"",
            source,
            re.DOTALL,
        )
        self.assertIsNotNone(cleaner, "ShareStrmCleaner 须收 resolvedPluginId")

    def test_all_template_plugin_id_bindings_use_resolved_id(self):
        source = _read(CONFIG_VUE)
        bindings = re.findall(r":plugin-id=\"([^\"]+)\"", source)
        self.assertGreaterEqual(len(bindings), 7, "Config.vue 模板应有 7 处 :plugin-id 绑定")
        for binding in bindings:
            self.assertEqual(
                binding,
                "resolvedPluginId",
                f"模板 :plugin-id 绑定须全是 resolvedPluginId，实为 {binding}",
            )

    def test_fetch_installed_plugin_detail_uses_resolved_id(self):
        source = _read(CONFIG_VUE)
        self.assertIn(
            "const currentPluginId = resolvedPluginId.value;",
            source,
            "fetchInstalledPluginDetail 应复用 resolvedPluginId，不再手写兜底链",
        )

    def test_config_plugin_id_prop_default_still_empty(self):
        # 陷阱仍在：prop 默认仍是 ""，修法是解析而不是改默认（齿轮链宿主
        # 直传 id、页模式挂载传 id、未传时兜底，三条都要成立）。
        source = _read(CONFIG_VUE)
        self.assertIn('pluginId: {type: String, default: ""},', source)

    def test_page_mode_mounts_pass_plugin_id(self):
        for rel_path in (WORKBENCH, APP_PAGE_DASHBOARD):
            source = _read(rel_path)
            match = re.search(
                r"<Config\s[^>]*:plugin-id=\"pluginId\"",
                source,
                re.DOTALL,
            )
            self.assertIsNotNone(
                match,
                f"{rel_path} 的页模式 <Config> 挂载须显式传 :plugin-id",
            )

    def test_share_cleanup_routes_still_registered(self):
        source = _read(REGISTRATION_PY)
        for method, path in EXPECTED_SHARE_CLEANUP_ROUTES:
            self.assertIn(f'"path": "{path}"', source, f"注册表缺 {method} {path}")
            self.assertIn(f'"methods": ["{method}"]', source, f"注册表缺 {method} {path}")


@unittest.skipUnless(
    importlib.util.find_spec("fastapi") is not None
    and importlib.util.find_spec("httpx") is not None,
    "真实 fastapi/httpx 未安装，跳过挂载级复现（静态断言照常跑）",
)
class MountedRoutesTest(unittest.TestCase):
    """挂载级复现：正确 id 全 200，双斜杠 id 全 404（Not Found 的机制）。"""

    def test_correct_id_200_double_slash_404(self):
        with tempfile.TemporaryDirectory() as tmp:
            script = os.path.join(tmp, "mount_repro.py")
            with open(script, "w", encoding="utf-8") as handle:
                handle.write(_MOUNT_REPRO.replace(
                    'REPO = os.path.expanduser("~/workspace/moviepilot-plugins")',
                    f"REPO = {REPO_ROOT!r}",
                ))
            result = subprocess.run(
                [sys.executable, script],
                capture_output=True,
                text=True,
                timeout=300,
            )
        self.assertEqual(
            result.returncode,
            0,
            f"挂载复现脚本失败：{result.stdout}\n{result.stderr}",
        )
        lines = result.stdout
        for url in (
            "/api/v1/plugin/CloudSubscribeX/share_cleanup/pending",
            "/api/v1/plugin/CloudSubscribeX/share_cleanup/last_summary",
            "/api/v1/plugin/CloudSubscribeX/share_cleanup/missing_media?limit=100",
            "/api/v1/plugin/CloudSubscribeX/share_cleanup/scan",
            "/api/v1/plugin/CloudSubscribeX/share_cleanup/execute",
            "/api/v1/plugin/CloudSubscribeX/share_cleanup/cancel",
        ):
            self.assertIn(f"{url} -> 200", lines, f"正确 id 下 {url} 应 200")
        for url in (
            "/api/v1/plugin//share_cleanup/pending",
            "/api/v1/plugin//share_cleanup/last_summary",
        ):
            self.assertIn(f"{url} -> 404", lines, f"空 id（双斜杠）下 {url} 应 404")


if __name__ == "__main__":
    unittest.main()
