"""3.5.2：渠道管理页剩余自研样式清干净，改回上游 plain Vuetify（方案 B 修订版收尾）。

只换视觉，不改结构与功能：ChannelManager 统计区 4 个自研 pill 徽标
.csx-badge 改 Vuetify v-chip（tonal），ChannelCard 双层 Bento 结构
（.csx-bezel + .csx-bezel-core）改 plain v-card、卡内徽标改 v-chip，
抽屉 / 编辑弹窗 / 删除弹窗的自研壳（.csx-sheet 头/体/脚）改 plain
Vuetify，按钮上的 csx-btn 各变体全部去掉；唯一有真实定义的自研规则
.csx-bulk-bar（圆角 14px）随批量操作条一起删。
验收红线：渠道列表、启用状态、搜索源开关、抽屉 / 弹窗的打开关闭与保存
逻辑、设置项 232 项（#46 三插件整合后由 240 减到 232）、6 个任务组、接口与后端业务逻辑全部不动。

残留口径（与 3.5.0 设置页测试同款）：注释里提已删的类名不算残留；
localStorage 键 csx-config-expanded-groups: 是功能键（用户已存的分组
折叠状态），必须留；3.7.7 起 csx-config-show-advanced 不再是功能键
（全局“显示高级设置”开关已删，高级字段改随所在组收进默认折叠组），
旧键残留值无人再读，故从允许残留里拿掉；4 处 backdrop-filter
经与 Lite 上游逐行比对是 odomu 1.7.x 原样移植（非 CSX 自研），留着，
本文件把它钉成“与 Lite 一致”而不是删掉。
#46 三插件整合已把 Lite 前端从仓库删掉，比对源随之消失；3.7.0 起改为把
4 行上游原文钉死在本文件里（逐行核对过，与 3.5.1 时 Lite 的行一致），
仍是留着不删的意思。
"""

import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_csx_settings_upstream_3_5_0 import (  # noqa: E402
    BASELINE_KEYS,
    TASK_COUNTS,
    _run_node,
    _sections_script,
)

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(REPO_ROOT, "frontend", "cloudsubscribex", "src")
# 3.7.0：Lite 前端已随 #46 下线，3 行上游原文钉死在这里（与 3.5.1 时 Lite
# frontend/cloudsubscribelite/src 下同名文件的 backdrop-filter 行逐行一致）。
# 3.7.5：HistoryTable.vue 的 blur(1px) 行随失败记录表删除，不再钉住。
EXPECTED_BACKDROP_LINES = {
    # 3.9.8：两处上游 blur 行已随移植删除——账户卡改成原型 .card（无
    # 自带 backdrop-filter），毛玻璃只剩窗口 / Dock 级（原型 CSS 的
    # .window blur(22px) 与 .dock blur(18px)，见本类 test_window_dock_keep_glass）；
    # CheckinTimeline 的“不叠加 blur”注释也随重写删除。仍逐行钉住两文件
    # 不得再出现 backdrop-filter，防止有人把旧 blur 加回来。
    os.path.join("components", "config", "AccountInfo.vue"): [],
    os.path.join("components", "config", "CheckinTimeline.vue"): [],
    # 3.7.4：StatsGrid 的 blur(8px) 随渐变卡一起删除——该卡已改为不透明
    # outlined 紧凑数值行，半透明底没了，blur 无附着对象。
}
CHANNEL_DIR = os.path.join(SRC, "components", "dashboard", "channel")

MANAGER = os.path.join(SRC, "components", "dashboard", "ChannelManager.vue")
CARD = os.path.join(CHANNEL_DIR, "ChannelCard.vue")
DRAWER = os.path.join(CHANNEL_DIR, "ChannelDetailDrawer.vue")
DIALOG = os.path.join(CHANNEL_DIR, "ChannelEditDialog.vue")
CONFIG = os.path.join(SRC, "components", "Config.vue")
SIDEBAR = os.path.join(SRC, "components", "config", "ConfigSidebar.vue")
SECTION = os.path.join(SRC, "components", "config", "ConfigSection.vue")
APP_PAGE = os.path.join(SRC, "components", "AppPage.vue")
APP_PAGE_CHANNELS = os.path.join(SRC, "components", "AppPageChannels.vue")
MAIN_JS = os.path.join(SRC, "main.js")

CHANNEL_FILES = (MANAGER, CARD, DRAWER, DIALOG)

# 3.1.8 留下的自研类名（按文件逐项断言，不许漏）。
GONE_IN_MANAGER = (
    "csx-stats-row",
    "csx-badge",
    "csx-badge-blue",
    "csx-badge-green",
    "csx-badge-grey",
    "csx-badge-pink",
    "csx-badge-dot",
    "csx-tabular",
    "csx-btn",
    "csx-btn-primary",
    "csx-btn-subtle",
    "csx-btn-ghost",
    "csx-btn-danger",
    "csx-btn-sm",
    "csx-bulk-bar",
    "csx-channel-grid",
    "csx-empty",
    "csx-empty-icon",
    "csx-empty-title",
    "csx-empty-subtitle",
    "csx-sheet",
    "csx-sheet-head",
    "csx-sheet-body",
    "csx-sheet-foot",
)
GONE_IN_CARD = (
    "csx-bezel",
    "csx-bezel-core",
    "csx-badge",
    "csx-badge-blue",
    "csx-badge-green",
    "csx-badge-grey",
    "csx-badge-pink",
    "csx-badge-amber",
    "csx-badge-red",
    "csx-badge-dot",
    "csx-tabular",
    "badgeVariant",
)
GONE_IN_DRAWER = (
    "csx-sheet",
    "csx-sheet-head",
    "csx-sheet-foot",
    "csx-btn",
    "csx-btn-primary",
    "csx-btn-subtle",
    "csx-btn-sm",
)
GONE_IN_DIALOG = (
    "csx-sheet",
    "csx-sheet-head",
    "csx-sheet-body",
    "csx-sheet-foot",
    "csx-btn",
    "csx-btn-primary",
    "csx-btn-subtle",
    "csx-btn-sm",
)

# 其余 6 个文件里允许的 csx- 残留：注释里提已删的类名 + 一个功能键
#（csx-config-expanded-groups:；3.7.7 起 csx-config-show-advanced 已退役）。
# 3.8.1：设置页按 115STRM 复刻原型重做——模板里合法使用主题类
#（Config.vue 的 csx-badge/csx-btn/csx-spacer、侧栏的 csx-nav/csx-ni/
# csx-search-box、字段行的 csx-bezel），白名单按实测值钉死；组间分隔
# 变量 csx-config-divider-margin 已随 v-divider 删除而退役，从白名单拿掉。
ALLOWED_RESIDUE = {
    # 3.8.1：Config.vue 模板挂主题作用域根类 csx-scope，并用主题
    # csx-badge（脏态徽标）/ csx-btn（顶栏与 Dock 按钮）/ csx-spacer。
    CONFIG: {
        "csx-*",
        "csx-badge",
        "csx-badge--amber",
        "csx-badge--blue",
        "csx-badge-dot",
        "csx-border-hair",
        "csx-border-hair-2",
        "csx-btn",
        "csx-btn--ghost",
        "csx-btn--icon",
        "csx-btn--pink",
        "csx-btn--primary",
        "csx-btn--sm",
        "csx-btn--subtle",
        "csx-btn--tonal",
        "csx-count-badge",
        "csx-glass",
        "csx-scope",
        "csx-spacer",
        "csx-text-primary",
        "csx-text-secondary",
        "csx-theme",
        "csx-theme.css",
    },
    # 3.8.1：侧栏导航改走主题 .csx-nav（40px 项 + 26px 渐变图标盒
    # .csx-ni + pill 计数 .csx-nav-count），搜索框改原生 .csx-search-box。
    SIDEBAR: {
        "csx-count-badge",
        "csx-nav",
        "csx-nav-count",
        "csx-nav-group",
        "csx-nav-group-title",
        "csx-nav-item",
        "csx-nav-item--active",
        "csx-ni",
        "csx-ni--amber",
        "csx-ni--blue",
        "csx-ni--green",
        "csx-ni--pink",
        "csx-nn",
        "csx-search-box",
        "csx-sidebar",
        "csx-theme.css",
    },
    SECTION: {
        "csx-bezel",
        "csx-bg-card",
        "csx-border-hair-2",
        "csx-config-expanded-groups",
        # 3.7.7：行高/留白统一变量（设置弹窗与七页签共用，见 ConfigSection）。
        "csx-config-row-pad-y",
        "csx-config-row-gap",
        "csx-config-row-label-gap",
        "csx-config-group-gap",
        "csx-config-row-pad-y-mobile",
        "csx-config-row-gap-mobile",
        # 3.8.1：字段列卡片面 token（.csx-bg-card / .csx-r-card /
        # .csx-field-bg / .csx-text-secondary，见 .config-field-col）。
        "csx-field-bg",
        "csx-r-card",
        "csx-text-secondary",
    },
    # 3.8.2：渠道管理无 CsxWindow 壳，作用域由挂载壳提供——AppPage 与
    # AppPageChannels 各包一层 csx-scope 并同步宿主主题；渠道组件本身
    # 仍保持上游 plain（CHANNEL_FILES 的零 csx- 红线不动）。
    APP_PAGE: {"csx-page-host", "csx-window", "csx-aurora", "csx-scope"},
    APP_PAGE_CHANNELS: {"csx-page-host", "csx-window", "csx-scope"},
    MAIN_JS: {"csx-theme.css"},
}


def _read(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def _template_no_comments(path):
    """只取 <template> 部分并去掉 HTML 注释：注释里提已删的类名不算残留。"""
    source = _read(path)
    template = source.split("<script", 1)[0]
    return re.sub(r"<!--.*?-->", "", template, flags=re.DOTALL)


def _script(path):
    return _read(path).split("<script", 1)[1].split("</script>", 1)[0]


def _style_no_comments(path):
    match = re.search(r"<style[^>]*>(.*)</style>", _read(path), flags=re.DOTALL)
    if not match:
        return ""
    return re.sub(r"/\*.*?\*/", "", match.group(1), flags=re.DOTALL)


class TestNoSelfStyledClasses(unittest.TestCase):
    def test_no_csx_in_channel_templates(self):
        for path in CHANNEL_FILES:
            template = _template_no_comments(path)
            found = re.findall(r"csx-[a-z]", template)
            self.assertEqual(found, [], f"{os.path.basename(path)} 模板仍有自研类名")

    def test_no_csx_in_channel_scripts_and_styles(self):
        for path in CHANNEL_FILES:
            script = _script(path)
            self.assertNotIn("csx-", script, f"{os.path.basename(path)} 脚本仍有 csx-")
            style = _style_no_comments(path)
            self.assertNotIn("csx-", style, f"{os.path.basename(path)} 样式块仍有 csx-")

    def test_each_removed_class_gone_per_file(self):
        for path, gone in (
            (MANAGER, GONE_IN_MANAGER),
            (CARD, GONE_IN_CARD),
            (DRAWER, GONE_IN_DRAWER),
            (DIALOG, GONE_IN_DIALOG),
        ):
            name = os.path.basename(path)
            template = _template_no_comments(path)
            script = _script(path)
            style = _style_no_comments(path)
            for cls in gone:
                self.assertNotIn(cls, template, f"{name} 模板仍有 {cls}")
                self.assertNotIn(cls, script, f"{name} 脚本仍有 {cls}")
                self.assertNotIn(cls, style, f"{name} 样式块仍有 {cls}")

    def test_residue_allowlist_in_other_files(self):
        for path, allowed in ALLOWED_RESIDUE.items():
            name = os.path.basename(path)
            if path.endswith(".vue"):
                template = _template_no_comments(path)
                # 3.8.1：模板里允许主题类名（见 ALLOWED_RESIDUE），但不得
                # 出现白名单之外的自研类名。
                found_in_template = set(
                    re.findall(r"csx-[a-z0-9_*.\-]+", template)
                )
                self.assertEqual(
                    found_in_template - allowed,
                    set(),
                    f"{name} 模板仍有白名单外的自研类名",
                )
            found = set(re.findall(r"csx-[a-z0-9_*.\-]+", _read(path)))
            self.assertEqual(
                found, allowed, f"{name} 的 csx- 残留超出允许清单：{found - allowed}"
            )

    def test_backdrop_filter_is_upstream_lite_not_csx(self):
        """3 处 backdrop-filter 是 odomu 1.7.x 原样移植的上游行，不是 CSX 自研：
        删了反而偏离上游，所以留着并钉住原文。Lite 前端已随 #46 下线，比对
        源改为本文件顶部的 EXPECTED_BACKDROP_LINES（与 3.5.1 时 Lite 同名
        文件的行逐行一致）；3.7.4 起 StatsGrid 的 1 处随渐变卡删除，不再钉住。
        3.9.8：AccountInfo 与 CheckinTimeline 的两处也已随移植删除（见
        EXPECTED_BACKDROP_LINES 注释），毛玻璃只剩窗口 / Dock 级。"""
        for rel, expected_lines in EXPECTED_BACKDROP_LINES.items():
            csx_lines = [
                line for line in _read(os.path.join(SRC, rel)).splitlines()
                if "backdrop-filter" in line
            ]
            self.assertEqual(
                csx_lines, expected_lines, f"{rel} 的 backdrop-filter 偏离上游原文"
            )

    def test_window_dock_keep_glass(self):
        # 3.9.8：卡片级 blur 删后，毛玻璃只剩原型 CSS 的窗口 / Dock 两级。
        proto = _read(os.path.join(SRC, "styles", "csx-prototype.css"))
        self.assertIn("backdrop-filter:blur(22px) saturate(170%)", proto, "窗口应保留毛玻璃")
        self.assertIn("backdrop-filter:blur(18px) saturate(160%)", proto, "Dock 应保留毛玻璃")


class TestNativeVuetifyReplacements(unittest.TestCase):
    def test_manager_stats_are_v_chips_with_same_numbers(self):
        template = _template_no_comments(MANAGER)
        self.assertEqual(template.count("<v-chip"), 4, "统计区应为 4 个 v-chip")
        self.assertIn('variant="tonal"', template)
        self.assertIn('color="info"', template)
        self.assertIn('color="success"', template)
        self.assertIn('color="pink"', template)
        for label, expr in (
            ("渠道", "{{ summary.total }}"),
            ("启用", "{{ summary.enabled }}"),
            ("搜索", "{{ summary.search_enabled }}/{{ summary.search_total }}"),
            ("TG 频道", "{{ summary.tg_enabled }}/{{ summary.tg_total }}"),
        ):
            self.assertIn(label, template, f"统计文案缺 {label}")
            self.assertIn(expr, template, f"统计口径变了：{label} 不再是 {expr}")

    def test_card_badges_are_v_chips(self):
        template = _template_no_comments(CARD)
        self.assertEqual(template.count("<v-chip"), 5, "卡片应为 5 个 v-chip")
        self.assertIn('variant="tonal"', template)
        self.assertIn(':color="chipColor(typeColor(item.type))"', template)
        self.assertIn("{{ typeLabel(item.type) }}", template)
        self.assertIn("{{ item.enabled ? \"已启用\" : \"已停用\" }}", template)
        self.assertIn('prepend-icon="mdi-clock-outline"', template)
        self.assertIn("{{ relativeTime(item.stats?.last_scan) }}", template)
        self.assertIn("命中", template)
        self.assertIn("{{ item.stats?.hits || 0 }}", template)
        self.assertIn('color="error"', template)
        self.assertIn("异常", template)
        self.assertIn(':title="item.stats.last_error"', template)

    def test_card_is_plain_v_card(self):
        template = _template_no_comments(CARD)
        self.assertIn('<v-card variant="outlined" class="channel-card">', template)

    def test_dialogs_are_plain_v_card(self):
        for path in (DIALOG, MANAGER):
            template = _template_no_comments(path)
            self.assertIn("<v-card>", template, f"{os.path.basename(path)} 弹窗壳不是 plain v-card")
            self.assertNotIn("<v-card-title class=", template)
            self.assertNotIn("<v-card-text class=", template)
            self.assertNotIn("<v-card-actions class=", template)
        drawer = _template_no_comments(DRAWER)
        self.assertIn("<v-navigation-drawer", drawer)
        self.assertNotIn("class=\"csx-sheet\"", drawer)


class TestChannelBehaviourKept(unittest.TestCase):
    def test_manager_still_loads_channels_and_summary(self):
        manager = _read(MANAGER)
        self.assertIn("plugin/${props.pluginId}/channels", manager)
        self.assertIn("channels/summary", manager)
        template = _template_no_comments(MANAGER)
        self.assertIn('<v-row v-if="filtered.length" dense>', template)
        self.assertIn('<v-col v-for="item in filtered"', template)
        self.assertIn("<ChannelCard", template)
        for binding in (
            '@toggle-select="toggleSelect"',
            '@set-enabled="setEnabled"',
            '@test="testChannel"',
            '@scan="scanChannel"',
            '@edit="openEdit"',
            '@delete="askDelete"',
            '@open-detail="openDetail"',
        ):
            self.assertIn(binding, template, f"卡片事件绑定缺 {binding}")

    def test_bulk_bar_and_delete_kept(self):
        manager = _read(MANAGER)
        self.assertIn("已选 {{ selected.size }} 项", manager)
        self.assertIn("bulkToggle(true)", manager)
        self.assertIn("bulkToggle(false)", manager)
        self.assertIn("selected.clear()", manager)
        self.assertIn("deleteVisible", manager)
        self.assertIn("confirmDelete", manager)
        self.assertIn("确认删除", manager)

    def test_card_keeps_switch_and_actions(self):
        card = _read(CARD)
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
        self.assertIn(":disabled=\"item.type !== 'tg_channel'\"", card)
        self.assertIn("channel-switch", card)

    def test_drawer_keeps_detail_lines(self):
        drawer = _read(DRAWER)
        self.assertIn("<v-navigation-drawer", drawer)
        self.assertIn("detailLines", drawer)
        self.assertIn("渠道详情", drawer)
        self.assertIn("detail.stats?.hits", drawer)
        self.assertIn("relativeTime(detail.stats?.last_scan)", drawer)
        self.assertIn("emit('update:open', false)", drawer)
        self.assertIn("emit('edit')", drawer)

    def test_edit_dialog_keeps_form_and_save(self):
        dialog = _read(DIALOG)
        for field in (
            "form.name",
            "form.type",
            "form.priority",
            "form.enabled",
            "form.tg.channel",
            "form.tg.scan_limit",
            "form.tg.keywords",
            "form.tg.exclude_keywords",
        ):
            self.assertIn(field, dialog, f"编辑表单缺字段 {field}")
        self.assertIn("<ConfigSection", dialog)
        self.assertIn('@load-options="loadChannelDynamicOptions"', dialog)
        self.assertIn('@refresh-options="refreshChannelDynamicOptions"', dialog)
        self.assertIn("emit('submit')", dialog)
        self.assertIn(":loading=\"saving\"", dialog)
        self.assertIn("保存", dialog)

    def test_settings_232_keys_and_groups_unchanged(self):
        data = _run_node(
            _sections_script(
                "const allKeys = sections.flatMap((s) => (s.groups || [])"
                ".flatMap((g) => (g.fields || []).map((f) => f.key))).filter(Boolean);\n"
                "console.log(JSON.stringify({\n"
                "  counts: Object.fromEntries(sections.map((s) => [s.value, "
                "(s.groups || []).flatMap((g) => g.fields || []).length])),\n"
                "  totalKeys: allKeys.length,\n"
                "  uniqueKeys: new Set(allKeys).size,\n"
                "  sortedKeys: [...new Set(allKeys)].sort(),\n"
                "}));\n"
            )
        )
        self.assertEqual(data["counts"], TASK_COUNTS, "6 个任务组设置数变了")
        self.assertEqual(data["totalKeys"], 262)  # 3.9.7 P1：4 键跨组复用，总数 262，去重后 258
        self.assertEqual(data["uniqueKeys"], len(BASELINE_KEYS))
        self.assertEqual(data["sortedKeys"], BASELINE_KEYS)


if __name__ == "__main__":
    unittest.main()
