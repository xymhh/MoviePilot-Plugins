"""
剧集查询分类 / 清晰度解析测试（纯函数，不依赖宿主）。
"""

import sys
from pathlib import Path
from unittest import TestCase

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from drama_inspector.classifier import classify_region, parse_resolution


class TestClassifyRegion(TestCase):
    def test_cn_is_domestic(self):
        self.assertEqual(classify_region(["CN"]), "国产")

    def test_hk_tw_are_domestic(self):
        self.assertEqual(classify_region(["HK"]), "国产")
        self.assertEqual(classify_region(["TW"]), "国产")
        self.assertEqual(classify_region(["CN", "US"]), "国产")

    def test_jp_kr_are_jp_kr(self):
        self.assertEqual(classify_region(["JP"]), "日韩")
        self.assertEqual(classify_region(["KR"]), "日韩")
        self.assertEqual(classify_region(["US", "JP"]), "日韩")

    def test_us_gb_are_western(self):
        self.assertEqual(classify_region(["US"]), "欧美")
        self.assertEqual(classify_region(["GB"]), "欧美")

    def test_other_country_is_other(self):
        self.assertEqual(classify_region(["TH"]), "其他")
        self.assertEqual(classify_region(["IN"]), "其他")

    def test_language_fallback(self):
        self.assertEqual(classify_region(None, "zh-CN"), "国产")
        self.assertEqual(classify_region([], "ja"), "日韩")
        self.assertEqual(classify_region(None, "ko"), "日韩")
        self.assertEqual(classify_region(None, "en"), "欧美")
        self.assertEqual(classify_region(None, None), "其他")
        self.assertEqual(classify_region(None, "th"), "其他")

    def test_single_string_country(self):
        self.assertEqual(classify_region("CN"), "国产")


class TestParseResolution(TestCase):
    def test_4k(self):
        self.assertEqual(parse_resolution("宝珠 S01E01 2160p.mkv"), "4K")
        self.assertEqual(parse_resolution("宝珠 S01E01 4K.mkv"), "4K")

    def test_1080p(self):
        self.assertEqual(parse_resolution("宝珠 S01E01 1080p.mkv"), "1080p")

    def test_720p(self):
        self.assertEqual(parse_resolution("宝珠 S01E01 720p.mkv"), "720p")

    def test_unknown(self):
        self.assertEqual(parse_resolution("宝珠 S01E01.mkv"), "未知")
