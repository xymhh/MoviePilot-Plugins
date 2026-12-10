"""3.9.4 下载转存页 6 组真正扁平一列（真实源码/真实数据断言）。

3.9.3 真机（22:38）：下载转存页仍是上 3 区 + 下方“下载管理配置”
3 组，不是原型扁平 6 组。根因：3.9.2 只删了 DownloadTab 与
Config.vue 的子区外壳，漏了工作台订阅同步页（SubscribeTab transfer
子页）里带标题的 `<section aria-label="下载管理配置">`；且后 3 组仍
由挂载方另行渲染，两半拼接。本文件断言 3.9.4 的结构性修复：
- 6 组全在 DownloadTransferPage.vue 一个根 flex 容器里：前 3 组手写，
  后 3 组由内层 ConfigSection 按 section 下发分组渲染（同
  SearchChannelsPage 的内嵌 ConfigSection + $attrs 透传做法）。
- 三个挂载方（工作台 DownloadTab / SubscribeTab transfer 子页、设置页
  Config.vue）只挂 DownloadTransferPage，不再另行渲染后 3 组；三处
  模板里都没有“下载管理配置”子区标题/分隔。
- 内层 ConfigSection 的“3 组 + 全部展开/全部收起”工具条关掉
  （hide-fold-toolbar），不让它把后 3 组标成独立小块。
- 组名、顺序、键一律不动（3.9.2 的标题/键表断言仍在
  test_csx_download_flat_3_9_2.py 里跑，不在这里重复）。
- 保存链不断：工作台两面仍挂 TabSaveBar；设置页仍走底部 Dock 保存。
"""

import json
import os
import re
import subprocess
import tempfile
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(REPO_ROOT, "frontend", "cloudsubscribex", "src")
CONFIG_DIR = os.path.join(SRC, "components", "config")
TABS_DIR = os.path.join(SRC, "components", "tabs")
TAB_FIELDS_JS = os.path.join(SRC, "config", "tabFields.js")
TRANSFER_PAGE = os.path.join(CONFIG_DIR, "DownloadTransferPage.vue")
CONFIG_SECTION = os.path.join(CONFIG_DIR, "ConfigSection.vue")
DOWNLOAD_TAB = os.path.join(TABS_DIR, "DownloadTab.vue")
SUBSCRIBE_TAB = os.path.join(TABS_DIR, "SubscribeTab.vue")
CONFIG_VUE = os.path.join(SRC, "components", "Config.vue")

# 原型下载页后 3 组名（与 3.9.2 同一口径）。
LAST_THREE_TITLES = ["转存控制", "本地路径与 STRM", "转存目录"]


def _read(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def _template(source):
    return re.sub(r"<!--.*?-->", "", source.split("<script")[0], flags=re.DOTALL)


def _script(source):
    return source.split("<script", 1)[1].split("</script>", 1)[0] if "<script" in source else ""


def _run_node(script):
    """跑一段 node 脚本，返回其最后一行 stdout 解析后的 JSON。"""
    with tempfile.NamedTemporaryFile("w", suffix=".mjs", delete=False, encoding="utf-8") as tmp:
        tmp.write(script)
        tmp_path = tmp.name
    try:
        result = subprocess.run(
            ["node", tmp_path],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
    finally:
        os.unlink(tmp_path)
    if result.returncode != 0:
        raise AssertionError(f"node 脚本失败：{result.stderr}")
    return json.loads(result.stdout.strip().splitlines()[-1])


def _download_groups():
    script = (
        "import {createTabSections} from " + repr(TAB_FIELDS_JS) + ";\n"
        "const options = new Proxy({cloud_drive: ''}, { get: (t, k) => (k in t ? t[k] : []) });\n"
        "const tabs = createTabSections(options, {});\n"
        "const dl = tabs.find((s) => s.value === 'download');\n"
        "console.log(JSON.stringify(dl.groups.map((g) => ({title: g.title, "
        "keys: g.fields.map((f) => f.key)}))));\n"
    )
    return _run_node(script)


def _transfer_page_tag(template):
    """取出模板里 <DownloadTransferPage ... /> 的整段标签。"""
    match = re.search(r"<DownloadTransferPage\b.*?(?:/>|</DownloadTransferPage>)", template, flags=re.DOTALL)
    assert match, "模板里应挂载 DownloadTransferPage"
    return match.group(0)


class TestNoDownloadManageSubsection(unittest.TestCase):
    """三处模板里都没有“下载管理配置”子区标题/分隔。"""

    def test_no_subsection_title_in_any_mount(self):
        # 3.9.2 只查了 DownloadTab 与 Config.vue，漏了 SubscribeTab——
        # 3.9.3 真机判未过的那处标题就在这里。三处都要查，以去注释后
        # 的模板为准（注释里提及不算）。
        for path in (DOWNLOAD_TAB, SUBSCRIBE_TAB, CONFIG_VUE):
            template = _template(_read(path))
            self.assertNotIn("下载管理配置", template, f"{os.path.basename(path)} 不得再有“下载管理配置”子区")
            self.assertNotIn('aria-label="下载管理配置"', template)

    def test_no_separate_second_half_rendering(self):
        # 工作台下载页不再另挂 TabConfigSection。
        self.assertNotIn("<TabConfigSection", _template(_read(DOWNLOAD_TAB)))
        # 订阅同步 transfer 子页不再另挂 TabConfigSection（原来那处在
        # transfer 块里；manage/rank 块仍用它，整文件查会误伤，只查
        # transfer 块）。
        subscribe = _template(_read(SUBSCRIBE_TAB))
        transfer_block = subscribe.split("subView === 'transfer'", 1)[1]
        self.assertNotIn("<TabConfigSection", transfer_block)
        self.assertNotIn("下载管理配置", transfer_block)
        # 设置页 tabDownloadSection 只在 DownloadTransferPage 挂载处出现
        # 一次（computed 定义在 <script> 里，不计入模板）。
        config_template = _template(_read(CONFIG_VUE))
        self.assertEqual(
            config_template.count("tabDownloadSection"), 1,
            "设置页模板里 tabDownloadSection 应只出现在 DownloadTransferPage 挂载处",
        )
        self.assertIn(':section="tabDownloadSection"', config_template)


class TestTransferPageUnifiesSixGroups(unittest.TestCase):
    """6 组全在 DownloadTransferPage 一个根容器里。"""

    def test_inner_config_section_declared(self):
        source = _read(TRANSFER_PAGE)
        template = _template(source)
        script = _script(source)
        self.assertIn("import ConfigSection from \"./ConfigSection.vue\"", script)
        self.assertIn("defineOptions({ inheritAttrs: false })", script)
        self.assertRegex(script, r"section: \{ type: Object, default: null \}")
        self.assertIn("function reEmit(event)", script)
        # 内层 ConfigSection：按 section 渲染 + $attrs 透传；3.9.12：
        # group-fold-toolbar 已删，hide-fold-toolbar 绑定随之删除，改关
        # 子页顶部信息卡（hide-info-card）；scan / notify 因已声明须显式转发。
        inner = re.search(
            r"<ConfigSection\b.*?(?:/>|</ConfigSection>)", template, flags=re.DOTALL
        )
        self.assertIsNotNone(inner, "DownloadTransferPage 应内嵌 ConfigSection")
        tag = inner.group(0)
        self.assertIn(':section="section"', tag)
        self.assertIn('v-bind="$attrs"', tag)
        self.assertIn(':hide-info-card="true"', tag)
        self.assertNotIn(":hide-fold-toolbar", tag)
        self.assertIn('@scan="reEmit(\'scan\')"', tag)
        self.assertIn('@notify="reEmit(\'notify\')"', tag)

    def test_inner_section_after_third_group_in_template_order(self):
        # 渲染顺序即原型顺序：3 个手写组在前，内层 ConfigSection（后 3 组）
        # 在后；凭证 SHEET 是弹层，不占列表位置。
        # 3.9.8：手写组是原型 .sgroup + <h3> 标题（AppleSettingsGroup 已删）。
        template = _template(_read(TRANSFER_PAGE))
        third = template.index("<h3>下载支持的网盘</h3>")
        inner = template.index("<ConfigSection")
        self.assertLess(third, inner, "内层 ConfigSection 应在第 3 组之后")
        first_three = re.findall(r"<h3>(下载与直存|链接直达转存|下载支持的网盘)</h3>", template)
        self.assertEqual(
            first_three, ["下载与直存", "链接直达转存", "下载支持的网盘"], "前 3 组标题与顺序不变"
        )
        groups = _download_groups()
        self.assertEqual(
            [g["title"] for g in groups], LAST_THREE_TITLES, "后 3 组仍取真实 download 页签分组"
        )
        self.assertEqual(
            [len(g["keys"]) for g in groups], [29, 8, 2], "后 3 组键数（25 + 8 + 2；转存控制 22→25：+gopeed_enabled、gopeed_url、gopeed_token）"
        )

    def test_all_mounts_pass_section(self):
        download_tag = _transfer_page_tag(_template(_read(DOWNLOAD_TAB)))
        self.assertIn(':section="section"', download_tag, "工作台下载页应传 section")
        subscribe_tag = _transfer_page_tag(_template(_read(SUBSCRIBE_TAB)))
        self.assertIn(':section="downloadSection"', subscribe_tag, "订阅同步页应传 downloadSection")
        config_tag = _transfer_page_tag(_template(_read(CONFIG_VUE)))
        self.assertIn(':section="tabDownloadSection"', config_tag, "设置页应传 tabDownloadSection")

    def test_config_section_bindings_forwarded(self):
        # 目录选择等字段靠这些事件/属性：挂载方须把原来给独立
        # TabConfigSection / ConfigSection 的那套原样传给
        # DownloadTransferPage（经 $attrs 透传给内层 ConfigSection）。
        for path, browse in (
            (DOWNLOAD_TAB, '@browse-directory="tabHandlers.browseDirectory"'),
            (SUBSCRIBE_TAB, '@browse-directory="tabHandlers.browseDirectory"'),
            (CONFIG_VUE, '@browse-directory="openDirectoryPicker"'),
        ):
            tag = _transfer_page_tag(_template(_read(path)))
            self.assertIn(browse, tag, f"{os.path.basename(path)} 应转发 browse-directory")
        download_tag = _transfer_page_tag(_template(_read(DOWNLOAD_TAB)))
        self.assertIn(':refreshing-accounts="tabHandlers.refreshingAccounts"', download_tag)
        self.assertIn('@test-proxy="tabHandlers.testProxy"', download_tag)
        config_tag = _transfer_page_tag(_template(_read(CONFIG_VUE)))
        self.assertIn(':refreshing-accounts="refreshingAccounts"', config_tag)
        self.assertIn('@test-proxy="testSearchProxy"', config_tag)


class TestSavePathPreserved(unittest.TestCase):
    """保存链不断：工作台两面仍挂 TabSaveBar。"""

    def test_workbench_save_bars_present(self):
        for path in (DOWNLOAD_TAB, SUBSCRIBE_TAB):
            template = _template(_read(path))
            self.assertIn("<TabSaveBar", template, f"{os.path.basename(path)} 应保留 TabSaveBar")
            self.assertIn(':dirty="dirty"', template)
            self.assertIn('@save="emit(\'save\')"', template)


class TestFoldToolbarRemoved3_9_12(unittest.TestCase):
    """3.9.12：group-fold-toolbar 已删（原型之外，115STRM 没有它）——
    hideFoldToolbar prop 与工具条模板一并删除；逐组折叠（toggleGroup）
    不受影响。"""

    def test_hide_fold_toolbar_prop_removed(self):
        script = _script(_read(CONFIG_SECTION))
        self.assertNotRegex(
            script, r"hideFoldToolbar: \{ type: Boolean, default: false \}"
        )
        template = _template(_read(CONFIG_SECTION))
        # 模板注释里仍有“group-fold-toolbar 已删”的说明文字，故用元素
        # class 与原 v-if 断言，不用整词断言。
        self.assertNotIn('class="group-fold-toolbar"', template)
        self.assertNotIn("visibleGroups.length > 1 &&!hideFoldToolbar", template)
        self.assertNotIn("function expandAllGroups()", script)
        self.assertNotIn("function collapseAllGroups()", script)

    def test_per_group_collapse_kept(self):
        script = _script(_read(CONFIG_SECTION))
        self.assertIn("function toggleGroup(group)", script)
        self.assertIn("function isGroupExpanded(group)", script)


if __name__ == "__main__":
    unittest.main()
