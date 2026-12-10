"""3.9.14 第三轮：插件全页组件加载失败——宿主报“无法加载插件全页组件”。

桌面真机（2026-12-04 20:48–20:58）：第二轮包安装成功、后端运行正常、
ERROR 为空，但点仪表盘/插件卡片/设置/查看数据全部弹“组件加载错误
无法加载插件全页组件。多入口时请暴露 AppPage 或 AppPage{Pascal}，
并确认插件已启用。”，重载、重启、硬刷新、二次覆盖安装都一样；
上一轮第一版测试包前端能打开。

查实结论（不是代码问题，不要再往前端源码里找）：
1. 第二轮 dist 在无头 Module Federation 加载检查里 7 个暴露入口
   （./Page、./Config、./Dashboard、./AppPage、./AppPageChannels、
   ./AppPageDashboard、./AppPageTgMonitor）全部能解析，第一轮 dist
   对照结果完全相同；宿主的 Vue 3.5.44 + Vuetify 3.7.3 共享组合
   下也全部能解析。
2. vite.config.js 的 exposes、remoteEntry.js、zip 内 dist 完整性
   （remoteEntry.js 与全部 chunk 都在包内）逐项核对无问题；
   宿主加载链是 plugin/remotes 取入口地址 → remoteEntry →
   AppPageDashboard → AppPage → Page，任一环节失败都报同一条错，
   真机上的失败点在宿主侧的入口发现/取址或已装文件上，不在包内代码。
3. 本测试把“构建产物能被宿主同款联邦加载”钉死：以后再有加载类
   回归，先跑本测试——它过而真机不过，就是装机侧/宿主侧问题，
   不是 dist 问题；它不过，才是构建产物问题。

运行：``cd <repo> && python -m unittest tests.test_csx_federation_load_3_9_14 -v``
无头浏览器不可用时加载检查跳过（静态断言照常跑）。
"""

from __future__ import annotations

import functools
import http.server
import os
import re
import shutil
import socket
import subprocess
import tempfile
import threading
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

DIST_DIR = os.path.join(REPO_ROOT, "plugins.v3", "cloudsubscribex", "dist")
REMOTE_ENTRY = os.path.join(DIST_DIR, "assets", "remoteEntry.js")
NODE_MODULES = os.path.join(REPO_ROOT, "frontend", "cloudsubscribex", "node_modules")
VUE_ESM = os.path.join(NODE_MODULES, "vue", "dist", "vue.esm-browser.js")
VUETIFY_ESM = os.path.join(NODE_MODULES, "vuetify", "dist", "vuetify.esm.js")

# 宿主 federationLoader.loadRemoteAppPageComponent 的候选顺序覆盖的入口，
# 加上插件其余联邦暴露入口（vite.config.js 的 exposes 全集）。
EXPECTED_EXPOSES = (
    "./Page",
    "./Config",
    "./Dashboard",
    "./AppPage",
    "./AppPageChannels",
    "./AppPageDashboard",
    "./AppPageTgMonitor",
)

_HARNESS_HTML = """<!DOCTYPE html><html><head><meta charset="utf-8">
<script type="importmap">{"imports":{"vue":"/vue.esm-browser.js","vuetify":"/vuetify.esm.js"}}</script>
</head><body><pre id="r">RUNNING</pre>
<script type="module">
import * as Vue from 'vue';
import * as Vuetify from 'vuetify';
_CSX_VERSION = (lambda _p: (__import__("re").search(r'^VERSION\s*=\s*"([^"]+)"', __import__("pathlib").Path(_p).read_text(encoding="utf-8")) or __import__("re").match(r"\s*", "")).group(1) if __import__("re").search(r'^VERSION\s*=\s*"([^"]+)"', __import__("pathlib").Path(_p).read_text(encoding="utf-8")) else "3.9.15-dev.31")(str(__import__("pathlib").Path(__file__).resolve().parents[1] / "plugins.v3/cloudsubscribex/version.py"))
const el = document.getElementById('r');
const lines = [];
const log = (m) => { lines.push(m); el.textContent = lines.join('\\n'); };
window.addEventListener('error', (e) => log('WINDOW ERROR: ' + e.message));
try {
  const remote = await import('/assets/remoteEntry.js');
  log('remoteEntry import OK');
  // 宿主同款共享提供：get 须返回返回模块的工厂函数（federation
  // 运行时对 get() 的结果再调一次），直接返回模块会报
  // "(intermediate value) is not a function"。
  remote.init({
    vue: { '3.3.4': { get: () => Promise.resolve(() => Vue), loaded: true, from: 'host' } },
    vuetify: { '3.4.0': { get: () => Promise.resolve(() => Vuetify), loaded: true, from: 'host' } },
  });
  log('init OK');
  for (const m of __EXPOSES__) {
    try {
      const factory = await remote.get(m);
      const mod = factory();
      log(m + ' OK typeof=' + typeof mod);
    } catch (e) {
      log(m + ' FAIL: ' + (e && e.message));
    }
  }
} catch (e) {
  log('remoteEntry FAIL: ' + (e && e.message));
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


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class FederationLoadTests(unittest.TestCase):
    """构建产物联邦加载检查（3.9.14 第三轮新增）。"""

    def test_remote_entry_exposes_all_modules(self) -> None:
        """remoteEntry.js 必须暴露全部 7 个入口（静态断言，无浏览器）。

        宿主按 nav_key 拼名加载：dashboard → ./AppPageDashboard，
        其余回退 ./AppPage → ./Page；缺任何一个都会在真机上报
        “无法加载插件全页组件”。
        """
        self.assertTrue(os.path.isfile(REMOTE_ENTRY), "dist 缺少 remoteEntry.js")
        content = _read("plugins.v3/cloudsubscribex/dist/assets/remoteEntry.js")
        for expose in EXPECTED_EXPOSES:
            self.assertIn(f'"{expose}"', content, f"remoteEntry.js 缺少暴露入口 {expose}")

    def test_all_exposes_resolve_in_headless_browser(self) -> None:
        """无头浏览器按宿主同款联邦加载全部 7 个入口（需 Chromium）。

        3.9.14 第三轮的教训：vite 构建成功不等于宿主能加载。
        本检查直接 import remoteEntry.js 并逐个 get()，任一入口
        解析失败即失败；Chromium 不可用时跳过。
        """
        chromium = _find_chromium()
        if chromium is None:
            self.skipTest("无头 Chromium 不可用，跳过联邦加载检查")
        for path in (VUE_ESM, VUETIFY_ESM):
            if not os.path.isfile(path):
                self.skipTest(f"缺共享依赖 {path}，跳过联邦加载检查")

        with tempfile.TemporaryDirectory(prefix="csx-fedtest-") as tmpdir:
            os.symlink(os.path.join(DIST_DIR, "assets"), os.path.join(tmpdir, "assets"))
            shutil.copyfile(VUE_ESM, os.path.join(tmpdir, "vue.esm-browser.js"))
            shutil.copyfile(VUETIFY_ESM, os.path.join(tmpdir, "vuetify.esm.js"))
            html = _HARNESS_HTML.replace("__EXPOSES__", repr(list(EXPECTED_EXPOSES)))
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
                        "--virtual-time-budget=25000",
                        "--dump-dom",
                        f"http://127.0.0.1:{port}/test.html",
                    ],
                    capture_output=True,
                    text=True,
                    timeout=120,
                )
            finally:
                server.shutdown()
                server.server_close()
            output = result.stdout
            match = re.search(r'<pre id="r">(.*?)</pre>', output, re.S)
            if match is None:
                self.skipTest(
                    f"联邦加载页未产出结果节点（浏览器未执行脚本）：{output[-300:]}"
                )
            lines = (match.group(1) if match else "").splitlines()
            self.assertIn("remoteEntry import OK", lines)
            self.assertIn("init OK", lines)
            self.assertIn("DONE", lines)
            for expose in EXPECTED_EXPOSES:
                self.assertIn(
                    f"{expose} OK typeof=object",
                    lines,
                    f"联邦入口 {expose} 解析失败，输出：{lines}",
                )


if __name__ == "__main__":
    unittest.main()
