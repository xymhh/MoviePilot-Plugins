"""助手 X 的 MoviePilot 下载器模块函数。

MP 把合成种子交给模块 ``download``；本模块从种子 comment 回读 sid，
找到快照后调用插件的 Gopeed 服务创建任务。任务列表/启停/删除映射到
Gopeed 现有任务，使 MP 原生下载页能看到并管理这些任务。

本模块只做桥接：不实现订阅、判重、整理或 STRM。
"""

from __future__ import annotations

import hashlib
import json
import logging
import threading
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple

try:
    from app.log import logger
except ImportError:
    logger = logging.getLogger(__name__)

from .bencode import parse_sid
from .downloader_view import DOWNLOADER_NAME
from .mp_missing import normalize_no_exists
from .mp_search import registry_of

__all__ = [
    "DOWNLOADER_NAME", "download", "list_torrents", "delete_task",
    "pause_task", "resume_task", "task_hash", "download_task_hash",
    "collect_pack_snapshots",
]

# ---------------------------------------------------------------------------
# v2.0.4：并发拆包互斥 + “刚下过”短 TTL 缓存
#
# 真机证据：MP 批量下载一部剧的多个种子时会并发调用本模块 ``download``。
# 每次 download 都完整跑一遍 Gopeed resolve（单次 18-43 秒）；并发下后到的
# resolve 全部超时 → ``list_share_files`` 返回 [] → covered 空 → “无需下载”
# → 下载失败。这里用进程级非阻塞锁把拆包串行化，拿不到锁的种子改走单分享
# 整包直下；拆包成功后把 (tmdb_id, season) / share_url 集合记入短 TTL 缓存，
# 避免同一批种子在锁释放后又各自重拆一遍。
# ---------------------------------------------------------------------------

#: 进程级拆包互斥锁（非阻塞语义：拿不到就回落整包直下）。
_PACK_LOCK = threading.Lock()

#: 拆包成功后的“刚下过”缓存：key -> (expire_ts, task_hash)。
_JUST_DOWNLOADED: Dict[Any, Tuple[float, str]] = {}
_JUST_DOWNLOADED_LOCK = threading.Lock()
#: “刚下过”缓存 TTL（秒）。10 分钟，覆盖 MP 缺集更新延迟导致的重复调用。
_JUST_DOWNLOADED_TTL = 600.0


def _cache_key(tmdb_id: Any, season: Any, share_urls: Sequence[Any]) -> Any:
    """生成“刚下过”缓存键：优先 ``(tmdb_id, season)``，否则用 share_url 集合。"""
    tmdb = _norm_tmdb(tmdb_id)
    if tmdb:
        return ("tmdb", tmdb, _context_int(season) or season or 1)
    urls = frozenset(str(u or "").strip() for u in share_urls if str(u or "").strip())
    return ("shares", urls)


def _cache_get(key: Any) -> Optional[str]:
    """读取“刚下过”缓存；过期或未命中返回 None。"""
    now = time.time()
    with _JUST_DOWNLOADED_LOCK:
        item = _JUST_DOWNLOADED.get(key)
        if not item:
            return None
        expire_ts, task_hash_value = item
        if expire_ts <= now:
            _JUST_DOWNLOADED.pop(key, None)
            return None
        return task_hash_value


def _cache_put(key: Any, task_hash_value: Optional[str]) -> None:
    """写入“刚下过”缓存（顺手清理过期项，避免无界增长）。"""
    if not task_hash_value:
        return
    now = time.time()
    with _JUST_DOWNLOADED_LOCK:
        expired = [k for k, (exp, _) in _JUST_DOWNLOADED.items() if exp <= now]
        for stale in expired:
            _JUST_DOWNLOADED.pop(stale, None)
        _JUST_DOWNLOADED[key] = (now + _JUST_DOWNLOADED_TTL, task_hash_value)


def _cache_clear() -> None:
    """清空“刚下过”缓存（测试辅助）。"""
    with _JUST_DOWNLOADED_LOCK:
        _JUST_DOWNLOADED.clear()

# 下载管理页的状态归一（与 MP 核心 _normalize_query_status 同口径）。
_QUERY_STATUS_ALIASES = {
    "all": "all", "全部": "all", "0": "all",
    "downloading": "downloading", "下载中": "downloading",
    "completed": "completed", "complete": "completed", "完成": "completed",
    "已完成": "completed", "seeding": "completed",
    "failed": "failed", "失败": "failed", "error": "failed",
    "paused": "paused", "pause": "paused", "暂停": "paused",
    "已暂停": "paused", "stopped": "paused",
}


def normalize_query_status(status: Any) -> str:
    """把下载页传来的状态归一成 all/downloading/completed/failed/paused。"""
    value = getattr(status, "value", status)
    return _QUERY_STATUS_ALIASES.get(str(value or "").strip().lower(), "all")


def task_hash(task_id: str) -> str:
    """给任务 id 生成稳定的 40 位十六进制 hash（MP 下载页按 hash 操作）。"""
    return hashlib.sha1(f"assistx:{task_id}".encode("utf-8")).hexdigest()


def download_task_hash(share_url: str, file_ids: Optional[List[Any]] = None) -> str:
    """用 share_url + file_ids 生成稳定的 task_hash（同一分享/选集不重复建卡）。

    file_ids 先按字符串排序再序列化，保证 UI 勾选顺序不同也映射到同一张卡。
    """
    normalized = sorted(str(item) for item in (file_ids or []))
    payload = f"{share_url}|{json.dumps(normalized, ensure_ascii=False)}"
    return hashlib.sha1(payload.encode("utf-8")).hexdigest()


def _service(plugin: Any, *args: Any, **kwargs: Any) -> Optional[Any]:
    """解析插件实例与其 Gopeed 服务（兼容模块函数各式的调用签名）。"""
    candidate = plugin if plugin is not None else (args[0] if args else None)
    if candidate is None or not hasattr(candidate, "api"):
        candidate = kwargs.get("plugin")
    if candidate is None:
        return None
    api = getattr(candidate, "api", None)
    service = getattr(api, "gopeed_service", None) or getattr(
        candidate, "_gopeed_service", None
    )
    return service


def _state(task: Dict[str, Any]) -> str:
    status = str(task.get("status") or "").strip().lower()
    if status in ("completed", "success", "done", "finished", "seeding"):
        return "completed"
    if status in ("paused", "stopped", "pause"):
        return "paused"
    if status in ("failed", "error", "canceled", "cancelled", "aborted"):
        return "failed"
    if status in ("queued", "running", "downloading", "pending", "downloading", "active"):
        return "downloading"
    return "downloading" if task.get("progress") else "paused"


def _config_of(plugin: Any) -> Dict[str, Any]:
    """读取插件运行时配置（兼容测试桩）。"""
    config = getattr(plugin, "_config", None)
    if isinstance(config, dict) and config:
        return config
    api = getattr(plugin, "api", None)
    api_config = getattr(api, "config", None) if api is not None else None
    if isinstance(api_config, dict):
        return api_config
    getter = getattr(plugin, "get_config", None)
    if callable(getter):
        try:
            value = getter()
        except Exception:  # noqa: BLE001
            value = None
        if isinstance(value, dict):
            return value
    return {}


def _norm_tmdb(value: Any) -> Optional[str]:
    text = str(value or "").strip()
    if not text or text == "0":
        return None
    return text


def _context_int(value: Any) -> Optional[int]:
    """MP 上下文里的季/媒介 ID：仅接受能安全转成正整数的标量。"""
    if isinstance(value, bool) or value is None or isinstance(value, (dict, list, tuple, set)):
        return None
    try:
        text = str(value).strip()
        if not text:
            return None
        number = int(float(text))
        return number if number > 0 else None
    except (TypeError, ValueError, OverflowError):
        return None


def _context_media_id(value: Any) -> Optional[int]:
    """从 mediainfo / media_id 提取当前剧集的 tmdb/media id。"""
    if isinstance(value, dict):
        for key in ("tmdb_id", "media_id", "tmdbid", "id"):
            found = _context_int(value.get(key))
            if found:
                return found
        return None
    if isinstance(value, (list, tuple, set)):
        for item in value:
            found = _context_media_id(item)
            if found:
                return found
        return None
    return _context_int(value)


def _context_season(value: Any) -> Optional[int]:
    """从 download kwargs 或 mediainfo 里提取目标季号。"""
    if isinstance(value, dict):
        if value.get("type") not in (None, "", "tv", "TV", "电视剧", "剧集"):
            return None
        for key in ("season", "begin_season", "season_number"):
            found = _context_int(value.get(key))
            if found:
                return found
        return None
    if isinstance(value, (list, tuple, set)):
        for item in value:
            found = _context_season(item)
            if found:
                return found
        return None
    return _context_int(value)


def _download_context(kwargs: Dict[str, Any]) -> Tuple[Optional[int], Optional[int]]:
    """解析 MP download kwargs 里的 (tmdb_id, season)，用于补老快照与读 no_exists。"""
    media = (
        kwargs.get("mediainfo")
        or kwargs.get("media_info")
        or kwargs.get("mediaInfo")
    )
    media_id = _context_media_id(media)
    if not media_id:
        media_id = _context_media_id(kwargs.get("media_id") or kwargs.get("tmdb_id") or kwargs.get("tmdbid"))
    season = _context_season(kwargs.get("season"))
    if not season:
        season = _context_season(media)
    return media_id, season


def _backfill_snapshot(snapshot: Any, media_id: Optional[int], season: Optional[int]) -> None:
    """把 MP 传入的上下文补进老快照缺失的 tmdb_id/season/media_type。"""
    if media_id is None and season is None:
        return
    media_id = _context_media_id(media_id)
    season = _context_season(season)
    if not _norm_tmdb(getattr(snapshot, "tmdb_id", None)) and media_id:
        snapshot.tmdb_id = media_id
    if getattr(snapshot, "season", None) is None and season:
        snapshot.season = season
    if not str(getattr(snapshot, "media_type", "") or "").strip():
        snapshot.media_type = "tv"


def _field_episodes(value: Any) -> Optional[List[int]]:
    """兼容对象/字典形态的 NotExistMediaInfo，读取 episodes 集号列表。"""
    if value is None:
        return None
    if isinstance(value, dict):
        raw = value.get("episodes")
    else:
        raw = getattr(value, "episodes", None)
    if isinstance(raw, (str, bytes)) or not isinstance(raw, (list, tuple, set)):
        return None
    result: List[int] = []
    for item in raw:
        try:
            episode = int(item)
        except (TypeError, ValueError):
            continue
        if episode > 0:
            result.append(episode)
    return sorted(set(result)) or None


def _missing_episodes_from_context(
    kwargs: Dict[str, Any], tmdb_id: Any, season: Any
) -> Optional[List[int]]:
    """从 MP download kwargs 里取缺集（no_exists 优先于其它同义字段）。"""
    target_season = _context_int(season)
    for key in ("no_exists", "missing_episodes", "lack_episodes", "not_exists"):
        if key not in kwargs:
            continue
        value = kwargs.get(key)
        episodes = _field_episodes(value)
        if episodes:
            return episodes
        found = normalize_no_exists(value, target_season or 1)
        if found:
            return found
        if isinstance(value, dict):
            for item in value.values():
                found = _field_episodes(item)
                if found:
                    return found
                if isinstance(item, dict):
                    for season_map in item.values():
                        found = _field_episodes(season_map)
                        if found:
                            return found
    return None


def collect_pack_snapshots(
    plugin: Any, snapshot: Any, media_id: Any = None, season: Any = None,
) -> List[Any]:
    """收集与当前快照同剧（tmdb_id）的其它分享快照，合并成下载列表。

    老快照没有 ``tmdb_id`` 时用 MP download kwargs 的 mediainfo/media_id 补；
    仍拿不到就只返回当前快照（保持老行为）。同剧其它快照按登记顺序追加，
    去重按 share_url。最多取 ``pack_max_shares`` 个（配置默认 8）。
    """
    missing_id = _context_media_id(media_id)
    missing_season = _context_season(season)
    tmdb_id = _norm_tmdb(getattr(snapshot, "tmdb_id", None))
    if not tmdb_id:
        tmdb_id = _norm_tmdb(missing_id)
    if not tmdb_id:
        _backfill_snapshot(snapshot, missing_id, missing_season)
        return [snapshot]
    if not getattr(snapshot, "tmdb_id", None) and missing_id:
        snapshot.tmdb_id = missing_id
    if getattr(snapshot, "season", None) is None and missing_season:
        snapshot.season = missing_season
    if not str(getattr(snapshot, "media_type", "") or "").strip():
        snapshot.media_type = "tv"
    try:
        max_shares = int(_config_of(plugin).get("pack_max_shares", 8) or 8)
    except (TypeError, ValueError):
        max_shares = 8
    max_shares = max(1, min(max_shares, 64))
    snapshots: List[Any] = [snapshot]
    seen = {str(getattr(snapshot, "share_url", "") or "").strip()}
    for other in _all_snapshots(None, plugin=plugin):
        if len(snapshots) >= max_shares:
            break
        url = str(getattr(other, "share_url", "") or "").strip()
        if not url or url in seen:
            continue
        # 老快照无 tmdb_id 但同批搜索时仍纳入本次下载；其它快照有身份时必须一致。
        other_tmdb = _norm_tmdb(getattr(other, "tmdb_id", None))
        if other_tmdb and other_tmdb != tmdb_id:
            continue
        other_season = getattr(other, "season", None)
        target_season = getattr(snapshot, "season", None) or missing_season
        if (other_season is not None and target_season is not None
                and str(other_season) != str(target_season)):
            continue
        seen.add(url)
        if not getattr(other, "tmdb_id", None) and missing_id:
            other.tmdb_id = missing_id
        if getattr(other, "season", None) is None and missing_season:
            other.season = missing_season
        if not str(getattr(other, "media_type", "") or "").strip():
            other.media_type = "tv"
        snapshots.append(other)
    return snapshots


def _brief(values: Any, limit: int = 24) -> str:
    """日志里把集号列表压成一行，超长只显示数量和前若干个。"""
    items = list(values or [])
    text = ",".join(str(item) for item in items[:limit])
    if len(items) > limit:
        text += f",+{len(items) - limit}"
    return f"[{text}]"


def _log_pack_plan(plan: Dict[str, Any], missing_source: str) -> None:
    """一行 INFO 摘要：covered/missing/source/final/skipped/need/shares。"""
    missing = plan.get("missing")
    missing_text = f"[{missing}]" if missing is None else _brief(missing)
    logger.info(
        "助手X 拆包计划：covered=%s missing=%s missing_source=%s final=%s skipped=%s "
        "need=%s shares=%d",
        _brief(plan.get("covered")), missing_text, missing_source,
        _brief([row.get("episode") for row in (plan.get("selected") or [])]),
        _brief(plan.get("skipped_present")),
        bool(plan.get("need_download")), len(plan.get("groups") or {}),
    )


def _log_empty_covered(plan: Dict[str, Any], snapshots: Sequence[Any], season: Any,
                       files_by_share: Optional[Dict[str, Any]] = None) -> None:
    """covered 为空时输出原因摘要（每分享文件数/解析集数/未识别数/目标季）。

    v2.1.4：``files_by_share`` 存的是完整文件项（含直链），日志只取长度，
    绝不把 req.url / 令牌写进日志。
    """
    details = []
    for item in snapshots:
        url = str(getattr(item, "share_url", "") or "")
        raw = (files_by_share or {}).get(url)
        if isinstance(raw, (list, tuple, set)):
            count = len(raw)
        elif raw is not None:
            count = raw
        else:
            count = len(getattr(item, "file_ids", None) or [])
        details.append(f"{getattr(item, 'sid', '?')}:files={count}")
    logger.info(
        "助手X 拆包 covered 为空：target_season=%s shares=%d parsed_episodes=%s "
        "unrecognized=%d details=%s",
        season, len(snapshots),
        _brief([row.get("episode") for row in (plan.get("selected") or [])]),
        len(plan.get("unrecognized") or []),
        ",".join(details) or "<none>",
    )


def download(plugin: Any, content: Any = None, download_dir: Any = None,
             *args: Any, **kwargs: Any) -> Optional[str]:
    """从合成种子解析 sid 并交给 Gopeed 创建下载任务，返回 task_hash。

    只接管带 ``assistx_sid=`` 标记的种子；其他种子返回 None，交给 MP 的
    下一个 provider。失败时返回 None，异常不外抛。
    """
    service = _service(plugin, *args, **kwargs)
    if service is None:
        return None
    sid = parse_sid(content if isinstance(content, (bytes, bytearray)) else b"")
    if not sid:
        return None
    snapshot = registry_of(plugin).get(sid)
    if snapshot is None:
        logger.warning(f"搜索快照已过期（sid={sid}），请重新搜索")
        return None
    config = _config_of(plugin)
    pack_enabled = config.get("pack_enabled", True)
    if isinstance(pack_enabled, str):
        pack_enabled = pack_enabled.strip().lower() in ("1", "true", "yes", "on")
    # 拆包链路需要带 client 的真实 Gopeed 服务；测试桩/老服务只提供 download，
    # 或 pack_enabled=False 时保持老行为（单分享整包）。
    if pack_enabled and getattr(service, "client", None) is not None:
        from .pack_select import download_pack

        # 先解析上下文与同剧快照（缓存键与整包回落都要用），不触发 resolve。
        context_tmdb, context_season = _download_context(kwargs)
        # v2.0.3：MP 在 download kwargs 里已经传了 no_exists，老快照必须能读这些字段。
        _backfill_snapshot(snapshot, context_tmdb, context_season)
        tmdb_id = _norm_tmdb(getattr(snapshot, "tmdb_id", None))
        season = getattr(snapshot, "season", None) or context_season
        snapshots = collect_pack_snapshots(
            plugin, snapshot, media_id=context_tmdb, season=context_season,
        )
        share_urls = [item.share_url for item in snapshots]
        cache_key = _cache_key(tmdb_id, season, share_urls)
        # v2.0.4：命中“刚下过”缓存 → 任务已由并发的那次建好，直接返回成功。
        cached_hash = _cache_get(cache_key)
        if cached_hash:
            logger.info("助手X 刚下过，命中缓存，跳过拆包：%s", snapshot.title)
            return cached_hash

        # v2.0.4：非阻塞拆包锁。拿不到锁说明另一个 download 正在拆包，
        # 本种子直接走老整包链路，避免并发 resolve 互踩超时。
        if not _PACK_LOCK.acquire(blocking=False):
            logger.info("助手X 拆包进行中，走整包直下：%s", snapshot.title)
        else:
            try:
                logger.info(
                    "助手X 拆包开始：shares=%d title=%s", len(snapshots), snapshot.title,
                )
                context_missing = _missing_episodes_from_context(
                    kwargs, getattr(snapshot, "tmdb_id", None),
                    getattr(snapshot, "season", None) or context_season,
                )
                result = download_pack(
                    share_urls,
                    tmdb_id=tmdb_id,
                    season=season,
                    plugin=plugin,
                    name=snapshot.title,
                    title=snapshot.title,
                    media_type=str(getattr(snapshot, "media_type", "tv") or "tv"),
                    missing_list=context_missing,
                )
                plan = result.get("plan") or {}
                source = result.get("missing_source") or plan.get("missing_source") or "none"
                _log_pack_plan(plan, source)
                if not plan.get("covered"):
                    _log_empty_covered(
                        plan, snapshots, getattr(snapshot, "season", None) or context_season,
                        plan.get("files_by_share"),
                    )
                ids = result.get("created") or []
                if ids:
                    task_hash_value = download_task_hash(
                        "|".join(share_urls),
                        [getattr(item, "file_ids", None) for item in snapshots],
                    )
                    # 记录“刚下过”，同剧后续种子直接命中缓存不再重拆。
                    _cache_put(cache_key, task_hash_value)
                    return task_hash_value
                if not result.get("need_download"):
                    logger.info(
                        "MP 下载：拆包无需下载 covered=%s missing=%s skipped=%s source=%s",
                        _brief(plan.get("covered")), _brief(plan.get("missing")),
                        _brief(plan.get("skipped_present")), source,
                    )
                    return None
            except Exception as error:  # noqa: BLE001 - 拆包失败回落到老整包链路
                logger.warning(f"拆包下载失败，回落整包：{type(error).__name__}: {error}")
            finally:
                _PACK_LOCK.release()
    try:
        result = service.download(
            share_url=snapshot.share_url,
            file_ids=snapshot.file_ids or None,
            name=snapshot.title,
            media={
                "tmdb_id": getattr(snapshot, "tmdb_id", None),
                "season": getattr(snapshot, "season", None),
                "media_type": str(getattr(snapshot, "media_type", "tv") or "tv"),
                "title": snapshot.title,
            },
        )
    except Exception as error:  # noqa: BLE001 - 下载失败不抛给 MP
        logger.warning(f"助手 X 创建下载任务失败：{type(error).__name__}: {error}")
        return None
    ids = result.get("task_ids") or [] if isinstance(result, dict) else []
    if not ids:
        return None
    # 稳定 hash：同一分享 + 选集始终映射到同一张下载页卡片；
    # Gopeed 内部 task_id 仍用于实际的暂停/继续/删除操作。
    return download_task_hash(snapshot.share_url, snapshot.file_ids)


def list_torrents(plugin: Any = None, status: Any = None, hashs: Any = None,
                  downloader: Any = None, *args: Any, **kwargs: Any) -> List[Dict[str, Any]]:
    """Gopeed 任务列表 → MP 下载器任务格式（只返回 Gopeed 的任务）。"""
    service = _service(plugin, *args, **kwargs)
    if service is None:
        return []
    try:
        tasks = service.list_tasks()
    except Exception as error:  # noqa: BLE001 - Gopeed 离线时返回空列表
        logger.debug(f"读取 Gopeed 任务失败：{type(error).__name__}: {error}")
        return []
    wanted = None
    if hashs:
        wanted = {str(item) for item in (hashs if isinstance(hashs, (list, tuple, set)) else [hashs])}
    # 非本插件下载器标签下不展示，避免与其它下载器的任务重复。
    if downloader and str(getattr(downloader, "value", downloader)) not in (DOWNLOADER_NAME, ""):
        return []
    query = normalize_query_status(status)
    result: List[Dict[str, Any]] = []
    for task in tasks or []:
        if not isinstance(task, dict):
            continue
        task_id = str(task.get("id") or "")
        if not task_id:
            continue
        item_hash = task_hash(task_id)
        if wanted is not None and item_hash not in wanted and task_id not in wanted:
            continue
        state = _state(task)
        if query not in ("all",) and query != state:
            continue
        try:
            percent = float(task.get("percent") or 0)
        except (TypeError, ValueError):
            percent = 0.0
        try:
            size = int(task.get("size") or 0)
        except (TypeError, ValueError):
            size = 0
        # 兼容原始 Gopeed 任务：progress.downloaded / meta.res.size。
        meta = task.get("meta") if isinstance(task.get("meta"), dict) else {}
        resource = meta.get("res") if isinstance(meta.get("res"), dict) else {}
        if not size:
            try:
                size = int(resource.get("size") or 0)
            except (TypeError, ValueError):
                size = 0
        if not percent and size > 0 and isinstance(task.get("progress"), dict):
            progress = task["progress"]
            try:
                percent = round(
                    max(0, int(progress.get("downloaded") or 0)) * 100 / size, 1
                )
            except (TypeError, ValueError):
                percent = 0.0
        # date：优先任务自带的完成/创建时间，缺失时用当前时间兜底，
        # 保证 MP 下载页按时间排序时字段不为空。
        date_value = (
            task.get("date") or task.get("completed_at")
            or task.get("created_at") or task.get("added_on")
        )
        if date_value in (None, ""):
            date_value = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime())
        result.append({
            "hash": item_hash,
            "title": str(task.get("title") or task.get("name") or task_id or "Gopeed 任务"),
            "size": size,
            "progress": max(0.0, min(100.0, percent)),
            "state": state,
            "path": str(task.get("path") or task.get("download_dir") or ""),
            "date": str(date_value),
        })
    return result


def delete_task(plugin: Any = None, hashs: Any = None, *args: Any, **kwargs: Any) -> bool:
    return _resolve_and_act(plugin, hashs, "delete", *args, **kwargs)


def pause_task(plugin: Any = None, hashs: Any = None, *args: Any, **kwargs: Any) -> bool:
    """暂停任务：MP 若传 hash 则先反查 Gopeed 任务 id。"""
    return _resolve_and_act(plugin, hashs, "pause", *args, **kwargs)


def resume_task(plugin: Any = None, hashs: Any = None, *args: Any, **kwargs: Any) -> bool:
    return _resolve_and_act(plugin, hashs, "resume", *args, **kwargs)


def _resolve_and_act(plugin: Any, hashs: Any, action: str,
                     *args: Any, **kwargs: Any) -> bool:
    service = _service(plugin, *args, **kwargs)
    if service is None or not hashs:
        return False
    ids = [str(item) for item in hashs] if isinstance(hashs, (list, tuple, set)) else [str(hashs)]
    results = []
    # hashs 通常是 list_torrents 给出的 40 位 hash；也可能是原始 Gopeed id
    for item in ids:
        task_id = _id_from_hash(service, item)
        try:
            if action == "delete":
                service.delete_task(task_id)
            elif action == "pause":
                service.pause_task(task_id)
            else:
                service.resume_task(task_id)
            results.append(True)
        except Exception as error:  # noqa: BLE001
            logger.debug(f"任务操作失败（{action}）：{type(error).__name__}: {error}")
            results.append(False)
    return bool(results) and all(results)


def _id_from_hash(service: Any, value: str) -> str:
    if len(value) != 40:
        return value
    try:
        tasks = service.list_tasks() or []
        for task in tasks:
            task_id = str(task.get("id") or "")
            if not task_id:
                continue
            if task_hash(task_id) == value:
                return task_id
            # download 返回的是 sha1(share_url + file_ids) 稳定 hash，
            # 这里按快照里的分享链接/选集再算一次，反查对应的 Gopeed id。
            meta = task.get("meta") if isinstance(task.get("meta"), dict) else {}
            res = meta.get("res") if isinstance(meta.get("res"), dict) else {}
            share_url = str(
                task.get("share_url") or res.get("share_url") or ""
            )
            if not share_url:
                continue
            snapshot = next(
                (s for s in _all_snapshots(service) if s.share_url == share_url),
                None,
            )
            if (snapshot and download_task_hash(
                snapshot.share_url, snapshot.file_ids
            ) == value):
                return task_id
    except Exception:  # noqa: BLE001 - 反查失败时按原值调用
        pass
    return value


def _all_snapshots(service: Any = None, plugin: Any = None) -> List[Any]:
    """取插件实例上快照登记表里的全部快照（反查稳定 hash / 多分享合并用）。"""
    owner = plugin if plugin is not None else getattr(service, "_plugin", None)
    if owner is None:
        return []
    try:
        registry = registry_of(owner)
        return list(registry._items.values())
    except Exception:  # noqa: BLE001
        return []
