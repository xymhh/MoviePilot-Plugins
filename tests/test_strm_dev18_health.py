"""dev.18 后端 B 组：302 缓存 t 参数推导 + STRM 健康快照。

* redirect：``_cache_put`` 存带 ``t`` 的直链时，过期时间按
  ``int(t) - 300`` 算（115 直链的 ``t`` 是绝对过期 unix 时间戳）；
  无 ``t`` / ``t`` 已过期 / ``t`` 非法时回落 45 分钟。
* runtime：``_runtime_snapshot()`` 新增 ``strm_health`` 键，形状与告警
  规则见 ``SyncRuntimeService._strm_health_snapshot``。
"""

import os
import sys
import threading
import time
import types
import unittest
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from plugin_env import (  # noqa: E402
    ensure_package,
    install_app_mocks,
    install_core_delegation,
    load_module,
    set_media_type,
)

current_dir = os.path.dirname(os.path.abspath(__file__))
project_root = os.path.dirname(current_dir)
plugins_v2_path = os.path.join(project_root, "plugins.v3")
if plugins_v2_path not in sys.path:
    sys.path.insert(0, plugins_v2_path)


def _install_fastapi_stub():
    """测试环境无 fastapi，注入最小 Response 家族。"""
    if "fastapi" in sys.modules and hasattr(sys.modules["fastapi"], "responses"):
        return

    class Request:
        def __init__(self, method="GET"):
            self.method = method

    class Response:
        def __init__(self, status_code=200, headers=None, content=None):
            self.status_code = status_code
            self.headers = dict(headers or {})
            self.content = content

    class JSONResponse(Response):
        def __init__(self, status_code=400, content=None, headers=None):
            super().__init__(status_code, headers, content)

    class RedirectResponse(Response):
        def __init__(self, url="", status_code=302, headers=None):
            super().__init__(status_code, headers)
            self.url = url

    fastapi = types.ModuleType("fastapi")
    fastapi.Request = Request
    responses = types.ModuleType("fastapi.responses")
    responses.Response = Response
    responses.JSONResponse = JSONResponse
    responses.RedirectResponse = RedirectResponse
    fastapi.responses = responses
    sys.modules["fastapi"] = fastapi
    sys.modules["fastapi.responses"] = responses


_install_fastapi_stub()
ensure_package("app")
ensure_package("app.log")

package = ensure_package("cloudsubscribex")
package.__path__ = [os.path.join(plugins_v2_path, "cloudsubscribex")]

cloud_module = load_module(
    "cloudsubscribex.core.cloud", "plugins.v3/cloudsubscribex/core/cloud.py",
)
delegation_module = load_module(
    "cloudsubscribex.core.delegation",
    "plugins.v3/cloudsubscribex/core/delegation.py",
)

#: 用真实定义填充 core 包壳，避免触发 core/__init__.py 的 MoviePilot 依赖
core_module = ensure_package("cloudsubscribex.core")
core_module.CloudDriveCapability = cloud_module.CloudDriveCapability
core_module.CloudFile = cloud_module.CloudFile
core_module.OwnerDelegator = delegation_module.OwnerDelegator
core_module.CloudDrivePolicy = cloud_module.CloudDrivePolicy
core_module.CloudDriveProvider = cloud_module.CloudDriveProvider

emby_package = ensure_package("cloudsubscribex.emby")
emby_package.__path__ = [
    os.path.join(plugins_v2_path, "cloudsubscribex", "emby")
]

redirect_module = load_module(
    "cloudsubscribex.emby.redirect",
    "plugins.v3/cloudsubscribex/emby/redirect.py",
)
RedirectApi = redirect_module.RedirectApi

# 真实 StrmGenerator 常量：默认播放地址不 hardcode，另一组正在改它的值。
strm_utils = load_module(
    "cloudsubscribex.utils.strm",
    "plugins.v3/cloudsubscribex/utils/strm.py",
)
DEFAULT_BASE_URL = strm_utils.StrmGenerator.DEFAULT_BASE_URL

install_app_mocks(
    "app.core", "app.core.config", "app.log", "app.schemas.types",
    "apscheduler", "apscheduler.schedulers",
    "apscheduler.schedulers.background",
    "apscheduler.triggers", "apscheduler.triggers.interval", "pytz",
    "cloudsubscribex", "cloudsubscribex.core",
    "cloudsubscribex.core.services",
)
install_core_delegation()
set_media_type(movie="电影", tv="电视剧")
runtime_module = load_module(
    "cloudsubscribex.core.services.runtime",
    "plugins.v3/cloudsubscribex/core/services/runtime.py",
)


class CachePutTExpiryTests(unittest.TestCase):
    """_cache_put：t 参数推导过期时间，无 t / 坏 t 时回落 45 分钟。"""

    def setUp(self):
        RedirectApi._link_cache.clear()

    def _put(self, key, url):
        api = RedirectApi(SimpleNamespace())
        api._cache_put(key, url)
        return RedirectApi._link_cache[key]

    def test_t_param_derives_expiry(self):
        """带未来 t 的直链：expires_at == int(t) - 300（留 5 分钟余量）。"""
        now = time.time()
        t = int(now) + 3600
        url = f"https://cdn.example.com/x?t={t}&s=abc"
        _, expires_at = self._put("k1", url)
        self.assertEqual(expires_at, t - 300)

    def test_no_t_falls_back_to_45_minutes(self):
        """无 t 的直链：回落 now + 2700。"""
        before = time.time()
        _, expires_at = self._put("k2", "https://cdn.example.com/x?s=abc")
        self.assertAlmostEqual(expires_at, before + 2700, delta=5)

    def test_expired_t_falls_back(self):
        """t 已过期（1700000000 是过去的时间戳）：回落不断言崩溃。"""
        before = time.time()
        _, expires_at = self._put(
            "k3", "https://cdn.example.com/x?t=1700000000&s=abc"
        )
        self.assertAlmostEqual(expires_at, before + 2700, delta=5)

    def test_illegal_t_falls_back(self):
        """t 非法（不是整数）：回落不断言崩溃。"""
        before = time.time()
        _, expires_at = self._put("k4", "https://cdn.example.com/x?t=abc")
        self.assertAlmostEqual(expires_at, before + 2700, delta=5)

    def test_t_within_margin_falls_back(self):
        """t 在 now+300 以内：留不出 300 秒余量，回落 45 分钟。"""
        before = time.time()
        t = int(before) + 120
        _, expires_at = self._put("k5", f"https://cdn.example.com/x?t={t}")
        self.assertAlmostEqual(expires_at, before + 2700, delta=5)

    def test_cached_url_still_readable(self):
        """t 推导的条目在过期前仍能命中，不影响 _cache_get。"""
        t = int(time.time()) + 3600
        url = f"https://cdn.example.com/x?t={t}"
        api = RedirectApi(SimpleNamespace())
        api._cache_put("k6", url)
        self.assertEqual(api._cache_get("k6"), url)


def _healthy_service(base_url=DEFAULT_BASE_URL, local_root="/strm"):
    """健康的 StrmService 替身：开关开、生成器在、本地根目录在。"""
    return SimpleNamespace(
        _enabled=True,
        _generator=SimpleNamespace(base_url=base_url),
        _local_root=local_root,
    )


class _ExplodingService:
    """读 _enabled 就抛错的服务替身：快照必须兜底不外抛。"""

    @property
    def _enabled(self):
        raise RuntimeError("boom")


class StrmHealthSnapshotTests(unittest.TestCase):
    """_strm_health_snapshot：各档状态的告警与形状。"""

    def _owner(self, **overrides):
        fields = {
            "_sync_tasks": {},
            "_sync_tasks_lock": threading.RLock(),
            "_runtime_revision_lock": threading.RLock(),
            "_runtime_revision": 0,
            "_history_revision": 0,
            "_transfer_service": None,
            "_task_local": None,
            "_sync_status": "idle",
            "_sync_task_text": "",
            "_sync_progress": 0,
            "_sync_context": {},
            "_cloud_drive": None,
            "_strm_generate_enabled": True,
            "_sync_handler": SimpleNamespace(
                _strm_generate_enabled=True,
                _playback_reference=object(),
                _strm_generator=None,
                _metadata_scraper=None,
                _local_resource_path="/strm",
                subscription_budget_key=lambda sub: "budget-key-1",
                get_pending_finalize_tasks=lambda: [],
            ),
            "_strm_service": _healthy_service(),
        }
        fields.update(overrides)
        return SimpleNamespace(**fields)

    def _health(self, owner):
        return runtime_module.SyncRuntimeService(owner)._strm_health_snapshot()

    def _messages(self, health, level):
        return [
            alert["message"] for alert in health["alerts"]
            if alert["level"] == level
        ]

    def test_switch_off_is_error(self):
        health = self._health(self._owner(_strm_generate_enabled=False))
        self.assertFalse(health["ok"])
        self.assertFalse(health["enabled"])
        self.assertEqual(len(self._messages(health, "error")), 1)
        self.assertIn("STRM 生成已关闭", self._messages(health, "error")[0])

    def test_no_playback_reference_is_error(self):
        owner = self._owner()
        owner._sync_handler._strm_generate_enabled = False
        owner._sync_handler._playback_reference = None
        health = self._health(owner)
        self.assertFalse(health["ok"])
        self.assertIn(
            "当前网盘不支持播放引用",
            self._messages(health, "error")[0],
        )

    def test_service_none_is_error(self):
        health = self._health(self._owner(_strm_service=None))
        self.assertFalse(health["ok"])
        self.assertIn("STRM 服务未就绪", self._messages(health, "error")[0])

    def test_generator_none_is_error(self):
        service = _healthy_service()
        service._generator = None
        health = self._health(self._owner(_strm_service=service))
        self.assertFalse(health["ok"])
        self.assertIn("STRM 生成器初始化失败", self._messages(health, "error")[0])

    def test_local_root_empty_is_error(self):
        service = _healthy_service(local_root="")
        health = self._health(self._owner(_strm_service=service))
        self.assertFalse(health["ok"])
        self.assertIn("本地资源目录未配置", self._messages(health, "error")[0])

    def test_healthy_with_defaults_has_info(self):
        """健康 + 默认地址/默认目录：ok 且两条 info。"""
        health = self._health(self._owner())
        self.assertTrue(health["ok"])
        self.assertTrue(health["enabled"])
        self.assertEqual(health["base_url"], DEFAULT_BASE_URL)
        self.assertEqual(health["local_root"], "/strm")
        infos = self._messages(health, "info")
        self.assertEqual(len(infos), 2)
        self.assertIn(DEFAULT_BASE_URL, infos[0])
        self.assertIn("/strm", infos[1])

    def test_healthy_with_custom_values_has_no_alerts(self):
        service = _healthy_service(
            base_url="http://10.0.0.5:8096", local_root="/media/strm"
        )
        health = self._health(self._owner(_strm_service=service))
        self.assertTrue(health["ok"])
        self.assertEqual(health["alerts"], [])
        self.assertEqual(health["base_url"], "http://10.0.0.5:8096")
        self.assertEqual(health["local_root"], "/media/strm")

    def test_proxy_enabled_not_running_warns(self):
        """反代开但未运行：warning，ok 不变。"""
        owner = self._owner()
        owner._emby_proxy_service = SimpleNamespace(
            _enabled=lambda: True,
            running=lambda: False,
            _port=lambda: 3010,
        )
        health = self._health(owner)
        self.assertTrue(health["ok"])
        self.assertEqual(
            health["proxy"], {"enabled": True, "running": False, "port": 3010}
        )
        warnings = self._messages(health, "warning")
        self.assertEqual(len(warnings), 1)
        self.assertIn("Emby 反代已开启但未运行（:3010）", warnings[0])

    def test_proxy_disabled_no_warning(self):
        owner = self._owner()
        owner._emby_proxy_service = SimpleNamespace(
            _enabled=lambda: False,
            running=lambda: False,
            _port=lambda: 3010,
        )
        health = self._health(owner)
        self.assertEqual(self._messages(health, "warning"), [])

    def test_proxy_absent_uses_config_and_no_warning(self):
        """反代服务未创建：按未开启处理，不告警。

        服务由 start_emby_proxy 在初始化/配置应用时创建，缺失即反代
        从未启动；快照只读不建服务（不引入 core→emby 依赖边），
        故端口也取不到，返回默认 0。
        """
        owner = self._owner()
        self.assertNotIn("_emby_proxy_service", owner.__dict__)
        health = self._health(owner)
        self.assertEqual(
            health["proxy"], {"enabled": False, "running": False, "port": 0}
        )
        self.assertEqual(self._messages(health, "warning"), [])

    def test_proxy_absent_even_if_config_enabled_no_warning(self):
        """反代服务未创建、但配置开关开：仍按未开启处理，不告警。

        快照只读已创建的服务对象，不读配置开关、不建服务；服务缺失
        说明 start_emby_proxy 从未跑过，反代实际未运行。
        """
        owner = self._owner(_emby_proxy_enabled=True)
        self.assertNotIn("_emby_proxy_service", owner.__dict__)
        health = self._health(owner)
        self.assertEqual(
            health["proxy"], {"enabled": False, "running": False, "port": 0}
        )
        self.assertEqual(self._messages(health, "warning"), [])

    def test_snapshot_failure_returns_fallback(self):
        """服务读属性抛错：快照兜底，不外抛。"""
        health = self._health(self._owner(_strm_service=_ExplodingService()))
        self.assertEqual(health, {
            "ok": False,
            "alerts": [{"level": "error", "message": "STRM 状态读取失败"}],
            "enabled": False,
            "base_url": "",
            "local_root": "",
            "proxy": {"enabled": False, "running": False, "port": 0},
            "mirror_root": "",
            "pan_media_root": "",
        })

    def test_runtime_snapshot_includes_strm_health(self):
        owner = self._owner()
        service = runtime_module.SyncRuntimeService(owner)
        snapshot = service._runtime_snapshot()
        self.assertIn("strm_health", snapshot)
        self.assertEqual(
            snapshot["strm_health"], service._strm_health_snapshot()
        )


if __name__ == "__main__":
    unittest.main()
