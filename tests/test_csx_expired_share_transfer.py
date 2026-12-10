"""过期 115 分享链接点下载要有明确提示（3.9.15-dev.11）。

Howard 2026-12-08 23:18 报：一个已失效的 115 分享点了下载直接报错，
报错里看不出是链接过期。根因：drive/p115/share.py 的 _do_transfer
只把 115 的失败写进日志就返回 False，transfer_engine/service.py 的
_run_115_source 一律报“115 分享转存失败”，过期、无效、网络问题全一个样。

修复：_do_transfer 把 115 返回的失败原因分类记下来（过期/取消/删除/
无效 → 链接已失效），_run_115_source 在转存失败时读这个标记，链接
已失效就报“分享链接已失效，请重新搜索”，其余仍报通用文案；成功行为
不动。本文件只加载真实 share.py 与 transfer_engine/service.py（依赖
打桩），用假 provider 返回过期错误；不碰真机、不碰 115、不用真 cookie。
"""

import os
import sys
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from plugin_env import (  # noqa: E402
    load_module,
    register_mock,
    register_module,
)

REPO_ROOT = Path(__file__).resolve().parent.parent

register_module("app", package=True)
register_module("app.log", logger=MagicMock())
register_mock("p115client")
register_module("p115client.tool", package=True)
register_module(
    "p115client.tool.iterdir",
    share_iterdir=lambda *args, **kwargs: [],
)
register_module(
    "p115client.util",
    share_extract_payload=lambda url: {
        "share_code": "abc123",
        "receive_code": "xyz9",
    },
)
register_module("cloudsubscribex", package=True)
register_module("cloudsubscribex.drive", package=True)
register_module(
    "cloudsubscribex.drive.common",
    DRIVE_RETRY_EXCEPTIONS=(TimeoutError, ConnectionError),
)
register_module("cloudsubscribex.downloader", package=True)
register_module(
    "cloudsubscribex.downloader.download",
    _SpeedSampler=object,
)
register_module("cloudsubscribex.transfer_engine", package=True)

load_module("cloudsubscribex.domain.cloud", "plugins.v3/cloudsubscribex/domain/cloud.py")
load_module(
    "cloudsubscribex.domain.delegation",
    "plugins.v3/cloudsubscribex/domain/delegation.py",
)
load_module(
    "cloudsubscribex.downloader.base",
    "plugins.v3/cloudsubscribex/downloader/base.py",
)
load_module(
    "cloudsubscribex.transfer_engine.backpressure",
    "plugins.v3/cloudsubscribex/transfer_engine/backpressure.py",
)
load_module(
    "cloudsubscribex.transfer_engine.hooks",
    "plugins.v3/cloudsubscribex/transfer_engine/hooks.py",
)
share_module = load_module(
    "cloudsubscribex.drive.p115.share",
    "plugins.v3/cloudsubscribex/drive/p115/share.py",
)
service_module = load_module(
    "cloudsubscribex.transfer_engine.service",
    "plugins.v3/cloudsubscribex/transfer_engine/service.py",
)

ShareService = share_module.ShareService
is_share_dead_error = share_module.is_share_dead_error
TransferService = service_module.TransferService

SHARE_URL = "https://115.com/s/abc123#xyz9"
SAVE_PATH = "/Alist/影视/moviepilot/转存"


def _fake_provider(receive_response):
    """假 115 驱动 provider：share_receive 只返回给定的响应。"""
    provider = SimpleNamespace()
    provider.share_receive = MagicMock(return_value=dict(receive_response))
    provider.find_file = MagicMock(
        return_value={"id": "9", "name": "x.mkv", "size": 100, "sha1": ""}
    )
    return provider


def _make_share(receive_response):
    """真实 ShareService + 假 provider；owner 上只补服务要用的属性。"""
    owner = SimpleNamespace(
        DEFAULT_MAX_RETRIES=1,
        client=object(),
        is_offline_url=lambda url: False,
        get_pid_by_path=lambda path, mkdir=False: 123,
        find_file=lambda *args, **kwargs: None,
        rename_file_by_sha1=lambda *args, **kwargs: False,
        _share_info_cache={},
        _share_cache_lock=threading.Lock(),
    )
    owner.get_driver_provider = lambda: _fake_provider(receive_response)
    return ShareService(owner)


def _make_service(share):
    """真实 TransferService，只接假分享服务；下载目录用 /tmp。"""
    service = TransferService(
        share_transfer_115=share,
        download_dir="/tmp/csx-expired-share-test",
    )
    service._find_target = lambda *args, **kwargs: None
    return service


def _make_task():
    return {
        "stop_event": threading.Event(),
        "source_file": {"id": "123", "name": "x.mkv", "size": 100},
        "share_url": SHARE_URL,
        "total": 100,
    }


class TestIsShareDeadError(unittest.TestCase):
    def test_expired_messages(self):
        self.assertTrue(is_share_dead_error("分享已过期"))
        self.assertTrue(is_share_dead_error("Share link expired"))
        self.assertTrue(is_share_dead_error({"error": "分享已失效"}))

    def test_gone_messages(self):
        self.assertTrue(is_share_dead_error("分享已被取消"))
        self.assertTrue(is_share_dead_error("文件不存在"))
        self.assertTrue(is_share_dead_error("该分享已删除"))

    def test_other_errors_are_not_dead(self):
        self.assertFalse(is_share_dead_error("网络异常"))
        self.assertFalse(is_share_dead_error("115 分享转存失败"))
        self.assertFalse(is_share_dead_error("文件已存在"))
        self.assertFalse(is_share_dead_error(""))
        self.assertFalse(is_share_dead_error(None))


class TestDoTransferRecordsExpired(unittest.TestCase):
    def test_expired_response_records_flag(self):
        share = _make_share(
            {"state": False, "error": "分享已过期", "errno": 4100013}
        )
        ok = share._do_transfer(
            share_code="abc123", receive_code="xyz9",
            file_id="123", parent_id=123, save_path=SAVE_PATH,
        )
        self.assertFalse(ok)
        self.assertTrue(share.last_transfer_error["expired"])
        self.assertEqual(share.last_transfer_error["code"], 4100013)

    def test_generic_response_not_expired(self):
        share = _make_share(
            {"state": False, "error": "网络异常", "errno": 500}
        )
        ok = share._do_transfer(
            share_code="abc123", receive_code="xyz9",
            file_id="123", parent_id=123, save_path=SAVE_PATH,
        )
        self.assertFalse(ok)
        self.assertFalse(share.last_transfer_error["expired"])

    def test_success_clears_flag(self):
        share = _make_share({"state": True})
        ok = share._do_transfer(
            share_code="abc123", receive_code="xyz9",
            file_id="123", parent_id=123, save_path=SAVE_PATH,
        )
        self.assertTrue(ok)
        self.assertEqual(share.last_transfer_error, {})


class TestRun115SourceExpiredMessage(unittest.TestCase):
    def test_expired_share_says_link_dead(self):
        share = _make_share(
            {"state": False, "error": "分享已过期", "errno": 4100013}
        )
        service = _make_service(share)
        with self.assertRaisesRegex(RuntimeError, "分享链接已失效"):
            service._run_115_source(
                "t1", _make_task(), driver=None,
                provider=_fake_provider({"state": True}),
                target_path=SAVE_PATH, target_name="",
                download_only=False,
            )

    def test_generic_failure_keeps_old_message(self):
        share = _make_share(
            {"state": False, "error": "网络异常", "errno": 500}
        )
        service = _make_service(share)
        with self.assertRaisesRegex(RuntimeError, "115 分享转存失败"):
            service._run_115_source(
                "t1", _make_task(), driver=None,
                provider=_fake_provider({"state": True}),
                target_path=SAVE_PATH, target_name="",
                download_only=False,
            )

    def test_success_path_unchanged(self):
        share = _make_share({"state": True})
        service = _make_service(share)
        # 成功不抛错：转存成功后按目标名复核到文件即记成功。
        service._run_115_source(
            "t1", _make_task(), driver=None,
            provider=_fake_provider({"state": True}),
            target_path=SAVE_PATH, target_name="",
            download_only=False,
        )


if __name__ == "__main__":
    unittest.main()
