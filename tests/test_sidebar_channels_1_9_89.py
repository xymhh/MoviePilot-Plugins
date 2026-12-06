"""1.9.89/1.9.90：渠道管理改成 MP 主侧栏顶级导航，与站点管理平级。

1.9.88 的渠道管理页是插件页 AppPage.vue 内的一个标签；MP 侧栏导航走
后端 GET /plugin/sidebar_nav 聚合各插件 get_sidebar_nav() 的声明，前端
DefaultLayout 按 section 分组插入主侧栏，点开走 plugin-app 路由
（pluginId + navKey），联邦加载器按 navKey 先试 AppPage{NavKeyPascal}
再回退 AppPage/Page。1.9.89 把渠道管理挪到 system 分组（与站点管理同组），
插件页内不再保留 channels 标签；1.9.90 再删掉主侧栏另外两个入口
（网盘订阅 main、网盘资源 resource），侧栏只留“渠道管理”，
main/resource 的页面组件本身保留，用户仍可从插件管理里打开插件主页。
"""

from __future__ import annotations

import os
import sys
import unittest
from types import SimpleNamespace

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__))))

from plugin_env import OwnerDelegator, ensure_package, load_module  # noqa: E402

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# MP 后端 sidebar 投影（app/runtime/extensions/plugin/projection.py::sidebar）
# 的白名单：分区与权限超出白名单会被规整掉，声明必须落在里面。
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
        "apscheduler.triggers.combining", "apscheduler.triggers.cron",
        "apscheduler.triggers.date", "apscheduler.triggers.interval", "fastapi",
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
    """带假宿主的 MoviePilotRegistration：_enabled/_show_sidebar_nav 走委托。"""
    module = _load_registration_module()
    owner = SimpleNamespace(_enabled=enabled, _show_sidebar_nav=show_sidebar_nav)
    return module.MoviePilotRegistration(owner)


def _read(rel_path: str) -> str:
    with open(os.path.join(REPO_ROOT, rel_path), encoding="utf-8") as f:
        return f.read()


class TestSidebarNavChannels(unittest.TestCase):
    def test_channels_entry_declared(self):
        nav = _registration().get_sidebar_nav()
        channels = [item for item in nav if item.get("nav_key") == "channels"]
        self.assertEqual(len(channels), 1)
        item = channels[0]
        self.assertEqual(item["title"], "渠道管理")
        self.assertEqual(item["section"], "system")
        self.assertEqual(item["permission"], "manage")
        self.assertEqual(item["order"], 30)
        self.assertTrue(str(item["icon"]).startswith("mdi-"))

    def test_channels_section_and_permission_in_host_whitelist(self):
        nav = _registration().get_sidebar_nav()
        item = next(i for i in nav if i.get("nav_key") == "channels")
        self.assertIn(item["section"], VALID_SECTIONS)
        self.assertIn(item["permission"], VALID_PERMISSIONS)

    def test_only_channels_entry_remains(self):
        # 1.10.3：侧栏新增转存记录（history），与渠道管理同在 system 分组；
        # 1.10.4：网盘整理（organize）导航已撤，侧栏只剩两项；
        # 1.13.2：频道监控（tg-monitor）独立成导航，侧栏是三项；
        # v1.29.7：整理队列（funnel）独立成导航，侧栏是四项；
        # v1.31.0：重复扫描（duplicates）独立成导航，侧栏是五项；
        # main/resource 仍不出现。
        nav = _registration().get_sidebar_nav()
        self.assertEqual(
            [item["nav_key"] for item in nav],
            ["channels", "tg-monitor", "history", "funnel", "duplicates"],
        )
        self.assertNotIn("main", {item["nav_key"] for item in nav})
        self.assertNotIn("resource", {item["nav_key"] for item in nav})

    def test_disabled_plugin_returns_empty(self):
        self.assertEqual(_registration(enabled=False).get_sidebar_nav(), [])

    def test_sidebar_switch_off_returns_empty(self):
        self.assertEqual(
            _registration(show_sidebar_nav=False).get_sidebar_nav(), []
        )


class TestChannelsStandalonePage(unittest.TestCase):
    def test_vite_exposes_app_page_channels(self):
        vite = _read("frontend/cloudsubscribex/vite.config.js")
        self.assertIn(
            '"./AppPageChannels": "./src/components/AppPageChannels.vue"',
            vite,
        )

    def test_new_component_renders_channel_manager(self):
        source = _read(
            "frontend/cloudsubscribex/src/components/AppPageChannels.vue"
        )
        self.assertIn("ChannelManager", source)
        self.assertIn(':active="true"', source)
        for prop in ("api", "pluginId", "navKey"):
            self.assertIn(prop, source)
        self.assertNotIn("v-tab", source)

    def test_app_page_has_no_channels_tab_left(self):
        # 3.1.6：插件主入口（AppPage.vue）恢复为失败记录页
        # （PluginWorkbench），不再直接渲染渠道管理页；“不再保留
        # channels 标签”仍成立——主入口本身就不是渠道页。
        # 3.1.7：主入口按 navKey 分流——缺省进首页，navKey=channels 时
        # 才渲染 ChannelManager（宿主回退到 AppPage 时渠道路由靠它）。
        source = _read("frontend/cloudsubscribex/src/components/AppPage.vue")
        self.assertNotIn('value="channels"', source)
        self.assertIn("PluginWorkbench", source)
        self.assertIn("ChannelManager", source)
        self.assertRegex(source, r'''<ChannelManager\s+v-if="navKey === 'channels'"''')
        self.assertRegex(source, r"<PluginWorkbench\s+v-else")
        self.assertNotIn("channels-pane", source)

    def test_channel_manager_component_kept(self):
        self.assertTrue(
            os.path.exists(
                os.path.join(
                    REPO_ROOT,
                    "frontend/cloudsubscribex/src/components/dashboard/ChannelManager.vue",
                )
            )
        )


if __name__ == "__main__":
    unittest.main()
