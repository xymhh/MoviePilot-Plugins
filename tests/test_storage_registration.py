"""回归单测：无 Cookie 时 115网盘Plus 存储类型仍注册（3.1.2）。

3.1.1 教训：CSX 的 ``get_module`` 只在驱动就绪（配了 115 Cookie）时才
并入 17 个存储方法；全新安装未配 Cookie 时 ``_driver_p115`` 是 None，
存储方法一个都没声明，MP 存储设置页反复报
“不支持的存储类型：115网盘Plus”。

本测试用真实 v3 壳（``test_driver_p115_phase_a._load_shell_module``）
验证：驱动未就绪时 ``get_module()`` 仍返回 7 个下载器方法 + 17 个
存储方法。与 3.1.0 那次“桩遮住 core.services”的教训一样，注册检查
必须跑在能真实 import 插件模块的环境下，不能只看桩上的方法表；
另加一条 AST 断言兜底：``get_module`` 源码里不得再出现驱动门控。
"""

from __future__ import annotations

import ast
import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__))))

from test_driver_p115_phase_a import _load_shell_module  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent
SHELL_PATH = REPO_ROOT / "plugins.v3" / "cloudsubscribex" / "__init__.py"

DOWNLOADER_METHODS = (
    "search_torrents", "download", "list_torrents", "torrent_files",
    "start_torrents", "stop_torrents", "remove_torrents",
)

#: P115Storage.get_module 声明的 17 个存储方法（与 P115DiskX 对齐）。
STORAGE_METHODS = (
    "storage_manage", "list_files", "any_files", "download_file",
    "upload_file", "delete_file", "rename_file", "get_file_item",
    "get_file_item_strict", "get_parent_item", "snapshot_storage",
    "storage_usage", "support_transtype", "create_folder", "get_folder",
    "exists", "get_item",
)


class TestStorageRegistration(unittest.TestCase):
    """壳接线：无 Cookie 时 get_module 仍声明 17 个存储方法。"""

    _prev_shell = None
    shell = None
    storage_mod = None

    @classmethod
    def setUpClass(cls):
        cls._prev_shell = sys.modules.get("cloudsubscribex")
        cls.shell = _load_shell_module()
        storage_mod = sys.modules.get("cloudsubscribex.driver.p115.storage")
        assert storage_mod is not None, (
            "驱动存储模块未加载：test_driver_p115_phase_a 应在 import 时加载它"
        )
        cls.storage_mod = storage_mod

    @classmethod
    def tearDownClass(cls):
        if cls._prev_shell is None:
            sys.modules.pop("cloudsubscribex", None)
        else:
            sys.modules["cloudsubscribex"] = cls._prev_shell

    def _bare_plugin(self):
        plugin = self.shell.CloudSubscribeX.__new__(self.shell.CloudSubscribeX)
        # get_module 要的 7 个下载器方法。
        for name in DOWNLOADER_METHODS:
            setattr(plugin, name, lambda *a, **k: None)
        plugin._driver_p115 = None
        return plugin

    def test_get_module_without_driver_registers_storage_methods(self):
        """无 Cookie（驱动未就绪）时 get_module 仍含 17 个存储方法。"""
        plugin = self._bare_plugin()
        modules = plugin.get_module()
        self.assertEqual(
            len(DOWNLOADER_METHODS) + len(STORAGE_METHODS), len(modules),
            "get_module 应返回 7 个下载器方法 + 17 个存储方法，实际：%s"
            % sorted(modules),
        )
        for name in STORAGE_METHODS:
            self.assertIn(name, modules)

    def test_storage_methods_come_from_resident_storage(self):
        """存储方法绑定在插件常驻的 P115Storage 实例上（无 client）。"""
        plugin = self._bare_plugin()
        modules = plugin.get_module()
        storage = plugin._get_p115_storage()
        self.assertIsInstance(storage, self.storage_mod.P115Storage)
        self.assertIsNone(storage.client)
        for name in STORAGE_METHODS:
            bound = modules[name]
            self.assertIs(
                getattr(bound, "__self__", None), storage,
                f"{name} 应绑定到常驻存储对象，而不是驱动 storage 或桩",
            )

    def test_get_module_with_driver_ready_uses_same_resident_storage(self):
        """驱动就绪后仍走常驻存储对象，不再读 driver.get_module()。"""
        plugin = self._bare_plugin()
        fake_driver = SimpleNamespace(
            disk_name="115网盘Plus",
            client=object(),
            upload_service=object(),
            get_module=lambda: {
                "storage_manage": lambda *a, **k: None,
                "list_files": lambda *a, **k: None,
                "support_transtype": lambda *a, **k: None,
            },
        )
        plugin._driver_p115 = fake_driver
        modules = plugin.get_module()
        self.assertEqual(
            len(DOWNLOADER_METHODS) + len(STORAGE_METHODS), len(modules),
        )
        for name in STORAGE_METHODS:
            self.assertIn(name, modules)
            self.assertIs(
                getattr(modules[name], "__self__", None),
                plugin._get_p115_storage(),
                f"{name} 应绑定到常驻存储对象",
            )

    def test_uninitialized_storage_strict_query_raises_storage_query_error(self):
        """无 client 时严格查询抛 StorageQueryError（不是 RuntimeError）。

        MP 的覆盖保护要求区分“不存在”和“查不出来”：状态无法确认时必须
        抛 StorageQueryError（MP 会安全跳过本次整理），返回 None 会被当成
        “确认不存在”去覆盖。
        """
        storage = self.storage_mod.P115Storage()
        self.assertIsNone(storage.client)
        with self.assertRaises(self.storage_mod.StorageQueryError):
            storage.get_file_item_strict("115网盘Plus", "/x")
        with self.assertRaises(self.storage_mod.StorageQueryError):
            storage.get_file_item_strict("115网盘Plus", Path("/x"))

    def test_driver_ready_syncs_client_into_resident_storage(self):
        """驱动建好后 client/upload_service 换进常驻存储对象；驱动没了置空。"""
        plugin = self._bare_plugin()
        storage = plugin._get_p115_storage()
        self.assertIsNone(storage.client)
        client, upload_service = object(), object()
        plugin._driver_p115 = SimpleNamespace(
            client=client, upload_service=upload_service,
        )
        plugin._sync_p115_storage_client()
        self.assertIs(storage.client, client)
        self.assertIs(storage.upload_service, upload_service)
        plugin._driver_p115 = None
        plugin._sync_p115_storage_client()
        self.assertIsNone(storage.client)
        self.assertIsNone(storage.upload_service)

    def test_get_module_has_no_driver_gate(self):
        """AST 兜底：get_module 的可执行代码里不得再出现驱动就绪门控。"""
        tree = ast.parse(SHELL_PATH.read_text(encoding="utf-8"))
        get_module = next(
            node for node in ast.walk(tree)
            if isinstance(node, ast.FunctionDef) and node.name == "get_module"
        )
        # 跳过 docstring，只看可执行语句（文档里提 _driver_p115 不算门控）。
        body = list(get_module.body)
        if (
            body
            and isinstance(body[0], ast.Expr)
            and isinstance(body[0].value, ast.Constant)
            and isinstance(body[0].value.value, str)
        ):
            body = body[1:]
        code = "\n".join(ast.dump(node) for node in body)
        self.assertNotIn(
            "_driver_p115", code,
            "get_module 不得再按 _driver_p115 是否就绪决定是否声明存储方法",
        )
        self.assertIn(
            "_get_p115_storage", code,
            "get_module 应始终从常驻存储对象取 17 个存储方法",
        )


class TestStorageIdMatching(unittest.TestCase):
    """回归单测：存储操作对象按存储实例编号也能认出来。

    2026-12-09 线上事故：18:37–19:05 的整理全失败，MP 整理历史
    errmsg 全是“不支持的存储类型：storage-e6a9e21e134d4be79cfe97cba103c13d”。
    115网盘Plus 的存储驱动是 CSX 自己注册的，但 ``_is_mine`` 与
    ``storage_oper_selection`` 只认存储名“115网盘Plus”；MP 整理链有时
    拿存储实例编号（``storage-<32位hex>``）索要操作对象，对不上号就
    没人应答，MP 回退到内置存储表又查无此存储，直接报不支持。
    修法：名与编号都认，编号从 MP 的 Storages 配置里按 type/name 解析。
    """

    STORAGE_ID = "storage-e6a9e21e134d4be79cfe97cba103c13d"
    OTHER_ID = "storage-8e3066cec5195687be28fc5f90bb2cbe"

    _prev_shell = None
    shell = None
    storage_mod = None

    @classmethod
    def setUpClass(cls):
        cls._prev_shell = sys.modules.get("cloudsubscribex")
        cls.shell = _load_shell_module()
        storage_mod = sys.modules.get("cloudsubscribex.driver.p115.storage")
        assert storage_mod is not None, (
            "驱动存储模块未加载：test_driver_p115_phase_a 应在 import 时加载它"
        )
        cls.storage_mod = storage_mod

    @classmethod
    def tearDownClass(cls):
        if cls._prev_shell is None:
            sys.modules.pop("cloudsubscribex", None)
        else:
            sys.modules["cloudsubscribex"] = cls._prev_shell

    def _storage(self):
        storage = self.storage_mod.P115Storage()
        storage._storage_ids_cache = None
        storage._storage_ids_cached_at = 0.0
        return storage

    def test_is_mine_matches_disk_name(self):
        """存储名仍认（现有通路不受影响）。"""
        self.assertTrue(self._storage()._is_mine("115网盘Plus"))

    def test_is_mine_matches_registered_storage_id(self):
        """登记在本存储名下的实例编号也认，其他编号不认。"""
        storage_mod = self.storage_mod
        prev = storage_mod._resolve_storage_ids
        storage_mod._resolve_storage_ids = lambda name: {self.STORAGE_ID}
        try:
            storage = self._storage()
            self.assertTrue(storage._is_mine(self.STORAGE_ID))
            self.assertFalse(storage._is_mine(self.OTHER_ID))
            self.assertFalse(storage._is_mine("local"))
            self.assertFalse(storage._is_mine("u115"))
        finally:
            storage_mod._resolve_storage_ids = prev

    def test_resolve_storage_ids_reads_mp_config(self):
        """编号从 MP 的 Storages 配置里按 type/name 解析。"""
        import sys as _sys
        import types as _types

        config = _types.SimpleNamespace(
            get=lambda key: [
                {
                    "type": "115网盘Plus",
                    "name": "115网盘Plus",
                    "id": self.STORAGE_ID,
                    "config": {},
                },
                {"type": "u115", "name": "115网盘", "id": self.OTHER_ID},
                {"type": "local", "name": "本地"},
            ]
        )
        saved = {}
        for name in (
            "app",
            "app.application",
            "app.application.configuration",
            "app.schemas.types",
        ):
            saved[name] = _sys.modules.get(name)
        try:
            for name in ("app", "app.application"):
                mod = _types.ModuleType(name)
                mod.__path__ = []
                _sys.modules[name] = mod
            conf_mod = _types.ModuleType("app.application.configuration")
            conf_mod.get_configured_system_config = lambda: config
            _sys.modules["app.application.configuration"] = conf_mod
            types_mod = _types.ModuleType("app.schemas.types")
            types_mod.SystemConfigKey = _types.SimpleNamespace(
                Storages="Storages"
            )
            _sys.modules["app.schemas.types"] = types_mod
            ids = self.storage_mod._resolve_storage_ids("115网盘Plus")
            self.assertEqual(ids, {self.STORAGE_ID})
        finally:
            for name, mod in saved.items():
                if mod is None:
                    _sys.modules.pop(name, None)
                else:
                    _sys.modules[name] = mod

    def test_storage_oper_selection_answers_for_storage_id(self):
        """事件索要操作对象时，传实例编号也能拿到存储对象。"""
        storage_mod = self.storage_mod
        prev = storage_mod._resolve_storage_ids
        storage_mod._resolve_storage_ids = lambda name: {self.STORAGE_ID}
        try:
            plugin = self.shell.CloudSubscribeX.__new__(
                self.shell.CloudSubscribeX
            )
            storage = self._storage()
            plugin._driver_p115 = SimpleNamespace(
                disk_name="115网盘Plus", storage=storage
            )
            event = SimpleNamespace(
                event_data=SimpleNamespace(
                    storage=self.STORAGE_ID, storage_oper=None
                )
            )
            plugin.storage_oper_selection(event)
            self.assertIs(event.event_data.storage_oper, storage)
            event2 = SimpleNamespace(
                event_data=SimpleNamespace(
                    storage=self.OTHER_ID, storage_oper=None
                )
            )
            plugin.storage_oper_selection(event2)
            self.assertIsNone(event2.event_data.storage_oper)
        finally:
            storage_mod._resolve_storage_ids = prev


if __name__ == "__main__":
    unittest.main()
