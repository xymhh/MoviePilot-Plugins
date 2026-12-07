"""MoviePilot v2/v3 媒体身份兼容层（应用层适配器）。

纯逻辑（身份归一、字段读写）已在 P2 第 0 步搬到 domain/media.py，
本模块只留需要宿主运行时的方法：coerce_media_source 与调
chain/oper 的识别、订阅、历史查询适配器。

v2 以 ``tmdbid``、``doubanid`` 等独立字段传递媒体身份，v3 则统一使用
``media_source`` 与 ``media_id``。本模块先把两种对象归一为统一身份，再根据
运行时方法签名和 ORM 模型字段选择当前版本实际支持的参数，业务层无需判断版本号。
"""

from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional
from app.log import logger


from ..domain.media import (
    TMDB_SOURCE,
    _SOURCE_ID_FIELDS,
    _LEGACY_ARGUMENTS,
    _read,
    _present,
    normalize_media_source,
    media_identity,
    # 以下 4 个是旧调用方从 core.media 转发的符号（本文件内不用，
    # 删掉会断 core/api/search.py、core/subscribe/service.py 等的 import）；
    # 写成冗余别名是刻意重导出，ruff 不计 F401。
    apply_media_identity as apply_media_identity,
    call_with_supported_kwargs as call_with_supported_kwargs,
    media_id_of as media_id_of,
    tmdb_identity_update as tmdb_identity_update,
    legacy_media_ids,
    tmdb_id_of,
    _parameters,
    _accepted_kwargs,
)

def coerce_media_source(value: Any) -> Any:
    """尝试将媒体来源转为当前宿主支持的 MediaSource 枚举，失败时回退为规范化字符串。"""
    if value is None:
        return None
    try:
        from app.schemas.types import MediaSource
        if isinstance(value, MediaSource):
            return value
        normalized = normalize_media_source(value)
        if normalized:
            try:
                return MediaSource(normalized)
            except (ValueError, KeyError, TypeError):
                attr_name = normalized.upper()
                if hasattr(MediaSource, attr_name):
                    return getattr(MediaSource, attr_name)
    except Exception:
        logger.debug("coerce_media_source 分支忽略异常", exc_info=True)
    return normalize_media_source(value)


def recognize_media(
        chain: Any,
        *,
        meta: Any = None,
        mtype: Any = None,
        media_source: Any = None,
        media_id: Any = None,
        tmdb_id: Any = None,
        douban_id: Any = None,
        bangumi_id: Any = None,
        anilist_id: Any = None,
        episode_group: Any = None,
        cache: bool = True,
        share_meta: Any = None,
        **legacy_kwargs: Any,
) -> Any:
    """按运行时签名使用 v2 或 v3 原生身份契约调用媒体识别。"""
    media_source = media_source or legacy_kwargs.get("source")
    media_id = media_id or legacy_kwargs.get("mediaid")
    tmdb_id = tmdb_id or legacy_kwargs.get("tmdbid")
    douban_id = douban_id or legacy_kwargs.get("doubanid")
    bangumi_id = bangumi_id or legacy_kwargs.get("bangumiid")
    anilist_id = anilist_id or legacy_kwargs.get("anilistid")
    method = chain.recognize_media
    parameters = _parameters(method)
    kwargs: Dict[str, Any] = {
        "meta": meta,
        "mtype": mtype,
        "episode_group": episode_group,
        "cache": cache,
        "share_meta": share_meta,
    }
    explicit_ids = {
        "tmdbid": tmdb_id,
        "doubanid": douban_id,
        "bangumiid": bangumi_id,
        "anilistid": anilist_id,
    }

    if "media_source" in parameters:
        source = normalize_media_source(media_source)
        normalized_id = str(media_id).strip() if _present(media_id) else None
        if not source or not normalized_id:
            for legacy_name, value in explicit_ids.items():
                if not _present(value):
                    continue
                source = next(
                    key for key, argument in _LEGACY_ARGUMENTS.items()
                    if argument == legacy_name
                )
                normalized_id = str(value).strip()
                break
        if source and normalized_id:
            kwargs.update({"media_source": source, "media_id": normalized_id})
    else:
        source = normalize_media_source(media_source)
        normalized_id = str(media_id).strip() if _present(media_id) else None
        legacy_name = _LEGACY_ARGUMENTS.get(source or "")
        if legacy_name and normalized_id and not _present(explicit_ids.get(legacy_name)):
            explicit_ids[legacy_name] = normalized_id
        elif source and normalized_id:
            kwargs.update({"source": source, "mediaid": normalized_id})
        kwargs.update({key: value for key, value in explicit_ids.items() if _present(value)})

    return method(**_accepted_kwargs(method, kwargs))


def search_medias(
        chain: Any,
        meta: Any = None,
        *,
        source: Any = None,
        media_source: Any = None,
        **kwargs: Any,
) -> Any:
    """按运行时签名使用 v2 (source) 或 v3 (media_source) 契约调用媒体搜索。"""
    method = getattr(chain, "search_medias", None)
    if not callable(method):
        return []

    raw_source = media_source if media_source is not None else source
    parameters = _parameters(method)
    call_kwargs: Dict[str, Any] = {"meta": meta, **kwargs}

    if "media_source" in parameters:
        target_source = coerce_media_source(raw_source) if raw_source is not None else None
        call_kwargs["media_source"] = target_source
    elif "source" in parameters:
        target_source = normalize_media_source(raw_source) if raw_source is not None else None
        call_kwargs["source"] = target_source
    else:
        call_kwargs["media_source"] = coerce_media_source(raw_source) if raw_source is not None else None
        call_kwargs["source"] = normalize_media_source(raw_source) if raw_source is not None else None

    return method(**_accepted_kwargs(method, call_kwargs))


def list_subscribes_by_tmdb_id(
        oper: Any, tmdb_id: Any, season: Optional[int] = None
) -> List[Any]:
    """使用 v2 或 v3 当前可用的媒体身份接口查询订阅。"""
    parsed_id = tmdb_id_of({"tmdb_id": tmdb_id})
    if not parsed_id:
        return []
    legacy_method = getattr(oper, "list_by_tmdbid", None)
    if callable(legacy_method):
        return list(legacy_method(parsed_id, season) or [])

    identity_method = getattr(oper, "list_by_media_identity", None)
    if not callable(identity_method):
        return []
    rows = list(identity_method(TMDB_SOURCE, str(parsed_id)) or [])
    if season is None:
        return rows
    return [
        item for item in rows
        if int(getattr(item, "season", 0) or 0) == int(season)
    ]


def get_subscribe_by_media(
        oper: Any,
        *,
        media_type: str,
        media: Any,
        season: Optional[int] = None,
) -> Any:
    """按照当前版本的 ``get_by`` 契约查询单个订阅。"""
    method = oper.get_by
    source, media_id = media_identity(media)
    kwargs: Dict[str, Any] = {"type": media_type, "season": season}
    if "media_source" in _parameters(method) and source and media_id:
        kwargs.update({"media_source": source, "media_id": media_id})
    else:
        kwargs.update(legacy_media_ids(media))
        if source and media_id:
            kwargs.update({"media_source": source, "media_id": media_id})
    return method(**_accepted_kwargs(method, kwargs))


def download_history_identity_payload(media: Any, model: Any) -> Dict[str, Any]:
    """按照当前 DownloadHistory ORM 模型生成媒体身份字段。"""
    source, media_id = media_identity(media)
    payload: Dict[str, Any] = {}
    if hasattr(model, "media_source") and source and media_id:
        payload.update({"media_source": source, "media_id": media_id})
    for field, value in legacy_media_ids(media).items():
        if hasattr(model, field):
            payload[field] = value
    for source_name, fields in _SOURCE_ID_FIELDS:
        if source_name in _LEGACY_ARGUMENTS:
            continue
        for field in fields:
            value = _read(media, field)
            if hasattr(model, field.replace("_", "")) and _present(value):
                payload[field.replace("_", "")] = value
                break
    return payload


def get_download_history_last_by(
        oper: Any, *, mtype: str, title: Optional[str], year: Optional[str],
        tmdb_id: Any, season: Any = None, episode: Any = None,
) -> List[Any]:
    method = oper.get_last_by
    kwargs: Dict[str, Any] = {
        "mtype": mtype,
        "title": title,
        "year": year,
        "season": season,
        "episode": episode,
    }
    if "media_source" in _parameters(method) and _present(tmdb_id):
        kwargs.update({"media_source": TMDB_SOURCE, "media_id": str(tmdb_id)})
    elif _present(tmdb_id):
        kwargs["tmdbid"] = tmdb_id
    return list(method(**_accepted_kwargs(method, kwargs)) or [])


def get_transfer_history_by(
        oper: Any, *, tmdb_id: Any = None, media_source: Any = None,
        media_id: Any = None, **kwargs: Any,
) -> List[Any]:
    method = oper.get_by
    parameters = _parameters(method)
    source = normalize_media_source(media_source)
    normalized_id = str(media_id).strip() if _present(media_id) else None
    if (not source or not normalized_id) and _present(tmdb_id):
        source, normalized_id = TMDB_SOURCE, str(tmdb_id)
    if "media_source" in parameters and source and normalized_id:
        kwargs.update({"media_source": source, "media_id": normalized_id})
    elif _present(tmdb_id):
        kwargs["tmdbid"] = tmdb_id
    return list(method(**_accepted_kwargs(method, kwargs)) or [])


def media_server_tmdb_filters(model: Any, tmdb_ids: Iterable[int]) -> List[Any]:
    """按照当前 MediaServerItem 模型生成 TMDB 查询条件。"""
    normalized = {int(item) for item in tmdb_ids if int(item) > 0}
    if hasattr(model, "media_source") and not hasattr(model, "tmdbid"):
        return [
            model.media_source == TMDB_SOURCE,
            model.media_id.in_({str(item) for item in normalized}),
        ]
    return [model.tmdbid.in_(normalized)]
