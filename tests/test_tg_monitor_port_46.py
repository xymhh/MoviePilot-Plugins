"""#46 三插件整合：Lite TG 频道监控交互管理面移植到 CSX 的回归测试。

断言四件事：

1. 路由：真实 v3 ``MoviePilotRegistration.get_api()`` 里有 11 条 ``/tg/*``
   路由，且 endpoint 都是 ``TgMonitorApi`` 的实例方法（bound method）；
2. 行为：``TgMonitorApi`` 的 11 个方法按 Lite 原口径调引擎（FakeMonitor
   记录调用），``/tg/scan`` 是全频道扫描、不带 ``channels`` 参数，不与
   ``POST /channels/{id}/scan``（一次扫一个频道）混淆；
3. 减法：``import_from_x`` 不存在（后端无此方法、无此路由，前端无此调用）；
4. 接线与前端：引擎 11 个方法在 ``tg/monitor.py`` 里存在；
   ``TgMonitorApi`` 已进插件 ``_COMPONENT_TYPES`` 与 ``core/api`` 导出；
   三个移植的 Vue 文件在位且不含 Lite 残留。

加载方式：只加载真实的 v3 ``core/delegation.py``、``core/api/tg.py``、
``core/api/registration.py``，其余重依赖（agent 工具、UIConfig、emby
proxy、telemetry、TG 引擎）打桩；假宿主 ``_Owner`` 复现插件委托链，
非 TG 的其它 ``api_*`` 名字由兜底 dummy 顶替（只保证 ``get_api()`` 能
跑完；TG 的 11 个名字必须解析到真实 ``TgMonitorApi``，否则对应断言失败）。

``setUpModule``/``tearDownModule`` 做 sys.modules 快照恢复（沿用
test_organize_strm_api_phase_c 的做法），不污染全量套件。
"""

from __future__ import annotations

import ast
import os
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import plugin_env  # noqa: E402
from plugin_env import (  # noqa: E402
    ensure_package,
    install_app_mocks,
    install_core_delegation,
    load_module,
    register_module,
    register_package,
    resolve_component,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
V3_DIR = REPO_ROOT / "plugins.v3" / "cloudsubscribex"
TG_API_PATH = V3_DIR / "core" / "api" / "tg.py"
REGISTRATION_PATH = V3_DIR / "core" / "api" / "registration.py"
MONITOR_PATH = V3_DIR / "tg" / "monitor.py"
PLUGIN_INIT_PATH = V3_DIR / "__init__.py"
API_INIT_PATH = V3_DIR / "core" / "api" / "__init__.py"
FRONTEND_DIR = REPO_ROOT / "frontend" / "cloudsubscribex" / "src" / "components"

# 11 条移植路由（Lite 12 条里去掉反向的 /tg/import_from_x）。
EXPECTED_TG_ROUTES = (
    ("/tg/status", "GET"),
    ("/tg/items", "GET"),
    ("/tg/scan", "POST"),
    ("/tg/ignore", "POST"),
    ("/tg/delete", "POST"),
    ("/tg/subscribes", "GET"),
    ("/tg/transfer", "POST"),
    ("/tg/retry_failed", "POST"),
    ("/tg/login/start", "POST"),
    ("/tg/login/code", "POST"),
    ("/tg/logout", "POST"),
)

TG_METHOD_NAMES = (
    "api_vue_tg_status",
    "api_vue_tg_items",
    "api_vue_tg_scan",
    "api_vue_tg_ignore",
    "api_vue_tg_delete",
    "api_vue_tg_subscribes",
    "api_vue_tg_transfer",
    "api_vue_tg_retry_failed",
    "api_vue_tg_login_start",
    "api_vue_tg_login_code",
    "api_vue_tg_logout",
)

# TgMonitorApi 调的引擎方法（tg/monitor.py 的 TgChannelMonitor 上必须存在）。
ENGINE_METHODS = (
    "status",
    "list_items",
    "scan",
    "update_items",
    "delete_items",
    "manual_transfer_items",
    "retry_failed_items",
    "login_send_code",
    "login_submit_code",
    "login_submit_password",
    "logout",
)

_SNAPSHOT_NAMESPACES = ("cloudsubscribex", "app", "fastapi", "apscheduler", "pytz")
_STATE = {"snapshot": None, "tg": None, "registration": None, "owner": None}
_MONITOR_HOLDER = {"monitor": None}


class FakeMonitor:
    """记录调用的 TG 引擎替身：只返回 canned 数据，不碰 Telegram。"""

    def __init__(self):
        self.calls = []
        self.items = [
            {"id": "1", "status": "new", "title": "剧 A S01E01"},
            {"id": "2", "status": "failed", "title": "剧 B S01E02"},
        ]

    def status(self):
        self.calls.append(("status", {}))
        return {"enabled": True, "configured": True, "channel_count": 2, "item_count": 2}

    def list_items(self, status=""):
        self.calls.append(("list_items", {"status": status}))
        if status:
            return [item for item in self.items if item["status"] == status]
        return list(self.items)

    def scan(self, trigger="手动", full=False, channels=None):
        self.calls.append(("scan", {"trigger": trigger, "full": full, "channels": channels}))
        return {"ok": True, "added": 2, "errors": []}

    def update_items(self, item_ids, **changes):
        self.calls.append(("update_items", {"item_ids": list(item_ids), "changes": changes}))
        return len(list(item_ids))

    def delete_items(self, item_ids):
        self.calls.append(("delete_items", {"item_ids": list(item_ids)}))
        return len(list(item_ids))

    def manual_transfer_items(self, item_ids, subscribe_id=0):
        item_ids = list(item_ids)
        self.calls.append(("manual_transfer_items", {"item_ids": item_ids, "subscribe_id": subscribe_id}))
        return {"submitted": len(item_ids), "results": [{"id": i, "ok": True} for i in item_ids]}

    def retry_failed_items(self, limit=50):
        self.calls.append(("retry_failed_items", {"limit": limit}))
        return {"submitted": 1, "skipped_no_subscribe": 0, "skipped_queue_full": 0}

    def login_send_code(self, phone):
        self.calls.append(("login_send_code", {"phone": phone}))
        return {"ok": True, "message": "验证码已发送", "delivery": "app"}

    def login_submit_code(self, code):
        self.calls.append(("login_submit_code", {"code": code}))
        return {"ok": True}

    def login_submit_password(self, password):
        self.calls.append(("login_submit_password", {"password": password}))
        return {"ok": True}

    def logout(self):
        self.calls.append(("logout", {}))
        return {"ok": True}


def _dummy_endpoint(*args, **kwargs):
    """非 TG 的其它 api_* 兜底：只让 get_api() 跑完，不代表真实实现。"""
    return {"success": True}


class _Owner:
    """假插件宿主：属性查找走真实的委托链。"""

    def __getattr__(self, name):
        try:
            return resolve_component(
                self, _COMPONENT_TYPES, name, "_plugin_components"
            )
        except AttributeError:
            if name.startswith("api_"):
                return _dummy_endpoint
            raise


_COMPONENT_TYPES = ()


def _snapshot_modules():
    snapshot = {}
    for name, module in list(sys.modules.items()):
        if name.split(".")[0] in _SNAPSHOT_NAMESPACES:
            snapshot[name] = (module, dict(vars(module)))
    return snapshot


def _restore_modules(snapshot):
    for name in [
        n for n in list(sys.modules)
        if n.split(".")[0] in _SNAPSHOT_NAMESPACES and n not in snapshot
    ]:
        del sys.modules[name]
    for name, (module, attrs) in snapshot.items():
        if sys.modules.get(name) is not module:
            sys.modules[name] = module
        vars(module).clear()
        vars(module).update(attrs)


_AGENT_TOOL_NAMES = [
    "CloudSubscribeStatusTool",
    "CloudSubscribeSyncTool",
    "CloudSubscribeCheckinTool",
    "CloudSubscribeCheckinHistoryTool",
    "CloudSubscribeLinksTool",
    "CloudSubscribeResourceSearchTool",
    "CloudSubscribeResourceSelectTool",
    "CloudSubscribeCacheClearTool",
    "CloudSubscribeConfigUpdateTool",
    "CloudSubscribePerformanceTool",
]


def _load_real_v3_tg_modules():
    install_app_mocks(
        "app.core", "app.core.config", "app.core.security",
        "app.db", "app.db.subscribe_oper",
        "app.schemas", "app.schemas.types",
        "app.utils", "app.utils.timer",
        "apscheduler", "apscheduler.triggers", "apscheduler.triggers.cron",
        "apscheduler.triggers.interval", "apscheduler.triggers.date",
        "apscheduler.triggers.combining", "pytz",
        "fastapi",
        "cloudsubscribex", "cloudsubscribex.core",
        "cloudsubscribex.core.api", "cloudsubscribex.tg",
        "cloudsubscribex.emby",
    )
    install_core_delegation()
    ensure_package("fastapi.responses")
    # 置空 v2 绑定（见 test_organize_strm_api_phase_c），再注册 v3 路径。
    plugin_env._bind_real_path = lambda module, parts: None
    for name, rel in (
        ("cloudsubscribex", ""),
        ("cloudsubscribex.core", "core"),
        ("cloudsubscribex.core.api", "core/api"),
        ("cloudsubscribex.tg", "tg"),
        ("cloudsubscribex.emby", "emby"),
    ):
        register_package(name, paths=[str(V3_DIR / rel)] if rel else [str(V3_DIR)])
    # registration.py 的重依赖打桩（只在方法内使用，import 时只需名字存在）。
    register_module(
        "cloudsubscribex.core.agent",
        **{name: type(name, (), {}) for name in _AGENT_TOOL_NAMES},
    )

    class _UIConfig:
        @staticmethod
        def get_default_config():
            return {}

    register_module("cloudsubscribex.core.config", UIConfig=_UIConfig)
    register_module(
        "cloudsubscribex.emby.proxy",
        emby_proxy_status=lambda owner: {"success": True},
        restart_emby_proxy=lambda owner: {"success": True},
    )
    register_module(
        "cloudsubscribex.telemetry",
        get_telemetry_status=lambda **kwargs: {"success": True},
    )
    # P5-8：core/api/tg.py 改读 domain.channel_monitor 端口，不再直引
    # tg.monitor——假监控改注册进端口，不再给 registration.py 打 tg 桩。
    port = load_module(
        "cloudsubscribex.domain.channel_monitor",
        "plugins.v3/cloudsubscribex/domain/channel_monitor.py",
    )
    port.register_channel_monitor_factory(
        lambda owner: _MONITOR_HOLDER["monitor"],
    )
    load_module(
        "cloudsubscribex.core.delegation",
        "plugins.v3/cloudsubscribex/core/delegation.py",
    )
    tg_module = load_module(
        "cloudsubscribex.core.api.tg",
        "plugins.v3/cloudsubscribex/core/api/tg.py",
    )
    registration_module = load_module(
        "cloudsubscribex.core.api.registration",
        "plugins.v3/cloudsubscribex/core/api/registration.py",
    )
    return tg_module, registration_module


def setUpModule():
    _STATE["snapshot"] = _snapshot_modules()
    _orig_bind = plugin_env._bind_real_path
    try:
        tg_module, registration_module = _load_real_v3_tg_modules()
    finally:
        plugin_env._bind_real_path = _orig_bind
    global _COMPONENT_TYPES
    _COMPONENT_TYPES = (
        tg_module.TgMonitorApi,
        registration_module.MoviePilotRegistration,
    )
    _STATE["tg"] = tg_module
    _STATE["registration"] = registration_module
    _STATE["owner"] = _Owner()


def tearDownModule():
    if _STATE["snapshot"] is not None:
        _restore_modules(_STATE["snapshot"])
        _STATE["snapshot"] = None
        _STATE["tg"] = None
        _STATE["registration"] = None
        _STATE["owner"] = None


def _tg_api_entries():
    registration = _STATE["registration"].MoviePilotRegistration(_STATE["owner"])
    return registration.get_api()


def _tg_entries_by_path(entries):
    found = {}
    for entry in entries:
        for method in entry["methods"]:
            found[(entry["path"], method)] = entry["endpoint"]
    return found


class TgRoutesRegisteredTest(unittest.TestCase):
    """11 条 /tg/* 路由已注册，且 endpoint 是 TgMonitorApi 实例方法。"""

    def test_eleven_tg_routes_registered(self):
        by_path = _tg_entries_by_path(_tg_api_entries())
        for key in EXPECTED_TG_ROUTES:
            self.assertIn(key, by_path, f"缺少路由 {key}")
        self.assertNotIn(("/tg/import_from_x", "POST"), by_path)

    def test_tg_endpoints_are_tg_monitor_api_instance_methods(self):
        import inspect

        tg_module = _STATE["tg"]
        by_path = _tg_entries_by_path(_tg_api_entries())
        for key in EXPECTED_TG_ROUTES:
            endpoint = by_path[key]
            self.assertTrue(
                inspect.ismethod(endpoint), f"{key} 的 endpoint 不是 bound method：{endpoint!r}"
            )
            self.assertIsInstance(
                endpoint.__self__, tg_module.TgMonitorApi,
                f"{key} 的 endpoint 不是 TgMonitorApi 实例方法",
            )

    def test_tg_scan_distinct_from_channel_scan(self):
        by_path = _tg_entries_by_path(_tg_api_entries())
        tg_scan = by_path[("/tg/scan", "POST")]
        channel_scan = by_path[("/channels/{channel_id}/scan", "POST")]
        self.assertIsNot(tg_scan, channel_scan)
        self.assertEqual(tg_scan.__func__.__name__, "api_vue_tg_scan")
        channel_name = getattr(
            getattr(channel_scan, "__func__", channel_scan), "__name__", ""
        )
        self.assertNotEqual(channel_name, "api_vue_tg_scan")


class TgMonitorApiBehaviorTest(unittest.TestCase):
    """TgMonitorApi 方法按 Lite 原口径调引擎（FakeMonitor 记录调用）。"""

    def setUp(self):
        self.monitor = FakeMonitor()
        _MONITOR_HOLDER["monitor"] = self.monitor
        self.api = _STATE["tg"].TgMonitorApi(_STATE["owner"])

    def test_status(self):
        result = self.api.api_vue_tg_status()
        self.assertTrue(result["success"])
        self.assertEqual(result["data"]["channel_count"], 2)
        self.assertEqual(self.monitor.calls, [("status", {})])

    def test_items_returns_items_and_status(self):
        result = self.api.api_vue_tg_items(status="failed")
        self.assertTrue(result["success"])
        self.assertEqual([item["id"] for item in result["data"]["items"]], ["2"])
        self.assertTrue(result["data"]["status"]["enabled"])
        self.assertIn(("list_items", {"status": "failed"}), self.monitor.calls)

    def test_scan_success_calls_full_scan_without_channels(self):
        result = self.api.api_vue_tg_scan({"full": True})
        self.assertTrue(result["success"])
        self.assertIn("新增 2 条", result["message"])
        scan_calls = [kw for name, kw in self.monitor.calls if name == "scan"]
        self.assertEqual(scan_calls, [{"trigger": "手动", "full": True, "channels": None}])

    def test_scan_engine_failure_message(self):
        self.monitor.scan = lambda **kwargs: {"ok": False, "message": "频道监控未启用"}
        result = self.api.api_vue_tg_scan({})
        self.assertFalse(result["success"])
        self.assertEqual(result["message"], "频道监控未启用")

    def test_scan_engine_exception(self):
        def _boom(**kwargs):
            raise RuntimeError("boom")

        self.monitor.scan = _boom
        result = self.api.api_vue_tg_scan({})
        self.assertFalse(result["success"])
        self.assertIn("扫描失败", result["message"])

    def test_ignore_and_delete_parse_ids(self):
        self.assertEqual(
            self.api.api_vue_tg_ignore({"ids": ["1", "2"]})["data"], {"touched": 2}
        )
        self.assertEqual(
            self.api.api_vue_tg_ignore({"id": "1"})["data"], {"touched": 1}
        )
        self.assertEqual(
            self.api.api_vue_tg_ignore({"ids": "1"})["data"], {"touched": 1}
        )
        self.assertEqual(
            self.api.api_vue_tg_delete({"ids": ["1"]})["data"], {"removed": 1}
        )

    def test_subscribes_sorted_desc(self):
        class _Sub:
            def __init__(self, **kwargs):
                self.__dict__.update(kwargs)

        class _FakeOper:
            def list(self):
                return [
                    _Sub(id=3, name="剧 C", season=1, tmdbid=11, type="电视剧", state="正在订阅"),
                    _Sub(id=9, name="剧 D"),
                ]

        tg_module = _STATE["tg"]
        real_oper = tg_module.SubscribeOper
        tg_module.SubscribeOper = _FakeOper
        try:
            result = self.api.api_vue_tg_subscribes()
        finally:
            tg_module.SubscribeOper = real_oper
        self.assertTrue(result["success"])
        rows = result["data"]["subscribes"]
        self.assertEqual([row["id"] for row in rows], [9, 3])
        self.assertEqual(rows[1]["season"], 1)
        self.assertEqual(rows[0]["season"], 0)  # 缺字段按 0 兜底

    def test_transfer_requires_ids(self):
        result = self.api.api_vue_tg_transfer({})
        self.assertFalse(result["success"])
        self.assertEqual(result["message"], "缺少资源 ID")

    def test_transfer_submitted(self):
        result = self.api.api_vue_tg_transfer({"ids": ["1", "2"]})
        self.assertTrue(result["success"])
        self.assertIn("已加入转存队列 2 条", result["message"])
        self.assertIn(
            ("manual_transfer_items", {"item_ids": ["1", "2"], "subscribe_id": 0}),
            self.monitor.calls,
        )

    def test_transfer_single_no_subscribe_prompts_choice(self):
        self.monitor.manual_transfer_items = lambda item_ids, subscribe_id=0: {
            "submitted": 0,
            "results": [{"id": "1", "ok": False, "reason": "no_subscribe", "message": "x"}],
        }
        result = self.api.api_vue_tg_transfer({"id": "1"})
        self.assertFalse(result["success"])
        self.assertEqual(result["message"], "请选择要转存到的订阅")

    def test_retry_failed(self):
        result = self.api.api_vue_tg_retry_failed({})
        self.assertTrue(result["success"])
        self.assertIn("已重新排队 1 条", result["message"])
        self.assertIn(("retry_failed_items", {"limit": 50}), self.monitor.calls)

    def test_retry_failed_none(self):
        self.monitor.retry_failed_items = lambda limit=50: {
            "submitted": 0, "skipped_no_subscribe": 0, "skipped_queue_full": 0,
        }
        result = self.api.api_vue_tg_retry_failed({})
        self.assertTrue(result["success"])
        self.assertEqual(result["message"], "没有失败条目需要重试")

    def test_login_flow(self):
        start = self.api.api_vue_tg_login_start({"phone": "+8613800000000"})
        self.assertTrue(start["success"])
        code = self.api.api_vue_tg_login_code({"code": "123456"})
        self.assertTrue(code["success"])
        password = self.api.api_vue_tg_login_code({"password": "secret"})
        self.assertTrue(password["success"])
        logout = self.api.api_vue_tg_logout()
        self.assertTrue(logout["success"])
        kinds = [name for name, _ in self.monitor.calls]
        self.assertEqual(
            kinds,
            ["login_send_code", "login_submit_code", "login_submit_password", "logout"],
        )

    def test_login_start_exception(self):
        def _boom(phone):
            raise RuntimeError("no api")

        self.monitor.login_send_code = _boom
        result = self.api.api_vue_tg_login_start({"phone": "+8613800000000"})
        self.assertFalse(result["success"])
        self.assertIn("发送验证码失败", result["message"])


class TgNoImportFromXTest(unittest.TestCase):
    """反向导入已删：无方法、无路由、无前端调用。"""

    def test_no_import_from_x_method(self):
        self.assertFalse(hasattr(_STATE["tg"].TgMonitorApi, "api_vue_tg_import_from_x"))
        source = TG_API_PATH.read_text(encoding="utf-8")
        # 只查定义，不查注释里的说明文字（头部注释会提到删掉的 import_from_x）。
        self.assertNotRegex(source, r"def api_vue_tg_import_from_x\b")
        self.assertNotRegex(source, r"_TG_IMPORT_KEYS\s*=")

    def test_frontend_has_no_import_from_x(self):
        text = (FRONTEND_DIR / "TgMonitor.vue").read_text(encoding="utf-8")
        # 去掉 HTML 注释（头部移植说明会提到删掉的 import_from_x），只查有效代码。
        code = re.sub(r"<!--.*?-->", "", text, flags=re.S)
        self.assertNotIn("import_from_x", code)
        self.assertNotIn("importFromX", code)
        self.assertNotIn("importable_channels", code)


class TgEngineMethodsExistTest(unittest.TestCase):
    """引擎 11 个方法在 tg/monitor.py 的 TgChannelMonitor 上存在。"""

    def test_engine_methods_exist(self):
        tree = ast.parse(MONITOR_PATH.read_text(encoding="utf-8"))
        methods = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef) and node.name == "TgChannelMonitor":
                methods.update(
                    item.name for item in node.body if isinstance(item, ast.FunctionDef)
                )
        for name in ENGINE_METHODS:
            self.assertIn(name, methods, f"TgChannelMonitor 缺少引擎方法 {name}")


class TgWiringTest(unittest.TestCase):
    """TgMonitorApi 已进插件组件表与 core/api 导出。"""

    def test_component_types_include_tg_monitor_api(self):
        tree = ast.parse(PLUGIN_INIT_PATH.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "_COMPONENT_TYPES":
                names = [
                    item.id for item in node.value.elts
                    if isinstance(item, ast.Name)
                ]
                self.assertIn("TgMonitorApi", names)
                return
        self.fail("plugins.v3/cloudsubscribex/__init__.py 里找不到 _COMPONENT_TYPES")

    def test_core_api_exports_tg_monitor_api(self):
        source = API_INIT_PATH.read_text(encoding="utf-8")
        self.assertIn("from .tg import TgMonitorApi", source)
        self.assertIn('"TgMonitorApi"', source)


class TgFrontendPortTest(unittest.TestCase):
    """三个移植的 Vue 文件在位、调真实路由、无 Lite 残留。"""

    def test_files_exist(self):
        for name in ("TgMonitor.vue", "TgItemDetail.vue", "AppPageTgMonitor.vue"):
            self.assertTrue((FRONTEND_DIR / name).is_file(), f"缺少 {name}")

    def test_tg_monitor_calls_all_eleven_routes(self):
        text = (FRONTEND_DIR / "TgMonitor.vue").read_text(encoding="utf-8")
        for path, _ in EXPECTED_TG_ROUTES:
            # 前端写的是 `plugin/${pluginId}/tg/...`，不带前导斜杠。
            self.assertIn(path[1:], text, f"TgMonitor.vue 未调用 {path}")
        self.assertNotIn("CloudSubscribeLite", text)
        self.assertIn('default: "CloudSubscribeX"', text)

    def test_app_page_tg_monitor_wiring(self):
        text = (FRONTEND_DIR / "AppPageTgMonitor.vue").read_text(encoding="utf-8")
        self.assertIn('from "./TgMonitor.vue"', text)
        self.assertIn('default: "CloudSubscribeX"', text)
        self.assertIn('default: "tgmonitor"', text)

    def test_app_page_shunt_and_vite_expose(self):
        app_page = (FRONTEND_DIR / "AppPage.vue").read_text(encoding="utf-8")
        self.assertIn('navKey === \'tgmonitor\'', app_page)
        self.assertIn("AppPageTgMonitor", app_page)
        vite = (REPO_ROOT / "frontend" / "cloudsubscribex" / "vite.config.js").read_text(
            encoding="utf-8"
        )
        self.assertIn('"./AppPageTgMonitor"', vite)
        self.assertIn("./src/components/AppPageTgMonitor.vue", vite)


if __name__ == "__main__":
    unittest.main()
