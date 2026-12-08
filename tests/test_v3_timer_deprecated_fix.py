"""CSX 内部堆积修复 P0-1/P0-2/P1-1 的源码级验收（不依赖 app.* 宿主模块）。

本机缺 oss2 等依赖，无法 import 插件源码；这里用源码文本断言，
验证三项修复的关键结构：cron trigger 统一带时区、签到默认错峰、废弃键告警。
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PKG = ROOT / "plugins.v3" / "cloudsubscribex"


class TestTimerTimezone(unittest.TestCase):
    def test_all_cron_triggers_use_tz_aware_helper(self):
        src = (PKG / "core/api/registration.py").read_text(encoding="utf-8")
        # 排除 helper 定义内部（回退分支故意不带时区）
        body = src[src.find("class MoviePilotRegistration"):]
        bare = [
            m.group(0)
            for m in re.finditer(r"CronTrigger\.from_crontab\([^)\n]*\)", body)
        ]
        self.assertEqual(bare, [], f"调用点仍有不带时区的 CronTrigger.from_crontab: {bare}")
        helper = src[src.find("def _tz_aware_cron"):src.find("def _tz_aware_cron") + 900]
        self.assertIn("timezone=tz", helper)
        self.assertIn("pytz.timezone", helper)
        self.assertIn("回退系统时区", helper)
        self.assertEqual(src.count("_tz_aware_cron("), 7)  # 7 处调用点

    def test_checkin_default_staggered(self):
        src = (PKG / "__init__.py").read_text(encoding="utf-8") + (PKG / "bootstrap" / "config_apply.py").read_text(encoding="utf-8")
        self.assertIn('_checkin_cron: str = "10 8 * * *"', src)
        # P4：配置经 PluginSettings 解析一次，__init__ 改读 Settings；
        # 行为不变（显式配置优先、缺省 10 8 * * *），只换实现形态。
        self.assertIn('settings.checkin_cron or "10 8 * * *"', src)
        self.assertIn('_auto_subscribe_cron: str = "0 8 * * *"', src)

    def test_explicit_checkin_config_not_overridden(self):
        src = (PKG / "__init__.py").read_text(encoding="utf-8") + (PKG / "bootstrap" / "config_apply.py").read_text(encoding="utf-8")
        self.assertIn('settings.checkin_cron or "10 8 * * *"', src)


class TestDeprecatedConfigWarning(unittest.TestCase):
    def test_migration_map_and_warn_once(self):
        src = (PKG / "domain/config_normalize.py").read_text(encoding="utf-8")
        self.assertIn("DEPRECATED_KEY_MIGRATIONS: dict[str, str | None]", src)
        self.assertIn("_WARNED_DEPRECATED_KEYS: set", src)
        self.assertIn("def _warn_deprecated_key", src)
        for key in (
            "organize_schedule_cron", "organize_after_transfer",
            "quality_prefer_enabled", "cs_lite_mode", "notify_template_organize",
        ):
            self.assertIn(f'"{key}":', src)
        self.assertRegex(src, r"if deprecated_key in config:\s*\n\s*_warn_deprecated_key\(deprecated_key\)")
        self.assertIn('"organize_schedule_interval_hours" not in config and "organize_schedule_cron" in config', src)
        self.assertIn("cron_to_organize_interval_hours", src)


if __name__ == "__main__":
    unittest.main()
