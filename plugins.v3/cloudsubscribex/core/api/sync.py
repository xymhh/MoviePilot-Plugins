"""订阅同步任务提交 API。"""

from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeoutError
from pathlib import PurePosixPath
import threading
import time
from typing import Any, Dict, List, Optional
from urllib.parse import quote, urlparse

from app.core.metainfo import MetaInfo
from app.db import SessionFactory
from app.db.subscribe_oper import SubscribeOper
from app.log import logger
from app.schemas.types import MediaType

from ..cloud import CloudDriveCapability
from ..delegation import OwnerDelegator
from ..search import SearchCapability  # P5-1 回退：1.9.85 守卫逐字断言此行（防 core/__init__ 死锁）
from ..media import media_identity, recognize_media, tmdb_id_of
from ...domain.matching import positive_ints
from ...domain.types import (
    normalize_resource_type,
    resource_type_from_text,
    resource_type_from_url,
    resource_type_name,
)
from ...utils.cache import create_platform_ttl_cache

_MEDIA_SOURCE_ALIASES = {
    "tmdb", "themoviedb", "douban", "bangumi", "anilist", "imdb", "tvdb",
}

# Reverse proxies may time out while a valid search continues in the worker.
# Never hold /sync/start open long enough to make its accepted submission ambiguous.
SYNC_START_WAIT_TIMEOUT_SECONDS = 10.0

_RECENT_MANUAL_SUBMITS = create_platform_ttl_cache(
    "sync:manual_submits", maxsize=256, ttl=4
)

# MP intent and batch fingerprints live in the runtime repository. This lock
# only serializes receipt/STRM recovery inside this process.
_QUARK_SHARES_RECOVERY_LOCK = threading.Lock()


def _is_quark_share_url(url: str) -> bool:
    """是不是夸克分享链接：hostname 必须精确等于 pan.quark.cn。

    子串判断会让 https://evil.example/pan.quark.cn 也通过。
    """
    try:
        return urlparse(str(url or "")).hostname == "pan.quark.cn"
    except Exception:
        return False


class SyncApi(OwnerDelegator):
    def _submit_sync_operation(self, *args, **kwargs):
        """显式取同步执行组件并转发（1.35.7）。

        1.35.2/1.35.4 用 `getattr(owner, ...)` 逐层委托都失败：owner 是
        SyncHandler，委托到插件后 `resolve_component` 又会找到**本类**
        （SyncApi 自己也有同名方法），形成无限递归——线上实测
        `TG 频道自动转存失败：提交转存任务失败：maximum recursion depth
        exceeded`。这里改成直取插件上的组件缓存，绕过属性委托链。
        """
        owner = getattr(self, "_owner", None)
        plugin = getattr(owner, "_plugin", None) or owner
        getter = getattr(plugin, "_get_component", None)
        if not callable(getter):
            raise AttributeError("同步执行组件不可用")
        from ...core.services.sync import SyncExecutionService

        service = getter(SyncExecutionService)
        runner = getattr(service, "_submit_sync_operation", None)
        if not callable(runner) or service is self:
            raise AttributeError("同步执行组件缺少 _submit_sync_operation")
        return runner(*args, **kwargs)

    def _manual_upgrade_for_subscribe(self, subscribe) -> bool:
        """手动/频道转存应走洗版路径还是普通转存。

        洗版只作用于「全局开关开启且订阅在洗版范围内」的订阅；开关关闭或
        订阅未启用 best_version 时退回普通转存，由缺失集判定只补缺口，
        避免强制整季重建基线导致洗版开关形同虚设。
        """
        checker = getattr(self, "_is_cloud_upgrade_subscribe", None)
        if not callable(checker):
            return False
        try:
            return bool(checker(subscribe))
        except Exception:  # noqa: BLE001
            logger.debug("判断订阅是否属于洗版范围失败，按普通转存处理", exc_info=True)
            return False

    def _resolve_manual_tmdb_media(
            self,
            tmdb_id: int,
            media_type: str,
    ):
        """以后端 TMDB ID 重新获取规范媒体信息，不信任前端标题。"""
        resolved_type = (
            MediaType.TV if media_type == "tv" else MediaType.MOVIE
        )
        meta = MetaInfo(str(tmdb_id))
        meta.type = resolved_type
        mediainfo = recognize_media(
            self.chain,
            meta=meta,
            mtype=resolved_type,
            tmdb_id=tmdb_id,
            cache=True,
        )
        if not mediainfo:
            raise ValueError(f"TMDB 媒体不存在：{tmdb_id}")
        return mediainfo

    def _resolve_manual_media_by_identity(
            self,
            raw_media: Dict[str, Any],
            media_type: str,
    ) -> Optional[Any]:
        """TMDB 认不出这部片时，按豆瓣 / Bangumi / AniList 等身份兜底识别。

        新片或中文片名未被 TMDB 收录时，MoviePilot 往往仍能通过豆瓣识别；
        此前只认 TMDB 会让这类媒体完全无法转存。
        """
        resolved_type = MediaType.TV if media_type == "tv" else MediaType.MOVIE
        title = str(raw_media.get("title") or "").strip()
        year = str(raw_media.get("year") or "").strip()
        media_source = str(raw_media.get("media_source") or "").strip() or None
        media_id = str(raw_media.get("media_id") or "").strip() or None
        # 兼容「douban:37473691」这类带来源前缀的写法：规范契约要的是裸 ID，
        # 前缀留着会让识别直接失败
        if media_id and ":" in media_id:
            prefix, _, tail = media_id.partition(":")
            if tail.strip() and prefix.strip().casefold() in _MEDIA_SOURCE_ALIASES:
                media_source = media_source or prefix.strip().casefold()
                media_id = tail.strip()
        douban_id = raw_media.get("douban_id")
        bangumi_id = raw_media.get("bangumi_id")
        anilist_id = raw_media.get("anilist_id")
        allow_title = bool(title) and bool(raw_media.get("seek_by_title"))
        if not any([media_id, douban_id, bangumi_id, anilist_id, allow_title]):
            return None
        meta = None
        if title and allow_title:
            try:
                meta = MetaInfo(title)
                meta.type = resolved_type
                if year.isdigit():
                    meta.year = year
            except Exception:
                meta = None
        try:
            mediainfo = recognize_media(
                self.chain,
                meta=meta,
                mtype=resolved_type,
                media_source=media_source,
                media_id=media_id,
                douban_id=douban_id,
                bangumi_id=bangumi_id,
                anilist_id=anilist_id,
                cache=True,
            )
        except Exception as error:
            logger.warning(f"兜底识别手动转存媒体失败：{error}")
            return None
        if not mediainfo:
            return None
        # 识别结果自带类型时以它为准：前端在没有媒体上下文时默认按电视剧传，
        # 电影会被带错类型，这里纠正回真实类型
        resolved_from_media = (
            "tv" if getattr(mediainfo, "type", None) == MediaType.TV else
            "movie" if getattr(mediainfo, "type", None) == MediaType.MOVIE else ""
        )
        source, identity = media_identity(mediainfo)
        logger.info(
            f"手动转存媒体兜底识别成功：{getattr(mediainfo, 'title', '')}"
            f"（来源 {source or media_source or '未知'} / {identity or media_id or ''}"
            f" / 类型 {resolved_from_media or media_type}）"
        )
        return mediainfo, resolved_from_media or media_type

    @staticmethod
    def _manual_resource_type(link: str, default: str) -> str:
        return (
            resource_type_from_url(link)
            or resource_type_from_text(link)
            or default
        )

    def _manual_share_service(self, resource_type: str):
        normalized = normalize_resource_type(resource_type)
        registry = getattr(self, "_cloud_drive_registry", None)
        if registry:
            provider = registry.get(normalized)
            if provider and provider.supports(CloudDriveCapability.SHARE_TRANSFER):
                return provider.require(CloudDriveCapability.SHARE_TRANSFER)
        if self._cloud_drive and normalized == getattr(self._cloud_drive, "key", ""):
            return self._share_transfer
        return None

    @staticmethod
    def _manual_share_info_valid(resource_type: str, share_info: Dict[str, Any]) -> bool:
        """分享提取码是可选字段，语法校验只要求可解析分享标识。"""
        return bool(
            share_info.get("share_code")
            or share_info.get("share_id")
            or share_info.get("link_id")
        )

    @staticmethod
    def _manual_resource_name(resource_type: str) -> str:
        return resource_type_name(
            resource_type,
            fallback=(resource_type.upper() if resource_type else "未知网盘"),
        )

    @classmethod
    def _positive_ints(cls, values: Any) -> List[int]:
        if isinstance(values, dict):
            values = values.keys()
        return sorted(positive_ints(values or []))

    @staticmethod
    def _scope_number(value: Any) -> int:
        if isinstance(value, str) and value.strip().isdecimal():
            try:
                return int(value)
            except ValueError:
                return -1
        return value if type(value) is int else -1

    def api_vue_start_sync(
            self,
            payload: Optional[Dict[str, Any]] = None,
            wait: bool = False,
    ) -> dict:
        """空请求是全部订阅。显式选择失败时不得扩大范围。"""
        plugin = self._transfer_share_plugin()
        if not plugin.get_state():
            return {"success": False, "message": "CSX 已停用，整理事件已关闭，未提交搜索"}
        payload = {} if payload is None else payload
        if not isinstance(payload, dict) or payload.keys() - {
            "subscribe_ids", "selected_count", "target_episodes"
        }:
            return {"success": False, "message": "立即搜索范围参数无效"}
        raw_ids = payload.get("subscribe_ids", [])
        if not isinstance(raw_ids, list) or len(raw_ids) > 200:
            return {"success": False, "message": "一次最多选择 200 个订阅，请检查范围"}
        ids = sorted({self._scope_number(value) for value in raw_ids})
        count = self._scope_number(payload.get("selected_count", len(ids)))
        if count != len(ids) or (ids and ids[0] <= 0) or (payload and not ids):
            return {"success": False, "message": "所选订阅范围无效，未提交搜索"}

        episode = None
        if "target_episodes" in payload:
            episodes = payload["target_episodes"]
            if (len(raw_ids) != 1 or not isinstance(episodes, list) or len(episodes) != 1
                    or self._scope_number(episodes[0]) <= 0):
                return {"success": False, "message": "单集搜索需指定一个订阅和一个正整数集号"}
            episode = self._scope_number(episodes[0])

        sync_kwargs: Dict[str, Any] = {"subscribe_ids": ids or None}
        scope = "selected" if ids else "all"
        data = {"subscribe_count": len(ids), "media_count": len(ids), "accepted": True}
        if ids:
            with SessionFactory() as db:
                rows = {row.id: row for row in SubscribeOper(db=db).list() or []
                        if row.type in (MediaType.TV.value, MediaType.MOVIE.value)}
                if not rows.keys() >= set(ids):
                    return {"success": False, "message": "所选订阅缺少可搜索的媒体信息"}
                if episode is not None:
                    row = rows[ids[0]]
                    season = self._scope_number(getattr(row, "season", None))
                    if row.type != MediaType.TV.value or season <= 0:
                        return {"success": False, "message": "单集搜索仅支持已指定季数的电视剧订阅"}
                    scope = "selected_episodes"
                    sync_kwargs.update(target_episodes=[episode], target_season=season)
                    data.update(target_episodes=[episode], episode_count=1, target_season=season)
        data["scope"] = scope
        excluded = getattr(plugin, "_is_subscribe_excluded", None)
        if ids and callable(excluded) and all(excluded(i) for i in ids):
            rule = "未在白名单中" if getattr(plugin, "_subscribe_filter_mode", None) == "include" else "被订阅过滤规则排除"
            reason = f"未执行搜索：所选订阅{rule}，请检查订阅过滤设置"
            return {"success": False, "message": reason, "data": {
                **data, "accepted": False, "execution_status": "skipped",
                "search_skipped": True, "skip_reason": reason,
                "processed": 0, "total": 0, "transferred": 0,
            }}
        result: Dict[str, Any] = {}
        if wait:
            sync_kwargs["result"] = result
        future = self._submit_sync_operation(sync_kwargs, "页面订阅搜索")
        if not wait:
            message = ("指定单集搜索已提交" if episode is not None else
                       f"已按所选 {len(ids)} 个订阅提交搜索" if ids else "全部订阅搜索任务已提交")
            return {"success": True, "message": message,
                    "data": {**data, "execution_status": "accepted"}}

        # 只限制 HTTP 等待，不取消任务，也不读取仍由后台线程写入的 result。
        try:
            future.result(timeout=SYNC_START_WAIT_TIMEOUT_SECONDS)
        except FutureTimeoutError:
            if not future.done():
                return {"success": True, "message": "请求已接收，请查看运行状态，勿重复提交",
                        "data": {**data, "execution_status": "unobserved"}}
            # 工作线程自身也可能抛 TimeoutError。
            if future.exception() is not None:
                return {"success": False, "message": "后台执行超时，请核对任务，勿重复提交",
                        "data": {**data, "execution_status": "failed"}}
        except Exception as error:
            logger.error(f"订阅搜索执行异常：{type(error).__name__}")
            return {"success": False, "message": "后台执行异常，请核对任务，勿重复提交",
                    "data": {**data, "execution_status": "failed"}}
        if "success" not in result:
            return {"success": False, "message": "未获取到结果，请核对任务，勿重复提交",
                    "data": {**data, "execution_status": "unknown"}}
        details = dict(result.get("data") or {})
        status = "stopped" if details.get("stopped") else "completed" if result["success"] else "failed"
        if status == "completed" and details.get("search_skipped"):
            status = "skipped"
        return {**result, "data": {**details, **data, "execution_status": status}}


    def api_vue_start_manual_sync(
            self, payload: Dict[str, Any], wait: bool = False
    ) -> dict:
        """校验指定订阅和资源链接后进入现有转存流程。"""
        try:
            return self._do_api_vue_start_manual_sync(payload, wait=wait)
        except Exception as error:
            logger.error(f"手动转存任务执行异常：{error}", exc_info=True)
            return {"success": False, "message": f"提交转存任务失败：{error}"}

    def _do_api_vue_start_manual_sync(
            self, payload: Dict[str, Any], wait: bool = False
    ) -> dict:
        # 短时间防重复点击保护
        try:
            sub_id_check = int((payload or {}).get("subscribe_id") or 0)
            raw_m = (payload or {}).get("media") or {}
            res_list = (payload or {}).get("resources") or (payload or {}).get("resource_links") or []
            first_key = ""
            if res_list and isinstance(res_list, list) and isinstance(res_list[0], dict):
                first_key = str(
                    res_list[0].get("url") or res_list[0].get("resource_ref") or res_list[0].get("title") or "")
            elif res_list and isinstance(res_list, list):
                first_key = str(res_list[0])
            fingerprint = f"{sub_id_check}:{raw_m.get('tmdb_id')}:{raw_m.get('media_type')}:{first_key}"
            if fingerprint in _RECENT_MANUAL_SUBMITS:
                logger.debug(f"拦截短时间内重复提交的转存请求：{fingerprint}")
                return {
                    "success": True,
                    "message": "转存任务已在处理中，请勿重复点击",
                }
            _RECENT_MANUAL_SUBMITS[fingerprint] = True
        except Exception:
            logger.debug("_do_api_vue_start_manual_sync 分支忽略异常", exc_info=True)

        try:
            subscribe_id = int((payload or {}).get("subscribe_id") or 0)
        except (TypeError, ValueError):
            subscribe_id = 0
        media_target = None
        if subscribe_id <= 0:
            raw_media = (payload or {}).get("media") or {}
            try:
                tmdb_id = int(raw_media.get("tmdb_id") or 0)
                media_type = str(raw_media.get("media_type") or "").strip().lower()
            except (TypeError, ValueError):
                return {"success": False, "message": "TMDB 媒体信息格式错误"}
            if tmdb_id <= 0 or media_type not in {"movie", "tv"}:
                if media_type not in {"movie", "tv"}:
                    return {"success": False, "message": "请选择订阅或有效的 TMDB 媒体"}
                # TMDB 认不出（新片/片名未收录）→ 用豆瓣等身份兜底，兜底不到才报错
                resolved = self._resolve_manual_media_by_identity(raw_media, media_type)
                if resolved is None:
                    return {"success": False, "message": "请选择订阅或有效的 TMDB 媒体"}
                canonical_media, media_type = resolved
                tmdb_id = int(tmdb_id_of(canonical_media) or 0)
            else:
                try:
                    canonical_media = self._resolve_manual_tmdb_media(
                        tmdb_id=tmdb_id,
                        media_type=media_type,
                    )
                except Exception as error:
                    return {"success": False, "message": f"读取 TMDB 媒体信息失败：{error}"}
            canonical_title = str(getattr(canonical_media, "title", "") or "").strip()
            if not canonical_title:
                return {"success": False, "message": "TMDB 媒体缺少规范标题"}
            seasons = []
            if media_type == "tv":
                raw_seasons = raw_media.get("seasons")
                if raw_seasons is None:
                    raw_seasons = []
                elif not isinstance(raw_seasons, (list, tuple, set)):
                    return {"success": False, "message": "季数格式错误"}
                try:
                    seasons = sorted({
                        int(value) for value in raw_seasons
                        if int(value) > 0
                    })
                except (TypeError, ValueError):
                    return {"success": False, "message": "季数格式错误"}
                if not seasons:
                    raw_seasons = getattr(canonical_media, "seasons", None) or {}
                    values = (
                        raw_seasons.keys()
                        if isinstance(raw_seasons, dict) else raw_seasons
                    )
                    resolved_seasons = set()
                    for value in values or []:
                        if isinstance(value, dict):
                            value = value.get("season_number") or value.get("season")
                        try:
                            season = int(value)
                        except (TypeError, ValueError):
                            continue
                        if season > 0:
                            resolved_seasons.add(season)
                    seasons = sorted(resolved_seasons)
                    if not seasons:
                        total_seasons = int(getattr(canonical_media, "number_of_seasons", 0) or 0)
                        seasons = list(range(1, total_seasons + 1))
                if not seasons:
                    seasons = [1]
                if seasons[-1] > 999:
                    return {"success": False, "message": "请选择 1 到 999 之间的季"}
            canonical_source, canonical_id = media_identity(canonical_media)
            media_target = {
                # TMDB 未收录该片时可能没有 TMDB ID，此时保留下游可用的规范身份
                "tmdb_id": tmdb_id or None,
                "douban_id": raw_media.get("douban_id"),
                "bangumi_id": raw_media.get("bangumi_id"),
                "media_source": canonical_source or raw_media.get("media_source"),
                "media_id": canonical_id or raw_media.get("media_id"),
                "media_type": media_type,
                "title": canonical_title,
                "year": getattr(canonical_media, "year", None) or raw_media.get("year"),
                "seasons": seasons,
            }

        resource_list = (payload or {}).get("resources") or []
        if not isinstance(resource_list, list):
            resource_list = []

        # 资源列表提交时优先使用后端返回的渠道元数据。HDHive 的候选可能只有
        # resource_ref（或 URL 尚未回填），这里在已解锁/零积分场景由后端补齐链接。
        resource_items = []
        for value in resource_list:
            if not isinstance(value, dict):
                continue
            item = dict(value)
            source = str(item.get("source") or "").strip().lower()
            resource_ref = str(item.get("resource_ref") or "").strip()
            raw_item_url = item.get("url") or item.get("share_url")
            provider_data = (
                dict(item.get("provider_data") or {})
                if isinstance(item.get("provider_data"), dict) else {}
            )
            try:
                unlock_points = int(item.get("unlock_points") or 0)
            except (TypeError, ValueError):
                unlock_points = 0
            registry = getattr(self._search_handler, "_search_registry", None) if self._search_handler else None
            provider = registry.get(source) if registry else None
            supports_unlock = bool(provider and provider.supports(SearchCapability.RESOURCE_UNLOCK))
            supports_resolve = bool(provider and provider.supports(SearchCapability.RESOURCE_RESOLVE))

            has_identifier = bool(
                resource_ref
                or any(provider_data.get(k) for k in ("slug", "resource_id", "seed_id", "token"))
            )
            can_resolve = bool(
                self._search_handler
                and not raw_item_url
                and (supports_unlock or supports_resolve)
                and has_identifier
            )
            # 付费资源仍需先解锁；已解锁、零积分及其它延迟解析渠道，在提交转存时统一由后端解析为真实链接。
            if supports_unlock:
                can_resolve = can_resolve and (
                    bool(item.get("is_unlocked")) or unlock_points <= 0
                )
            if can_resolve:
                try:
                    if supports_unlock:
                        resolve_item = dict(item)
                        if bool(item.get("is_unlocked")):
                            resolve_item["unlock_points"] = 0
                        resolved = self._search_handler.unlock_resource(
                            source, resolve_item, search_label="资源列表转存"
                        )
                    elif supports_resolve:
                        resolve_kwargs = {
                            "resource_id": str(provider_data.get("resource_id") or resource_ref).strip(),
                            "token": str(provider_data.get("token") or resource_ref),
                            "resource_type": str(item.get("resource_type") or ""),
                            "password": str(provider_data.get("password") or ""),
                            "kind": str(provider_data.get("kind") or ""),
                            "seed_id": str(provider_data.get("seed_id") or resource_ref),
                            "path": str(provider_data.get("path") or ""),
                            "host": str(provider_data.get("host") or ""),
                        }
                        resolved = self._search_handler.resolve_source_resource(
                            source, **resolve_kwargs
                        )
                    resolved_url = (
                        resolved.get("url") if isinstance(resolved, dict) else resolved
                    )
                    if isinstance(resolved_url, (list, tuple, set)):
                        item["url"] = list(resolved_url)
                    else:
                        item["url"] = str(resolved_url or "").strip()
                    if isinstance(resolved, dict) and resolved.get("resource_type"):
                        item["resource_type"] = resolved["resource_type"]
                except Exception as error:
                    logger.warning(
                        f"资源列表后端解析 {source.upper()} 链接失败：{error}"
                    )
            resource_items.append(item)

        raw_links = (payload or {}).get("resource_links") or []
        if isinstance(raw_links, str):
            raw_links = raw_links.splitlines()
        if not isinstance(raw_links, list):
            return {"success": False, "message": "资源链接格式错误"}

        # 允许前端只提交 resources；实际链接仍由后端统一抽取和去重。
        if not raw_links:
            for item in resource_items:
                value = item.get("url") or item.get("share_url")
                values = value if isinstance(value, (list, tuple, set)) else [value]
                raw_links.extend(values)

        links = list(dict.fromkeys(
            str(value).strip() for value in raw_links if str(value or "").strip()
        ))
        if len(links) > 50:
            return {"success": False, "message": "单次最多处理 50 个资源链接"}

        raw_cloud_path = str((payload or {}).get("cloud_path") or "").strip()
        cloud_path = ""
        cloud_provider = ""
        cloud_drive = None
        target_provider = ""
        if raw_cloud_path:
            cloud_parts = [
                part for part in raw_cloud_path.replace("\\", "/").split("/")
                if part
            ]
            if any(part in {".", ".."} for part in cloud_parts):
                return {"success": False, "message": "网盘资源路径格式错误"}
            cloud_path = str(PurePosixPath(
                "/" + "/".join(cloud_parts)
            ))
            target_cloud_key = str(
                (payload or {}).get("target_cloud")
                or (payload or {}).get("target_provider")
                or getattr(self._cloud_drive, "key", "115")
            ).strip().lower()
            target_drive = self._cloud_drive
            if target_cloud_key and self._cloud_drive_registry:
                try:
                    target_drive = self._cloud_drive_registry.get(target_cloud_key)
                except KeyError:
                    logger.debug("_do_api_vue_start_manual_sync 分支忽略异常", exc_info=True)
            target_key = getattr(target_drive, "key", "115")
            target_provider = target_key
            cloud_provider = str(
                (payload or {}).get("cloud_provider") or target_provider
            ).strip().lower()
            try:
                cloud_drive = (
                    self._cloud_drive_registry.get(cloud_provider)
                    if self._cloud_drive_registry and cloud_provider
                    else target_drive
                )
            except KeyError:
                return {"success": False, "message": "所选网盘提供方不存在"}
            if not cloud_drive or not cloud_drive.supports(
                    CloudDriveCapability.DIRECTORY_READ
            ):
                return {"success": False, "message": "所选网盘不支持目录浏览"}
            if cloud_provider != target_provider:
                cross_ready = bool(
                    cloud_drive.supports(CloudDriveCapability.FILE_QUERY)
                    and cloud_drive.supports(CloudDriveCapability.FILE_DOWNLOAD)
                    and target_drive
                    and target_drive.supports(CloudDriveCapability.LOCAL_UPLOAD)
                    and target_drive.supports(CloudDriveCapability.FILE_QUERY)
                )
                if not cross_ready:
                    return {"success": False, "message": "所选网盘未满足跨盘转存条件"}
            directory_service = cloud_drive.require(
                CloudDriveCapability.DIRECTORY_READ
            )
            try:
                lookup = directory_service.resolve_directory(cloud_path)
            except Exception as error:
                return {
                    "success": False,
                    "message": f"读取网盘资源路径失败：{error}",
                }
            if not lookup.checked:
                return {"success": False, "message": "读取网盘资源路径失败"}
            if lookup.directory_id is None:
                return {"success": False, "message": "所选网盘资源路径不存在"}
        if not links and not cloud_path:
            # 付费渠道（HDHive / Dian115 等）的候选只有 resource_ref，链接要解锁后
            # 才下发。这时说「请填写资源链接」会让人以为是自己没填，改成说清楚
            # 需要多少积分解锁。
            locked = []
            for item in resource_items:
                try:
                    points = max(0, int(item.get("unlock_points") or 0))
                except (TypeError, ValueError):
                    points = 0
                if points <= 0 or item.get("is_unlocked"):
                    continue
                label = str(
                    item.get("source_name")
                    or item.get("source")
                    or "该渠道"
                ).strip()
                locked.append(f"{label} 需 {points} 积分")
            if locked:
                unique_locked = list(dict.fromkeys(locked))
                return {
                    "success": False,
                    "message": (
                        "该资源尚未解锁，无法直接转存："
                        + "；".join(unique_locked[:3])
                        + "（解锁后才能取得分享链接）"
                    ),
                }
            return {"success": False, "message": "请填写资源链接或选择网盘路径"}

        subscribe = None
        if subscribe_id > 0:
            with SessionFactory() as db:
                subscribe = SubscribeOper(db=db).get(subscribe_id)
            if not subscribe:
                return {"success": False, "message": "指定订阅不存在"}
            if subscribe.type not in {MediaType.TV.value, MediaType.MOVIE.value}:
                return {"success": False, "message": "仅支持电影或电视剧订阅"}
            # 只有订阅在洗版范围内时才沿用洗版策略；否则普通转存（只补缺集）。
            # 历史上这里无条件注入 manual_upgrade=True，导致洗版开关关闭后
            # Telegram/手动入口仍强制整季重建基线（见 2026-10-30 复盘）。
            if "manual_upgrade" not in (payload or {}):
                payload = {
                    **(payload or {}),
                    "manual_upgrade": self._manual_upgrade_for_subscribe(subscribe),
                }

        offline_download = None
        if self._cloud_drive:
            if self._cloud_drive.supports(CloudDriveCapability.OFFLINE_DOWNLOAD):
                offline_download = self._cloud_drive.require(
                    CloudDriveCapability.OFFLINE_DOWNLOAD
                )
        magnet_links = [
            link for link in links
            if offline_download and offline_download.is_magnet_url(link)
        ]
        magnet_info_by_url = {}
        if magnet_links:
            with ThreadPoolExecutor(
                    max_workers=min(3, len(magnet_links)),
                    thread_name_prefix="cloudsubscribe-magnet-metadata",
            ) as executor:
                results = executor.map(
                    lambda value: offline_download.parse_magnet_link(
                        value, fetch_metadata=True
                    ),
                    magnet_links,
                )
                magnet_info_by_url = dict(zip(magnet_links, results))

        resources = []
        skip_history = bool((payload or {}).get("skip_history"))
        resource_titles = (payload or {}).get("resource_titles") or {}
        title_map = (
            {str(k).strip(): str(v).strip() for k, v in resource_titles.items() if k and v}
            if isinstance(resource_titles, dict) else {}
        )
        resource_meta_by_url = {}
        for r in resource_items:
            values = r.get("url") or r.get("share_url")
            values = values if isinstance(values, (list, tuple, set)) else [values]
            for value in values:
                normalized = str(value or "").strip()
                if normalized:
                    resource_meta_by_url[normalized] = r
                    if r.get("title"):
                        title_map[normalized] = str(r["title"]).strip()

        if cloud_path:
            provider_name = str(getattr(cloud_drive, "name", cloud_provider) or cloud_provider)
            cloud_url = f"cloud://{cloud_provider}{quote(cloud_path, safe='/')}"
            resources.append({
                "url": cloud_url,
                "title": title_map.get(cloud_url) or f"{provider_name}路径 {cloud_path}",
                "resource_type": "cloud",
                "source": "manual",
                "cloud_path": cloud_path,
                "cloud_provider": cloud_provider,
                "unlock_points": 0,
                "skip_history": skip_history,
            })
        invalid_links = []
        for index, link in enumerate(links, start=1):
            metadata = resource_meta_by_url.get(link) or (
                resource_items[index - 1] if index <= len(resource_items) else {}
            )
            if offline_download and offline_download.is_ed2k_url(link):
                resource_type = "ed2k"
                valid = bool(offline_download.parse_ed2k_link(link))
            elif offline_download and offline_download.is_magnet_url(link):
                resource_type = "magnet"
                magnet_info = magnet_info_by_url.get(link)
                valid = bool(
                    magnet_info
                    and (magnet_info.get("metadata") or {}).get("metadata_available")
                )
            else:
                metadata_type = normalize_resource_type(
                    metadata.get("resource_type") or metadata.get("pan_type")
                )
                target_cloud_key = str(
                    (payload or {}).get("target_cloud")
                    or (payload or {}).get("target_provider")
                    or getattr(self._cloud_drive, "key", "115")
                ).strip().lower()
                target_key = target_cloud_key or getattr(self._cloud_drive, "key", "115")
                resource_type = metadata_type or self._manual_resource_type(link, target_key)
                share_service = self._manual_share_service(resource_type)
                if not share_service:
                    source_name = self._manual_resource_name(resource_type)
                    target_name = self._manual_resource_name(target_key)
                    if resource_type != target_key:
                        hint = (
                            f"检测到跨盘转存【{source_name}】资源到【{target_name}】。"
                            f"需要配置【{source_name}】账号凭据以提取源文件，请在插件设置中配置【{source_name}】凭据后重试"
                        )
                    else:
                        hint = f"{source_name}分享源尚未接入或未配置凭据，暂不支持手动转存"
                    invalid_links.append((index, hint))
                    continue
                share_info = share_service.extract_share_info(link)
                valid = self._manual_share_info_valid(resource_type, share_info)
            if not valid:
                reason = (
                    "Magnet 必须能解析出名称或完整文件元数据"
                    if resource_type == "magnet"
                    else (
                        f"无法解析有效的 {self._manual_resource_name(resource_type)}"
                        "分享链接"
                    )
                )
                invalid_links.append((index, reason))
                continue

            # 优先使用真实资源标题，以便 MoviePilot 刮削整理能准确识别集数、压制组与分辨率
            real_title = title_map.get(link)
            if not real_title and resource_type == "magnet" and magnet_info:
                real_title = (magnet_info.get("metadata") or {}).get("name")
            if not real_title:
                canonical_media_name = (media_target or {}).get("title")
                real_title = f"{canonical_media_name} - 资源 {index}" if canonical_media_name else f"手动添加 {index}"

            target_cloud_param = str((payload or {}).get("target_cloud") or "").strip().lower()
            metadata = resource_meta_by_url.get(link) or {}
            resources.append({
                "url": link,
                "title": real_title,
                "resource_type": metadata.get("resource_type") or resource_type,
                "source": metadata.get("source") or "manual",
                "unlock_points": 0,
                "skip_history": skip_history,
                "target_cloud": target_cloud_param,
                "is_cross": bool(target_cloud_param or (payload or {}).get("is_cross")),
                **{
                    key: metadata[key]
                    for key in (
                        "resource_ref", "provider_data", "media_page_url",
                        "is_unlocked", "preview_episodes", "target_season",
                        "target_episodes", "supports_file_preview",
                        "target_file_ids", "target_file_names",
                    )
                    if metadata.get(key) is not None
                },
                **(
                    {"magnet_metadata": magnet_info["metadata"]}
                    if resource_type == "magnet" and magnet_info else {}
                ),
            })
        if invalid_links:
            return {
                "success": False,
                "message": "；".join(
                    f"第 {index} 行资源无效：{reason}"
                    for index, reason in invalid_links
                ),
            }

        order = {value: index for index, value in enumerate(self._resource_type_order)}
        resources.sort(key=lambda item: order.get(item["resource_type"], len(order)))
        # v1.29.7 阶段 1：手动提交走整理漏斗——只有“界面手动提交”
        # （无 discovered_via、非 wait 调用）才入队；工作流/代理提交
        # （wait=True，要拿实际转存数）仍走旧流水线。
        # v1.29.8 阶段 2：TG 进漏斗——阶段 2 开关开且为 TG 项
        # （discovered_via 非空，如 tg:{channel}/{message_id} 或 push）
        # 时也入队；TG 提交恒为 wait=True，入队后不再同步等终态，终态由
        # 漏斗 worker 回写。阶段 1 是漏斗总闸：两条分支都要求阶段 1 开启，
        # worker 驱动条件与离线监控跳过语义不变。
        discovered_via = str((payload or {}).get("discovered_via") or "").strip()
        sync_kwargs = {
            "subscribe_id": subscribe_id or None,
            "manual_resources": resources,
            "manual_target": media_target,
            "manual_upgrade": bool((payload or {}).get("manual_upgrade")),
            # 候选来源标识（如 tg:@频道/消息 id），用于历史记录回溯「谁发现的」
            "discovered_via": discovered_via,
            # 资源本身覆盖的集数（TTG 频道消息里的「E20」「19-20集」「更至28集」）。
            # 空列表 = 不限集，保持原有整季行为。
            "target_episodes": self._positive_ints(
                (payload or {}).get("target_episodes")
            ),
        }
        queue_media = media_target or {
            "title": getattr(subscribe, "name", "") if subscribe else "",
            "media_type": (
                "tv"
                if getattr(subscribe, "type", None) == MediaType.TV.value
                else "movie"
            ),
            "seasons": (
                [int(getattr(subscribe, "season", 1) or 1)]
                if subscribe
                   and getattr(subscribe, "type", None) == MediaType.TV.value
                else []
            ),
        }
        queue_title = str(queue_media.get("title") or "").strip()
        queue_seasons = self._positive_ints(queue_media.get("seasons") or [])
        season_text = (
            " " + "/".join(f"S{value:02d}" for value in queue_seasons)
            if queue_seasons else ""
        )
        queue_label = (
            f"手动添加资源：{queue_title}{season_text}"
            if queue_title else "手动添加资源"
        )
        if wait:
            result: Dict[str, Any] = {}
            future = self._submit_sync_operation(
                {**sync_kwargs, "result": result},
                queue_label,
            )
            future.result()
            data = dict(result.get("data") or {})
            data["resource_count"] = len(resources)
            if media_target:
                data["media"] = dict(media_target)
            result["data"] = data
            return result
        self._submit_sync_operation(
            sync_kwargs,
            queue_label,
        )
        return {
            "success": True,
            "message": (
                f"手动添加任务已提交，共 {len(resources)} 条资源"
                if subscribe_id
                else f"无订阅媒体任务已提交，共 {len(resources)} 条资源"
            ),
            "data": {
                **({"media": dict(media_target)} if media_target else {}),
            },
        }

    def api_vue_transfer_share(
            self,
            payload: Optional[Dict[str, Any]] = None,
            wait: bool = False,
    ) -> dict:
        """链接直达转存（3.8.0）：跳过搜索，把 115 分享链接直接转存到转存目录。

        入参：``{"share_url": 115 分享链接, "target_name": 可选单文件名,
        "save_path": 可选目标目录（默认 115 转存目录）,
        "wait": 是否等终态, "wait_seconds": 有界等待秒数（默认 120，
        钳制 5–600）}``。``share_url`` 也接受 ``url`` 别名。
        出参：``data`` 含 ``task_ids`` / ``status`` / ``target_path`` /
        ``transferred``（已转存名列表）；等终态超时或 ``wait`` 为假时
        ``status`` 为 ``"pending"``，前端轮询 ``GET /tasks``。
        多顶层条目时每条各建一个任务，走已有确认路径（分享转存 +
        find_file 校验），避免裸链接无目标名的确认缺口。转存成功后
        TransferService 的整理钩子自动触发 CSX 整理台。
        """
        payload = payload or {}
        share_url = str(
            payload.get("share_url") or payload.get("url") or ""
        ).strip()
        if not share_url:
            return {"success": False, "message": "缺少分享链接"}
        if not (
                share_url.startswith("http://")
                or share_url.startswith("https://")
        ):
            return {"success": False, "message": "分享链接格式错误"}
        try:
            wait = bool(wait or payload.get("wait"))
        except Exception:  # noqa: BLE001 - wait 解析失败按不等处理
            wait = False
        try:
            wait_seconds = int(payload.get("wait_seconds") or 120)
        except (TypeError, ValueError):
            wait_seconds = 120
        wait_seconds = max(5, min(wait_seconds, 600))
        save_path = str(payload.get("save_path") or "").strip().rstrip("/")
        target_name = str(payload.get("target_name") or "").strip()
        try:
            return self._do_api_vue_transfer_share(
                share_url, save_path, target_name, wait, wait_seconds,
            )
        except Exception as error:  # noqa: BLE001 - 端点异常只返回错误
            logger.error(f"链接直达转存异常：{error}", exc_info=True)
            return {"success": False, "message": f"转存失败：{error}"}

    def _transfer_share_plugin(self):
        """取插件壳（与 _submit_sync_operation 同款取法）。"""
        owner = getattr(self, "_owner", None)
        return getattr(owner, "_plugin", None) or owner

    def _do_api_vue_transfer_share(
            self,
            share_url: str,
            save_path: str,
            target_name: str,
            wait: bool,
            wait_seconds: int,
    ) -> dict:
        plugin = self._transfer_share_plugin()
        service = getattr(plugin, "_transfer_service", None)
        if service is None:
            return {"success": False, "message": "转存服务未就绪"}
        if not save_path:
            save_path = str(
                getattr(service, "_transfer_dir", "") or ""
            ).strip().rstrip("/") or "/Alist/影视/moviepilot/转存"
        # 短时间防重复点击保护（与手动转存同款 TTL 缓存）。
        fingerprint = f"share:{share_url}:{save_path}"
        if fingerprint in _RECENT_MANUAL_SUBMITS:
            return {
                "success": True,
                "message": "转存任务已在处理中，请勿重复点击",
            }
        _RECENT_MANUAL_SUBMITS[fingerprint] = True
        share_getter = getattr(plugin, "_get_115_share_transfer", None)
        share_service = share_getter() if callable(share_getter) else None
        if share_service is None:
            return {"success": False, "message": "115 分享转存服务未就绪"}
        try:
            entries = share_service.list_share_files(share_url, max_depth=1)
        except Exception as error:  # noqa: BLE001 - 解析失败按空分享处理
            logger.warning(f"读取分享内容失败：{error}")
            entries = []
        entries = [
            entry for entry in (entries or [])
            if isinstance(entry, dict) and str(entry.get("name") or "").strip()
        ]
        if not entries:
            return {
                "success": False,
                "message": "无法读取分享内容：链接可能已失效，或是磁力/离线链接（请走订阅搜索转存）",
            }
        task_ids: List[str] = []
        wanted: List[Dict[str, Any]] = []
        for entry in entries:
            name = str(entry.get("name") or "").strip()
            if target_name and len(entries) == 1:
                name = target_name
            file_info = {
                "id": str(entry.get("id") or ""),
                "name": str(entry.get("name") or "").strip(),
                "size": int(entry.get("size") or 0),
                "sha1": str(entry.get("sha1") or ""),
                "md5": str(entry.get("md5") or ""),
            }
            if not file_info["id"]:
                continue
            try:
                task_id = service.create(
                    "115", file_info, share_url=share_url,
                    target_key="115", save_path=save_path,
                    target_name=name,
                )
            except Exception as error:  # noqa: BLE001 - 单条建任务失败记入结果
                wanted.append({
                    "name": name, "status": "failed",
                    "error": f"建任务失败：{error}",
                })
                continue
            if not task_id:
                wanted.append({
                    "name": name, "status": "failed",
                    "error": "建任务未返回任务 ID",
                })
                continue
            task_ids.append(str(task_id))
            wanted.append({"name": name, "task_id": str(task_id)})
        if not task_ids and not wanted:
            return {"success": False, "message": "分享内没有可转存的条目"}
        if not wait:
            return {
                "success": True,
                "message": f"转存任务已提交 {len(task_ids)} 条",
                "data": {
                    "task_ids": task_ids,
                    "status": "pending",
                    "target_path": save_path,
                    "transferred": [],
                },
            }
        deadline = time.time() + wait_seconds
        results: List[Dict[str, Any]] = []
        pending: List[str] = []
        for item in wanted:
            task_id = item.get("task_id") or ""
            if not task_id:
                results.append({
                    "name": item.get("name") or "",
                    "status": "failed",
                    "error": item.get("error") or "",
                })
                continue
            done = None
            while time.time() < deadline:
                try:
                    done = service.get(task_id)
                except Exception:  # noqa: BLE001 - 读任务失败按未完成处理
                    done = None
                if done is None or str(done.get("status") or "") not in service.ACTIVE:
                    break
                time.sleep(0.5)
            if done is None:
                pending.append(task_id)
                results.append({
                    "name": item.get("name") or "",
                    "status": "pending",
                    "task_id": task_id,
                })
                continue
            status = str(done.get("status") or "")
            if status == "success":
                results.append({
                    "name": str(
                        done.get("result_file_name") or item.get("name") or ""
                    ),
                    "status": "success",
                    "method": str(done.get("method") or ""),
                    "target_path": save_path,
                    "size": int(done.get("result_file_size") or 0),
                    "task_id": task_id,
                })
            elif status in service.ACTIVE:
                pending.append(task_id)
                results.append({
                    "name": item.get("name") or "",
                    "status": "pending",
                    "task_id": task_id,
                })
            else:
                results.append({
                    "name": item.get("name") or "",
                    "status": status or "failed",
                    "error": str(
                        done.get("error") or done.get("message") or "转存失败"
                    ),
                    "task_id": task_id,
                })
        transferred = [
            row["name"] for row in results if row.get("status") == "success"
        ]
        if pending:
            return {
                "success": True,
                "message": "转存进行中，可在任务中心查看进度",
                "data": {
                    "task_ids": task_ids,
                    "status": "pending",
                    "target_path": save_path,
                    "transferred": transferred,
                    "results": results,
                },
            }
        ok = bool(transferred) and all(
            row.get("status") == "success" for row in results
        )
        return {
            "success": ok,
            "message": (
                f"已转存 {len(transferred)} 个到 {save_path}"
                if ok else "转存未全部成功"
            ),
            "data": {
                "task_ids": task_ids,
                "status": "success" if ok else "failed",
                "target_path": save_path,
                "transferred": transferred,
                "results": results,
            },
        }

    def api_vue_transfer_quark_shares(
            self, payload: Optional[Dict[str, Any]] = None, wait: bool = False
    ) -> dict:
        """POST /transfer/quark-shares：多分享 Gopeed 拆包选集下载。

        ``download_shares()`` 的生产调用方（Copaw 复审阻断 1）：手动
        一次贴多个夸克分享链接，resolve 全部分享 → 按 tmdbid 合起来
        拆包、每集留最大 → 落盘路径逐个交给现有 ``trigger_mp_organize``
        链入库，不在 downloader 层调 manual_transfer/do_transfer。

        入参：``share_urls``（列表；单个链接也可传 ``share_url`` /
        ``url``）、``tmdbid``（可选）、``wait`` / ``wait_seconds``
        （默认不等，最长 600 秒）。不等时立即返回 started，后台线程
        下完提交整理并通知；等时限时等待下载交接，返回 downloading 或
        pending，成功只认 MP 实际回执。status_only + batch_id 查询持久
        回执，不带 batch_id 时返回最新批次。Gopeed 未启用（downloaders
        的 quark 不是 Gopeed 服务）时直接报错，不回落内置下载器。
        """
        payload = payload or {}
        if payload.get("status_only"):
            try:
                return self._quark_shares_status(self._transfer_share_plugin(), str(payload.get("batch_id") or ""))
            except Exception as error:
                return {"success": False, "message": f"批次状态读取失败：{error}"}
        urls: List[str] = []
        raw_urls = payload.get("share_urls")
        if isinstance(raw_urls, str):
            raw_urls = [raw_urls]
        for raw in list(raw_urls or []) or [
            payload.get("share_url") or payload.get("url") or ""
        ]:
            text = str(raw or "").strip()
            if text and text not in urls:
                urls.append(text)
        if not urls:
            return {"success": False, "message": "缺少分享链接"}
        if len(urls) > 20:
            return {"success": False, "message": "一次最多 20 个分享链接"}
        for url in urls:
            if not (
                    url.startswith("http://") or url.startswith("https://")
            ) or not _is_quark_share_url(url):
                return {
                    "success": False,
                    "message": f"不是夸克分享链接：{url}",
                }
        try:
            tmdbid = int(payload.get("tmdbid") or 0)
        except (TypeError, ValueError):
            tmdbid = 0
        try:
            wait = bool(wait or payload.get("wait"))
        except Exception:  # noqa: BLE001 - wait 解析失败按不等处理
            wait = False
        try:
            wait_seconds = int(payload.get("wait_seconds") or 120)
        except (TypeError, ValueError):
            wait_seconds = 120
        wait_seconds = max(5, min(wait_seconds, 600))
        try:
            return self._do_api_vue_transfer_quark_shares(
                urls, tmdbid, wait, wait_seconds,
            )
        except Exception as error:  # noqa: BLE001 - 端点异常只返回错误
            logger.error(f"夸克多分享下载异常：{error}", exc_info=True)
            return {"success": False, "message": f"下载失败：{error}"}

    def _do_api_vue_transfer_quark_shares(
            self, share_urls: List[str], tmdbid: int, wait: bool, wait_seconds: int,
    ) -> dict:
        from ..services.mp_organize_journal import get_mp_organize_journal

        plugin = self._transfer_share_plugin()
        service = getattr(plugin, "_transfer_service", None)
        if service is None:
            return {"success": False, "message": "转存服务未就绪"}
        getter = getattr(service, "get_downloader", None)
        downloader = getter("quark") if callable(getter) else (
            getattr(service, "_downloaders", {}) or {}
        ).get("quark")
        if not callable(getattr(downloader, "download_shares", None)):
            return {"success": False, "message": "Gopeed 未启用：请先在配置里打开 Gopeed 下载开关，并填好地址与令牌"}
        journal = get_mp_organize_journal(plugin, required=True)
        batch_id, created = journal.begin_batch(share_urls, tmdbid)
        if not created:
            return self._quark_shares_status(plugin, batch_id)
        arm = getattr(plugin, "_update_offline_monitor", None)
        if callable(arm):
            arm(0)
        finished = threading.Event()

        def _run() -> None:
            result, error = {}, ""
            try:
                result = downloader.download_shares(
                    list(share_urls), tmdbid=tmdbid or None,
                    selected_callback=lambda manifest: journal.selected(batch_id, manifest),
                    landed_callback=lambda path, item: journal.landed(batch_id, path),
                )
            except Exception as exc:
                error = str(exc)
                result = getattr(exc, "partial_result", None) or {}
                if getattr(exc, "handoff_blocked", False):
                    result["handoff_blocked"] = True
            try:
                journal.finish_download(batch_id, result if isinstance(result, dict) else {}, error)
                self.recover_mp_organize_journal(plugin)
                outcome = self._quark_shares_status(plugin, batch_id).get("data") or {}
                self._notify_quark_shares(plugin, share_urls, tmdbid, outcome, error, outcome.get("organized") or [])
            except Exception as exc:
                logger.error(f"多分享持久交接失败，保留日志等待恢复：{exc}", exc_info=True)
            finally:
                finished.set()
                if callable(arm):
                    arm(0)

        threading.Thread(target=_run, daemon=True, name="cloudsubscribe-gopeed-shares").start()
        if wait:
            finished.wait(timeout=max(0, wait_seconds))
            return self._quark_shares_status(plugin, batch_id)
        return {"success": True, "message": "多分享下载已开始，等待 MP 实际整理回执",
                "data": {"status": "started", "batch_id": batch_id,
                         "created_at": journal.batch(batch_id)["created_at"],
                         "share_count": len(share_urls), "tmdbid": tmdbid}}


    def _quark_shares_status(self, plugin: Any, batch_id: str = "") -> dict:
        from ..services.mp_organize_journal import get_mp_organize_journal

        journal = get_mp_organize_journal(plugin, required=True)
        batches = sorted(journal.batches(), key=lambda row: row.get("created_at") or 0, reverse=True)
        batch = next((row for row in batches if row["batch_id"] == batch_id), None) if batch_id else next(iter(batches), None)
        if batch is None:
            if batch_id:
                return {"success": False, "message": "未找到多分享下载批次", "data": {"status": "missing", "batch_id": batch_id}}
            return {"success": True, "message": "暂无多分享下载记录", "data": {"status": "empty", "batches": []}}
        rows = []
        for path, item in batch["files"].items():
            record = journal.get_file(path) or item.get("mp_organize") or {}
            row = dict(item)
            row.update(path=path, status=record.get("status") or item.get("status") or "pending")
            if record:
                row["mp_organize"] = record
                row["message"] = record.get("message") or row.get("message") or ""
                row["dest_path"] = record.get("dest_path") or ""
            if batch.get("handoff_blocked") and not record:
                row.update(status="manual_review", message="下载交接日志保存失败，请核查，未提交 MP")
            rows.append(row)
        active = any(row["status"] in {"pending", "submitting", "submitted", "unknown"}
                     or (row["status"] == "success" and row.get("strm_status") not in {"success", "disabled", "failed"}) for row in rows)
        bad = bool(batch.get("failures") or batch.get("error")) or any(
            row["status"] in {"failed", "manual_review", "skipped"} or row.get("strm_status") == "failed" for row in rows)
        if batch["download_status"] == "downloading":
            status = "downloading"
        elif active:
            status = "pending"
        elif batch["download_status"] == "unknown" or batch.get("handoff_blocked") or any(row["status"] == "manual_review" for row in rows):
            status = "manual_review"
        elif rows and not bad and all(row["status"] == "success" for row in rows):
            status = "success"
        else:
            status = "failed"
        data = {"batch_id": batch["batch_id"], "status": status,
                "created_at": batch["created_at"], "share_count": batch["share_count"],
                "tmdbid": batch["tmdbid"], "landed": list(batch["files"]), "organized": rows,
                "failures": batch.get("failures") or [], "error": batch.get("error") or "",
                "unrecognized": batch.get("unrecognized") or [], "specials": batch.get("specials") or []}
        if not batch_id:
            data["batches"] = [{key: item.get(key) for key in ("batch_id", "created_at", "tmdbid", "share_count", "download_status")} for item in batches[:20]]
        message = {"success": "MP 已确认实际整理完成", "failed": "多分享任务存在失败，请查看逐文件结果",
                   "manual_review": "多分享任务需要人工核查，禁止自动重复提交",
                   "pending": "已下载，等待 MP 实际整理回执和 STRM", "downloading": "多分享下载进行中"}[status]
        return {"success": not bad and status not in {"failed", "manual_review"}, "message": message, "data": data}

    def recover_mp_organize_journal(self, plugin: Any = None) -> int:
        """Driven by the registered offline monitor, including after restart."""
        from ..services.mp_organize_journal import get_mp_organize_journal

        plugin = plugin or self._transfer_share_plugin()
        journal = get_mp_organize_journal(plugin)
        if journal is None:
            return 0
        if not _QUARK_SHARES_RECOVERY_LOCK.acquire(blocking=False):
            return journal.pending_count()
        try:
            return self._recover_quark_shares(plugin, journal)
        finally:
            _QUARK_SHARES_RECOVERY_LOCK.release()

    def _recover_quark_shares(self, plugin: Any, journal: Any) -> int:
        journal.reconcile()
        for batch in journal.batches():
            batch_id = batch["batch_id"]
            if batch.get("handoff_blocked") or batch["download_status"] == "downloading":
                continue
            # Recover only a Gopeed completion receipt, never a preallocated file
            # inferred from expected_path and size. This performs no download.
            if batch["download_status"] == "unknown" and not batch.get("recovery_inspected"):
                service = getattr(plugin, "_transfer_service", None)
                getter = getattr(service, "get_downloader", None)
                downloader = getter("quark") if callable(getter) else (
                    getattr(service, "_downloaders", {}) or {}
                ).get("quark")
                recover = getattr(downloader, "recover_completed", None)
                if callable(recover):
                    for item in recover(batch.get("manifest") or []):
                        journal.landed(batch_id, str(item.get("path") or ""))
                journal.mark_download_inspected(batch_id)
                batch = journal.batch(batch_id)
            for path, item in batch["files"].items():
                record = journal.get_file(path)
                if record is None and not item.get("mp_organize") and item.get("status") not in {"failed", "manual_review", "skipped"}:
                    rows = self._organize_quark_shares(plugin, [path], batch["tmdbid"], batch.get("media_type"))
                    if not rows:
                        continue
                    journal.update_batch_file(batch_id, path, **{key: value for key, value in rows[0].items() if key != "path"})
                    record = journal.get_file(path)
                if record and record.get("status") == "success":
                    self._finalize_quark_share_strm(plugin, journal, batch_id, path, record)
        # Subscription handoffs also write intent before MP, so an interrupted
        # pending-queue save can still finish STRM from the actual receipt.
        for record in journal.files():
            if record.get("status") == "success" and record.get("strm_status") not in {"success", "disabled", "failed"}:
                self._finalize_quark_share_strm(plugin, journal, "", record["src_path"], record)
        return journal.pending_count()

    @staticmethod
    def _finalize_quark_share_strm(plugin: Any, journal: Any, batch_id: str, path: str, record: dict) -> None:
        item = journal.batch(batch_id)["files"][path] if batch_id else record
        if record.get("strm_status") in {"success", "disabled", "failed"}:
            if batch_id and item.get("strm_status") != record["strm_status"]:
                journal.update_batch_file(batch_id, path, **{
                    key: record.get(key) for key in ("strm_status", "strm_path", "strm_started_at")
                })
            return
        if item.get("strm_status") in {"success", "disabled", "failed"}:
            return

        def save(**fields):
            journal.update_file(path, record.get("src_storage") or "local", **fields)
            if batch_id:
                journal.update_batch_file(batch_id, path, **fields)

        handler = getattr(plugin, "_sync_handler", None)
        if not getattr(handler, "_strm_generate_enabled", True):
            save(strm_status="disabled")
            return
        dest = PurePosixPath(record["dest_path"])
        try:
            generated = handler._generate_strm(str(dest.parent), dest.name)
        except Exception as error:
            logger.warning(f"MP 整理后 STRM 生成失败：{error}")
            generated = None
        started = item.get("strm_started_at") or time.time()
        state = "success" if generated else ("failed" if time.time() - started > 15 * 60 else "pending")
        save(strm_status=state, strm_path=str(generated) if generated else "", strm_started_at=started)

    def _organize_quark_shares(
            self, plugin: Any, landed: List[str], tmdbid: int,
            media_type: Any = None,
    ) -> List[Dict[str, Any]]:
        """把 download_shares 的落盘路径逐个交给现有 MP 整理链。

        复用 ``trigger_mp_organize``（与 ``_transfer_file_impl`` 的
        download_only 交接同款）；``already_in_library`` 记 skipped，
        接受提交记 submitted，只有实际历史回执才完成。

        媒体身份：``media_type`` 优先用 download_shares 带回的整批
        判定（选集口径，与改名取 TMDB 信息同款）；没带回时按落盘
        文件名解析季集——有集号按剧、无集号按电影。``_build_minimal_
        mediainfo`` 必须有 media_type 才能拼出有效 MediaInfo，只传
        tmdb_id 会走到 no_target_dir（2026-12-08 复审阻断）。
        """
        handler = getattr(plugin, "_sync_handler", None)
        mp_organize = getattr(handler, "mp_organize", None) if handler else None
        trigger = (
            getattr(mp_organize, "trigger_mp_organize", None)
            if mp_organize is not None else None
        )
        organized: List[Dict[str, Any]] = []
        for path in landed or []:
            path = str(path or "").strip()
            if not path:
                continue
            parent, _, name = path.rpartition("/")
            if not parent or not name:
                organized.append({
                    "path": path, "status": "failed",
                    "error": "落盘路径异常",
                })
                continue
            if not callable(trigger):
                organized.append({
                    "path": path, "status": "skipped",
                    "error": "MP 整理触发不可用：文件留在下载目录，请手动整理",
                })
                continue
            mtype, season = self._quark_share_media_type(
                name, media_type
            )
            media: Dict[str, Any] = {"media_type": mtype}
            if tmdbid:
                media["tmdb_id"] = tmdbid
            if mtype == "tv" and season is not None:
                media["season"] = season
            try:
                accepted, info = trigger(parent, name, media=media)
            except Exception as error:  # noqa: BLE001 - 单文件整理失败不拦其余
                accepted, info = False, {
                    "reason": "error", "message": f"MP 整理触发异常：{error}",
                }
            info = info if isinstance(info, dict) else {}
            reason = str(info.get("reason") or "")
            status = str(info.get("status") or "submitted") if accepted else (
                "skipped" if reason == "already_in_library" else "failed"
            )
            organized.append({
                "path": path, "status": status, "reason": reason,
                "message": str(info.get("message") or ("已提交 MP，等待实际整理回执" if accepted else "")),
                "mp_organize": info if accepted else {},
            })
        return organized

    def _quark_share_media_type(
            self, file_name: Any, batch_media_type: Any = None
    ) -> tuple:
        """定一个落盘文件的媒体类型与季号。

        整批判定（download_shares 带回）优先；没有时按文件名解析
        季集：有集号是剧（带季号），无集号是电影。类型总能定出来——
        没类型整理一定走 no_target_dir，宁可按电影兜底也不传空。
        """
        batch = str(batch_media_type or "").strip().lower()
        if batch in ("tv", "电视剧", "电视剧集"):
            batch_type = "tv"
        elif batch in ("movie", "电影"):
            batch_type = "movie"
        else:
            batch_type = None
        season, episodes = self._parse_landed_season_episodes(file_name)
        if batch_type is not None:
            return batch_type, season if batch_type == "tv" else None
        if episodes:
            return "tv", season
        return "movie", None

    def _parse_landed_season_episodes(
            self, file_name: Any
    ) -> tuple:
        """解析落盘文件名的季集（与 mp_organize._parse_file_season_
        episodes 同款注入：domain 唯一入口 + 宿主 MetaInfo + 单文件
        兜底；任一环节不可用就退回空结果，不抛错）。"""
        try:
            from ...domain.episode_parse import parse_season_episode
        except Exception:
            return None, []
        try:
            from app.core.metainfo import MetaInfo

            meta_factory = lambda value, words: MetaInfo(  # noqa: E731
                value, custom_words=words
            )
        except Exception:
            meta_factory = None
        try:
            from ...utils.share_recognize import episode_from_name

            episode_fallback = episode_from_name
        except Exception:
            episode_fallback = None
        try:
            stem = PurePosixPath(str(file_name or "")).stem
            return parse_season_episode(
                stem,
                meta_factory=meta_factory,
                episode_fallback=episode_fallback,
            )
        except Exception:
            return None, []

    def _notify_quark_shares(
            self,
            plugin: Any,
            share_urls: List[str],
            tmdbid: int,
            outcome: Optional[Dict[str, Any]],
            error: str,
            organized: List[Dict[str, Any]],
    ) -> None:
        """多分享下载收尾通知（后台线程跑完才发；发不出只记日志）。"""
        post = getattr(plugin, "post_message", None)
        ntype = getattr(plugin, "_notification_type", None)
        if not callable(post) or ntype is None:
            return
        if error or outcome is None:
            title = "【网盘订阅助手】夸克多分享下载失败"
            text = (
                f"分享 {len(share_urls)} 个"
                + (f"（tmdbid {tmdbid}）" if tmdbid else "")
                + f"\n原因：{error or '未知错误'}"
            )
        else:
            landed = outcome.get("landed") or []
            done_count = sum(
                1 for row in organized if row.get("status") == "success"
            )
            title = "【网盘订阅助手】夸克多分享下载完成"
            text = (
                f"分享 {len(share_urls)} 个"
                + (f"（tmdbid {tmdbid}）" if tmdbid else "")
                + f"\n已下载 {len(landed)} 个，实际整理入库 {done_count} 个；其余请查看任务回执"
            )
            unrecognized = outcome.get("unrecognized") or []
            if unrecognized:
                text += f"\n未识别 {len(unrecognized)} 个，请人工处理"
        try:
            post(mtype=ntype, title=title, text=text)
        except Exception:  # noqa: BLE001 - 通知失败不得影响下载主流程
            logger.debug("夸克多分享下载通知失败", exc_info=True)

    def start_selected_resources(
            self,
            subscribe_id: int,
            resources: list[Dict[str, Any]],
    ) -> dict:
        """将智能体会话缓存中的原始候选直接送入现有同步链。"""
        try:
            subscribe_id = int(subscribe_id or 0)
        except (TypeError, ValueError):
            subscribe_id = 0
        if subscribe_id <= 0:
            return {"success": False, "message": "请选择订阅"}
        with SessionFactory() as db:
            subscribe = SubscribeOper(db=db).get(subscribe_id)
        if not subscribe:
            return {"success": False, "message": "指定订阅不存在"}
        if subscribe.type not in {MediaType.TV.value, MediaType.MOVIE.value}:
            return {"success": False, "message": "仅支持电影或电视剧订阅"}

        selected = []
        for resource in list(resources or [])[:20]:
            item = dict(resource or {})
            resource_type = str(
                item.get("resource_type") or item.get("pan_type") or ""
            ).strip().lower()
            has_direct_url = bool(str(item.get("url") or "").strip())
            can_unlock = bool(
                item.get("need_unlock")
                and item.get("resource_ref")
            )
            if not has_direct_url and not can_unlock:
                continue
            item["resource_type"] = resource_type
            selected.append(item)
        if not selected:
            return {"success": False, "message": "没有可处理的候选资源"}

        self._submit_sync_operation(
            {
                "subscribe_id": subscribe_id,
                "manual_resources": selected,
            },
            f"候选资源处理：{subscribe.name}",
        )
        return {
            "success": True,
            "message": f"已提交 {len(selected)} 个候选资源，开始按现有规则处理",
            "data": {"submitted": len(selected)},
        }
