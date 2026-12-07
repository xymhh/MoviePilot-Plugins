"""1.10.4：网盘整理不新增导航，只在插件设置里保留设置。

- 侧栏导航只剩渠道管理与转存记录：get_sidebar_nav() 不再有 organize
  入口；AppPageOrganize.vue 与整理台 OrganizePanel.vue 一并删除；
  vite 联邦不再暴露 ./AppPageOrganize；
- 整理设置仍在配置页：fields/organize.js（整理范围 + 定时整理）
  照常注册进 fields.js，organize 分组仍在高级设置里；向导的落地
  位置那步仍能取到 organize 字段；
- 1.12.20：手动整理台的后端 API 路由（status/scan/execute/stop/
  清理空目录/history）已随整理台一起删除；整理服务本身仍在，
  定时整理按配置照常跑；删的只是手动整理台的前后端入口。
"""

from __future__ import annotations

import os
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read(rel_path: str) -> str:
    with open(os.path.join(REPO_ROOT, rel_path), encoding="utf-8") as f:
        return f.read()


def _exists(rel_path: str) -> bool:
    return os.path.exists(os.path.join(REPO_ROOT, rel_path))


class TestOrganizeNoNav(unittest.TestCase):
    def test_sidebar_nav_has_no_organize_entry(self):
        registration = _read(
            "plugins.v3/cloudsubscribex/core/api/registration.py"
        )
        self.assertNotIn('"nav_key": "organize"', registration)
        self.assertIn('"nav_key": "dashboard"', registration)

    def test_organize_page_and_panel_deleted(self):
        self.assertFalse(
            _exists(
                "frontend/cloudsubscribex/src/components/AppPageOrganize.vue"
            )
        )
        self.assertFalse(
            _exists(
                "frontend/cloudsubscribex/src/components/dashboard/OrganizePanel.vue"
            )
        )

    def test_vite_does_not_expose_organize_page(self):
        vite = _read("frontend/cloudsubscribex/vite.config.js")
        self.assertNotIn("AppPageOrganize", vite)
        # 3.1.5：失败记录页也已删，联邦不再暴露 AppPageHistory。
        self.assertNotIn("AppPageHistory", vite)


class TestOrganizeSettingsStayInConfig(unittest.TestCase):
    def test_organize_section_still_registered(self):
        fields = _read("frontend/cloudsubscribex/src/config/fields.js")
        self.assertIn("createOrganizeSection", fields)
        self.assertIn('"organize"', fields)

    def test_organize_section_fields_kept(self):
        section = _read(
            "frontend/cloudsubscribex/src/config/fields/organize.js"
        )
        self.assertIn("createOrganizeSection", section)
        # 整理范围：单次上限 + 冲突策略。v1.30.0 阶段 4：organize_source_path
        # 已退役（整理台源目录改手动现选），字段定义删掉。
        self.assertNotIn("organize_source_path", section)
        self.assertIn("organize_max_files", section)
        self.assertIn("organize_conflict_policy", section)
        # 定时整理：开关 + Cron + 自动执行。
        self.assertIn("organize_schedule_enabled", section)
        self.assertIn("organize_schedule_cron", section)
        self.assertIn("organize_schedule_auto_execute", section)

    def test_organize_backend_api_removed(self):
        # 1.12.20：手动整理台的后端 API 路由已随整理台一起删除。
        registration = _read(
            "plugins.v3/cloudsubscribex/core/api/registration.py"
        )
        # v3：整理台后端 API 保留（前端页面删除，接口供手动/诊断调用）；
        # 只确认旧的 cleanup_empty_dirs 已改名。
        for path in (
            "/organize/staging",
            "/organize/status",
            "/organize/scan",
            "/organize/execute",
            "/organize/stop",
            "/organize/history",
            "/organize/cleanup",
        ):
            self.assertIn(f'"{path}"', registration)
        self.assertNotIn('"/organize/cleanup_empty_dirs"', registration)

    def test_organize_service_still_scheduled(self):
        # 整理服务本身仍在；v1.27.0 起定时任务改由 MP 调度（get_service 声明）。
        # v1.30.0 阶段 4：04:00 任务改为漏斗扫描对账触发器。
        plugin_init = _read("plugins.v3/cloudsubscribex/__init__.py")
        registration = _read("plugins.v3/cloudsubscribex/core/api/registration.py")
        self.assertIn('"organize": self._run_scheduled_organize_scan', plugin_init)
        self.assertIn('"CloudSubscribe_Organize"', registration)
        self.assertIn("OrganizeService", plugin_init)


if __name__ == "__main__":
    unittest.main()
