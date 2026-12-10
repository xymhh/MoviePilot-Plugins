"""3.9.2 下载转存页改成原型扁平 6 组（真实数据断言）。

21:13 真机：下载转存页是 3 个区（下载与直存 / 链接直达转存 / 下载支持
的网盘）+ 下方“下载管理配置”4 组（转存控制 / 媒体与字幕识别 /
媒体库目录结构 / 本地缓存）。原型下载页是扁平 6 组，本文件断言：
- 6 组名与原型一致、顺序一致：前 3 组取 DownloadTransferPage.vue
  模板标题，后 3 组取真实 createTabSections 的 download 页签分组。
- 后 3 组字段齐全：转存控制 22 键、本地路径与 STRM 10 键、转存目录
  2 键；与 3.9.1 的 29 键相比无一丢失（只重分组，不删键）。
- 原型转存控制 16 行按原型顺序出现（相对顺序与原型一致）；15 行
  label 与原型行名逐字对应（去括号后缀后），首行“转存结果写入 MP
  整理历史”对应真实键 platform_transfer_history_enabled（label
  “写入整理历史”，见 fields/basic.js）。
- 旧 3 组名（媒体与字幕识别 / 媒体库目录结构 / 本地缓存）不再出现
  在任何页签分组里；“下载管理配置”子区外壳已删。
- 转存目录组的 groupHint 即原型横幅原文。
- 跨页签复用 5 键有交代：organize_staging_path /
  organize_staging_cleanup 同时在整理页，local_resource_path /
  nfo_scrape_enabled / image_scrape_enabled 同时在 STRM 页；
  因此页签键总数 242 → 247，去重后仍 242。

保留项（键不变，只记 label 与原型的出入）：
- cross_transfer_download_path 的真实 label 是“跨盘缓存目录”（默认
  /tmp），原型行是“本地下载目录 /downloads”；organize_staging_path
  的真实 label 是“待整理目录”，原型行是“转存目录”。两键在整理页 /
  驱动设置页也用同一 label，改 label 会牵连别页，故只按原型归类，
  不改 label。
- 原型“刮削生成 NFO / 图片”是一行开关，真实是 nfo_scrape_enabled
  与 image_scrape_enabled 两个开关，都留在本地路径与 STRM 组。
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
DOWNLOAD_TAB = os.path.join(TABS_DIR, "DownloadTab.vue")
CONFIG_VUE = os.path.join(SRC, "components", "Config.vue")
# 原型下载页 6 组名（复刻原型 csx-fu-ke-yuan-xing.html download 子页，
# 顺序即原型顺序）。测试不直接读原型 artifact 文件——那文件只在
# 本机工作区有，CI 里不存在；期望值以字面量钉在这里，与 3.9.1
# 的原型回归测试同一做法。
PROTOTYPE_TITLES = ["下载与直存", "链接直达转存", "下载支持的网盘", "转存控制", "本地路径与 STRM", "转存目录"]

# 原型转存控制 16 行行名（同上，顺序即原型顺序）。
PROTOTYPE_CONTROL_LABELS = [
    "转存结果写入 MP 整理历史",
    "离线下载超时",
    "任务内每批处理文件数",
    "订阅并发数",
    "转存风控冷却",
    "分享转存每批数量",
    "转存批次间隔",
    "下载线程数",
    "内置 aria2 下载引擎",
    "aria2 每文件连接数",
    "aria2 同时下载数",
    "aria2 分段下限",
    "aria2 写盘缓存",
    "启动时清理孤儿临时文件",
    "真名缓存保留期",
    "立即清理残留",
]

# 原型转存目录组提示横幅原文（同上，仅作改写依据存档；实现里已按
# 静态说明 40 字/一句话的限浓缩成 34 字，不再逐字照搬）。
PROTOTYPE_STAGING_BANNER = (
    "转存目录里的文件由「网盘整理」按目录对归入媒体库（沿用 MP 媒体库目录配置）；"
    "本地 /downloads/ 的文件走 MP 下载器监控 + 整理链。两条路都不经过 CSX 上传。"
)


# 原型转存控制 16 行对应的真实键（原型顺序）。
PROTOTYPE_CONTROL_KEYS = [
    "platform_transfer_history_enabled",
    "offline_timeout",
    "transfer_task_batch_size",
    "subscription_concurrency",
    "transfer_risk_cooldown",
    "batch_size",
    "batch_interval",
    "cross_transfer_download_threads",
    "cross_transfer_aria2_enabled",
    "cross_transfer_aria2_connections",
    "cross_transfer_aria2_max_concurrent",
    "cross_transfer_aria2_min_split_size",
    "cross_transfer_aria2_disk_cache",
    "cross_transfer_residue_cleanup",
    "cross_transfer_real_name_retention_hours",
    "cross_transfer_cleanup_residue",
]

# 3.9.2 后 3 组的完整键表（真实 tabFields 数据断言，不含 mock）。
# 3.9.7 P1-13：媒体扩展名 2 键移回基础页，不再属于下载页签
#（本地路径与 STRM 组 10→8）。
EXPECTED_CONTROL_KEYS = [
    "platform_transfer_history_enabled",
    "cross_transfer_enabled",
    "offline_timeout",
    "cross_transfer_info",
    "transfer_task_batch_size",
    "subscription_concurrency",
    "transfer_risk_cooldown",
    "batch_size",
    "batch_interval",
    "cross_transfer_direct_stream",
    "cross_transfer_rapid_miss_action",
    "cross_transfer_download_threads",
    "cross_transfer_max_concurrent",
    "cross_transfer_aria2_enabled",
    "gopeed_enabled",
    "gopeed_url",
    "gopeed_token",
    "gopeed_connections",
    "gopeed_max_concurrent_tasks",
    "gopeed_residue_cleanup",
    "gopeed_download_path",
    "cross_transfer_aria2_connections",
    "cross_transfer_aria2_max_concurrent",
    "cross_transfer_aria2_min_split_size",
    "cross_transfer_aria2_disk_cache",
    "cross_transfer_media_types",
    "cross_transfer_residue_cleanup",
    "cross_transfer_real_name_retention_hours",
    "cross_transfer_cleanup_residue",
]
EXPECTED_LOCALPATH_KEYS = [
    "cross_transfer_download_path",
    "local_resource_path",
    "nfo_scrape_enabled",
    "image_scrape_enabled",
    "type_folder_enabled",
    "type_folder_movie",
    "type_folder_tv",
    "type_folder_info",
]
EXPECTED_STAGING_KEYS = ["organize_staging_path", "organize_staging_cleanup"]

# 3.9.1 下载页签旧 4 组的 29 键（改前 node 实测），重分组不得丢键。
OLD_DOWNLOAD_KEYS_391 = EXPECTED_CONTROL_KEYS + [
    "video_extensions",
    "subtitle_extensions",
    "type_folder_enabled",
    "type_folder_movie",
    "type_folder_tv",
    "type_folder_info",
    "cross_transfer_download_path",
]

# 跨页签复用的 5 键及它们所在的另一页签。
DUPLICATED_KEYS = {
    "organize_staging_path": ["download", "organize"],
    "organize_staging_cleanup": ["download", "organize"],
    "local_resource_path": ["download", "strm"],
    "nfo_scrape_enabled": ["download", "strm"],
    "image_scrape_enabled": ["download", "strm"],
}


def _read(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def _template(source):
    return re.sub(r"<!--.*?-->", "", source.split("<script")[0], flags=re.DOTALL)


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


def _tab_data():
    script = (
        "import {createTabSections} from " + repr(TAB_FIELDS_JS) + ";\n"
        "const options = new Proxy({cloud_drive: ''}, { get: (t, k) => (k in t ? t[k] : []) });\n"
        "const tabs = createTabSections(options, {});\n"
        "const dl = tabs.find((s) => s.value === 'download');\n"
        "const homes = {};\n"
        "const allKeys = [];\n"
        "for (const s of tabs) for (const g of s.groups || []) "
        "for (const f of g.fields || []) { allKeys.push(f.key); "
        "(homes[f.key] = homes[f.key] || []).push(s.value); }\n"
        "console.log(JSON.stringify({groups: dl.groups.map((g) => ({title: g.title, "
        "hint: g.hint || null, keys: g.fields.map((f) => f.key), "
        "labels: g.fields.map((f) => f.label || null)})), "
        "allGroupTitles: tabs.flatMap((s) => (s.groups || []).map((g) => g.title)), "
        "tabTotal: allKeys.length, tabUnique: new Set(allKeys).size, homes}));\n"
    )
    return _run_node(script)


def _strip_paren(label):
    return re.sub(r"（[^）]*）$", "", label or "")


class TestDownloadFlatSixGroups(unittest.TestCase):
    """6 组名与原型一致、顺序一致，字段齐全。"""

    def test_six_group_titles_match_prototype_in_order(self):
        prototype_titles = PROTOTYPE_TITLES
        template = _template(_read(TRANSFER_PAGE))
        # 3.9.8：前 3 组是原型 .sgroup + <h3> 标题（AppleSettingsGroup 已删）。
        first_three = re.findall(r"<h3>(下载与直存|链接直达转存|下载支持的网盘)</h3>", template)
        self.assertEqual(first_three, prototype_titles[:3], "前 3 组取 DownloadTransferPage 模板标题")
        data = _tab_data()
        last_three = [g["title"] for g in data["groups"]]
        self.assertEqual(last_three, prototype_titles[3:], "后 3 组取真实 download 页签分组")
        positions = [template.index(title) for title in first_three]
        self.assertEqual(positions, sorted(positions), "前 3 组在模板里顺序应为原型顺序")

    def test_last_three_groups_have_all_keys(self):
        data = _tab_data()
        by_title = {g["title"]: g for g in data["groups"]}
        self.assertEqual(
            by_title["转存控制"]["keys"], EXPECTED_CONTROL_KEYS, "转存控制组键表不一致"
        )
        self.assertEqual(
            by_title["本地路径与 STRM"]["keys"], EXPECTED_LOCALPATH_KEYS, "本地路径与 STRM 组键表不一致"
        )
        self.assertEqual(
            by_title["转存目录"]["keys"], EXPECTED_STAGING_KEYS, "转存目录组键表不一致"
        )

    def test_no_field_lost_from_old_four_groups(self):
        data = _tab_data()
        now = set().union(*[set(g["keys"]) for g in data["groups"]])
        self.assertEqual(sorted(now - set(OLD_DOWNLOAD_KEYS_391)),
                         sorted(["local_resource_path", "nfo_scrape_enabled", "image_scrape_enabled"]
                                + EXPECTED_STAGING_KEYS),
                         "新下载页签只应比旧 29 键多出 STRM 3 键 + 转存目录 2 键")
        # 3.9.7 P1-13：媒体扩展名 2 键移回基础页——旧 29 键里唯二允许
        # 从下载页签“丢失”的就是这两项，其余不得丢。
        self.assertEqual(set(OLD_DOWNLOAD_KEYS_391) - now,
                         {"video_extensions", "subtitle_extensions"},
                         "旧 4 组的键除媒体扩展名 2 键（已移回基础页）外不得丢失")

    def test_old_group_titles_gone_from_all_tabs(self):
        data = _tab_data()
        for gone in ("媒体与字幕识别", "媒体库目录结构", "本地缓存"):
            self.assertNotIn(gone, data["allGroupTitles"], f"旧组名 {gone} 不应再出现在任何页签")


class TestPrototypeControlRows(unittest.TestCase):
    """原型转存控制 16 行按原型顺序出现，label 与原型对应。"""

    def test_prototype_control_rows_in_order_with_labels(self):
        prototype_labels = PROTOTYPE_CONTROL_LABELS
        self.assertEqual(len(prototype_labels), 16)
        data = _tab_data()
        control_group = next(g for g in data["groups"] if g["title"] == "转存控制")
        # 原型 16 键按原型相对顺序出现。
        positions = [control_group["keys"].index(key) for key in PROTOTYPE_CONTROL_KEYS]
        self.assertEqual(positions, sorted(positions), "原型 16 行在组内应按原型顺序出现")
        # 首行是写入整理历史键（label 为“写入整理历史”，原型行名更长）。
        self.assertEqual(control_group["keys"][0], "platform_transfer_history_enabled")
        self.assertEqual(control_group["labels"][0], "写入整理历史")
        # 其余 15 行 label 去括号后缀后与原型行名逐字对应。
        by_key = dict(zip(control_group["keys"], control_group["labels"]))
        real_labels = [_strip_paren(by_key[key]) for key in PROTOTYPE_CONTROL_KEYS[1:]]
        self.assertEqual(real_labels, prototype_labels[1:])

    def test_localpath_rows_follow_prototype_order(self):
        data = _tab_data()
        group = next(g for g in data["groups"] if g["title"] == "本地路径与 STRM")
        head = group["keys"][:4]
        self.assertEqual(
            head,
            ["cross_transfer_download_path", "local_resource_path", "nfo_scrape_enabled", "image_scrape_enabled"],
            "本地路径与 STRM 组前 4 键应为原型顺序：本地下载目录 / 本地媒体根路径 / 刮削 NFO / 图片",
        )

    def test_staging_group_hint_is_prototype_banner(self):
        # 3.9.2：原型横幅原文（见文件头 PROTOTYPE_STAGING_BANNER）70 字、
        # 两句话，超静态说明 40 字/一句话的限；改写成一句 34 字浓缩版，
        # 两条路都保留，不再逐字照搬原文。
        data = _tab_data()
        group = next(g for g in data["groups"] if g["title"] == "转存目录")
        self.assertEqual(
            group["hint"],
            "转存目录由网盘整理按目录对归入媒体库，本地下载走 MP 下载器监控整理链",
        )
        self.assertLessEqual(len(group["hint"]), 40)
        self.assertLessEqual(group["hint"].count("。"), 1)


class TestDownloadShellRemoved(unittest.TestCase):
    """“下载管理配置”子区外壳已删，6 组扁平列出。"""

    def test_no_legacy_subsection_shell(self):
        # 以去注释后的模板为准：注释里提及“下载管理配置”不算。
        # 3.9.4：后 3 组已收进 DownloadTransferPage，不再另挂
        # TabConfigSection（3.9.2 曾断言它在，现在断言它不在）。
        download_template = _template(_read(DOWNLOAD_TAB))
        self.assertNotIn("下载管理配置", download_template, "工作台下载页不得再有“下载管理配置”子区")
        self.assertNotIn("下载管理配置", _template(_read(CONFIG_VUE)), "设置页不得再有“下载管理配置”子区")
        self.assertIn("<DownloadTransferPage", download_template)
        self.assertNotIn("<TabConfigSection", download_template)
        self.assertIn("<TabSaveBar", download_template, "保存栏仍在，由 TabSaveBar 单独挂")
        # 后 3 组在 DownloadTransferPage 内，不再包在带标题的 section 里。
        self.assertNotIn('aria-label="下载管理配置"', download_template)
        self.assertIn('<section aria-label="下载转存"', download_template)

    def test_settings_transfer_page_still_mounts_tab_section(self):
        config = _read(CONFIG_VUE)
        self.assertIn("tabDownloadSection", config)
        self.assertIn('currentSection?.value === \'subscribe-sync\' && configSubView === \'transfer\'', config)


class TestDownloadCountsWithSharedKeys(unittest.TestCase):
    """跨页签复用 5 键：下载页签 32 键（22 + 8 + 2）；全页签总数 247，
    去重后 242。3.9.7 P1-13：媒体扩展名 2 键移回基础页，下载 34→32，
    总数 249→247，去重 244→242（两键只在下载页签出现过）。"""

    def test_counts_and_duplicated_keys(self):
        data = _tab_data()
        download_total = sum(len(g["keys"]) for g in data["groups"])
        self.assertEqual(download_total, 39, "下载页签应为 39 键（25 + 8 + 2 + 4 个 Gopeed 字段）")
        # dev.19：页签总数 250→263，去重 245→258（+13 个 STRM 键）。
        self.assertEqual(data["tabTotal"], 287)
        self.assertEqual(data["tabUnique"], 282)
        for key, homes in DUPLICATED_KEYS.items():
            self.assertEqual(data["homes"][key], homes, f"{key} 应同时在 {homes}")


if __name__ == "__main__":
    unittest.main()
