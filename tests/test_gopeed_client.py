"""Gopeed 第 1 步：GopeedClient 客户端单测（假 HTTP transport，不走真实网络）。

覆盖任务书第 1 步的客户端契约：resolve / 建任务 / 轮询到 done /
401 / 超时 / 令牌绝不进日志与异常 / connections 只在 >0 时显式传 /
create_task_by_share 只下选中文件；另验 domain/gopeed.py 的协议
与具体客户端的结构一致。
"""

import os
import sys
import unittest
from unittest.mock import MagicMock

import requests

from plugin_env import ensure_package, load_module, register_mock

current_dir = os.path.dirname(os.path.abspath(__file__))
project_root = os.path.dirname(current_dir)
plugins_v2_path = os.path.join(project_root, "plugins.v3")
if plugins_v2_path not in sys.path:
    sys.path.insert(0, plugins_v2_path)

MOCK_LOGGER = MagicMock()
register_mock("app.log", logger=MOCK_LOGGER)

ensure_package("cloudsubscribex")
ensure_package("cloudsubscribex.domain")
ensure_package("cloudsubscribex.downloader")
ensure_package("cloudsubscribex.downloader.gopeed")

client_module = load_module(
    "cloudsubscribex.downloader.gopeed.client",
    "plugins.v3/cloudsubscribex/downloader/gopeed/client.py",
)
protocol_module = load_module(
    "cloudsubscribex.domain.gopeed",
    "plugins.v3/cloudsubscribex/domain/gopeed.py",
)

GopeedClient = client_module.GopeedClient
GopeedError = client_module.GopeedError
GopeedStopped = client_module.GopeedStopped
expected_landed_path = client_module.expected_landed_path
GopeedClientProtocol = protocol_module.GopeedClientProtocol

TOKEN = "SECRET-TOKEN-123"
BASE_URL = "http://gopeed:9999"


class FakeResponse:
    """requests.Response 的最小替身：status_code + json()。"""

    def __init__(self, status_code=200, payload=None, bad_json=False):
        self.status_code = status_code
        self._payload = payload
        self._bad_json = bad_json

    def json(self):
        if self._bad_json:
            raise ValueError("not json")
        return self._payload


class FakeTransport:
    """假 HTTP transport：记录每一次调用，按 handler 返回响应或抛错。"""

    def __init__(self, handler):
        self.handler = handler
        self.calls = []

    def __call__(self, method, url, **kwargs):
        self.calls.append({"method": method, "url": url, **kwargs})
        return self.handler(method, url, kwargs)


def _ok(data):
    return FakeResponse(200, {"code": 0, "data": data})


class GopeedClientTests(unittest.TestCase):
    def _client(self, handler, token=TOKEN):
        transport = FakeTransport(handler)
        client = GopeedClient(BASE_URL, token, timeout=5.0, request_fn=transport)
        return client, transport

    def _assert_token_never_leaked(self, *messages):
        """令牌不得出现在任何异常消息与任何一次日志调用里。"""
        for message in messages:
            self.assertNotIn(TOKEN, str(message))
        for call in MOCK_LOGGER.method_calls:
            self.assertNotIn(TOKEN, repr(call))

    def test_default_connections_is_zero_not_256(self):
        """连接数默认 0（沿用 Gopeed 服务端全局），绝不写 256。"""
        self.assertEqual(client_module.DEFAULT_CONNECTIONS, 0)

    def test_default_request_fn_is_requests_request(self):
        client = GopeedClient(BASE_URL, TOKEN)
        self.assertTrue(hasattr(client._request_fn, "__self__"))
        self.assertIsInstance(client._request_fn.__self__, requests.Session)

    def test_info_gets_version(self):
        client, transport = self._client(
            lambda method, url, kwargs: _ok({"version": "2.0.0"})
        )
        result = client.info()
        self.assertEqual(result, {"code": 0, "data": {"version": "2.0.0"}})
        self.assertEqual(len(transport.calls), 1)
        call = transport.calls[0]
        self.assertEqual(call["method"], "GET")
        self.assertEqual(call["url"], f"{BASE_URL}/api/v1/info")
        self.assertEqual(call["headers"]["X-Api-Token"], TOKEN)

    def test_resolve_returns_files_dict(self):
        files = [
            {"name": "剧 S01E01.mkv", "size": 100, "id": "f1"},
            {"name": "剧 S01E02.mkv", "size": 200, "id": "f2"},
        ]
        client, transport = self._client(
            lambda method, url, kwargs: _ok(
                {"name": "剧", "files": files}
            )
        )
        result = client.resolve("https://pan.quark.cn/s/abc")
        self.assertEqual(result, {"name": "剧", "files": files})
        call = transport.calls[0]
        self.assertEqual(call["method"], "POST")
        self.assertTrue(call["url"].endswith("/api/v1/resolve"))
        self.assertEqual(
            call["json"], {"req": {"url": "https://pan.quark.cn/s/abc"}}
        )

    def test_resolve_list_data_wrapped_as_files(self):
        client, _ = self._client(
            lambda method, url, kwargs: _ok([{"name": "a.mkv", "size": 1}])
        )
        self.assertEqual(
            client.resolve("https://pan.quark.cn/s/abc"),
            {"files": [{"name": "a.mkv", "size": 1}]},
        )

    def test_resolve_unwraps_gopeed_2_res_shape(self):
        """2.0.0 实测形状：data={id, res:{name,size,files}} → 归一化返回。"""
        files = [
            {"name": "1.mp4", "size": 100, "path": "剧 S01",
             "ctime": 1700000000,
             "req": {"url": "https://example.com/direct-1",
                     "extra": {"header": {"Referer": "https://pan.quark.cn/"}},
                     "labels": {"fid": "fid-1", "type": "file"}}},
            {"name": "2.mp4", "size": 200, "path": "剧 S01",
             "ctime": 1700000001,
             "req": {"url": "https://example.com/direct-2",
                     "extra": {"header": {}},
                     "labels": {"fid": "fid-2"}}},
        ]
        client, transport = self._client(
            lambda method, url, kwargs: _ok(
                {"id": "res-1",
                 "res": {"name": "剧 S01", "size": 300,
                         "range": False, "files": files}}
            )
        )
        result = client.resolve("https://pan.quark.cn/s/abc")
        self.assertEqual(result["id"], "res-1")
        self.assertEqual(result["name"], "剧 S01")
        self.assertEqual(result["size"], 300)
        self.assertEqual(len(result["files"]), 2)
        self.assertEqual(result["files"][0]["file_id"], "fid-1")
        self.assertEqual(result["files"][0]["id"], "fid-1")
        self.assertEqual(result["files"][0]["name"], "1.mp4")
        self.assertEqual(result["files"][1]["file_id"], "fid-2")
        # req 原样保留（直链回落用），但绝不进异常与日志。
        self.assertEqual(
            result["files"][0]["req"]["url"],
            "https://example.com/direct-1",
        )
        self._assert_token_never_leaked(result)

    def test_resolve_null_res_returns_empty_dict(self):
        """res 为空（扩展首次调用偶发）→ 空 dict，调用方当 transient 重试。"""
        client, _ = self._client(
            lambda method, url, kwargs: _ok({"id": "", "res": None})
        )
        self.assertEqual(client.resolve("https://pan.quark.cn/s/abc"), {})

    def test_resolve_uses_long_timeout(self):
        """resolve 单次调用超时 120 秒（实测 21–30 秒，默认 15 秒不够）。"""
        client, transport = self._client(
            lambda method, url, kwargs: _ok({"files": []})
        )
        client.resolve("https://pan.quark.cn/s/abc")
        self.assertEqual(transport.calls[0]["timeout"], 120.0)
        client.info()
        self.assertEqual(transport.calls[1]["timeout"], 5.0)

    def test_create_task_posts_path_name_and_select_files(self):
        client, transport = self._client(
            lambda method, url, kwargs: _ok("task-1")
        )
        task_id = client.create_task(
            "https://example.com/a.mkv",
            headers={"Referer": "https://pan.quark.cn/"},
            path="/downloads",
            name="剧 S01E01.mkv",
            select_files=[0, 2],
        )
        self.assertEqual(task_id, "task-1")
        body = transport.calls[0]["json"]
        self.assertEqual(body["req"]["url"], "https://example.com/a.mkv")
        self.assertEqual(
            body["req"]["extra"]["header"],
            {"Referer": "https://pan.quark.cn/"},
        )
        self.assertEqual(body["opts"]["path"], "/downloads")
        self.assertEqual(body["opts"]["name"], "剧 S01E01.mkv")
        self.assertEqual(body["opts"]["selectFiles"], [0, 2])
        # connections 默认 0：不写 opts.extra，沿用 Gopeed 服务端全局。
        self.assertNotIn("extra", body["opts"])

    def test_create_task_sends_connections_only_when_positive(self):
        client, transport = self._client(
            lambda method, url, kwargs: _ok("task-2")
        )
        client.create_task(
            "https://example.com/a.mkv",
            path="/downloads",
            name="a.mkv",
            connections=16,
        )
        body = transport.calls[0]["json"]
        self.assertEqual(body["opts"]["extra"], {"connections": 16})

    def test_create_task_without_task_id_raises(self):
        client, _ = self._client(lambda method, url, kwargs: _ok(""))
        with self.assertRaises(GopeedError) as context:
            client.create_task("https://example.com/a.mkv")
        self.assertIn("未返回任务 ID", str(context.exception))

    def test_create_task_by_share_selects_only_given_files(self):
        client, transport = self._client(
            lambda method, url, kwargs: _ok("task-3")
        )
        task_id = client.create_task_by_share(
            "https://pan.quark.cn/s/abc?pwd=1234",
            path="/downloads",
            name="剧",
            select_files=[1],
        )
        self.assertEqual(task_id, "task-3")
        body = transport.calls[0]["json"]
        self.assertEqual(body["req"]["url"], "https://pan.quark.cn/s/abc?pwd=1234")
        self.assertEqual(body["opts"]["selectFiles"], [1])
        self.assertEqual(body["opts"]["path"], "/downloads")
        self.assertNotIn("extra", body["opts"])

    def test_wait_until_done_polls_to_done(self):
        snapshots = [
            {"status": "running", "progress": {"downloaded": 100},
             "meta": {"res": {"size": 1000}}},
            {"status": "done", "progress": {"downloaded": 1000},
             "meta": {"res": {"size": 1000}}},
        ]
        state = {"index": 0}

        def handler(method, url, kwargs):
            snapshot = snapshots[min(state["index"], len(snapshots) - 1)]
            state["index"] += 1
            return _ok(snapshot)

        client, transport = self._client(handler)
        seen = []
        final = client.wait_until_done(
            "task-1",
            poll_interval=0.01,
            progress_callback=lambda done, total: seen.append((done, total)),
        )
        self.assertEqual(final["status"], "done")
        self.assertIn((1000, 1000), seen)
        self.assertTrue(
            all(call["url"].endswith("/api/v1/tasks/task-1")
                for call in transport.calls)
        )

    def test_wait_until_done_error_status_raises(self):
        client, _ = self._client(
            lambda method, url, kwargs: _ok({"status": "error"})
        )
        with self.assertRaises(GopeedError) as context:
            client.wait_until_done("task-1", poll_interval=0.01)
        self.assertIn("task-1", str(context.exception))

    def test_wait_until_done_timeout_raises(self):
        client, _ = self._client(
            lambda method, url, kwargs: _ok({"status": "running"})
        )
        with self.assertRaises(GopeedError) as context:
            client.wait_until_done("task-1", poll_interval=0.01, timeout=0.05)
        self.assertIn("超时", str(context.exception))

    def test_wait_until_done_stop_requested_raises_stopped(self):
        client, _ = self._client(
            lambda method, url, kwargs: _ok({"status": "running"})
        )
        with self.assertRaises(GopeedStopped):
            client.wait_until_done(
                "task-1", poll_interval=0.01, stop_requested=lambda: True
            )

    def test_unauthorized_401_raises_without_token(self):
        client, _ = self._client(
            lambda method, url, kwargs: FakeResponse(
                401, {"code": 1001, "msg": "unauthorized"}
            )
        )
        with self.assertRaises(GopeedError) as context:
            client.info()
        self.assertIn("401", str(context.exception))
        self._assert_token_never_leaked(context.exception)

    def test_http_500_raises_without_token(self):
        client, _ = self._client(
            lambda method, url, kwargs: FakeResponse(500, {})
        )
        with self.assertRaises(GopeedError) as context:
            client.info()
        self.assertIn("500", str(context.exception))
        self._assert_token_never_leaked(context.exception)

    def test_error_code_in_payload_raises(self):
        client, _ = self._client(
            lambda method, url, kwargs: FakeResponse(
                200, {"code": 1001, "msg": "unauthorized", "data": None}
            )
        )
        with self.assertRaises(GopeedError) as context:
            client.info()
        self.assertIn("1001", str(context.exception))
        self._assert_token_never_leaked(context.exception)

    def test_error_code_in_payload_includes_server_message(self):
        """错误码之外带上 Gopeed 的 msg：code 1000 的 msg 里写着
        “网盘空间不足”，只报错误码会让人误以为分享失效/链接不对。"""
        client, _ = self._client(
            lambda method, url, kwargs: FakeResponse(
                200,
                {
                    "code": 1000,
                    "msg": "提取失败，转存任务未生成有效直链。"
                    "可能原因：网盘空间不足、分享链接已失效",
                    "data": None,
                },
            )
        )
        with self.assertRaises(GopeedError) as context:
            client.info()
        self.assertIn("1000", str(context.exception))
        self.assertIn("空间不足", str(context.exception))
        self._assert_token_never_leaked(context.exception)

    def test_non_json_response_raises(self):
        client, _ = self._client(
            lambda method, url, kwargs: FakeResponse(200, bad_json=True)
        )
        with self.assertRaises(GopeedError) as context:
            client.info()
        self.assertIn("非 JSON", str(context.exception))
        self._assert_token_never_leaked(context.exception)

    def test_timeout_raises_without_token(self):
        def handler(method, url, kwargs):
            raise requests.exceptions.Timeout("timed out")

        client, _ = self._client(handler)
        with self.assertRaises(GopeedError) as context:
            client.info()
        self.assertIn("超时", str(context.exception))
        self._assert_token_never_leaked(context.exception)

    def test_connection_error_raises_without_token(self):
        def handler(method, url, kwargs):
            raise requests.exceptions.ConnectionError("refused")

        client, _ = self._client(handler)
        with self.assertRaises(GopeedError) as context:
            client.info()
        self.assertIn("连接 Gopeed 失败", str(context.exception))
        self._assert_token_never_leaked(context.exception)

    def test_empty_base_url_never_calls_transport(self):
        transport = FakeTransport(lambda method, url, kwargs: _ok({}))
        client = GopeedClient("", TOKEN, request_fn=transport)
        with self.assertRaises(GopeedError) as context:
            client.create_task("https://example.com/a.mkv")
        self.assertIn("地址未配置", str(context.exception))
        self.assertEqual(transport.calls, [])

    def test_expected_landed_path_joins_path_and_name(self):
        self.assertEqual(
            expected_landed_path("/downloads", "剧 S01E01.mkv"),
            "/downloads/剧 S01E01.mkv",
        )

    def test_client_satisfies_domain_protocol(self):
        """具体客户端满足 domain/gopeed.py 的协议（第 3 步可按协议依赖）。"""
        client, _ = self._client(lambda method, url, kwargs: _ok({}))
        self.assertIsInstance(client, GopeedClientProtocol)

    def test_delete_and_pause_task(self):
        client, transport = self._client(
            lambda method, url, kwargs: _ok(None)
        )
        client.pause_task("task-9")
        client.delete_task("task-9", force=True)
        self.assertEqual(transport.calls[0]["method"], "PUT")
        self.assertTrue(transport.calls[0]["url"].endswith("/tasks/task-9/pause"))
        self.assertEqual(transport.calls[1]["method"], "DELETE")
        self.assertTrue(
            transport.calls[1]["url"].endswith("/tasks/task-9?force=true")
        )

    def test_list_tasks_returns_data_tasks(self):
        client, _ = self._client(
            lambda method, url, kwargs: _ok(
                {"tasks": [{"id": "a"}, {"id": "b"}]}
            )
        )
        self.assertEqual(
            client.list_tasks(), [{"id": "a"}, {"id": "b"}]
        )


    def test_gopeed_client_does_not_use_environment_proxy(self):
        client = GopeedClient("http://gopeed:9999", "")
        self.assertIsNotNone(getattr(client, "_session", None))
        self.assertFalse(client._session.trust_env)


if __name__ == "__main__":
    unittest.main()
