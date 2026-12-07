"""SyncHandler 离线/终态队列：磁场包、离线提交、待后处理与 STRM 入队。"""

from __future__ import annotations

import copy
import hashlib
import re
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from app.core.context import MediaInfo
from app.db import SessionFactory
from app.db.subscribe_oper import SubscribeOper
from app.schemas.types import MediaType

from ...core.media import legacy_media_ids, list_subscribes_by_tmdb_id, tmdb_id_of
from ...search_core.magnet import extract_magnet_hash
from .utils import extract_ed2k_filename
from app.log import logger


class SyncHandlerOfflineMixin:
    def delete_pending_finalize_tasks(self, pending_keys: Set[str], task_ids: Optional[Set[str]]=None) -> int:
            return self.postprocess.delete_pending_finalize_tasks(pending_keys, task_ids)

    def get_due_offline_task_groups(self, force: bool = False, pending_keys: Optional[Set[str]] = None) -> List[Dict[str, Any]]:
            return self.postprocess.get_due_offline_task_groups(force=force, pending_keys=pending_keys)

    def get_pending_finalize_tasks(self) -> List[Dict[str, Any]]:
            return self.postprocess.get_pending_finalize_tasks()

    def is_offline_task_finalized(self, info_hash: str) -> bool:
            return self.transfer_details.is_offline_task_finalized(info_hash)

    def monitor_offline_strm_tasks(self, force: bool=False, pending_keys: Optional[Set[str]]=None, offline_tasks: Optional[List[Dict[str, Any]]]=None, offline_tasks_valid: Optional[bool]=None) -> Dict[str, int]:
            return self.postprocess.monitor_offline_strm_tasks(force, pending_keys, offline_tasks, offline_tasks_valid)

    def _generate_or_queue_strm(
                self,
                share_url: str,
                cloud_dir: str,
                file_name: str,
                mediainfo: MediaInfo,
                source_sha1: str = "",
                file_size: int = 0,
                subscribe_id: Optional[int] = None,
                success_episodes: Optional[List[int]] = None,
                season: Optional[int] = None,
                notification_episodes: Optional[List[int]] = None,
                sub_key: str = "",
                target_file: Any = None,
                lookup_target: bool = True,
                log_success: bool = True,
                staging_dir: str = "",
                staging_name: str = "",
                upgrade: bool = False,
                upgrade_mode: str = "",
                upgrade_old_cloud_dir: str = "",
                upgrade_old_file_name: str = "",
                upgrade_old_file_id: str = "",
                upgrade_old_size: int = 0,
                subtitles: Optional[List[Dict[str, Any]]] = None,
                transient_target: bool = False,
                target_subscribe: Optional[Dict[str, Any]] = None,
                skip_history: bool = False,
                mp_organize: Optional[Dict[str, Any]] = None,
        ) -> Tuple[Optional[Path], str]:
            # 阶段 C：从已删的旧 strm_ops.py 原样搬入 SyncHandler；
            # 阶段 D：入队经 subscribe/terminal.py（TerminalQueue），strm 新
            # 服务只提供纯生成 generate_strm。方法体逐字未改，只把
            # self._generate_strm 的解析目标从 strm_ops 组件换成本类薄转发。
            strm_path = None
            if not staging_dir:
                strm_path = self._generate_strm(
                    cloud_dir,
                    file_name,
                    target_file=target_file,
                    lookup_target=lookup_target,
                    log_success=log_success,
                )
                self._scrape_metadata(
                    cloud_dir,
                    file_name,
                    mediainfo,
                    season=season,
                    episode=next(iter(notification_episodes or success_episodes or []), None),
                )
            if strm_path:
                return strm_path, ""
            pending_key = self._queue_file_finalize(
                share_url=share_url,
                cloud_dir=cloud_dir,
                file_name=file_name,
                mediainfo=mediainfo,
                source_sha1=source_sha1,
                file_size=file_size,
                subscribe_id=subscribe_id,
                success_episodes=success_episodes,
                season=season,
                notification_episodes=notification_episodes,
                sub_key=sub_key,
                staging_dir=staging_dir,
                staging_name=staging_name,
                upgrade=upgrade,
                upgrade_mode=upgrade_mode,
                upgrade_old_cloud_dir=upgrade_old_cloud_dir,
                upgrade_old_file_name=upgrade_old_file_name,
                upgrade_old_file_id=upgrade_old_file_id,
                upgrade_old_size=upgrade_old_size,
                subtitles=subtitles,
                transient_target=transient_target,
                target_subscribe=target_subscribe,
                skip_history=skip_history,
                mp_organize=mp_organize,
            )
            return None, pending_key

    def _generate_or_queue_strm_batch(
                self,
                items: List[Dict[str, Any]],
                mediainfo: MediaInfo,
                subscribe_id: Optional[int] = None,
                season: Optional[int] = None,
                sub_key: str = "",
                transient_target: bool = False,
                target_subscribe: Optional[Dict[str, Any]] = None,
        ) -> Dict[str, Tuple[Optional[Path], str]]:
            """复用批量重命名缓存生成 STRM，避免逐文件查询115。

            阶段 C：从已删的旧 strm_ops.py 原样搬入 SyncHandler
            （见 _generate_or_queue_strm 的注释）。
            """
            results: Dict[str, Tuple[Optional[Path], str]] = {}
            generated = 0
            queued_items: List[Dict[str, Any]] = []
            ready_items: List[Dict[str, Any]] = []
            organize_enabled = getattr(self, "_organize_after_transfer", True)
            for item in items:
                result_key = str(item["result_key"])
                staging_dir = str(item.get("staging_dir") or "").rstrip("/")
                cloud_dir = str(item.get("cloud_dir") or "").rstrip("/")
                if (
                        not organize_enabled
                        or (staging_dir and staging_dir != cloud_dir)
                ):
                    queued_items.append(item)
                    continue
                cloud_dir = item["cloud_dir"]
                file_name = item["file_name"]
                target_file = self._cloud_query.get_cached_file(
                    cloud_dir, file_name
                )
                strm_path = self._generate_strm(
                    cloud_dir,
                    file_name,
                    target_file=target_file,
                    lookup_target=False,
                    log_success=False,
                )
                ready_items.append(item)
                if strm_path:
                    results[result_key] = (strm_path, "")
                    generated += 1
                else:
                    queued_items.append(item)
            if organize_enabled:
                self._scrape_metadata_batch(ready_items, mediainfo, season=season)
            pending_keys = self._queue_file_finalize_batch(
                queued_items,
                mediainfo,
                subscribe_id=subscribe_id,
                season=season,
                sub_key=sub_key,
                transient_target=transient_target,
                target_subscribe=target_subscribe,
            )
            for item in queued_items:
                result_key = str(item["result_key"])
                results[result_key] = (None, pending_keys.get(result_key, ""))
            if items:
                logger.debug(
                    f"批量文件终态检查完成：即时生成 STRM {generated} 个，"
                    f"待移动或文件就绪 {len(pending_keys)} 个"
                )
            return results

    def stop_pending_finalize_tasks(self, pending_keys: Set[str]) -> int:
            return self.postprocess.stop_pending_finalize_tasks(pending_keys)

    def _is_offline_url(self, url: str) -> bool:
            return bool(
                self._offline_download
                and self._offline_download.is_offline_url(url)
            )

    def _is_magnet_url(self, url: str) -> bool:
            return bool(
                self._offline_download and self._offline_download.is_magnet_url(url)
            )

    @staticmethod
    def _normalize_offline_key(key_or_url: str) -> str:
            """将离线任务/资源链接规范化为全局唯一指纹键，确保黑名单与排重的准确性和唯一性。"""
            text = str(key_or_url or "").strip()
            if not text:
                return ""
            # 1. 磁力链接：提取 xt 中的 info_hash，剔除动态 tracker/dn 参数变体，生成规范化唯一键
            if text.lower().startswith("magnet:?"):
                match = re.search(r"xt=urn:btih:([0-9a-fA-F]{40}|[2-7a-zA-Z]{32})", text, re.I)
                if match:
                    return f"magnet:{match.group(1).upper()}"
            # 2. ED2K 链接：提取 32 位文件哈希
            match_ed2k = re.search(r"ed2k://\|file\|[^|]+\|(\d+)\|([0-9a-fA-F]{32})", text, re.I)
            if match_ed2k:
                return f"ed2k:{match_ed2k.group(2).upper()}"
            # 3. 普通 URL：去除 query 参数与 fragment
            if text.lower().startswith(("http://", "https://", "ftp://")):
                return text.split("#")[0].strip().lower()
            # 4. 其他原生任务 ID 或文本
            return text.upper()

    def _add_offline_blacklist(self, key_or_url: str, reason: str = "") -> None:
            """将失败或超时的离线任务/资源以规范化唯一键加入黑名单（1天TTL）。"""
            if not key_or_url or not hasattr(self, "_offline_blacklist"):
                return
            norm_key = self._normalize_offline_key(key_or_url)
            if not norm_key:
                return
            raw_key = str(key_or_url).strip()
            now = time.time()
            for k in {norm_key, raw_key}:
                if k:
                    self._offline_blacklist[k] = {"reason": reason, "time": now}
            logger.info(f"🚫 离线资源已加入黑名单（1天过期）：{norm_key}，原因：{reason}")

    def _remove_offline_blacklist(self, key_or_url: str) -> None:
            """从黑名单中移除指定的离线任务。"""
            if not key_or_url or not hasattr(self, "_offline_blacklist"):
                return
            norm_key = self._normalize_offline_key(key_or_url)
            raw_key = str(key_or_url).strip()
            for k in (norm_key, raw_key):
                if k:
                    self._offline_blacklist.pop(k, None)

    def _is_offline_blacklisted(self, resource: Optional[Dict[str, Any]] = None, share_url: str = "") -> bool:
            """按规范化唯一键检查离线资源是否在黑名单中，彻底杜绝参数变体漏判。"""
            if not hasattr(self, "_offline_blacklist"):
                return False
            # 1. 检查 share_url
            if share_url:
                norm_key = self._normalize_offline_key(share_url)
                if norm_key in self._offline_blacklist or str(share_url).strip() in self._offline_blacklist:
                    return True
            # 2. 检查 resource 中的链接与任务 ID
            if resource:
                for k in ("url", "link", "share_url"):
                    val = str(resource.get(k) or "").strip()
                    if val:
                        norm_key = self._normalize_offline_key(val)
                        if norm_key in self._offline_blacklist or val in self._offline_blacklist:
                            return True
                task_id = str(resource.get("task_id") or "").strip()
                if task_id and (task_id in self._offline_blacklist or task_id.upper() in self._offline_blacklist):
                    return True
            return False

    def _queue_magnet_package(
                self,
                resource: Dict[str, Any],
                share_url: str,
                subscribe: Any,
                mediainfo: MediaInfo,
                season: Optional[int] = None,
                target_episodes: Optional[List[int]] = None,
                sub_key: str = "",
                upgrade: bool = False,
                upgrade_mode: str = "",
                upgrade_baseline: Optional[Dict[str, Any]] = None,
                transient_target: bool = False,
                submit_queue: Optional[List[Dict[str, Any]]] = None,
        ) -> str:
            """提交离线下载（Magnet/ED2K/直链离线等）到隔离目录；下载完成后再按真实文件树匹配。"""
            magnet_title = self.resource_transfer._prepare_magnet_resource(resource, share_url)
            metadata = resource.get("magnet_metadata") or {}
            title_seasons = self.resource_transfer._magnet_title_seasons(resource)
            if season is not None and title_seasons and int(season) not in title_seasons:
                logger.debug(
                    "离线资源标题预过滤排除，未请求远端内容元数据："
                    f"标题季数={','.join(f'S{value:02d}' for value in sorted(title_seasons))}，"
                    f"目标季数=S{int(season):02d}，标题={magnet_title or share_url}"
                )
                return ""
            if season is None and title_seasons:
                logger.debug(
                    "电影离线资源包含剧集季数，预过滤排除："
                    f"标题季数={','.join(f'S{value:02d}' for value in sorted(title_seasons))}，"
                    f"标题={magnet_title or share_url}"
                )
                return ""
            title_episodes = self.resource_transfer._magnet_title_episodes(
                resource, int(season or 1)
            )
            if season is None and title_episodes:
                logger.debug(
                    "电影离线资源包含剧集集数，预过滤排除："
                    f"标题集数={self._format_episode_ranges(title_episodes)}，"
                    f"标题={magnet_title or share_url}"
                )
                return ""
            preview_episodes = (
                    title_episodes
                    or self.resource_transfer._resource_preview_episodes(resource, int(season or 1))
            )
            target_episode_set = {
                int(value) for value in (target_episodes or []) if int(value) > 0
            }
            if season is not None and target_episode_set and title_episodes:
                confirmed_targets = target_episode_set & title_episodes
                if not confirmed_targets:
                    logger.debug(
                        "离线资源标题预过滤排除，未请求远端内容元数据："
                        f"标题集数={self._format_episode_ranges(title_episodes)}，"
                        f"目标集数={self._format_episode_ranges(target_episode_set)}，"
                        f"标题={magnet_title or share_url}"
                    )
                    return ""
                target_episodes[:] = sorted(confirmed_targets)
                logger.debug(
                    "离线资源标题预过滤命中，跳过远端内容元数据获取："
                    f"标题集数={self._format_episode_ranges(title_episodes)}，"
                    f"目标集数={self._format_episode_ranges(target_episode_set)}，"
                    f"标题={magnet_title or share_url}"
                )
            if (
                    self._is_magnet_url(share_url)
                    and not title_episodes
                    and not preview_episodes
                    and not metadata.get("torrent_files")
            ):
                if season is not None:
                    logger.debug(
                        "Magnet 标题未识别明确集数，开始获取远端内容元数据："
                        f"{magnet_title or share_url}"
                    )
                else:
                    logger.debug(
                        "Magnet 开始获取远端内容元数据："
                        f"{magnet_title or share_url}"
                    )
                magnet_info = self._offline_download.parse_magnet_link(
                    share_url, fetch_metadata=True
                )
                fetched_metadata = (magnet_info or {}).get("metadata") or {}
                if fetched_metadata:
                    metadata = {
                        **metadata,
                        **{
                            key: value for key, value in fetched_metadata.items()
                            if value not in (None, "", [], {})
                        },
                    }
                    resource["magnet_metadata"] = metadata
                    magnet_title = self.resource_transfer._prepare_magnet_resource(resource, share_url)
                    title_seasons = self.resource_transfer._magnet_title_seasons(resource)
                    if (
                            season is not None
                            and title_seasons
                            and int(season) not in title_seasons
                    ):
                        logger.debug(
                            "Magnet 远端内容元数据季数不匹配，已跳过："
                            f"内容季数={','.join(f'S{value:02d}' for value in sorted(title_seasons))}，"
                            f"目标季数=S{int(season):02d}，标题={magnet_title or share_url}"
                        )
                        return ""
                    if season is None and title_seasons:
                        logger.debug(
                            "Magnet 远端内容元数据包含剧集季数，与电影订阅不匹配，已跳过："
                            f"内容季数={','.join(f'S{value:02d}' for value in sorted(title_seasons))}，"
                            f"标题={magnet_title or share_url}"
                        )
                        return ""
                    title_episodes = self.resource_transfer._magnet_title_episodes(
                        resource, int(season or 1)
                    )
                    metadata_preview = metadata.get("preview_episodes") or {}
                    if metadata_preview:
                        resource["preview_episodes"] = metadata_preview
                    preview_episodes = (
                            title_episodes
                            or self.resource_transfer._resource_preview_episodes(
                        resource, int(season or 1)
                    )
                    )
            if (
                    not share_url
                    or not self._get_data
                    or (
                    self._is_magnet_url(share_url)
                    and (
                            (season is not None and not bool(metadata.get("metadata_available")) and not bool(
                                title_episodes) and not bool(preview_episodes))
                            or (season is None and not bool(metadata.get("metadata_available")) and not bool(magnet_title))
                    )
            )
            ):
                logger.debug(
                    "离线资源标题和元数据均未提供可确认内容，已跳过："
                    f"{magnet_title or share_url}"
                )
                return ""
            if season is not None and target_episodes and preview_episodes:
                target_episode_set = {
                    int(value) for value in target_episodes if int(value) > 0
                }
                confirmed_targets = target_episode_set & preview_episodes
                if not confirmed_targets:
                    logger.debug(
                        "离线资源内容确认未覆盖目标集数，已跳过网盘离线下载候选："
                        f"内容集数={self._format_episode_ranges(preview_episodes)}，"
                        f"目标集数={self._format_episode_ranges(target_episode_set)}，"
                        f"标题={magnet_title or share_url}"
                    )
                    return ""
                target_episodes[:] = sorted(confirmed_targets)
            subscribe_id = int(getattr(subscribe, "id", 0) or 0)
            prefix = "magnet" if self._is_magnet_url(share_url) else "ed2k" if self._is_ed2k_url(share_url) else "offline"
            token = extract_magnet_hash(share_url) or hashlib.sha1(share_url.encode("utf-8")).hexdigest()[:16].upper()
            pending_key = f"{prefix}:{token}:{subscribe_id}"
            staging_dir = f"{self._cloud_transfer_path.rstrip('/')}"

            with self._offline_pending_lock:
                pending = self._get_data(self._OFFLINE_PENDING_KEY) or {}
                existing = pending.get(pending_key)
                if existing and existing.get("status") != "submitting":
                    return pending_key
                if season and target_episodes and not upgrade:
                    target_episodes[:] = self._unreserved_episodes(
                        pending,
                        subscribe_id=subscribe_id,
                        season=season,
                        targets=target_episodes,
                        mediainfo=mediainfo,
                        subscribe=subscribe,
                    )
                    if not target_episodes:
                        logger.debug(f"跳过同集重复离线：S{int(season):02d}")
                        return ""

                # 写入占位（In-Flight 状态，防止并发穿透同集提交）
                pending[pending_key] = {
                    "pending_key": pending_key,
                    "task_type": prefix,
                    "status": "submitting",
                    "subscribe_id": subscribe_id,
                    "season": season,
                    "target_episodes": sorted({int(value) for value in (target_episodes or []) if int(value) > 0}),
                    "mediainfo": self._serialize_mediainfo(mediainfo),
                    "target_subscribe": {
                        "tmdbid": tmdb_id_of(subscribe) if subscribe else None,
                        "name": str(getattr(subscribe, "name", "") or ""),
                    } if subscribe else {},
                    "created_at": time.time(),
                }
                self._save_offline_pending(pending)

            submit_context = {
                "pending_key": pending_key,
                "prefix": prefix,
                "share_url": share_url,
                "staging_dir": staging_dir,
                "resource": resource,
                "subscribe": subscribe,
                "mediainfo": mediainfo,
                "subscribe_id": subscribe_id,
                "season": season,
                "target_episodes": list(target_episodes or []),
                "sub_key": sub_key,
                "upgrade": upgrade,
                "upgrade_mode": upgrade_mode,
                "upgrade_baseline": upgrade_baseline,
                "transient_target": transient_target,
            }
            if submit_queue is not None:
                submit_queue.append(submit_context)
                return pending_key
            successful = self._submit_offline_packages([submit_context])
            return pending_key if pending_key in successful else ""

    def _complete_offline_submission(self, context: Dict[str, Any]) -> None:
            """将已由网盘接受的离线任务从提交占位转为正式待下载记录。"""
            pending_key = str(context["pending_key"])
            prefix = str(context["prefix"])
            share_url = str(context["share_url"])
            staging_dir = str(context["staging_dir"])
            resource = context["resource"]
            subscribe = context["subscribe"]
            mediainfo = context["mediainfo"]
            subscribe_id = int(context["subscribe_id"] or 0)
            season = context.get("season")
            target_episodes = list(context.get("target_episodes") or [])
            sub_key = str(context.get("sub_key") or "")
            upgrade = bool(context.get("upgrade"))
            upgrade_mode = str(context.get("upgrade_mode") or "")
            upgrade_baseline = context.get("upgrade_baseline") or {}
            transient_target = bool(context.get("transient_target"))
            now = time.time()
            ed2k_file_name = extract_ed2k_filename(share_url)
            if not ed2k_file_name and isinstance(resource.get("file_list"), list) and resource["file_list"]:
                ed2k_file_name = str(resource["file_list"][0]).strip()
            display_name = str(
                ed2k_file_name
                or (resource.get("magnet_metadata") or {}).get("display_name")
                or resource.get("title") or Path(share_url).name or pending_key
            )
            target_dir = ""
            target_name = ""
            if getattr(self, "_organize_after_transfer", True) and prefix != "magnet" and mediainfo:
                try:
                    if mediainfo.type == MediaType.TV:
                        target_ep = target_episodes[0] if target_episodes and len(target_episodes) == 1 else None
                        if target_ep is not None and season is not None:
                            target_dir, target_name = self.naming._platform_target(
                                self._CLOUD_MEDIA_ROOT, subscribe, mediainfo,
                                display_name, int(season), int(target_ep)
                            )
                    else:
                        target_dir, target_name = self.naming._platform_target(
                            self._CLOUD_MEDIA_ROOT, subscribe, mediainfo,
                            display_name
                        )
                except Exception as target_err:
                    logger.debug(f"计算离线任务目标路径失败，将保留原始目录：{target_err}", exc_info=True)
            if target_name:
                source_suffix = Path(display_name).suffix
                if source_suffix and not target_name.endswith(source_suffix):
                    target_name = f"{Path(target_name).stem}{source_suffix}"

            with self._offline_pending_lock:
                pending = self._get_data(self._OFFLINE_PENDING_KEY) or {}
                pending[pending_key] = {
                    "pending_key": pending_key,
                    "task_type": prefix,
                    "task_id": str(context.get("task_id") or "").strip() or pending_key,
                    "share_url": share_url,
                    "staging_dir": staging_dir,
                    "cloud_dir": target_dir or staging_dir,
                    "file_name": target_name or display_name,
                    "staging_name": display_name,
                    "episode": target_episodes[0] if target_episodes and len(target_episodes) == 1 else None,
                    "created_at": now,
                    # v1.26.0：首次出现时间；重复提交同一 pending_key 时保留旧值，
                    # 不跟着整条记录被覆盖而重置（绝对过期的时钟，见 _build_pending_record）。
                    "first_seen_at": float(
                        (pending.get(pending_key) or {}).get("first_seen_at") or now
                    ),
                    "next_check_at": now + self._OFFLINE_CHECK_DELAYS[0],
                    "check_index": 0,
                    "history_ready": True,
                    "mediainfo": self._serialize_mediainfo(mediainfo),
                    "subscribe_id": subscribe_id,
                    "season": season,
                    "target_episodes": sorted({
                        int(value) for value in (target_episodes or []) if int(value) > 0
                    }),
                    "notification_episodes": sorted({
                        int(value) for value in (target_episodes or []) if int(value) > 0
                    }),
                    "resource": dict(resource),
                    "sub_key": str(sub_key or ""),
                    "upgrade": bool(upgrade),
                    "upgrade_mode": str(upgrade_mode or self._upgrade_mode),
                    "upgrade_baseline": dict(upgrade_baseline or {}),
                    "transient_target": bool(transient_target),
                    "target_subscribe": (
                        self._serialize_pending_target_subscribe(subscribe)
                        if transient_target else {}
                    ),
                }
                self._save_offline_pending(pending)
                pending_count = self.count_offline_monitor_pending(pending)
            self._notify_offline_pending_changed(pending_count)
            logger.info(
                f"离线任务已提交：{pending[pending_key].get('staging_name') or pending[pending_key]['file_name']}"
            )

    def _rollback_offline_submission(self, context: Dict[str, Any]) -> None:
            pending_key = str(context.get("pending_key") or "")
            with self._offline_pending_lock:
                pending = self._get_data(self._OFFLINE_PENDING_KEY) or {}
                if pending_key in pending and pending[pending_key].get("status") == "submitting":
                    pending.pop(pending_key, None)
                    self._save_offline_pending(pending)
            self._add_offline_blacklist(
                str(context.get("share_url") or ""), "提交离线下载失败"
            )

    def _submit_offline_packages(
                self, contexts: List[Dict[str, Any]]
        ) -> set[str]:
            """统一提交网盘离线任务，逐项完成或回滚占位记录。"""
            contexts = [item for item in contexts if item.get("pending_key")]
            if not contexts:
                return set()
            successful_keys: set[str] = set()

            for index, item in enumerate(contexts):
                if index > 0:
                    time.sleep(1.5)
                try:
                    res = self._offline_download.add_offline_download(
                        item["share_url"],
                        item["staging_dir"],
                        target_name=item.get("file_name"),
                    )
                    if res:
                        if isinstance(res, str) and res.lower() != "true":
                            item["task_id"] = res
                        self._complete_offline_submission(item)
                        successful_keys.add(str(item["pending_key"]))
                        # v1.25.0 Issue A：网盘已接受离线下载，转存真正开始，
                        # 补一条开始下载通知（磁力/ED2K 不走入库管线，这里是
                        # 唯一入口；提交失败或回滚的不发）。
                        self._notify_offline_transfer_started(item)
                    else:
                        self._rollback_offline_submission(item)
                except Exception as error:
                    logger.error(f"提交网盘离线下载接口异常：{error}")
                    self._rollback_offline_submission(item)

            return successful_keys

    def _notify_offline_transfer_started(self, item: Dict[str, Any]) -> None:
            """离线任务被网盘接受后补开始下载通知（v1.25.0 Issue A）。

            磁力/ED2K 不走入库管线，``_submit_offline_packages`` 是唯一入口。
            来源随订阅对象下沉（``_do_sync`` 挂的 ``_transfer_source``，
            PT 洗版等非 _do_sync 流程默认按订阅算）。
            """
            notifications = getattr(self, "notifications", None)
            send_started = getattr(
                notifications, "send_transfer_started_notification", None
            )
            if not callable(send_started):
                return
            subscribe = item.get("subscribe")
            season = item.get("season")
            send_started(
                mediainfo=item.get("mediainfo"),
                subscribe=subscribe,
                source=str(getattr(subscribe, "_transfer_source", "") or "subscribe"),
                via=str(getattr(subscribe, "_discovered_via", "") or ""),
                media_type="tv" if season is not None else "movie",
                season=season,
                episodes=list(item.get("target_episodes") or []),
            )

    def _save_offline_pending(self, pending: Dict[str, Dict[str, Any]]) -> None:
            if self._save_data:
                self._save_data(self._OFFLINE_PENDING_KEY, pending)

    def count_offline_monitor_pending(self, pending) -> int:
            """离线监控服务的待终态行数。

            ``pending`` 可为待终态映射（key → item）或待终态行列表
            （``get_pending_finalize_tasks`` 的返回形态）。
            """
            if isinstance(pending, dict):
                items = pending.values()
            else:
                items = pending or []
            return len(list(items))

    def _notify_offline_pending_changed(self, pending_count: int) -> None:
            try:
                if self._offline_pending_changed:
                    self._offline_pending_changed(max(0, int(pending_count or 0)))
            except Exception as error:
                logger.debug(f"更新网盘文件后处理监控状态失败：{error}", exc_info=True)

    @staticmethod
    def _finalize_source_identity(
                source_sha1: str, staging_dir: str, staging_name: str,
                file_size: int,
        ) -> Tuple[str, str]:
            source_hash = re.sub(
                r"[^0-9A-Fa-f]", "", str(source_sha1 or "")
            ).upper()
            if len(source_hash) != 40:
                source_hash = ""
            identity = source_hash or hashlib.sha1(
                "\0".join((
                    str(staging_dir or "/").rstrip("/") or "/",
                    str(staging_name or ""),
                    str(max(0, int(file_size or 0))),
                )).encode("utf-8")
            ).hexdigest().upper()
            return source_hash, identity

    @staticmethod
    def _offline_hash(share_url: str) -> str:
            """从磁力或 ed2k 链接中提取特征 hash，非离线链接返回空字符串。"""
            if not share_url:
                return ""
            url = str(share_url).strip()
            lower = url.lower()
            if lower.startswith("magnet:") or "xt=urn:btih:" in lower:
                return (extract_magnet_hash(url) or "").upper()
            if lower.startswith("ed2k://"):
                parts = url.split("|")
                if len(parts) >= 5 and parts[1].lower() == "file" and parts[4]:
                    return parts[4].upper()
                return hashlib.sha1(url.encode("utf-8")).hexdigest()[:16].upper()
            return ""

    def _pending_identity(
                self,
                share_url: str,
                cloud_dir: str,
                file_name: str,
                source_identity: str,
        ) -> Tuple[str, str, str]:
            """统一计算后处理键，避免单项和批量流程产生不同规则。"""
            info_hash = self._offline_hash(share_url)
            if info_hash:
                return (
                    info_hash,
                    "magnet" if self._is_magnet_url(share_url) else "ed2k",
                    info_hash,
                )
            path_digest = hashlib.sha1(
                f"{str(cloud_dir or '').rstrip('/')}/{file_name}".encode("utf-8")
            ).hexdigest()[:12]
            provider_key = str(
                getattr(self._cloud_drive, "key", "cloud") or "cloud"
            )
            cloud_resource = self.resource_transfer._is_cloud_resource_url(share_url)
            task_type = (
                "cloud"
                if cloud_resource and self.resource_transfer._is_direct_cloud_resource_url(share_url)
                else "cross_cloud"
                if cloud_resource
                else "share"
            )
            return (
                f"{provider_key}:{source_identity}:{path_digest}",
                task_type,
                "",
            )

    @staticmethod
    def _serialize_pending_target_subscribe(subscribe: Any) -> Dict[str, Any]:
            return {
                "name": str(getattr(subscribe, "name", "") or ""),
                "year": getattr(subscribe, "year", None),
                "type": str(getattr(subscribe, "type", "") or ""),
                "tmdbid": tmdb_id_of(subscribe),
                "doubanid": legacy_media_ids(subscribe).get("doubanid"),
                "season": getattr(subscribe, "season", None),
                "start_episode": getattr(subscribe, "start_episode", None),
                "total_episode": getattr(subscribe, "total_episode", None),
                "media_category": getattr(subscribe, "media_category", None),
                "episode_group": getattr(subscribe, "episode_group", None),
                "filter_groups": getattr(subscribe, "filter_groups", None),
                "include": getattr(subscribe, "include", None),
                "exclude": getattr(subscribe, "exclude", None),
                "quality": getattr(subscribe, "quality", None),
                "resolution": getattr(subscribe, "resolution", None),
                "effect": getattr(subscribe, "effect", None),
                "audio_quality": getattr(subscribe, "audio_quality", None),
                "audio_format": getattr(subscribe, "audio_format", None),
                "min_bitrate": getattr(subscribe, "min_bitrate", None),
                "min_bit_depth": getattr(subscribe, "min_bit_depth", None),
                "min_sample_rate": getattr(subscribe, "min_sample_rate", None),
                "custom_words": getattr(subscribe, "custom_words", None),
                "sites": getattr(subscribe, "sites", None),
                "best_version": bool(getattr(subscribe, "best_version", False)),
                "_manual_upgrade": bool(getattr(subscribe, "_manual_upgrade", False)),
            }

    def _build_pending_record(
                self,
                *,
                current: Dict[str, Any],
                pending_key: str,
                task_type: str,
                info_hash: str,
                source_hash: str,
                share_url: str,
                cloud_dir: str,
                file_name: str,
                staging_dir: str,
                staging_name: str,
                file_size: int,
                now: float,
                mediainfo: MediaInfo,
                media_data: Optional[Dict[str, Any]] = None,
                subscribe_id: Optional[int] = None,
                success_episodes: Optional[List[int]] = None,
                notification_episodes: Optional[List[int]] = None,
                season: Optional[int] = None,
                sub_key: str = "",
                transient_target: bool = False,
                target_subscribe: Optional[Dict[str, Any]] = None,
                upgrade: bool = False,
                upgrade_mode: str = "",
                upgrade_old_cloud_dir: str = "",
                upgrade_old_file_name: str = "",
                upgrade_old_file_id: str = "",
                upgrade_old_size: int = 0,
                # v1.29.1：洗版额外旧版本（主旧版本之外）随记录走，删除在后
                # 处理提交后；None 表示调用方没带（沿用旧记录），显式 [] 表示
                # 本轮没有额外旧版本（清掉旧记录的残留）。
                dedup_extra_old_versions: Optional[List[Dict[str, Any]]] = None,
                dedup_new_score: Optional[int] = None,
                dedup_new_size: Optional[int] = None,
                subtitles: Optional[List[Dict[str, Any]]] = None,
                skip_history: bool = False,
                mp_organize: Optional[Dict[str, Any]] = None,
        ) -> Dict[str, Any]:
            """构造单个后处理记录；单项和批量入口共用同一字段规则。"""
            current = current or {}
            # 已有同名后处理记录时，本次登记即一次全新尝试：清掉上一次的失败计数、
            # 死任务标记与进度时间戳。否则用户手动重试会直接继承 finalize_dead
            # 或已耗尽的定位窗口（普通转存仅 120 秒 / 2 次），一进队列就被判失败。
            fresh_attempt = bool(current)
            is_transient_target = bool(
                transient_target or current.get("transient_target")
            )
            success_values = success_episodes or current.get("success_episodes") or []
            notification_values = (
                    notification_episodes
                    or current.get("notification_episodes")
                    or success_values
                    or current.get("success_episodes")
                    or []
            )
            pending_task_id = str(
                info_hash
                or current.get("task_id")
                or (
                    f"subscribe:{int(subscribe_id)}"
                    if subscribe_id
                    else f"media:{sub_key}" if sub_key else ""
                )
            )
            record = {
                **current,
                "pending_key": pending_key,
                "task_type": task_type,
                "task_id": pending_task_id,
                "source_sha1": source_hash,
                "share_url": share_url,
                "cloud_dir": cloud_dir,
                "file_name": file_name,
                "staging_dir": staging_dir,
                "staging_name": staging_name,
                "file_size": int(file_size or current.get("file_size") or 0),
                "upgrade": bool(upgrade or current.get("upgrade")),
                "upgrade_mode": str(
                    upgrade_mode or current.get("upgrade_mode") or self._upgrade_mode
                ),
                "upgrade_old_cloud_dir": str(
                    upgrade_old_cloud_dir
                    or current.get("upgrade_old_cloud_dir")
                    or ""
                ),
                "upgrade_old_file_name": str(
                    upgrade_old_file_name
                    or current.get("upgrade_old_file_name")
                    or ""
                ),
                "upgrade_old_file_id": str(
                    upgrade_old_file_id or current.get("upgrade_old_file_id") or ""
                ),
                "upgrade_old_size": int(
                    upgrade_old_size or current.get("upgrade_old_size") or 0
                ),
                "dedup_extra_old_versions": copy.deepcopy(
                    dedup_extra_old_versions
                    if dedup_extra_old_versions is not None
                    else current.get("dedup_extra_old_versions") or []
                ),
                "dedup_new_score": int(
                    dedup_new_score
                    if dedup_new_score is not None
                    else current.get("dedup_new_score") or 0
                ),
                "dedup_new_size": int(
                    dedup_new_size
                    if dedup_new_size is not None
                    else current.get("dedup_new_size") or 0
                ),
                "created_at": (
                    now if fresh_attempt else float(current.get("created_at") or now)
                ),
                # v1.26.0：首次出现时间，重登记时保留旧值、绝不跟着 fresh_attempt
                # 重置；绝对过期的唯一时钟（见 postprocess._expire_overdue_pending_item）。
                # 老记录没有该字段时取 now（本轮首次出现即为 first_seen）。
                "first_seen_at": float(current.get("first_seen_at") or now),
                "download_completed_at": (
                    0.0 if fresh_attempt
                    else float(current.get("download_completed_at") or 0.0)
                ),
                "moved_at": (
                    0.0 if fresh_attempt else float(current.get("moved_at") or 0.0)
                ),
                "next_check_at": now + self._OFFLINE_CHECK_DELAYS[0],
                "check_index": 0,
                "fail_count": 0,
                "finalize_dead": False,
                # v1.13.3 §4.4：后处理登记时就绪标志默认就是 True（终态不再
                # 等历史记录落盘才置位）；宽限期只为照顾更新前已登记的旧项。
                "history_ready": True,
                "skip_history": bool(skip_history or current.get("skip_history")),
                "mediainfo": (
                    media_data
                    if media_data is not None
                    else self._serialize_mediainfo(mediainfo)
                ),
                "subscribe_id": subscribe_id or current.get("subscribe_id"),
                "success_episodes": sorted(
                    {
                        int(episode)
                        for episode in success_values
                        if int(episode) > 0
                    }
                ),
                "season": (
                    max(1, int(season or current.get("season") or 1))
                    if getattr(mediainfo, "type", None) == MediaType.TV
                    else None
                ),
                "episode": next(iter(notification_episodes or success_episodes or []), None),
                "notification_episodes": sorted(
                    {
                        int(episode)
                        for episode in notification_values
                        if int(episode) > 0
                    }
                ),
                "sub_key": str(sub_key or current.get("sub_key") or ""),
                "transient_target": is_transient_target,
                "target_subscribe": (
                    copy.deepcopy(target_subscribe or current.get("target_subscribe") or {})
                    if is_transient_target else {}
                ),
                "subtitles": copy.deepcopy(
                    subtitles if subtitles is not None else current.get("subtitles") or []
                ),
            }
            # v1.12.6 C：MP 整理身份跟 pending 记录走，供 finalize 轮询 MP
            # 链；重登记时新身份优先、无新身份时沿用旧身份、无身份时不留字段，
            # 老路径行为一字不改。
            record.pop("mp_organize", None)
            mp_organize_value = mp_organize or current.get("mp_organize")
            if isinstance(mp_organize_value, dict) and mp_organize_value:
                record["mp_organize"] = copy.deepcopy(mp_organize_value)
            return record

    def _queue_file_finalize(
                self,
                share_url: str,
                cloud_dir: str,
                file_name: str,
                mediainfo: MediaInfo,
                source_sha1: str = "",
                file_size: int = 0,
                subscribe_id: Optional[int] = None,
                success_episodes: Optional[List[int]] = None,
                season: Optional[int] = None,
                notification_episodes: Optional[List[int]] = None,
                sub_key: str = "",
                staging_dir: str = "",
                staging_name: str = "",
                upgrade: bool = False,
                upgrade_mode: str = "",
                upgrade_old_cloud_dir: str = "",
                upgrade_old_file_name: str = "",
                upgrade_old_file_id: str = "",
                upgrade_old_size: int = 0,
                subtitles: Optional[List[Dict[str, Any]]] = None,
                transient_target: bool = False,
                target_subscribe: Optional[Dict[str, Any]] = None,
                skip_history: bool = False,
                mp_organize: Optional[Dict[str, Any]] = None,
        ) -> str:
            item = {
                "result_key": "single",
                "share_url": share_url,
                "cloud_dir": cloud_dir,
                "file_name": file_name,
                "source_sha1": source_sha1,
                "file_size": file_size,
                "staging_dir": staging_dir,
                "staging_name": staging_name,
                "success_episodes": success_episodes,
                "notification_episodes": notification_episodes,
                "upgrade": upgrade,
                "upgrade_mode": upgrade_mode,
                "upgrade_old_cloud_dir": upgrade_old_cloud_dir,
                "upgrade_old_file_name": upgrade_old_file_name,
                "upgrade_old_file_id": upgrade_old_file_id,
                "upgrade_old_size": upgrade_old_size,
                "subtitles": subtitles or [],
                "skip_history": skip_history,
                "mp_organize": mp_organize,
            }
            result = self._queue_file_finalize_batch(
                items=[item],
                mediainfo=mediainfo,
                subscribe_id=subscribe_id,
                season=season,
                sub_key=sub_key,
                transient_target=transient_target,
                target_subscribe=target_subscribe,
            )
            pending_key = result.get("single", "")
            if pending_key:
                info_hash = self._offline_hash(share_url)
                if info_hash:
                    logger.debug(f"⏳ 已登记离线完成监控：{file_name}")
                else:
                    logger.debug(f"⏳ 文件仍在115系统处理中，已登记重命名与STRM后处理：{file_name}")
            return pending_key

    def _queue_file_finalize_batch(
                self,
                items: List[Dict[str, Any]],
                mediainfo: MediaInfo,
                subscribe_id: Optional[int] = None,
                season: Optional[int] = None,
                sub_key: str = "",
                transient_target: bool = False,
                target_subscribe: Optional[Dict[str, Any]] = None,
        ) -> Dict[str, str]:
            """一次持久化整批未就绪文件，避免逐项读写插件数据。"""
            if not items or not self._get_data:
                return {}
            # 阶段 D：入队经 terminal 队列持久化（状态机 + 终态事件归属）；
            # __new__ 构造未跑 __init__ 时 terminal_queue 不存在，按旧路走。
            terminal_queue = getattr(self, "_terminal_queue", None)
            now = time.time()
            media_data = self._serialize_mediainfo(mediainfo)
            result: Dict[str, str] = {}
            with self._offline_pending_lock:
                pending = self._get_data(self._OFFLINE_PENDING_KEY) or {}
                organize_enabled = getattr(self, "_organize_after_transfer", True)
                for item in items:
                    share_url = item["share_url"]
                    staging_dir = str(
                        item.get("staging_dir") or item.get("cloud_dir") or "/"
                    ).rstrip("/") or "/"
                    staging_name = str(item.get("staging_name") or item.get("file_name") or "")
                    if not organize_enabled:
                        cloud_dir = staging_dir
                        file_name = staging_name
                    else:
                        cloud_dir = item["cloud_dir"]
                        file_name = item["file_name"]
                    source_hash, source_identity = self._finalize_source_identity(
                        item.get("source_sha1") or "",
                        staging_dir,
                        staging_name,
                        item.get("file_size") or 0,
                    )
                    pending_key, task_type, info_hash = self._pending_identity(
                        share_url, cloud_dir, file_name, source_identity
                    )
                    current = pending.get(pending_key) or {}
                    pending[pending_key] = self._build_pending_record(
                        current=current,
                        pending_key=pending_key,
                        task_type=task_type,
                        info_hash=info_hash,
                        source_hash=source_hash,
                        share_url=share_url,
                        cloud_dir=cloud_dir,
                        file_name=file_name,
                        staging_dir=staging_dir,
                        staging_name=staging_name,
                        file_size=item.get("file_size") or 0,
                        now=now,
                        mediainfo=mediainfo,
                        media_data=media_data,
                        subscribe_id=subscribe_id,
                        success_episodes=item.get("success_episodes"),
                        notification_episodes=item.get("notification_episodes"),
                        season=season,
                        sub_key=sub_key,
                        upgrade=bool(item.get("upgrade")),
                        upgrade_mode=item.get("upgrade_mode") or "",
                        upgrade_old_cloud_dir=item.get("upgrade_old_cloud_dir") or "",
                        upgrade_old_file_name=item.get("upgrade_old_file_name") or "",
                        upgrade_old_file_id=item.get("upgrade_old_file_id") or "",
                        upgrade_old_size=item.get("upgrade_old_size") or 0,
                        dedup_extra_old_versions=item.get("dedup_extra_old_versions"),
                        dedup_new_score=item.get("dedup_new_score"),
                        dedup_new_size=item.get("dedup_new_size"),
                        subtitles=item.get("subtitles") or [],
                        transient_target=transient_target,
                        target_subscribe=target_subscribe,
                        skip_history=bool(item.get("skip_history")),
                        mp_organize=item.get("mp_organize"),
                    )
                    # 阶段 D：入队即显式 pending 态（状态机归 terminal 模块；
                    # 记录拼装仍在 _build_pending_record，业务逻辑不动）。
                    if terminal_queue is not None:
                        terminal_queue.stamp_pending(pending[pending_key])
                    result[str(item["result_key"])] = pending_key
                if result:
                    if terminal_queue is not None:
                        terminal_queue.save_pending(pending)
                    else:
                        self._save_offline_pending(pending)
                pending_count = self.count_offline_monitor_pending(pending)
            self._notify_offline_pending_changed(pending_count)
            return result

    def _finish_pending_subscription(
                self,
                item: Dict[str, Any],
                media_data: Dict[str, Any],
                mediainfo: Optional[MediaInfo] = None,
        ) -> None:
            """文件最终就绪后再更新订阅进度并执行完结。"""
            if item.get("transient_target"):
                return
            task_type = str(item.get("task_type") or "share").strip().lower()
            provider_name = str(
                getattr(self._cloud_drive, "name", "网盘") or "网盘"
            )
            completion_source = {
                "share": f"{provider_name}分享转存",
                "cloud": f"{provider_name}路径整理",
                "cross_cloud": f"跨盘转存到{provider_name}后整理",
                "ed2k": "ED2K离线下载",
                "magnet": "Magnet离线下载",
            }.get(task_type, "文件后处理")
            subscribe_id = int(item.get("subscribe_id") or 0)
            episode_values = (
                    item.get("success_episodes")
                    or item.get("notification_episodes")
                    or ([item.get("episode")] if item.get("episode") else [])
            )
            success_episodes = [
                int(episode)
                for episode in episode_values
                if int(episode) > 0
            ]
            if mediainfo is None and media_data:
                try:
                    mediainfo = self._deserialize_mediainfo(media_data)
                except Exception as error:
                    logger.debug(f"后处理订阅进度媒体信息恢复失败：{error}", exc_info=True)
            if not mediainfo or not success_episodes:
                # v1.29.10 热修复（评审 B4 两层结算）：这不是“没事可做”，
                # 而是终态回写丢了完成集数——静默 return 会让订阅在“轮次
                # 已推进”的假完结下结算。记 warning，等人工核对。
                logger.warning(
                    f"后处理订阅进度回写缺完成集数："
                    f"媒体信息={'有' if mediainfo else '无'}，"
                    f"完成集数={success_episodes or '无'}，"
                    f"pending_key={item.get('pending_key') or ''}"
                )
                return
            try:
                subscribe = None
                if subscribe_id:
                    with SessionFactory() as db:
                        subscribe = SubscribeOper(db=db).get(subscribe_id)
                if not subscribe and mediainfo.tmdb_id:
                    season = (
                        max(1, int(item.get("season") or 1))
                        if mediainfo.type == MediaType.TV else None
                    )
                    candidates = list_subscribes_by_tmdb_id(
                        SubscribeOper(), mediainfo.tmdb_id, season
                    )
                    subscribe = next(
                        (
                            candidate for candidate in candidates
                            if str(getattr(candidate, "type", "")) == mediainfo.type.value
                        ),
                        None,
                    )
                    if subscribe:
                        subscribe_id = int(subscribe.id)
                        item["subscribe_id"] = subscribe_id
                        logger.info(
                            f"后处理任务已重新关联订阅：{subscribe.name}，"
                            f"订阅ID={subscribe_id}"
                        )
                if not subscribe:
                    logger.warning(
                        f"后处理完成时未找到对应订阅：订阅ID={subscribe_id or '无'}，"
                        f"TMDB={mediainfo.tmdb_id}，季={item.get('season') or '-'}"
                    )
                    return
                self._subscribe_handler.check_and_finish_subscribe(
                    subscribe=subscribe,
                    mediainfo=mediainfo,
                    success_episodes=success_episodes,
                )
                with SessionFactory() as db:
                    remaining_subscribe = SubscribeOper(db=db).get(subscribe_id)
                if remaining_subscribe:
                    downloaded = {
                        int(episode)
                        for episode in (getattr(remaining_subscribe, "note", None) or [])
                        if str(episode).isdigit()
                    }
                    total_ep = int(
                        getattr(remaining_subscribe, "total_episode", 0) or 0
                    )
                    start_ep = int(
                        getattr(remaining_subscribe, "start_episode", 1) or 1
                    )
                    expected_count = max(0, total_ep - start_ep + 1)
                    completed_count = len({
                        episode for episode in downloaded
                        if start_ep <= episode <= total_ep
                    }) if expected_count else len(downloaded)
                    progress = (
                        int(completed_count * 100 / expected_count)
                        if expected_count else 0
                    )
                    self.metadata._set_task_phase(
                        remaining_subscribe,
                        f"{completion_source}完成，订阅进度 "
                        f"{completed_count}/{expected_count or '-'}",
                        progress,
                    )
                    logger.debug(
                        f"{completion_source}完成后订阅进度已更新："
                        f"{remaining_subscribe.name}，"
                        f"已完成 {completed_count}/{expected_count or '-'}，"
                        f"缺失 {int(getattr(remaining_subscribe, 'lack_episode', 0) or 0)} 集"
                    )
                else:
                    self.metadata._set_task_phase(subscribe, "订阅已完成并移至历史", 100)
                    logger.debug(
                        f"{completion_source}完成后订阅已完结并移至历史："
                        f"{subscribe.name}"
                    )
                sub_key = str(item.get("sub_key") or "")
                should_clear_points = mediainfo.type == MediaType.MOVIE
                if mediainfo.type == MediaType.TV:
                    total_ep = int(getattr(subscribe, "total_episode", 0) or 0)
                    start_ep = int(getattr(subscribe, "start_episode", 1) or 1)
                    if total_ep >= start_ep:
                        expected = set(range(start_ep, total_ep + 1))
                        downloaded = set(getattr(subscribe, "note", None) or [])
                        downloaded.update(success_episodes)
                        should_clear_points = not (expected - downloaded)
                if (
                        should_clear_points
                        and sub_key
                        and hasattr(self._search_handler, "clear_subscription_budgets")
                ):
                    self._search_handler.clear_subscription_budgets(sub_key)
            except Exception as error:
                logger.error(f"文件后处理完成后更新订阅失败：{subscribe_id}，{error}")
