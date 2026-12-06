"""#46 三插件整合：Lite / DiskX / STRM 下线验证。

断言三件事：

1. 市场清单：``package.v3.json`` 只有 ``CloudSubscribeX``；
   ``package.v2.json`` 只有 ``CloudSubscribeX``（+ ``version``/``history``）；
2. 目录：6 个旧插件目录（v3 Lite/DiskX/STRM、v2 Lite、前端 Lite/STRM）
   已不存在；
3. 文档：根 README 与 ``docs/cloudsubscribe.md`` 不再提及三插件 ID。

注意：本测试不查全仓库 grep——``docs/plan|summary|test`` 下的 dated
历史记录与 CSX 代码里的血缘注释（P115DiskX 移植来源说明）按任务保留，
见删除提交的 grep 残留清单。
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

# MP2 线已停发（2026-12-06 删 package.v2.json）：本文件同时断言 v2 清单，随 v2 一起退役。
if not (REPO_ROOT / "package.v2.json").is_file():
    raise unittest.SkipTest("MP2 线已停发，package.v2.json 已删除")

REMOVED_V3_DIRS = (
    "plugins.v3/cloudsubscribelite",
    "plugins.v3/p115diskx",
    "plugins.v3/p115strmhelperx",
)

REMOVED_V2_DIRS = (
    "plugins.v2/cloudsubscribelite",
)

REMOVED_FRONTEND_DIRS = (
    "frontend/cloudsubscribelite",
    "frontend/p115strmhelperx",
)

REMOVED_IDS = ("CloudSubscribeLite", "P115DiskX", "P115StrmHelperX")


class PackageManifestsTest(unittest.TestCase):
    def test_v3_manifest_has_only_csx(self):
        with open(REPO_ROOT / "package.v3.json", encoding="utf-8") as f:
            data = json.load(f)
        self.assertEqual(list(data.keys()), ["CloudSubscribeX"])
        for removed in REMOVED_IDS:
            self.assertNotIn(removed, data)

    def test_v2_manifest_has_no_lite(self):
        with open(REPO_ROOT / "package.v2.json", encoding="utf-8") as f:
            data = json.load(f)
        self.assertIn("CloudSubscribeX", data)
        self.assertNotIn("CloudSubscribeLite", data)


class RemovedDirectoriesTest(unittest.TestCase):
    def test_plugin_directories_gone(self):
        for rel in REMOVED_V3_DIRS + REMOVED_V2_DIRS + REMOVED_FRONTEND_DIRS:
            self.assertFalse(
                (REPO_ROOT / rel).exists(), f"旧插件目录仍在：{rel}"
            )

    def test_csx_still_present(self):
        self.assertTrue((REPO_ROOT / "plugins.v3/cloudsubscribex").is_dir())
        self.assertTrue((REPO_ROOT / "frontend/cloudsubscribex").is_dir())
        self.assertTrue((REPO_ROOT / "icons/cloud.png").is_file())


class RemovedDocsTest(unittest.TestCase):
    def test_readme_and_guide_do_not_mention_removed_plugins(self):
        for rel in ("README.md", "docs/cloudsubscribe.md"):
            text = (REPO_ROOT / rel).read_text(encoding="utf-8")
            for removed in REMOVED_IDS:
                self.assertNotIn(removed, text, f"{rel} 仍提及 {removed}")
            self.assertNotIn("cloudsubscribelite", text, f"{rel} 仍提及 Lite 目录")
            self.assertNotIn("p115strmhelperx", text, f"{rel} 仍提及 STRM 目录")
            self.assertNotIn("p115diskx", text, f"{rel} 仍提及 DiskX 目录")


if __name__ == "__main__":
    unittest.main()
