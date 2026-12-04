"""v1.29.3：配置向导删除 + “常用设置”简化配置 + 设置页手机布局优化。
v1.29.5：常用设置从 8 项扩到 20 项（分组表 GROUPING.md 开头所列），
取字段逻辑不变（从全量 6 个任务 section 取）。

静态接线测试：向导引用全清、常用设置 section 存在且排第一、含指定
19 个 key（#46：20→19，每日上传上限随 transfer.js 去重改到网盘驱动页
动态 schema，不再进常用）、手机导航滚动逻辑存在；不拼 UI 行为，行为由 vite 构建 +
全量套件保证。
"""

import glob
import os
import re
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read(rel):
    with open(os.path.join(REPO_ROOT, rel), encoding="utf-8") as fh:
        return fh.read()


CONFIG = "frontend/cloudsubscribex/src/components/Config.vue"
SIDEBAR = "frontend/cloudsubscribex/src/components/config/ConfigSidebar.vue"
PROTO_CSS = "frontend/cloudsubscribex/src/styles/csx-prototype.css"
WIZARD = "frontend/cloudsubscribex/src/components/config/ConfigWizard.vue"
ENTRY_CHECK = "scripts/check_frontend_entry.py"

COMMON_KEYS = (
    "enabled",
    "cloud_drive",
    "cron",
    "platform_download_policy",
    "cross_transfer_enabled",
    "organize_schedule_enabled",
    "organize_schedule_interval_hours",
    "enable_cloud_upgrade",
    "tg_monitor_enabled",
    "strm_generate_enabled",
    "notify",
    "auto_subscribe_enabled",
    "media_server_refresh_enabled",
    "emby_proxy_enabled",
    "search_concurrency",
    "transfer_risk_cooldown",
    "upgrade_episode_limit",
    "checkin_auto_retry",
    "batch_size",
)


class WizardRemovedTest(unittest.TestCase):
    def test_wizard_file_deleted(self):
        self.assertFalse(
            os.path.exists(os.path.join(REPO_ROOT, WIZARD)),
            "ConfigWizard.vue 应已删除",
        )

    def test_no_wizard_references_in_config_files(self):
        for rel in (CONFIG, SIDEBAR):
            text = _read(rel)
            self.assertNotIn("wizard", text.lower(), f"{rel} 仍有向导引用")
            self.assertNotIn("Wizard", text, f"{rel} 仍有向导引用")
        config = _read(CONFIG)
        for marker in ("wizardMode", "toggle-wizard", "ConfigWizard", "wizardStep"):
            self.assertNotIn(marker, config, f"Config.vue 仍有向导引用：{marker}")
        sidebar = _read(SIDEBAR)
        for marker in ("wizardMode", "toggle-wizard", "ConfigWizard"):
            self.assertNotIn(marker, sidebar, f"ConfigSidebar.vue 仍有向导引用：{marker}")
        # 入口校验只断言“不再要求挂载 ConfigWizard”（其 v1.29.3 注释里
        # 提到删除历史是允许的）。
        entry = _read(ENTRY_CHECK)
        self.assertNotIn('            "ConfigWizard",', entry)

    def test_doctor_endpoint_still_used_by_doctor_dialog(self):
        # 后端 plugin/CloudSubscribeX/doctor 端点不动：插件体检仍在用它。
        # #46 §6：调用方从 DoctorDialog.vue 移到 DoctorPanel.vue（DriveTab
        # 内嵌 DoctorPanel；DoctorDialog 只留作兼容壳，挂 DoctorPanel）。
        # 只断言实际调用方仍调 doctor 端点，且弹窗壳仍挂 DoctorPanel。
        panel = _read(
            "frontend/cloudsubscribex/src/components/dialogs/DoctorPanel.vue"
        )
        self.assertIn("plugin/${props.pluginId}/doctor", panel)
        dialog = _read(
            "frontend/cloudsubscribex/src/components/dialogs/DoctorDialog.vue"
        )
        self.assertIn("DoctorPanel", dialog)


class CommonSectionTest(unittest.TestCase):
    def test_common_section_defined_first_and_default(self):
        config = _read(CONFIG)
        self.assertIn('value: "common"', config)
        self.assertIn('title: "常用设置"', config)
        # 3.9.8（移植规格 §2.3 C-2）：常用设置仍由 buildCommonSection 定义、
        # 在 allSections 里排第一，但已从导航移除；默认分组改成 basic。
        self.assertNotIn('name: "常用设置"', config, "3.9.8 常用设置已从导航移除")
        self.assertNotIn('items: ["common"]', config)
        self.assertIn('const activeTab = ref(initialDeepLink.section || "basic")', config)
        # 常用设置不是高级 section，默认可见（buildCommonSection 返回体里无 advanced）。
        body = re.search(
            r"function buildCommonSection\(list\) \{(.*?)return \{",
            config,
            re.S,
        )
        self.assertIsNotNone(body)
        self.assertNotIn("advanced", body.group(1))
        self.assertIn(
            "[commonSection.value, ...(baseSections.value || [])]", config
        )

    def test_common_section_has_exactly_the_19_keys(self):
        config = _read(CONFIG)
        keys_block = re.search(
            r"const COMMON_FIELD_KEYS = Object\.freeze\(\[(.*?)\]\)",
            config,
            re.S,
        )
        self.assertIsNotNone(keys_block, "缺少 COMMON_FIELD_KEYS")
        found = re.findall(r'"([a-z_]+)"', keys_block.group(1))
        self.assertEqual(list(COMMON_KEYS), found)

    def test_common_keys_all_exist_in_field_definitions(self):
        # 19 个 key 必须在既有 sections 的字段定义里找得到（不复制定义）。
        field_sources = ""
        for path in glob.glob(
            os.path.join(
                REPO_ROOT, "frontend", "cloudsubscribex", "src", "config", "fields", "**", "*.js"
            ),
            recursive=True,
        ):
            with open(path, encoding="utf-8") as fh:
                field_sources += fh.read()
        for key in COMMON_KEYS:
            self.assertIn(f'key: "{key}"', field_sources, f"字段定义里找不到 {key}")

    def test_common_picks_from_unfiltered_base_sections(self):
        # 常用设置按 key 取字段必须读未折叠的 baseSections（全部 6 个任务
        # section），否则取不到高级字段 enable_cloud_upgrade（洗版设置）。
        config = _read(CONFIG)
        pick = re.search(
            r"function pickFields\(keys\) \{.*?for \(const section of (\w+)\.value",
            config,
            re.S,
        )
        self.assertIsNotNone(pick)
        self.assertEqual(pick.group(1), "baseSections")
        self.assertIn(
            "const baseSections = computed(() => createConfigSections(options, config))",
            config,
        )

    def test_common_section_groups_cover_all_keys(self):
        # 四组分栏：基础 4 个 + 转存与洗版 7 个 + 监控与播放 4 个 +
        # 订阅与通知 4 个，19 个 key 全覆盖（#46：20→19，见本文件 docstring）。
        config = _read(CONFIG)
        self.assertIn(
            'pick(["enabled", "cloud_drive", "cron", "platform_download_policy"])',
            config,
        )
        self.assertIn(
            'pick([\n    "organize_schedule_enabled",\n    "organize_schedule_interval_hours",\n    "cross_transfer_enabled",\n    "enable_cloud_upgrade",\n    "upgrade_episode_limit",\n    "transfer_risk_cooldown",\n    "batch_size",\n  ])',
            config,
        )
        self.assertIn(
            'pick([\n    "tg_monitor_enabled",\n    "strm_generate_enabled",\n    "media_server_refresh_enabled",\n    "emby_proxy_enabled",\n  ])',
            config,
        )
        self.assertIn(
            'pick([\n    "auto_subscribe_enabled",\n    "notify",\n    "search_concurrency",\n    "checkin_auto_retry",\n  ])',
            config,
        )


class MobileNavLayoutTest(unittest.TestCase):
    def test_active_nav_item_scrolls_into_view(self):
        # 3.9.8：单行横滑导航——点导航项/从首页格子进入时，当前项
        # 自动滚到行中央（inline center，原型同款）；滚动目标是同一
        # .nav 里的 .nav-item（mobileNavTabsRef 已删，改 navRef）。
        sidebar = _read(SIDEBAR)
        self.assertIn("scrollActiveNavItemIntoView", sidebar)
        self.assertIn('ref="navRef"', sidebar)
        self.assertNotIn("mobileNavTabsRef", sidebar)
        self.assertIn('inline: "center"', sidebar)

    def test_single_row_nav_tightened(self):
        # 单行横滑导航收紧间距，省纵向空间。
        # 3.9.8：导航项高 40px、组 gap 3px（原型值；旧 44px/4px 已随
        # 胶囊页签删除而退役，见汇报）。
        proto = _read(PROTO_CSS)
        nav_item = re.search(r"\.nav-item\{(.*?)\}", proto, re.S)
        self.assertIsNotNone(nav_item)
        self.assertIn("min-height:40px", nav_item.group(1))
        self.assertIn(".nav{ display:flex; flex-direction:column; gap:3px; }", proto)

    def test_show_advanced_toggle_removed(self):
        # 3.7.7：全局“显示高级设置”开关已删——高级字段改随所在组收进
        # “高级 · 原标题”默认折叠组，侧栏不再有该开关及其样式。
        sidebar = _read(SIDEBAR)
        self.assertNotIn('label="显示高级设置"', sidebar)
        self.assertNotIn("update:showAdvanced", sidebar)
        self.assertNotIn("sidebar-advanced-toggle", sidebar)


if __name__ == "__main__":
    unittest.main()
