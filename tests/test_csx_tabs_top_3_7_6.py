"""3.7.6：六个页签视图顶部的乱东西删除（只做删除，不改功能与数据）。

Howard 手机验 3.7.5 后投诉：各页签视图顶部都顶着个大横幅/大卡。
本版只改六个页签视图内部，不管首页与工作台壳（另有人在改）：

- SearchTab：删整张“搜索入口”卡（含手动添加与立即搜索两个按钮；
  手动添加搬到搜索页标题行，由工作台路加；立即搜索只在首页底部
  快捷行，不再重复）；随之删 manual-add / immediate-search 两个 emit。
- SubscribeTab：删顶部的 RuntimeCard（运行中任务只在仪表盘“进行中
  任务”卡里看，不两处并存；停止单任务的操作随它走）；随之删 runtime /
  active 两个 props 与 stop-task emit、删 RuntimeCard 的 import。
- DownloadTab：删“上传背压”整张卡（纯只读状态展示，无任何控件；
  阈值本身是驱动页的配置字段，不受影响）；随之删 backpressure prop。
- OrganizeTab / StrmTab：删“暂无聚合接口”info 横幅（v-alert 整块）。
- DriveTab：不动（插件体检卡 DoctorPanel 是正经功能，且是首页底部
  “智能体检”的落点）。

只做静态断言（读源码文本），不启动构建、不碰线上实例。模板断言
先剥注释（沿用 test_csx_home_visual_cleanup_3_7_4.py 的 _template），
3.7.6 的删除说明注释本身不算残留。

运行：``cd <repo> && python -m unittest tests.test_csx_tabs_top_3_7_6 -v``
"""

from __future__ import annotations

import os
import re
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TABS_DIR = os.path.join(
    REPO_ROOT, "frontend", "cloudsubscribex", "src", "components", "tabs"
)
DASHBOARD_DIR = os.path.join(
    REPO_ROOT, "frontend", "cloudsubscribex", "src", "components", "dashboard"
)

SEARCH_TAB = os.path.join(TABS_DIR, "SearchTab.vue")
SUBSCRIBE_TAB = os.path.join(TABS_DIR, "SubscribeTab.vue")
DOWNLOAD_TAB = os.path.join(TABS_DIR, "DownloadTab.vue")
ORGANIZE_TAB = os.path.join(TABS_DIR, "OrganizeTab.vue")
STRM_TAB = os.path.join(TABS_DIR, "StrmTab.vue")
DRIVE_TAB = os.path.join(TABS_DIR, "DriveTab.vue")
RUNTIME_CARD = os.path.join(DASHBOARD_DIR, "RuntimeCard.vue")

# 六个页签的配置 section aria-label（TabConfigSection 绑定一律不动）。
TAB_SECTIONS = (
    (SEARCH_TAB, "网盘搜索配置"),
    (SUBSCRIBE_TAB, "订阅管理配置"),
    (DOWNLOAD_TAB, "下载转存"),
    (ORGANIZE_TAB, "网盘整理配置"),
    (STRM_TAB, "STRM生成配置"),
    (DRIVE_TAB, "网盘驱动配置"),
)


def _read(path: str) -> str:
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def _template(source: str) -> str:
    return re.sub(
        r"<!--.*?-->", "", source.split("<script")[0], flags=re.DOTALL
    )


def _script(source: str) -> str:
    return source.split("<script", 1)[1] if "<script" in source else ""


def _emits(source: str) -> list[str]:
    match = re.search(r"defineEmits\(\[(.*?)\]\)", _script(source), flags=re.DOTALL)
    if not match:
        return []
    return re.findall(r'"([^"]+)"', match.group(1))


def _props(source: str) -> list[str]:
    match = re.search(r"defineProps\(\{(.*?)\n\}\)", _script(source), flags=re.DOTALL)
    if not match:
        return []
    return re.findall(r"^\s{2}(\w+)\s*:", match.group(1), flags=re.MULTILINE)


class TestSearchEntryCardRemoved(unittest.TestCase):
    """3.7.6：SearchTab 顶部的“搜索入口”卡整张删除。"""

    def test_search_entry_card_gone(self):
        template = _template(_read(SEARCH_TAB))
        for gone in (
            "搜索入口",
            "手动添加",
            "立即搜索",
            "mdi-link-variant-plus",
            "mdi-magnify",
            "<v-card",
        ):
            self.assertNotIn(gone, template, f"SearchTab 不得再有搜索入口卡：{gone}")

    def test_search_emits_only_save(self):
        # manual-add / immediate-search 两个 emit 已删，只留 save；
        # 3.8.6：去频道监控（TG 行）新增 goto-tg-monitor。
        self.assertEqual(_emits(_read(SEARCH_TAB)), ["save", "goto-tg-monitor"])
        script = _script(_read(SEARCH_TAB))
        for gone in ("manual-add", "immediate-search"):
            self.assertNotIn(gone, script, f"SearchTab 不得再有 emit：{gone}")

    def test_search_config_section_kept(self):
        template = _template(_read(SEARCH_TAB))
        self.assertIn('<section aria-label="网盘搜索配置"', template)
        # 3.8.6：SearchTab 改挂 SearchChannelsPage（原型扁平 6 组 + 源 SHEET），
        # 不再走 TabConfigSection 的横向 subtab 条；保存条保留。
        self.assertIn("<SearchChannelsPage", template)
        self.assertIn("<TabSaveBar", template)
        self.assertNotIn("<TabConfigSection", template)
        self.assertIn('@save="emit(\'save\')"', template)


class TestRuntimeCardRemoved(unittest.TestCase):
    """3.7.6：SubscribeTab 顶部的 RuntimeCard 删除。"""

    def test_runtime_card_gone(self):
        source = _read(SUBSCRIBE_TAB)
        template = _template(source)
        self.assertNotIn("<RuntimeCard", template)
        self.assertNotIn("RuntimeCard", _script(source), "RuntimeCard 的 import 应删")
        for gone in ("runtime", "active", "stop-task"):
            self.assertNotIn(gone, _script(source), f"SubscribeTab 不得再有：{gone}")

    def test_subscribe_props_and_emits_only_save(self):
        # runtime / active 两个 props 已删，stop-task emit 已删，只留 save。
        # 3.9.2：工作台订阅页签补 4 页 segbar 后新增 goto-tg-monitor
        #（segbar 里“去频道监控”切工作台渠道管理页）；除此之外不新增 emit。
        props = _props(_read(SUBSCRIBE_TAB))
        self.assertNotIn("runtime", props)
        self.assertNotIn("active", props)
        self.assertEqual(_emits(_read(SUBSCRIBE_TAB)), ["save", "goto-tg-monitor"])

    def test_runtime_card_component_still_exists_for_dashboard(self):
        # 删的是订阅页的挂载，不是组件本身：仪表盘仍用 RuntimeCard。
        self.assertTrue(os.path.exists(RUNTIME_CARD), "RuntimeCard.vue 本身应保留（仪表盘在用）")

    def test_subscribe_config_section_kept(self):
        template = _template(_read(SUBSCRIBE_TAB))
        self.assertIn('<section aria-label="订阅管理配置"', template)
        self.assertIn("<TabConfigSection", template)
        self.assertIn('@save="emit(\'save\')"', template)


class TestBackpressureCardRemoved(unittest.TestCase):
    """3.7.6：DownloadTab 的“上传背压”卡删除。"""

    def test_backpressure_card_gone(self):
        source = _read(DOWNLOAD_TAB)
        template = _template(source)
        for gone in ("上传背压", "backpressure", "待上传", "organize_after_upload"):
            self.assertNotIn(gone, template, f"DownloadTab 不得再有上传背压卡：{gone}")
        self.assertNotIn("backpressure", _script(source), "backpressure prop 应删")

    def test_download_backpressure_prop_gone(self):
        self.assertNotIn("backpressure", _props(_read(DOWNLOAD_TAB)))

    def test_offline_tasks_panel_kept(self):
        # 离线任务是下载页的主功能（有刷新与任务列表），留着。
        template = _template(_read(DOWNLOAD_TAB))
        self.assertIn("<OfflineTasksPanel", template)
        self.assertIn('v-if="offlineSupported"', template)
        self.assertIn("offlineSupported", _props(_read(DOWNLOAD_TAB)))

    def test_offline_unsupported_alert_kept(self):
        # offlineSupported 为 false 时的 v-alert 是条件性提示，不是常驻横幅。
        template = _template(_read(DOWNLOAD_TAB))
        self.assertIn("当前网盘驱动不支持离线任务", template)

    def test_download_config_section_kept(self):
        # 3.9.4：下载转存 6 组已收进 DownloadTransferPage（内层
        # ConfigSection 渲染后 3 组），下载页签不再另挂 TabConfigSection；
        # 配置仍在（同一份下载 section + 保存栏），只是挂载点变了。
        template = _template(_read(DOWNLOAD_TAB))
        self.assertIn('<section aria-label="下载转存"', template)
        self.assertIn("<DownloadTransferPage", template)
        self.assertIn(':section="section"', template)
        self.assertIn("<TabSaveBar", template)
        self.assertNotIn("<TabConfigSection", template)
        self.assertIn('@save="emit(\'save\')"', template)
        self.assertNotIn("下载管理配置", template)


class TestAggregateBannerRemoved(unittest.TestCase):
    """3.7.6：OrganizeTab / StrmTab 的“暂无聚合接口”横幅删除。"""

    def test_no_aggregate_banner_in_organize_or_strm(self):
        for path in (ORGANIZE_TAB, STRM_TAB):
            template = _template(_read(path))
            self.assertNotIn("暂无聚合接口", template, f"{os.path.basename(path)} 不得再有聚合接口横幅")
            self.assertNotIn("聚合接口", template, f"{os.path.basename(path)} 不得再提聚合接口")
            self.assertNotIn("<v-alert", template, f"{os.path.basename(path)} 不得再有 v-alert 横幅")

    def test_organize_config_section_kept(self):
        template = _template(_read(ORGANIZE_TAB))
        self.assertIn('<section aria-label="网盘整理配置"', template)
        self.assertIn("<TabConfigSection", template)
        self.assertIn('@save="emit(\'save\')"', template)

    def test_strm_cleaner_and_config_sections_kept(self):
        # “分享 STRM 失效清理”是有“开始扫描”按钮的正经功能，留着。
        template = _template(_read(STRM_TAB))
        self.assertIn('<section aria-label="分享 STRM 失效清理"', template)
        self.assertIn("<ShareStrmCleaner", template)
        self.assertIn('<section aria-label="STRM生成配置"', template)
        self.assertIn("<TabConfigSection", template)
        self.assertIn('@save="emit(\'save\')"', template)


class TestDriveTabUntouched(unittest.TestCase):
    """3.7.6：DriveTab 不动——插件体检卡是正经功能。"""

    def test_doctor_panel_kept(self):
        # DoctorPanel 有“重新体检”按钮，且是首页底部“智能体检”的落点。
        template = _template(_read(DRIVE_TAB))
        self.assertIn("<DoctorPanel", template)
        self.assertIn(":auto-run", template)

    def test_drive_config_section_kept(self):
        template = _template(_read(DRIVE_TAB))
        self.assertIn('<section aria-label="网盘驱动配置"', template)
        self.assertIn("<TabConfigSection", template)
        self.assertIn('@save="emit(\'save\')"', template)


class TestAllSixConfigSections(unittest.TestCase):
    """3.7.6：六个页签的配置 section 与 TabConfigSection 绑定一律不动。"""

    def test_all_six_tabs_keep_their_config_section(self):
        for path, label in TAB_SECTIONS:
            template = _template(_read(path))
            self.assertIn(
                f'<section aria-label="{label}"', template,
                f"{os.path.basename(path)} 的{label} section 应保留",
            )
            # 3.8.6：搜索页改挂 SearchChannelsPage（原型扁平 6 组 + 源 SHEET），
            # 不再走 TabConfigSection；其余五页仍挂 TabConfigSection。
            # 3.9.4：下载页同理——6 组收进 DownloadTransferPage（内层
            # ConfigSection 渲染后 3 组），不再另挂 TabConfigSection。
            if os.path.basename(path) == "SearchTab.vue":
                self.assertIn("<SearchChannelsPage", template)
                self.assertIn("<TabSaveBar", template)
                self.assertNotIn("<TabConfigSection", template)
            elif os.path.basename(path) == "DownloadTab.vue":
                self.assertIn("<DownloadTransferPage", template)
                self.assertIn(':section="section"', template)
                self.assertIn("<TabSaveBar", template)
                self.assertNotIn("<TabConfigSection", template)
            else:
                self.assertIn("<TabConfigSection", template, f"{os.path.basename(path)} 应仍挂 TabConfigSection")
            self.assertIn('@save="emit(\'save\')"', template, f"{os.path.basename(path)} 的 save 接线应保留")

    def test_no_tab_lost_its_save_emit(self):
        for path, _label in TAB_SECTIONS:
            self.assertIn("save", _emits(_read(path)), f"{os.path.basename(path)} 应仍有 save emit")


if __name__ == "__main__":
    unittest.main()
