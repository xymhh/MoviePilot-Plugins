"""3.8.0：整理定时由 cron 改间隔 + #13“扫描后自动执行”核实。

- 新键 organize_schedule_interval_hours（数字，默认 24，min 1 max 168，
  步进 1，单位小时）；调度由 CronTrigger.from_crontab 改为
  IntervalTrigger(hours=...)，同一 job id CloudSubscribe_Organize
  重新注册；organize_schedule_cron 键保留定义但不再参与调度。
- 迁移（normalize_plugin_config）：存量 cron 派生间隔的映射规则见
  cron_to_organize_interval_hours 的 docstring；解析不了落 24。
- #13 核实：organize_schedule_auto_execute 真实控制定时扫描后是否
  立即执行（_run_scheduled_organize_scan 把它原样传给
  OrganizeService.start_scan(auto_execute=...)，auto_execute=True 时
  _scan_worker 扫完立即执行已就绪分组；False 只扫描预览）。前端旧文案
  “dry-run，不执行；本开关不影响它”写反了——那是漏斗扫描对账
  funnel_scan_dry_run 的语义，与本开关无关；后端以 __init__.py
  _run_scheduled_organize_scan 的 docstring 为准，本文件断言接线。
"""

from __future__ import annotations

import ast
import os
import sys
import unittest
from types import SimpleNamespace

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__))))

from plugin_env import install_app_mocks, load_module

install_app_mocks()

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_PKG = "cloudsubscribex"

normalize_module = load_module(
    f"{_PKG}.core.config_normalize",
    "plugins.v3/cloudsubscribex/core/config_normalize.py",
)
clamp_organize_schedule_interval_hours = (
    normalize_module.clamp_organize_schedule_interval_hours
)
cron_to_organize_interval_hours = normalize_module.cron_to_organize_interval_hours
normalize_plugin_config = normalize_module.normalize_plugin_config


def _load_organize_service():
    """复用 test_organize_phase_c 的真实 v3 organize 加载器。"""
    from test_organize_phase_c import MODS as _ORGANIZE_MODS

    return _ORGANIZE_MODS["service"]


def _maintenance_services_fn():
    """从 v3 registration.py 抽出真实 _maintenance_services 执行。

    registration.py 模块级 import 含 fastapi（测试 venv 没有），整模块
    加载不了；只抽这一个方法的 AST，用真实 apscheduler 触发器跑它。
    """
    import logging

    from apscheduler.triggers.cron import CronTrigger
    from apscheduler.triggers.interval import IntervalTrigger

    path = os.path.join(
        REPO_ROOT, "plugins.v3", "cloudsubscribex", "core", "api", "registration.py"
    )
    with open(path, encoding="utf-8") as handle:
        tree = ast.parse(handle.read())
    node = next(
        item for item in tree.body
        if isinstance(item, ast.ClassDef)
        for item in item.body
        if isinstance(item, ast.FunctionDef)
        and item.name == "_maintenance_services"
    )
    code = compile(
        ast.Module(body=[node], type_ignores=[]), path, "exec"
    )
    namespace = {
        "CronTrigger": CronTrigger,
        "IntervalTrigger": IntervalTrigger,
        "logger": logging.getLogger("csx-test-maintenance"),
        "clamp_organize_schedule_interval_hours": (
            clamp_organize_schedule_interval_hours
        ),
    }
    exec(code, namespace)  # noqa: S102 - 测试内执行本仓库源码方法体
    return namespace["_maintenance_services"]


class DefaultsTests(unittest.TestCase):
    def test_default_config_has_interval_24_and_keeps_cron_key(self):
        import plugin_env

        # config.py 的重依赖（app.db / subscribe_oper / mediaserver）
        # 走占位包，与 test_backpressure_3_2_0 同款；包路径须显式指
        # 向 v3（plugin_env 默认绑 v2，见 PLUGIN_ROOT）。
        for _app_name in (
            "app.db", "app.db.subscribe_oper",
            "app.helper", "app.helper.mediaserver",
            "app.application", "app.application.mediaserver",
            "app.utils",
        ):
            plugin_env.ensure_package(_app_name)
        plugin_env.register_package(
            "cloudsubscribex",
            paths=[os.path.join(REPO_ROOT, "plugins.v3", "cloudsubscribex")],
        )
        plugin_env.register_package(
            "cloudsubscribex.notify",
            paths=[os.path.join(
                REPO_ROOT, "plugins.v3", "cloudsubscribex", "notify"
            )],
        )
        jinja2_stub_installed = False
        if "jinja2" not in sys.modules:
            try:
                import jinja2  # noqa: F401
            except ImportError:
                class _StubTemplateError(Exception):
                    pass

                class _StubTemplate:
                    def render(self, **context):
                        return ""

                class _StubEnvironment:
                    def __init__(self, **kwargs):
                        pass

                    def from_string(self, source):
                        return _StubTemplate()

                plugin_env.register_module(
                    "jinja2",
                    Environment=_StubEnvironment,
                    TemplateError=_StubTemplateError,
                )
                jinja2_stub_installed = True
        try:
            config_module = load_module(
                f"{_PKG}.core.config",
                "plugins.v3/cloudsubscribex/core/config.py",
            )
        finally:
            if jinja2_stub_installed:
                sys.modules.pop("jinja2", None)
        defaults = config_module.UIConfig.get_default_config()
        self.assertEqual(defaults["organize_schedule_interval_hours"], 24)
        # cron 键保留定义（存量值不报“未知配置键”），但不再参与调度。
        self.assertEqual(defaults["organize_schedule_cron"], "0 4 * * *")


class CronToIntervalTests(unittest.TestCase):
    def test_default_cron_maps_to_24(self):
        self.assertEqual(cron_to_organize_interval_hours("0 4 * * *"), 24)

    def test_every_n_hours(self):
        self.assertEqual(cron_to_organize_interval_hours("0 */6 * * *"), 6)
        self.assertEqual(cron_to_organize_interval_hours("30 */2 * * *"), 2)
        self.assertEqual(cron_to_organize_interval_hours("0 */1 * * *"), 1)

    def test_daily_fixed_times_evenly_spaced(self):
        self.assertEqual(cron_to_organize_interval_hours("0 4,16 * * *"), 12)
        self.assertEqual(cron_to_organize_interval_hours("0 0,8,16 * * *"), 8)
        self.assertEqual(cron_to_organize_interval_hours("0 0,6,12,18 * * *"), 6)

    def test_daily_once_any_hour_is_24(self):
        self.assertEqual(cron_to_organize_interval_hours("0 3 * * *"), 24)
        self.assertEqual(cron_to_organize_interval_hours("30 2 * * *"), 24)

    def test_uneven_or_weekly_or_monthly_falls_back_to_24(self):
        self.assertEqual(cron_to_organize_interval_hours("0 4,5 * * *"), 24)
        self.assertEqual(cron_to_organize_interval_hours("0 4 * * 0"), 24)
        self.assertEqual(cron_to_organize_interval_hours("0 4 1 * *"), 24)
        self.assertEqual(cron_to_organize_interval_hours("not-a-cron"), 24)
        self.assertEqual(cron_to_organize_interval_hours(""), 24)
        self.assertEqual(cron_to_organize_interval_hours(None), 24)

    def test_minute_step_hours(self):
        self.assertEqual(cron_to_organize_interval_hours("*/120 * * * *"), 2)
        self.assertEqual(cron_to_organize_interval_hours("*/30 * * * *"), 24)


class ClampTests(unittest.TestCase):
    def test_valid_passthrough(self):
        self.assertEqual(clamp_organize_schedule_interval_hours(24), 24)
        self.assertEqual(clamp_organize_schedule_interval_hours(1), 1)
        self.assertEqual(clamp_organize_schedule_interval_hours(168), 168)

    def test_out_of_range_and_invalid_fall_back(self):
        self.assertEqual(clamp_organize_schedule_interval_hours(0), 24)
        self.assertEqual(clamp_organize_schedule_interval_hours(-5), 24)
        self.assertEqual(clamp_organize_schedule_interval_hours(999), 168)
        self.assertEqual(clamp_organize_schedule_interval_hours("abc"), 24)
        self.assertEqual(clamp_organize_schedule_interval_hours(None), 24)
        self.assertEqual(clamp_organize_schedule_interval_hours(True), 24)


class NormalizeMigrationTests(unittest.TestCase):
    def test_old_cron_derives_interval_once(self):
        config = normalize_plugin_config({"organize_schedule_cron": "0 */6 * * *"})
        self.assertEqual(config["organize_schedule_interval_hours"], 6)

    def test_default_cron_derives_24(self):
        config = normalize_plugin_config({"organize_schedule_cron": "0 4 * * *"})
        self.assertEqual(config["organize_schedule_interval_hours"], 24)

    def test_existing_interval_is_never_overwritten_by_old_cron(self):
        config = normalize_plugin_config({
            "organize_schedule_cron": "0 */6 * * *",
            "organize_schedule_interval_hours": 12,
        })
        self.assertEqual(config["organize_schedule_interval_hours"], 12)

    def test_unparsable_cron_falls_back_to_24(self):
        config = normalize_plugin_config({"organize_schedule_cron": "0 4 * * 0"})
        self.assertEqual(config["organize_schedule_interval_hours"], 24)

    def test_no_cron_no_interval_key_added(self):
        config = normalize_plugin_config({"organize_schedule_enabled": True})
        self.assertNotIn("organize_schedule_interval_hours", config)


class OrganizeSettingsSnapshotTests(unittest.TestCase):
    def _service(self, values):
        module = _load_organize_service()
        return module.OrganizeService(
            config_getter=lambda key, default: values.get(key, default)
        )

    def test_snapshot_carries_interval_not_cron(self):
        service = self._service({"organize_schedule_interval_hours": 6})
        snapshot = service._settings_snapshot()
        self.assertEqual(snapshot["schedule_interval_hours"], 6)
        self.assertNotIn("schedule_cron", snapshot)

    def test_snapshot_defaults_to_24(self):
        service = self._service({})
        self.assertEqual(service._settings_snapshot()["schedule_interval_hours"], 24)

    def test_snapshot_clamps_invalid_interval(self):
        service = self._service({"organize_schedule_interval_hours": 0})
        self.assertEqual(service._settings_snapshot()["schedule_interval_hours"], 24)


class MaintenanceRegistrationTests(unittest.TestCase):
    def _services(self, **flags):
        fn = _maintenance_services_fn()
        owner = SimpleNamespace(
            _strm_generate_enabled=False,
            _strm_full_scan_enabled=False,
            _strm_increment_enabled=False,
            _share_strm_sync_enabled=False,
            _share_strm_cleanup_enabled=False,
            _organize_schedule_enabled=False,
            _organize_schedule_interval_hours=24,
            _run_scheduled_task=lambda task: {"task": task},
            _cron_is_valid=lambda cron: False,
        )
        for key, value in flags.items():
            setattr(owner, key, value)
        return {item["id"]: item for item in fn(owner)}

    def test_organize_uses_interval_trigger_same_job_id(self):
        services = self._services(
            _organize_schedule_enabled=True,
            _organize_schedule_interval_hours=6,
        )
        self.assertIn("CloudSubscribe_Organize", services)
        item = services["CloudSubscribe_Organize"]
        self.assertEqual(item["func_kwargs"], {"task": "organize"})
        trigger = item["trigger"]
        self.assertEqual(trigger.interval.total_seconds(), 6 * 3600)

    def test_organize_default_interval_is_24h(self):
        services = self._services(_organize_schedule_enabled=True)
        trigger = services["CloudSubscribe_Organize"]["trigger"]
        self.assertEqual(trigger.interval.total_seconds(), 24 * 3600)

    def test_organize_interval_clamped(self):
        services = self._services(
            _organize_schedule_enabled=True,
            _organize_schedule_interval_hours=999,
        )
        trigger = services["CloudSubscribe_Organize"]["trigger"]
        self.assertEqual(trigger.interval.total_seconds(), 168 * 3600)

    def test_organize_disabled_registers_nothing(self):
        services = self._services(_organize_schedule_enabled=False)
        self.assertNotIn("CloudSubscribe_Organize", services)

    def test_organize_registration_no_longer_reads_cron(self):
        path = os.path.join(
            REPO_ROOT, "plugins.v3", "cloudsubscribex", "core", "api",
            "registration.py",
        )
        with open(path, encoding="utf-8") as handle:
            source = handle.read()
        body = source[source.index("def _maintenance_services"):]
        body = body[:body.index("def _refresh_platform_services")]
        organize_block = body[body.index("CloudSubscribe_Organize"):]
        organize_block = organize_block[:organize_block.index("RetryIndexMaintenance")]
        self.assertIn("IntervalTrigger", organize_block)
        self.assertNotIn("from_crontab", organize_block)
        self.assertNotIn("_organize_schedule_cron", organize_block)


class ScheduleAutoExecuteWiringTests(unittest.TestCase):
    """#13 接线核实：定时入口把开关原样传给 start_scan(auto_execute=...)。"""

    def test_scheduled_scan_passes_auto_execute_through(self):
        path = os.path.join(
            REPO_ROOT, "plugins.v3", "cloudsubscribex", "__init__.py"
        )
        with open(path, encoding="utf-8") as handle:
            source = handle.read()
        body = source[source.index("def _run_scheduled_organize_scan"):]
        body = body[:body.index("def _run_scheduled_task")]
        self.assertIn(
            "auto_execute=bool(self._organize_schedule_auto_execute)", body,
            "定时整理必须把 organize_schedule_auto_execute 传给 start_scan",
        )
        # 3.8.0 漏斗已删：定时入口不再跑 dry-run 对账，也不再提该开关。
        self.assertNotIn("funnel_scan_dry_run", body)
        self.assertNotIn("funnel_run_scan_dry_run", body)

    def test_organize_service_auto_execute_really_executes(self):
        # OrganizeService.start_scan(auto_execute=True) 在扫描完成后执行
        # 已就绪分组；False 只停在 ready。行为由 test_organize_phase_c
        # 的真实扫描用例覆盖，这里只断言快照里开关的语义与入口一致：
        # start_scan 签名必须保留 auto_execute 参数。
        module = _load_organize_service()
        import inspect

        params = inspect.signature(module.OrganizeService.start_scan).parameters
        self.assertIn("auto_execute", params)


if __name__ == "__main__":
    unittest.main()
