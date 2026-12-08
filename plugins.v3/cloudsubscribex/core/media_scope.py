"""媒体库范围过滤：把指定路径下的媒体库条目排除在插件的入库判断之外。

115 STRM 插件的「分享 STRM」通常单独建一个 Emby 媒体库，路径与插件自己
转存生成的媒体库不同。MoviePilot 的 ``media_exists`` 会直接搜索 Emby 全库，
并不会遵守 ``sync_libraries``，因此只靠平台配置无法排除分享库；这里按路径
前缀在插件侧统一过滤。

P5-2：纯函数部分已搬到 ``domain/media_scope.py``（忽略前缀状态以
domain 为准，本模块不另存副本）；宿主 DB 查询部分（``_scoped_rows`` /
``season_episodes_in_scope`` / ``movie_in_scope``）仍在本模块。
"""

from __future__ import annotations

from typing import Any, List, Optional, Set

from ..domain.media_scope import (
    _row_media_type,
    configure_media_path_ignores,
    filter_media_rows,
    is_ignored_media_path,
    media_path_ignores,
    normalize_media_path,
)

__all__ = [
    "configure_media_path_ignores",
    "filter_media_rows",
    "is_ignored_media_path",
    "media_path_ignores",
    "movie_in_scope",
    "normalize_media_path",
    "season_episodes_in_scope",
]


def _identity_filters(mediainfo: Any) -> Optional[List[Any]]:
    from app.db.models.mediaserver import MediaServerItem

    from .media import TMDB_SOURCE, media_identity, media_server_tmdb_filters

    source, media_id = media_identity(mediainfo)
    if not source or not media_id:
        return None
    if source == TMDB_SOURCE:
        try:
            tmdb_id = int(media_id)
        except (TypeError, ValueError):
            return None
        if tmdb_id <= 0:
            return None
        return media_server_tmdb_filters(MediaServerItem, [tmdb_id])
    if not hasattr(MediaServerItem, "media_source"):
        return None
    from sqlalchemy import func

    return [
        func.lower(MediaServerItem.media_source) == source,
        MediaServerItem.media_id == str(media_id),
    ]


def _scoped_rows(mediainfo: Any) -> Optional[List[Any]]:
    """返回忽略前缀生效时的非忽略条目；未配置过滤时返回 None。"""
    if not media_path_ignores():
        return None
    filters = _identity_filters(mediainfo)
    if filters is None:
        return None
    try:
        from app.db import SessionFactory
        from app.db.models.mediaserver import MediaServerItem

        with SessionFactory() as db:
            rows = db.query(MediaServerItem).filter(*filters).all()
    except Exception:
        # 数据库不可用或模型字段不兼容时交回平台逻辑，避免误判整季缺失。
        return None
    return filter_media_rows(rows)


def season_episodes_in_scope(mediainfo: Any, season: int) -> Optional[Set[int]]:
    """返回忽略前缀生效时目标季实际存在的集号；未启用过滤时返回 None。"""
    rows = _scoped_rows(mediainfo)
    if rows is None:
        return None
    target = int(season)
    episodes: Set[int] = set()
    for row in rows:
        if _row_media_type(row) != "tv":
            continue
        seasoninfo = getattr(row, "seasoninfo", None) or {}
        if not isinstance(seasoninfo, dict):
            continue
        values = seasoninfo.get(target) or seasoninfo.get(str(target)) or []
        for value in values or []:
            try:
                episode = int(value)
            except (TypeError, ValueError):
                continue
            if episode > 0:
                episodes.add(episode)
    return episodes


def movie_in_scope(mediainfo: Any) -> Optional[bool]:
    """返回忽略前缀生效时电影是否存在；未启用过滤时返回 None。"""
    rows = _scoped_rows(mediainfo)
    if rows is None:
        return None
    return any(_row_media_type(row) == "movie" for row in rows)
