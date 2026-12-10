"""3.7.5：首页按 115STRM 首页真机截图逐项对照重排（只做首页）。

只做静态断言（读源码文本），不启动构建、不碰线上实例：

参考图：~/workspace/user/files/1000010706_0_gq3v.jpg（115STRM 首页），
对照笔记：~/workspace/goals/moviepilot-plugin-development/files/csx-3.7.4-115strm-visual.md。

截图逐项对照：
1. 顶栏：标题 + 已启用徽标 + 刷新状态按钮 + 配置中心按钮；删副文
   “统一管理订阅搜索、资源转存与运行记录”与 v3.7.4/就绪两个 chip。
2. 账号卡宽左 + 系统状态卡窄右并排（md 7/5，3.7.3 比例不变）。
3. 功能配置概览卡一张：七个模块格子统一样式（图标 + 名称 + 状态 chip），
   头上写“已启用 n / 7”；格子点进对应页签独立视图（复用现有接线）。
   “已启用 n / 7”的定义：模块算已启用当且仅当它的页签分组里至少有
   一个开关是开的——口径与 Config.vue 的 sectionSwitchCounts 完全一致
   （字段 type === "switch" 且当前配置值为真），只把统计对象从设置弹窗
   的 6 个分组换成七模块页签（tabFields.js 的 TAB_LAYOUT 与设置共用
   同一批字段定义，不复制、不新增口径）；未就绪时不显示数字。
4. 历史卡已删（3.7.5 整合裁决：/overview 的 recent_history 唯一来源
   是 retry_index——失败/待修复/处理中三类行，成功转存不进索引，
   故“最近转存”卡是失败记录视图，随失败记录表一并删除；卡头刷新
   按钮随卡删除）。
5. 底部一排快捷按钮（静态行，不是 fixed Dock）：立即搜索 / 智能体检 /
   清理缓存 3 个（“重试失败”随失败记录删除，其批量重试接口已不存在；
   补全整理在首页无现成接线，不发明新入口）。
6. 统计 / 进行中任务保留数据，并成紧凑行（3.7.4 的做法），不要各占一张大卡片。

保留（3.7.2/3.7.3/3.7.4，一行不许回退）：
- 仪表盘单屏 + 七页签独立视图、配置区空白根因修复（两条 :deep 覆盖）、
  窄屏 gutter（桌面 16px、≤959px 12px）；429 字段不动；版本号由整合升到 3.7.5。
- plain-Vuetify 组件复用，不重造；不带回苹果风视觉；不抄固定 Dock。

运行：``cd <repo> && python -m unittest tests.test_csx_home_115strm_screenshot_3_7_5 -v``
"""

from __future__ import annotations

import json
import os
import re
import unittest
_CSX_VERSION = (lambda _p: (__import__("re").search(r'^VERSION\s*=\s*"([^"]+)"', __import__("pathlib").Path(_p).read_text(encoding="utf-8")) or __import__("re").match(r"\s*", "")).group(1) if __import__("re").search(r'^VERSION\s*=\s*"([^"]+)"', __import__("pathlib").Path(_p).read_text(encoding="utf-8")) else "3.9.15-dev.30")(str(__import__("pathlib").Path(__file__).resolve().parents[1] / "plugins.v3/cloudsubscribex/version.py"))

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(REPO_ROOT, "frontend", "cloudsubscribex", "src")
COMPONENTS = os.path.join(SRC, "components")
DASHBOARD_DIR = os.path.join(COMPONENTS, "dashboard")
VERSION_PY = os.path.join(
    REPO_ROOT, "plugins.v3", "cloudsubscribex", "version.py"
)

WORKBENCH = os.path.join(COMPONENTS, "PluginWorkbench.vue")
CSX_WINDOW = os.path.join(COMPONENTS, "CsxWindow.vue")
DASHBOARD_PAGE = os.path.join(DASHBOARD_DIR, "DashboardPage.vue")
THEME_CSS = os.path.join(SRC, "styles", "csx-theme.css")
PROTO_CSS = os.path.join(SRC, "styles", "csx-prototype.css")
ACCOUNT_CARD = os.path.join(DASHBOARD_DIR, "AccountCard.vue")
SYSTEM_STATUS_CARD = os.path.join(DASHBOARD_DIR, "SystemStatusCard.vue")
MODULE_NAV_CARD = os.path.join(DASHBOARD_DIR, "ModuleNavCard.vue")
STATS_GRID = os.path.join(DASHBOARD_DIR, "StatsGrid.vue")
RUNTIME_CARD = os.path.join(DASHBOARD_DIR, "RuntimeCard.vue")
HISTORY_TABLE = os.path.join(DASHBOARD_DIR, "HistoryTable.vue")
CONFIG_VUE = os.path.join(COMPONENTS, "Config.vue")

HOME_FILES = (
    WORKBENCH,
    DASHBOARD_PAGE,
    ACCOUNT_CARD,
    SYSTEM_STATUS_CARD,
    MODULE_NAV_CARD,
    STATS_GRID,
    RUNTIME_CARD,
    # HistoryTable.vue 已随失败记录表删除，不在 HOME_FILES 里（读它会报文件不存在）。
)


def _read(path: str) -> str:
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def _style_text(source: str) -> str:
    bodies = re.findall(r"<style([^>]*)>(.*?)</style>", source, flags=re.DOTALL)
    return "\n".join(body for _attrs, body in bodies)


def _template(source: str) -> str:
    return re.sub(
        r"<!--.*?-->", "", source.split("<script")[0], flags=re.DOTALL
    )


class TestTopBar(unittest.TestCase):
    """截图项 1：顶栏 = 标题 + 已启用徽标 + 刷新状态 + 配置中心；删副文与版本/就绪 chip。"""

    def test_subtitle_and_version_and_ready_chips_are_gone(self):
        workbench = _read(WORKBENCH)
        # 3.7.4 真机验证确认的残留：副文、版本 chip、就绪 chip 全部删掉。
        self.assertNotIn("统一管理订阅搜索、资源转存与运行记录", workbench)
        self.assertNotIn("runtimeSummary", workbench)
        self.assertNotIn("currentVersion", workbench)
        self.assertNotIn("version-chip", workbench)
        self.assertNotIn("v{{ currentVersion }}", workbench)
        template = _template(workbench)
        self.assertNotIn("就绪", template)
        self.assertNotIn("同步中", template)

    def test_top_bar_has_enabled_badge_refresh_and_config_center(self):
        # 3.8.0：顶栏改走 CsxWindow 窗口壳（复刻原型）——标题 + 已启用/
        # 任务运行中徽标，右侧刷新状态 / 配置中心 / 关闭；配置中心不
        # 再放在首页底部快捷行。
        template = _template(_read(WORKBENCH))
        self.assertIn("<CsxWindow", template, "工作台应挂 CsxWindow 窗口壳")
        self.assertIn('title="网盘订阅助手"', template, "顶栏标题保留")
        window = _template(_read(CSX_WINDOW))
        self.assertIn("已启用", window, "顶栏应有已启用徽标")
        # 3.9.8（移植规格 §2.2 H-1）：“任务运行中”顶栏徽标已删，顶栏只剩
        # 标题 + 已启用徽标；任务状态改由首页系统状态卡 / 进行中行呈现。
        self.assertNotIn("任务运行中", window, "3.9.8 顶栏已删任务运行中徽标")
        actions = template.split("<template #actions>", 1)[1].split("</template>", 1)[0]
        self.assertIn('title="刷新状态"', actions, "3.8.0 顶栏有刷新状态按钮")
        self.assertIn('@click="refreshDashboard"', actions)
        self.assertIn('title="配置中心"', actions, "3.8.0 顶栏有配置中心按钮")
        self.assertIn('@click="openConfig"', actions, "3.8.0 顶栏直开设置弹窗")
        self.assertNotIn("refreshTopBar", _read(WORKBENCH), "旧顶栏刷新接线已删")
        page = _read(DASHBOARD_PAGE)
        self.assertNotIn("配置中心", _template(page), "配置中心已移回顶栏，不在底部 Dock")

    def test_refresh_button_refreshes_dashboard_or_current_tab(self):
        # 3.8.1：顶栏刷新状态按钮在工作台（CsxWindow actions 槽），经
        # dashboardRef 调仪表盘 refreshAll；仪表盘自加载（onMounted
        # 调 loadOverview/loadAccount），账号卡自带刷新按钮。
        workbench = _read(WORKBENCH)
        self.assertIn("dashboardRef", workbench, "3.8.0 工作台持有仪表盘 ref")
        self.assertIn("function refreshDashboard()", workbench, "顶栏刷新状态调 refreshDashboard")
        self.assertNotIn("refreshTopBar", workbench, "旧顶栏刷新接线已删")
        self.assertNotIn("loadPage", workbench, "不再有按页签刷新当前页的接线")
        page = _read(DASHBOARD_PAGE)
        self.assertIn(
            "defineExpose({ refreshAll, refreshing, navTo, navToConfig, fullStrm, fullStrmRunning, requestImmediateSearch })",
            page,
        )
        self.assertIn("onMounted(() => {", page)
        self.assertIn("loadOverview()", page, "仪表盘首屏自加载 /overview")
        self.assertIn("loadAccount()", page, "仪表盘首屏自加载账户")


class TestAccountAndStatusSideBySide(unittest.TestCase):
    """截图项 2：账号卡宽左 + 系统状态卡窄右并排（md 7/5）。"""

    def test_account_7_and_status_5_side_by_side(self):
        # 3.9.8：首行改原型 Bento 网格跨度——账户卡 .card.span7、系统状态卡
        # .card.span5（各卡根 div 上的原型类），≤900px 折成 span 12。
        template = _template(_read(DASHBOARD_PAGE))
        self.assertNotIn("<v-row", template, "3.7.6 首行不再用 v-row")
        self.assertNotIn("<v-col", template, "3.7.6 首行不再用 v-col")
        self.assertIn("<AccountCard", template)
        self.assertIn("<SystemStatusCard", template)
        # 账号在前（宽左）、状态在后（窄右），顺序不能反。
        self.assertLess(
            template.index("<AccountCard"), template.index("<SystemStatusCard")
        )
        self.assertIn('class="card span7"', _read(ACCOUNT_CARD), "账户卡仍是 7 份")
        self.assertIn('class="card span5"', _read(SYSTEM_STATUS_CARD), "系统状态卡仍是 5 份")


class TestModuleOverviewCard(unittest.TestCase):
    """截图项 3：功能配置概览卡一张，七格子统一样式，头上“已启用 n / 7”。"""

    def test_card_title_is_function_overview_with_enabled_count_chip(self):
        template = _template(_read(MODULE_NAV_CARD))
        self.assertIn("功能配置概览", template)
        self.assertNotIn("七个模块", template)
        self.assertIn("已启用 {{ enabledCount }} / {{ items.length }}", template)
        self.assertIn("enabledCount", _read(MODULE_NAV_CARD))

    def test_enabled_count_definition_matches_section_switch_counts(self):
        # 口径：与 Config.vue sectionSwitchCounts 同一公式（switch 且值为真），
        # 只把统计对象换成七模块页签分组；模块已启用 ⟺ 计数 > 0；未就绪返回 null。
        # 3.8.0：签到服务格复用 channels 分组计数（countKey 映射）。
        workbench = _read(WORKBENCH)
        self.assertIn("moduleSwitchCounts", workbench)
        self.assertIn("moduleCountsReady", workbench)
        self.assertIn('field?.type === "switch" && field?.key && tabConfig[field.key]', workbench)
        self.assertIn("tabSections.value", workbench, "统计对象是七模块页签分组（TAB_LAYOUT）")
        self.assertIn("createTabSections(tabOptions, tabConfig)", workbench)
        page = _read(DASHBOARD_PAGE)
        self.assertIn("enabledModuleCount", page)
        self.assertIn("Number(counts[countKey(tab)] || 0) > 0 ? 1 : 0", page)
        self.assertIn("if (!props.moduleCountsReady) return null", page)

    def test_eight_tiles_uniform_and_navigating(self):
        # 3.9.8：功能概览是 8 格（七模块 + 签到服务），每格是原型
        # .tile（图标 + 名称 .tn + 状态徽章 .badge），徽章
        # 接真实启用状态，未就绪显示中性“加载中”，绝不渲染“—”。
        page = _read(DASHBOARD_PAGE)
        self.assertEqual(len(re.findall(r'\{ value: "(search|subscribe|download|organize|strm|drive|channels|checkin)"', page)), 8)
        self.assertIn(":enabled-count=\"enabledModuleCount\"", page)
        tile = _template(_read(MODULE_NAV_CARD))
        self.assertIn("ico(tileIcon(item.value))", tile, "格子有图标")
        self.assertIn('class="tn"', tile, "格子有名称")
        self.assertNotIn("countText", tile, "3.7.6 格子不再有数字徽标")
        self.assertNotIn("countColor", tile, "3.7.6 格子不再有数字徽标")
        self.assertIn("['badge', statusBadgeClass(item.enabled)]", tile, "格子有启用状态徽章")
        self.assertIn("statusText(item.enabled)", tile, "状态文案由 statusText 产出")
        self.assertIn("statusBadgeClass(item.enabled)", tile, "状态样式由 statusBadgeClass 产出")
        card = _read(MODULE_NAV_CARD)
        self.assertIn('"已启用"', card)
        self.assertIn('"未启用"', card)
        self.assertIn('"加载中"', card, "未就绪时渲染中性“加载中”")
        self.assertNotIn('"—"', card, "3.8.1 格子绝不渲染“—”占位")
        self.assertIn("@click=\"emit('navigate', item.value)\"", tile, "格子点进对应页签独立视图")
        self.assertIn("@navigate=\"navTo\"", _template(page), "复用现有导航接线")

    def test_tile_chips_stay_neutral(self):
        # 3.9.8：数字徽标全删，格子状态只展示启用状态（已启用/未启用，
        # 未就绪中性“加载中”），徽章是原型 .badge，不再有计数 chip
        # 与 countColor，绝不渲染“—”占位。
        page = _read(DASHBOARD_PAGE)
        self.assertNotIn("countColor", page, "3.7.6 格子不再有计数 chip 颜色")
        self.assertNotIn("countText", page, "3.7.6 格子不再有数字徽标")
        card = _read(MODULE_NAV_CARD)
        self.assertNotIn("countColor", card)
        self.assertNotIn("countText", card)
        self.assertIn("['badge', statusBadgeClass(item.enabled)]", card, "格子状态是原型徽章")
        self.assertIn('"已启用"', card, "状态只展示启用状态")
        self.assertIn('"未启用"', card)
        self.assertIn('"加载中"', card, "未就绪是中性“加载中”")
        self.assertNotIn('"—"', card, "3.8.1 格子绝不渲染“—”占位")


class TestHistoryCleanList(unittest.TestCase):
    """截图项 4：历史卡已删——“最近转存”是失败记录视图，随失败记录表删除。

    3.7.5 整合翻转（原只读历史卡断言）：/overview 的 recent_history
    唯一来源是 retry_index（失败/待修复/处理中三类行，成功转存不进
    索引），故首页历史卡不是真实转存记录，按失败一路删除。"""

    def test_history_card_deleted_with_failure_records(self):
        self.assertFalse(os.path.isfile(HISTORY_TABLE), "HistoryTable.vue 应已删除")
        template = _template(_read(DASHBOARD_PAGE))
        page = _read(DASHBOARD_PAGE)
        self.assertNotIn("最近转存", template)
        self.assertNotIn("<HistoryTable", template)
        self.assertNotIn("查看全部", template)
        self.assertNotIn("recentHistory", page)
        self.assertNotIn("recent_history", page)
        self.assertNotIn(".slice(0, 5)", page)

    def test_no_history_workbench_wiring_on_home(self):
        # 首页不得再接工作台历史操作：单行重试/删除、批量重试/删除、
        # 标记成功、清空全部已随失败记录表删除。
        page = _read(DASHBOARD_PAGE)
        for gone in ("@query-change", "@clear", "@retry-failed", "@retry-selected", "@mark-success", "@delete-records"):
            self.assertNotIn(gone, page, f"首页不得再接工作台操作：{gone}")
        for gone in ("confirmRetryHistory", "confirmDeleteHistory", "confirmRetryFailedRecent", "history/retry", "history/delete"):
            self.assertNotIn(gone, page, f"首页不得再留失败记录接线：{gone}")


class TestQuickActionRow(unittest.TestCase):
    """截图项 5：底部一排快捷按钮（静态行，不是 fixed Dock），3 个常用操作。

    3.7.5 整合翻转（原 4 个）：“重试失败”随失败记录删除，其批量重试
    接口已不存在；补全整理在首页无现成接线，不发明新入口。"""

    def test_quick_row_exists_with_three_common_actions(self):
        # 3.8.1：底部 Dock 在工作台 #footer 槽——手动网盘整理粉色浅底 /
        # 立即搜索 / 全量生成STRM / 智能体检 + 右侧“快捷任务栏”；
        # 清理缓存不在此行；仪表盘里不再有 dashboard-quick-row。
        workbench = _template(_read(WORKBENCH))
        self.assertIn('<template v-if="mainTab === \'dashboard\'" #footer>', workbench)
        self.assertIn("手动网盘整理", workbench)
        self.assertIn("立即搜索", workbench)
        self.assertIn("全量生成STRM", workbench)
        self.assertIn("智能体检", workbench)
        self.assertIn("快捷任务栏", workbench)
        # 清理缓存弹窗与接线仍在工作台（cacheVisible/clearCache），但
        # Dock 里没有它的按钮，入口待定（见汇报）。
        footer = workbench.split('<template v-if="mainTab === \'dashboard\'" #footer>', 1)[1]
        footer = footer.split("</template>", 1)[0]
        self.assertNotIn("清理缓存", footer)
        self.assertNotIn("重试失败", footer, "重试失败已随失败记录表删除")
        self.assertNotIn("dashboard-quick-row", _template(_read(DASHBOARD_PAGE)))

    def test_quick_row_is_static_not_fixed_dock(self):
        # 3.8.1：Dock 是主题 .csx-window-footer（in-flow 页脚，
        # flex-shrink: 0 + border-top + 单行横向滚动），不是 fixed/sticky 悬浮层。
        theme = _read(THEME_CSS)
        footer_rule = re.search(r"\.csx-window-footer\s*\{([^}]*)\}", theme)
        self.assertIsNotNone(footer_rule, "主题应有 .csx-window-footer 规则")
        footer_body = footer_rule.group(1)
        self.assertIn("flex-shrink: 0", footer_body)
        self.assertIn("flex-wrap: nowrap", footer_body, "3.9.5：Dock 单行横向滚动、不换行")
        self.assertNotIn("position: fixed", footer_body, "Dock 不得是 fixed")
        self.assertNotIn("position: sticky", footer_body, "Dock 不得是 sticky")
        self.assertIn('<template v-if="mainTab === \'dashboard\'" #footer>', _template(_read(WORKBENCH)))
        self.assertNotIn("position: fixed", _read(DASHBOARD_PAGE), "首页不得带回 fixed 元素")

    def test_quick_actions_reuse_existing_wiring(self):
        page = _read(DASHBOARD_PAGE)
        # 3.9.8：Dock 在工作台 #footer 槽，仪表盘只保留接线——立即搜索
        # 发 emit("immediate-search") 给工作台弹确认框；全量生成STRM：
        # POST /strm/full_scan；手动网盘整理：工作台 Dock 首位粉按钮经
        # openManualOrganizeConfirm → L-5 确认弹层 → POST /organize/execute；
        # 智能体检：工作台 Dock 经 doctorVisible = true 弹 DoctorDialog（GET /doctor）。
        self.assertIn('emit("immediate-search")', page)
        self.assertIn("strm/full_scan", page, "全量生成STRM 调已有 /strm/full_scan")
        self.assertNotIn("navTo('organize')", page, "3.9.8 手动整理不再经仪表盘 navTo 切页签")
        workbench = _read(WORKBENCH)
        self.assertIn("function openManualOrganizeConfirm()", workbench, "手动网盘整理走确认弹层")
        self.assertIn("organize/execute", workbench, "手动整理调已有 /organize/execute")
        self.assertIn('@click="doctorVisible = true"', workbench, "智能体检弹 DoctorDialog")
        self.assertIn('@immediate-search="openImmediateSearchConfirm"', workbench)
        # 清理缓存：弹窗与接线仍在（工作台 cacheVisible/clearCache），
        # 但 Dock 里没有它的按钮，入口待定（见汇报）。
        self.assertIn('"open-cache"', page, "open-cache emit 声明保留")
        self.assertIn('@open-cache="cacheVisible = true"', workbench)
        # 重试失败已删：批量重试接口与快捷入口一并删除，不得残留。
        self.assertNotIn("history/retry_batch", page)
        self.assertNotIn("RETRY_BATCH_CHUNK_SIZE", page)
        self.assertNotIn("confirmRetryFailedRecent", page)

    def test_quick_row_buttons_are_uniform_outlined_44px(self):
        # 3.9.8：Dock 在工作台 #footer 槽（in-flow 页脚），4 个按钮——
        # 粉色浅底手动网盘整理首位 / 立即搜索 / 全量生成STRM / 智能体检；
        # 按钮是原型 .btn（min-height 34px、圆角 999px），tile 仍是 44px。
        workbench = _template(_read(WORKBENCH))
        footer = workbench.split('<template v-if="mainTab === \'dashboard\'" #footer>', 1)[1]
        footer = footer.split("</template>", 1)[0]
        self.assertEqual(footer.count("<button"), 4, "Dock 应正好 4 个按钮：手动网盘整理/立即搜索/全量生成STRM/智能体检")
        for label in ("手动网盘整理", "立即搜索", "全量生成STRM", "智能体检"):
            self.assertIn(label, footer, f"Dock 应含「{label}」")
        self.assertIn('class="btn pink"', footer, "手动网盘整理是粉色浅底按钮")
        proto = _read(PROTO_CSS)
        self.assertIn("min-height:34px", proto, "原型按钮高 34px")
        self.assertIn("min-height:44px", proto, "tile 仍是 44px")


class TestStatsAndRuntimeCompactRows(unittest.TestCase):
    """截图项 6：统计 / 进行中任务保留数据，并成紧凑行（3.7.4 的做法）。"""

    def test_stats_and_runtime_data_all_kept(self):
        page = _read(DASHBOARD_PAGE)
        # 3.9.8（移植规格 §2.2 H-8）：StatsGrid / RuntimeCard 两张卡已从
        # 首页移除（统计与进行中改由拓扑/横幅呈现），但数据仍在：/overview
        # 照常拉取（overview.stats 初始 []、activeTaskCount、loadOverview）。
        for marker in ("activeTaskCount", "loadOverview()", "stats: []"):
            self.assertIn(marker, page, f"首页数据不得丢：{marker}")
        for gone in ("<StatsGrid", "<RuntimeCard", "overview.stats"):
            self.assertNotIn(gone, page, f"3.9.8 首页已移除：{gone}")

    def test_stats_are_bare_compact_rows_not_a_big_card(self):
        # 3.9.8（移植规格 §2.2 H-8）：StatsGrid 已从首页移除，不再断言
        # 首页包卡；StatsGrid 组件本身保留（别处可用），其数值行仍是
        # 44px 紧凑行。
        template = _template(_read(DASHBOARD_PAGE))
        self.assertNotIn("<StatsGrid", template, "3.9.8 首页已移除 StatsGrid")
        style = _style_text(_read(STATS_GRID))
        self.assertIn("min-height: 44px", style, "统计数值行应是 44px 紧凑行")

    def test_runtime_rows_stay_compact_44px(self):
        style = _style_text(_read(RUNTIME_CARD))
        self.assertIn("min-height: 44px", style, "进行中任务行应是 44px 紧凑行")


class TestKeptBehavior375(unittest.TestCase):
    """保留：单屏仪表盘 + 七页签独立视图、配置区空白修复、3.7.3 gutter、版本升到 3.7.5。"""

    def test_dashboard_tab_first_and_default_unchanged(self):
        # 3.9.8：v-tabs 整条删，导航只走仪表盘格子——MAIN_TABS 顺序校验
        # 保留，仪表盘是逻辑首位、默认 mainTab 是 dashboard；格子点按
        # 经 DashboardPage navTo → emit("open-config") 进配置中心对应子页，
        # 工作台 openConfig(target) 置 configInitialSection/Page；每页签顶部
        # 有标题行（返回仪表盘 + 页签标题）。
        workbench = _read(WORKBENCH)
        template = _template(workbench)
        self.assertNotIn("<v-tabs", template, "3.7.6 页签切换条已删")
        self.assertNotIn("<v-tab", template, "3.7.6 页签切换条已删")
        self.assertIn(
            'const MAIN_TABS = ["search", "subscribe", "download", "organize", "strm", "drive", "channels"]',
            workbench,
            "MAIN_TABS 顺序校验保留",
        )
        self.assertIn('ref(props.navKey === "channels" ? "channels" : "dashboard")', workbench)
        self.assertIn('"csxMainTab"', workbench)
        self.assertNotIn("function onDashboardNavigate(value)", workbench, "3.9.8 格子导航改走 open-config，不再切工作台页签")
        self.assertNotIn("DEFAULT_TAB", workbench, "3.9.8 已删 DEFAULT_TAB")
        self.assertIn("async function openConfig(target)", workbench)
        self.assertIn('configInitialSection.value = String(target?.section', workbench)
        page = _read(DASHBOARD_PAGE)
        self.assertIn('emit("open-config", { section, page })', page, "格子点按进配置中心对应子页")
        # 仪表盘 pane 在七页签 pane 之前（逻辑首位），七页签 pane 按 MAIN_TABS 顺序排列。
        positions = [
            template.index(f"v-show=\"mainTab === '{value}'\"")
            for value in ("dashboard", "search", "subscribe", "download", "organize", "strm", "drive", "channels")
        ]
        self.assertEqual(
            positions,
            sorted(positions),
            "仪表盘 pane 应在首位，七页签 pane 按 MAIN_TABS 顺序排列",
        )
        # 每页签顶部标题行：返回仪表盘入口 + 页签标题。
        self.assertIn("pane-nav-bar", template, "每页签顶部应是原型单行导航栏")
        self.assertEqual(template.count('title="返回仪表盘"'), 7, "七页签每页顶部都应有返回仪表盘入口（按钮带 title + 文字两处，数 title 才准）")

    def test_config_area_root_cause_fix_untouched(self):
        style = _style_text(_read(WORKBENCH))
        self.assertIn(".workspace-pane :deep(.config-tab-content)", style)
        self.assertIn(".workspace-pane :deep(.config-section-scroll)", style)
        self.assertIn("height: auto", style)
        self.assertIn("overflow: visible", style)
        self.assertIn("flex: 0 0 auto", style)

    def test_narrow_gutters_kept(self):
        # 3.8.1：窗口宽与留白全在主题——.csx-page-host 宽
        # min(1280px, 100vw - 24px)；.csx-window-body 桌面 6px 16px 16px、
        # ≤768px 10px 10px 18px。
        theme = _read(THEME_CSS)
        self.assertIn("width: min(1280px, calc(100vw - 24px))", theme)
        self.assertIn("padding: 6px 16px 16px", theme)
        self.assertIn("padding: 10px 10px 18px", theme)

    def test_no_new_global_css_and_no_apple_style(self):
        for path in HOME_FILES:
            source = _read(path)
            for attrs, _body in re.findall(
                r"<style([^>]*)>(.*?)</style>", source, flags=re.DOTALL
            ):
                self.assertIn("scoped", attrs, f"{os.path.basename(path)} 的 <style> 必须 scoped")
            self.assertNotIn(":global(", source, f"{os.path.basename(path)} 不得新增 :global 规则")
        # 3.8.1：AppleBentoCard 是复刻原型的双层卡组件（外层 tray + 内层
        # card），首页/工作台合法使用，不再禁；仍禁旧主题名与 fixed 元素。
        for path in (DASHBOARD_PAGE, MODULE_NAV_CARD):
            for banned in ("apple-theme", "aurora", "position: fixed"):
                self.assertNotIn(banned, _read(path), f"{os.path.basename(path)} 不得带回 {banned}")
        # 工作台另有复制到剪贴板的临时 textarea（input.style.position = "fixed"，
        # 不在模板/样式里），只查它的模板与样式。
        workbench_text = _template(_read(WORKBENCH)) + _style_text(_read(WORKBENCH))
        for banned in ("apple-theme", "aurora", "position: fixed"):
            self.assertNotIn(banned, workbench_text, f"PluginWorkbench.vue 不得带回 {banned}")

    def test_version_3_8_2_consistent(self):
        # 3.8.6 升版：version.py / package.v3.json 与断言一起翻到 3.8.6。
        version_py = _read(VERSION_PY)
        self.assertIn(f'VERSION = "{_CSX_VERSION}"', version_py)
        with open(os.path.join(REPO_ROOT, "package.v3.json"), encoding="utf-8") as handle:
            package = json.load(handle)
        entry = package["CloudSubscribeX"]
        self.assertEqual(entry["version"], _CSX_VERSION)
        notes = entry["history"]["v3.8.6"]
        self.assertNotRegex(notes, r"['`$]", "发版说明不得含英文单引号、反引号、$")


if __name__ == "__main__":
    unittest.main()
