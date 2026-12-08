"""阶段 D 清理工作单测：@classmethod bug 修复 + Lite 模式删除。

覆盖（按任务书）：

1. Lite 三串零残留（读源码断言）：``cs_lite_mode`` / ``_cs_lite_mode`` /
   ``_apply_lite_mode`` 在插件源码（``plugins.v3/cloudsubscribex`` 的 .py，
   不含编译产物 ``dist/`` 与 ``__pycache__``）与前端源码
   （``frontend/cloudsubscribex/src`` 的 .js/.vue）里一个都不能剩。
   含 ``lite`` 子串的无关词（SQLite、literal_binds 等）不在此列。
2. 配置加载后无 ``cs_lite_mode`` 键：真实 ``core/config.py`` 的
   ``UIConfig.get_default_config()`` 与 ``is_plugin_config_key``；同时断言
   原来被 ``_apply_lite_mode`` 压掉的 10 个标志仍保留各自的配置默认值
   （第 11 个 ``organize_after_transfer`` 早在 v1.30.0 随漏斗接管退役，
   ``config_normalize`` 已把它列为废弃键，不在默认配置里）。
3. ``api_vue_start_sync`` 作为实例方法可调用：AST（无 ``@classmethod``、
   首参 ``self``；邻近的 ``_positive_ints`` 仍是合法 ``@classmethod``，
   不许顺手改掉）+ 动态（按 MP 调用方式实例化 ``SyncApi``，
   ``_submit_sync_operation`` 与数据库一律 mock，默认分支与 ``wait=True``
   分支都能通）。
4. 注册表里 ``/sync/start`` 仍在且对应实例方法：AST 核对
   ``registration.py`` 里该条目的 endpoint 是 ``self.api_vue_start_sync``，
   结合第 3 条的动态断言（类属性是普通函数，实例上取到的是绑定方法）。

加载方式：沿用仓库 ``tests/plugin_env.py`` 的 mock 环境 + ``unittest``
（pytest 跑不起来）。只加载本次清理直接涉及的真实模块
（``core/config``、``core/api/sync`` 及其轻量依赖）；不加载插件壳，
壳的 Lite 删除用 AST 断言。``sys.modules`` 隔离：``setUpModule`` 快照
``cloudsubscribex`` / ``app`` 名字空间，``tearDownModule`` 完整恢复，
避免污染后续测试。

不发任何真实网络请求，不碰数据库。
"""

import ast
import inspect
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

REPO_ROOT = Path(__file__).resolve().parents[1]
V3_DIR = REPO_ROOT / "plugins.v3" / "cloudsubscribex"
sys.path.insert(0, str(REPO_ROOT / "tests"))

from plugin_env import (  # noqa: E402
    install_app_mocks,
    load_module,
    register_module,
    register_package,
    set_media_type,
)
import plugin_env  # noqa: E402

# Lite 模式三串：源码里一个都不能剩。唯一例外是
# domain/config_normalize.py 里的废弃键登记（阶段 D 集成收尾所加）：
# 旧用户配置里残留的 cs_lite_mode 要在 normalize 里静默丢弃，否则会
# 走白名单循环记一条忽略警告。该登记不是 Lite 模式行为，只是一行
# 迁移墓碑，因此零残留断言把它排除在外。
LITE_STRINGS = ("cs_lite_mode", "_cs_lite_mode", "_apply_lite_mode")
LITE_TOMBSTONE_ALLOWLIST = {
    ("plugins.v3/cloudsubscribex/domain/config_normalize.py", "cs_lite_mode"),
}

# 原来被 _apply_lite_mode 压掉的 11 个标志（去掉 _ 前缀即配置键）与它们
# 各自的配置默认值（core/config.py 实测值）。organize_after_transfer
# 不在其中：它早在 v1.30.0 随漏斗接管退役，config_normalize 已列为废弃键。
FORMERLY_SUPPRESSED_DEFAULTS = {
    "organize_after_upload": False,
    "mp_organize_after_share_save": True,
    "strm_generate_enabled": True,
    "strm_full_scan_enabled": False,
    "strm_increment_enabled": True,
    "organize_schedule_enabled": False,
}

_SNAPSHOT_NAMESPACES = ("cloudsubscribex", "app")
_STATE = {"snapshot": None, "config": None, "sync_api": None}


class _StubTTLCache(dict):
    """app.core.cache.TTLCache 最小桩：dict 语义 + 构造参数透传。

    utils/cache.py 的 _PlatformTTLCache 只在 import 时构造一个实例，
    不发任何请求；set/delete/exists/pop 走 dict 即可。
    """

    def __init__(self, *args, **kwargs):
        super().__init__()
        self.region = kwargs.get("region", "")
        self.maxsize = kwargs.get("maxsize", 0)
        self.ttl = kwargs.get("ttl", 0)

    def set(self, key, value, **kwargs):
        self[key] = value

    def delete(self, key, **kwargs):
        self.pop(key, None)

    def exists(self, key, **kwargs):
        return key in self


class _FakeMetaInfo:
    """app.core.metainfo.MetaInfo 最小桩。"""

    def __init__(self, title=""):
        self.title = str(title or "")


class _NoDatabase:
    """数据库桩：默认分支不许碰 DB，碰到即炸，证明调用没走数据库。"""

    def __init__(self, *args, **kwargs):
        raise AssertionError("单测默认分支不应访问数据库")

    def __call__(self, *args, **kwargs):
        raise AssertionError("单测默认分支不应访问数据库")


def _snapshot_modules():
    snapshot = {}
    for name, module in list(sys.modules.items()):
        if name.split(".")[0] in _SNAPSHOT_NAMESPACES:
            snapshot[name] = (module, dict(vars(module)))
    return snapshot


def _restore_modules(snapshot):
    for name in [
        n for n in list(sys.modules)
        if n.split(".")[0] in _SNAPSHOT_NAMESPACES and n not in snapshot
    ]:
        del sys.modules[name]
    for name, (module, attrs) in snapshot.items():
        if sys.modules.get(name) is not module:
            sys.modules[name] = module
        vars(module).clear()
        vars(module).update(attrs)


def _evict_non_v3(module_name):
    """驱逐先跑测试留下的非 v3 同名模块，避免真实加载被旧桩遮住。"""
    existing = sys.modules.get(module_name)
    if existing is not None and "plugins.v3" not in str(
            getattr(existing, "__file__", "")):
        sys.modules.pop(module_name, None)


def _ensure_loaded():
    """加载真实 core/config 与 core/api/sync（只做一次）。"""
    if _STATE["config"] is not None:
        return _STATE
    _STATE["snapshot"] = _snapshot_modules()
    _orig_bind_real_path = plugin_env._bind_real_path
    try:
        install_app_mocks(
            "app.core", "app.core.cache", "app.core.config",
            "app.core.metainfo", "app.db", "app.db.subscribe_oper",
            "app.helper", "app.helper.mediaserver",
            "app.application", "app.application.mediaserver",
            "app.log", "app.schemas", "app.schemas.types",
            "cloudsubscribex", "cloudsubscribex.core",
            "cloudsubscribex.core.api", "cloudsubscribex.search",
            "cloudsubscribex.utils",
        )
        # 置空 _bind_real_path：否则占位包会被绑回 plugins.v3（见阶段 C 测试）。
        plugin_env._bind_real_path = lambda module, parts: None
        for name, rel in (
            ("cloudsubscribex", ""),
            ("cloudsubscribex.core", "core"),
            ("cloudsubscribex.core.api", "core/api"),
            ("cloudsubscribex.search", "search"),
            ("cloudsubscribex.utils", "utils"),
        ):
            register_package(name, paths=[str(V3_DIR / rel)] if rel else [str(V3_DIR)])
        set_media_type()
        register_module("app.core.cache", TTLCache=_StubTTLCache)
        register_module("app.core.metainfo", MetaInfo=_FakeMetaInfo)
        # 默认分支（不选订阅）不碰数据库：SessionFactory / SubscribeOper
        # 用一碰即炸的桩，证明调用没走数据库。
        register_module("app.db", SessionFactory=_NoDatabase)
        register_module("app.db.subscribe_oper", SubscribeOper=_NoDatabase)
        # utils/notify_template 依赖 jinja2（单测环境未装）：config.py
        # 只用它的 DEFAULT_TEMPLATES，用空 dict 桩代替。
        register_module(
            "cloudsubscribex.notify.templates", DEFAULT_TEMPLATES={}
        )
        # get_default_config 的动态默认值收集会 import 驱动/搜索渠道注册表
        # 与签到契约——本次只验证字面默认值，全部桩成空，避免拉起重依赖。
        # P5-4：驱动侧已改读 domain.driver_registry（真实模块只依赖标准库
        # + app.log，未注册时返回 []，与这里的空桩等价）；drive.scanner 的
        # 空桩保留，仅供仍 import 旧路径的模块使用。
        register_module(
            "cloudsubscribex.domain.driver_registry",
            DriverRegistry=type(
                "DriverRegistry", (), {"get_definitions": staticmethod(lambda: [])}
            ),
        )
        register_module(
            "cloudsubscribex.search_core.scanner",
            SearchSourceRegistry=type(
                "SearchSourceRegistry",
                (),
                {"get_definitions": staticmethod(lambda: [])},
            ),
        )
        register_module(
            "cloudsubscribex.core.checkin_manager",
            get_checkin_definitions=lambda: {},
        )
        for module_name, rel_path in (
            ("cloudsubscribex.core.delegation", "plugins.v3/cloudsubscribex/core/delegation.py"),
            ("cloudsubscribex.core.cloud", "plugins.v3/cloudsubscribex/core/cloud.py"),
            ("cloudsubscribex.core.search", "plugins.v3/cloudsubscribex/core/search.py"),
            ("cloudsubscribex.core.media", "plugins.v3/cloudsubscribex/core/media.py"),
            ("cloudsubscribex.search_core.matching", "plugins.v3/cloudsubscribex/search_core/matching.py"),
            ("cloudsubscribex.search_core.types", "plugins.v3/cloudsubscribex/search_core/types.py"),
            ("cloudsubscribex.utils.cache", "plugins.v3/cloudsubscribex/utils/cache.py"),
            ("cloudsubscribex.core.config_normalize", "plugins.v3/cloudsubscribex/core/config_normalize.py"),
            ("cloudsubscribex.core.config", "plugins.v3/cloudsubscribex/core/config.py"),
            ("cloudsubscribex.core.api.sync", "plugins.v3/cloudsubscribex/core/api/sync.py"),
        ):
            _evict_non_v3(module_name)
            load_module(module_name, rel_path)
        _STATE["config"] = sys.modules["cloudsubscribex.core.config"]
        _STATE["sync_api"] = sys.modules["cloudsubscribex.core.api.sync"]
    finally:
        plugin_env._bind_real_path = _orig_bind_real_path
    return _STATE


def setUpModule():
    _ensure_loaded()


def tearDownModule():
    if _STATE["snapshot"] is not None:
        _restore_modules(_STATE["snapshot"])
        _STATE["snapshot"] = None
        _STATE["config"] = None
        _STATE["sync_api"] = None


# ---------------------------------------------------------------------------
# 源码级断言（不加载插件）
# ---------------------------------------------------------------------------

def _iter_source_files():
    """插件 .py 源码（不含 dist/ 编译产物与 __pycache__）+ 前端 src。"""
    for path in V3_DIR.rglob("*.py"):
        if "__pycache__" in path.parts or "dist" in path.parts:
            continue
        yield path
    frontend_src = REPO_ROOT / "frontend" / "cloudsubscribex" / "src"
    for suffix in ("*.js", "*.vue"):
        yield from frontend_src.rglob(suffix)


def _parse_v3(relative_path):
    return ast.parse((V3_DIR / relative_path).read_text(encoding="utf-8"))


def _find_class(tree, class_name):
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef) and node.name == class_name:
            return node
    raise AssertionError(f"找不到类 {class_name}")


def _find_method(class_node, method_name):
    for node in class_node.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) \
                and node.name == method_name:
            return node
    raise AssertionError(f"找不到方法 {method_name}")


class TestLiteZeroResidue(unittest.TestCase):
    def test_lite_strings_zero_residue_in_sources(self):
        """Lite 三串在插件源码与前端源码里零残留。"""
        hits = []
        for path in _iter_source_files():
            text = path.read_text(encoding="utf-8", errors="ignore")
            for needle in LITE_STRINGS:
                if needle in text:
                    rel = str(path.relative_to(REPO_ROOT))
                    if (rel, needle) in LITE_TOMBSTONE_ALLOWLIST:
                        continue
                    hits.append(f"{rel}: {needle}")
        self.assertEqual(hits, [], "Lite 模式仍有残留：\n" + "\n".join(hits))

    def test_shell_lite_removed_ast(self):
        """壳里 Lite 相关定义与调用全部消失（AST）。"""
        tree = _parse_v3("__init__.py")
        names = [
            node.id for node in ast.walk(tree)
            if isinstance(node, ast.Name)
        ] + [
            node.attr for node in ast.walk(tree)
            if isinstance(node, ast.Attribute)
        ]
        self.assertNotIn("_cs_lite_mode", names)
        self.assertNotIn("_apply_lite_mode", names)
        class_node = _find_class(tree, "CloudSubscribeX")
        method_names = {
            node.name for node in class_node.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        }
        self.assertNotIn("_apply_lite_mode", method_names)

    def test_config_lite_key_removed_ast(self):
        """config.py 字面量里没有 cs_lite_mode 键。"""
        tree = _parse_v3("core/config.py")
        literals = [
            node.value for node in ast.walk(tree)
            if isinstance(node, ast.Constant) and isinstance(node.value, str)
        ]
        self.assertNotIn("cs_lite_mode", literals)

    def test_frontend_lite_field_removed(self):
        """前端 transfer.js 里没有 Lite 字段定义。"""
        text = (
            REPO_ROOT / "frontend" / "cloudsubscribex" / "src" / "config"
            / "fields" / "transfer.js"
        ).read_text(encoding="utf-8")
        for needle in LITE_STRINGS:
            self.assertNotIn(needle, text)
        self.assertNotIn("Lite 模式", text)


class TestSyncApiInstanceMethod(unittest.TestCase):
    def test_api_vue_start_sync_is_instance_method_ast(self):
        """api_vue_start_sync 无 @classmethod、首参 self。"""
        tree = _parse_v3("core/api/sync.py")
        class_node = _find_class(tree, "SyncApi")
        method = _find_method(class_node, "api_vue_start_sync")
        decorator_names = [
            ast.unparse(decorator) for decorator in method.decorator_list
        ]
        self.assertNotIn("classmethod", decorator_names)
        self.assertNotIn("staticmethod", decorator_names)
        first_arg = method.args.args[0].arg
        self.assertEqual(first_arg, "self")

    def test_positive_ints_classmethod_untouched(self):
        """邻近的 _positive_ints 仍是合法 @classmethod（cls 首参），不许顺手改。"""
        tree = _parse_v3("core/api/sync.py")
        class_node = _find_class(tree, "SyncApi")
        method = _find_method(class_node, "_positive_ints")
        decorator_names = [
            ast.unparse(decorator) for decorator in method.decorator_list
        ]
        self.assertIn("classmethod", decorator_names)
        self.assertEqual(method.args.args[0].arg, "cls")

    def test_sync_start_registered_as_instance_endpoint(self):
        """注册表 /sync/start 的 endpoint 是 self.api_vue_start_sync。"""
        tree = _parse_v3("core/api/registration.py")
        found = False
        for node in ast.walk(tree):
            if not isinstance(node, ast.Dict):
                continue
            keys = [
                key.value for key in node.keys
                if isinstance(key, ast.Constant)
            ]
            if "path" not in keys or "endpoint" not in keys:
                continue
            values = dict(zip(keys, node.values))
            path_node = values["path"]
            if not isinstance(path_node, ast.Constant):
                continue
            if path_node.value != "/sync/start":
                continue
            endpoint = values["endpoint"]
            self.assertIsInstance(endpoint, ast.Attribute)
            self.assertEqual(endpoint.attr, "api_vue_start_sync")
            self.assertIsInstance(endpoint.value, ast.Name)
            self.assertEqual(endpoint.value.id, "self")
            found = True
        self.assertTrue(found, "注册表里找不到 /sync/start")


# ---------------------------------------------------------------------------
# 动态断言（真实加载的模块）
# ---------------------------------------------------------------------------

class TestConfigNoLiteKey(unittest.TestCase):
    def test_default_config_has_no_lite_key(self):
        """UIConfig 默认配置里无 cs_lite_mode 键。"""
        config = _ensure_loaded()["config"]
        defaults = config.UIConfig.get_default_config()
        self.assertNotIn("cs_lite_mode", defaults)

    def test_lite_key_not_in_whitelist(self):
        """cs_lite_mode 不在配置白名单里（旧值进白名单循环会被丢弃）。"""
        config = _ensure_loaded()["config"]
        self.assertFalse(config.is_plugin_config_key("cs_lite_mode"))

    def test_formerly_suppressed_flags_keep_own_defaults(self):
        """原来被 _apply_lite_mode 压掉的标志删除后保持各自的配置值。"""
        config = _ensure_loaded()["config"]
        defaults = config.UIConfig.get_default_config()
        for key, expected in FORMERLY_SUPPRESSED_DEFAULTS.items():
            self.assertIn(key, defaults, f"配置键缺失：{key}")
            self.assertEqual(
                defaults[key], expected,
                f"{key} 默认值变了：{defaults[key]!r} != {expected!r}",
            )


class TestSyncApiCallable(unittest.TestCase):
    def _make_api(self):
        """按 MP 调用方式实例化 SyncApi：owner 是插件实例替身。"""
        sync_api_mod = _ensure_loaded()["sync_api"]
        owner = SimpleNamespace()
        api = sync_api_mod.SyncApi(owner)
        return api

    def _mock_submit(self, api):
        """mock 掉 _submit_sync_operation。

        注意 OwnerDelegator.__setattr__ 会把赋值转给 owner，必须用
        object.__setattr__ 才能真正写到实例 __dict__ 里、遮住类方法。
        同步执行服务的行为由 fake 模拟：把 data 写回传入的 result。
        """
        calls = []

        def fake_submit(kwargs, label):
            calls.append((dict(kwargs), label))
            result = kwargs.get("result")
            if isinstance(result, dict):
                # 模拟同步执行服务的行为：把执行结果写回传入的 result。
                result["success"] = True
                result["data"] = {"success": True, "message": "ok"}
            future = MagicMock()
            future.result.return_value = None
            return future

        object.__setattr__(api, "_submit_sync_operation", fake_submit)
        return calls

    def test_instance_method_binding(self):
        """类上是普通函数，实例上取到的是绑定方法（不是 classmethod）。"""
        sync_api_mod = _ensure_loaded()["sync_api"]
        SyncApi = sync_api_mod.SyncApi
        self.assertTrue(
            inspect.isfunction(SyncApi.api_vue_start_sync),
            "SyncApi.api_vue_start_sync 应是普通函数，不是 classmethod",
        )
        api = self._make_api()
        self.assertTrue(inspect.ismethod(api.api_vue_start_sync))
        self.assertIs(api.api_vue_start_sync.__self__, api)

    def test_callable_without_selection(self):
        """默认分支（全部订阅）：不选订阅、不碰数据库，能通。"""
        api = self._make_api()
        calls = self._mock_submit(api)
        result = api.api_vue_start_sync({})
        self.assertTrue(result["success"])
        self.assertEqual(result["data"]["scope"], "all")
        self.assertEqual(len(calls), 1)
        kwargs, label = calls[0]
        self.assertEqual(kwargs, {"subscribe_ids": None})
        self.assertEqual(label, "页面订阅搜索")

    def test_callable_with_wait(self):
        """wait=True 分支：等 future 完成再返回，同样走实例提交。"""
        api = self._make_api()
        calls = self._mock_submit(api)
        result = api.api_vue_start_sync({}, wait=True)
        self.assertTrue(result["success"])
        self.assertEqual(result["data"]["scope"], "all")
        self.assertEqual(len(calls), 1)
        kwargs, _label = calls[0]
        self.assertIn("result", kwargs)
        self.assertEqual(kwargs["subscribe_ids"], None)


if __name__ == "__main__":
    unittest.main()
