"""媒体库范围过滤（纯函数部分）。

P5-2：从 ``core/media_scope.py`` 拆出——路径归一、忽略前缀配置与
行过滤只依赖标准库，住进 domain；宿主 DB 查询部分（``_scoped_rows`` /
``season_episodes_in_scope`` / ``movie_in_scope``）仍在
``core/media_scope.py``，其状态（忽略前缀）以本模块为准，不另存副本。
"""

from __future__ import annotations

from typing import Any, Iterable, List

_IGNORE_PREFIXES: tuple[str, ...] = ()


def normalize_media_path(path: Any) -> str:
    """统一媒体服务器路径：反斜杠转正斜杠、合并重复分隔符、去尾斜杠。"""
    value = str(path or "").strip().replace("\\", "/")
    while "//" in value:
        value = value.replace("//", "/")
    if len(value) > 1:
        value = value.rstrip("/")
    return value


def configure_media_path_ignores(value: Any) -> None:
    """从配置文本（每行一个路径）初始化忽略前缀。"""
    global _IGNORE_PREFIXES
    if isinstance(value, (list, tuple, set)):
        raw_lines = list(value)
    else:
        raw_lines = str(value or "").splitlines()
    prefixes = []
    seen = set()
    for raw_line in raw_lines:
        line = str(raw_line or "").strip()
        if not line or line.startswith("#"):
            continue
        prefix = normalize_media_path(line).casefold()
        if not prefix or prefix == "/" or prefix in seen:
            continue
        seen.add(prefix)
        prefixes.append(prefix)
    _IGNORE_PREFIXES = tuple(sorted(prefixes, key=len, reverse=True))


def media_path_ignores() -> tuple[str, ...]:
    """返回当前生效的忽略前缀（测试与诊断用）。"""
    return _IGNORE_PREFIXES


def is_ignored_media_path(path: Any) -> bool:
    """判断路径是否落在忽略前缀下；仅匹配整段路径前缀。"""
    if not _IGNORE_PREFIXES:
        return False
    normalized = normalize_media_path(path).casefold()
    if not normalized:
        return False
    return any(
        normalized == prefix or normalized.startswith(f"{prefix}/")
        for prefix in _IGNORE_PREFIXES
    )


def filter_media_rows(rows: Iterable[Any]) -> List[Any]:
    """过滤掉路径命中忽略前缀的媒体服务器条目。"""
    return [
        row for row in rows
        if not is_ignored_media_path(getattr(row, "path", ""))
    ]


def _row_media_type(row: Any) -> str:
    text = str(getattr(row, "item_type", "") or "").strip().casefold()
    if text in {"movie", "film", "电影"}:
        return "movie"
    if text in {"tv", "series", "show", "television", "电视剧", "剧集"}:
        return "tv"
    return ""


__all__ = [
    "configure_media_path_ignores",
    "filter_media_rows",
    "is_ignored_media_path",
    "media_path_ignores",
    "normalize_media_path",
]
