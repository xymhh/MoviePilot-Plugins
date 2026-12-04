"""v1.29.2：移动端 UI 修复的静态接线测试。

只做静态断言（读 .vue 源码文本）：桌面宽视口下推断出的手机问题逐项
核实过代码——其中多项此前已是响应式（历史卡片列表、配置弹窗全屏、
频道监控统计 2 列、渠道栅格、主页按钮图标化、“更多工具” bottom end），
本文件锁定本次真正改动的 7 处 + 4 处已有响应式行为不回归。

3.1.5：失败记录页（HistoryTable.vue / PluginWorkbench.vue）与频道监控页
（TgMonitor.vue）已删，相关断言随之删除；只留仍挂载的配置侧栏、
渠道卡片、配置分区断言。
"""

from __future__ import annotations

import os
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(REPO_ROOT, "frontend", "cloudsubscribex", "src")


def _read(relpath: str) -> str:
    with open(os.path.join(SRC, relpath), encoding="utf-8") as handle:
        return handle.read()


SIDEBAR = _read(os.path.join("components", "config", "ConfigSidebar.vue"))
CHANNEL_CARD = _read(
    os.path.join("components", "dashboard", "channel", "ChannelCard.vue")
)
CONFIG_SECTION = _read(os.path.join("components", "config", "ConfigSection.vue"))


class ConfigSidebarLabelTests(unittest.TestCase):
    """3.7.7：全局“显示高级设置”开关已删，侧栏不再有该开关及其样式。"""

    def test_advanced_toggle_removed(self):
        self.assertNotIn('label="显示高级设置"', SIDEBAR)
        self.assertNotIn("sidebar-advanced-toggle", SIDEBAR)

    def test_no_toggle_label_css_left(self):
        self.assertNotIn(".sidebar-advanced-toggle", SIDEBAR)


class ChannelCardTouchTargetTests(unittest.TestCase):
    """渠道卡片底部图标按钮触摸目标不小于 44px。"""

    def test_channel_action_buttons_min_44px(self):
        actions = CHANNEL_CARD.split(".channel-actions :deep(.v-btn) {", 1)[1]
        actions = actions.split("}", 1)[0]
        self.assertIn("min-width: 44px", actions)
        self.assertIn("min-height: 44px", actions)


class AlreadyResponsiveRegressionTests(unittest.TestCase):
    """此前已是响应式的行为不回归（桌面推断时误以为缺失的几项）。"""

    def test_config_fields_full_width_on_xs(self):
        # 3.9.8：v-col 网格已删，配置区是普通块级 div，靠 width/max-width
        # 100% + min-width: 0 占满窄屏宽度，不再靠 :cols="12" 撑满。
        self.assertNotIn("v-col", CONFIG_SECTION)
        self.assertNotIn(":cols=", CONFIG_SECTION)
        block = CONFIG_SECTION.split(".config-tab-content {")[1].split("}")[0]
        self.assertIn("width: 100%", block)
        self.assertIn("max-width: 100%", block)
        self.assertIn("min-width: 0", block)


if __name__ == "__main__":
    unittest.main()
