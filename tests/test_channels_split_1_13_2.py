"""1.13.2：渠道页拆三导航——频道监控从渠道页独立出来。

- 渠道页（AppPageChannels）只留 ChannelManager（渠道配置）；
- 频道监控（TgMonitor，运行态工作列表）独立成主侧栏导航 tg-monitor，
  新页 AppPageTgMonitor.vue 包一层 TgMonitor，联邦加载器按 navKey
  先试 AppPage{TgMonitor} 的命名约定（见 test_sidebar_channels_1_9_89.py）；
- 签到状态（CheckinDashboard）从渠道页删掉，不新建导航——MP 首页
  checkin widget（Dashboard.vue）已有一处，删了是去重不是丢功能；
- TgMonitor 内部的“登录 Telegram”与“转存到订阅”已是 v-dialog，不用再动。

3.1.5：频道监控页已删（导航只留渠道管理），本文件的页面壳测试随之
删除；导航声明的断言（TestTgMonitorNav）仍测 v2 注册表，不动。
"""

from __future__ import annotations

import os
import sys
import unittest
from types import SimpleNamespace

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__))))

from plugin_env import OwnerDelegator, ensure_package, load_module  # noqa: E402

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

VALID_SECTIONS = {"start", "discovery", "subscribe", "organize", "system"}
VALID_PERMISSIONS = {"subscribe", "discovery", "search", "manage", "admin"}


def _load_registration_module():
    """打桩后加载真实的 registration.py（只加载一次）。"""
    module = sys.modules.get("cloudsubscribex.core.api.registration")
    if isinstance(getattr(module, "MoviePilotRegistration", None), type):
        return module
    for name in (
        "app", "app.core", "app.core.config", "app.core.security",
        "app.log", "app.schemas", "app.schemas.types", "app.utils",
        "app.utils.timer", "pytz",
        "apscheduler", "apscheduler.triggers",
        "apscheduler.triggers.combining", "apscheduler.triggers.cron", "apscheduler.triggers.interval",
        "apscheduler.triggers.date", "fastapi",
    ):
        ensure_package(name)
    delegation = ensure_package("cloudsubscribex.core.delegation")
    delegation.OwnerDelegator = OwnerDelegator
    ensure_package("cloudsubscribex.core.agent")
    ensure_package("cloudsubscribex.core.config")
    ensure_package("cloudsubscribex.core.api")
    ensure_package("cloudsubscribex.core.api.emby_proxy")
    return load_module(
        "cloudsubscribex.core.api.registration",
        "plugins.v3/cloudsubscribex/core/api/registration.py",
    )


def _registration(enabled=True, show_sidebar_nav=True):
    module = _load_registration_module()
    owner = SimpleNamespace(_enabled=enabled, _show_sidebar_nav=show_sidebar_nav)
    return module.MoviePilotRegistration(owner)


def _read(rel_path: str) -> str:
    with open(os.path.join(REPO_ROOT, rel_path), encoding="utf-8") as f:
        return f.read()


def _exists(rel_path: str) -> bool:
    return os.path.exists(os.path.join(REPO_ROOT, rel_path))


class TestTgMonitorNav(unittest.TestCase):
    def test_tg_monitor_entry_declared(self):
        """v3：侧栏只保留一个网盘订阅仪表盘入口（section=start）。"""
        nav = _registration().get_sidebar_nav()
        self.assertEqual([item["nav_key"] for item in nav], ["dashboard"])
        item = nav[0]
        self.assertEqual(item["section"], "start")
        self.assertEqual(item["permission"], "subscribe")

    def test_all_entries_in_host_whitelist(self):
        nav = _registration().get_sidebar_nav()
        for item in nav:
            self.assertIn(item["section"], VALID_SECTIONS)
            self.assertIn(item["permission"], VALID_PERMISSIONS)


class TestTgMonitorPageShell(unittest.TestCase):
    # 3.1.5：频道监控页（AppPageTgMonitor.vue + TgMonitor.vue）已删，
    # 页面壳与 vite 暴露断言随之删除；只留仍成立的渠道页与首页断言。

    def test_channels_page_is_channel_manager_only(self):
        source = _read(
            "frontend/cloudsubscribex/src/components/AppPageChannels.vue"
        )
        self.assertIn("ChannelManager", source)
        self.assertNotIn("TgMonitor", source)
        self.assertNotIn("CheckinDashboard", source)
        self.assertNotIn("<v-tab", source)

    def test_checkin_dashboard_kept_on_homepage_only(self):
        # 签到只留 MP 首页 checkin widget：Dashboard.vue 仍渲染它，
        # 渠道页不再挂它（3.1.5：频道监控页已删，不再断言监控页）。
        dashboard = _read("frontend/cloudsubscribex/src/components/Dashboard.vue")
        self.assertIn("CheckinDashboard", dashboard)


if __name__ == "__main__":
    unittest.main()
