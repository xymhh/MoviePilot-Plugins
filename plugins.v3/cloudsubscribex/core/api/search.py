"""搜索源测试与平台媒体候选查询 API（接口层：只做 MP 入参/出参适配，
搜索整形与探针逻辑在 search_core.api_operations）。"""

import re
import time
from typing import Any, Dict, List, Optional

from app.core.metainfo import MetaInfo
from app.log import logger
from app.schemas import MediaInfo
from app.schemas.types import MediaType

from .page import _platform_image_url
from .source_filter import filter_source_meta_by_enabled
from .title_parse import split_title_season
from ..delegation import OwnerDelegator
from ..cloud import CloudDriveCapability
from ..config import UIConfig
from ..media import apply_media_identity, recognize_media, search_medias
from ..services.subscription import is_cloud_upgrade_subscribe
from ...search_core import SearchCapability
from ...search_core.api_operations import (
    preview_error_message,
    preview_file,
    probe_search_proxy,
    shape_resource_search_items,
    shape_test_search_items,
)
from ...search_core.service import SearchHandler
from ...search_core.hdhive import HDHIVE_DETAIL_RESOURCE_TYPES
from ...search_core.scanner import SearchSourceRegistry
from ...search_core.types import (
    PREVIEW_PROVIDER_KEYS,
    RESOURCE_TYPE_ORDER,
    RESOURCE_TYPE_PRIORITY,
    configured_resource_types,
    normalize_resource_type,
    resource_type_from_url,
    resource_type_name,
)
from ...utils import parse_magnet_metadata
from ...utils.http_client import build_proxy_url


class SearchApi(OwnerDelegator):
    _PROXY_TEST_URL = "https://www.cloudflare.com/cdn-cgi/trace"
    _SEARCH_TEST_DISPLAY_LIMIT = 10
    _TEST_MEDIA_ID_FIELDS = (
        "tmdb_id", "imdb_id", "tvdb_id", "douban_id",
        "bangumi_id", "anilist_id",
    )

    @staticmethod
    def api_vue_test_search_proxy(self, payload: Dict[str, Any]) -> dict:
        """通过 Cloudflare Trace 测试搜索代理出口和请求延迟。"""
        payload = dict(payload or {})
        return probe_search_proxy(
            payload.get("proxy"),
            payload.get("username"),
            payload.get("password"),
        )

    @staticmethod
    def _is_pending_hdhaven(source: str, resource_ref: str, url: str) -> bool:
        """HDHaven 待预览态：给了 resource_ref 但还没拿到真实链接。

        HDHaven 的候选只有 resource_ref（slug），预览时要拿它再调一次
        测试搜索取详情；和“链接无效”是两回事，不能直接按无效拒绝。
        """
        return (
            source == "hdhaven"
            and bool(resource_ref)
            and not url
        )

    def api_vue_preview_search_resource(self, payload: Dict[str, Any]) -> dict:
        """只读获取测试资源的文件列表。"""
        payload = dict(payload or {})
        source = str(payload.get("source") or "").strip().lower()
        provider_data = (
            dict(payload.get("provider_data") or {})
            if isinstance(payload.get("provider_data"), dict) else {}
        )
        juying_resource_id = str(
            provider_data.get("resource_id") or ""
        ).strip()
        resource_type = normalize_resource_type(payload.get("resource_type"))
        url = str(payload.get("url") or "").strip()
        resource_ref = str(payload.get("resource_ref") or "").strip()
        is_unlocked = bool(payload.get("is_unlocked"))
        parent_id = str(payload.get("parent_id") or "").strip()
        pending_resolve = (
            not url
            and (
                bool(juying_resource_id)
                or (
                    bool(payload.get("pending_resolution"))
                    and any(provider_data.get(k) for k in ("kind", "token", "seed_id", "resource_id"))
                )
            )
        )
        valid_hdhive_url = bool(
            url and "\\" not in url
            and resource_type_from_url(url) == resource_type
        )
        pending_hdhive = (
                source == "hdhive"
                and bool(resource_ref)
                and (not url or (is_unlocked and not valid_hdhive_url))
        )
        pending_hdhaven = self._is_pending_hdhaven(source, resource_ref, url)
        if (
                not url and not pending_resolve and not pending_hdhive
                and not pending_hdhaven
        ) or len(url) > 8192:
            return {"success": False, "message": "资源链接无效"}
        if len(parent_id) > 256:
            return {"success": False, "message": "目录标识无效"}
        if pending_resolve and parent_id:
            return {"success": False, "message": "待解析资源不支持目录导航"}
        if pending_hdhive and (
                resource_type not in HDHIVE_DETAIL_RESOURCE_TYPES
                or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", resource_ref)
        ):
            return {"success": False, "message": "HDHive 资源标识或类型无效"}
        try:
            if pending_resolve:
                handler = self._build_test_search_handler(
                    source,
                    self._test_search_config(source, payload.get("config")),
                )
                try:
                    resolve_args = {
                        "resource_id": juying_resource_id or str(provider_data.get("resource_id") or resource_ref).strip(),
                        "token": str(provider_data.get("token") or resource_ref),
                        "password": str(provider_data.get("password") or ""),
                        "resource_type": resource_type,
                        "kind": str(provider_data.get("kind") or ""),
                        "seed_id": str(provider_data.get("seed_id") or ""),
                        "path": str(provider_data.get("path") or ""),
                        "host": str(provider_data.get("host") or ""),
                    }
                    resolved = handler.resolve_source_resource(
                        source, **resolve_args
                    )
                finally:
                    handler.close(release_cache=False)
                url = str(resolved.get("url") or "").strip()
                resource_type = normalize_resource_type(
                    resolved.get("resource_type")
                ) or resource_type
                if not url:
                    raise RuntimeError("资源链接解析失败")
            if pending_hdhive:
                url = ""
                if parent_id:
                    return {
                        "success": False,
                        "message": "HDHive file-list 不支持目录导航",
                    }
                handler = self._build_test_search_handler(
                    "hdhive",
                    self._test_search_config("hdhive", payload.get("config")),
                )
                try:
                    candidate = {
                        "resource_ref": resource_ref,
                        "resource_type": resource_type,
                        "unlock_points": 0,
                        "is_unlocked": is_unlocked,
                        "target_season": payload.get("target_season"),
                        "target_episodes": payload.get("target_episodes"),
                        "supports_file_preview": payload.get(
                            "supports_file_preview"
                        ),
                        "provider_data": dict(
                            payload.get("provider_data") or {}
                        ),
                        "search_label": (
                            "测试已解锁预览" if is_unlocked else "测试只读预览"
                        ),
                    }
                    if is_unlocked:
                        url = handler.unlock_resource(
                            "hdhive", candidate,
                            search_label="测试已解锁预览",
                        )
                    else:
                        preview = handler.preview_resource(
                            "hdhive", candidate
                        )
                finally:
                    handler.close(release_cache=False)
                if is_unlocked:
                    url = str(url or "").strip()
                    if not url:
                        raise RuntimeError("HDHive 已解锁资源页未解析到分享链接")
                else:
                    files = [
                        {
                            **preview_file(item),
                            "can_enter": False,
                        }
                        for item in (preview.get("files") or [])
                    ][:500]
                    return {
                        "success": True,
                        "message": f"只读预览到 {len(files)} 个项目，未执行解锁",
                        "data": {
                            "items": files,
                            "count": len(files),
                            "provider_name": "HDHive",
                            "resource_type": resource_type,
                            "resource_type_name": resource_type_name(
                                resource_type, resource_type.upper()
                            ),
                            "share_url": "",
                            "parent_id": "",
                            "preview_episodes": preview.get("preview_episodes") or {},
                            "covers_target": preview.get("covers_target"),
                            "resource_validate_status": preview.get(
                                "resource_validate_status"
                            ) or "",
                            "resource_validate_message": preview.get(
                                "resource_validate_message"
                            ) or "",
                        },
                    }
            if pending_hdhaven:
                url = ""
                if parent_id:
                    return {
                        "success": False,
                        "message": "HDHaven 预览不支持目录导航",
                    }
                handler = self._build_test_search_handler(
                    "hdhaven",
                    self._test_search_config("hdhaven", payload.get("config")),
                )
                try:
                    candidate = {
                        "resource_ref": resource_ref,
                        "slug": resource_ref,
                        "id": resource_ref,
                        "resource_type": resource_type,
                        "unlock_points": int(payload.get("unlock_points") or 0),
                        "is_unlocked": is_unlocked,
                        "episode_range": str(payload.get("episode_range") or ""),
                        "raw_item": dict(payload.get("raw_item") or {}),
                        "target_season": payload.get("target_season"),
                        "target_episodes": payload.get("target_episodes"),
                        "supports_file_preview": payload.get("supports_file_preview"),
                        "provider_data": dict(payload.get("provider_data") or {}),
                        "search_label": "测试只读预览",
                    }
                    preview = handler.preview_resource(
                        "hdhaven", candidate
                    )
                finally:
                    handler.close(release_cache=False)
                files = [
                    {
                        **preview_file(item),
                        "can_enter": False,
                    }
                    for item in (preview.get("files") or [])
                ][:500]
                file_count = len(files)
                # 预览 403 时文件列表为空，从 episode_range 降级展示集数范围信息
                episode_range_str = str(payload.get("episode_range") or "").strip()
                preview_episodes = preview.get("preview_episodes") or {}
                if file_count:
                    msg = f"只读预览到 {file_count} 个文件，未执行解锁"
                elif episode_range_str:
                    msg = f"资源需先解锁才可预览文件，集数范围：{episode_range_str}"
                else:
                    msg = "资源需先解锁才可预览文件"
                return {
                    "success": True,
                    "message": msg,
                    "data": {
                        "items": files,
                        "count": file_count,
                        "provider_name": "HDHaven",
                        "resource_type": resource_type,
                        "resource_type_name": resource_type_name(
                            resource_type, resource_type.upper()
                        ),
                        "share_url": "",
                        "parent_id": "",
                        "preview_episodes": preview_episodes,
                        "covers_target": preview.get("covers_target"),
                        "resource_validate_status": preview.get(
                            "resource_validate_status"
                        ) or "",
                        "resource_validate_message": preview.get(
                            "resource_validate_message"
                        ) or (f"集数范围：{episode_range_str}" if episode_range_str else ""),
                    },
                }

            if resource_type == "magnet":
                if parent_id:
                    return {"success": False, "message": "磁力链接不支持目录导航"}
                metadata = parse_magnet_metadata(url, fetch_info=True, timeout=12)
                files = [
                    {"name": str(entry.get("path") or entry.get("name") or "未命名文件"),
                     "size": int(entry.get("size") or 0), "is_dir": False}
                    for entry in (metadata.get("torrent_file_entries") or [])
                ]
                if not files:
                    raise RuntimeError(
                        "暂未获取到该磁力链接的 torrent 元数据"
                        f"（Info Hash: {metadata.get('info_hash') or '未知'}；"
                        "元数据地址未返回有效 torrent）"
                    )
                return {
                    "success": True,
                    "message": f"读取到 {len(files)} 个文件",
                    "data": {
                        "items": files, "count": len(files),
                        "provider_name": "",
                        "resource_type": "magnet",
                        "resource_type_name": resource_type_name("magnet"),
                        "share_url": url,
                        "parent_id": "",
                        "info_hash": metadata.get("info_hash"),
                        "display_name": metadata.get("display_name"),
                        "size": metadata.get("size") or 0
                    }
                }

            if "\\" in url or resource_type_from_url(url) != resource_type:
                return {"success": False, "message": "资源链接格式或类型无效"}

            provider_key = PREVIEW_PROVIDER_KEYS.get(resource_type)
            if not provider_key or not self._cloud_drive_registry:
                return {"success": False, "message": "当前资源类型暂不支持内容预览"}
            provider = self._cloud_drive_registry.get(provider_key)
            if not provider or not provider.supports(CloudDriveCapability.SHARE_TRANSFER):
                return {"success": False, "message": "对应网盘未配置或不支持分享预览"}
            service = provider.require(CloudDriveCapability.SHARE_TRANSFER)
            raw_files = service.list_share_directory(url, parent_id=parent_id) or []
            files = [preview_file(item) for item in raw_files][:500]
            return {
                "success": True,
                "message": f"读取到 {len(files)} 个项目",
                "data": {
                    "items": files, "count": len(files),
                    "provider_name": provider.name,
                    "resource_type": resource_type,
                    "resource_type_name": resource_type_name(
                        resource_type, provider.name
                    ),
                    "share_url": url,
                    "parent_id": parent_id,
                }
            }
        except Exception as error:
            message = preview_error_message(error)
            logger.warning(f"测试资源预览失败：{resource_type} - {message}")
            return {"success": False, "message": f"预览失败：{message}"}

    def api_vue_unlock_search_resource(self, payload: Dict[str, Any]) -> dict:
        payload = dict(payload or {})
        source = str(payload.get("source") or "").strip().lower()
        item = payload.get("item") if isinstance(payload.get("item"), dict) else {}
        try:
            points = max(0, int(item.get("unlock_points") or 0))
            free_hdhive_access = (
                    source == "hdhive"
                    and points == 0
                    and bool(item.get("need_access"))
                    and bool(item.get("is_free") or item.get("is_unlocked"))
            )
            zero_point_hdhive_unlock = (
                    source == "hdhive"
                    and points == 0
                    and bool(item.get("need_unlock"))
                    and bool(item.get("is_free"))
            )
            if points <= 0 and not (
                    free_hdhive_access or zero_point_hdhive_unlock
            ):
                return {"success": False, "message": "该资源不需要积分解锁"}
            resource_ref = str(
                item.get("resource_ref") or item.get("id") or ""
            ).strip()
            resource_type = normalize_resource_type(item.get("resource_type"))
            if source == "hdhive" and (
                    not resource_ref
                    or resource_type not in HDHIVE_DETAIL_RESOURCE_TYPES
            ):
                return {"success": False, "message": "HDHive 资源标识或类型无效"}
            handler = self._build_test_search_handler(
                source,
                self._test_search_config(source, payload.get("config")),
                confirmed_unlock_points=points,
            )
            try:
                if not handler.supports(
                        source, SearchCapability.RESOURCE_UNLOCK
                ):
                    return {"success": False, "message": "当前搜索源不支持积分解锁"}
                candidate = dict(item)
                candidate.update({
                    "resource_ref": resource_ref,
                    "resource_type": resource_type,
                    "unlock_points": points,
                    "provider_data": dict(item.get("provider_data") or {}),
                })
                url = handler.unlock_resource(source, candidate)
                deducted_points = (
                    0
                    if free_hdhive_access
                       or bool(item.get("is_unlocked"))
                    else points
                )
            finally:
                handler.close(release_cache=False)
            if not url:
                message = "资源链接获取失败" if free_hdhive_access else "资源解锁失败"
                return {"success": False, "message": message}
            message = "资源链接已获取" if free_hdhive_access else "资源已解锁"
            return {
                "success": True,
                "message": message,
                "data": {
                    "url": url,
                    "deducted_points": deducted_points,
                },
            }
        except Exception as error:
            return {"success": False, "message": f"解锁失败：{error}"}

    def _test_search_config(
            self, source: str, overrides: Any
    ) -> Dict[str, Any]:
        """仅合并当前渠道测试真正需要的配置字段。"""
        base = dict(UIConfig.get_default_config())
        if isinstance(self._applied_config, dict):
            base.update(self._applied_config)
        definition = next(
            (
                item for item in SearchSourceRegistry.get_definitions()
                if item.id == source
            ),
            None,
        )
        allowed = (definition.get_config_keys() if definition else set()) | {
            "resource_type_order", "search_proxy", "search_proxy_username",
            "search_proxy_password",
        }
        if isinstance(overrides, dict):
            base.update({
                key: value for key, value in overrides.items() if key in allowed
            })
        return {key: base.get(key) for key in allowed}

    def _build_test_search_handler(
            self,
            source: str,
            config: Dict[str, Any],
            deadline: Optional[float] = None,
            confirmed_unlock_points: int = 0,
    ):
        """使用当前表单配置创建隔离搜索器，不修改已保存配置或运行中服务。"""
        proxy = build_proxy_url(
            config.get("search_proxy", ""),
            config.get("search_proxy_username", ""),
            config.get("search_proxy_password", ""),
        )
        definition = next(
            (
                item for item in SearchSourceRegistry.get_definitions()
                if item.id == source
            ),
            None,
        )
        if definition is None:
            raise ValueError(f"搜索渠道未注册：{source}")
        resource_type_order = list(
            config.get("resource_type_order")
            or getattr(self, "_resource_type_order", None)
            or RESOURCE_TYPE_ORDER
        )
        pansou_cloud_types = list(
            config.get("pansou_cloud_types")
            or getattr(self, "_pansou_cloud_types", None)
            or resource_type_order
        )

        confirmed_unlock_points = max(0, int(confirmed_unlock_points or 0))
        params = dict(config)
        params.update({
            "pansou_cloud_types": pansou_cloud_types,
            "resource_type_order": resource_type_order,
            "pansou_refresh": False,
            "search_source_order": [source],
            "search_proxy": proxy,
            "search_cache_enabled": False,
            "search_concurrency": 1,
            # P2 第 1 步：洗版判断由调用方以谓词传进来，search_core 不 import 服务层。
            "cloud_upgrade_predicate": lambda subscribe: is_cloud_upgrade_subscribe(
                getattr(self, "_enable_cloud_upgrade", False),
                getattr(self, "_upgrade_subscribe_ids", []),
                subscribe,
            ),
            "should_stop": (
                (lambda: time.monotonic() >= deadline) if deadline else None
            ),
        })
        params.update(definition.build_test_context(config, {
            "proxy": proxy,
            "deadline": deadline,
            "confirmed_unlock_points": confirmed_unlock_points,
        }))

        test_owner = type("SearchTestOwner", (), {})()
        test_owner.get_data = self.get_data
        test_owner.save_data = self.save_data

        handler = SearchHandler(
            plugin=test_owner,
            **params,
        )
        handler.configure_point_storage(self.get_data, self.save_data)
        return handler

    def api_vue_search_tmdb_candidates(self, payload: Dict[str, Any]) -> dict:
        """按标题查询 TMDB 候选；指定电视剧 ID 时同时返回真实季。"""
        payload = dict(payload or {})
        title = str((payload or {}).get("title") or "").strip()
        if not title or len(title) > 100:
            return {"success": False, "message": "请输入 1 到 100 个字符的媒体名称"}
        try:
            requested_tmdb_id = int(payload.get("tmdb_id") or 0)
        except (TypeError, ValueError):
            requested_tmdb_id = 0
        requested_media_type = str(payload.get("media_type") or "").strip().lower()
        try:
            meta = MetaInfo(title)
            candidates = search_medias(
                self.chain,
                meta=meta,
                source="themoviedb",
            ) or []
        except Exception as error:
            logger.warning(f"[{title}][TMDB] 媒体候选查询失败：{error}")
            return {"success": False, "message": f"TMDB 查询失败：{error}"}

        items = []
        # 类型不符的候选先暂存：前端在「没有选中媒体」时默认按电视剧反查，
        # 电影会因此被类型过滤全部挡掉，最后误报「请选择订阅或有效的 TMDB 媒体」
        deferred = []
        seen = set()
        for candidate in candidates:
            candidate_type = getattr(candidate, "type", None)
            media_type = (
                "movie" if candidate_type == MediaType.MOVIE
                else "tv" if candidate_type == MediaType.TV
                else ""
            )
            try:
                tmdb_id = int(getattr(candidate, "tmdb_id", 0) or 0)
            except (TypeError, ValueError):
                tmdb_id = 0
            identity = (media_type, tmdb_id)
            if not media_type or tmdb_id <= 0 or identity in seen:
                continue
            if requested_tmdb_id > 0 and tmdb_id != requested_tmdb_id:
                continue
            seen.add(identity)
            entry = {
                "tmdb_id": tmdb_id,
                "imdb_id": getattr(candidate, "imdb_id", None),
                "tvdb_id": getattr(candidate, "tvdb_id", None),
                "douban_id": getattr(candidate, "douban_id", None),
                "bangumi_id": getattr(candidate, "bangumi_id", None),
                "anilist_id": getattr(candidate, "anilist_id", None),
                "media_type": media_type,
                "media_type_name": "电影" if media_type == "movie" else "电视剧",
                "title": str(getattr(candidate, "title", None) or title),
                "original_title": str(
                    getattr(candidate, "original_title", None) or ""
                ),
                "year": getattr(candidate, "year", None),
                "poster": str(getattr(candidate, "poster_path", None) or ""),
                "poster_url": _platform_image_url(
                    getattr(candidate, "poster_path", None),
                    "w500",
                ),
                "vote_average": getattr(candidate, "vote_average", None),
            }
            if requested_media_type in {"movie", "tv"} and media_type != requested_media_type:
                deferred.append(entry)
                continue
            items.append(entry)
            if len(items) >= 20:
                break
        if not items and deferred:
            # 类型不符但确实存在该媒体 → 放宽类型（优先保留用户所需类型，其余按原相关度）
            logger.info(
                f"[{title}][TMDB] 按 {requested_media_type or '全部'} 未命中，"
                f"放宽类型后命中 {len(deferred)} 个候选"
            )
            items = deferred
        seasons = []
        if len(items) == 1 and items[0]["media_type"] == "tv" and requested_tmdb_id > 0:
            seasons = self._resolve_tmdb_seasons({**payload, **items[0]})
            items[0]["seasons"] = seasons
        return {
            "success": True,
            "message": f"TMDB 找到 {len(items)} 个候选",
            "data": {"items": items, "seasons": seasons},
        }

    def _resolve_tmdb_seasons(self, payload: Dict[str, Any]) -> List[int]:
        """读取指定 TMDB 电视剧的真实季号，排除特别篇。"""
        payload = dict(payload or {})
        try:
            tmdb_id = int(payload.get("tmdb_id") or 0)
        except (TypeError, ValueError):
            tmdb_id = 0
        title = str(payload.get("title") or "").strip()
        if tmdb_id <= 0 or not title:
            return []
        try:
            year = int(payload.get("year")) if str(payload.get("year") or "").strip() else None
        except (TypeError, ValueError):
            year = None
        mediainfo = self._resolve_test_media(
            payload=payload,
            title=title,
            original_title=str(payload.get("original_title") or ""),
            year=year,
            media_type=MediaType.TV,
            tmdb_id=tmdb_id,
            season=None,
        )
        seasons = set()
        raw_seasons = getattr(mediainfo, "seasons", None) or {}
        values = raw_seasons.keys() if isinstance(raw_seasons, dict) else raw_seasons
        for value in values or []:
            if isinstance(value, dict):
                value = value.get("season_number") or value.get("season")
            else:
                value = getattr(value, "season_number", value)
            try:
                season = int(value)
            except (TypeError, ValueError):
                continue
            if season > 0:
                seasons.add(season)
        if not seasons:
            total = int(getattr(mediainfo, "number_of_seasons", 0) or 0)
            seasons.update(range(1, total + 1))
        return sorted(seasons)

    def _resolve_test_media(
            self,
            payload: Dict[str, Any],
            title: str,
            original_title: str,
            year: Optional[int],
            media_type: MediaType,
            tmdb_id: int,
            season: Optional[int],
    ) -> MediaInfo:
        """通过平台识别一次取得测试搜索所需的完整媒体 ID。"""
        meta = MetaInfo(title)
        meta.type = media_type
        meta.year = year
        if season is not None:
            meta.begin_season = season
        try:
            mediainfo = recognize_media(
                self.chain,
                meta=meta,
                mtype=media_type,
                tmdb_id=tmdb_id,
                cache=True,
            )
        except Exception as error:
            logger.debug(f"测试搜索读取平台媒体信息失败，使用页面候选：{error}")
            mediainfo = None
        if not mediainfo:
            mediainfo = MediaInfo(
                type=media_type,
                title=title,
                year=str(year) if year is not None else None,
            )

        mediainfo.type = getattr(mediainfo, "type", None) or media_type
        mediainfo.title = getattr(mediainfo, "title", None) or title
        mediainfo.year = (
                getattr(mediainfo, "year", None)
                or (str(year) if year is not None else None)
        )
        mediainfo.tmdb_id = getattr(mediainfo, "tmdb_id", None) or tmdb_id
        apply_media_identity(mediainfo, "themoviedb", tmdb_id)
        mediainfo.original_title = (
                getattr(mediainfo, "original_title", None) or original_title
        )
        for media_field in self._TEST_MEDIA_ID_FIELDS:
            if getattr(mediainfo, media_field, None) not in (None, ""):
                continue
            value = payload.get(media_field)
            if value not in (None, ""):
                setattr(mediainfo, media_field, value)

        return mediainfo

    def api_vue_test_search_source(self, payload: Dict[str, Any]) -> dict:
        """使用页面输入执行隔离的单来源搜索，不触发下载、转存或历史写入。"""
        payload = dict(payload or {})
        source = str(payload.get("source") or "").strip().lower()
        source_names = {
            definition.id: definition.name
            for definition in SearchSourceRegistry.get_definitions()
        }
        if source not in source_names:
            return {"success": False, "message": "不支持的搜索渠道"}
        title = str(payload.get("title") or "").strip()
        if not title or len(title) > 100:
            return {"success": False, "message": "请输入 1 到 100 个字符的媒体名称"}
        tmdb_id_value = str(payload.get("tmdb_id") or "").strip()
        try:
            tmdb_id = int(tmdb_id_value)
        except (TypeError, ValueError):
            return {"success": False, "message": "请先选择 TMDB 媒体条目"}
        if not 1 <= tmdb_id <= 999999999:
            return {"success": False, "message": "请先选择 TMDB 媒体条目"}
        media_type_value = str(payload.get("media_type") or "tv").strip().lower()
        if media_type_value not in {"movie", "tv"}:
            return {"success": False, "message": "媒体类型仅支持电影或电视剧"}
        media_type = MediaType.MOVIE if media_type_value == "movie" else MediaType.TV
        try:
            year = int(payload.get("year")) if str(payload.get("year") or "").strip() else None
        except (TypeError, ValueError):
            return {"success": False, "message": "年份必须是整数"}
        if year is not None and not 1900 <= year <= 2100:
            return {"success": False, "message": "年份必须在 1900 到 2100 之间"}
        try:
            season = int(payload.get("season") or 1) if media_type == MediaType.TV else None
        except (TypeError, ValueError):
            return {"success": False, "message": "季号必须是整数"}
        if season is not None and not 1 <= season <= 999:
            return {"success": False, "message": "季号必须在 1 到 999 之间"}
        config = self._test_search_config(source, payload.get("config"))
        original_title = str(payload.get("original_title") or "").strip()[:200]
        mediainfo = self._resolve_test_media(
            payload=payload,
            title=title,
            original_title=original_title,
            year=year,
            media_type=media_type,
            tmdb_id=tmdb_id,
            season=season,
        )
        media_ids = {
            field: getattr(mediainfo, field, None)
            for field in self._TEST_MEDIA_ID_FIELDS
            if getattr(mediainfo, field, None) not in (None, "")
        }

        test_started = time.monotonic()

        def run_test() -> list:
            handler = None
            try:
                handler = self._build_test_search_handler(
                    source, config
                )
                source_result_limit = handler.test_source_result_limit()
                results = handler.test_source(
                    source=source,
                    mediainfo=mediainfo,
                    media_type=media_type,
                    season=season,
                )
                return results, source_result_limit
            finally:
                if handler:
                    try:
                        handler.close(release_cache=False)
                    except Exception as close_error:
                        logger.debug(
                            f"[{source.upper()}] 测试搜索器关闭失败：{close_error}"
                        , exc_info=True)

        try:
            results, source_result_limit = run_test()
        except Exception as error:
            logger.warning(
                f"[{title}{f' S{season:02d}' if season else ''}]"
                f"[{source.upper()}] 渠道测试失败：{error}"
            )
            return {
                "success": False,
                "message": f"{source_names[source]} 测试失败：{error}",
                "data": {
                    "source": source,
                    "elapsed_seconds": round(time.monotonic() - test_started, 2),
                },
            }
        items, resource_type_counts, total_result_count, displayed_result_count = (
            shape_test_search_items(
                results, source, source_names, self._SEARCH_TEST_DISPLAY_LIMIT
            )
        )
        return {
            "success": True,
            "message": f"{source_names[source]} 测试完成，找到 {total_result_count} 个候选",
            "data": {
                "source": source,
                "source_name": source_names[source],
                "media_ids": media_ids,
                "media": (
                    f"{getattr(mediainfo, 'title', None) or title}"
                    + (
                        f" ({getattr(mediainfo, 'year', None)})"
                        if getattr(mediainfo, "year", None) else ""
                    )
                    + (f" S{season:02d}" if season else "")
                ),
                "count": total_result_count,
                "displayed_count": displayed_result_count,
                "result_limit": source_result_limit,
                "display_limit": self._SEARCH_TEST_DISPLAY_LIMIT,
                "elapsed_seconds": round(time.monotonic() - test_started, 2),
                "items": items,
                "merged_by_type": {
                    resource_type: [item for item in items if item.get("resource_type") == resource_type]
                    for resource_type in resource_type_counts
                },
                "resource_types": [
                    {
                        "value": resource_type,
                        "title": resource_type_name(
                            resource_type, resource_type.upper() or "未知"
                        ),
                        "count": count,
                    }
                    for resource_type, count in sorted(
                        resource_type_counts.items(),
                        key=lambda pair: (
                            RESOURCE_TYPE_PRIORITY.get(pair[0], 99),
                            pair[0],
                        ),
                    )
                ],
            },
        }

    def api_vue_resource_search_resources(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """为网盘资源详情页并发检索所有可用的搜索渠道（无需在设置中手动开启即可自动搜索）。"""
        data = payload or {}
        title = str(data.get("title") or "").strip()
        if not title:
            return {"success": False, "message": "媒体标题不能为空", "data": {"items": [], "sources": []}}
        title, title_season = split_title_season(title)

        original_title = str(data.get("original_title") or "").strip()
        year = str(data.get("year") or "").strip()
        media_type_str = str(data.get("media_type") or "movie").strip().lower()
        media_type = MediaType.TV if media_type_str in {"tv", "television", "teleplay"} else MediaType.MOVIE
        season = data.get("season")
        if season is not None:
            try:
                season = int(season)
            except (ValueError, TypeError):
                season = None
        if season is None and title_season is not None:
            season = title_season

        mediainfo = MediaInfo()
        mediainfo.title = title
        mediainfo.type = media_type
        if original_title:
            mediainfo.original_title = original_title
        if year:
            mediainfo.year = str(year)
        if data.get("tmdb_id"):
            mediainfo.tmdb_id = data.get("tmdb_id")
        if data.get("imdb_id"):
            mediainfo.imdb_id = data.get("imdb_id")
        if data.get("tvdb_id"):
            mediainfo.tvdb_id = data.get("tvdb_id")
        if data.get("douban_id"):
            mediainfo.douban_id = data.get("douban_id")
        if data.get("bangumi_id"):
            mediainfo.bangumi_id = data.get("bangumi_id")
        if data.get("anilist_id"):
            mediainfo.anilist_id = data.get("anilist_id")
        if data.get("anidb_id"):
            mediainfo.anidb_id = data.get("anidb_id")

        # 资源页可能来自豆瓣、Bangumi、AniList 等非 TMDB 榜单；统一交由
        # MoviePilot 媒体识别链补齐 TMDB、IMDb、TVDB 及来源辅助 ID。
        identity_source = str(data.get("media_source") or "").strip().lower()
        if identity_source == "tmdb":
            identity_source = "themoviedb"
        identity_id = data.get("media_id")
        identity_fields = {
            "themoviedb": "tmdb_id",
            "douban": "douban_id",
            "bangumi": "bangumi_id",
            "anilist": "anilist_id",
            "imdb": "imdb_id",
            "tvdb": "tvdb_id",
        }
        if identity_source and not identity_id:
            identity_id = data.get(identity_fields.get(identity_source, ""))
        elif not identity_source:
            for source_name, field_name in (
                    ("themoviedb", "tmdb_id"),
                    ("douban", "douban_id"),
                    ("bangumi", "bangumi_id"),
                    ("anilist", "anilist_id"),
                    ("imdb", "imdb_id"),
                    ("tvdb", "tvdb_id"),
            ):
                value = data.get(field_name)
                if value not in (None, "", 0, "0"):
                    identity_source = source_name
                    identity_id = value
                    break
        if identity_source and identity_id:
            apply_media_identity(mediainfo, identity_source, identity_id)
            if any(
                    not getattr(mediainfo, field, None)
                    for field in (
                            "tmdb_id", "imdb_id", "tvdb_id", "douban_id",
                            "bangumi_id", "anilist_id",
                    )
            ):
                try:
                    meta = MetaInfo(title)
                    meta.type = media_type
                    meta.year = year or None
                    recognized = recognize_media(
                        self.chain,
                        meta=meta,
                        mtype=media_type,
                        media_source=identity_source,
                        media_id=str(identity_id),
                        cache=True,
                    )
                except Exception as error:
                    logger.debug(f"资源搜索补充媒体身份失败：{error}")
                    recognized = None
                if recognized:
                    for field in (
                            "tmdb_id", "imdb_id", "tvdb_id", "douban_id",
                            "bangumi_id", "anilist_id", "anidb_id",
                    ):
                        value = getattr(recognized, field, None)
                        if value and not getattr(mediainfo, field, None):
                            setattr(mediainfo, field, value)

        handler = getattr(self, "_search_handler", None)
        if not handler:
            return {"success": False, "message": "搜索服务未就绪", "data": {"items": [], "sources": []}}

        available_channels_meta = handler.get_available_sources_meta(
            mediainfo=mediainfo, media_type=media_type
        )
        if not available_channels_meta:
            logger.warning("[网盘资源嗅探] 当前无可用的已注册搜索渠道")
            return {"success": True, "message": "暂无可用搜索渠道",
                    "data": {"items": [], "sources": [], "available_sources": [],
                             "enabled_sources": []}}

        registered_sources = [s["key"] for s in available_channels_meta]
        source_display_names = {s["key"]: s["name"] for s in available_channels_meta}

        # 网盘资源页沿用上游口径：所有已注册渠道都展示、都能搜（前端按渠道分 Tab）。
        # 只有追更列表抽屉（enabled_only=true）才只查后台「搜索渠道优先级」里启用的渠道。
        get_enabled = getattr(handler, "get_enabled_sources", None)
        enabled_sources = (
            [str(key).lower() for key in (get_enabled(media_type) or [])]
            if callable(get_enabled) else []
        )
        enabled_channels_meta = filter_source_meta_by_enabled(
            available_channels_meta, enabled_sources
        )
        if bool(data.get("enabled_only")):
            if not enabled_sources:
                logger.warning("[网盘资源嗅探] 后台未启用任何搜索渠道")
                return {
                    "success": True,
                    "message": "后台未启用搜索渠道，请先在插件设置里选择渠道",
                    "data": {"items": [], "sources": [], "available_sources": [],
                             "enabled_sources": []},
                }
            if not enabled_channels_meta:
                logger.warning(
                    "[网盘资源嗅探] 后台启用的搜索渠道均不可用："
                    f"{', '.join(enabled_sources)}"
                )
                return {
                    "success": True,
                    "message": "后台启用的搜索渠道当前不可用，请检查渠道账户配置",
                    "data": {"items": [], "sources": [], "available_sources": [],
                             "enabled_sources": []},
                }
            available_channels_meta = enabled_channels_meta
            registered_sources = [s["key"] for s in available_channels_meta]
            source_display_names = {
                s["key"]: s["name"] for s in available_channels_meta
            }

        req_source = str(data.get("source") or "").strip().lower()
        force_refresh = bool(data.get("force") or data.get("force_refresh"))
        if req_source:
            if req_source not in registered_sources:
                logger.warning(f"[网盘资源嗅探] 请求的搜索渠道 [{req_source}] 未就绪或未注册")
                return {
                    "success": True,
                    "message": f"渠道 {source_display_names.get(req_source, req_source)} 暂不可用",
                    "data": {"items": [], "sources": [], "available_sources": available_channels_meta,
                              "enabled_sources": enabled_channels_meta},
                }
            sources_to_search = [req_source]
        else:
            sources_to_search = registered_sources


        logger.debug(
            f"🔍 [网盘资源嗅探] 开始检索媒体《{title}》"
            f"（类型: {media_type.value}, 年份: {year or '未知'}, TMDB: {mediainfo.tmdb_id or '无'}, 豆瓣: {mediainfo.douban_id or '无'}），"
            f"目标渠道: {sources_to_search}，模式={'强制刷新' if force_refresh else '优先缓存'}"
        )

        started = time.monotonic()
        try:
            source_results = handler.search_sources(
                sources=sources_to_search,
                mediainfo=mediainfo,
                media_type=media_type,
                season=season,
                apply_platform_rules=False,  # 发现页展示全量候选，不走严苛的订阅自动下载规则过滤
                force_refresh=force_refresh,
                result_limit=50,
            )
        except Exception as error:
            logger.error(f"❌ [网盘资源嗅探] 渠道搜索发生异常：{error}", exc_info=True)
            source_results = {}

        allowed_resource_types = set(configured_resource_types(
            getattr(handler, "_resource_type_order_config", None)
            or getattr(self, "_resource_type_order", ())
        ))
        all_items, resource_types_list = shape_resource_search_items(
            source_results, allowed_resource_types, source_display_names
        )
        elapsed = round(time.monotonic() - started, 2)

        # 构造当前系统可用且支持的目标网盘列表供跨盘转存选择
        available_drives = []
        registry = getattr(self, "_cloud_drive_registry", None)
        if registry:
            for drive in registry.available():
                if getattr(drive, "key", "") not in {"baidu", "xunlei"}:
                    available_drives.append({
                        "key": drive.key,
                        "name": drive.name,
                    })
        if not available_drives:
            main_key = getattr(getattr(self, "_cloud_drive", None), "key", "115")
            main_name = getattr(getattr(self, "_cloud_drive", None), "name", "115网盘")
            available_drives.append({"key": main_key, "name": main_name})

        return {
            "success": True,
            "message": (
                f"共检索到 {len(all_items)} 条候选资源"
                f"（渠道：{'、'.join(source_display_names.get(s, s) for s in sources_to_search)}"
                f"｜耗时 {elapsed}s）"
            ),
            "data": {
                "items": all_items,
                "sources": sources_to_search,
                "available_sources": available_channels_meta,
                "enabled_sources": enabled_channels_meta,
                "resource_types": resource_types_list,
                "available_drives": available_drives,
                "main_cloud_drive": getattr(getattr(self, "_cloud_drive", None), "key", "115"),
                "elapsed": elapsed,
            },
        }
