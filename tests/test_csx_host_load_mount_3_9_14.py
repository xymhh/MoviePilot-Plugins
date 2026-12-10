"""3.9.14 第四轮：宿主同款执行级加载检查——前端加载失败守卫（第二代）。

桌面真机（2026-12-04 20:48–20:58）：第二轮包安装成功、后端运行正常、
ERROR 为空，但点仪表盘/插件卡片/设置/查看数据全部弹“组件加载错误
无法加载插件全页组件。多入口时请暴露 AppPage 或 AppPage{Pascal}，
并确认插件已启用。”，重载、重启、硬刷新、二次覆盖安装都一样；
上一轮第一版测试包前端能打开。

第三轮的检查只做了 OriginJS 手动 init + get() 每个暴露入口——那只能
证明入口 chunk 能解析，不能证明宿主真实加载路径能走通。本测试按宿主
真实路径复现：@module-federation/enhanced 2.9.3 的 loadRemote（宿主
federationRuntime.ts 同款）+ 宿主版 Vue 3.5.44 / Vuetify 3.7.3 共享
+ loadRemoteAppPageComponent 的候选顺序（AppPageDashboard → AppPage
→ Page）+ 真实挂载 AppPageDashboard 并断言仪表盘根节点渲染出来，
同时逐个实际 import 预加载列表的依赖 chunk（执行级，不只是解析）。

查实结论（2026-12-04 第四轮）：两轮 dist 在本检查里全部通过——
第一轮与第二轮包都能 loadRemote + 挂载成功。真机失败的根因不在
插件代码或构建产物，而在宿主侧的缓存键：后端对带版本参数的插件
入口回 ``private, max-age=31536000, immutable``（见 moviepilot-core
``app/api/endpoints/plugin.py`` 的 ``plugin_static_file``），入口 URL
里带的缓存键就是插件版本；第一轮与第二轮测试包同为 3.9.14，浏览器
按同一 URL 命中第一轮 remoteEntry 的一年不可变缓存，入口里引用的
第一轮 chunk 已被第二轮安装删掉，动态 import 404，loadRemote 抛错。
同版本反复覆盖安装必然撞上这一条：下一轮测试包必须换版本号
（或清掉浏览器对该站的缓存）才能在真机上验到新包。

宿主库来源：优先 ``CSX_HOST_RT_DIR`` 环境变量，其次
``~/workspace/.cache-csx-host-rt``（vue 3.5.44 / vuetify 3.7.3 /
@module-federation 2.9.3），都没有时用 ``npm pack`` 现下并缓存；
下不到或无头 Chromium 不可用时跳过（静态断言照常跑）。

运行：``cd <repo> && python -m unittest tests.test_csx_host_load_mount_3_9_14 -v``
"""

from __future__ import annotations

import functools
import http.server
import json
import os
import re
import shutil
import subprocess
import tarfile
import tempfile
import threading
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

DIST_DIR = os.path.join(REPO_ROOT, "plugins.v3", "cloudsubscribex", "dist")
ASSETS_DIR = os.path.join(DIST_DIR, "assets")
REMOTE_ENTRY = os.path.join(ASSETS_DIR, "remoteEntry.js")

HOST_RT_CACHE = os.path.expanduser("~/workspace/.cache-csx-host-rt")
HOST_VUE_VERSION = "3.5.44"
HOST_VUETIFY_VERSION = "3.7.3"
HOST_MF_VERSION = "2.9.3"

_HARNESS_HTML = """<!DOCTYPE html><html><head><meta charset="utf-8">
<script type="importmap">{"imports":{
"vue":"/vue.esm-browser.js",
"vuetify":"/vuetify.esm.js",
"@module-federation/runtime":"/mf/runtime/dist/index.js",
"@module-federation/runtime-core":"/mf/runtime-core/dist/index.js",
"@module-federation/runtime-core/types":"/mf/runtime-core/dist/types.js",
"@module-federation/error-codes":"/mf/error-codes/dist/index.mjs",
"@module-federation/error-codes/browser":"/mf/error-codes/dist/browser.mjs",
"@module-federation/sdk":"/mf/sdk/dist/index.js"
}}</script>
</head><body><div id="app"></div><pre id="r">RUNNING</pre>
<script type="module">
import { init } from '@module-federation/runtime';
import * as Vue from 'vue';
import * as Vuetify from 'vuetify';
_CSX_VERSION = (lambda _p: (__import__("re").search(r'^VERSION\s*=\s*"([^"]+)"', __import__("pathlib").Path(_p).read_text(encoding="utf-8")) or __import__("re").match(r"\s*", "")).group(1) if __import__("re").search(r'^VERSION\s*=\s*"([^"]+)"', __import__("pathlib").Path(_p).read_text(encoding="utf-8")) else "3.9.15-dev.31")(str(__import__("pathlib").Path(__file__).resolve().parents[1] / "plugins.v3/cloudsubscribex/version.py"))
const el = document.getElementById('r');
const lines = [];
const log = (m) => { lines.push(m); el.textContent = lines.join('\\n'); };
const errText = (e) => (e && (e.stack || e.message || String(e))) || String(e);
window.addEventListener('error', (e) => log('WINDOW ERROR: ' + e.message));
window.addEventListener('unhandledrejection', (e) => log('UNHANDLED REJECTION: ' + errText(e.reason)));
window.addEventListener('vite:preloadError', (e) => log('VITE PRELOAD ERROR: ' + errText(e.payload)));
const _cerr = console.error.bind(console);
console.error = (...a) => { log('CONSOLE.ERROR: ' + a.map((x) => (x && x.stack) || String(x)).join(' ')); _cerr(...a); };
try {
  log('vue version=' + Vue.version);
  const host = init({
    name: 'host',
    remotes: [{ name: 'CloudSubscribeX', entry: '/assets/remoteEntry.js', type: 'module' }],
    shared: {
      vue: { version: '3.5.44', scope: 'default', lib: () => Promise.resolve(Vue), shareConfig: { singleton: true, requiredVersion: '^3.5.44' } },
      vuetify: { version: '3.7.3', scope: 'default', lib: () => Promise.resolve(Vuetify), shareConfig: { singleton: true, requiredVersion: '^3.7.3' } },
    },
  });
  log('host init OK');
  let comp = null, usedName = '';
  for (const name of ['AppPageDashboard', 'AppPage', 'Page']) {
    try {
      const mod = await host.loadRemote('CloudSubscribeX/' + name);
      comp = mod && mod.default ? mod.default : mod;
      usedName = name;
      log('loadRemote ' + name + ' OK typeof=' + typeof comp);
      break;
    } catch (e) {
      log('loadRemote ' + name + ' FAIL: ' + errText(e));
    }
  }
  if (!comp) {
    log('ALL LOADREMOTE FAILED');
  } else {
    log('using ' + usedName + ' for mount');
    const api = {
      get: async (p) => { return { success: true, data: {} }; },
      post: async (p, b) => { return { success: true, data: {} }; },
    };
    const vuetify = Vuetify.createVuetify();
    const app = Vue.createApp(comp, { api, hostSdk: null, navKey: 'dashboard', pluginId: 'CloudSubscribeX', sourcePluginId: undefined });
    app.use(vuetify);
    app.config.errorHandler = (err, instance, info) => log('VUE ERRORHANDLER: ' + errText(err) + ' info=' + info);
    const root = document.getElementById('app');
    app.mount(root);
    await new Promise((r) => setTimeout(r, 4000));
    log('MOUNTED text=' + JSON.stringify(root.textContent.slice(0, 200)));
    log('MOUNTED html-len=' + root.innerHTML.length);
    log('MOUNTED has-dashboard-root=' + root.innerHTML.includes('app-page-dashboard-root'));
  }
  for (const d of __DEPS__) {
    const url = '/assets/' + d.slice(2);
    try {
      if (d.endsWith('.css')) { const r = await fetch(url); if (!r.ok) throw new Error('HTTP ' + r.status); log('dep OK ' + d); }
      else { await import(url); log('dep OK ' + d); }
    } catch (e) { log('dep FAIL ' + d + ': ' + errText(e)); }
  }
} catch (e) {
  log('HARNESS FAIL: ' + errText(e));
}
log('DONE');
window.__done = true;
</script></body></html>
"""


def _read(rel_path: str) -> str:
    with open(os.path.join(REPO_ROOT, rel_path), encoding="utf-8") as handle:
        return handle.read()


def _find_chromium() -> str | None:
    candidates = [
        os.path.expanduser(
            "~/.cache/ms-playwright/chromium_headless_shell-1255/"
            "chrome-headless-shell-linux64/chrome-headless-shell"
        ),
        os.path.expanduser(
            "~/.cache/ms-playwright/chromium-1255/chrome-linux/chrome"
        ),
    ]
    for candidate in candidates:
        if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            return candidate
    for name in ("chromium", "chromium-browser", "google-chrome"):
        found = shutil.which(name)
        if found:
            return found
    return None


def _dashboard_chunk() -> str:
    """找出 AppPageDashboard 暴露 chunk（哈希每次构建会变，不写死）。"""
    for name in sorted(os.listdir(ASSETS_DIR)):
        if name.startswith("__federation_expose_AppPageDashboard-") and name.endswith(".js"):
            return os.path.join(ASSETS_DIR, name)
    raise AssertionError("dist 缺少 __federation_expose_AppPageDashboard chunk")


def _dashboard_map_deps() -> list[str]:
    """从 AppPageDashboard chunk 的 __vite__mapDeps 读预加载列表。"""
    with open(_dashboard_chunk(), encoding="utf-8") as handle:
        content = handle.read()
    match = re.search(r"m\.f=\(\(m\.f=\[([^\]]*)\]\)\)", content)
    if not match:
        match = re.search(r"__vite__mapDeps=\(i,m=__vite__mapDeps,d=\(m\.f\|\|\(m\.f=\[([^\]]*)\]\)\)", content)
    if not match:
        raise AssertionError("AppPageDashboard chunk 里找不到 __vite__mapDeps 列表")
    deps = json.loads("[" + match.group(1) + "]")
    if not deps or not all(isinstance(d, str) and d.startswith("./") for d in deps):
        raise AssertionError(f"预加载列表解析异常：{deps!r}")
    return deps


def _libs_complete(candidate: str) -> bool:
    """指定目录是否备齐宿主版运行库。"""
    if not candidate or not os.path.isdir(candidate):
        return False
    vue = os.path.join(candidate, f"vue-{HOST_VUE_VERSION}.esm-browser.js")
    vuetify = os.path.join(candidate, f"vuetify-{HOST_VUETIFY_VERSION}.esm.js")
    mf = os.path.join(candidate, "module-federation", "runtime")
    return os.path.isfile(vue) and os.path.isfile(vuetify) and os.path.isdir(mf)


def _ensure_host_libs() -> str | None:
    """备好宿主版运行库（vue / vuetify / @module-federation），返回目录或 None。

    优先环境变量与持久缓存；都没有时用 npm pack / npm install 现下
    并缓存；下不到或 npm 不可用时返回 None，调用方跳过。
    """
    for candidate in (os.environ.get("CSX_HOST_RT_DIR") or "", HOST_RT_CACHE):
        if _libs_complete(candidate):
            return candidate
    npm = shutil.which("npm")
    if npm is None:
        return None
    try:
        with tempfile.TemporaryDirectory(prefix="csx-host-rt-") as tmpdir:
            subprocess.run(
                [
                    npm,
                    "pack",
                    f"vue@{HOST_VUE_VERSION}",
                    f"vuetify@{HOST_VUETIFY_VERSION}",
                ],
                cwd=tmpdir,
                capture_output=True,
                text=True,
                timeout=180,
                check=True,
            )
            os.makedirs(HOST_RT_CACHE, exist_ok=True)
            for tgz, member, target in (
                (
                    f"vue-{HOST_VUE_VERSION}.tgz",
                    "package/dist/vue.esm-browser.js",
                    f"vue-{HOST_VUE_VERSION}.esm-browser.js",
                ),
                (
                    f"vuetify-{HOST_VUETIFY_VERSION}.tgz",
                    "package/dist/vuetify.esm.js",
                    f"vuetify-{HOST_VUETIFY_VERSION}.esm.js",
                ),
            ):
                with tarfile.open(os.path.join(tmpdir, tgz)) as tar:
                    tar.extract(member, tmpdir, filter="data")
                shutil.copyfile(
                    os.path.join(tmpdir, member),
                    os.path.join(HOST_RT_CACHE, target),
                )
            mf_root = os.path.join(tmpdir, "mfroot")
            subprocess.run(
                [
                    npm,
                    "install",
                    "--prefix",
                    mf_root,
                    "--no-save",
                    "--ignore-scripts",
                    f"@module-federation/enhanced@{HOST_MF_VERSION}",
                ],
                capture_output=True,
                text=True,
                timeout=300,
                check=True,
            )
            src = os.path.join(mf_root, "node_modules", "@module-federation")
            if not os.path.isdir(src):
                return None
            shutil.copytree(
                src,
                os.path.join(HOST_RT_CACHE, "module-federation"),
                dirs_exist_ok=True,
            )
    except Exception:
        return None
    return HOST_RT_CACHE if _libs_complete(HOST_RT_CACHE) else None


class HostLoadMountTests(unittest.TestCase):
    """宿主同款执行级加载检查（3.9.14 第四轮新增）。"""

    def test_dashboard_map_deps_all_exist_in_dist(self) -> None:
        """预加载列表里的每个文件都必须在 dist 里（静态断言，无浏览器）。"""
        for dep in _dashboard_map_deps():
            path = os.path.join(ASSETS_DIR, dep[2:])
            self.assertTrue(os.path.isfile(path), f"dist 缺少预加载文件 {dep}")

    def test_host_loadremote_and_mount_dashboard(self) -> None:
        """enhanced 运行时 loadRemote + 真实挂载仪表盘（需 Chromium 与宿主库）。

        3.9.14 第四轮的教训：入口 get() 能解析不等于宿主能加载、能渲染。
        本检查走宿主的完整路径：init（宿主版共享）→ loadRemote
        AppPageDashboard → 挂载 → 断言仪表盘根节点渲染出来；任一步
        失败即失败。Chromium 或宿主库不可用时跳过。
        """
        chromium = _find_chromium()
        if chromium is None:
            self.skipTest("无头 Chromium 不可用，跳过宿主加载检查")
        try:
            subprocess.run(
                [chromium, "--version"], capture_output=True, timeout=15, check=True
            )
        except Exception as error:  # noqa: BLE001 - 浏览器不可执行就跳过
            self.skipTest(f"Chromium 无法执行（{error}），跳过宿主加载检查")
        host_libs = _ensure_host_libs()
        if host_libs is None:
            self.skipTest("宿主版运行库不可用（无缓存且 npm 下载失败），跳过宿主加载检查")
        deps = _dashboard_map_deps()
        self.assertTrue(os.path.isfile(REMOTE_ENTRY), "dist 缺少 remoteEntry.js")

        with tempfile.TemporaryDirectory(prefix="csx-hostload-") as tmpdir:
            os.symlink(ASSETS_DIR, os.path.join(tmpdir, "assets"))
            shutil.copyfile(
                os.path.join(host_libs, f"vue-{HOST_VUE_VERSION}.esm-browser.js"),
                os.path.join(tmpdir, "vue.esm-browser.js"),
            )
            shutil.copyfile(
                os.path.join(host_libs, f"vuetify-{HOST_VUETIFY_VERSION}.esm.js"),
                os.path.join(tmpdir, "vuetify.esm.js"),
            )
            os.symlink(
                os.path.join(host_libs, "module-federation"),
                os.path.join(tmpdir, "mf"),
            )
            html = _HARNESS_HTML.replace("__DEPS__", json.dumps(deps))
            with open(os.path.join(tmpdir, "test.html"), "w", encoding="utf-8") as handle:
                handle.write(html)

            handler = functools.partial(
                http.server.SimpleHTTPRequestHandler, directory=tmpdir
            )
            server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                port = server.server_address[1]
                result = subprocess.run(
                    [
                        chromium,
                        "--no-sandbox",
                        "--disable-gpu",
                        "--virtual-time-budget=60000",
                        "--dump-dom",
                        f"http://127.0.0.1:{port}/test.html",
                    ],
                    capture_output=True,
                    text=True,
                    timeout=180,
                )
            finally:
                server.shutdown()
                server.server_close()
            output = result.stdout
            if not output.strip():
                self.skipTest(
                    f"Chromium 无 DOM 输出（{result.stderr[-200:] or 'no stderr'}），"
                    "跳过宿主加载检查"
                )
            match = re.search(r'<pre id="r">(.*?)</pre>', output, re.S)
            if match is None:
                self.skipTest(
                    f"宿主加载页未产出结果节点（浏览器未执行脚本）：{output[-300:]}"
                )
            lines = (match.group(1) if match else "").splitlines()
            self.assertIn("host init OK", lines, f"宿主运行时初始化失败，输出：{lines}")
            self.assertIn(
                "loadRemote AppPageDashboard OK typeof=object",
                lines,
                f"宿主 loadRemote AppPageDashboard 失败，输出：{lines}",
            )
            self.assertIn(
                "MOUNTED has-dashboard-root=true",
                lines,
                f"仪表盘挂载失败，输出：{lines}",
            )
            failures = [line for line in lines if "FAIL" in line or "ERRORHANDLER" in line]
            self.assertEqual([], failures, f"加载/挂载过程有失败：{failures}")
            self.assertIn("DONE", lines)


if __name__ == "__main__":
    unittest.main()
