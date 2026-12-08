"""Gopeed 多分享端点 POST /transfer/quark-shares（Copaw 复审阻断 1）。

端点是 download_shares() 的生产调用方：手动贴多个夸克分享链接，
resolve 全部分享 → 按 tmdbid 拆包选集 → 落盘路径逐个交给现有
trigger_mp_organize 链。加载真实 v3 core/api/sync.py（plugin_env
占位依赖，与 test_csx_transfer_share_3_8_0.py 同款做法）；
TransferService / Gopeed 服务 / MP 整理全是替身，不碰真机、不碰 115。
"""

import os
import sys
import time
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from plugin_env import (  # noqa: E402
    OwnerDelegator,
    load_module,
    register_mock,
    register_module,
)

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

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

SHARE_4K = "https://pan.quark.cn/s/aaaa"
SHARE_1080P = "https://pan.quark.cn/s/bbbb"


class _FakeGopeedService:
    """Gopeed 服务替身：download_shares 按剧本回落盘路径或抛错。"""

    def __init__(self, landed=None, unrecognized=None, specials=None,
                 error=None):
        self.landed = list(landed or [])
        self.unrecognized = list(unrecognized or [])
        self.specials = list(specials or [])
        self.error = error
        self.calls = []

    def download_shares(self, share_urls, tmdbid=None, **kwargs):
        self.calls.append({
            "share_urls": list(share_urls), "tmdbid": tmdbid,
        })
        if self.error is not None:
            raise self.error
        return {
            "landed": list(self.landed),
            "unrecognized": list(self.unrecognized),
            "specials": list(self.specials),
        }


class _FakeBuiltinDownloader:
    """内置夸克下载器替身：没有 download_shares，端点应拒绝。"""


class _FakeMpOrganize:
    """MP 整理触发替身：记调用，按剧本接受或拒绝。"""

    def __init__(self, accept=True):
        self.accept = accept
        self.calls = []

    def trigger_mp_organize(self, save_dir, file_name, mediainfo=None,
                            media=None, season=None):
        self.calls.append({
            "save_dir": save_dir, "file_name": file_name, "media": media,
        })
        if self.accept:
            return True, {"reason": "ok"}
        return False, {"reason": "disabled", "message": "MP 整理已关闭"}


class _FakeTransferService:
    """TransferService 替身：只提供 get_downloader。"""

    def __init__(self, downloader):
        self._downloader = downloader

    def get_downloader(self, source_key):
        if str(source_key or "").strip().lower() == "quark":
            return self._downloader
        return None


class QuarkSharesEndpointTests(unittest.TestCase):
    def setUp(self):
        _CACHE.clear()
        self.gopeed = _FakeGopeedService(landed=[
            "/downloads/测试剧 S01E01.mkv",
            "/downloads/测试剧 S01E02.mkv",
        ])
        self.mp_organize = _FakeMpOrganize()
        self.service = _FakeTransferService(self.gopeed)
        self.notifications = []
        self.plugin = SimpleNamespace(
            _transfer_service=self.service,
            _sync_handler=SimpleNamespace(mp_organize=self.mp_organize),
            _notification_type="plugin",
            post_message=lambda **kwargs: self.notifications.append(kwargs),
        )
        self.owner = SimpleNamespace(_plugin=self.plugin)
        self.api = sync_module.SyncApi(self.owner)

    def _call(self, **payload):
        return self.api.api_vue_transfer_quark_shares(payload)

    def _wait_for_organize(self, timeout=2.0):
        deadline = time.time() + timeout
        while time.time() < deadline:
            if len(self.mp_organize.calls) >= 2:
                return True
            time.sleep(0.05)
        return len(self.mp_organize.calls) >= 2

    def test_missing_share_urls(self):
        result = self._call()
        self.assertFalse(result["success"])
        self.assertIn("缺少分享链接", result["message"])

    def test_non_quark_url_rejected(self):
        result = self._call(share_urls=["https://pan.baidu.com/s/abc"])
        self.assertFalse(result["success"])
        self.assertIn("不是夸克分享链接", result["message"])

    def test_gopeed_not_enabled(self):
        self.service = _FakeTransferService(_FakeBuiltinDownloader())
        self.plugin._transfer_service = self.service
        result = self._call(share_urls=[SHARE_4K])
        self.assertFalse(result["success"])
        self.assertIn("Gopeed 未启用", result["message"])
        self.assertEqual(self.gopeed.calls, [])

    def test_wait_returns_landed_and_organized(self):
        result = self._call(
            share_urls=[SHARE_4K, SHARE_1080P], tmdbid=123, wait=True,
        )
        self.assertTrue(result["success"], result)
        data = result["data"]
        self.assertEqual(data["status"], "success")
        self.assertEqual(data["landed"], [
            "/downloads/测试剧 S01E01.mkv",
            "/downloads/测试剧 S01E02.mkv",
        ])
        # download_shares 只调一次，两个分享一次传进去（不是逐个调）。
        self.assertEqual(len(self.gopeed.calls), 1)
        self.assertEqual(
            self.gopeed.calls[0]["share_urls"], [SHARE_4K, SHARE_1080P]
        )
        self.assertEqual(self.gopeed.calls[0]["tmdbid"], 123)
        # 落盘路径逐个交 trigger_mp_organize（父目录 + 文件名 + 媒体身份）。
        self.assertEqual(len(self.mp_organize.calls), 2)
        self.assertEqual(self.mp_organize.calls[0], {
            "save_dir": "/downloads",
            "file_name": "测试剧 S01E01.mkv",
            "media": {"tmdb_id": 123},
        })
        self.assertEqual(
            [row["status"] for row in data["organized"]],
            ["success", "success"],
        )
        self.assertEqual(len(self.notifications), 1)
        self.assertIn("下载完成", self.notifications[0]["title"])

    def test_no_wait_returns_started_and_organizes_in_background(self):
        result = self._call(share_urls=[SHARE_4K])
        self.assertTrue(result["success"], result)
        self.assertEqual(result["data"]["status"], "started")
        self.assertTrue(self._wait_for_organize())
        self.assertEqual(len(self.mp_organize.calls), 2)

    def test_duplicate_submit_blocked(self):
        first = self._call(share_urls=[SHARE_4K])
        self.assertTrue(first["success"], first)
        second = self._call(share_urls=[SHARE_4K])
        self.assertTrue(second["success"])
        self.assertIn("已在处理中", second["message"])
        self.assertTrue(self._wait_for_organize())
        self.assertEqual(len(self.gopeed.calls), 1)

    def test_organize_unavailable_skips(self):
        self.plugin._sync_handler = None
        result = self._call(share_urls=[SHARE_4K], wait=True)
        self.assertFalse(result["success"], result)
        self.assertEqual(
            [row["status"] for row in result["data"]["organized"]],
            ["skipped", "skipped"],
        )
        self.assertIn("手动整理", result["data"]["organized"][0]["error"])

    def test_download_failure_reports_error(self):
        self.gopeed.error = RuntimeError("Gopeed 挂了")
        result = self._call(share_urls=[SHARE_4K], wait=True)
        self.assertFalse(result["success"], result)
        self.assertIn("Gopeed 挂了", result["message"])
        self.assertEqual(result["data"]["status"], "failed")
        self.assertEqual(len(self.notifications), 1)
        self.assertIn("下载失败", self.notifications[0]["title"])


if __name__ == "__main__":
    unittest.main()
