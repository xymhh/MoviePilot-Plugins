"""3.7.8：P115DiskX 完整移植的锁定测试。

覆盖清单（对照 cs378-inventory.md）：

* 直接查询：``get_id_to_path`` 只调一次拿 id 再 ``get_attr``；
  ``KeyError`` 时 ``refresh=True`` 再查；命中写正缓存。
* u115 降级：直查失败后降级命中返回且写缓存；双失败抛
  ``StorageQueryError``；u115 不可用（import 失败）时同样抛错不吞错。
* 黑名单：10 秒窗口 3 次不存在进黑名单 15 秒（黑名单内直接返 None
  不发请求）；成功清失败记录。
* get_pid 回退链：缓存命中、app→web 回退、双失败 -1、根 0、
  pid==0 建目录、异常时 get_item 兜底。
* list 降级、move/copy/delete/rename 的 web/app 交替（计数器翻转）、
  delete 的 u115 降级。
* 3.1.9 保证：上传后核对大小为 0 不报成功；严格查询无法确认时抛错、
  绝不认不存在；上传/移动/复制后现场核对目标存在与大小。
* 续传行为锁定：跨次续传已砍——旧 upload_id 的残留状态不得复用，
  每次上传都全新 init、全部分片重传、complete 里不得有旧 etag。
* 限速/缓存：正缓存命中不发请求；DriveRateLimiter pacing 仍在。

全部用 FakeP115Client + FakeStorageChain，不发真实网络请求。
直接查询与 u115 链均经 storage 模块的惰性入口打桩
（``_p115_get_id_to_path`` / ``_p115_get_attr`` /
``_get_storage_chain``），用例结束自动恢复。
"""

from __future__ import annotations

import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__))))

from test_driver_p115_phase_a import (  # noqa: E402
    MODS,
    FakeP115Client,
    _direct_query_fns,
    _install_direct_query,
    _make_driver,
    _raw_file_item,
)

STORAGE_MOD = MODS["storage"]


class FakeStorageChain:
    """MP StorageChain 替身：u115 降级用。"""

    def __init__(self, items=None, list_items=None, delete_ok=True,
                 raise_on=None):
        self.items = dict(items or {})  # path -> FileItem-like
        self.list_items = list(list_items or [])
        self.delete_ok = delete_ok
        self.raise_on = dict(raise_on or {})
        self.calls = []

    def get_file_item(self, storage=None, path=None):
        self.calls.append(("get_file_item", storage, str(path)))
        if "get_file_item" in self.raise_on:
            raise self.raise_on["get_file_item"]
        return self.items.get(str(path))

    def list_files(self, fileitem=None, recursion=False):
        self.calls.append(("list_files", getattr(fileitem, "path", None)))
        if "list_files" in self.raise_on:
            raise self.raise_on["list_files"]
        return list(self.list_items)

    def delete_file(self, fileitem=None):
        self.calls.append(("delete_file", getattr(fileitem, "path", None)))
        if "delete_file" in self.raise_on:
            raise self.raise_on["delete_file"]
        return self.delete_ok


class _RaisingGetIdClient(FakeP115Client):
    """fs_dir_getid* 按预设失败（get_pid 回退链用）。"""

    def __init__(self, fail_app=False, fail_web=False, app_cid=0):
        super().__init__()
        self.fail_app = fail_app
        self.fail_web = fail_web
        self.app_cid = app_cid

    def fs_dir_getid_app(self, payload, **kwargs):
        self._record("fs_dir_getid_app", payload)
        if self.fail_app:
            raise RuntimeError("app 接口 405")
        return self._ok({"cid": self.app_cid})

    def fs_dir_getid(self, payload, **kwargs):
        # 不在这里记调用：super().fs_dir_getid 会记一次，避免双倍计数。
        if self.fail_web:
            self._record("fs_dir_getid", payload)
            raise RuntimeError("web 接口 405")
        return super().fs_dir_getid(payload, **kwargs)


class _ZeroPidClient(FakeP115Client):
    """getid 返回 cid 0（触发建目录分支）。"""

    def fs_dir_getid_app(self, payload, **kwargs):
        self._record("fs_dir_getid_app", payload)
        return self._ok({"cid": 0})

    def fs_makedirs_app(self, path, pid=0, **kwargs):
        self._record("fs_makedirs_app", path, pid=pid)
        return self._ok({"cid": 777})


class _CopyAppendingClient(FakeP115Client):
    """fs_copy(_app) 后把新条目追加进目标目录列表。"""

    def __init__(self, new_item=None, target_cid=10):
        super().__init__()
        self.new_item = new_item
        self.target_cid = target_cid

    def fs_copy(self, payload, pid=0, **kwargs):
        out = super().fs_copy(payload, pid=pid, **kwargs)
        self._append_new()
        return out

    def fs_copy_app(self, payload, pid=0, **kwargs):
        out = super().fs_copy_app(payload, pid=pid, **kwargs)
        self._append_new()
        return out

    def _append_new(self):
        if self.new_item is not None:
            self.dir_listings.setdefault(self.target_cid, []).append(self.new_item)


class _FakeUploadService:
    """UploadService 替身：永远报成功（大小核对由 storage 层做）。"""

    def upload_file(self, local_path, save_path):
        return {
            "success": True, "file_id": "555", "reused": False,
            "bytes_uploaded": 0, "error": "", "engine": "fake",
            "verified": True,
        }


def _u115_file_item(path, fileid, size, is_dir=False):
    """FakeStorageChain 返回的 u115 文件项（SimpleNamespace 形态）。"""
    return SimpleNamespace(
        storage="u115", fileid=str(fileid),
        parent_fileid=None,
        name=Path(path).name, basename=Path(path).stem,
        extension=Path(path).suffix[1:] if not is_dir else None,
        type="dir" if is_dir else "file",
        path=path, size=size, modify_time=1700000000, pickcode="pc-u115",
    )


class _PortTestBase(unittest.TestCase):
    """建 storage + 接直接查询 fake 的公共帮手。"""

    def _driver(self, fake=None, **config):
        fake = fake or FakeP115Client()
        driver = _make_driver(fake, **config)
        return driver, fake

    def _storage(self, fake=None):
        driver, fake = self._driver(fake)
        return driver.storage, fake

    def _patch_query(self, storage, fake):
        """直接查询接到 fake 的 listings（用例结束自动恢复）。"""
        _install_direct_query(self, STORAGE_MOD, fake)

    def _patch_chain(self, chain_or_error):
        """u115 链打桩：传 FakeStorageChain 实例，或传异常类/实例表示不可用。"""
        if isinstance(chain_or_error, Exception) or (
            isinstance(chain_or_error, type)
            and issubclass(chain_or_error, Exception)
        ):
            def _raise():
                raise chain_or_error
            patcher = mock.patch.object(STORAGE_MOD, "_get_storage_chain", _raise)
        else:
            patcher = mock.patch.object(
                STORAGE_MOD, "_get_storage_chain",
                lambda: chain_or_error,
            )
        patcher.start()
        self.addCleanup(patcher.stop)

    def _media_storage(self, listings=None, dir_ids=None):
        """媒体库目录 cid 10 的 storage（listings 为 /媒体库 下的条目）。"""
        fake = FakeP115Client()
        fake.dir_ids.update({"/媒体库": 10, **(dir_ids or {})})
        fake.dir_listings[10] = list(listings or [])
        storage, _ = self._storage(fake)
        self._patch_query(storage, fake)
        return storage, fake


class TestDirectQuery(_PortTestBase):
    def test_query_calls_get_id_to_path_once_then_get_attr(self):
        """直接查询：get_id_to_path 只调一次拿 id，再 get_attr 取详情。"""
        storage, fake = self._media_storage(
            [_raw_file_item(777, "宝珠.mkv", 1000)]
        )
        get_id_to_path, get_attr = _direct_query_fns(fake)
        spy_id = mock.MagicMock(side_effect=get_id_to_path)
        spy_attr = mock.MagicMock(side_effect=get_attr)
        with mock.patch.object(STORAGE_MOD, "_p115_get_id_to_path", spy_id), \
                mock.patch.object(STORAGE_MOD, "_p115_get_attr", spy_attr):
            item = storage.get_item_strict("/媒体库/宝珠.mkv")
        self.assertIsNotNone(item)
        self.assertEqual(item.name, "宝珠.mkv")
        self.assertEqual(item.size, 1000)
        self.assertEqual(spy_id.call_count, 1, "get_id_to_path 只应调一次")
        self.assertNotIn("refresh", spy_id.call_args.kwargs)
        self.assertEqual(spy_attr.call_count, 1)
        self.assertEqual(spy_attr.call_args.args[1], 777)
        # UA：两次调用都带 iOS UA headers。
        self.assertIn("115wangpan_ios", spy_id.call_args.kwargs["headers"]["user-agent"])
        self.assertIn("115wangpan_ios", spy_attr.call_args.kwargs["headers"]["user-agent"])

    def test_query_key_error_retries_with_refresh(self):
        """KeyError 时 refresh=True 再查一次。"""
        storage, fake = self._media_storage(
            [_raw_file_item(777, "宝珠.mkv", 1000)]
        )
        real_id_to_path, real_attr = _direct_query_fns(fake)
        calls = []

        def flaky(client, path, **kwargs):
            calls.append(kwargs.get("refresh", False))
            if len(calls) == 1:
                raise KeyError("stale dirnode")
            return real_id_to_path(client, path, **kwargs)

        with mock.patch.object(STORAGE_MOD, "_p115_get_id_to_path", flaky), \
                mock.patch.object(STORAGE_MOD, "_p115_get_attr", real_attr):
            item = storage.get_item_strict("/媒体库/宝珠.mkv")
        self.assertIsNotNone(item)
        self.assertEqual(calls, [False, True], "首次不带 refresh，第二次 refresh=True")

    def test_query_hit_writes_positive_cache(self):
        """命中写正缓存：第二次查询不再发请求（走缓存）。"""
        storage, fake = self._media_storage(
            [_raw_file_item(777, "宝珠.mkv", 1000)]
        )
        get_id_to_path, get_attr = _direct_query_fns(fake)
        spy_id = mock.MagicMock(side_effect=get_id_to_path)
        with mock.patch.object(STORAGE_MOD, "_p115_get_id_to_path", spy_id), \
                mock.patch.object(STORAGE_MOD, "_p115_get_attr", get_attr):
            first = storage.get_file_item("115网盘Plus", Path("/媒体库/宝珠.mkv"))
            second = storage.get_file_item("115网盘Plus", Path("/媒体库/宝珠.mkv"))
        self.assertIsNotNone(first)
        self.assertIsNotNone(second)
        self.assertEqual(spy_id.call_count, 1, "第二次应命中正缓存，不发请求")

    def test_strict_ignores_stale_cache(self):
        """严格查询不读正缓存：缓存里有幽灵条目、115 上没有时返回 None。"""
        storage, fake = self._media_storage(listings=[])
        storage.id_cache.add_cache(id=999, directory="/媒体库/幽灵.mkv")
        storage.item_cache.add_cache(id=999, item={
            "path": "/媒体库/幽灵.mkv", "id": 999, "size": 1860000000,
            "modify_time": 1700000000, "pickcode": "pc1", "is_dir": False,
        })
        self.assertIsNotNone(
            storage.get_file_item("115网盘Plus", Path("/媒体库/幽灵.mkv"))
        )
        self.assertIsNone(storage.get_item_strict("/媒体库/幽灵.mkv"))

    def test_strict_returns_none_for_missing_file(self):
        """严格查询：确认不存在返回 None（不抛错），绝不认不存在为存在。"""
        storage, fake = self._media_storage(
            [_raw_file_item(1, "其他.mkv", 500)]
        )
        self.assertIsNone(storage.get_item_strict("/媒体库/宝珠.mkv"))


class TestU115Fallback(_PortTestBase):
    def test_direct_fail_then_u115_hit_returns_and_caches(self):
        """直查失败后降级命中：返回 u115 的项且写正缓存。"""
        storage, fake = self._media_storage(listings=[])
        chain = FakeStorageChain(items={
            "/媒体库/宝珠.mkv": _u115_file_item("/媒体库/宝珠.mkv", 777, 1000),
        })
        self._patch_chain(chain)
        with mock.patch.object(
            STORAGE_MOD, "_p115_get_id_to_path",
            side_effect=RuntimeError("接口 500"),
        ):
            item = storage.get_item_strict("/媒体库/宝珠.mkv")
        self.assertIsNotNone(item)
        self.assertEqual(item.name, "宝珠.mkv")
        self.assertEqual(item.size, 1000)
        self.assertEqual(
            [c for c in chain.calls if c[0] == "get_file_item"], 
            [("get_file_item", "u115", "/媒体库/宝珠.mkv")],
        )
        # 写了正缓存：下一次普通查询不再发请求。
        self.assertEqual(storage.id_cache.get_id_by_dir("/媒体库/宝珠.mkv"), 777)
        self.assertIsNotNone(
            storage.get_file_item("115网盘Plus", Path("/媒体库/宝珠.mkv"))
        )

    def test_both_fail_raises_storage_query_error(self):
        """双失败抛 StorageQueryError（MP 安全跳过），不吞错。"""
        storage, fake = self._media_storage(listings=[])
        self._patch_chain(FakeStorageChain(items={}))
        with mock.patch.object(
            STORAGE_MOD, "_p115_get_id_to_path",
            side_effect=RuntimeError("接口 500"),
        ):
            with self.assertRaises(STORAGE_MOD.StorageQueryError):
                storage.get_item_strict("/媒体库/宝珠.mkv")

    def test_u115_unavailable_raises_storage_query_error(self):
        """u115 不可用（import 失败）时同样抛错，不吞错、不认不存在。"""
        storage, fake = self._media_storage(listings=[])
        self._patch_chain(ImportError("No module named 'app.chain'"))
        with mock.patch.object(
            STORAGE_MOD, "_p115_get_id_to_path",
            side_effect=RuntimeError("接口 500"),
        ):
            with self.assertRaises(STORAGE_MOD.StorageQueryError):
                storage.get_item_strict("/媒体库/宝珠.mkv")

    def test_ordinary_query_fallback_miss_returns_none(self):
        """普通查询：直查异常 + 降级未命中 → 返回 None（不抛错）。"""
        storage, fake = self._media_storage(listings=[])
        self._patch_chain(FakeStorageChain(items={}))
        with mock.patch.object(
            STORAGE_MOD, "_p115_get_id_to_path",
            side_effect=RuntimeError("接口 500"),
        ):
            self.assertIsNone(
                storage.get_file_item("115网盘Plus", Path("/媒体库/宝珠.mkv"))
            )


class TestBlacklist(_PortTestBase):
    def _missing_storage(self):
        storage, fake = self._media_storage(listings=[])
        return storage, fake

    def test_three_failures_within_10s_blacklists_for_15s(self):
        """10 秒窗口 3 次不存在 → 黑名单 15 秒，黑名单内直接返 None 不发请求。"""
        storage, fake = self._media_storage(listings=[])
        get_id_to_path, get_attr = _direct_query_fns(fake)
        spy_id = mock.MagicMock(side_effect=get_id_to_path)
        with mock.patch.object(STORAGE_MOD, "_p115_get_id_to_path", spy_id), \
                mock.patch.object(STORAGE_MOD, "_p115_get_attr", get_attr):
            for _ in range(3):
                self.assertIsNone(
                    storage.get_file_item("115网盘Plus", Path("/媒体库/宝珠.mkv"))
                )
            self.assertEqual(spy_id.call_count, 3)
            # 第 4 次：黑名单内，不发请求。
            self.assertIsNone(
                storage.get_file_item("115网盘Plus", Path("/媒体库/宝珠.mkv"))
            )
            self.assertEqual(spy_id.call_count, 3, "黑名单内不得发请求")
            self.assertIn("/媒体库/宝珠.mkv", storage._get_item_blacklist)

    def test_blacklist_expires_then_queries_again(self):
        """黑名单过期后恢复查询（把过期时间拨到过去模拟）。"""
        storage, fake = self._media_storage(listings=[])
        get_id_to_path, get_attr = _direct_query_fns(fake)
        spy_id = mock.MagicMock(side_effect=get_id_to_path)
        with mock.patch.object(STORAGE_MOD, "_p115_get_id_to_path", spy_id), \
                mock.patch.object(STORAGE_MOD, "_p115_get_attr", get_attr):
            for _ in range(3):
                storage.get_file_item("115网盘Plus", Path("/媒体库/宝珠.mkv"))
            self.assertIn("/媒体库/宝珠.mkv", storage._get_item_blacklist)
            storage._get_item_blacklist["/媒体库/宝珠.mkv"] = time.monotonic() - 1
            self.assertIsNone(
                storage.get_file_item("115网盘Plus", Path("/媒体库/宝珠.mkv"))
            )
            self.assertEqual(spy_id.call_count, 4, "过期后应重新发请求")

    def test_success_clears_failure_records(self):
        """成功清失败记录：2 次失败后成功，再失败 1 次不得进黑名单。"""
        storage, fake = self._media_storage(listings=[])
        get_id_to_path, get_attr = _direct_query_fns(fake)
        spy_id = mock.MagicMock(side_effect=get_id_to_path)
        with mock.patch.object(STORAGE_MOD, "_p115_get_id_to_path", spy_id), \
                mock.patch.object(STORAGE_MOD, "_p115_get_attr", get_attr):
            for _ in range(2):
                storage.get_file_item("115网盘Plus", Path("/媒体库/宝珠.mkv"))
            self.assertEqual(len(storage._get_item_fail_records), 1)
            # 文件出现：查询成功，清失败记录。
            fake.dir_listings[10] = [_raw_file_item(777, "宝珠.mkv", 1000)]
            self.assertIsNotNone(
                storage.get_file_item("115网盘Plus", Path("/媒体库/宝珠.mkv"))
            )
            self.assertEqual(storage._get_item_fail_records, {})
            # 文件又没了：只失败 1 次，不得进黑名单。
            fake.dir_listings[10] = []
            storage.id_cache.clear()
            storage.item_cache.clear()
            storage.get_file_item("115网盘Plus", Path("/媒体库/宝珠.mkv"))
            self.assertNotIn("/媒体库/宝珠.mkv", storage._get_item_blacklist)


class TestGetPidFallback(_PortTestBase):
    def test_root_returns_zero(self):
        storage, _ = self._storage()
        self.assertEqual(storage.get_pid_by_path("/"), 0)

    def test_cache_hit_returns_without_request(self):
        storage, fake = self._storage()
        storage.id_cache.add_cache(id=42, directory="/媒体库/剧集")
        self.assertEqual(storage.get_pid_by_path("/媒体库/剧集"), 42)
        self.assertEqual(fake.calls, [], "缓存命中不得发请求")

    def test_app_preferred_over_web(self):
        fake = _RaisingGetIdClient(app_cid=10)
        fake.dir_ids["/媒体库"] = 20
        storage, _ = self._storage(fake)
        self.assertEqual(storage.get_pid_by_path("/媒体库"), 10)
        self.assertEqual(
            [c[0] for c in fake.calls], ["fs_dir_getid_app"],
            "app 成功时不得调 web 接口",
        )

    def test_app_fails_falls_back_to_web(self):
        fake = _RaisingGetIdClient(fail_app=True)
        fake.dir_ids["/媒体库"] = 20
        storage, _ = self._storage(fake)
        self.assertEqual(storage.get_pid_by_path("/媒体库"), 20)
        self.assertEqual(
            [c[0] for c in fake.calls],
            ["fs_dir_getid_app", "fs_dir_getid"],
            "app 失败应回退 web",
        )

    def test_both_fail_returns_minus_one(self):
        fake = _RaisingGetIdClient(fail_app=True, fail_web=True)
        storage, _ = self._storage(fake)
        self._patch_query(storage, fake)
        self.assertEqual(storage.get_pid_by_path("/媒体库"), -1)

    def test_pid_zero_creates_directory(self):
        fake = _ZeroPidClient()
        storage, _ = self._storage(fake)
        self.assertEqual(storage.get_pid_by_path("/媒体库/新季"), 777)
        self.assertEqual(storage.id_cache.get_id_by_dir("/媒体库/新季"), 777)
        self.assertEqual(
            [c[0] for c in fake.calls],
            ["fs_dir_getid_app", "fs_makedirs_app"],
        )

    def test_exception_falls_back_to_get_item(self):
        """两路接口都异常时 get_item 兜底：直查找到目录即返回其 fileid。"""
        fake = _RaisingGetIdClient(fail_app=True, fail_web=True)
        fake.dir_ids["/媒体库"] = 10
        fake.dir_listings[10] = [_raw_file_item(20, "Season 1", 0, is_dir=True)]
        storage, _ = self._storage(fake)
        self._patch_query(storage, fake)
        self.assertEqual(storage.get_pid_by_path("/媒体库/Season 1"), 20)


class TestListFallback(_PortTestBase):
    def _listing_storage(self):
        fake = FakeP115Client()
        fake.dir_ids["/媒体库"] = 10
        storage, _ = self._storage(fake)
        return storage, fake

    def test_list_fallback_to_u115(self):
        """列目录异常时走 u115 降级，结果转回本存储的条目。"""
        storage, fake = self._listing_storage()
        fake.raise_on = {"fs_files": RuntimeError("接口 500")}
        chain = FakeStorageChain(list_items=[
            _u115_file_item("/媒体库/a.mkv", 1, 100),
            _u115_file_item("/媒体库/b", 2, 0, is_dir=True),
        ])
        self._patch_chain(chain)
        item = SimpleNamespace(
            storage="115网盘Plus", fileid="10", path="/媒体库/", type="dir"
        )
        items = storage._list_dir(item)
        self.assertIsNotNone(items)
        self.assertEqual({i.name for i in items}, {"a.mkv", "b"})
        self.assertTrue(all(i.storage == "115网盘Plus" for i in items))
        self.assertTrue(any(c[0] == "list_files" for c in chain.calls))

    def test_list_fallback_off_returns_none(self):
        """降级总开关关时不降级，返回 None。"""
        storage, fake = self._listing_storage()
        fake.raise_on = {"fs_files": RuntimeError("接口 500")}
        storage._storage_chain_fallback = False
        item = SimpleNamespace(
            storage="115网盘Plus", fileid="10", path="/媒体库/", type="dir"
        )
        self.assertIsNone(storage._list_dir(item))

    def test_list_fallback_unavailable_returns_none(self):
        """u115 不可用时返回 None（不抛错）。"""
        storage, fake = self._listing_storage()
        fake.raise_on = {"fs_files": RuntimeError("接口 500")}
        self._patch_chain(ImportError("No module named 'app.chain'"))
        item = SimpleNamespace(
            storage="115网盘Plus", fileid="10", path="/媒体库/", type="dir"
        )
        self.assertIsNone(storage._list_dir(item))


class TestAlternation(_PortTestBase):
    def test_move_alternates_app_web(self):
        """move：首次走 app，第二次走 web，交替调用。"""
        storage, fake = self._media_storage(
            [_raw_file_item(888, "宝珠.mkv", 1000)]
        )
        source = SimpleNamespace(
            storage="115网盘Plus", fileid="777", type="file",
            path="/转存/宝珠.mkv", name="宝珠.mkv", size=1000,
        )
        self.assertTrue(storage.move(source, "/媒体库", "宝珠.mkv"))
        self.assertTrue(storage.move(source, "/媒体库", "宝珠.mkv"))
        moves = [c[0] for c in fake.calls if c[0] in ("fs_move", "fs_move_app")]
        self.assertEqual(moves, ["fs_move_app", "fs_move"], "首次 app、其次 web")

    def test_copy_alternates_app_web(self):
        """copy：首次走 app，第二次走 web，交替调用。"""
        fake = _CopyAppendingClient(
            new_item=_raw_file_item(888, "宝珠.mkv", 1000), target_cid=10
        )
        fake.dir_ids["/媒体库"] = 10
        fake.dir_listings[10] = [_raw_file_item(100, "其他.mkv", 500)]
        storage, _ = self._storage(fake)
        source = SimpleNamespace(
            storage="115网盘Plus", fileid="777", type="file",
            path="/转存/宝珠.mkv", name="宝珠.mkv", size=1000,
        )
        self.assertTrue(storage.copy(source, "/媒体库", "宝珠.mkv"))
        fake.dir_listings[10] = [_raw_file_item(100, "其他.mkv", 500)]
        self.assertTrue(storage.copy(source, "/媒体库", "宝珠.mkv"))
        copies = [c[0] for c in fake.calls if c[0] in ("fs_copy", "fs_copy_app")]
        self.assertEqual(copies, ["fs_copy_app", "fs_copy"], "首次 app、其次 web")

    def test_delete_alternates_app_web(self):
        """delete：首次走 app，第二次走 web，交替调用。"""
        storage, fake = self._storage()
        item = SimpleNamespace(
            storage="115网盘Plus", fileid="1", type="file", path="/a.txt"
        )
        self.assertTrue(storage.delete_file(item))
        self.assertTrue(storage.delete_file(item))
        deletes = [c[0] for c in fake.calls if c[0] in ("fs_delete", "fs_delete_app")]
        self.assertEqual(deletes, ["fs_delete_app", "fs_delete"], "首次 app、其次 web")

    def test_rename_alternates_app_web(self):
        """rename：首次走 app，第二次走 web，交替调用。"""
        storage, fake = self._storage()
        item = SimpleNamespace(
            storage="115网盘Plus", fileid="1", type="file", path="/a.txt"
        )
        self.assertTrue(storage.rename_file(item, "b.txt"))
        self.assertTrue(storage.rename_file(item, "c.txt"))
        renames = [c[0] for c in fake.calls if c[0] in ("fs_rename", "fs_rename_app")]
        self.assertEqual(renames, ["fs_rename_app", "fs_rename"], "首次 app、其次 web")

    def test_delete_falls_back_to_u115(self):
        """delete：主路失败时走 u115 降级，降级成功返回 True。"""
        storage, fake = self._storage()
        fake.raise_on = {
            "fs_delete": RuntimeError("接口 500"),
            "fs_delete_app": RuntimeError("接口 500"),
        }
        chain = FakeStorageChain(delete_ok=True)
        self._patch_chain(chain)
        item = SimpleNamespace(
            storage="115网盘Plus", fileid="1", type="file", path="/a.txt"
        )
        self.assertTrue(storage.delete_file(item))
        self.assertTrue(any(c[0] == "delete_file" for c in chain.calls))

    def test_delete_u115_fallback_failure_returns_false(self):
        """delete：主路与 u115 都失败时返回 False（不抛错）。"""
        storage, fake = self._storage()
        fake.raise_on = {
            "fs_delete": RuntimeError("接口 500"),
            "fs_delete_app": RuntimeError("接口 500"),
        }
        self._patch_chain(FakeStorageChain(delete_ok=False))
        item = SimpleNamespace(
            storage="115网盘Plus", fileid="1", type="file", path="/a.txt"
        )
        self.assertFalse(storage.delete_file(item))

    def test_delete_u115_unavailable_returns_false(self):
        """delete：u115 不可用时返回 False（不抛错）。"""
        storage, fake = self._storage()
        fake.raise_on = {
            "fs_delete": RuntimeError("接口 500"),
            "fs_delete_app": RuntimeError("接口 500"),
        }
        self._patch_chain(ImportError("No module named 'app.chain'"))
        item = SimpleNamespace(
            storage="115网盘Plus", fileid="1", type="file", path="/a.txt"
        )
        self.assertFalse(storage.delete_file(item))


class TestStrictGuarantees319(_PortTestBase):
    """3.1.9 保证在直接查询实现下仍然成立。"""

    def _upload_target(self):
        return SimpleNamespace(
            storage="115网盘Plus", path="/媒体库/", type="dir", fileid="10"
        )

    def test_upload_rejects_zero_size_target(self):
        """上传：引擎报成功、但 115 上目标是 0 字节时，返回 None（不报成功）。"""
        storage, fake = self._media_storage([_raw_file_item(555, "f.mkv", 0)])
        storage.upload_service = _FakeUploadService()
        with tempfile.TemporaryDirectory() as tmp:
            local = Path(tmp) / "f.mkv"
            local.write_bytes(b"x" * 100)
            self.assertIsNone(
                storage.upload_file(self._upload_target(), local, "f.mkv")
            )

    def test_upload_returns_item_when_size_matches(self):
        """上传：目标存在且大小与本地一致时，返回目标项。"""
        storage, fake = self._media_storage([_raw_file_item(555, "f.mkv", 100)])
        storage.upload_service = _FakeUploadService()
        with tempfile.TemporaryDirectory() as tmp:
            local = Path(tmp) / "f.mkv"
            local.write_bytes(b"x" * 100)
            item = storage.upload_file(self._upload_target(), local, "f.mkv")
        self.assertIsNotNone(item)
        self.assertEqual(item.name, "f.mkv")
        self.assertEqual(item.size, 100)

    def test_move_rejects_size_mismatch(self):
        """移动：目标大小与源对不上时，返回 False。"""
        storage, fake = self._media_storage(
            [_raw_file_item(888, "宝珠.mkv", 999)]
        )
        source = SimpleNamespace(
            storage="115网盘Plus", fileid="777", type="file",
            path="/转存/宝珠.mkv", name="宝珠.mkv", size=1000,
        )
        self.assertFalse(storage.move(source, "/媒体库", "宝珠.mkv"))

    def test_copy_rejects_size_mismatch(self):
        """复制：目标出现但大小与源对不上时，返回 False。"""
        fake = _CopyAppendingClient(
            new_item=_raw_file_item(888, "宝珠.mkv", 999), target_cid=10
        )
        fake.dir_ids["/媒体库"] = 10
        fake.dir_listings[10] = [_raw_file_item(100, "其他.mkv", 500)]
        storage, _ = self._storage(fake)
        source = SimpleNamespace(
            storage="115网盘Plus", fileid="777", type="file",
            path="/转存/宝珠.mkv", name="宝珠.mkv", size=1000,
        )
        self.assertFalse(storage.copy(source, "/媒体库", "宝珠.mkv"))


class TestResumeCut(_PortTestBase):
    """断点续传已砍跨次：旧 upload_id 的残留状态不得复用。"""

    def _run_oss2(self, bucket, store, local, key):
        engine = MODS["engine"]
        init_resp = {"state": True, "bucket": "b", "object": "obj",
                     "callback": {"callback": "cb", "callback_var": "cv"}}
        with mock.patch.object(engine, "_make_bucket", lambda *a, **k: bucket):
            return engine.upload_via_oss2(
                SimpleNamespace(
                    upload_gettoken=lambda **kw: {
                        "state": True, "AccessKeyId": "k",
                        "AccessKeySecret": "s", "SecurityToken": "t",
                        "Expiration": "2999-01-01T00:00:00Z",
                    }
                ),
                local, "/转存/f.bin", partsize_mb=5,
                init_resp=init_resp, pid=123, sha1="A" * 40,
                concurrency=1, resume_store=store, resume_key=key,
            )

    def test_stale_resume_state_is_not_reused(self):
        """旧残留（旧 upload_id + 已传分片 1 的旧 etag）不得复用：
        本次全新 init、3 片全传、complete 里无旧 etag。"""
        class FakeUpload:
            def __init__(self, uid):
                self.upload_id = uid

        class FakePartResult:
            def __init__(self, etag):
                self.etag = etag
                self.resp = SimpleNamespace(
                    read=lambda: None,
                    response=SimpleNamespace(close=lambda: None),
                )

        class FakeBucket:
            def __init__(self):
                self.inits = []
                self.parts = []
                self.completes = []
                self._n = 0

            def init_multipart_upload(self, object_name, params=None):
                self._n += 1
                uid = f"u-new-{self._n}"
                self.inits.append(uid)
                return FakeUpload(uid)

            def upload_part(self, object_name, upload_id, part_number, data=None):
                self.parts.append((upload_id, part_number))
                return FakePartResult(f"etag-{upload_id}-{part_number}")

            def complete_multipart_upload(self, object_name, upload_id, parts,
                                          headers=None):
                self.completes.append(
                    (upload_id, [(p.part_number, p.etag) for p in parts])
                )
                return SimpleNamespace(status=200)

            def abort_multipart_upload(self, object_name, upload_id):
                pass

        with tempfile.TemporaryDirectory() as tmp:
            local = Path(tmp) / "f.bin"
            local.write_bytes(b"x" * (12 * 1024 * 1024))
            store = MODS["resume"].ResumeStore(Path(tmp) / "resume.json")
            bucket = FakeBucket()
            for old_id in ("u-old-1", "u-old-2"):
                # 两次都先种旧残留：旧 upload_id + 分片 1 的旧 etag。
                store.save("K", {
                    "upload_id": old_id, "object_name": "obj", "bucket": "b",
                    "local_path": str(local), "size": 12 * 1024 * 1024,
                    "part_size": 5 * 1024 * 1024, "parts": {"1": "etag-old-1"},
                })
                out = self._run_oss2(bucket, store, local, "K")
                self.assertTrue(out["success"], out)
            # 两次都全新 init，upload_id 各不相同。
            self.assertEqual(len(bucket.inits), 2)
            self.assertNotEqual(bucket.inits[0], bucket.inits[1])
            self.assertNotIn("u-old-1", bucket.inits)
            self.assertNotIn("u-old-2", bucket.inits)
            # 每次 3 片全传（旧分片 1 不得跳过）。
            self.assertEqual(
                [(uid, n) for uid, n in bucket.parts],
                [(bucket.inits[0], 1), (bucket.inits[0], 2), (bucket.inits[0], 3),
                 (bucket.inits[1], 1), (bucket.inits[1], 2), (bucket.inits[1], 3)],
            )
            # 每次 complete 只含本次的 etag，无旧 etag。
            for uid, parts in bucket.completes:
                self.assertEqual([n for n, _ in parts], [1, 2, 3])
                self.assertTrue(
                    all(e == f"etag-{uid}-{n}" for n, e in parts),
                    f"complete 里不得有旧 etag：{parts}",
                )


class TestPacingAndTools(_PortTestBase):
    def test_ios_ua_app_variants(self):
        """tools.get_ios_ua_app：app=True 带 app=ios，app=False 只有 headers。"""
        tools_mod = MODS["tools"]
        app_kwargs = tools_mod.get_ios_ua_app()
        self.assertEqual(app_kwargs.get("app"), "ios")
        self.assertIn("115wangpan_ios/36.2.20", app_kwargs["headers"]["user-agent"])
        web_kwargs = tools_mod.get_ios_ua_app(app=False)
        self.assertNotIn("app", web_kwargs)
        self.assertIn("115wangpan_ios/36.2.20", web_kwargs["headers"]["user-agent"])

    def test_direct_query_goes_through_pacing(self):
        """直接查询过 pacing：storage 的限流器 acquire 被调。"""
        storage, fake = self._media_storage(
            [_raw_file_item(777, "宝珠.mkv", 1000)]
        )

        class RecordingLimiter:
            def __init__(self):
                self.acquires = 0

            def acquire(self, *args, **kwargs):
                self.acquires += 1

        limiter = RecordingLimiter()
        storage.rate_limiter = limiter
        storage.get_file_item("115网盘Plus", Path("/媒体库/宝珠.mkv"))
        self.assertGreater(limiter.acquires, 0, "直接查询须过 pacing")


if __name__ == "__main__":
    unittest.main()
