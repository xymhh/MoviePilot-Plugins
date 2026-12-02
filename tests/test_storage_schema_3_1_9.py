"""回归单测：P115Storage 的 schema 与严格查询（3.1.9）。

3.1.9 真机事故（2026-12-02 00:40）：宝珠 E21–E26 与吞噬星空 E252 在
MP 核心整理链里全部失败，日志
``'P115Storage' object has no attribute 'schema'``。根因两层：

1. MP StorageBase 把 ``schema`` 声明为无默认值的 ClassVar
   （moviepilot-core ``app/modules/filemanager/storages/__init__.py:59``），
   本类没声明它；整理链的 ``__resolve_overwrite`` 调 ``get_item_strict``
   时，基类默认实现一抛错就碰 ``self.schema``，变成 AttributeError。
2. 本类也没实现 ``get_item_strict`` / ``list_strict``（不是抽象方法，
   3.1.3 的补抽象方法没覆盖到），且 ``get_folder`` 只认两参调用，
   整理链的一参调用会报 TypeError。

本测试沿用 test_storage_abstract_methods.py 的做法：按真实文件路径加载
moviepilot-core 的真实 StorageBase（只打桩重依赖），再把
driver/p115/storage.py 在隔离包名下加载一次，断言 schema、
transtype、snapshot_check_folder_modtime、get_item_strict / list_strict /
get_folder 双约定，以及上传/移动/复制的大小核对（假成功回归：
目标不存在或大小为 0 时不得报成功）。
"""

from __future__ import annotations

import importlib.util
import logging
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__))))

from test_driver_p115_phase_a import (
    FakeP115Client,
    _direct_query_fns,
    _install_direct_query,
    _raw_file_item,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
#: moviepilot-core 位置：默认与仓库同级的检出；可用环境变量覆盖。
#: CI 里没有该检出时测试整体跳过（见 setUpClass），不能让桩泄漏到别的测试。
_CORE_ENV = os.environ.get("MOVIEPILOT_CORE_PATH")
CORE_ROOT = Path(_CORE_ENV) if _CORE_ENV else REPO_ROOT.parent / "moviepilot-core"
CORE_STORAGE_PATH = (
    CORE_ROOT / "app" / "modules" / "filemanager" / "storages" / "__init__.py"
)
DRIVER_STORAGE_PATH = (
    REPO_ROOT / "plugins.v3" / "cloudsubscribex" / "driver" / "p115" / "storage.py"
)

#: 本测试为加载真实 StorageBase 而在 sys.modules 里动过的名字。
_TOUCHED_MODULES = (
    "tqdm",
    "app.modules", "app.modules.filemanager",
    "app.modules.filemanager.storages",
    "app.application", "app.application.storage",
    "app.foundation", "app.foundation.crypto",
    "app.runtime", "app.runtime.log", "app.runtime.progress",
    "app.schemas", "app.schemas.exception", "app.schemas.file",
    "app.schemas.system", "app.schemas.types",
    "csx319test", "csx319test.driver", "csx319test.driver.p115",
    "csx319test.driver.p115.storage", "csx319test.driver.p115.cache",
)


class _StubFileItem:
    """app.schemas.file.FileItem 替身：只存字段，供 _make_file_item 用。"""

    def __init__(self, **fields):
        for key, value in fields.items():
            setattr(self, key, value)

    def model_dump(self, exclude=None):
        data = dict(self.__dict__)
        for key in exclude or set():
            data.pop(key, None)
        return data


class _StubFileItemQueryResult:
    """app.schemas.file.FileItemQueryResult 替身。"""

    def __init__(self, item=None):
        self.item = item


class _StubStorageUsage:
    """app.schemas.file.StorageUsage 替身。"""

    def __init__(self, total=0, available=0):
        self.total = total
        self.available = available

    def model_dump(self):
        return {"total": self.total, "available": self.available}


class _StubStorageQueryError(RuntimeError):
    """app.schemas.exception.StorageQueryError 替身。"""


class _StubStorageHelper:
    """app.application.storage.StorageHelper 替身（无状态）。"""


class _StubHashUtils:
    """app.foundation.crypto.HashUtils 替身。"""

    @staticmethod
    def md5(text):
        import hashlib

        return hashlib.md5(str(text).encode()).hexdigest()


class _StubProgressHelper:
    """app.runtime.progress.ProgressHelper 替身。"""

    def __init__(self, key):
        self.key = key

    def start(self):
        return None

    def update(self, **kwargs):
        return None

    def end(self):
        return None


class _StubTqdm:
    """tqdm.tqdm 替身（transfer_process 只在调用时才用）。"""

    def __init__(self, total=100, desc="", unit="%", **kwargs):
        self.total = total
        self.n = 0

    def refresh(self):
        return None

    def close(self):
        return None


def _register_stub(name, **attrs):
    module = types.ModuleType(name)
    for key, value in attrs.items():
        setattr(module, key, value)
    sys.modules[name] = module
    parent_name, _, child = name.rpartition(".")
    parent = sys.modules.get(parent_name) if parent_name else None
    if parent is not None:
        setattr(parent, child, module)
    return module


def _install_core_stubs():
    """给真实 StorageBase 文件打桩它的重依赖（只动 sys.modules，不动磁盘）。"""
    _register_stub("tqdm", tqdm=_StubTqdm)
    _register_stub("app.application")
    _register_stub("app.application.storage", StorageHelper=_StubStorageHelper)
    _register_stub("app.foundation")
    _register_stub("app.foundation.crypto", HashUtils=_StubHashUtils)
    _register_stub("app.runtime")
    _register_stub(
        "app.runtime.log", logger=logging.getLogger("csx319test")
    )
    _register_stub("app.runtime.progress", ProgressHelper=_StubProgressHelper)
    _register_stub("app.schemas")
    _register_stub(
        "app.schemas.exception", StorageQueryError=_StubStorageQueryError
    )
    _register_stub(
        "app.schemas.file",
        FileItem=_StubFileItem,
        StorageUsage=_StubStorageUsage,
        FileItemQueryResult=_StubFileItemQueryResult,
    )
    _register_stub("app.schemas.system", StorageConf=object)
    _register_stub("app.schemas.types", StorageSchema=object)


def _load_real_storage_base():
    """按文件路径加载 moviepilot-core 的真实 StorageBase。"""
    assert CORE_STORAGE_PATH.is_file(), (
        f"找不到 moviepilot-core 的 StorageBase：{CORE_STORAGE_PATH}"
    )
    spec = importlib.util.spec_from_file_location(
        "app.modules.filemanager.storages", CORE_STORAGE_PATH
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules["app.modules.filemanager.storages"] = module
    spec.loader.exec_module(module)
    return module.StorageBase


def _make_package(name, path):
    module = types.ModuleType(name)
    module.__path__ = [str(path)]
    sys.modules[name] = module
    parent_name, _, child = name.rpartition(".")
    if parent_name:
        setattr(sys.modules[parent_name], child, module)
    return module


def _load_driver_storage():
    """把 driver/p115/storage.py 在隔离包名下加载一次（继承上面装好的真类）。"""
    driver_dir = REPO_ROOT / "plugins.v3" / "cloudsubscribex" / "driver" / "p115"
    _make_package("csx319test", REPO_ROOT / "plugins.v3" / "cloudsubscribex")
    _make_package("csx319test.driver", REPO_ROOT / "plugins.v3" / "cloudsubscribex" / "driver")
    _make_package("csx319test.driver.p115", driver_dir)
    spec = importlib.util.spec_from_file_location(
        "csx319test.driver.p115.storage", DRIVER_STORAGE_PATH
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules["csx319test.driver.p115.storage"] = module
    spec.loader.exec_module(module)
    return module


class _MakedirsListingClient(FakeP115Client):
    """fs_makedirs 后把新目录追加进父目录列表（模拟 115 索引刷新）。"""

    def fs_makedirs_app(self, path, pid=0, **kwargs):
        # get_folder 优先调 app 接口：与 web 路同款追加进父目录列表。
        return self.fs_makedirs(path, pid=pid, **kwargs)

    def fs_makedirs(self, path, pid=0, **kwargs):
        out = super().fs_makedirs(path, pid=pid, **kwargs)
        segments = [s for s in str(path).strip("/").split("/") if s]
        if not segments:
            return out
        parent = "/" + "/".join(segments[:-1]) if len(segments) > 1 else "/"
        parent_cid = self.dir_ids.get(parent, 0)
        listing = self.dir_listings.setdefault(parent_cid, [])
        listing.append(_raw_file_item(456, segments[-1], 0, is_dir=True))
        return out


class _CopyAppendingClient(FakeP115Client):
    """fs_copy 后把新条目追加进目标目录列表（模拟 115 索引刷新）。"""

    def __init__(self, new_item=None, target_cid=10):
        super().__init__()
        self.new_item = new_item
        self.target_cid = target_cid

    def fs_copy_app(self, payload, pid=0, **kwargs):
        # copy 首次走 app 接口：与 web 路同款追加新条目。
        return self.fs_copy(payload, pid=pid, **kwargs)

    def fs_copy(self, payload, pid=0, **kwargs):
        out = super().fs_copy(payload, pid=pid, **kwargs)
        if self.new_item is not None:
            self.dir_listings.setdefault(self.target_cid, []).append(self.new_item)
        return out


class _FakeUploadService:
    """UploadService 替身：永远报成功（大小核对由 storage 层做）。"""

    def upload_file(self, local_path, save_path):
        return {
            "success": True, "file_id": "555", "reused": False,
            "bytes_uploaded": 0, "error": "", "engine": "fake",
            "verified": True,
        }


class TestP115StorageSchema319(unittest.TestCase):
    """P115Storage 对真实 StorageBase：schema、严格查询与大小核对。"""

    _saved_modules = None
    real_base = None
    storage_mod = None

    @classmethod
    def _restore_modules(cls):
        if cls._saved_modules is None:
            return
        for name in _TOUCHED_MODULES:
            saved = cls._saved_modules.get(name)
            if saved is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = saved
        cls._saved_modules = None
        cls.real_base = None
        cls.storage_mod = None

    @classmethod
    def setUpClass(cls):
        # 先查路径再动 sys.modules：CI 里没有 moviepilot-core 检出，跳过
        # 整个类（跳过必须发生在装桩之前，否则桩泄漏，见 3.1.3 的教训）。
        if not CORE_STORAGE_PATH.is_file():
            raise unittest.SkipTest(
                f"moviepilot-core 不存在，跳过真实 StorageBase 回归："
                f"{CORE_STORAGE_PATH}（本地用 MOVIEPILOT_CORE_PATH 指定路径）"
            )
        cls._saved_modules = {
            name: sys.modules.get(name) for name in _TOUCHED_MODULES
        }
        try:
            _install_core_stubs()
            _register_stub("app.modules")
            _register_stub("app.modules.filemanager")
            cls.real_base = _load_real_storage_base()
            cls.storage_mod = _load_driver_storage()
        except Exception:
            cls._restore_modules()
            raise

    @classmethod
    def tearDownClass(cls):
        cls._restore_modules()

    # -- 帮手 --

    def _make_storage(self, client=None, upload_service=None):
        return self.storage_mod.P115Storage(
            client=client, upload_service=upload_service
        )

    def _media_client(self, listings=None, dir_ids=None):
        """媒体库目录 cid 10 的假 client（/媒体库 下的列表由 listings 定）。"""
        client = FakeP115Client()
        client.dir_ids.update({"/媒体库": 10, **(dir_ids or {})})
        client.dir_listings[10] = list(listings or [])
        return client

    def _source_item(self, size=1000, fileid="777"):
        return SimpleNamespace(
            storage="115网盘Plus", fileid=fileid, type="file",
            path="/转存/宝珠.mkv", name="宝珠.mkv", size=size,
        )

    def _use_direct_query(self, client):
        """把本文件加载的 storage 模块的直接查询接到 fake 的 listings 上。

        3.7.8 起严格查询走 get_id_to_path + get_attr，不再列父目录；
        真实 p115client 函数接不上 FakeP115Client（要 user_id 与
        dirnode 缓存），故用 _direct_query_fns 打桩（用例结束自动恢复）。
        """
        _install_direct_query(self, self.storage_mod, client)

    # -- schema / transtype / 快照 --

    def test_schema_declared_with_u115plus_value(self):
        """3.1.9 真机事故点：schema 必须声明在 P115Storage 自身上。"""
        self.assertIn("schema", self.storage_mod.P115Storage.__dict__)
        schema = self.storage_mod.P115Storage.schema
        self.assertEqual(schema.value, "u115plus")
        self.assertEqual(schema.name, "U115Plus")
        self.assertIn("U115Plus", repr(schema))

    def test_schema_value_differs_from_system_u115(self):
        """Plus 是插件自己的 115 账号，不能与系统 115（u115）共用一个值，
        否则 get_config 会误读系统 115 的配置。"""
        self.assertNotEqual(self.storage_mod.P115Storage.schema.value, "u115")

    def test_transtype_move_copy_supported(self):
        """115→115 的整理要先过 is_support_transtype：move/copy 必须支持。"""
        storage = self._make_storage(client=FakeP115Client())
        self.assertTrue(storage.is_support_transtype("move"))
        self.assertTrue(storage.is_support_transtype("copy"))
        self.assertFalse(storage.is_support_transtype("link"))
        self.assertEqual(
            storage.support_transtype(),
            {"move": "移动", "copy": "复制"},
        )
        # get_module 方法表的一参调用仍要认（存储名不对时返回 None）。
        self.assertEqual(
            storage.support_transtype("115网盘Plus"),
            {"move": "移动", "copy": "复制"},
        )
        self.assertIsNone(storage.support_transtype("115网盘"))

    def test_snapshot_check_folder_modtime_false(self):
        """115 子项变化不更新祖先目录时间：快照必须继续遍历子目录。"""
        self.assertFalse(self._make_storage().snapshot_check_folder_modtime)

    def test_get_item_strict_and_list_strict_defined_on_class(self):
        """严格查询方法必须由 P115Storage 自己实现（不是基类默认实现）。"""
        for name in ("get_item_strict", "list_strict"):
            self.assertIn(
                name, self.storage_mod.P115Storage.__dict__,
                f"{name} 应由 P115Storage 自己实现",
            )

    # -- get_item_strict --

    def test_get_item_strict_returns_existing_file(self):
        """严格查询：文件存在时返回该项（含大小）。"""
        client = self._media_client(
            [_raw_file_item(777, "宝珠.mkv", 1000)]
        )
        storage = self._make_storage(client=client)
        self._use_direct_query(client)
        item = storage.get_item_strict("/媒体库/宝珠.mkv")
        self.assertIsNotNone(item)
        self.assertEqual(item.name, "宝珠.mkv")
        self.assertEqual(item.size, 1000)

    def test_get_item_strict_returns_none_for_missing_file(self):
        """严格查询：父目录存在、文件不在时返回 None（不抛错）。"""
        client = self._media_client(
            [_raw_file_item(1, "其他.mkv", 500)]
        )
        storage = self._make_storage(client=client)
        self._use_direct_query(client)
        self.assertIsNone(storage.get_item_strict("/媒体库/宝珠.mkv"))

    def test_get_item_strict_returns_none_when_parent_missing(self):
        """严格查询：父目录根本不存在时返回 None（不抛错）——新季首次
        整理就靠这条，否则每次进新目录都会失败。"""
        client = self._media_client()
        storage = self._make_storage(client=client)
        self._use_direct_query(client)
        self.assertIsNone(storage.get_item_strict("/新季/Season 1/宝珠.mkv"))

    def test_get_item_strict_raises_without_client(self):
        """严格查询：client 未注入时抛 StorageQueryError（MP 安全跳过）。"""
        storage = self._make_storage()
        with self.assertRaises(self.storage_mod.StorageQueryError):
            storage.get_item_strict("/媒体库/宝珠.mkv")

    def test_get_item_strict_raises_when_listing_fails(self):
        """严格查询：直接查询本身失败且 u115 降级不可用时抛错，不许把
        “查不出来”认成“不存在”。"""
        from unittest import mock

        client = self._media_client()
        storage = self._make_storage(client=client)
        with mock.patch.object(
            self.storage_mod, "_p115_get_id_to_path",
            side_effect=RuntimeError("接口 500"),
        ):
            with self.assertRaises(self.storage_mod.StorageQueryError):
                storage.get_item_strict("/媒体库/宝珠.mkv")

    def test_get_item_strict_ignores_stale_cache(self):
        """严格查询不许认 30 分钟 TTL 缓存：缓存里有“幽灵”条目、115 上
        根本没这个文件时，必须返回 None——这是 E252 假成功的来源之一。"""
        client = self._media_client(listings=[])
        storage = self._make_storage(client=client)
        self._use_direct_query(client)
        storage.id_cache.add_cache(id=999, directory="/媒体库/幽灵.mkv")
        storage.item_cache.add_cache(id=999, item={
            "path": "/媒体库/幽灵.mkv", "id": 999, "size": 1860000000,
            "modify_time": 1700000000, "pickcode": "pc1", "is_dir": False,
        })
        # 非严格查询认缓存（旧假成功的来源），严格查询不许认。
        self.assertIsNotNone(
            storage.get_file_item(
                storage="115网盘Plus", path="/媒体库/幽灵.mkv"
            )
        )
        self.assertIsNone(storage.get_item_strict("/媒体库/幽灵.mkv"))

    # -- list_strict --

    def test_list_strict_returns_children(self):
        """严格列举：返回目录下的子项。"""
        client = self._media_client(
            [_raw_file_item(1, "a.mkv", 10), _raw_file_item(2, "b.mkv", 20)]
        )
        storage = self._make_storage(client=client)
        item = SimpleNamespace(
            storage="115网盘Plus", fileid="10", path="/媒体库/", type="dir"
        )
        result = storage.list_strict(item)
        self.assertEqual([c.name for c in result], ["a.mkv", "b.mkv"])

    def test_list_strict_raises_without_client(self):
        """严格列举：client 未注入时抛错。"""
        storage = self._make_storage()
        item = SimpleNamespace(
            storage="115网盘Plus", fileid="10", path="/媒体库/", type="dir"
        )
        with self.assertRaises(self.storage_mod.StorageQueryError):
            storage.list_strict(item)

    def test_list_strict_raises_when_listing_fails(self):
        """严格列举：列举失败时抛错，不许返回空列表蒙混。"""
        client = self._media_client()
        client.raise_on = {"fs_files": RuntimeError("接口 500")}
        storage = self._make_storage(client=client)
        item = SimpleNamespace(
            storage="115网盘Plus", fileid="10", path="/媒体库/", type="dir"
        )
        with self.assertRaises(self.storage_mod.StorageQueryError):
            storage.list_strict(item)

    # -- get_folder 双约定 --

    def _season_client(self):
        client = self._media_client(
            [_raw_file_item(20, "Season 1", 0, is_dir=True)],
            dir_ids={"/媒体库/Season 1": 20},
        )
        return client

    def test_get_folder_single_arg_interface(self):
        """整理链的调用方式：get_folder(path) 一个参数，不能报 TypeError。"""
        storage = self._make_storage(client=self._season_client())
        self._use_direct_query(storage.client)
        item = storage.get_folder("/媒体库/Season 1")
        self.assertIsNotNone(item)
        self.assertEqual(item.name, "Season 1")
        self.assertEqual(item.type, "dir")

    def test_get_folder_two_arg_table_call(self):
        """get_module 方法表的调用方式：get_folder(storage, path) 仍要认。"""
        storage = self._make_storage(client=self._season_client())
        self._use_direct_query(storage.client)
        item = storage.get_folder("115网盘Plus", "/媒体库/Season 1")
        self.assertIsNotNone(item)
        self.assertEqual(item.name, "Season 1")
        # 存储名不对时返回 None。
        self.assertIsNone(storage.get_folder("115网盘", "/媒体库/Season 1"))

    def test_get_folder_single_arg_creates_missing_dir(self):
        """整理链的调用方式：目录不存在时单参调用也要能创建出来。"""
        storage = self._make_storage(client=_MakedirsListingClient())
        self._use_direct_query(storage.client)
        storage.client.dir_ids["/媒体库"] = 10
        storage.client.dir_listings[10] = []
        item = storage.get_folder("/媒体库/新季")
        self.assertIsNotNone(item)
        self.assertEqual(item.name, "新季")
        self.assertEqual(item.type, "dir")

    # -- 上传 / 移动 / 复制的大小核对（假成功回归） --

    def _upload_target(self):
        return SimpleNamespace(
            storage="115网盘Plus", path="/媒体库/", type="dir", fileid="10"
        )

    def test_upload_file_rejects_zero_size_target(self):
        """上传：引擎报成功、但 115 上目标是 0 字节时，返回 None（不报
        成功）——否则 MP 会记“成功 + 0.00 B”而 115 上根本没文件。"""
        client = self._media_client([_raw_file_item(555, "f.mkv", 0)])
        storage = self._make_storage(
            client=client, upload_service=_FakeUploadService()
        )
        self._use_direct_query(client)
        with tempfile.TemporaryDirectory() as tmp:
            local = Path(tmp) / "f.mkv"
            local.write_bytes(b"x" * 100)
            self.assertIsNone(
                storage.upload_file(self._upload_target(), local, "f.mkv")
            )

    def test_upload_file_returns_item_when_size_matches(self):
        """上传：目标存在且大小与本地一致时，返回目标项。"""
        client = self._media_client([_raw_file_item(555, "f.mkv", 100)])
        storage = self._make_storage(
            client=client, upload_service=_FakeUploadService()
        )
        self._use_direct_query(client)
        with tempfile.TemporaryDirectory() as tmp:
            local = Path(tmp) / "f.mkv"
            local.write_bytes(b"x" * 100)
            item = storage.upload_file(self._upload_target(), local, "f.mkv")
        self.assertIsNotNone(item)
        self.assertEqual(item.name, "f.mkv")
        self.assertEqual(item.size, 100)

    def test_move_rejects_size_mismatch(self):
        """移动：fs_move 成功、但目标大小与源对不上时，返回 False。"""
        client = self._media_client([_raw_file_item(888, "宝珠.mkv", 999)])
        storage = self._make_storage(client=client)
        self._use_direct_query(client)
        self.assertFalse(storage.move(self._source_item(size=1000), "/媒体库", "宝珠.mkv"))

    def test_move_returns_true_when_size_matches(self):
        """移动：目标存在且大小一致时，返回 True。"""
        client = self._media_client([_raw_file_item(888, "宝珠.mkv", 1000)])
        storage = self._make_storage(client=client)
        self._use_direct_query(client)
        self.assertTrue(storage.move(self._source_item(size=1000), "/媒体库", "宝珠.mkv"))

    def test_copy_rejects_size_mismatch(self):
        """复制：目标出现但大小与源对不上时，返回 False。"""
        client = _CopyAppendingClient(
            new_item=_raw_file_item(888, "宝珠.mkv", 999), target_cid=10
        )
        client.dir_ids["/媒体库"] = 10
        client.dir_listings[10] = [_raw_file_item(100, "其他.mkv", 500)]
        storage = self._make_storage(client=client)
        self.assertFalse(storage.copy(self._source_item(size=1000), "/媒体库", "宝珠.mkv"))

    def test_copy_returns_true_when_size_matches(self):
        """复制：目标出现且大小一致时，返回 True。"""
        client = _CopyAppendingClient(
            new_item=_raw_file_item(888, "宝珠.mkv", 1000), target_cid=10
        )
        client.dir_ids["/媒体库"] = 10
        client.dir_listings[10] = [_raw_file_item(100, "其他.mkv", 500)]
        storage = self._make_storage(client=client)
        self.assertTrue(storage.copy(self._source_item(size=1000), "/媒体库", "宝珠.mkv"))


if __name__ == "__main__":
    unittest.main()
