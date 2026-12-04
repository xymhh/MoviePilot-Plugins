"""v1.24.0：Config.vue / ChannelManager.vue 前端拆分的静态接线测试。

Config.vue（3427 行）拆成：
- components/config/ConfigSidebar.vue（侧栏导航 + 品牌 + 状态看板）
- components/config/ConfigSourceTestDialog.vue（搜索渠道测试弹窗）
- components/config/ConfigAutoSubscribeTestDialog.vue（榜单测试弹窗）
- components/config/ConfigResourcePreviewDialog.vue（资源内容预览弹窗）
- components/config/ConfigUnlockDialog.vue（解锁确认弹窗）
- utils/sourceTestHelpers.js（搜索测试弹窗的纯函数，供父子共用）

ChannelManager.vue（1056 行）拆成：
- components/dashboard/channel/ChannelCard.vue（渠道卡片）
- components/dashboard/channel/ChannelDetailDrawer.vue（详情抽屉）
- components/dashboard/channel/ChannelEditDialog.vue（新增/编辑弹窗，
  含 <ConfigSection> 与 v1.18.4 动态选项绑定）

本文件只做静态断言（import 路径错误由 vite 构建兜底）；行为不变由
构建 + 全量套件保证。
"""

from __future__ import annotations

import os
import re
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

CONFIG = os.path.join(
    REPO_ROOT, "frontend", "cloudsubscribex", "src", "components", "Config.vue"
)
CONFIG_DIR = os.path.join(
    REPO_ROOT, "frontend", "cloudsubscribex", "src", "components", "config"
)
CHANNEL_MANAGER = os.path.join(
    REPO_ROOT,
    "frontend",
    "cloudsubscribex",
    "src",
    "components",
    "dashboard",
    "ChannelManager.vue",
)
CHANNEL_DIR = os.path.join(
    REPO_ROOT,
    "frontend",
    "cloudsubscribex",
    "src",
    "components",
    "dashboard",
    "channel",
)
HELPERS = os.path.join(
    REPO_ROOT, "frontend", "cloudsubscribex", "src", "utils", "sourceTestHelpers.js"
)


def _read(path: str) -> str:
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def _config_child(name: str) -> str:
    return _read(os.path.join(CONFIG_DIR, name))


def _channel_child(name: str) -> str:
    return _read(os.path.join(CHANNEL_DIR, name))


class ConfigSplitTest(unittest.TestCase):
    def test_config_children_exist_and_are_mounted(self):
        config = _read(CONFIG)
        for name, tag in (
            ("ConfigSidebar.vue", "<ConfigSidebar"),
            ("ConfigSourceTestDialog.vue", "<ConfigSourceTestDialog"),
            ("ConfigAutoSubscribeTestDialog.vue", "<ConfigAutoSubscribeTestDialog"),
            ("ConfigResourcePreviewDialog.vue", "<ConfigResourcePreviewDialog"),
            ("ConfigUnlockDialog.vue", "<ConfigUnlockDialog"),
        ):
            self.assertTrue(
                os.path.exists(os.path.join(CONFIG_DIR, name)),
                f"缺少拆分出的子组件 {name}",
            )
            self.assertIn(tag, config, f"Config.vue 未挂载 {tag}")
            self.assertIn(
                f'from "./config/{name}"', config, f"Config.vue 未引入 {name}"
            )

    def test_moved_template_left_config(self):
        config = _read(CONFIG)
        for marker in (
            '<aside class="config-sidebar">',
            '<v-dialog v-model="sourceTestVisible"',
            '<v-dialog v-model="autoSubscribeTestVisible"',
            '<v-dialog v-model="previewVisible"',
            '<v-dialog v-model="unlockVisible"',
        ):
            self.assertNotIn(marker, config, f"模板片段仍留在 Config.vue：{marker}")

    def test_sidebar_child_owns_nav_and_status(self):
        sidebar = _config_child("ConfigSidebar.vue")
        # 3.8.1：侧栏根 class 加主题 .csx-sidebar；底部状态面板已删
        #（115STRM 参照：侧栏只有搜索框 + 导航）。
        # 3.9.8：侧栏根是原型 .sidebar + .config-sidebar，导航项是 .nav-item。
        self.assertIn('<aside class="sidebar config-sidebar">', sidebar)
        self.assertIn("nav-item", sidebar)
        # 3.7.7：全局“显示高级设置”开关已删，侧栏不再持有它。
        self.assertNotIn('label="显示高级设置"', sidebar)
        self.assertNotIn("update:showAdvanced", sidebar)
        self.assertNotIn("sidebar-status-panel", sidebar)
        self.assertIn('@click="emit(\'nav-click\'', sidebar)

    def test_dialog_children_own_their_dialogs(self):
        # 3.9.10：四个子弹层已改原型自研弹层（Teleport 到 body +
        # .overlay 壳 + 各自专属 .sheet，不再是 v-dialog 的 *-dialog
        # 根类）。每子弹层仍拥有自己的弹层壳与内容接线。
        source_test = _config_child("ConfigSourceTestDialog.vue")
        self.assertNotIn("<v-dialog", source_test, "搜索测试弹窗已换原型 SHEET")
        self.assertIn('Teleport to="body"', source_test)
        self.assertIn('class="sheet source-test-sheet"', source_test)
        self.assertIn("search-tmdb", source_test)
        self.assertIn("tmdbCandidates", source_test)
        autosub = _config_child("ConfigAutoSubscribeTestDialog.vue")
        self.assertNotIn("<v-dialog", autosub, "榜单测试弹窗已换原型 SHEET")
        self.assertIn('Teleport to="body"', autosub)
        self.assertIn('class="sheet auto-subscribe-test-sheet"', autosub)
        self.assertIn("providerName", autosub)
        preview = _config_child("ConfigResourcePreviewDialog.vue")
        self.assertNotIn("<v-dialog", preview, "资源预览弹窗已换原型 SHEET")
        self.assertIn('Teleport to="body"', preview)
        self.assertIn('class="sheet source-preview-sheet"', preview)
        self.assertIn("previewBreadcrumbs", preview)
        self.assertIn("function formatPreviewSize", preview)
        unlock = _config_child("ConfigUnlockDialog.vue")
        self.assertNotIn("<v-dialog", unlock, "解锁确认弹窗已换原型 SHEET")
        self.assertIn('Teleport to="body"', unlock)
        self.assertIn('class="sheet unlock-sheet"', unlock)
        self.assertIn("unlockItem", unlock)
        self.assertIn("confirm-unlock", unlock)

    def test_source_test_helpers_shared_module(self):
        helpers = _read(HELPERS)
        for name in (
            "export function formatElapsed",
            "export function tmdbCandidateSubtitle",
            "export function testItemStatus",
            "export function canPreviewResource",
            "export function previewResourceKey",
        ):
            self.assertIn(name, helpers)
        config = _read(CONFIG)
        # 父组件只留它在逻辑里还要用的两个（unlockResource / previewResource）。
        self.assertIn(
            'import { canPreviewResource, previewResourceKey } from "../utils/sourceTestHelpers.js"',
            config,
        )
        dialog = _config_child("ConfigSourceTestDialog.vue")
        self.assertIn("sourceTestHelpers.js", dialog)
        # 五个纯函数定义已搬出 Config.vue，不再有两份实现。
        for name in (
            "function formatElapsed(",
            "function tmdbCandidateSubtitle(",
            "function testItemStatus(",
            "function canPreviewResource(",
            "function previewResourceKey(",
            "function formatPreviewSize(",
            "function previewFileIcon(",
        ):
            self.assertNotIn(name, config, f"纯函数仍留在 Config.vue：{name}")

    def test_config_keeps_pinned_wiring(self):
        # 3.8.0：导航白名单已由 6 个新任务组直出替代，旧白名单片段
        # '"subscribe", "subsources", "upgrade"' 不再存在；提供方名
        # 改从任务组“订阅同步”的 subtabs 取，逻辑本身仍钉在 Config.vue。
        config = _read(CONFIG)
        self.assertIn("allSections", config)
        # 3.7.7：全局高级开关已删，showAdvanced 与 csx-config-show-advanced
        # 不再存在（高级字段改随所在组收进默认折叠组，见 fields.js）。
        self.assertNotIn("showAdvanced", config)
        self.assertNotIn("csx-config-show-advanced", config)
        self.assertIn('items: ["subscribe-sync"]', config)
        self.assertIn('s.value === "subscribe-sync"', config)
        self.assertIn("const autoSubscribeProviderNames = computed(() => {", config)
        self.assertIn("defaults: {},", config)
        self.assertIn("options.defaults = data.defaults", config)
        self.assertIn("function pickFields(keys) {", config)


class ChannelManagerSplitTest(unittest.TestCase):
    def test_channel_children_exist_and_are_mounted(self):
        manager = _read(CHANNEL_MANAGER)
        for name, tag in (
            ("ChannelCard.vue", "<ChannelCard"),
            ("ChannelDetailDrawer.vue", "<ChannelDetailDrawer"),
            ("ChannelEditDialog.vue", "<ChannelEditDialog"),
        ):
            self.assertTrue(
                os.path.exists(os.path.join(CHANNEL_DIR, name)),
                f"缺少拆分出的子组件 {name}",
            )
            self.assertIn(tag, manager, f"ChannelManager.vue 未挂载 {tag}")
            self.assertIn(
                f'from "./channel/{name}"', manager, f"ChannelManager.vue 未引入 {name}"
            )

    def test_moved_template_left_channel_manager(self):
        manager = _read(CHANNEL_MANAGER)
        self.assertNotIn('<v-card variant="outlined" class="channel-card">', manager)
        self.assertNotIn("<v-navigation-drawer", manager)
        self.assertNotIn('<v-dialog v-model="dialogVisible"', manager)

    def test_card_child_owns_card_actions(self):
        card = _channel_child("ChannelCard.vue")
        # 3.5.2：卡片自研 Bento 双层结构（.csx-bezel + .csx-bezel-core）已删，
        # 改回 plain v-card，class 回到单独的 channel-card；徽标改 Vuetify v-chip。
        # 注释里提已删的类名不算残留，先去掉 HTML 注释再断言。
        template = re.sub(r"<!--.*?-->", "", card, flags=re.DOTALL)
        self.assertIn('class="channel-card"', template)
        self.assertNotIn("csx-bezel", template)
        self.assertNotIn("csx-bezel-core", template)
        for event in (
            "toggle-select",
            "set-enabled",
            "open-detail",
            "test",
            "scan",
            "edit",
            "delete",
        ):
            self.assertIn(event, card, f"卡片未发出事件 {event}")

    def test_detail_drawer_child_owns_drawer(self):
        drawer = _channel_child("ChannelDetailDrawer.vue")
        self.assertIn("<v-navigation-drawer", drawer)
        self.assertIn("detailLines", drawer)
        self.assertIn("渠道详情", drawer)

    def test_edit_dialog_keeps_dynamic_options_binding(self):
        # v1.18.4 链路：绑定随弹窗搬到 ChannelEditDialog.vue，加载器仍在父组件。
        dialog = _channel_child("ChannelEditDialog.vue")
        self.assertIn("<ConfigSection", dialog)
        self.assertIn('@load-options="loadChannelDynamicOptions"', dialog)
        self.assertIn('@refresh-options="refreshChannelDynamicOptions"', dialog)
        manager = _read(CHANNEL_MANAGER)
        self.assertIn("resolveDynamicField(field, channelOptions)", manager)
        self.assertIn("pansou: {}", manager)
        self.assertIn("ui_options?${query}", manager)
        self.assertIn("channelOptions[scope] = scopeOptions", manager)
        self.assertGreaterEqual(
            manager.count("void preloadChannelDynamicOptions()"), 3
        )
        self.assertIn(
            ':load-channel-dynamic-options="loadChannelDynamicOptions"', manager
        )
        self.assertIn(
            ':refresh-channel-dynamic-options="refreshChannelDynamicOptions"',
            manager,
        )

    def test_edit_dialog_keeps_tg_and_config_branches(self):
        dialog = _channel_child("ChannelEditDialog.vue")
        self.assertIn("form.type === 'tg_channel'", dialog)
        self.assertIn("formSection.groups.length", dialog)
        self.assertIn("该搜索渠道没有可配置项", dialog)


if __name__ == "__main__":
    unittest.main()
