"""3.8.0 链接直达转存端点 POST /transfer/share（任务 7）。

端点跳过搜索：入参分享链接，出参转存结果（成功/失败/目标路径）。
多顶层条目时每条各建一个任务，走已有确认路径（分享转存 +
find_file 校验）；等终态超时或 wait 为假时返回 pending + task_id，
前端轮询 GET /tasks。转存成功后整理钩子自动触发 CSX 整理台。

加载真实 v3 core/api/sync.py（plugin_env 占位依赖，与
test_manual_sync_media_identity.py 同款做法，路径改为 v3）；
TransferService 与分享服务全是替身，不碰真机、不碰 115。
"""

import ast
import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from plugin_env import (  # noqa: E402
    OwnerDelegator,
    load_module,
    register_mock,
    register_module,
)

REPO_ROOT = Path(__file__).resolve().parent.parent

register_module("app", package=True)
register_module("app.core", package=True)
register_mock("app.core.config", global_vars=MagicMock(), settings=MagicMock())
register_mock("app.core.metainfo")
register_module("app.db", package=True, SessionFactory=MagicMock())
register_mock("app.db.subscribe_oper")
register_module("app.log", logger=MagicMock())
register_module("app.schemas", package=True)
register_module("app.schemas.types", MediaType=MagicMock())
register_module("app.utils", package=True)
register_mock("app.utils.string")

_CACHE = {}


def _fake_cache(*args, **kwargs):
    return _CACHE


register_module("cloudsubscribex", package=True)
register_module(
    "cloudsubscribex.core",
    package=True,
    OwnerDelegator=OwnerDelegator,
    SearchCapability=MagicMock(),
    CloudDriveCapability=MagicMock(),
)
register_module("cloudsubscribex.core.cloud", CloudDriveCapability=MagicMock())
register_module(
    "cloudsubscribex.core.media",
    recognize_media=MagicMock(),
    tmdb_id_of=MagicMock(),
    media_identity=MagicMock(),
)
register_module("cloudsubscribex.search_core.matching", positive_ints=MagicMock())
register_module(
    "cloudsubscribex.search_core.types",
    normalize_resource_type=MagicMock(side_effect=lambda value, *a, **k: value),
    resource_type_from_text=MagicMock(side_effect=lambda value, *a, **k: "115"),
    resource_type_from_url=MagicMock(side_effect=lambda value, *a, **k: "115"),
    resource_type_name=MagicMock(side_effect=lambda value, *a, **k: str(value)),
)
register_module(
    "cloudsubscribex.utils.cache", create_platform_ttl_cache=_fake_cache
)

sync_module = load_module(
    "cloudsubscribex.core.api.sync",
    "plugins.v3/cloudsubscribex/core/api/sync.py",
)

SHARE_URL = "https://115.com/s/abcdefg"


class _FakeTransferService:
    """TransferService 替身：create 记调用、返回任务 id；get 按剧本回终态。"""

    ACTIVE = frozenset({"pending", "running", "stopping"})

    def __init__(self, outcomes=None):
        self._transfer_dir = "/Alist/影视/moviepilot/转存"
        self.create_calls = []
        self.get_calls = []
        self._counter = 0
        self._names = {}
        # outcomes: task_id -> dict（终态公开字典）；缺省为成功。
        self.outcomes = dict(outcomes or {})
        self.default_outcome = {
            "status": "success", "method": "share",
            "result_file_name": "", "result_file_size": 100,
            "error": "", "message": "已转存到 115 转存目录",
        }

    def create(self, source_key, file_info=None, share_url="",
               target_key="115", save_path=None, target_name="", **kwargs):
        self._counter += 1
        task_id = f"cross:fake{self._counter}"
        self._names[task_id] = target_name
        self.create_calls.append({
            "source_key": source_key, "file_info": dict(file_info or {}),
            "share_url": share_url, "target_key": target_key,
            "save_path": save_path, "target_name": target_name,
        })
        return task_id

    def get(self, task_id):
        self.get_calls.append(task_id)
        outcome = dict(self.outcomes.get(
            task_id, self.default_outcome,
        ))
        if not outcome.get("result_file_name"):
            outcome["result_file_name"] = self._names.get(task_id) or "剧集.mkv"
        return outcome


class _FakeShareService:
    """115 分享服务替身：list_share_files 按剧本回顶层条目。"""

    def __init__(self, entries):
        self.entries = list(entries)
        self.calls = []

    def list_share_files(self, share_url, max_depth=3, **kwargs):
        self.calls.append((share_url, max_depth))
        return [dict(entry) for entry in self.entries]


def _entry(name, file_id="f1", size=100, is_dir=False):
    return {
        "id": file_id, "name": name, "size": size, "is_dir": is_dir,
        "sha1": "", "md5": "",
    }


class TransferShareEndpointTests(unittest.TestCase):
    def setUp(self):
        _CACHE.clear()
        self.service = _FakeTransferService()
        self.share = _FakeShareService([_entry("剧集.mkv")])
        self.plugin = SimpleNamespace(
            _transfer_service=self.service,
            _get_115_share_transfer=lambda: self.share,
        )
        self.owner = SimpleNamespace(_plugin=self.plugin)
        self.api = sync_module.SyncApi(self.owner)

    def _call(self, **payload):
        return self.api.api_vue_transfer_share(payload)

    def test_missing_share_url(self):
        result = self._call()
        self.assertFalse(result["success"])
        self.assertIn("缺少分享链接", result["message"])

    def test_bad_scheme_rejected(self):
        result = self._call(share_url="115.com/s/abcdefg")
        self.assertFalse(result["success"])
        self.assertIn("格式错误", result["message"])

    def test_service_not_ready(self):
        self.plugin._transfer_service = None
        result = self._call(share_url=SHARE_URL)
        self.assertFalse(result["success"])
        self.assertIn("转存服务未就绪", result["message"])

    def test_share_service_not_ready(self):
        self.plugin._get_115_share_transfer = lambda: None
        result = self._call(share_url=SHARE_URL)
        self.assertFalse(result["success"])
        self.assertIn("分享转存服务未就绪", result["message"])

    def test_empty_listing_rejected(self):
        self.share.entries = []
        result = self._call(share_url=SHARE_URL)
        self.assertFalse(result["success"])
        self.assertIn("无法读取分享内容", result["message"])
        self.assertEqual(self.service.create_calls, [])

    def test_single_file_wait_returns_result(self):
        result = self._call(share_url=SHARE_URL, wait=True)
        self.assertTrue(result["success"], result)
        data = result["data"]
        self.assertEqual(data["status"], "success")
        self.assertEqual(data["target_path"], "/Alist/影视/moviepilot/转存")
        self.assertEqual(data["transferred"], ["剧集.mkv"])
        self.assertEqual(len(data["task_ids"]), 1)
        call = self.service.create_calls[0]
        self.assertEqual(call["source_key"], "115")
        self.assertEqual(call["share_url"], SHARE_URL)
        self.assertEqual(call["target_name"], "剧集.mkv")
        self.assertEqual(call["file_info"]["id"], "f1")

    def test_target_name_override_single_entry(self):
        result = self._call(
            share_url=SHARE_URL, target_name="改名后.mkv", wait=True,
        )
        self.assertTrue(result["success"], result)
        self.assertEqual(
            self.service.create_calls[0]["target_name"], "改名后.mkv",
        )

    def test_multi_entries_create_one_task_each(self):
        self.share.entries = [
            _entry("第一集.mkv", "f1"),
            _entry("第二集.mkv", "f2"),
        ]
        result = self._call(share_url=SHARE_URL, wait=True)
        self.assertTrue(result["success"], result)
        self.assertEqual(len(self.service.create_calls), 2)
        self.assertEqual(
            [c["target_name"] for c in self.service.create_calls],
            ["第一集.mkv", "第二集.mkv"],
        )
        self.assertEqual(
            result["data"]["transferred"], ["第一集.mkv", "第二集.mkv"],
        )

    def test_save_path_override(self):
        result = self._call(
            share_url=SHARE_URL, save_path="/Alist/影视/moviepilot/转存/剧集",
            wait=True,
        )
        self.assertTrue(result["success"], result)
        self.assertEqual(
            result["data"]["target_path"],
            "/Alist/影视/moviepilot/转存/剧集",
        )
        self.assertEqual(
            self.service.create_calls[0]["save_path"],
            "/Alist/影视/moviepilot/转存/剧集",
        )

    def test_no_wait_returns_pending_without_polling(self):
        result = self._call(share_url=SHARE_URL)
        self.assertTrue(result["success"], result)
        self.assertEqual(result["data"]["status"], "pending")
        self.assertEqual(len(result["data"]["task_ids"]), 1)
        self.assertEqual(self.service.get_calls, [])

    def test_wait_timeout_returns_pending(self):
        self.service.outcomes = {
            "cross:fake1": {"status": "running", "method": "", "error": ""},
        }
        result = self._call(share_url=SHARE_URL, wait=True, wait_seconds=5)
        self.assertTrue(result["success"], result)
        self.assertEqual(result["data"]["status"], "pending")
        self.assertEqual(len(result["data"]["task_ids"]), 1)
        self.assertIn("任务中心", result["message"])

    def test_failed_task_reported(self):
        self.service.outcomes = {
            "cross:fake1": {
                "status": "failed", "method": "",
                "error": "115 分享转存失败", "message": "",
            },
        }
        result = self._call(share_url=SHARE_URL, wait=True)
        self.assertFalse(result["success"], result)
        self.assertEqual(result["data"]["status"], "failed")
        self.assertEqual(result["data"]["transferred"], [])
        self.assertIn(
            "115 分享转存失败", result["data"]["results"][0]["error"],
        )

    def test_duplicate_click_blocked(self):
        first = self._call(share_url=SHARE_URL, wait=True)
        self.assertTrue(first["success"], first)
        second = self._call(share_url=SHARE_URL, wait=True)
        self.assertTrue(second["success"], second)
        self.assertIn("请勿重复点击", second["message"])
        self.assertEqual(len(self.service.create_calls), 1)


class TransferShareRegistrationTests(unittest.TestCase):
    """注册表对照：POST /transfer/share 指向 SyncApi 的新方法。"""

    def test_endpoint_registered(self):
        source = (REPO_ROOT / "plugins.v3" / "cloudsubscribex" / "core"
                  / "api" / "registration.py").read_text()
        self.assertIn('"/transfer/share"', source)
        self.assertIn("self.api_vue_transfer_share", source)

    def test_handler_defined_on_sync_api(self):
        source = (REPO_ROOT / "plugins.v3" / "cloudsubscribex" / "core"
                  / "api" / "sync.py").read_text()
        tree = ast.parse(source)
        method_names = {
            node.name
            for node in ast.walk(tree)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        }
        self.assertIn("api_vue_transfer_share", method_names)
        self.assertIn("_do_api_vue_transfer_share", method_names)


if __name__ == "__main__":
    unittest.main()
