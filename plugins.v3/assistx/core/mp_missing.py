"""MP 缺集查询（助手 X v2.0.1）。

优先级：

1. MP 订阅库 ``app.db.subscribe_oper.SubscribeOper``：按
   ``media_id``（配合 ``media_source``）/ ``season`` 找订阅；缺集按以下顺序取：

   * ``no_exists`` / ``not_exists`` / ``missing_episodes`` / ``lack_episodes``
     等**集号列表**字段；
   * MP v3 实际字段 ``lack_episode``（整数缺集数）+ ``total_episode``
     + ``start_episode``（从起始集起连续缺 N 集）；
   * ``note``（已存在集号列表）→ ``[1..total_episode] - note``。
2. 宿主媒体库链 ``MediaChain`` / ``DownloadChain`` 等的
   ``get_no_exists_info`` / ``get_missing_episodes``：按 MP 自己的媒体库口径取缺集。

查不到（无订阅 / 非订阅场景 / 宿主不可用）→ 返回 ``None``，调用方按
「不限制」处理。**永不返回空列表**：空列表表示「该剧不缺集」，会被调用方
当成过滤条件把全部集过滤掉。所有宿主 import 都懒加载并 try 兜底，测试桩
无 app.* 时可用 ``missing_episodes(..., resolver=...)`` 注入假实现。
"""

from __future__ import annotations

import logging
from typing import Any, Callable, List, Optional, Set

logger = logging.getLogger(__name__)

__all__ = [
    "missing_episodes", "normalize_no_exists",
    "subscribe_identity", "episodes_from_subscribe",
]

DEFAULT_MEDIA_SOURCE = "themoviedb"

# 订阅对象上按优先级排列的「集号列表」字段（与整数型 lack_episode 区分）。
_LIST_FIELDS = ("no_exists", "not_exists", "missing_episodes", "lack_episodes")

# MP 订阅对象上媒体 ID 的读取顺序；id 仅在 themoviedb 来源下兜底。
_ID_FIELDS = ("media_id", "tmdb_id", "tmdbid")


def _as_int(value: Any, default: int = 0) -> int:
    try:
        return int(value or default)
    except (TypeError, ValueError):
        return default


def _nonempty(episodes: Optional[List[int]]) -> Optional[List[int]]:
    """语义护栏：空列表等价于「没有缺集」，统一转成 None（不限制）。"""
    return episodes or None


def normalize_no_exists(no_exists: Any, season: Any) -> Optional[List[int]]:
    """把 MP ``no_exists`` 结构转成目标季的缺集升序列表。

    MP 的 ``no_exists`` 形如 ``{来源: {季号: {"episodes": [..]}}}``；
    也兼容扁平的 ``{季号: [集号...]}`` 和直接的集号列表。无法识别的结构
    返回 ``None``（调用方按不限制处理），空集也返回 ``None``。
    """
    if no_exists is None or isinstance(no_exists, (str, bytes)):
        return None
    target = _as_int(season, 1)
    result: Set[int] = set()
    seen_season = False
    whole_season = False

    if isinstance(no_exists, dict):
        for key, value in no_exists.items():
            # 扁平结构：{季号: [集号...]}
            if _as_int(key, -1) == target and isinstance(value, (list, tuple, set)):
                seen_season = True
                result.update(_as_int(item, -1) for item in value)
                continue
            if not isinstance(value, dict):
                continue
            # 标准结构：{来源: {季号: {"episodes": [...]}}}
            season_map = value
            if _as_int(key, -1) == target and any(
                isinstance(item, dict) for item in value.values()
            ):
                season_map = value
            for season_key, info in season_map.items():
                if _as_int(season_key, -1) != target:
                    continue
                seen_season = True
                if isinstance(info, dict):
                    absent = info.get("episodes")
                    if absent is None:
                        absent = info.get("episode") or info.get("missing")
                else:
                    absent = info
                if isinstance(absent, (list, tuple, set)):
                    if not absent:
                        whole_season = True
                    result.update(_as_int(item, -1) for item in absent)
                elif absent is not None:
                    result.add(_as_int(absent, -1))
    elif isinstance(no_exists, (list, tuple, set)):
        # 直接的集号列表（无季号语义）：按目标季缺集处理
        seen_season = True
        result.update(_as_int(item, -1) for item in no_exists)

    if not seen_season or whole_season:
        # 没找到目标季 / 整季缺失但没有具体集号：按「不限制」处理更安全。
        return None
    return _nonempty(sorted(ep for ep in result if ep > 0))


def subscribe_identity(sub: Any) -> tuple[str, int]:
    """读订阅的 (media_source, media_id)；读不到返回 (默认来源, 0)。

    MP v3 实测字段是 ``media_source`` + ``media_id``；旧版本可能是
    ``tmdb_id`` / ``tmdbid``。``id`` 只在来源为 themoviedb 时兜底
    （其它来源的 ``id`` 是订阅记录主键，不是媒体 ID）。
    """
    source = str(getattr(sub, "media_source", None) or DEFAULT_MEDIA_SOURCE)
    if source == "tmdb":
        source = DEFAULT_MEDIA_SOURCE
    source = source.strip().lower() or DEFAULT_MEDIA_SOURCE

    for name in _ID_FIELDS:
        raw = getattr(sub, name, None)
        if raw is not None and _as_int(raw, 0) > 0:
            return source, _as_int(raw, 0)
    if source == DEFAULT_MEDIA_SOURCE:
        raw = getattr(sub, "id", None)
        if raw is not None and _as_int(raw, 0) > 0:
            return source, _as_int(raw, 0)
    return source, 0


def _matching_subscribe(
    subs: Any, tmdb_id: int, season: Any, media_source: Optional[str] = None
) -> Optional[Any]:
    """按媒体身份 + 季找订阅；identity 未知（media_id=0）的订阅跳过。"""
    target_source = str(media_source or DEFAULT_MEDIA_SOURCE).strip().lower() or DEFAULT_MEDIA_SOURCE
    if target_source == "tmdb":
        target_source = DEFAULT_MEDIA_SOURCE
    for sub in subs or []:
        if sub is None:
            continue
        source, media_id = subscribe_identity(sub)
        if source != target_source or media_id != tmdb_id:
            continue
        sub_season = getattr(sub, "season", None)
        if sub_season is not None and _as_int(sub_season, 0) not in (0, _as_int(season, 1)):
            continue
        return sub
    return None


def episodes_from_subscribe(sub: Any, season: Any) -> Optional[List[int]]:
    """按任务书优先级从订阅对象取目标季缺集；无法确定返回 None。"""
    target = _as_int(season, 1)

    # 1. 集号列表字段优先（no_exists / not_exists / missing_episodes / ...）
    for name in _LIST_FIELDS:
        raw = getattr(sub, name, None)
        if raw is None:
            continue
        result = normalize_no_exists(raw, target)
        if result is not None:
            return result
        if isinstance(raw, (list, tuple, set)):
            episodes = sorted({
                ep for ep in (_as_int(item, -1) for item in raw) if ep > 0
            })
            if episodes:
                return episodes

    # 2. MP v3 实测：lack_episode 是「缺集数」，配合 total/start 展开为集号。
    lack_raw = getattr(sub, "lack_episode", None)
    if lack_raw is not None and not isinstance(lack_raw, (list, tuple, set, dict)):
        lack = _as_int(lack_raw, -1)
        total = _as_int(getattr(sub, "total_episode", None), 0)
        start = _as_int(getattr(sub, "start_episode", None), 1) or 1
        if lack > 0 and total > 0:
            seen = set(range(max(1, start), min(total, start + lack - 1) + 1))
            result = _nonempty(sorted(seen))
            if result is not None:
                return result

    # 3. note 是「已存在集号」列表 → 全集减去已存在
    note = getattr(sub, "note", None)
    total = _as_int(getattr(sub, "total_episode", None), 0)
    if isinstance(note, (list, tuple, set)) and total > 0:
        present = {_as_int(item, -1) for item in note}
        result = _nonempty([ep for ep in range(1, total + 1) if ep not in present])
        if result is not None:
            return result

    # 4. 都没有 → 不限制
    return None


def _from_subscribe_oper(tmdb_id: int, season: Any) -> Optional[List[int]]:
    """从 MP 订阅库读缺集；未装宿主 / 无订阅时返回 None。"""
    try:
        from app.db.subscribe_oper import SubscribeOper  # type: ignore
    except Exception as error:  # noqa: BLE001 - 测试桩 / 老宿主无订阅库
        logger.debug(f"读取 MP 订阅库不可用：{error}")
        return None
    try:
        rows = SubscribeOper().list() or []
    except Exception as error:  # noqa: BLE001 - 订阅库读失败按不限制处理
        logger.debug(f"读取 MP 订阅列表失败：{error}")
        return None
    sub = _matching_subscribe(rows, tmdb_id, season)
    if sub is None:
        return None
    return episodes_from_subscribe(sub, season)


def _from_media_chain(tmdb_id: int, media_type: str, season: Any) -> Optional[List[int]]:
    """兜底：用 MP 媒体链 get_no_exists_info 取缺集。"""
    try:
        from app.chain.download import DownloadChain  # type: ignore
    except Exception:  # noqa: BLE001 - 老宿主可能没有 DownloadChain
        DownloadChain = None  # type: ignore[assignment]
    chain = None
    if DownloadChain is not None:
        try:
            chain = DownloadChain()
        except Exception:  # noqa: BLE001
            chain = None
    if chain is None:
        for module_name, class_name in (
            ("app.chain.media", "MediaChain"),
            ("app.chain.tmdb", "TmdbChain"),
            ("app.chain.subscribe", "SubscribeChain"),
        ):
            try:
                module = __import__(module_name, fromlist=[class_name])
                chain = getattr(module, class_name)()
                break
            except Exception:  # noqa: BLE001 - 某个链不可用换下一个
                continue
    if chain is None:
        return None
    # 宿主实际方法名是 get_no_exists_info；get_missing_episodes 仅作老版本兼容。
    fetcher = getattr(chain, "get_no_exists_info", None) or getattr(
        chain, "get_missing_episodes", None
    )
    if not callable(fetcher):
        return None
    try:
        # MP 签名：get_no_exists_info(meta, mediainfo) -> (exists, no_exists)
        from app.core.metainfo import MetaInfo  # type: ignore

        meta = MetaInfo("")
        meta.begin_season = _as_int(season, 1)
        mediainfo = {
            "tmdb_id": tmdb_id, "media_id": str(tmdb_id),
            "type": media_type, "season": _as_int(season, 1),
        }
        result = fetcher(meta=meta, mediainfo=mediainfo)
    except Exception as error:  # noqa: BLE001 - MP 链参数差异按查不到处理
        logger.debug(f"MP 媒体链缺集查询失败：{error}")
        return None
    if isinstance(result, tuple) and len(result) >= 2:
        if result[0]:
            # exists=True：该季已齐全 → 无缺集可对齐，按「不限制」处理。
            return None
        return normalize_no_exists(result[1], season)
    return normalize_no_exists(result, season)


def missing_episodes(
    tmdb_id: Any,
    media_type: str = "tv",
    season: Any = 1,
    resolver: Optional[Callable[[int, str, Any], Any]] = None,
) -> Optional[List[int]]:
    """返回 MP 订阅里目标季的缺集列表；查不到返回 None（不限制）。

    ``resolver`` 是测试可注入的假实现，签名为
    ``(tmdb_id, media_type, season) -> list[int] | None``。
    """
    key = _as_int(tmdb_id, 0)
    if key <= 0:
        return None
    mtype = str(media_type or "tv").strip().lower()
    target_season = _as_int(season, 1)

    if resolver is not None:
        try:
            raw = resolver(key, mtype, target_season)
        except Exception as error:  # noqa: BLE001
            logger.debug(f"缺集查询注入实现失败：{error}")
            return None
        if raw is None:
            return None
        if isinstance(raw, dict):
            return normalize_no_exists(raw, target_season)
        if isinstance(raw, (list, tuple, set)):
            return _nonempty(sorted({
                ep for ep in (_as_int(item, -1) for item in raw) if ep > 0
            }))

    episodes = _from_subscribe_oper(key, target_season)
    if episodes is None:
        episodes = _from_media_chain(key, mtype, target_season)
    return episodes
