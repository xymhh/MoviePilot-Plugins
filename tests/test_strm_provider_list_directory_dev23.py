"""dev.23 修复 D(d)：provider 回退路径 fs_files 单页 limit 1150 无分页。

- 单页只拉 1150 条：超大目录后面的文件悄悄丢了，遍历看起来干净；
- 失败返回 []：上层无法区分空目录与失败，适配器包成 checked=True。

修法：回退路径优先走 ``p115client.tool.fs_files.fs_files_iter``
（storage 的 ``_list_dir_raw`` 同款，自带分页）；拿不到时按 offset
手动翻页；失败抛错而不是 return []，让上层能计 errors。

本文件先写测试、后修代码：写完先在旧代码上跑，分页与抛错用例
必须失败，修完再通过。加载块复用 test_driver_p115_phase_a 的
FakeP115Client / _make_driver。
"""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__))))

from test_driver_p115_phase_a import (  # noqa: E402
    FakeP115Client,
    _make_driver,
    _raw_file_item,
)

PROVIDER_MOD = sys.modules["cloudsubscribex.driver.p115.provider"]


class PaginatingFakeClient(FakeP115Client):
    """按 offset/limit 切片的 fs_files（贴近真实 115 分页语义）。"""

    def fs_files(self, payload=None, **kwargs):
        self._record("fs_files", payload)
        if isinstance(payload, dict):
            cid = int(payload.get("cid") or 0)
            offset = int(payload.get("offset") or 0)
            limit = int(payload.get("limit") or 1150)
        elif payload is None:
            cid, offset, limit = 0, 0, 1150
        else:
            cid, offset, limit = int(payload), 0, 1150
        items = list(self.dir_listings.get(cid, []))
        page = items[offset:offset + limit]
        return {"state": True, "data": page, "count": len(items),
                "offset": offset}


class FailingPageFakeClient(PaginatingFakeClient):
    """第二页起抛错：模拟翻页中途接口失败。"""

    def fs_files(self, payload=None, **kwargs):
        offset = 0
        if isinstance(payload, dict):
            offset = int(payload.get("offset") or 0)
        if offset >= 1150:
            self._record("fs_files", payload)
            raise RuntimeError("115 接口 500（第二页）")
        return super().fs_files(payload, **kwargs)


def _provider_with_client(fake_client):
    driver = _make_driver(fake_client)
    provider = driver.provider
    # 只测回退路径：storage 自带分页，不走这里。
    provider.storage = None
    return provider


class ProviderListDirectoryTests(unittest.TestCase):
    """(d) 回退路径分页拉全 + 失败抛错。"""

    def test_big_directory_paginated_fully(self):
        # 2300 条的目录：旧代码单页只拿前 1150 条，后 1150 条悄悄丢了。
        fake = PaginatingFakeClient()
        fake.dir_listings[123] = [
            _raw_file_item(1000 + i, f"片{i:04d}.mkv", 1024)
            for i in range(2300)
        ]
        provider = _provider_with_client(fake)
        items = provider.list_directory(123)
        self.assertEqual(len(items), 2300, "超大目录必须分页拉全")
        names = {item["name"] for item in items}
        self.assertIn("片0000.mkv", names)
        self.assertIn("片2299.mkv", names)

    def test_second_page_failure_raises_not_empty(self):
        # 翻页中途失败：旧代码吞掉异常返回 []（或只返回第一页），
        # 上层以为是空目录；修完必须抛错，让上层计 errors。
        fake = FailingPageFakeClient()
        fake.dir_listings[123] = [
            _raw_file_item(1000 + i, f"片{i:04d}.mkv", 1024)
            for i in range(2300)
        ]
        provider = _provider_with_client(fake)
        with self.assertRaises(Exception):
            provider.list_directory(123)

    def test_first_page_failure_raises_not_empty(self):
        fake = FakeP115Client()
        fake.raise_on["fs_files"] = RuntimeError("115 接口 500")
        provider = _provider_with_client(fake)
        with self.assertRaises(Exception):
            provider.list_directory(123)

    def test_no_client_raises_not_empty(self):
        # 客户端未就绪：旧代码返回 []（调用方以为是空目录）；
        # 修完抛错，调用方按失败处理。
        provider = _provider_with_client(FakeP115Client())
        provider.client = None
        with self.assertRaises(Exception):
            provider.list_directory(123)

    def test_small_directory_still_works(self):
        # 小目录（不足一页）：行为不变，一次拿全。
        fake = PaginatingFakeClient()
        fake.dir_listings[123] = [
            _raw_file_item(1000 + i, f"片{i:02d}.mkv", 1024)
            for i in range(5)
        ]
        provider = _provider_with_client(fake)
        items = provider.list_directory(123)
        self.assertEqual(len(items), 5)
        self.assertEqual(
            [item["name"] for item in items],
            [f"片{i:02d}.mkv" for i in range(5)])

    def test_empty_directory_returns_empty_list(self):
        # 真空目录仍返回 []（不是失败）：[] 本身没错，错的是失败也返回 []。
        fake = PaginatingFakeClient()
        fake.dir_listings[123] = []
        provider = _provider_with_client(fake)
        self.assertEqual(provider.list_directory(123), [])


if __name__ == "__main__":
    unittest.main()
