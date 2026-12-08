"""兼容转接：实现已搬到 domain/tg_match.py，本模块只留重导出。

老 import 路径照常用；新代码请直接从 domain.tg_match import。
"""

from ..domain.tg_match import (
    MAX_SCOPE_EPISODES,
    dedupe_duplicate_subscriptions,
    match_item,
    normalize_title,
    parse_message_episode_scope,
    parse_message_title,
    score_subscription,
)

__all__ = [
    "MAX_SCOPE_EPISODES",
    "dedupe_duplicate_subscriptions",
    "match_item",
    "normalize_title",
    "parse_message_episode_scope",
    "parse_message_title",
    "score_subscription",
]
