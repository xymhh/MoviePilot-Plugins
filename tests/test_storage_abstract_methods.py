"""回归单测：P115Storage 必须能以真实 MP StorageBase 实例化（3.1.3）。

3.1.2 教训：3.1.2 的修复让插件常驻一个 ``P115Storage()`` 实例并把它交给
MP 核心整理链（``storage_oper_selection``），但 ``P115Storage`` 继承的 MP
``StorageBase``（ABCMeta）有 16 个抽象方法，``P115Storage`` 只实现了 6 个
（create_folder、get_folder、get_item、detail、copy、move），缺 10 个——
真机安装时直接报
``Can't instantiate abstract class P115Storage without an ...``。

本测试不用 tests 里的 ``FakeStorageBase`` 桩：按真实文件路径加载
moviepilot-core 的 ``app/modules/filemanager/storages/__init__.py`` 里的
``StorageBase``（只把它的重依赖打桩：tqdm、app.application.storage、
app.foundation.crypto、app.runtime.log/progress、app.schemas.*），再把
``driver/p115/storage.py`` 在隔离包名下重新加载一次，让它继承这个真类，
断言 ``P115Storage()`` 能构造且 10 个方法都是真实现。
"""

from __future__ import annotations

import importlib.util
import logging
import os
import sys
import types
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__))))

from test_driver_p115_phase_a import FakeP115Client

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

#: MP StorageBase 的 16 个抽象方法（moviepilot-core 同名文件）。
EXPECTED_ABSTRACT_METHODS = frozenset({
    "init_storage", "check", "list", "create_folder", "get_folder",
    "get_item", "delete", "rename", "download", "upload", "detail",
    "copy", "move", "link", "softlink", "usage",
})

#: 3.1.2 缺的 10 个抽象方法（3.1.3 补齐）。
NEW_METHODS = (
    "init_storage", "check", "list", "delete", "rename",
    "download", "upload", "link", "softlink", "usage",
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
    "csx313test", "csx313test.driver", "csx313test.driver.p115",
    "csx313test.driver.p115.storage", "csx313test.driver.p115.cache",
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
        "app.runtime.log", logger=logging.getLogger("csx313test")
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
    _make_package("csx313test", REPO_ROOT / "plugins.v3" / "cloudsubscribex")
    _make_package("csx313test.driver", REPO_ROOT / "plugins.v3" / "cloudsubscribex" / "driver")
    _make_package("csx313test.driver.p115", driver_dir)
    spec = importlib.util.spec_from_file_location(
        "csx313test.driver.p115.storage", DRIVER_STORAGE_PATH
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules["csx313test.driver.p115.storage"] = module
    spec.loader.exec_module(module)
    return module


class TestP115StorageAbstractMethods(unittest.TestCase):
    """P115Storage 对真实 StorageBase：能构造、10 个方法都在且是真实现。"""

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
        # 整个类。跳过必须发生在装桩之前——setUpClass 抛错时 tearDownClass
        # 不会执行，装过的桩会泄漏给后面的测试（3.1.3 的 PR #35 在 CI 里
        # 就是这么把 test_u115cs_upload_progress 拖垮的）。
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

    def _make_storage(self, client=None):
        return self.storage_mod.P115Storage(client=client)

    def test_real_storage_base_has_16_abstract_methods(self):
        """先自证：加载的确实是真 StorageBase（16 个抽象方法）。"""
        self.assertEqual(
            self.real_base.__abstractmethods__, EXPECTED_ABSTRACT_METHODS,
        )

    def test_p115_storage_instantiates_against_real_storage_base(self):
        """3.1.2 的真机失败点：P115Storage() 必须能构造，不再报抽象类错误。"""
        storage = self._make_storage()
        self.assertIsInstance(storage, self.real_base)
        self.assertEqual(self.storage_mod.P115Storage.__abstractmethods__, frozenset())

    def test_p115_storage_still_inherits_storage_base(self):
        """不要走“去掉 StorageBase 父类”那条路：父类必须还在。"""
        self.assertTrue(issubclass(self.storage_mod.P115Storage, self.real_base))

    def test_new_methods_defined_on_p115_storage(self):
        """10 个新方法都定义在 P115Storage 自身上（不是继承来的空壳）。"""
        for name in NEW_METHODS:
            self.assertIn(
                name, self.storage_mod.P115Storage.__dict__,
                f"{name} 应由 P115Storage 自己实现",
            )

    def test_super_init_runs_storage_helper(self):
        """__init__ 调了 super().__init__()：StorageHelper 跑起来了。"""
        storage = self._make_storage()
        self.assertIsInstance(storage.storagehelper, _StubStorageHelper)

    def test_check_reflects_client_presence(self):
        """check()：没 client 不可用，有 client 可用。"""
        self.assertFalse(self._make_storage().check())
        self.assertTrue(self._make_storage(client=object()).check())

    def test_init_storage_is_noop(self):
        """init_storage()：客户端由驱动注入，本方法无事可做但必须存在。"""
        self.assertIsNone(self._make_storage().init_storage())

    def test_link_and_softlink_unsupported(self):
        """115 不支持硬链接/软链接：明确返回 False。"""
        storage = self._make_storage()
        item = SimpleNamespace(storage="115网盘Plus", path="/a.txt")
        self.assertFalse(storage.link(item, Path("/tmp/a.txt")))
        self.assertFalse(storage.softlink(item, Path("/tmp/a.txt")))

    def test_list_delegates_to_list_dir(self):
        """list() 走 _list_dir：假 client 列出根目录的两项。"""
        client = FakeP115Client()
        client.dir_listings[0] = [
            {"fid": 1, "n": "a.txt", "s": 10, "pc": "pc1", "pid": 0},
            {"cid": 2, "n": "sub", "pid": 0},
        ]
        storage = self._make_storage(client=client)
        item = SimpleNamespace(storage="115网盘Plus", type="dir", path="/", fileid="0")
        result = storage.list(item)
        self.assertEqual([child.name for child in result], ["a.txt", "sub"])

    def test_delete_and_rename_delegate_to_client(self):
        """delete()/rename() 走 delete_file/rename_file：假 client 返回成功。"""
        storage = self._make_storage(client=FakeP115Client())
        item = SimpleNamespace(
            storage="115网盘Plus", fileid="1", type="file", path="/a.txt"
        )
        self.assertTrue(storage.delete(item))
        self.assertTrue(storage.rename(item, "b.txt"))

    def test_usage_delegates_to_storage_usage(self):
        """usage() 走 storage_usage：假 client 的容量换算成可用容量。"""
        client = FakeP115Client()
        storage = self._make_storage(client=client)
        usage = storage.usage()
        self.assertEqual(usage.total, client.index_total)
        self.assertEqual(usage.available, client.index_total - client.index_used)

    def test_download_and_upload_return_none_without_client(self):
        """download()/upload() 没 client 时返回 None（与旧方法行为一致）。"""
        storage = self._make_storage()
        item = SimpleNamespace(storage="115网盘Plus", path="/a.txt", name="a.txt")
        self.assertIsNone(storage.download(item))
        self.assertIsNone(storage.upload(item, Path("/tmp/a.txt")))


if __name__ == "__main__":
    unittest.main()
