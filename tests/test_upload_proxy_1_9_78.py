"""115 上传代理规范化（v3）：``driver/p115/transport.py``。

v2 的 ``drive/p115/upload_proxy.py`` 已删除，代理逻辑收进 driver 的
transport 层；115 API 仍直连，这里只管 OSS 数据面的代理 URL 与连接池。
"""

import os
import sys
import unittest

from plugin_env import load_module, register_module

current_dir = os.path.dirname(os.path.abspath(__file__))
project_root = os.path.dirname(current_dir)
plugin_dir = os.path.join(project_root, "plugins.v3", "cloudsubscribex")
if plugin_dir not in sys.path:
    sys.path.insert(0, os.path.dirname(plugin_dir))

for name, path in (
    ("cloudsubscribex", plugin_dir),
    ("cloudsubscribex.driver", os.path.join(plugin_dir, "driver")),
    ("cloudsubscribex.driver.p115", os.path.join(plugin_dir, "driver", "p115")),
):
    package = register_module(name, package=True)
    package.__path__ = [path]

transport = load_module(
    "cloudsubscribex.driver.p115.transport",
    "plugins.v3/cloudsubscribex/driver/p115/transport.py",
)


class NormalizeProxyAddressTests(unittest.TestCase):
    def test_empty_and_scheme_default(self):
        self.assertEqual(transport.normalize_proxy_address(None), "")
        self.assertEqual(transport.normalize_proxy_address("  "), "")
        self.assertEqual(
            transport.normalize_proxy_address("proxy.local:8080"),
            "http://proxy.local:8080",
        )
        self.assertEqual(
            transport.normalize_proxy_address("//proxy.local:8080"),
            "http://proxy.local:8080",
        )

    def test_invalid_scheme_and_host(self):
        self.assertEqual(transport.normalize_proxy_address("ftp://host:21"), "")
        self.assertEqual(transport.normalize_proxy_address("http://"), "")

    def test_userinfo_is_quoted(self):
        self.assertEqual(
            transport.normalize_proxy_address("http://u%40x:p%3Aw@host:8080"),
            "http://u%40x:p%3Aw@host:8080",
        )


class ValidateProxyTests(unittest.TestCase):
    def test_rejects_path_and_query(self):
        with self.assertRaises(ValueError):
            transport.validate_proxy_address("http://host:8080/path")
        with self.assertRaises(ValueError):
            transport.validate_proxy_address("http://host:8080?a=b")

    def test_proxy_server_strips_userinfo(self):
        self.assertEqual(
            transport.proxy_server("http://user:pass@host:8080"),
            "http://host:8080",
        )

    def test_build_proxy_url_requires_user_when_password_given(self):
        with self.assertRaises(ValueError):
            transport.build_proxy_url("http://host:8080", password="secret")
        self.assertEqual(
            transport.build_proxy_url("http://host:8080", "user", "p@ss"),
            "http://user:p%40ss@host:8080",
        )
        with self.assertRaises(ValueError):
            transport.build_proxy_url("", "user")


class NormalizeProxiesTests(unittest.TestCase):
    def test_string_and_dict(self):
        self.assertEqual(
            transport.normalize_proxies("proxy.local:8080"),
            {"http": "http://proxy.local:8080", "https": "http://proxy.local:8080"},
        )
        self.assertEqual(
            transport.normalize_proxies({"server": "http://host:1080"}),
            {"http": "http://host:1080", "https": "http://host:1080"},
        )

    def test_invalid_yields_none(self):
        self.assertIsNone(transport.normalize_proxies(""))
        self.assertIsNone(transport.normalize_proxies(None))
        self.assertIsNone(transport.normalize_proxies("ftp://host"))
        self.assertIsNone(transport.normalize_proxies(123))


if __name__ == "__main__":
    unittest.main()
