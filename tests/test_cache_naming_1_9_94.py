"""本地落盘文件名清洗（v3）：``transfer/service._sanitize_local_name``。

v2 的跨盘中继缓存（``cloud-transfer-<hash>-<源文件名>``、目标名迁移、
residue 正则）已随中继缓存一起删除；v3 只保留“下载到本地时用目标名
落盘”所需的名字清洗。本文件保留清洗契约：非法字符、空白折叠、长度截断、
扩展名保留。
"""

import os
import sys
import unittest

from plugin_env import load_module, register_module

current_dir = os.path.dirname(os.path.abspath(__file__))
project_root = os.path.dirname(current_dir)
plugin_dir = os.path.join(project_root, "plugins.v3", "cloudsubscribex")
if plugin_dir not in sys.path:
    sys.path.insert(0, os.path.dirname(plugin_dir))

for name, path in (
    ("cloudsubscribex", plugin_dir),
    ("cloudsubscribex.transfer_engine", os.path.join(plugin_dir, "transfer_engine")),
    ("cloudsubscribex.downloader", os.path.join(plugin_dir, "downloader")),
):
    package = register_module(name, package=True)
    package.__path__ = [path]

# transfer/service 只依赖标准库与 downloader 的两个纯符号；桩掉避免拉依赖。
downloader = register_module("cloudsubscribex.downloader.base")
downloader.normalize_file_info = lambda value: value or {}
download = register_module("cloudsubscribex.downloader.download")
class _SpeedSampler:
    def update(self, _done):
        return 0.0
download._SpeedSampler = _SpeedSampler

service = load_module(
    "cloudsubscribex.transfer_engine.service",
    "plugins.v3/cloudsubscribex/transfer_engine/service.py",
)
sanitize = service._sanitize_local_name


class SanitizeLocalNameTests(unittest.TestCase):
    def test_keeps_real_name_and_extension(self):
        self.assertEqual(
            sanitize("律界战争 S01E05.mp4"), "律界战争 S01E05.mp4"
        )

    def test_replaces_illegal_chars_and_collapses_whitespace(self):
        self.assertEqual(
            sanitize('a/b\\c:d*e?f"g<h>i|j   k.mkv'),
            "a_b_c_d_e_f_g_h_i_j k.mkv",
        )

    def test_truncates_long_name_keeps_extension(self):
        name = "长" * 300 + ".mkv"
        result = sanitize(name)
        self.assertLessEqual(len(result), 200)
        self.assertTrue(result.endswith(".mkv"))

    def test_long_name_without_extension_is_kept(self):
        """v3 只在有扩展名时截断；无扩展名的长名原样保留（现状契约）。"""
        name = "剧" * 500
        self.assertEqual(sanitize(name), name)

    def test_no_extension_falls_back_to_plain_name(self):
        self.assertEqual(sanitize("没有扩展名"), "没有扩展名")

    def test_empty_and_blank_return_empty(self):
        self.assertEqual(sanitize(""), "")
        self.assertEqual(sanitize("   "), "")
        self.assertEqual(sanitize(None), "")


if __name__ == "__main__":
    unittest.main()
