"""回归单测：网盘页 115 驱动设置（3.2.0，第一批 Q3）。

覆盖：
1. 新键默认值（``upload_engine``=auto、``upload_verify_enabled``=True、
   ``upload_verify_retries``=2、``upload_resume_enabled``=True）——
   表单定义（drive/p115/definition.py）与默认配置
   （core/config.py:get_default_config，AST 静态取字面量，不拉起
   重依赖的 app.*）两处一致；
2. “网盘驱动”组（#46：旧“上传引擎”+“上传调参”两组合并，另加 429
   退避三参数、上传限速与背压字段）只复用已有 ``cross_transfer_upload_*``
   键，不新建重复键；
3. 引擎三档接线（auto 回落、p115oss 不回落、oss2 只走 oss2、oss2 不可
   用时报明确错误、非法值回落 auto）；
4. 校验开关关时跳过校验循环（verify_fn 一次不调、只传一次即成功）；
   开时按次数重传（失败 2 次即失败，共传 2 次；先败后成则成功）；
5. 超时键进驱动 ``DEFAULT_CONFIG``，且 ``create_driver`` 按值传给
   ``create_client``（关闭时传 ``{}``、开启时传两档 dict）；
6. 插件壳接线（AST 静态核对）：``_apply_sync_config`` 读入新键并归一化，
   ``_init_driver_p115`` 把 engine / verify / resume / 超时传进
   ``create_driver``。

驱动层复用 test_driver_p115_phase_a 的加载器与 FakeP115Client，
不发任何真实网络请求。
"""

from __future__ import annotations

import ast
import importlib.util
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__))))

from test_driver_p115_phase_a import FakeP115Client, MODS  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent
PLUGIN_DIR = REPO_ROOT / "plugins.v3" / "cloudsubscribex"
DEFINITION_PATH = PLUGIN_DIR / "drive" / "p115" / "definition.py"
CORE_DEFINITIONS_PATH = PLUGIN_DIR / "core" / "definitions.py"
CONFIG_PATH = PLUGIN_DIR / "core" / "config.py"
PLUGIN_INIT_PATH = PLUGIN_DIR / "__init__.py"
APPLY_PATH = PLUGIN_DIR / "bootstrap" / "config_apply.py"
SERVICE_INIT_PATH = PLUGIN_DIR / "bootstrap" / "service_init.py"

#: 新键与期望默认值（表单定义与默认配置两处必须一致）。
NEW_KEY_DEFAULTS = {
    "upload_engine": "auto",
    "upload_verify_enabled": True,
    "upload_verify_retries": 2,
    "upload_resume_enabled": True,
}

#: “网盘驱动”组允许复用的已有键（全是 core/config.py 早就有的键）。
TUNING_KEYS = {
    "cross_transfer_upload_concurrency": 2,
    "cross_transfer_upload_partsize_mb": 64,
    "cross_transfer_upload_breaker_threshold": 5,
    "cross_transfer_upload_breaker_cooldown_seconds": 300,
    "cross_transfer_upload_proxy": "",
    "cross_transfer_upload_proxy_username": "",
    "cross_transfer_upload_proxy_password": "",
    "cross_transfer_daily_upload_limit_gb": 900,
}

#: #46 新键与期望默认值（表单定义与默认配置两处必须一致）。
DRIVER_46_KEY_DEFAULTS = {
    "upload_429_backoff_base_delay": 5.0,
    "upload_429_backoff_factor": 2.0,
    "upload_429_backoff_max_delay": 60.0,
    "upload_rate_limit": 0,
    "cross_transfer_backpressure_threshold": 2,
}


def _load_definition_module():
    """隔离加载真实的 drive/p115/definition.py。

    ``core/definitions.py`` 只有标准库依赖，可真实加载；同包的
    ``.client`` / ``.provider`` 用桩顶替（本测试不测它们）。
    包名用 csx320test，与其他测试的隔离包名不冲突。
    """
    root = types.ModuleType("csx320test")
    root.__path__ = []
    sys.modules["csx320test"] = root
    core_pkg = types.ModuleType("csx320test.core")
    core_pkg.__path__ = []
    sys.modules["csx320test.core"] = core_pkg
    # P2 第 0 步：core/definitions.py 已成转接，真实实现在 domain/；
    # 转接用相对导入 ..domain，得先把 csx320test.domain 指到真实目录。
    domain_pkg = types.ModuleType("csx320test.domain")
    domain_pkg.__path__ = [str(PLUGIN_DIR / "domain")]
    sys.modules["csx320test.domain"] = domain_pkg
    drive_pkg = types.ModuleType("csx320test.drive")
    drive_pkg.__path__ = []
    sys.modules["csx320test.drive"] = drive_pkg
    p115_pkg = types.ModuleType("csx320test.drive.p115")
    p115_pkg.__path__ = []
    sys.modules["csx320test.drive.p115"] = p115_pkg

    def _load(name, path):
        spec = importlib.util.spec_from_file_location(name, str(path))
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
        return module

    _load("csx320test.core.definitions", CORE_DEFINITIONS_PATH)
    client_stub = types.ModuleType("csx320test.drive.p115.client")

    class P115CheckinError(Exception):
        pass

    client_stub.P115CheckinError = P115CheckinError
    client_stub.P115ClientManager = object
    sys.modules["csx320test.drive.p115.client"] = client_stub
    provider_stub = types.ModuleType("csx320test.drive.p115.provider")
    provider_stub.create_p115_provider = lambda *args, **kwargs: None
    sys.modules["csx320test.drive.p115.provider"] = provider_stub
    return _load("csx320test.drive.p115.definition", DEFINITION_PATH)


DEFINITION_MOD = _load_definition_module()


def _default_config_literals():
    """AST 取 get_default_config() 里 config = {...} 的字面量键值。

    非字面量值（如 CONCURRENCY_AND_COOLDOWN_PARAMS[...]）跳过——
    本测试只断言四个新键（全是字面量）。
    """
    tree = ast.parse(CONFIG_PATH.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == "get_default_config":
            for stmt in ast.walk(node):
                target = None
                value = None
                if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1:
                    target = getattr(stmt.targets[0], "id", "")
                    value = stmt.value
                elif isinstance(stmt, ast.AnnAssign):
                    target = getattr(stmt.target, "id", "")
                    value = stmt.value
                if target == "config" and isinstance(value, ast.Dict):
                        out = {}
                        for key_node, val_node in zip(value.keys, value.values):
                            if key_node is None:
                                continue
                            try:
                                out[ast.literal_eval(key_node)] = ast.literal_eval(val_node)
                            except (ValueError, TypeError):
                                continue
                        return out
    raise AssertionError("core/config.py 里找不到 get_default_config 的 config 字面量")


def _function_source(path, func_name):
    """取某函数体的源码行（行号区间按 AST 切，不执行模块）。"""
    tree = ast.parse(Path(path).read_text(encoding="utf-8"))
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == func_name:
            return "\n".join(lines[node.lineno - 1: node.end_lineno])
    raise AssertionError(f"{path} 里找不到函数 {func_name}")


def _groups_by_title():
    groups = DEFINITION_MOD.P115DriverDefinition.get_config_groups()
    return {group.title: group for group in groups}


def _fields_by_key(group):
    return {field.key: field for field in group.fields}


class TestDriveSettingsDefaults(unittest.TestCase):
    """新键默认值：表单定义与默认配置一致；调参组只复用已有键。"""

    def test_engine_group_fields_and_defaults(self):
        # #46：旧“上传引擎”组已并入“网盘驱动”组，字段与默认值不变。
        groups = _groups_by_title()
        self.assertIn("网盘驱动", groups)
        self.assertNotIn("上传引擎", groups)
        self.assertNotIn("上传调参", groups)
        fields = _fields_by_key(groups["网盘驱动"])
        engine = fields["upload_engine"]
        self.assertEqual(engine.type, "select")
        self.assertEqual(engine.default, "auto")
        self.assertEqual(
            [opt["value"] for opt in engine.options],
            ["auto", "p115oss", "oss2"],
        )
        self.assertEqual(fields["upload_verify_enabled"].type, "switch")
        self.assertIs(fields["upload_verify_enabled"].default, True)
        self.assertEqual(fields["upload_verify_retries"].type, "number")
        self.assertEqual(fields["upload_verify_retries"].default, 2)
        self.assertEqual(fields["upload_resume_enabled"].type, "switch")
        self.assertIs(fields["upload_resume_enabled"].default, True)
        self.assertIn("仅 oss2", fields["upload_resume_enabled"].hint)

    def test_tuning_group_reuses_existing_keys_only(self):
        # #46：调参键仍是复用已有键，现居“网盘驱动”组；另断言 #46 新键
        # 在同一组里、默认值与 core/config.py 的 #46 界定块一致。
        groups = _groups_by_title()
        self.assertIn("网盘驱动", groups)
        fields = _fields_by_key(groups["网盘驱动"])
        for key, expected in TUNING_KEYS.items():
            self.assertIn(key, fields, key)
            self.assertEqual(
                fields[key].default, expected,
                f"驱动组 {key} 默认值应与已有配置一致",
            )
        for key, expected in DRIVER_46_KEY_DEFAULTS.items():
            self.assertIn(key, fields, key)
            self.assertEqual(fields[key].default, expected, key)
        # Cookie 字段不搬进驱动组：唯一来源仍在 115账号组。
        self.assertNotIn("cookies", fields)
        self.assertIn("115账号", groups["网盘驱动"].hint)
        # 背压字段：number、0–10、hint 写明仅 organize_after_upload 开时生效。
        backpressure = fields["cross_transfer_backpressure_threshold"]
        self.assertEqual(backpressure.type, "number")
        self.assertEqual(backpressure.min, 0)
        self.assertEqual(backpressure.max, 10)
        self.assertIn("organize_after_upload", backpressure.hint)

    def test_default_config_has_new_keys(self):
        defaults = _default_config_literals()
        for key, expected in NEW_KEY_DEFAULTS.items():
            self.assertIn(key, defaults)
            self.assertEqual(defaults[key], expected, key)
        # 校验默认必须开：3.1.9 堵 0 字节假成功的防线。
        self.assertIs(defaults["upload_verify_enabled"], True)


class TestPluginShellWiring(unittest.TestCase):
    """插件壳接线（AST 静态核对，不拉起整个插件模块）。"""

    def test_apply_sync_config_reads_new_keys(self):
        source = _function_source(APPLY_PATH, "_apply_sync_config")
        # P4：_apply_* 改读 PluginSettings 属性，不再用 config.get。
        for key in NEW_KEY_DEFAULTS:
            self.assertIn(f"settings.{key}", source, key)
        # 归一化：非法引擎回落 auto、校验次数钳制 1–5。
        self.assertIn('{"auto", "p115oss", "oss2"}', source)
        self.assertIn("max(1, min(verify_retries, 5))", source)

    def test_init_driver_p115_passes_new_keys(self):
        source = _function_source(SERVICE_INIT_PATH, "_init_driver_p115")
        for key in (
            '"upload_engine"',
            '"verify_enabled"',
            '"verify_retries"',
            '"resume_enabled"',
            '"resume_path"',
            '"timeout_enabled"',
            '"timeout_default"',
            '"timeout_slow"',
        ):
            self.assertIn(key, source, key)
        # 旧客户端的超时接线不动：仍走 _p115_timeout_kwargs。
        self.assertIn("_p115_timeout_kwargs", Path(PLUGIN_INIT_PATH).read_text(encoding="utf-8") + Path(APPLY_PATH).read_text(encoding="utf-8"))


class TestEngineThreeModes(unittest.TestCase):
    """引擎三档：auto 回落、p115oss 不回落、oss2 只走 oss2。"""

    def setUp(self):
        self.engine_mod = MODS["engine"]

    def _run(self, engine, p115oss=None, oss2=None, oss2_available=True):
        p115oss_calls = []
        oss2_calls = []

        def fake_p115oss(*args, **kwargs):
            p115oss_calls.append((args, kwargs))
            if isinstance(p115oss, Exception):
                raise p115oss
            return {"success": True, "engine": "p115oss", "reused": False}

        def fake_oss2(*args, **kwargs):
            oss2_calls.append((args, kwargs))
            if isinstance(oss2, Exception):
                raise oss2
            return {"success": True, "engine": "oss2", "reused": False}

        with (
            patch.object(self.engine_mod, "upload_via_p115oss", fake_p115oss),
            patch.object(self.engine_mod, "upload_via_oss2", fake_oss2),
            patch.object(self.engine_mod, "OSS2_AVAILABLE", oss2_available),
        ):
            result = self.engine_mod.upload_with_fallback(
                object(), "/tmp/x.bin", "/目标/x.bin", engine=engine,
            )
        return result, p115oss_calls, oss2_calls

    def test_auto_falls_back_to_oss2(self):
        result, p115oss_calls, oss2_calls = self._run(
            "auto", p115oss=RuntimeError("p115oss 炸了"),
        )
        self.assertEqual(result["engine"], "oss2")
        self.assertEqual(len(p115oss_calls), 1)
        self.assertEqual(len(oss2_calls), 1)

    def test_auto_prefers_p115oss(self):
        result, p115oss_calls, oss2_calls = self._run("auto")
        self.assertEqual(result["engine"], "p115oss")
        self.assertEqual(len(p115oss_calls), 1)
        self.assertEqual(len(oss2_calls), 0)

    def test_auto_both_fail_reports_primary_error(self):
        primary = RuntimeError("p115oss 炸了")
        with self.assertRaises(RuntimeError) as ctx:
            self._run("auto", p115oss=primary, oss2=RuntimeError("oss2 也炸了"))
        self.assertIs(ctx.exception, primary)
        self.assertIsInstance(getattr(primary, "fallback_error", None), RuntimeError)

    def test_p115oss_never_falls_back(self):
        with self.assertRaises(RuntimeError):
            self._run("p115oss", p115oss=RuntimeError("p115oss 炸了"))
        _, p115oss_calls, oss2_calls = self._run("p115oss")
        self.assertEqual(len(p115oss_calls), 1)
        self.assertEqual(len(oss2_calls), 0)

    def test_oss2_only(self):
        result, p115oss_calls, oss2_calls = self._run("oss2")
        self.assertEqual(result["engine"], "oss2")
        self.assertEqual(len(p115oss_calls), 0)
        self.assertEqual(len(oss2_calls), 1)
        with self.assertRaises(RuntimeError):
            self._run("oss2", oss2=RuntimeError("oss2 炸了"))

    def test_oss2_unavailable_raises_without_fallback(self):
        with self.assertRaises(RuntimeError) as ctx:
            self._run("oss2", oss2_available=False)
        self.assertIn("oss2", str(ctx.exception))

    def test_invalid_engine_falls_back_to_auto(self):
        result, p115oss_calls, oss2_calls = self._run("bogus")
        self.assertEqual(result["engine"], "p115oss")
        self.assertEqual(len(p115oss_calls), 1)


class TestDriverDefaultConfig(unittest.TestCase):
    """驱动 DEFAULT_CONFIG 与 create_driver 接线（含超时与续传开关）。"""

    def test_default_config_keys(self):
        defaults = MODS["__init__"].DEFAULT_CONFIG
        self.assertEqual(defaults["upload_engine"], "auto")
        self.assertIs(defaults["verify_enabled"], True)
        self.assertEqual(defaults["verify_retries"], 2)
        self.assertIs(defaults["resume_enabled"], True)
        self.assertIs(defaults["timeout_enabled"], True)
        self.assertEqual(
            defaults["timeout_default"],
            {"connect": 30, "pool": 15, "read": 60, "write": 60},
        )
        self.assertEqual(
            defaults["timeout_slow"],
            {"connect": 30, "pool": 15, "read": 300, "write": 300},
        )
        self.assertIn("resume_path", defaults)

    def test_create_driver_defaults(self):
        driver = MODS["__init__"].create_driver({"cookie": ""})
        self.assertEqual(driver.upload_engine, "auto")
        self.assertIs(driver.verify_enabled, True)
        self.assertEqual(driver.verify_retries, 2)
        self.assertIs(driver.resume_enabled, True)
        self.assertIsNotNone(driver.resume_store)
        self.assertEqual(driver.upload_service.upload_engine, "auto")
        self.assertIs(driver.upload_service.verify_enabled, True)
        self.assertEqual(driver.upload_service.verify_retries, 2)
        self.assertIsNotNone(driver.upload_service.resume_store)

    def test_create_driver_resume_disabled_has_no_store(self):
        driver = MODS["__init__"].create_driver(
            {"cookie": "", "resume_enabled": False}
        )
        self.assertIs(driver.resume_store, None)
        self.assertIs(driver.upload_service.resume_store, None)

    def test_create_driver_engine_and_verify_passthrough(self):
        driver = MODS["__init__"].create_driver({
            "cookie": "",
            "upload_engine": "oss2",
            "verify_enabled": False,
            "verify_retries": 5,
        })
        self.assertEqual(driver.upload_engine, "oss2")
        self.assertIs(driver.verify_enabled, False)
        self.assertEqual(driver.verify_retries, 5)
        self.assertEqual(driver.upload_service.upload_engine, "oss2")
        self.assertIs(driver.upload_service.verify_enabled, False)
        self.assertEqual(driver.upload_service.verify_retries, 5)

    def test_create_driver_invalid_engine_falls_back_to_auto(self):
        driver = MODS["__init__"].create_driver(
            {"cookie": "", "upload_engine": "bogus"}
        )
        self.assertEqual(driver.upload_engine, "auto")

    def test_create_driver_timeout_passthrough(self):
        # 关闭时 create_client 收到 {}（不是 None，None 会启用默认超时）。
        pkg = MODS["__init__"]
        client_mod = MODS["client"]
        seen = {}
        orig = client_mod.create_client

        def spy(cookies, default_timeout=None, slow_timeout=None):
            seen["default"] = default_timeout
            seen["slow"] = slow_timeout
            return orig(cookies, default_timeout=default_timeout, slow_timeout=slow_timeout)

        orig_pkg_create = pkg.create_client
        pkg.create_client = spy
        try:
            pkg.create_driver({"cookie": "UID=1; CID=x; SEID=y", "timeout_enabled": False})
            self.assertEqual(seen.get("default"), {})
            self.assertEqual(seen.get("slow"), {})
            pkg.create_driver({
                "cookie": "UID=1; CID=x; SEID=y",
                "timeout_enabled": True,
                "timeout_default": {"connect": 11, "pool": 12, "read": 13, "write": 14},
                "timeout_slow": {"connect": 21, "pool": 22, "read": 23, "write": 24},
            })
            self.assertEqual(
                seen.get("default"),
                {"connect": 11, "pool": 12, "read": 13, "write": 14},
            )
            self.assertEqual(
                seen.get("slow"),
                {"connect": 21, "pool": 22, "read": 23, "write": 24},
            )
        finally:
            pkg.create_client = orig_pkg_create


class TestUploadVerifySwitch(unittest.TestCase):
    """校验开关：关时跳过校验循环，开时按次数重传。"""

    def _make_service(self, file_size, **kwargs):
        client = FakeP115Client()
        service = MODS["upload"].UploadService(client=client, **kwargs)
        return client, service

    def _run_upload(self, service, local_path, verify_fn, engine_result=None):
        calls = {"upload": [], "verify": []}

        def fake_upload(*args, **kwargs):
            calls["upload"].append(kwargs.get("engine"))
            return dict(engine_result or {"engine": "p115oss", "reused": False})

        def counting_verify(save_path):
            calls["verify"].append(save_path)
            return verify_fn(save_path)

        service.verify_fn = counting_verify
        with patch.object(MODS["upload"], "upload_with_fallback", fake_upload):
            result = service.upload_file(local_path, "/目标/x.bin")
        return result, calls

    def _temp_file(self, size=1024):
        handle = tempfile.NamedTemporaryFile(delete=False, suffix=".bin")
        handle.write(b"x" * size)
        handle.close()
        self.addCleanup(lambda: os.path.exists(handle.name) and os.unlink(handle.name))
        return handle.name, size

    def test_verify_disabled_skips_verify_loop(self):
        local_path, size = self._temp_file()
        _, service = self._make_service(size, verify_enabled=False)
        result, calls = self._run_upload(service, local_path, lambda path: None)
        self.assertTrue(result["success"])
        self.assertIsNone(result["verified"])
        self.assertEqual(calls["verify"], [])
        self.assertEqual(len(calls["upload"]), 1)

    def test_verify_disabled_passes_engine_through(self):
        local_path, size = self._temp_file()
        _, service = self._make_service(size, verify_enabled=False, upload_engine="oss2")
        result, calls = self._run_upload(service, local_path, lambda path: None)
        self.assertTrue(result["success"])
        self.assertEqual(calls["upload"], ["oss2"])

    def test_verify_enabled_retries_then_fails(self):
        local_path, size = self._temp_file()
        _, service = self._make_service(size, verify_enabled=True, verify_retries=2)
        result, calls = self._run_upload(service, local_path, lambda path: None)
        self.assertFalse(result["success"])
        self.assertEqual(len(calls["verify"]), 2)
        self.assertEqual(len(calls["upload"]), 2)

    def test_verify_enabled_succeeds_on_retry(self):
        local_path, size = self._temp_file()
        _, service = self._make_service(size, verify_enabled=True, verify_retries=3)
        attempts = {"n": 0}

        def flaky_verify(path):
            attempts["n"] += 1
            if attempts["n"] < 3:
                return None
            return {"size": size, "fileid": 7}

        result, calls = self._run_upload(service, local_path, flaky_verify)
        self.assertTrue(result["success"])
        self.assertTrue(result["verified"])
        self.assertEqual(result["file_id"], 7)
        self.assertEqual(len(calls["verify"]), 3)
        self.assertEqual(len(calls["upload"]), 3)

    def test_upload_service_defaults(self):
        service = MODS["upload"].UploadService(client=FakeP115Client())
        self.assertEqual(service.upload_engine, "auto")
        self.assertIs(service.verify_enabled, True)
        self.assertEqual(service.verify_retries, 2)


if __name__ == "__main__":
    unittest.main()
