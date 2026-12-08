"""UI 方案 A 第 7 步（3.9.15）：P115AuthMixin 三个小方法缺 @staticmethod。

根因：第 5-6 步只修了保存→验证链路，但验证一走到报错格式化就崩：
``_as_bool`` / ``_http_status_code`` / ``_error_summary`` 定义时只收
一个参数、又没有 @staticmethod，经实例调用时 self 占掉第一个参数，
报 "takes 1 positional argument but 2 were given"。成功路径也要走
_as_bool，所以有效 cookie 同样会被它挡住；失败原因也被格式化崩溃
盖住，日志里只剩 TypeError。

本文件只加载真实 driver/p115/auth.py（app.log 与 p115client 打桩），
用假客户端覆盖失败与成功两条路；不启动浏览器、不用真实 cookie。
"""

import ast
import importlib.util
import logging
import os
import sys
import threading
import types
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AUTH_PATH = os.path.join(
    ROOT, "plugins.v3", "cloudsubscribex", "driver", "p115", "auth.py"
)


def _install_stubs():
    """给 auth.py 的顶层 import 打桩：app.log 与 p115client。"""
    if "app.log" not in sys.modules:
        app_pkg = types.ModuleType("app")
        app_pkg.__path__ = []
        log_mod = types.ModuleType("app.log")
        log_mod.logger = logging.getLogger("csx-test-auth")
        app_pkg.log = log_mod
        sys.modules["app"] = app_pkg
        sys.modules["app.log"] = log_mod
    if "p115client" not in sys.modules:
        stub = types.ModuleType("p115client")

        class P115Client:  # noqa: D401 - 占位，只存 cookie，不发请求
            def __init__(self, cookies=None, **kwargs):
                self.cookies = cookies

        def check_response(response):
            if isinstance(response, dict) and not response.get("state"):
                raise RuntimeError(
                    str(response.get("error") or response.get("message") or "115接口返回失败")
                )
            return response

        const = types.ModuleType("p115client.const")
        const.APP_TO_SSOENT = {"ios": "ios", "alipaymini": "alipaymini", "web": "web"}
        stub.P115Client = P115Client
        stub.check_response = check_response
        stub.const = const
        sys.modules["p115client"] = stub
        sys.modules["p115client.const"] = const


def _load_auth():
    _install_stubs()
    spec = importlib.util.spec_from_file_location("csx_test_p115_auth", AUTH_PATH)
    module = importlib.util.module_from_spec(spec)
    sys.modules["csx_test_p115_auth"] = module
    spec.loader.exec_module(module)
    return module


_AUTH = _load_auth()


class _Cache:
    def __init__(self):
        self.store = {}

    def get(self, key, default=None):
        return self.store.get(key, default)

    def set(self, key, value, ttl=None):
        self.store[key] = value


class _FakeClient:
    def __init__(self, user_response=None, user_error=None, space_response=None):
        self._user_response = user_response
        self._user_error = user_error
        self._space_response = space_response
        self.ssoent = "ios"

    def user_my_info(self):
        if self._user_error is not None:
            raise self._user_error
        return self._user_response

    def fs_index_info(self, payload=0):
        return self._space_response


def _make_mixin(client):
    mixin = object.__new__(_AUTH.P115AuthMixin)
    mixin.client = client
    mixin._account_info_cache = _Cache()
    mixin._account_info_lock = threading.Lock()
    mixin._rate_limited_call = lambda fn, *args, **kwargs: fn(*args, **kwargs)
    return mixin


_USER_OK = {
    "state": True,
    "data": {
        "uname": "测试用户",
        "vip": {"is_vip": True, "is_forever": False, "expire_str": "2027-01-01"},
        "face": {"face_s": ""},
    },
}
_SPACE_OK = {
    "state": True,
    "data": {
        "space_info": {
            "all_total": {"size_format": "1TB"},
            "all_use": {"size_format": "100GB"},
            "all_remain": {"size_format": "900GB"},
        }
    },
}


class TestAuthHelpersAreStatic(unittest.TestCase):
    def test_three_helpers_have_staticmethod(self):
        tree = ast.parse(open(AUTH_PATH, encoding="utf-8").read())
        wanted = {"_as_bool", "_http_status_code", "_error_summary"}
        found = {}
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef) and node.name == "P115AuthMixin":
                for item in node.body:
                    if isinstance(item, ast.FunctionDef) and item.name in wanted:
                        decos = [getattr(d, "id", "") for d in item.decorator_list]
                        found[item.name] = "staticmethod" in decos
        self.assertEqual(set(found), wanted, "三个小方法都应在 P115AuthMixin 里")
        for name, ok in found.items():
            self.assertTrue(
                ok,
                f"{name} 缺 @staticmethod，经实例调用会报 "
                "takes 1 positional argument but 2 were given",
            )


class TestAuthHelpersRuntime(unittest.TestCase):
    def test_helpers_callable_via_instance(self):
        mixin = _make_mixin(_FakeClient())
        self.assertTrue(mixin._as_bool("1"))
        self.assertTrue(mixin._as_bool(1))
        self.assertFalse(mixin._as_bool(""))
        self.assertFalse(mixin._as_bool(None))
        err = ValueError("bad cookie")
        err.status_code = 401
        self.assertEqual(mixin._http_status_code(err), 401)
        self.assertIsNone(mixin._http_status_code(RuntimeError("x")))
        self.assertEqual(mixin._error_summary(ValueError("oops")), "ValueError: oops")
        self.assertEqual(mixin._error_summary(RuntimeError()), "RuntimeError")

    def test_get_account_info_failure_returns_not_raise(self):
        mixin = _make_mixin(_FakeClient(user_error=RuntimeError("115 登录凭证无效")))
        result = mixin.get_account_info(cache_ttl=0)
        self.assertFalse(result.get("connected"))
        self.assertIn("error", result)

    def test_get_account_info_success(self):
        mixin = _make_mixin(
            _FakeClient(user_response=_USER_OK, space_response=_SPACE_OK)
        )
        result = mixin.get_account_info(cache_ttl=0)
        self.assertTrue(result.get("connected"))
        self.assertEqual(result["user"]["name"], "测试用户")
        self.assertTrue(result["user"]["is_vip"])
        self.assertEqual(result["storage"]["total"], "1TB")
