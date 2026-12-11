"""拆包取交集 + 按 MP 缺集下载编排（助手 X v2.2.1）。

链路：每个分享 resolve 一次拿到完整文件清单（含 req.url/headers/file_id）
→ :mod:`share_unpack` 拆包选集 → MP 缺集过滤（选中集 ∩ 缺集）→
按分享回推文件索引 → 从 resolve 清单取直链逐个 ``client.create_task``。
计划与执行分离：``plan_pack_download`` 只算不下载，``download_pack`` 调
计划后用同一份清单建 Gopeed 任务。

v2.2.0：直链任务 labels 只保留 ``assistx_*`` 媒体身份，剥离 resolve 返回的
扩展 labels（``fid`` / ``type=quark`` / ``share_fid_token`` / ``fid_token``）。
真机实证：夸克扩展 delete_file=1 时转存副本已删，带 fid 的任务会让扩展
``onStart`` 误判过期并用失效 fid 刷新直链导致失败；剥掉后直链直接下载成功。
headers（Cookie/Referer/User-Agent）照常保留。

v2.1.4 真因修复：同一分享连续 resolve 两次，第二次必失败（夸克扩展每次
resolve 都发起一次转存，重复转存被限流报「Gopeed 1000 提取失败」）。
plan 阶段 resolve 一次并把完整文件项列表存进 ``plan['files_by_share']``；
download_pack 直接用该清单里的 ``file.req.url`` 建直链任务，全程不再 resolve。
直链缺失的文件跳过并记 warning，绝不回退 create_task_by_share（夸克分享
模式只产 .ehtml）。

v2.1.3 历史（已由 v2.1.4 替代）：曾把 file_id 传给 service.download 让它
按 file_id 匹配二次 resolve 的结果；该路径仍在单分享 /download 端点使用。

v2.1.6：build_task_name 把 resolve 原始文件名的扩展名追加到任务名，
直链任务落盘即带扩展名，MP 媒体识别不再因缺扩展名失败。

缺集护栏：查询返回 ``None``（无法确定）时不过滤；返回非空列表时只下交集，
交集为空时 ``need_download=False`` 并用 ``skipped_present`` 列出跳过的集，
不会静默清空 selected。

所有配置开关（pack_enabled / pack_use_missing / pack_max_shares）从插件
配置读取；测试可通过 ``list_files_fn`` / ``missing_fn`` 注入假实现。
"""

from __future__ import annotations

import logging
from typing import Any, Callable, Dict, List, Optional, Sequence

from .gopeed_client import GopeedError
from .gopeed_service import (
    GopeedTaskService, build_task_name, clean_series_title, normalize_filename,
)
from .mp_missing import missing_episodes, normalize_no_exists
from .mp_organize import ASSISTX_SOURCE_NAME, build_media_labels
from .share_files import list_share_files
from .share_unpack import (
    group_selected_by_share, unpack_shares,
)

logger = logging.getLogger(__name__)

__all__ = ["plan_pack_download", "download_pack"]

DEFAULT_MAX_SHARES = 8


def _config_of(plugin_or_api: Any) -> Dict[str, Any]:
    """从插件实例或 API 实例读取配置字典。"""
    if plugin_or_api is None:
        return {}
    api = getattr(plugin_or_api, "api", None)
    api_config = getattr(api, "config", None) if api is not None else None
    if isinstance(api_config, dict) and api_config:
        return api_config
    config = getattr(plugin_or_api, "_config", None)
    if isinstance(config, dict):
        return config
    getter = getattr(plugin_or_api, "get_config", None)
    if callable(getter):
        try:
            value = getter()
        except Exception:  # noqa: BLE001
            value = None
        if isinstance(value, dict):
            return value
    return {}


def _flag(value: Any, default: bool = True) -> bool:
    if value is None:
        return default
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes", "on")
    return bool(value)


def _service_of(plugin_or_api: Any) -> Optional[GopeedTaskService]:
    """从插件 / API 实例提取 Gopeed 任务服务。"""
    if plugin_or_api is None:
        return None
    if isinstance(plugin_or_api, GopeedTaskService):
        return plugin_or_api
    api = getattr(plugin_or_api, "api", None)
    service = getattr(api, "gopeed_service", None) if api is not None else None
    if service is None:
        service = getattr(plugin_or_api, "gopeed_service", None)
    if service is None:
        service = getattr(plugin_or_api, "_gopeed_service", None)
    return service if isinstance(service, GopeedTaskService) or hasattr(service, "client") else None


def _normalize_urls(share_urls: Any, max_shares: int) -> List[str]:
    urls: List[str] = []
    seen = set()
    for raw in (share_urls or []):
        url = str(raw or "").strip()
        if not url or url in seen:
            continue
        seen.add(url)
        urls.append(url)
        if len(urls) >= max_shares:
            break
    return urls


def _selected_eps(
    unpacked: Any, season: Any
) -> tuple[List[Any], List[int], List[int], List[int]]:
    """把拆包结果按目标季分成 (selected, covered, present, all_eps)。

    ``present`` 是拆包覆盖了但不在目标季的集（按 MP 缺集语义视为已存在）。
    """
    target = None
    try:
        target = int(season) if season is not None and str(season).strip() else None
    except (TypeError, ValueError):
        target = None
    selected = [
        item for item in (unpacked.selected or [])
        if target is None or int(item.season or 0) == target
    ]
    covered = sorted({int(item.episode) for item in selected if int(item.episode or 0) > 0})
    all_eps = sorted({
        int(item.episode) for item in (unpacked.selected or [])
        if int(item.episode or 0) > 0
    })
    present = sorted(set(all_eps) - set(covered)) if target is not None else []
    return selected, covered, present, all_eps


def _normalize_missing(value: Any) -> List[int]:
    """把显式缺集归一成正整数集号；空结果视作“未提供”。"""
    episodes: set = set()
    for item in value if isinstance(value, (list, tuple, set)) else [value]:
        try:
            episode = int(item)
        except (TypeError, ValueError):
            continue
        if episode > 0:
            episodes.add(episode)
    return sorted(episodes)


def plan_pack_download(
    share_urls: Any,
    tmdb_id: Any = None,
    season: Any = None,
    plugin: Any = None,
    list_files_fn: Optional[Callable[[str], List[Dict[str, Any]]]] = None,
    missing_fn: Optional[Callable[[Any, str, Any], Optional[List[int]]]] = None,
    missing_list: Optional[Sequence[Any]] = None,
    media_type: str = "tv",
    title: str = "",
) -> Dict[str, Any]:
    """只算不下载：多分享拆包取交集 + 按 MP 缺集过滤，返回计划字典。

    返回结构::

        {
          'selected': [{season, episode, name, size, share, file_id, index}],
          'missing': [episode...],        # MP 缺集（None=不限制时为空列表）
          'covered': [episode...],        # 拆包覆盖的目标季集号
          'skipped_present': [episode...],# 已存在/不在目标季缺集的集
          'specials': [...], 'unrecognized': [...],
          'groups': {share_url: [selected item...]},  # 按分享回推 selectFiles
          'need_download': bool,
          'missing_source': 'no_exists'|'subscribe'|'none',
          'files_by_share': {share_url: [完整文件项（含 req.url/headers/file_id）]},
        }

    v2.1.4：``files_by_share`` 存的是**完整文件项列表**（不是数量），每分享
    只 resolve 一次；``groups`` 每行也带 ``'files'`` 指向该分享的完整清单。
    """
    config = _config_of(plugin)
    max_shares = config.get("pack_max_shares", DEFAULT_MAX_SHARES)
    try:
        max_shares = max(1, int(max_shares or DEFAULT_MAX_SHARES))
    except (TypeError, ValueError):
        max_shares = DEFAULT_MAX_SHARES
    urls = _normalize_urls(share_urls, max_shares)

    plan: Dict[str, Any] = {
        "selected": [], "missing": [], "covered": [], "skipped_present": [],
        "specials": [], "unrecognized": [], "groups": {},
        "need_download": False, "tmdb_id": tmdb_id, "season": season,
        "missing_source": "none", "files_by_share": {},
        # v2.1.5：剧名随计划落盘，download_pack 按 name → plan[title] →
        # tmdb_id 取任务名前缀，避免退化成纯数字 ID。
        "title": clean_series_title(title),
    }
    if not urls:
        return plan

    service = _service_of(plugin)
    fetch = list_files_fn or (
        lambda url: list_share_files(url, client=service)
    )
    files_by_share: Dict[str, List[Dict[str, Any]]] = {}
    shares: List[Dict[str, Any]] = []
    for url in urls:
        files = fetch(url) or []
        files = [item for item in files if isinstance(item, dict)]
        files_by_share[url] = files
        # v2.1.4：存完整文件项（含 req.url/headers/file_id），供 download_pack
        # 直接建直链任务；同一分享全程只 resolve 这一份，绝不二次 resolve。
        plan["files_by_share"][url] = files
        entry: Dict[str, Any] = {"share": url, "files": files}
        if tmdb_id is not None and str(tmdb_id).strip():
            entry["tmdbid"] = str(tmdb_id).strip()
        shares.append(entry)

    unpacked = unpack_shares(shares, tmdbid=tmdb_id)
    target_season = season
    if target_season is None:
        # 未指定季：按拆包结果里的第一个有效季推导（兼容旧整包调用）。
        seasons = sorted({
            int(item.season) for item in unpacked.selected if int(item.season or 0) > 0
        })
        target_season = seasons[0] if seasons else 1

    candidates, covered, offseason, _ = _selected_eps(unpacked, target_season)
    # 按分享回推每个选中文件在 resolve 清单里的索引（0 基，按 resolve 顺序）
    indexed: Dict[int, int] = {}
    for url, files in files_by_share.items():
        for pos, item in enumerate(files):
            indexed[id(item)] = pos
    covered_items = []
    for item in candidates:
        row = {
            "season": int(item.season), "episode": int(item.episode),
            "name": str(item.name or ""), "size": int(item.size or 0),
            "share": str(item.share or ""), "file_id": str(item.file_id or ""),
            "index": indexed.get(id(item.file), -1),
        }
        if row["index"] >= 0:
            # v2.1.4：把该分享的完整文件清单挂到行上（与 plan['files_by_share']
            # 同一份引用），download_pack 据此取直链，不再 resolve。
            share = str(item.share or "")
            row["files"] = files_by_share.get(share, [])
            covered_items.append(row)

    use_missing = _flag(config.get("pack_use_missing", True))
    missing = None
    missing_source = "none"
    normalized_list: Optional[List[int]] = None
    if missing_list is not None:
        # 显式缺集优先：MP 传来的 no_exists / 已算好的缺集在插件线程里比订阅库可靠。
        normalized_list = _normalize_missing(missing_list)
        if normalized_list:
            missing = normalized_list
            missing_source = "no_exists"
    elif use_missing:
        query = missing_fn or (
            lambda tid, mtype, sea: missing_episodes(tid, mtype, sea)
        )
        raw = query(tmdb_id, media_type, target_season)
        if isinstance(raw, dict):
            raw = normalize_no_exists(raw, target_season)
        if raw is not None:
            normalized_list = _normalize_missing(raw)
            if normalized_list:
                missing = normalized_list
                missing_source = "subscribe"
            else:
                # 订阅库返回空列表：语义是“不缺集”，不能退回“全下”误判。
                missing = []

    if missing is None:
        # 查不到缺集（或无订阅）→ 不限制：拆包选中的全集都下。
        final = covered_items
        skipped = list(offseason)
    else:
        wanted = {int(ep) for ep in missing if int(ep or 0) > 0}
        final = [row for row in covered_items if row["episode"] in wanted]
        skipped = sorted(
            {row["episode"] for row in covered_items} - wanted
        )
        skipped = sorted(set(skipped) | set(offseason))

    plan.update({
        "selected": final,
        "missing": sorted(int(ep) for ep in (missing or []) if int(ep or 0) > 0),
        "covered": covered,
        "skipped_present": skipped,
        "specials": [
            {
                "season": int(item.season), "episode": int(item.episode),
                "name": str(item.name or ""), "share": str(item.share or ""),
                "size": int(item.size or 0), "file_id": str(item.file_id or ""),
            }
            for item in (unpacked.specials or [])
        ],
        "unrecognized": [
            {
                "name": str(item.name or ""), "share": str(item.share or ""),
                "reason": str(item.reason or ""), "file_id": str(item.file_id or ""),
            }
            for item in (unpacked.unrecognized or [])
        ],
        "need_download": bool(final),
        "missing_source": missing_source,
    })
    plan["groups"] = group_selected_rows_by_share(final)
    return plan


def group_selected_rows_by_share(
    selected: Sequence[Dict[str, Any]]
) -> Dict[str, List[Dict[str, Any]]]:
    """按来源分享分组，组内保持 resolve 索引升序（selectFiles 顺序稳定）。"""
    grouped: Dict[str, List[Dict[str, Any]]] = {}
    for row in selected:
        grouped.setdefault(str(row.get("share") or ""), []).append(row)
    for rows in grouped.values():
        rows.sort(key=lambda item: int(item.get("index", -1)))
    return grouped


def _pack_task_name(title: str, rows: Sequence[Dict[str, Any]]) -> str:
    """拆包任务名：剧名；单集分享再补 SxxExx 便于下载页区分。"""
    base = normalize_filename(title or "") or "assistx-pack"
    seasons = {int(row.get("season") or 0) for row in rows}
    episodes = {int(row.get("episode") or 0) for row in rows}
    if len(seasons) == 1 and len(episodes) == 1:
        season = next(iter(seasons))
        episode = next(iter(episodes))
        label = f"S{season:02d}E{episode:02d}"
        if season > 0 and episode > 0 and label.lower() not in base.lower():
            return normalize_filename(f"{base} {label}")
    return base


def _direct_task_params(
    item: Dict[str, Any], index: int, rows: Sequence[Dict[str, Any]],
    base_title: str, media_identity: Dict[str, Any],
) -> Optional[Dict[str, Any]]:
    """从 resolve 文件项提取直链任务参数；直链缺失返回 None（调用方跳过）。"""
    req = item.get("req") if isinstance(item.get("req"), dict) else {}
    direct_url = str(req.get("url") or "").strip()
    if not direct_url:
        return None
    extra = req.get("extra") if isinstance(req.get("extra"), dict) else {}
    raw_headers = extra.get("header") if isinstance(extra.get("header"), dict) else {}
    headers = {str(key): str(value) for key, value in raw_headers.items()}
    # v2.2.0：直链任务 labels 只保留 assistx_* 媒体身份，剥离 resolve 返回的
    # 扩展 labels（fid/type=quark/share_fid_token/fid_token）。delete_file=1
    # 时转存副本已删，带 fid 会让扩展 onStart 误判过期并用失效 fid 刷新直链。
    # v2.3.1：每个直链任务只对应一个文件=一集，把拆包已算好的 row 季/集写进
    # labels（assistx_season / assistx_episode），供下载后生成标准名使用。
    row = next((r for r in rows if int(r.get("index", -1)) == index), None)
    task_media = dict(media_identity)
    if row is not None:
        if row.get("season") or task_media.get("season") in (None, ""):
            task_media["season"] = row.get("season")
        task_media["episode"] = row.get("episode")
    labels = build_media_labels(task_media)
    file_name = str(item.get("name") or "")
    # v2.3.0：记录原始资源提示（resolve 的 path/name），供下载后生成标准点分名。
    source_hint = str(item.get("path") or item.get("name") or "").strip()
    if source_hint:
        labels[ASSISTX_SOURCE_NAME] = source_hint
    title = base_title
    if row is not None:
        title = _pack_task_name(base_title, [row])
    return {
        "url": direct_url,
        "headers": headers,
        # v2.2.5：直接传拆包行已解析好的季/集，任务名必须带 SxxExx，
        # 不再依赖 build_task_name 从纯数字文件名二次解析（会丢集号）。
        "name": build_task_name(
            title, file_name,
            fallback=f"assistx_{index + 1}",
            tmdb_id=media_identity.get("tmdb_id"),
            season=row.get("season") if row is not None else None,
            episode=row.get("episode") if row is not None else None,
        ),
        "labels": labels,
    }


def download_pack(
    share_urls: Any,
    tmdb_id: Any = None,
    season: Any = None,
    plugin: Any = None,
    list_files_fn: Optional[Callable[[str], List[Dict[str, Any]]]] = None,
    missing_fn: Optional[Callable[[Any, str, Any], Optional[List[int]]]] = None,
    missing_list: Optional[Sequence[Any]] = None,
    name: str = "",
    media_type: str = "tv",
    title: str = "",
) -> Dict[str, Any]:
    """按计划用 plan 阶段的直链建 Gopeed 任务（v2.1.4 直链，v2.1.5 剧名）。

    ``plan['files_by_share']`` / ``row['files']`` 是 plan 阶段 resolve 一次
    拿到的完整文件项（含 ``req.url`` / ``req.extra.header`` / ``file_id``）。
    这里直接按选中行的 ``index`` 取对应文件项，用 ``client.create_task``
    建直链任务；**全程不再调用 client.resolve**，因此不会触发夸克对同一
    分享重复转存的限流（1000 提取失败）。

    直链缺失（``req.url`` 为空）的文件跳过并记 warning，绝不回退
    ``create_task_by_share``（夸克分享模式只产 .ehtml）。单分享失败只记
    warning 并继续其它分组。返回
    ``{created: [task_id...], selected_count, missing, skipped_present}``。
    """
    config = _config_of(plugin)
    if not _flag(config.get("pack_enabled", True)):
        return {
            "created": [], "selected_count": 0, "missing": [],
            "skipped_present": [], "need_download": False,
            "message": "拆包下载已关闭",
        }

    plan = plan_pack_download(
        share_urls, tmdb_id=tmdb_id, season=season, plugin=plugin,
        list_files_fn=list_files_fn, missing_fn=missing_fn,
        missing_list=missing_list, media_type=media_type,
        title=str(title or name or ""),
    )
    if not plan.get("need_download"):
        return {
            "created": [], "selected_count": 0,
            "missing": plan.get("missing", []),
            "skipped_present": plan.get("skipped_present", []),
            "need_download": False, "plan": plan,
            "missing_source": plan.get("missing_source", "none"),
        }

    service = _service_of(plugin)
    if service is None:
        raise GopeedError("Gopeed 客户端未初始化")
    client = getattr(service, "client", None)
    if client is None or not callable(getattr(client, "create_task", None)):
        raise GopeedError("Gopeed 客户端不支持直链建任务（缺少 create_task）")

    created: List[str] = []
    # v2.1.5：优先调用方给的剧名（name），其次 plan 里存的 title，
    # 最后才退化成 tmdb_id / 兜底串。clean_series_title 剥掉噪声。
    base_title = (
        clean_series_title(name or title)
        or clean_series_title(title)
        or clean_series_title(plan.get("title"))
        or str(plan.get("tmdb_id") or "")
        or "assistx-pack"
    )
    # 媒体身份写进每个 Gopeed 任务的 labels，供下载完成后触发 MP 整理。
    media_identity: Dict[str, Any] = {
        "tmdb_id": tmdb_id if tmdb_id is not None else plan.get("tmdb_id"),
        "season": season if season is not None else plan.get("season"),
        "media_type": media_type,
        "title": base_title,
    }
    files_by_share = plan.get("files_by_share") or {}
    skipped_direct = 0
    for share_url, rows in (plan.get("groups") or {}).items():
        if not rows:
            continue
        # v2.1.4：用 plan 阶段那份完整清单（含直链），不再 resolve。
        files = files_by_share.get(share_url) or []
        if not files:
            # 兼容 row 自带清单（外部注入 plan 的场景）。
            files = next(
                (row.get("files") or [] for row in rows if row.get("files")), []
            )
        if not files:
            logger.warning(f"拆包任务跳过：缺少文件清单（{share_url}）")
            continue
        download_dir = service.effective_download_dir()
        for row in rows:
            index = int(row.get("index", -1))
            if index < 0 or index >= len(files):
                logger.warning(
                    f"拆包跳过：文件索引越界（{share_url}，index={index}）"
                )
                skipped_direct += 1
                continue
            params = _direct_task_params(
                files[index], index, rows, base_title, media_identity
            )
            if params is None:
                skipped_direct += 1
                logger.warning(
                    f"拆包跳过无直链文件（不回退分享模式）：{share_url}，"
                    f"文件 {row.get('name') or index}"
                )
                continue
            try:
                task_id = client.create_task(
                    url=params["url"],
                    headers=params["headers"],
                    path=download_dir,
                    name=params["name"],
                    connections=int(getattr(service, "connections", 0) or 0),
                    labels=params["labels"],
                )
            except Exception as error:  # noqa: BLE001 - 单文件失败不影响其它
                logger.warning(
                    f"拆包直链建任务失败，跳过：{share_url}，文件 "
                    f"{row.get('name') or index}"
                    f"（{type(error).__name__}: {error}）"
                )
                skipped_direct += 1
                continue
            if task_id:
                created.append(str(task_id))
    if skipped_direct:
        logger.warning(
            f"拆包下载跳过 {skipped_direct} 个无直链/失败文件（未回退分享模式）"
        )

    return {
        "created": created,
        "selected_count": len(plan.get("selected") or []),
        "missing": plan.get("missing", []),
        "skipped_present": plan.get("skipped_present", []),
        "need_download": bool(created),
        "plan": plan,
        "missing_source": plan.get("missing_source", "none"),
    }
