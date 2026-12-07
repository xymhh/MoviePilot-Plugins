"""
P115DiskX 3.0.6 上传代理回归测试

覆盖：
1. 代理地址校验/拼接/归一化（与 CloudSubscribeX 同款逻辑）：
   空地址直连、缺 scheme 补 http、非法 scheme 报错、鉴权信息拼进 URL；
2. _make_bucket 把 proxies 透传给 oss2.Bucket（三处建 Bucket 的地方都走
   这里），未配置代理时不传 proxies 参数（直连行为不变）；
3. P115Api.__init__ 接收 oss_proxies 并保存。
"""

import importlib
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock

from test_p115_api_upload_retry import _load_api_module, _stub_app_modules


def _load_tools_module():
    """按 MoviePilot 插件包路径加载 tools 模块（纯标准库，无需桩 app）。"""
    _stub_app_modules()
    plugin_root = Path(__file__).resolve().parent.parent
    package_name = "app.plugins.p115diskx"
    package = ModuleType(package_name)
    package.__path__ = [str(plugin_root)]
    sys.modules[package_name] = package
    module_name = "app.plugins.p115diskx.tools"
    sys.modules.pop(module_name, None)
    return importlib.import_module(module_name)


class TestProxyHelpers(TestCase):
    """代理地址工具函数"""

    def setUp(self):
        self.tools = _load_tools_module()

    def test_empty_proxy_means_direct(self):
        self.assertEqual(self.tools.normalize_proxies(""), None)
        self.assertEqual(self.tools.normalize_proxies(None), None)
        self.assertEqual(self.tools.build_proxy_url(""), "")
        self.assertEqual(self.tools.validate_proxy_address(""), "")

    def test_bare_host_gets_http_scheme(self):
        self.assertEqual(
            self.tools.normalize_proxies("mihomo:7890"),
            {"http": "http://mihomo:7890", "https": "http://mihomo:7890"},
        )

    def test_full_url_kept(self):
        self.assertEqual(
            self.tools.normalize_proxies("http://mihomo:7890"),
            {"http": "http://mihomo:7890", "https": "http://mihomo:7890"},
        )

    def test_invalid_scheme_rejected(self):
        with self.assertRaises(ValueError):
            self.tools.validate_proxy_address("ftp://mihomo:7890")
        with self.assertRaises(ValueError):
            self.tools.validate_proxy_address("http://")

    def test_path_in_proxy_rejected(self):
        with self.assertRaises(ValueError):
            self.tools.validate_proxy_address("http://mihomo:7890/foo")

    def test_auth_embedded_in_url(self):
        self.assertEqual(
            self.tools.build_proxy_url("http://mihomo:7890", "user", "pass"),
            "http://user:pass@mihomo:7890",
        )

    def test_password_without_username_rejected(self):
        with self.assertRaises(ValueError):
            self.tools.build_proxy_url("http://mihomo:7890", "", "pass")

    def test_auth_without_proxy_rejected(self):
        with self.assertRaises(ValueError):
            self.tools.build_proxy_url("", "user", "pass")


class TestMakeBucketProxy(TestCase):
    """_make_bucket 把代理透传给 oss2.Bucket"""

    def setUp(self):
        self.module = _load_api_module()
        self.api = object.__new__(self.module.P115Api)
        self.api._oss_timeout = 300
        self.calls = []

        def fake_bucket(auth, endpoint, bucket_name, **kwargs):
            self.calls.append(kwargs)
            return SimpleNamespace(
                auth=auth, endpoint=endpoint, bucket_name=bucket_name, kwargs=kwargs
            )

        self._fake_bucket = fake_bucket

    def test_proxies_passed_to_bucket(self):
        self.api._oss_proxies = {"http": "http://mihomo:7890", "https": "http://mihomo:7890"}
        import unittest.mock as mock

        with mock.patch.object(self.module, "Bucket", side_effect=self._fake_bucket):
            self.api._make_bucket(Mock(), "https://oss-cn-shenzhen.aliyuncs.com", "test-bucket")
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.calls[0].get("connect_timeout"), 300)
        self.assertEqual(
            self.calls[0].get("proxies"),
            {"http": "http://mihomo:7890", "https": "http://mihomo:7890"},
        )

    def test_no_proxies_kwarg_when_direct(self):
        self.api._oss_proxies = None
        import unittest.mock as mock

        with mock.patch.object(self.module, "Bucket", side_effect=self._fake_bucket):
            self.api._make_bucket(Mock(), "https://oss-cn-shenzhen.aliyuncs.com", "test-bucket")
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.calls[0].get("connect_timeout"), 300)
        self.assertNotIn("proxies", self.calls[0])

    def test_init_stores_oss_proxies(self):
        api = object.__new__(self.module.P115Api)
        # 走 __init__ 的默认参数路径之外的显式传参
        self.module.P115Api.__init__(
            api,
            client=Mock(),
            disk_name="115网盘Plus",
            oss_timeout=300,
            oss_proxies={"http": "http://mihomo:7890", "https": "http://mihomo:7890"},
        )
        self.assertEqual(
            api._oss_proxies,
            {"http": "http://mihomo:7890", "https": "http://mihomo:7890"},
        )
