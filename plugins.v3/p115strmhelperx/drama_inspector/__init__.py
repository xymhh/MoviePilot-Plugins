"""
剧集查询（Drama Inspector）——只查不删。

独立新模块，挂在 P115StrmHelperX 下。扫描只读，不改任何文件，不提供任何删除接口。
"""

from .classifier import classify_region, parse_resolution
from .analyzer import compute_season, group_duplicates

__all__ = ["classify_region", "parse_resolution", "compute_season", "group_duplicates"]
