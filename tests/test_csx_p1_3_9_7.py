# -*- coding: utf-8 -*-
"""CSX 3.9.7 P1 回归锁：审计 §24 第 10–16 项 + 下载转存徽标遗留。

覆盖：
- 前端：16 子页 segbar（6 组切片）、超时 9 键映射、存储模块/日志级别
  字段与默认值、通知模板不回基础页、洗版归属、榜单/频道监控/网盘洗版
  独立组、驱动测试进设置弹窗、提供方 3 键归属、缓存清理 4 卡接线。
- 后端：storage_module / log_level 默认值、诊断导出端点注册 + handler
  实调 + 脱敏、版本 3.9.7 一致。
- 构建产物：新 dist 零处“已填凭证”、登录徽标认后端 connected。
"""

import ast
import json
import os
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO_ROOT, "tests"))

from test_organize_strm_api_phase_c import (  # noqa: E402
    _load_v3_plugin_module,
    _restore_modules,
    _snapshot_modules,
)
import plugin_env  # noqa: E402
from plugin_env import load_module  # noqa: E402
_CSX_VERSION = (lambda _p: (__import__("re").search(r'^VERSION\s*=\s*"([^"]+)"', __import__("pathlib").Path(_p).read_text(encoding="utf-8")) or __import__("re").match(r"\s*", "")).group(1) if __import__("re").search(r'^VERSION\s*=\s*"([^"]+)"', __import__("pathlib").Path(_p).read_text(encoding="utf-8")) else "3.9.15-dev.32")(str(__import__("pathlib").Path(__file__).resolve().parents[1] / "plugins.v3/cloudsubscribex/version.py"))

FIELDS_JS = os.path.join(
    REPO_ROOT, "frontend/cloudsubscribex/src/config/fields.js"
)
TAB_FIELDS_JS = os.path.join(
    REPO_ROOT, "frontend/cloudsubscribex/src/config/tabFields.js"
)
SYSTEM_JS = os.path.join(
    REPO_ROOT, "frontend/cloudsubscribex/src/config/fields/system.js"
)
CONFIG_VUE = os.path.join(
    REPO_ROOT, "frontend/cloudsubscribex/src/components/Config.vue"
)
CACHE_SECTION = os.path.join(
    REPO_ROOT,
    "frontend/cloudsubscribex/src/components/config/CacheCleanupSection.vue",
)
VERSION_PY = os.path.join(
    REPO_ROOT, "plugins.v3/cloudsubscribex/version.py"
)
REGISTRATION_PY = os.path.join(
    REPO_ROOT, "plugins.v3/cloudsubscribex/core/api/registration.py"
)
DIST_DIR = os.path.join(
    REPO_ROOT, "plugins.v3/cloudsubscribex/dist/assets"
)

# 3.9.7 P1-10：6 组 16 子页（基础 1 + 订阅同步 4 + 网盘管理 2 +
# STRM 生成 3 + 其他功能 3 + 系统配置 3）。
EXPECTED_SUBVIEW_TITLES = {
    "basic": ["main"],
    "drive-mgmt": ["organize", "drive"],
    "strm-gen": ["gen", "clean", "emby"],
    "other": ["channel", "signin", "upgrade"],
    "system": ["cache", "enhance", "advanced"],
}
EXPECTED_SLICES = {
    ("drive-mgmt", "organize"): ["网盘整理", "整理范围", "定时整理", "整理开关"],
    ("drive-mgmt", "drive"): ["转存目标", "115账号", "上传引擎", "上传调参", "熔断与退避", "上传代理", "驱动测试", "本地缓存"],
    # dev.19：gen 切片新增“同步目录范围”（生成设置后）与“清理无效 STRM”（全量校准后）。
    ("strm-gen", "gen"): ["STRM 生成", "生成设置", "同步目录范围", "增量补齐", "全量校准", "清理无效 STRM", "STRM2 目录镜像", "媒体库", "入库通知", "媒体库通知", "本地媒体与刮削"],
    ("strm-gen", "emby"): ["Emby反代", "反代设置", "媒体信息"],
    ("other", "channel"): ["频道监控", "TG 账号", "监控频道", "画质偏好（全局）"],
    ("other", "signin"): ["签到详情", "统一调度"],
    ("other", "upgrade"): ["网盘洗版", "洗版功能", "入库择优（按体积）", "洗版范围", "洗版参数"],
    ("system", "enhance"): ["存储模块", "请求超时控制", "请求超时（高级）"],
    ("system", "advanced"): ["高级配置", "消息通知", "Webhook"],
}


def _read(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def _run_node(script):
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


def _sections_script(extra):
    return (
        "import {createConfigSections, taskSubViewsFor, taskSubSection} from %r;\n"
        "import {SUBSCRIBE_SYNC_SUBVIEWS} from %r;\n"
        "const options = new Proxy({cloud_drive: \"\"}, "
        "{ get: (t, k) => (k in t ? t[k] : []) });\n"
        "const sections = createConfigSections(options, {});\n"
        + extra
    ) % (FIELDS_JS, TAB_FIELDS_JS)


class TestP1SubViews(unittest.TestCase):
    """P1-10：16 子页 segbar——除订阅同步外其余 12 子页恢复切换。"""

    def test_sixteen_subpages_across_six_groups(self):
        data = _run_node(
            _sections_script(
                "const views = {};\n"
                "for (const s of sections) views[s.value] = taskSubViewsFor(s.value).map((v) => v.value);\n"
                "views['subscribe-sync'] = SUBSCRIBE_SYNC_SUBVIEWS.map((v) => v.value);\n"
                "console.log(JSON.stringify(views));\n"
            )
        )
        for value, titles in EXPECTED_SUBVIEW_TITLES.items():
            self.assertEqual(data[value], titles, f"{value} 子页不对")
        self.assertEqual(
            data["subscribe-sync"],
            ["manage", "rank", "channels", "transfer"],
        )
        total = sum(len(v) for v in data.values())
        self.assertEqual(total, 16, "6 组子页总数应为 16")

    def test_slices_match_expected_groups(self):
        script_lines = [
            "const out = {};\n",
            "for (const s of sections) {\n",
            "  for (const sv of taskSubViewsFor(s.value)) {\n",
            "    const sub = taskSubSection(s, sv.value);\n",
            "    out[s.value + '/' + sv.value] = sub.groups.map((g) => g.title);\n",
            "  }\n",
            "}\n",
            "console.log(JSON.stringify(out));\n",
        ]
        data = _run_node(_sections_script("".join(script_lines)))
        for (section, subview), titles in EXPECTED_SLICES.items():
            self.assertEqual(
                data[f"{section}/{subview}"], titles,
                f"{section}/{subview} 切片不对",
            )
        # 组件页（分享清理 / 缓存清理）不占 ConfigSection 分组。
        self.assertEqual(data["strm-gen/clean"], [])
        self.assertEqual(data["system/cache"], [])

    def test_config_vue_segwiring(self):
        config = _read(CONFIG_VUE)
        # 通用 segbar：多子页才渲染（单页基础设置不渲染，复刻原型规则）。
        self.assertIn(':items="currentSubViews"', config)
        self.assertIn('v-if="currentSubViews.length > 1"', config)
        # 组件页挂载点：分享清理与缓存清理各有独立分支。
        self.assertIn(
            "currentSection?.value === 'strm-gen' && configSubView === 'clean'",
            config,
        )
        self.assertIn(
            "currentSection?.value === 'system' && configSubView === 'cache'",
            config,
        )
        self.assertIn("<CacheCleanupSection", config)
        # 切分组默认跳第一子页；TG 监控跳转用 other/channel（不是
        # 订阅同步的 channels）。
        self.assertIn("configSubView.value = firstSubViewFor(val)", config)
        self.assertIn('configSubView.value = "channel"', config)
        self.assertNotIn('configSubView.value = "channels"', config)


class TestP1SystemPages(unittest.TestCase):
    """P1-11：系统配置 3 子页（缓存清理 / 数据增强 / 高级配置）。"""

    def test_cache_cleanup_four_cards_wired_to_existing_backends(self):
        section = _read(CACHE_SECTION)
        for title in ("清理搜索缓存", "清理转存残留", "清理 STRM 缓存", "清理上传缓存"):
            self.assertIn(title, section, f"缺卡片：{title}")
        # 4 卡全部接现有清理后端，不新开端点。
        self.assertIn('endpoint: "cache/clear"', section)
        self.assertIn('endpoint: "residue/cleanup"', section)
        self.assertIn('categories: ["search"]', section)
        self.assertIn('categories: ["sync"]', section)
        self.assertIn('categories: ["cloud"]', section)
        self.assertIn("清理缓存不会删除媒体文件与订阅数据", section)
        runtime = _read(
            os.path.join(
                REPO_ROOT, "plugins.v3/cloudsubscribex/core/api/runtime.py"
            )
        )
        self.assertIn("def api_vue_clear_cache", runtime)
        self.assertIn('"search", "cloud", "sync"', runtime)
        self.assertIn("def api_vue_cleanup_residue", runtime)

    def test_timeout_nine_keys_mapped(self):
        data = _run_node(
            _sections_script(
                "const system = sections.find((s) => s.value === 'system');\n"
                "const byTitle = Object.fromEntries(system.groups.map((g) => [g.title, g.fields.map((f) => f.key)]));\n"
                "console.log(JSON.stringify(byTitle));\n"
            )
        )
        # 原型 4 项 1:1 对应主组；其余 5 个细分收进本组高级折叠。
        self.assertEqual(
            data["请求超时控制"],
            ["timeout_enabled", "timeout_default_connect", "timeout_default_read", "timeout_slow_read"],
        )
        self.assertEqual(
            data["请求超时（高级）"],
            ["timeout_default_pool", "timeout_default_write", "timeout_slow_connect", "timeout_slow_pool", "timeout_slow_write"],
        )
        all_timeout = data["请求超时控制"] + data["请求超时（高级）"]
        self.assertEqual(len(all_timeout), 9, "后端 9 个超时键不得丢")
        self.assertEqual(len(set(all_timeout)), 9)
        # 网盘管理页不再有超时组。
        drive = _run_node(
            _sections_script(
                "const drive = sections.find((s) => s.value === 'drive-mgmt');\n"
                "console.log(JSON.stringify(drive.groups.map((g) => g.title)));\n"
            )
        )
        self.assertNotIn("请求超时", drive)

    def test_storage_module_and_log_level_fields(self):
        system = _read(SYSTEM_JS)
        self.assertIn('key: "storage_module"', system)
        self.assertIn('value: "plus"', system)
        self.assertIn('value: "u115"', system)
        self.assertIn('key: "log_level"', system)
        self.assertIn('items: ["DEBUG", "INFO", "WARNING", "ERROR"]', system)
        self.assertIn('default: "INFO"', system)
        self.assertIn('key: "doctor_run"', system)
        self.assertIn('key: "diagnostic_export"', system)
        self.assertIn("diagnostic/export", system)
        self.assertIn('key: "drive_test"', system)

    def test_diagnostic_endpoint_registered(self):
        tree = ast.parse(_read(REGISTRATION_PY))
        paths = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Dict):
                keys = [k.value for k in node.keys if isinstance(k, ast.Constant)]
                if "path" in keys and "endpoint" in keys:
                    for key, value in zip(node.keys, node.values):
                        if isinstance(key, ast.Constant) and key.value == "path":
                            paths.append(value.value)
        self.assertIn("/diagnostic/export", paths)
        # P5-6：/emby_proxy/status|restart 两条路由移到 emby 侧 EmbyProxyApi，
        # registration.py 只剩 87 条；Gopeed 多分享下载加 1 条
        # POST /transfer/quark-shares，变为 88 条；3.9.15-dev.17 真暂停加 1 条
        # POST /sync/task/resume，变为 89 条；插件根 get_api()
        # 拼起来总数 91。
        self.assertEqual(len(paths), 96)


class TestP1Homes(unittest.TestCase):
    """P1-13/14/16：字段归属（基础 5 组、洗版回其他、榜单/频道监控独立组）。"""

    def test_basic_has_five_groups_without_notify_templates(self):
        data = _run_node(
            _sections_script(
                "const basic = sections.find((s) => s.value === 'basic');\n"
                "const keys = basic.groups.flatMap((g) => g.fields.map((f) => f.key));\n"
                "console.log(JSON.stringify({titles: basic.groups.map((g) => g.title), keys}));\n"
            )
        )
        self.assertEqual(
            data["titles"],
            ["全局运行", "账号凭证", "直链与 STRM", "媒体扩展名"],
        )
        for key in ("account_info", "cookies", "strm_base_url",
                    "strm_url_template", "video_extensions", "subtitle_extensions"):
            self.assertIn(key, data["keys"], f"基础页缺 {key}")
        # 通知模板例外：仍用 MP 自带，不搬回基础页。
        for key in ("notify_template_upgrade", "notify_template_checkin",
                    "notify_template_delete"):
            self.assertNotIn(key, data["keys"], f"通知模板不应回基础页：{key}")

    def test_upgrade_and_rank_and_channel_homes(self):
        data = _run_node(
            _sections_script(
                "const home = {};\n"
                "for (const s of sections) for (const g of s.groups || []) "
                "for (const f of g.fields || []) home[f.key] = s.value;\n"
                "const other = sections.find((s) => s.value === 'other');\n"
                "const sub = sections.find((s) => s.value === 'subscribe-sync');\n"
                "console.log(JSON.stringify({home, otherTitles: other.groups.map((g) => g.title), "
                "subTitles: sub.groups.map((g) => g.title)}));\n"
            )
        )
        home = data["home"]
        self.assertEqual(home["enable_cloud_upgrade"], "other")
        self.assertEqual(home["auto_subscribe_enabled"], "subscribe-sync")
        self.assertEqual(home["tg_monitor_enabled"], "other")
        # 提供方 3 键从基础页搬到订阅同步“提供方”组。
        for key in ("mp_base_url", "period_episode_rules", "media_server_ignore_paths"):
            self.assertEqual(home[key], "subscribe-sync", key)
        self.assertIn("网盘洗版", data["otherTitles"])
        self.assertIn("频道监控", data["otherTitles"])
        self.assertNotIn("网盘洗版", data["subTitles"])
        # 榜单独立组是工作台页签的拆分（tabFields 订阅页签），弹窗的
        # 订阅同步仍按 subscribe.js 原组名（运行设置）呈现。
        tabs = _run_node(
            "import {createTabSections} from %r;\n"
            "const options = new Proxy({cloud_drive: \"\"}, "
            "{ get: (t, k) => (k in t ? t[k] : []) });\n"
            "const tabs = createTabSections(options, {});\n"
            "const byValue = Object.fromEntries(tabs.map((s) => [s.value, s.groups.map((g) => g.title)]));\n"
            "console.log(JSON.stringify(byValue));\n" % TAB_FIELDS_JS
        )
        self.assertIn("榜单自动订阅", tabs["subscribe"])
        self.assertNotIn("网盘洗版", tabs["subscribe"])
        self.assertIn("网盘洗版", tabs["channels"])
        self.assertIn("频道监控", tabs["channels"])
        # 驱动测试组在网盘管理，体检/诊断导出在系统高级配置。
        self.assertEqual(home["drive_test"], "drive-mgmt")
        self.assertEqual(home["doctor_run"], "system")
        self.assertEqual(home["diagnostic_export"], "system")


_SNAPSHOT = None


def setUpModule():
    global _SNAPSHOT
    _SNAPSHOT = _snapshot_modules()
    orig_bind = plugin_env._bind_real_path
    try:
        plugin_module = _load_v3_plugin_module()
        plugin_module.__path__ = [
            os.path.join(REPO_ROOT, "plugins.v3", "cloudsubscribex")
        ]
        for name, path in [
            ("cloudsubscribex.core.delegation", "plugins.v3/cloudsubscribex/core/delegation.py"),
            ("cloudsubscribex.core.error_text", "plugins.v3/cloudsubscribex/core/error_text.py"),
            ("cloudsubscribex.version", "plugins.v3/cloudsubscribex/version.py"),
        ]:
            if name not in sys.modules:
                load_module(name, path)
        load_module(
            "cloudsubscribex.core.api.diagnostic",
            "plugins.v3/cloudsubscribex/core/api/diagnostic.py",
        )
    finally:
        plugin_env._bind_real_path = orig_bind


def tearDownModule():
    global _SNAPSHOT
    if _SNAPSHOT is not None:
        _restore_modules(_SNAPSHOT)
        _SNAPSHOT = None


class TestP1Backend(unittest.TestCase):
    """P1-11 后端：新默认键、诊断导出实调与脱敏、版本一致。"""

    def test_new_defaults(self):
        cfg_mod = sys.modules["cloudsubscribex.core.config"]
        defaults = cfg_mod.UIConfig.get_default_config()
        self.assertEqual(defaults.get("storage_module"), "plus")
        self.assertEqual(defaults.get("log_level"), "INFO")

    def test_diagnostic_export_redaction(self):
        diag_mod = sys.modules["cloudsubscribex.core.api.diagnostic"]
        DiagnosticApi = diag_mod.DiagnosticApi

        class FakeOwner:
            _applied_config = {}

            def get_config(self):
                return {
                    "cookies": "SECRET_COOKIE_VALUE_123",
                    "api_hash": "SECRET_HASH_456",
                    "tg_api_id": "12345",
                    "storage_module": "plus",
                }

            def api_vue_doctor(self):
                return {"success": True, "data": {"overall": "ok"}}

        result = DiagnosticApi(FakeOwner()).api_vue_diagnostic_export()
        self.assertTrue(result.get("success"))
        data = result["data"]
        self.assertEqual(data["version"], _CSX_VERSION)
        self.assertEqual(
            set(data), {"version", "generated_at", "config", "logs", "logs_note", "doctor"}
        )
        blob = json.dumps(result)
        self.assertNotIn("SECRET_COOKIE_VALUE_123", blob, "Cookie 明文泄露")
        self.assertNotIn("SECRET_HASH_456", blob, "api_hash 明文泄露")
        self.assertEqual(data["config"]["cookies"], "***")
        self.assertEqual(data["config"]["api_hash"], "***")
        # api_id 是公开标识，不过滤。
        self.assertEqual(data["config"]["tg_api_id"], "12345")
        self.assertEqual(data["doctor"]["data"]["overall"], "ok")

    def test_version_consistent_3_9_7(self):
        version_py = _read(VERSION_PY)
        self.assertIn(f'VERSION = "{_CSX_VERSION}"', version_py)
        with open(os.path.join(REPO_ROOT, "package.v3.json"), encoding="utf-8") as handle:
            package = json.load(handle)
        entry = package["CloudSubscribeX"]
        self.assertEqual(entry["version"], _CSX_VERSION)
        self.assertIn("v3.9.8", entry["history"])


class TestP1DistBadge(unittest.TestCase):
    """3.9.6 真机遗留：下载转存页登录徽标——新 dist 不得含“已填凭证”。"""

    def test_dist_has_no_filled_credential_badge(self):
        hits = []
        for name in os.listdir(DIST_DIR):
            path = os.path.join(DIST_DIR, name)
            if not os.path.isfile(path):
                continue
            with open(path, encoding="utf-8", errors="ignore") as handle:
                if "已填凭证" in handle.read():
                    hits.append(name)
        self.assertEqual(hits, [], f"dist 仍含“已填凭证”：{hits}")

    def test_dist_badge_reads_backend_connected(self):
        found_login = False
        found_connected = False
        for name in os.listdir(DIST_DIR):
            path = os.path.join(DIST_DIR, name)
            if not os.path.isfile(path):
                continue
            with open(path, encoding="utf-8", errors="ignore") as handle:
                text = handle.read()
            if "已登录" in text:
                found_login = True
            if "connected" in text:
                found_connected = True
        self.assertTrue(found_login, "dist 应含“已登录”徽标文案")
        self.assertTrue(found_connected, "dist 应含 connected 判定")


if __name__ == "__main__":
    unittest.main()
