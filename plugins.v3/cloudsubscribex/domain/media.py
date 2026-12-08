"""媒体身份纯逻辑（P2 第 0 步从 core/media.py 拆出）。

只做身份归一与字段读写，不调 chain/oper、不碰数据库；
需要宿主运行时（识别、订阅查询）的适配器仍在 core/media.py。

MoviePilot v2/v3 媒体身份兼容层。

v2 以 ``tmdbid``、``doubanid`` 等独立字段传递媒体身份，v3 则统一使用
``media_source`` 与 ``media_id``。本模块先把两种对象归一为统一身份，再根据
运行时方法签名和 ORM 模型字段选择当前版本实际支持的参数，业务层无需判断版本号。
"""

from __future__ import annotations

import inspect
from typing import Any, Dict, Iterable, List, Optional, Tuple

TMDB_SOURCE = "themoviedb"

_SOURCE_ALIASES = {
    "tmdb": TMDB_SOURCE,
    "themoviedb": TMDB_SOURCE,
    "douban": "douban",
    "bangumi": "bangumi",
    "anilist": "anilist",
    "imdb": "imdb",
    "tvdb": "tvdb",
}
_SOURCE_ID_FIELDS = (
    (TMDB_SOURCE, ("tmdb_id", "tmdbid")),
    ("douban", ("douban_id", "doubanid")),
    ("bangumi", ("bangumi_id", "bangumiid")),
    ("anilist", ("anilist_id", "anilistid")),
    ("imdb", ("imdb_id", "imdbid")),
    ("tvdb", ("tvdb_id", "tvdbid")),
)
_LEGACY_ARGUMENTS = {
    TMDB_SOURCE: "tmdbid",
    "douban": "doubanid",
    "bangumi": "bangumiid",
    "anilist": "anilistid",
}


def _read(value: Any, field: str) -> Any:
    if isinstance(value, dict):
        return value.get(field)
    return getattr(value, field, None)


def _present(value: Any) -> bool:
    return value not in (None, "", 0, "0")


def normalize_media_source(value: Any) -> Optional[str]:
    """返回 v2/v3 均可识别的稳定媒体来源值。"""
    normalized = str(getattr(value, "value", value) or "").strip().casefold()
    return _SOURCE_ALIASES.get(normalized, normalized or None)


def media_identity(value: Any) -> Tuple[Optional[str], Optional[str]]:
    """读取规范媒体身份；缺失时回退到 v2 的独立 ID 字段。"""
    source = normalize_media_source(
        _read(value, "media_source") or _read(value, "source")
    )
    media_id = _read(value, "media_id") or _read(value, "mediaid")
    if source and _present(media_id):
        return source, str(media_id).strip()

    for candidate_source, fields in _SOURCE_ID_FIELDS:
        for field in fields:
            candidate_id = _read(value, field)
            if _present(candidate_id):
                return candidate_source, str(candidate_id).strip()
    return None, None


def apply_media_identity(
        value: Any, media_source: Any, media_id: Any
) -> Any:
    """按照当前 MediaInfo 暴露的字段名写入规范媒体身份。"""
    source = normalize_media_source(media_source)
    normalized_id = str(media_id).strip() if _present(media_id) else None
    if not source or not normalized_id:
        return value
    if hasattr(value, "media_source"):
        setattr(value, "media_source", source)
    elif hasattr(value, "source"):
        setattr(value, "source", source)
    if hasattr(value, "media_id"):
        setattr(value, "media_id", normalized_id)
    elif hasattr(value, "mediaid"):
        setattr(value, "mediaid", normalized_id)
    return value


def legacy_media_ids(value: Any) -> Dict[str, Any]:
    """读取 v2 独立 ID；必要时从 v3 规范身份反向推导。"""
    result: Dict[str, Any] = {}
    for source, fields in _SOURCE_ID_FIELDS:
        for field in fields:
            candidate_id = _read(value, field)
            if _present(candidate_id):
                argument = _LEGACY_ARGUMENTS.get(source)
                if argument:
                    result[argument] = candidate_id
                break

    source, media_id = media_identity(value)
    argument = _LEGACY_ARGUMENTS.get(source or "")
    if argument and argument not in result and _present(media_id):
        result[argument] = media_id
    return result


def media_id_of(value: Any, media_source: Any) -> Optional[str]:
    """从 v2/v3 对象中读取指定来源的媒体 ID。"""
    expected_source = normalize_media_source(media_source)
    source, media_id = media_identity(value)
    if source == expected_source and media_id:
        return media_id
    for candidate_source, fields in _SOURCE_ID_FIELDS:
        if candidate_source != expected_source:
            continue
        for field in fields:
            candidate_id = _read(value, field)
            if _present(candidate_id):
                return str(candidate_id).strip()
    return None


def tmdb_id_of(value: Any) -> Optional[int]:
    """从 v2 模型或 v3 规范身份中读取 TMDB ID。"""
    candidate = media_id_of(value, TMDB_SOURCE)
    if not _present(candidate):
        return None
    try:
        parsed = int(candidate)
    except (TypeError, ValueError):
        return None
    return parsed if parsed > 0 else None


def tmdb_identity_update(model_or_row: Any, tmdb_id: Any) -> Dict[str, Any]:
    """根据当前 Subscribe 模型生成可接受的 TMDB 身份更新字段。"""
    parsed_id = tmdb_id_of({"tmdb_id": tmdb_id})
    if not parsed_id:
        return {}
    payload: Dict[str, Any] = {
        "media_source": TMDB_SOURCE,
        "media_id": str(parsed_id),
    }
    target = model_or_row if isinstance(model_or_row, type) else type(model_or_row)
    if hasattr(target, "tmdbid"):
        payload["tmdbid"] = parsed_id
    return payload


def _parameters(callable_obj: Any) -> Dict[str, inspect.Parameter]:
    try:
        return dict(inspect.signature(callable_obj).parameters)
    except (TypeError, ValueError):
        return {}


def _accepted_kwargs(callable_obj: Any, kwargs: Dict[str, Any]) -> Dict[str, Any]:
    parameters = _parameters(callable_obj)
    if any(item.kind == inspect.Parameter.VAR_KEYWORD for item in parameters.values()):
        return kwargs
    return {key: value for key, value in kwargs.items() if key in parameters}


def call_with_supported_kwargs(callable_obj: Any, kwargs: Dict[str, Any]) -> Any:
    """只保留当前 v2/v3 方法声明的参数后再调用。"""
    return callable_obj(**_accepted_kwargs(callable_obj, kwargs))


def media_server_tmdb_filters(model: Any, tmdb_ids: Iterable[int]) -> List[Any]:
    """按照当前 MediaServerItem 模型生成 TMDB 查询条件。

    纯逻辑（只读模型字段名、不调 chain/oper），P5-9 自 core/media.py
    搬来：library/media_targets.py 与 core/api/media_library.py、
    core/media_scope.py 共用，落 domain 后三处都不再跨包取它。
    """
    normalized = {int(item) for item in tmdb_ids if int(item) > 0}
    if hasattr(model, "media_source") and not hasattr(model, "tmdbid"):
        return [
            model.media_source == TMDB_SOURCE,
            model.media_id.in_({str(item) for item in normalized}),
        ]
    return [model.tmdbid.in_(normalized)]


