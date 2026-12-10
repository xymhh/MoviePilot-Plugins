"""
剧集分类与清晰度解析（纯函数，不依赖 MoviePilot，便于单测）。
"""

import re
from typing import Iterable, Optional, Union

# 欧美：北美 + 英国 + 澳新 + 欧洲国家代码
_WESTERN_COUNTRIES = frozenset(
    [
        "US", "GB", "CA", "AU", "NZ",
        "DE", "FR", "IT", "ES", "PT", "NL", "BE", "LU", "CH", "AT",
        "SE", "NO", "DK", "FI", "IS", "IE", "PL", "CZ", "SK", "HU",
        "RO", "BG", "HR", "SI", "GR", "EE", "LV", "LT", "UA", "RU",
    ]
)


def classify_region(
    origin_countries: Optional[Union[Iterable[str], str]],
    original_language: Optional[str] = None,
) -> str:
    """
    按 TMDB 原产国给一部剧定分类，一部剧只进一个类。

    优先级：CN/HK/TW -> 国产；JP/KR -> 日韩；欧美国家 -> 欧美；其余 -> 其他。
    原产国拿不到时用原语种兜底：zh -> 国产，ja/ko -> 日韩，en -> 欧美。

    :param origin_countries: MediaInfo.origin_country（list[str] 或单个代码）
    :param original_language: MediaInfo.original_language
    :return: 欧美 / 国产 / 日韩 / 其他
    """
    countries = set()
    if isinstance(origin_countries, str):
        countries = {origin_countries.strip().upper()} if origin_countries.strip() else set()
    elif origin_countries:
        countries = {str(c).strip().upper() for c in origin_countries if str(c).strip()}

    if countries:
        if countries & {"CN", "HK", "TW"}:
            return "国产"
        if countries & {"JP", "KR"}:
            return "日韩"
        if countries & _WESTERN_COUNTRIES:
            return "欧美"
        return "其他"

    lang = (original_language or "").strip().lower()
    if lang.startswith("zh"):
        return "国产"
    if lang.startswith("ja") or lang.startswith("ko"):
        return "日韩"
    if lang.startswith("en"):
        return "欧美"
    return "其他"


_RESOLUTION_PATTERNS = [
    (re.compile(r"2160p|3840x2160|\b4k\b|uhd", re.IGNORECASE), "4K"),
    (re.compile(r"1080p|1920x1080", re.IGNORECASE), "1080p"),
    (re.compile(r"720p|1280x720", re.IGNORECASE), "720p"),
]


def parse_resolution(filename: str) -> str:
    """
    从文件名里解析清晰度，只做参考，不做决定性依据。

    :param filename: 文件名
    :return: 4K / 1080p / 720p / 未知
    """
    name = filename or ""
    for pattern, label in _RESOLUTION_PATTERNS:
        if pattern.search(name):
            return label
    return "未知"
