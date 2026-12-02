"""3.1.8 UI 重设计（115STRM 范式）的静态接线测试。

只做静态断言（读源码文本）：设计系统 CSS 与主题适配 composable 存在、
各页面挂上 .csx-* 命名空间类、分流/功能接线不变、版本 3.1.8 一致。
"""

from __future__ import annotations

import json
import os
import re
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(REPO_ROOT, "frontend", "cloudsubscribex", "src")


def _read(relpath: str) -> str:
    with open(os.path.join(SRC, relpath), encoding="utf-8") as handle:
        return handle.read()


THEME_CSS = _read(os.path.join("styles", "csx-theme.css"))
THEME_ADAPTER = _read(os.path.join("composables", "useThemeAdapter.js"))
APP_PAGE = _read(os.path.join("components", "AppPage.vue"))
APP_PAGE_CHANNELS = _read(os.path.join("components", "AppPageChannels.vue"))
WORKBENCH = _read(os.path.join("components", "PluginWorkbench.vue"))
CONFIG = _read(os.path.join("components", "Config.vue"))
SIDEBAR = _read(os.path.join("components", "config", "ConfigSidebar.vue"))
SECTION = _read(os.path.join("components", "config", "ConfigSection.vue"))
MANAGER = _read(os.path.join("components", "dashboard", "ChannelManager.vue"))
CARD = _read(os.path.join("components", "dashboard", "channel", "ChannelCard.vue"))
MAIN_JS = _read("main.js")


class ThemeSystemTests(unittest.TestCase):
    def test_theme_css_has_design_system_classes(self):
        for cls in (
            ".csx-page-host",
            ".csx-window",
            ".csx-aurora",
            ".csx-window-header",
            ".csx-squircle-icon",
            ".csx-window-footer",
            ".csx-bento-stage",
            ".csx-bezel",
            ".csx-bezel-core",
            ".csx-badge",
            ".csx-badge-blue",
            ".csx-badge-green",
            ".csx-badge-amber",
            ".csx-badge-red",
            ".csx-badge-pink",
            ".csx-badge-grey",
            ".csx-btn-primary",
            ".csx-btn-tonal",
            ".csx-btn-pink",
            ".csx-btn-subtle",
            ".csx-btn-danger",
            ".csx-btn-ghost",
            ".csx-inset-list",
            ".csx-callout",
            ".csx-empty",
            ".csx-tabular",
            ".csx-progress-track",
            ".csx-settings-group",
            ".csx-settings-row",
        ):
            self.assertIn(cls, THEME_CSS, f"设计系统缺类：{cls}")

    def test_theme_css_has_no_vuetify_selectors(self):
        # 联邦构建的 PostCSS vuetify-filter 会剔除一切 .v- / .mdi- 选择器；
        # 先去掉块注释再逐行查选择器。
        code = re.sub(r"/\*.*?\*/", "", THEME_CSS, flags=re.DOTALL)
        for line in code.splitlines():
            self.assertNotRegex(
                line, r"(?<![\w-])\.(v|mdi)-", f"设计系统 CSS 不得含 .v-/.mdi- 选择器：{line}"
            )

    def test_theme_css_imported_by_federation_entries(self):
        # 只写在 main.js 里不够：宿主加载 ./AppPage 等暴露入口时不拉
        # standalone 入口 chunk，设计系统必须由暴露入口自己 import。
        self.assertIn('import "./styles/csx-theme.css"', MAIN_JS, "main.js 应 import csx-theme.css")
        for source, name in (
            (APP_PAGE, "AppPage.vue"),
            (APP_PAGE_CHANNELS, "AppPageChannels.vue"),
            (CONFIG, "Config.vue"),
        ):
            self.assertIn(
                'import "../styles/csx-theme.css"',
                source,
                f"{name} 应 import csx-theme.css",
            )

    def test_theme_adapter_observes_host_theme(self):
        self.assertIn("MutationObserver", THEME_ADAPTER)
        self.assertIn("data-theme", THEME_ADAPTER)
        self.assertIn('data-csx-theme', THEME_ADAPTER)
        self.assertIn('data-csx-transparent', THEME_ADAPTER)
        self.assertIn("useThemeAdapter", THEME_ADAPTER)

    def test_app_page_uses_window_shell_and_keeps_split(self):
        self.assertIn("csx-page-host", APP_PAGE)
        self.assertIn("csx-window", APP_PAGE)
        self.assertIn("csx-aurora", APP_PAGE)
        self.assertIn("useThemeAdapter", APP_PAGE)
        self.assertRegex(APP_PAGE, r'''<ChannelManager\s+v-if="navKey === 'channels'"''')
        self.assertRegex(APP_PAGE, r"<PluginWorkbench\s+v-else")


class WorkbenchBentoTests(unittest.TestCase):
    def test_bento_structure_and_history_table_kept(self):
        self.assertIn("csx-bento-stage", WORKBENCH)
        self.assertIn("csx-bezel", WORKBENCH)
        self.assertIn("csx-tile-grid", WORKBENCH)
        self.assertIn("csx-tile", WORKBENCH)
        self.assertIn("<HistoryTable", WORKBENCH)
        self.assertIn("useHistoryPageData", WORKBENCH)

    def test_header_uses_squircle_and_csx_badges(self):
        self.assertIn("csx-squircle-icon", WORKBENCH)
        self.assertIn("csx-badge", WORKBENCH)
        self.assertIn("csx-window-header", WORKBENCH)

    def test_all_header_actions_kept(self):
        for handler in (
            "openManualDialog",
            "openImmediateSearchConfirm",
            "confirmStopSync",
            "openConfig",
            "toggleTransferPause",
            "offlineVisible",
            "cacheVisible",
        ):
            self.assertIn(handler, WORKBENCH, f"首页入口缺失：{handler}")


class ChannelPageTests(unittest.TestCase):
    def test_manager_uses_badges_and_empty_state(self):
        self.assertIn("csx-badge", MANAGER)
        self.assertIn("csx-empty", MANAGER)
        self.assertIn("还没有渠道，先新增一个", MANAGER)
        self.assertIn("summary.total", MANAGER)

    def test_card_uses_bezel_and_keeps_actions(self):
        self.assertIn('class="channel-card csx-bezel"', CARD)
        self.assertIn("csx-bezel-core", CARD)
        self.assertIn("csx-badge", CARD)
        for event in (
            "toggle-select",
            "set-enabled",
            "open-detail",
            "test",
            "scan",
            "edit",
            "delete",
        ):
            self.assertIn(event, CARD, f"卡片未发出事件 {event}")
        # v1.29.2 触摸目标 44px 不动。
        self.assertIn("min-width: 44px", CARD)
        self.assertIn("min-height: 44px", CARD)


class ConfigPageTests(unittest.TestCase):
    def test_dirty_badge_and_restore(self):
        self.assertIn("isDirty", CONFIG)
        self.assertIn("有未保存修改", CONFIG)
        self.assertIn("已同步", CONFIG)
        self.assertIn("还原更改", CONFIG)
        self.assertIn("restoreConfig", CONFIG)
        self.assertIn("takeSnapshot", CONFIG)

    def test_sidebar_count_badges(self):
        self.assertIn("sectionSwitchCounts", CONFIG)
        self.assertIn("sectionCounts", SIDEBAR)
        self.assertIn("csx-count-badge", SIDEBAR)

    def test_settings_rows_keep_fields(self):
        self.assertIn("csx-settings-row", SECTION)
        self.assertIn("csx-settings-group", SECTION)
        self.assertIn(':cols="12"', SECTION)

    def test_save_flow_unchanged(self):
        self.assertIn('api.post("plugin/CloudSubscribeX/config/save"', CONFIG)
        self.assertIn("save-config-button", CONFIG)


class VersionTests(unittest.TestCase):
    # 3.2.0：四个待修问题与 media_exists 守卫升版，断言随之翻转（原 test_version_3_1_9_consistent）。
    def test_version_3_2_0_consistent(self):
        with open(
            os.path.join(REPO_ROOT, "plugins.v3", "cloudsubscribex", "version.py"),
            encoding="utf-8",
        ) as handle:
            version_py = handle.read()
        self.assertIn('VERSION = "3.2.0"', version_py)
        with open(os.path.join(REPO_ROOT, "package.v3.json"), encoding="utf-8") as handle:
            package = json.load(handle)
        entry = package["CloudSubscribeX"]
        self.assertEqual(entry["version"], "3.2.0")
        notes = entry["history"]["v3.2.0"]
        self.assertNotRegex(notes, r"['`$]", "发版说明不得含英文单引号、反引号、$(")


if __name__ == "__main__":
    unittest.main()
