"""3.4.0 方案 B 阶段 2 回归测试：插件主 UI 改回上游结构 + 体检说真话。

#46 §6（七页签）更新：3.4.0 的三页（任务 / 失败记录 / 渠道管理）已拆成
七页（搜索 / 订阅 / 下载 / 整理 / STRM / 网盘驱动 / 渠道管理），
失败记录按 stage 分流进四页，体检挂网盘驱动页，离线任务常驻下载页。
本文件的静态断言按七页签改写；字段并集与 stage 映射见
tests/test_csx_workbench_seven_tabs_46.py。

静态部分（读源码文本，不拉起前端）：
1. PluginWorkbench 是 v-container + v-tabs 七页，默认订阅页
   （直达渠道管理仍走 AppPage 的 navKey 分流）；
2. Bento 网格、运行状态卡、失败速览卡、功能瓷片、自研徽标与全部 csx-* 类名消失；
3. 订阅页复用上游移植的 RuntimeCard（odomu 1.7.x 原样搬入）与
   已有 /overview 数据（转存统计与最近转存已移回仪表盘）；
   失败记录按 stage 分流进搜索 / 订阅 / 下载 / 整理四页
   （TabFailureTable）；渠道管理页是 ChannelManager（组件不动，
   Tab 内渲染与直达路由共用）；
4. 滚动骨架：全站唯一滚动区是 .workspace-body，顶栏与 Tab 栏固定在外层，
   不锁 html/body，不恢复 overflow: hidden !important 全局锁；
5. 版本号是纯文本（点版本号不再清缓存重载），状态是 Vuetify 原生 v-chip，
   体检不在“更多”菜单里（在网盘驱动页卡片），离线任务不在菜单里
   （在下载页常驻）。

行为部分（体检 _check_drive，桩 owner，不连真机）：
6. 网盘管理器未建 / 驱动未注册 → ERROR；
7. 账户信息读取抛错 → WARN（无法验证，不说成网盘坏了）；
8. connected=False → ERROR（未登录或登录已过期，带回原始错误文案）；
9. 网盘不支持账户信息查询 → WARN（无法验证，不是未登录）；
10. connected=True → OK（带用户名）。
"""

from __future__ import annotations

import os
import re
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__))))

from plugin_env import install_app_mocks, load_module, register_package

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC = REPO_ROOT / "frontend" / "cloudsubscribex" / "src"
V3_BASE = str(REPO_ROOT / "plugins.v3" / "cloudsubscribex")


def _read(path: Path) -> str:
    with open(path, encoding="utf-8") as handle:
        return handle.read()


WORKBENCH = _read(SRC / "components" / "PluginWorkbench.vue")
APP_PAGE = _read(SRC / "components" / "AppPage.vue")
RUNTIME_CARD = _read(SRC / "components" / "dashboard" / "RuntimeCard.vue")
STATS_GRID = _read(SRC / "components" / "dashboard" / "StatsGrid.vue")
TEMPLATE = re.sub(r"<!--.*?-->", "", WORKBENCH.split("<script")[0], flags=re.DOTALL)
STYLE = re.sub(
    r"/\*.*?\*/",
    "",
    re.search(r"<style[^>]*>(.*)</style>", WORKBENCH, flags=re.DOTALL).group(1),
    flags=re.DOTALL,
)


def _load_doctor():
    """打桩后加载真实 doctor 模块（只加载一次，供全部用例共用）。"""
    if "cloudsubscribex.core.api.doctor" in sys.modules:
        return sys.modules["cloudsubscribex.core.api.doctor"]
    install_app_mocks("app.core", "app.core.cache")
    register_package("cloudsubscribex", paths=[V3_BASE])
    register_package("cloudsubscribex.core", paths=[f"{V3_BASE}/core"])
    register_package("cloudsubscribex.core.api", paths=[f"{V3_BASE}/core/api"])
    register_package("cloudsubscribex.utils", paths=[f"{V3_BASE}/utils"])
    load_module("cloudsubscribex.core.delegation", f"{V3_BASE}/core/delegation.py")
    load_module("cloudsubscribex.core.bypass_guard", f"{V3_BASE}/core/bypass_guard.py")
    load_module("cloudsubscribex.utils.cache", f"{V3_BASE}/utils/cache.py")
    return load_module(
        "cloudsubscribex.core.api.doctor", f"{V3_BASE}/core/api/doctor.py"
    )


class WorkbenchUpstreamTests(unittest.TestCase):
    def test_tabs_seven_pages_default_dashboard(self):
        # 3.7.6：v-tabs 整条删，导航只走仪表盘格子——MAIN_TABS 顺序校验
        # 保留；navKey 非 channels 时默认 mainTab 是 dashboard（不再是
        # 订阅页），无效导航目标仍落到订阅页（DEFAULT_TAB）。
        self.assertNotIn("<v-tabs", TEMPLATE, "3.7.6 页签切换条已删")
        self.assertNotIn("<v-tab", TEMPLATE, "3.7.6 页签切换条已删")
        self.assertIn(
            'const MAIN_TABS = ["search", "subscribe", "download", "organize", "strm", "drive", "channels"]',
            WORKBENCH,
            "MAIN_TABS 顺序校验保留",
        )
        for value, label in (
            ("search", "网盘搜索"),
            ("subscribe", "订阅管理"),
            ("download", "下载管理"),
            ("organize", "网盘整理"),
            ("strm", "STRM生成"),
            ("drive", "网盘驱动"),
            ("channels", "渠道管理"),
        ):
            self.assertIn(f"v-show=\"mainTab === '{value}'\"", TEMPLATE, f"缺 {label} 页签 pane")
            self.assertIn(label, TEMPLATE)
        self.assertNotIn("失败记录", TEMPLATE, "失败记录不再单独成页")
        self.assertIn("v-show=\"mainTab === 'dashboard'\"", TEMPLATE, "首位应是仪表盘 pane")
        # 3.7.2：首屏默认仪表盘页签；只有直达渠道管理（navKey=channels）才默认渠道页。
        # 3.9.8：七页签内部默认已删（DEFAULT_TAB/onDashboardNavigate
        # 已删），格子点按改走 open-config 进配置中心对应子页。
        self.assertIn(
            'ref(props.navKey === "channels" ? "channels" : "dashboard")', WORKBENCH
        )
        self.assertNotIn('const DEFAULT_TAB = "subscribe"', WORKBENCH, "3.9.8 已删 DEFAULT_TAB")
        self.assertNotIn("DEFAULT_TAB", WORKBENCH)
        self.assertIn("async function openConfig(target)", WORKBENCH)

    def test_bento_tiles_and_self_made_classes_gone(self):
        # 3.9.8 修订：115STRM 式窗口壳与原型类名按任务书复刻回来——
        # 工作台只允许 CsxWindow 壳 + 顶栏 actions 槽的原型 .btn 按钮类；
        # 旧 Bento 瓷片 / 失败速览 / 运行状态卡仍不得回来。
        self.assertIn("<CsxWindow", TEMPLATE, "工作台应挂 CsxWindow 窗口壳")
        self.assertIn('class="btn', TEMPLATE, "顶栏 actions 槽用原型按钮类")
        self.assertNotIn("csx-btn", TEMPLATE, "3.9.8 主题按钮类已改原型 .btn")
        for gone in (
            "csx-workbench-bento",
            "csx-history-bezel",
            "csx-tile",
            "功能瓷片",
            "失败速览",
            "运行状态卡",
        ):
            self.assertNotIn(gone, TEMPLATE, f"自研结构未删干净：{gone}")
        window = _read(SRC / "components" / "CsxWindow.vue")
        # 3.9.8：已启用徽标是原型 .badge（任务运行中徽标已按 H-1 删除），
        # 圆角图标是原型 .app-ico（ico() 描边 SVG）。
        self.assertIn('class="badge green"', window, "已启用徽标由 CsxWindow 渲染")
        self.assertIn('class="app-ico"', window, "圆角图标由 CsxWindow 渲染")
        self.assertNotIn("csx-badge", window, "3.9.8 主题徽章类已改原型 .badge")
        self.assertNotIn("csx-squircle", window, "3.9.8 圆角图标类已改原型 .app-ico")
        self.assertNotIn("forceReloadApp", WORKBENCH, "点版本号清缓存重载已删除")

    def test_subscribe_tab_reuses_upstream_runtime_card(self):
        # 3.7.6：订阅页不再复用 RuntimeCard（运行中任务只在仪表盘看）——
        # RuntimeCard、:runtime="runtime" 与 stop-task 接线一并删除；
        # 上游移植文件本身仍在，RuntimeCard 只在仪表盘用。
        subscribe = _read(SRC / "components" / "tabs" / "SubscribeTab.vue")
        template = re.sub(r"<!--.*?-->", "", subscribe.split("<script")[0], flags=re.DOTALL)
        self.assertNotIn("<RuntimeCard", template, "3.7.6 订阅页不再挂 RuntimeCard")
        self.assertNotIn(":runtime=\"runtime\"", template, "3.7.6 订阅页不再传 runtime prop")
        self.assertNotIn("@stop-task", subscribe, "3.7.6 订阅页不再有 stop-task 接线")
        self.assertNotIn("<StatsGrid", template)
        self.assertNotIn("最近转存", template)
        # 上游移植文件存在、标明来源、无自研类名——3.8.1 起 StatsGrid
        # 允许引用主题 token（var(--csx-*) + .csx-scope 注释），RuntimeCard
        # 仍不得有任何 csx-。3.9.8：StatsGrid 头注释按原型重写（不再标
        # odomu 来源——它是原型数值行），token 引用新增 --csx-blue-strong。
        for source, marker in ((RUNTIME_CARD, "runtime-panel"), (STATS_GRID, "stats-grid")):
            self.assertIn(marker, source)
        self.assertIn("odomu 1.7.x", RUNTIME_CARD, "RuntimeCard 移植文件应标明上游来源")
        self.assertNotIn("odomu 1.7.x", STATS_GRID, "3.9.8 StatsGrid 已按原型重写，不再是上游移植")
        self.assertNotIn("csx-", RUNTIME_CARD, "RuntimeCard 不得有自研类名")
        self.assertEqual(
            set(re.findall(r"csx-[a-z0-9_*.\-]+", STATS_GRID)),
            {"csx-*", "csx-bg-inset", "csx-blue-strong", "csx-scope", "csx-text-primary"},
            "StatsGrid 的 csx- 只许是主题 token 引用",
        )
        # 3.9.8（移植规格 §2.2 H-8）：RuntimeCard 已从首页移除；进行中
        # 状态改由系统状态卡任务行呈现（:task-active 接 activeTaskCount）。
        dashboard = _read(SRC / "components" / "dashboard" / "DashboardPage.vue")
        self.assertNotIn("<RuntimeCard", dashboard, "3.9.8 首页已移除 RuntimeCard")
        self.assertNotIn(':runtime="overview.runtime', dashboard)
        self.assertIn(':task-active="activeTaskCount > 0"', dashboard, "任务状态仍由系统状态卡呈现")

    def test_history_split_into_four_tabs(self):
        # 3.7.5：失败记录删除——四个页签的 TabFailureTable 与批量操作接线
        # （重试/标记成功/删除/清空）全部删除，工作台的分流函数
        # filterFailuresByTab 与确认处理函数随之删除。
        self.assertNotIn("<HistoryTable", TEMPLATE)
        for name in ("SearchTab", "SubscribeTab", "DownloadTab", "OrganizeTab"):
            source = _read(SRC / "components" / "tabs" / f"{name}.vue")
            self.assertNotIn("<TabFailureTable", source, f"{name} 不应再有失败记录表")
            for prop in (
                "@retry=\"emit('retry', $event)\"",
                "@retry-failed=\"emit('retry-failed', $event)\"",
                "@retry-selected=\"emit('retry-selected', $event)\"",
                "@mark-success=\"emit('mark-success', $event)\"",
                "@delete=\"emit('delete', $event)\"",
                "@delete-records=\"emit('delete-records', $event)\"",
                "@clear=\"emit('clear')\"",
            ):
                self.assertNotIn(prop, source, f"{name} 失败记录接线应删除：{prop}")
        for prop in (
            "@retry=\"confirmRetryHistory\"",
            "@retry-failed=\"confirmRetryFailedHistory\"",
            "@retry-selected=\"confirmRetrySelectedHistory\"",
            "@mark-success=\"confirmMarkHistorySuccess\"",
            "@delete=\"confirmDeleteHistory\"",
            "@delete-records=\"confirmDeleteRecords\"",
            "@clear=\"openClearHistory\"",
        ):
            self.assertNotIn(prop, WORKBENCH, f"workbench 失败记录接线应删除：{prop}")
        self.assertNotIn("filterFailuresByTab", WORKBENCH, "分流函数已随失败记录表删除")

    def test_channels_tab_renders_same_channel_manager(self):
        # Tab 内渲染与直达路由共用同一组件：AppPage 按 navKey 分流保留。
        self.assertIn("<ChannelManager", TEMPLATE)
        self.assertIn(":active=\"mainTab === 'channels'\"", TEMPLATE)
        self.assertIn("navKey === 'channels'", APP_PAGE)
        self.assertIn("<ChannelManager", APP_PAGE)

    def test_workspace_body_is_only_scroll_region(self):
        # 3.8.1：工作台样式里不再有任何 overflow-y: auto——唯一滚动区
        # 搬进主题 .csx-window-body（见 test_home_scroll_3_1_9）；
        # .workspace-body 只按内容撑开，不内滚。
        self.assertEqual(STYLE.count("overflow-y: auto"), 0, "工作台样式里不得再有内滚区")
        self.assertNotIn("overflow: hidden !important", STYLE)
        self.assertNotIn("html:has", STYLE)
        self.assertNotIn("body:has", STYLE)
        # 3.7.6：页签切换条已删，不再断言页签栏位置与 sticky；顶栏固定
        # 在外层 flex 列里（滚动区之外）。3.8.0：顶栏与滚动区搬进 CsxWindow
        # 壳——<header> 在 .csx-window-body 之前，body 是唯一实际滚动区。
        # 3.9.8：body div 另挂原型 .scroll 类（class="csx-window-body scroll"）。
        window = _read(SRC / "components" / "CsxWindow.vue")
        template = window.split("<template>", 1)[1]
        self.assertLess(template.index("<header"), template.index('class="csx-window-body scroll"'))
        self.assertIn("<CsxWindow", TEMPLATE, "工作台应挂 CsxWindow 窗口壳")
        self.assertNotIn("workspace-tabs-wrap", TEMPLATE, "3.7.6 页签切换条已删")
        self.assertNotIn("workspace-tabs-wrap", STYLE, "3.7.6 页签切换条样式已删")
        self.assertNotIn("position: sticky", STYLE, "3.7.6 不再有页签栏 sticky")
        self.assertNotIn("overflow-y: scroll", STYLE, "其余容器不得另设滚动区")

    def test_version_chip_removed_and_doctor_moved_to_drive_tab(self):
        # 3.7.5：顶栏按 115STRM 首页截图重排，版本 chip 与“同步中/就绪”
        # 状态 chip 已删（3.7.4 真机验证确认的残留），改为已启用徽标。
        # 3.8.0：已启用徽标由 CsxWindow 渲染（工作台模板里只挂壳）。
        self.assertNotIn("version-chip", TEMPLATE)
        self.assertNotIn("currentVersion", WORKBENCH)
        self.assertNotIn("就绪", TEMPLATE)
        self.assertNotIn("同步中", TEMPLATE)
        window = _read(SRC / "components" / "CsxWindow.vue")
        self.assertIn("已启用", window, "已启用徽标由 CsxWindow 渲染")
        # #46 §6：体检不在「更多」菜单里（在网盘驱动页卡片），
        # 离线任务不在菜单里（在下载页常驻）。
        self.assertNotIn('title="体检"', TEMPLATE)
        self.assertNotIn("mdi-stethoscope", TEMPLATE)
        self.assertNotIn('title="离线任务"', TEMPLATE)
        drive = _read(SRC / "components" / "tabs" / "DriveTab.vue")
        self.assertIn("<DoctorPanel", drive)
        download = _read(SRC / "components" / "tabs" / "DownloadTab.vue")
        self.assertIn("<OfflineTasksPanel", download)


class DoctorDriveTruthTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doctor = _load_doctor()

    def _api(self, manager, load=None):
        owner = SimpleNamespace(
            _drive_manager=manager,
            _cloud_drive_key="115",
            _load_drive_account=load,
        )
        return self.doctor.DoctorApi(owner)

    def test_manager_missing_is_error(self):
        status, detail, _fix, tab = self._api(None)._check_drive({})
        self.assertEqual(status, self.doctor.STATUS_ERROR)
        self.assertIn("未初始化", detail)
        self.assertEqual(tab, "drive")

    def test_active_drive_missing_is_error(self):
        api = self._api(SimpleNamespace(active_drive=None))
        status, detail, _fix, tab = api._check_drive({})
        self.assertEqual(status, self.doctor.STATUS_ERROR)
        self.assertIn("未注册成功", detail)
        self.assertEqual(tab, "drive")

    def test_account_probe_error_is_warn_not_error(self):
        def _raise(key, force=False):
            raise RuntimeError("boom")

        api = self._api(SimpleNamespace(active_drive=object()), _raise)
        status, detail, _fix, tab = api._check_drive({})
        self.assertEqual(status, self.doctor.STATUS_WARN)
        self.assertIn("无法验证", detail)
        self.assertEqual(tab, "drive")

    def test_not_connected_is_error_with_original_message(self):
        calls = {}

        def _load(key, force=False):
            calls["key"] = key
            calls["force"] = force
            return {"connected": False, "error": "Cookie 已过期"}

        api = self._api(SimpleNamespace(active_drive=object()), _load)
        status, detail, fix, tab = api._check_drive({})
        self.assertEqual(status, self.doctor.STATUS_ERROR)
        self.assertIn("未登录或登录已过期", detail)
        self.assertIn("Cookie 已过期", detail)
        self.assertIn("重新扫码登录", fix)
        self.assertEqual(tab, "drive")
        # 真查必须带 force=True 绕过账户信息缓存，且查的是当前网盘键。
        self.assertEqual(calls, {"key": "115", "force": True})

    def test_unsupported_account_info_is_warn_not_error(self):
        def _load(key, force=False):
            return {"connected": False, "error": "该网盘不支持账户信息查询"}

        api = self._api(SimpleNamespace(active_drive=object()), _load)
        status, detail, _fix, tab = api._check_drive({})
        self.assertEqual(status, self.doctor.STATUS_WARN)
        self.assertIn("无法验证", detail)
        self.assertEqual(tab, "drive")

    def test_connected_is_ok_with_user_name(self):
        def _load(key, force=False):
            return {"connected": True, "user": {"name": "阿明"}}

        api = self._api(SimpleNamespace(active_drive=object()), _load)
        status, detail, fix, tab = api._check_drive({})
        self.assertEqual(status, self.doctor.STATUS_OK)
        self.assertIn("已登录", detail)
        self.assertIn("阿明", detail)
        self.assertIsNone(fix)
        self.assertIsNone(tab)


if __name__ == "__main__":
    unittest.main()
