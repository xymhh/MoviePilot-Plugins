"""兼容转接：实现已搬到 domain/episode_parse.py，本模块只留重导出 +
宿主默认注入。

P5-2：domain 版的 ``parse_season_episode`` 不再默认拉取宿主 MetaInfo
与 ``utils.share_recognize`` 的单文件兜底（domain 只允许标准库），
调用方须显式传 ``meta_factory`` / ``episode_fallback``；本壳保留旧
默认行为，供老调用方过渡。新代码请直接从 domain.episode_parse import。
"""

from ..domain.episode_parse import (
    CN_EPISODE_PATTERN,
    EPISODE_TAG_PATTERN,
    VIDEO_SUFFIXES,
    parse_episodes_from_names,
    parse_season_episode as _parse_season_episode,
)

__all__ = [
    "CN_EPISODE_PATTERN",
    "EPISODE_TAG_PATTERN",
    "VIDEO_SUFFIXES",
    "parse_episodes_from_names",
    "parse_season_episode",
]


def parse_season_episode(
    stem,
    custom_words=None,
    season=None,
    meta_factory=None,
    episode_fallback=None,
):
    """用 MetaInfo 解析文件名主干，返回 ``(season, episodes)``。

    未显式传 ``meta_factory`` / ``episode_fallback`` 时沿用旧默认：
    懒加载宿主 MetaInfo（无宿主时跳过）、懒加载
    ``utils.share_recognize.episode_from_name`` 单文件兜底。
    """
    if meta_factory is None:
        try:
            from app.core.metainfo import MetaInfo

            meta_factory = lambda value, words: MetaInfo(  # noqa: E731
                value, custom_words=words
            )
        except Exception:
            meta_factory = None
    if episode_fallback is None:
        try:
            from ..utils.share_recognize import episode_from_name

            episode_fallback = episode_from_name
        except Exception:
            episode_fallback = None
    return _parse_season_episode(
        stem,
        custom_words,
        season=season,
        meta_factory=meta_factory,
        episode_fallback=episode_fallback,
    )
