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
    """“显示高级设置”在 162px 侧栏里不许再折成两行；标签文案本身不动。"""

    def test_label_text_unchanged(self):
        self.assertIn('label="显示高级设置"', SIDEBAR)

    def test_label_does_not_wrap(self):
        toggle = SIDEBAR.split(".sidebar-advanced-toggle :deep(.v-label) {", 1)[1]
        toggle = toggle.split("}", 1)[0]
        self.assertIn("white-space: nowrap", toggle)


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
        self.assertIn(':cols="12"', CONFIG_SECTION)


if __name__ == "__main__":
    unittest.main()
