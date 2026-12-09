"""Gopeed 存量路径自愈（2026-12-09，dev.15）。

``gopeed_download_path`` 为空或仍是旧默认 ``/downloads`` 时，初始化读一次
Gopeed ``/api/v1/config`` 的 ``downloadDir``；读不到保留原值；已是其它值
不请求。测试全部用假客户端/假 transport，不连真 Gopeed、不打印 token。
"""

import os
import sys
import unittest
from unittest.mock import MagicMock

from plugin_env import ensure_package, load_module, register_mock

current_dir = os.path.dirname(os.path.abspath(__file__))
project_root = os.path.dirname(current_dir)
plugins_v3_path = os.path.join(project_root, "plugins.v3")
if plugins_v3_path not in sys.path:
    sys.path.insert(0, plugins_v3_path)

MOCK_LOGGER = MagicMock()
register_mock("app.log", logger=MOCK_LOGGER)

ensure_package("cloudsubscribex")
ensure_package("cloudsubscribex.domain")
ensure_package("cloudsubscribex.downloader")
ensure_package("cloudsubscribex.downloader.gopeed")

service_module = load_module(
    "cloudsubscribex.downloader.gopeed.service",
    "plugins.v3/cloudsubscribex/downloader/gopeed/service.py",
)
client_module = load_module(
    "cloudsubscribex.downloader.gopeed.client",
    "plugins.v3/cloudsubscribex/downloader/gopeed/client.py",
)

resolve_gopeed_download_dir = service_module.resolve_gopeed_download_dir
GopeedClient = client_module.GopeedClient


class _FakeClient:
    def __init__(self, detected="", error=None):
        self.detected = detected
        self.error = error
        self.calls = 0

    def download_dir(self):
        self.calls += 1
        if self.error is not None:
            raise self.error
        return self.detected


class _Resp:
    status_code = 200

    def __init__(self, payload):
        self._payload = payload

    def json(self):
        return self._payload


class TestResolveGopeedDownloadDir(unittest.TestCase):
    def test_empty_config_uses_detected(self):
        client = _FakeClient("/app/Downloads")
        self.assertEqual(resolve_gopeed_download_dir("", client), "/app/Downloads")
        self.assertEqual(client.calls, 1)

    def test_old_default_uses_detected(self):
        client = _FakeClient("/app/Downloads")
        self.assertEqual(
            resolve_gopeed_download_dir("/downloads", client), "/app/Downloads"
        )
        self.assertEqual(client.calls, 1)

    def test_read_failure_keeps_old_default(self):
        client = _FakeClient(error=RuntimeError("offline"))
        self.assertEqual(
            resolve_gopeed_download_dir("/downloads", client), "/downloads"
        )
        self.assertEqual(client.calls, 1)

    def test_read_failure_keeps_empty(self):
        client = _FakeClient(error=RuntimeError("offline"))
        self.assertEqual(resolve_gopeed_download_dir("", client), "")

    def test_detected_empty_keeps_config(self):
        client = _FakeClient("")
        self.assertEqual(
            resolve_gopeed_download_dir("/downloads", client), "/downloads"
        )

    def test_new_value_is_not_overwritten(self):
        client = _FakeClient("/app/Downloads")
        self.assertEqual(
            resolve_gopeed_download_dir("/app/Downloads", client),
            "/app/Downloads",
        )
        self.assertEqual(client.calls, 0)

    def test_custom_value_is_not_overwritten(self):
        client = _FakeClient("/app/Downloads")
        self.assertEqual(
            resolve_gopeed_download_dir("/custom/downloads", client),
            "/custom/downloads",
        )
        self.assertEqual(client.calls, 0)


class TestGopeedClientConfigRead(unittest.TestCase):
    def test_download_dir_only_returns_download_dir(self):
        seen = {}

        def fake_request(method, url, headers=None, **kwargs):
            seen.update(method=method, url=url, headers=headers)
            return _Resp({
                "code": 0,
                "data": {
                    "downloadDir": "/app/Downloads",
                    "extensions": [{"cookie": "must-not-be-read"}],
                },
            })

        client = GopeedClient("http://gopeed:9999", "secret", request_fn=fake_request)
        self.assertEqual(client.download_dir(), "/app/Downloads")
        self.assertEqual(seen["method"], "GET")
        self.assertTrue(seen["url"].endswith("/api/v1/config"))
        self.assertEqual(seen["headers"]["X-Api-Token"], "secret")


if __name__ == "__main__":
    unittest.main()
