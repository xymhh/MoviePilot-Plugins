"""搜索渠道公共定义。"""

from .budget import PointBudgetLedger, PointBudgetStatus
# P2 第 0 步：搜索类型已下移到 domain，本包只留重导出。
from ..domain.search import (
    SearchCandidate,
    SearchCapability,
    SearchCapabilityError,
    SearchPolicy,
    SearchProvider,
    SearchQuery,
    SearchRegistry,
    normalize_search_candidate,
)

__all__ = [
    "SearchCandidate",
    "SearchCapability",
    "SearchCapabilityError",
    "SearchPolicy",
    "SearchProvider",
    "SearchQuery",
    "SearchRegistry",
    "normalize_search_candidate",
    "PointBudgetLedger",
    "PointBudgetStatus",
]
