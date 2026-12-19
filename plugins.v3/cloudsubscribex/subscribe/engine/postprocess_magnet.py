"""PostprocessService：磁力包终态、离线就绪轮询与 MP 整理状态收敛。"""

from __future__ import annotations

import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict, List, Optional, Tuple

from app.db import SessionFactory
from app.db.subscribe_oper import SubscribeOper
from app.log import logger
from app.schemas.types import MediaType

from ...library.mp_organize import PLUGIN_TRIGGER_DOWNLOADER
from .postprocess_types import PostprocessBatchContext
from .utils import normalize_season
from ...search_core.subs_filter import anime_file_candidates
from ...utils import MediaFileParser


class PostprocessMagnetMixin:
    def _poll_offline_ready(
                self, item: Dict[str, Any], pending_key: str, ctx: PostprocessBatchContext
        ) -> Tuple[Optional[Dict[str, Any]], bool]:
            """统一检查网盘离线任务就绪状态。"""
            task_id = str(item.get("task_id") or "").strip().upper()
            task = ctx.task_map.get(task_id) if task_id else None

            # 1. 任务明确失败
            if task and bool(task.get("failed")):
                reason = f"离线下载失败：{task.get('status_text') or '任务错误'}"
                self._add_offline_blacklist(item.get("share_url") or pending_key, reason)
                self._cleanup_failed_offline_task(item, reason)
                self._abort_single_item(item, pending_key, reason, ctx)
                return task, False

            # 2. 检查完成状态（网盘暂存目录已有文件 或 任务标记完成）
            staging_dir = str(item.get("staging_dir") or item.get("cloud_dir") or "/")
            directory_valid, file_index = self._cloud_directory_snapshot(
                staging_dir, ctx.directory_snapshots
            )
            task_done = bool(
                (directory_valid and file_index)
                or item.get("moved_at")
                or (task and task.get("completed"))
            )

            if task_done:
                item.setdefault("download_completed_at", ctx.now)
                return task, True

            # 3. 未完成：判断超时或调度重试
            created_at = float(item.get("created_at") or ctx.now)
            timeout_mins = max(1, int(getattr(self, "_OFFLINE_TIMEOUT", 1800) // 60))
            if ctx.now - created_at >= self._OFFLINE_TIMEOUT:
                reason = f"离线下载超过 {timeout_mins} 分钟未完成，已退出"
                self._add_offline_blacklist(item.get("share_url") or pending_key, reason)
                self._cleanup_failed_offline_task(item, reason)
                self._abort_single_item(item, pending_key, reason, ctx)
                return task, False

            self._schedule_finalize_retry(item, ctx.now)
            retry_at = float(item.get("next_check_at") or ctx.now)
            retry_minutes = max(1, int(max(0, retry_at - ctx.now) + 59) // 60)
            self._update_postprocess_progress(
                item, pending_key, "locate", f"等待离线下载完成（将在 {retry_minutes} 分钟后复查）"
            )
            return task, False

    def _finalize_magnet_due_item(
                self,
                item: Dict[str, Any],
                pending_key: str,
                ctx: PostprocessBatchContext,
                task: Optional[Dict[str, Any]],
        ) -> None:
            """整理 Magnet 下载文件包。"""
            self._update_postprocess_progress(
                item, pending_key, "organize", "整理 Magnet 下载文件"
            )
            finalized = self._finalize_magnet_package(
                item, pending_key, subscribe_cache=ctx.subscribe_cache, offline_task=task
            )
            if finalized is None:
                if not self._finalize_failure(item, pending_key):
                    self._schedule_finalize_retry(item, ctx.now)
                return
            ctx.pending.pop(pending_key, None)
            ctx.committed_keys.add(pending_key)
            task_id = self._postprocess_task_id(item)
            if task_id and self._postprocess_task_update:
                self._postprocess_task_update(
                    task_id,
                    _pending_key=pending_key,
                    file_completed=True,
                    postprocess_active=False,
                    postprocess_detail="Magnet 任务完成",
                )
            if finalized:
                self._update_postprocess_progress(
                    item, pending_key, "commit", "登记文件和通知结果"
                )
                ctx.finalized_details.extend(finalized)
                ctx.notification_contexts.append((item, pending_key))
                ctx.completed += len(finalized)
                self._log_episode_telemetry(item, pending_key, "成功", getattr(ctx, "now", None))
            else:
                self._add_offline_blacklist(
                    item.get("share_url") or pending_key,
                    "Magnet 下载完成但未匹配到目标媒体文件",
                )
                ctx.failed += 1
                self._log_episode_telemetry(item, pending_key, "失败", getattr(ctx, "now", None))

    def _poll_mp_organize_state(
                self,
                item: Dict[str, Any],
                pending_key: str,
                mp_organize: Dict[str, Any],
                ctx: PostprocessBatchContext,
        ) -> Tuple[str, Optional[Any], str]:
            """轮询 MP 整理并处理等待态。

            :return: (action, found_file, dest_parent)；action 为 retry（已调度
                复查，调用方直接返回）、abort（已 abort，调用方直接返回）、
                located（dest 文件已找到，调用方继续成功分支）、dest_missed
                （历史成功但 dest 查无文件：found_file 为 MP 历史 dest 完整路径
                字符串、dest_parent 为其父目录，供调用方模糊定位/直接结算，
                不再无限复查——见 v1.26.0 _commit_mp_organize_success）。
            """
            from ...core.services.mp_organize_tracker import (
                MP_ORGANIZE_GRACE_SECONDS,
                MP_ORGANIZE_WAIT_TIMEOUT_SECONDS,
            )

            tracker = self._mp_organize_tracker()
            if mp_organize.get("transfer_type") == "move":
                from ...core.services.mp_organize_journal import get_mp_organize_journal

                try:
                    journal = get_mp_organize_journal(self._owner, required=True)
                    saved = journal.get_file(mp_organize["src_path"])
                    if not saved or any(saved.get(key) != mp_organize.get(key) for key in (
                        "journal_id", "source_identity", "history_baseline", "transfer_type", "target_storage"
                    )):
                        raise ValueError("移动登记身份不符")
                    state, detail, dest_path = tracker.poll(saved)
                except Exception as error:
                    logger.warning(f"读取移动登记失败：{error}")
                    state, detail, dest_path = "unavailable", "移动登记待核查", None
            else:
                state, detail, dest_path = tracker.poll(mp_organize)
            triggered_at = float(
                mp_organize.get("triggered_at")
                or item.get("download_completed_at")
                or item.get("created_at")
                or ctx.now
            )
            age = ctx.now - triggered_at
            expired = age > MP_ORGANIZE_WAIT_TIMEOUT_SECONDS
            if state == "succeeded" and not str(dest_path or "").strip():
                state, detail = "missing", "MP 整理回执缺少目标路径"
            if state not in {"succeeded", "failed", "manual_review", "queued", "running", "missing", "unavailable"}:
                state, detail = "unavailable", "MP 整理状态无法识别"
            if state == "failed":
                text = f"MP 整理失败：{detail or '未记录原因'}"
            elif state == "manual_review":
                text = detail or "MP 整理待人工复核"
            elif state != "succeeded" and expired and not (
                    state == "running" and tracker.is_running_in_queue(mp_organize)
            ):
                text = f"MP 整理超时，结果未知：{detail or '未取得整理回执'}"
            elif state == "missing" and age >= MP_ORGANIZE_GRACE_SECONDS:
                text = f"MP 整理结果未知：{detail or '尚无整理回执'}"
            else:
                text = ""
            if (item.get("mp_organize_review") in {"failed", "manual_review"}
                    and state in {"missing", "unavailable"}):
                # 后端短暂失联也不能清掉已经确认的失败或人工复核原因。
                item["next_check_at"] = ctx.now + 900
                return ("retry", None, "")
            if text:
                # 通用 abort 会删本地原片并加入下载重试。此处仅复查原身份，
                # 不重放 MP 请求；即使后续队列消失也保留明确失败原因。
                if item.get("mp_organize_review") != "failed" or state == "failed":
                    item["mp_organize_review"] = "failed" if state == "failed" else "manual_review"
                    item["mp_organize_status_text"] = f"{text}，保留原片，等待复核"
                self._update_postprocess_progress(
                    item, pending_key, "organize", item["mp_organize_status_text"]
                )
                item["next_check_at"] = ctx.now + 900
                return ("retry", None, "")
            if item.pop("mp_organize_review", None):
                item.pop("mp_organize_status_text", None)
            if state in {"queued", "running", "unavailable"}:
                if state == "unavailable":
                    text = "MP 整理链不可用，等待恢复"
                else:
                    text = "MP 整理排队中" if state == "queued" else "MP 整理进行中"
                self._update_postprocess_progress(item, pending_key, "organize", text)
                self._track_mp_organize_stall(item, mp_organize, state, ctx.now)
                self._schedule_finalize_retry(item, ctx.now)
                return ("retry", None, "")
            if state == "succeeded":
                # v1.28.2：记下这次成功是不是插件自己触发的（终态补发
                # 通知的判定信号）。读 MP 整理历史最新成功行的 downloader：
                # 等于触发标记 → 插件这次触发（background=True），MP 一定
                # 会发入库通知，插件不补发；不等于 → 外部提交（MP 前台
                # 手动整理等），MP 不会发，插件补发；读不到 / 读失败 → 未
                # 知，保守跳过（不补发）。读失败绝不能打断 finalize。
                # 注意：此后两条返回路径（located / dest_missed）都走到
                # _commit_single_item，标记要记在它们之前。
                try:
                    row_found, row_downloader = tracker.get_success_downloader(
                        mp_organize
                    )
                    if not row_found:
                        item["mp_organize_success_from_plugin_trigger"] = None
                    else:
                        item["mp_organize_success_from_plugin_trigger"] = bool(
                            row_downloader == PLUGIN_TRIGGER_DOWNLOADER
                        )
                except Exception as error:
                    logger.debug(f"记录 MP 整理触发来源失败：{error}")
                    item["mp_organize_success_from_plugin_trigger"] = None
                found = None
                if dest_path:
                    found = self._locate_cloud_file_by_dest(dest_path, ctx)
                if found is not None:
                    item["moved_at"] = ctx.now
                    ctx.moved_files[pending_key] = found
                    # Phase 3a 第 11 项：MP 整理已按 MP 自己的格式改名，
                    # 实际落盘名以 MP 历史的 dest 文件名为准——把 pending
                    # 项的文件名反向同步成 dest 的真实值，后续 STRM/字幕/
                    # 终态都用它，不再用插件自己算的目标名去定位。
                    # 注意只同步文件名，不动 cloud_dir：cloud_dir 是 STRM
                    # 落点与终态记录的媒体库目录，dest 父目录可能是 /转存/
                    # 下的嵌套路径（S01E234 回归用例），同步过去会把 STRM
                    # 写错地方。
                    actual_name = str(getattr(found, "name", "") or "").strip()
                    if actual_name:
                        item["file_name"] = actual_name
                    return ("located", found, str(Path(str(dest_path)).parent))
                # v1.26.0：历史成功但 dest 查无文件时，把 dest 完整路径与父目录
                # 一并返回，调用方先做模糊定位、仍找不到时以 MP 历史为准直接结算，
                # 不再无限复查（见 _organize_and_finalize_single_item）。
                return (
                    "dest_missed",
                    dest_path or None,
                    str(Path(str(dest_path)).parent) if dest_path else "",
                )
            # 未知态：当作等待处理，只复查、不计失败。
            self._schedule_finalize_retry(item, ctx.now)
            return ("retry", None, "")

    def _finalize_magnet_package(
                self,
                item: Dict[str, Any],
                pending_key: str,
                subscribe_cache: Optional[Dict[int, Any]] = None,
                offline_task: Optional[Dict[str, Any]] = None,
        ) -> Optional[List[Dict[str, Any]]]:
            """读取完成后的真实文件树，只移动实际匹配的媒体文件。"""
            mediainfo, media_data = self._owner.transfer_details._restore_pending_media_context(item, pending_key)
            if not mediainfo:
                self._cleanup_failed_offline_task(item, "媒体元数据不存在")
                return []
            subscribe_id = int(item.get("subscribe_id") or 0)
            if subscribe_cache is not None:
                subscribe = subscribe_cache.get(subscribe_id)
            elif subscribe_id:
                with SessionFactory() as db:
                    subscribe = SubscribeOper(db=db).get(subscribe_id)
            else:
                subscribe = None
            if not subscribe and (item.get("transient_target") or subscribe_id <= 0):
                target_data = dict(item.get("target_subscribe") or {})
                for attr in (
                        "quality", "resolution", "effect", "include", "exclude",
                        "audio_quality", "audio_format", "min_bitrate", "min_bit_depth",
                        "min_sample_rate", "filter", "filter_groups", "sites", "custom_words",
                ):
                    target_data.setdefault(attr, None)
                target_data.setdefault("id", subscribe_id or -1)
                target_data.setdefault("name", getattr(mediainfo, "title", "未命名媒体"))
                target_data.setdefault("year", getattr(mediainfo, "year", None))
                target_data.setdefault("season", item.get("season"))
                subscribe = SimpleNamespace(**target_data)
                subscribe.to_dict = lambda: dict(subscribe.__dict__)
            if not subscribe:
                self._cleanup_failed_offline_task(item, "订阅已不存在")
                self._write_terminal_state(
                    item, pending_key, "失败", "Magnet 下载完成时订阅已不存在"
                )
                return []

            task_files_func = getattr(self._cloud_query, "list_offline_task_files", None)
            files = []
            if callable(task_files_func) and offline_task:
                try:
                    files = task_files_func(offline_task, item.get("staging_dir") or item.get("cloud_dir") or "/")
                except Exception as e:
                    logger.debug(f"精准定位离线任务文件异常，回退扫描：{e}", exc_info=True)
            if not files:
                # Phase 3a 第 5 项：递归树列目录走唯一原语
                # _locate_cloud_files_in_tree（与 _locate_cloud_file 的
                # 递归策略同一实现；失败返回 []，不抛）。
                files = self._locate_cloud_files_in_tree(
                    item.get("staging_dir") or "/"
                )
            if not files and item.get("cloud_dir") and item.get("cloud_dir") != item.get("staging_dir"):
                files = self._locate_cloud_files_in_tree(item.get("cloud_dir"))
            video_files = [
                file_item for file_item in files
                if MediaFileParser.is_video(str(file_item.get("name") or ""))
            ]
            if not video_files:
                recovered = self._try_recover_magnet_from_destination(
                    item, pending_key, mediainfo, subscribe
                )
                if recovered is not None:
                    return recovered
                logger.debug(f"Magnet 已完成但真实文件树尚未就绪：{item.get('file_name')}")
                return None

            def directory_snapshot(cloud_dir: str) -> Tuple[bool, Dict[str, Any]]:
                return self._cloud_directory_snapshot(cloud_dir)

            matched: List[Tuple[Optional[int], Any, int]] = []
            season = item.get("season")
            if mediainfo.type == MediaType.TV:
                target_episodes = []
                for value in item.get("target_episodes") or []:
                    try:
                        episode = int(str(value or "0"))
                    except ValueError:
                        continue
                    if episode > 0:
                        target_episodes.append(episode)
                resource = item.get("resource") or {}
                if resource.get("source") in {"mikan", "animegarden"}:
                    candidates = anime_file_candidates(
                        video_files,
                        resource.get("title") or "",
                        normalize_season(season),
                        target_episodes,
                    )
                    episode_files = {
                        episode: self._search_handler.select_file_candidate(files, mediainfo, subscribe)
                        for episode, files in candidates.items()
                    }
                else:
                    episode_files = self._owner.file_matching._match_episode_files(
                        video_files,
                        mediainfo,
                        subscribe,
                        normalize_season(season),
                        target_episodes,
                    )
                matched = [
                    (episode, episode_files[episode][0], episode_files[episode][1])
                    for episode in target_episodes
                    if episode_files.get(episode, (None, 0))[0]
                ]
            else:
                movie_file, movie_score = self._owner.file_matching._match_movie_file(
                    video_files, mediainfo, subscribe
                )
                if movie_file:
                    matched = [(None, movie_file, movie_score)]

            if not matched:
                reason = "Magnet 下载完成，但真实文件名未匹配当前订阅"
                logger.debug(f"{reason}：{item.get('file_name')}")
                self._cleanup_failed_offline_task(item, reason)
                self._write_terminal_state(item, pending_key, "失败", reason)
                return []

            history_records = []
            details = []
            success_episodes = []
            resource = item.get("resource") or {}
            share_url = str(item.get("share_url") or "")
            upgrade_baseline = item.get("upgrade_baseline") or {}
            for episode, source_file, current_score in matched:
                source_name = str(source_file.get("name") or "")
                baseline_key = str(episode) if episode else "movie"
                old_baseline = upgrade_baseline.get(baseline_key) or {}
                is_upgrade = bool(old_baseline)
                source_size = self._owner.upgrade_rule_scoring._resource_size_bytes(source_file.get("size"))
                if is_upgrade:
                    should_upgrade, reason = self._owner.upgrade_rule_scoring._should_upgrade_candidate(
                        int(old_baseline.get("score") or 0),
                        current_score,
                        int(old_baseline.get("size") or 0),
                        source_size,
                        old_file_name=str(old_baseline.get("file_name") or ""),
                        subscribe=subscribe,
                        mediainfo=mediainfo,
                        season=season,
                        episode=episode,
                    )
                    if not should_upgrade:
                        label = f"E{int(episode):02d}" if episode else mediainfo.title
                        logger.debug(f"Magnet 下载后洗版候选跳过 {label}：{reason}")
                        continue
                cloud_dir, target_name = self._owner.naming._platform_target(
                    self._CLOUD_MEDIA_ROOT,
                    subscribe,
                    mediainfo,
                    source_name,
                    season=max(1, int(season or 1)) if episode else None,
                    episode=episode,
                )
                source_suffix = Path(source_name).suffix
                if source_suffix and not target_name.endswith(source_suffix):
                    target_name = f"{Path(target_name).stem}{source_suffix}"
                mode = str(item.get("upgrade_mode") or self._upgrade_mode)
                replace_item = None
                if is_upgrade and mode == "coexist":
                    target_name = self._owner.upgrade_rule_scoring._coexist_target_name(
                        target_name, source_name, source_size, source_file.get("sha1") or ""
                    )
                if is_upgrade and mode != "coexist":
                    old_dir = str(old_baseline.get("cloud_dir") or "").strip()
                    old_name = str(old_baseline.get("file_name") or "").strip()
                    old_file_id = str(old_baseline.get("file_id") or "").strip()
                    if not old_dir or not old_name:
                        old_dir, old_name = self._owner.naming._platform_target(
                            self._CLOUD_MEDIA_ROOT,
                            subscribe,
                            mediainfo,
                            old_name or source_name,
                            season=max(1, int(season or 1)) if episode else None,
                            episode=episode,
                        )
                    if not old_file_id:
                        old_file = self._cloud_query.get_cached_file(old_dir, old_name)
                        old_file_id = str(getattr(old_file, "id", "") or "")
                    replace_item = {
                        **item,
                        "cloud_dir": cloud_dir,
                        "file_name": target_name,
                        "upgrade_old_cloud_dir": old_dir,
                        "upgrade_old_file_name": old_name,
                        "upgrade_old_file_id": old_file_id,
                    }
                    source_dir = str(
                        (getattr(source_file, "native", None) or {}).get("_cloud_dir")
                        or item.get("cloud_dir") or "/"
                    ).rstrip("/") or "/"
                    moved = self._replace_upgrade_file(
                        replace_item,
                        f"{pending_key}:{baseline_key}",
                        source_file,
                        source_dir,
                        target_name,
                        time.time(),
                        directory_snapshot,
                    )
                else:
                    moved = self._cloud_mutations.move_file(
                        source_file, cloud_dir, target_name
                    )
                if not moved:
                    continue
                if not self._finalize_magnet_single_output(
                        cloud_dir=cloud_dir,
                        target_name=target_name,
                        target_file=moved,
                        mediainfo=mediainfo,
                        subscribe=subscribe,
                        season=season,
                        episode=episode,
                        is_upgrade=is_upgrade,
                        mode=mode,
                        replace_item=replace_item if (is_upgrade and mode != "coexist") else None,
                        directory_snapshot=directory_snapshot,
                ):
                    continue

                if episode:
                    success_episodes.append(int(episode))
                else:
                    success_episodes.append(1)
                episode_fields = (
                    {"season": int(season or 1), "episode": int(episode)}
                    if episode else {}
                )
                record = self._owner.transfer_details._build_transfer_history_item(
                    mediainfo=mediainfo,
                    subscribe=subscribe,
                    status="成功",
                    share_url=share_url,
                    file_name=target_name,
                    source_file_name=source_name,
                    cloud_dir=cloud_dir,
                    resource=resource,
                    file_size=source_size,
                    source_sha1=str(source_file.get("sha1") or ""),
                    rule_score=current_score,
                    upgrade=is_upgrade,
                    **episode_fields,
                )
                history_records.append(record)
                # v1.29.1：Magnet 洗版本来没有 notification_kind（下游默认按
                # 普通转存通知），处置既是 replace 就按统一派生走洗版；主旧版
                # 已删（upgrade_old_deleted）才记 replaced_from。Magnet 主旧版
                # 的删除本就在 finalize 时（移入新文件 + 生成 STRM 后），时序不动。
                replaced_from = []
                if (
                        is_upgrade and mode != "coexist"
                        and replace_item and replace_item.get("upgrade_old_deleted")
                ):
                    replaced_from = [{
                        "file_id": str(replace_item.get("upgrade_old_file_id") or ""),
                        "cloud_dir": str(replace_item.get("upgrade_old_cloud_dir") or ""),
                        "file_name": str(replace_item.get("upgrade_old_file_name") or ""),
                        "file_size": int(old_baseline.get("size") or 0),
                    }]
                detail = {
                    "type": record["type"],
                    "title": mediainfo.title,
                    "year": mediainfo.year,
                    "image": mediainfo.get_poster_image(),
                    "file_name": target_name,
                    "notification_kind": self._owner.transfer_details._derive_notification_kind(
                        is_upgrade=is_upgrade, replaced_from=replaced_from,
                    ),
                    "replaced_from": replaced_from,
                }
                if episode:
                    detail.update({"season": int(season or 1), "episodes": [int(episode)]})
                details.append(detail)

            if history_records:
                apply_landed = getattr(
                    self._owner.landed_verify, "apply_landed_verification_to_records", None
                )
                if callable(apply_landed):
                    apply_landed(subscribe, mediainfo, season, history_records)
            details = self._persist_magnet_finalized_outputs(
                item=item,
                pending_key=pending_key,
                mediainfo=mediainfo,
                media_data=media_data,
                history_records=history_records,
                details=details,
                success_episodes=success_episodes,
            )
            if details:
                logger.info(
                    f"Magnet 下载后文件匹配完成：移动 {len(history_records)} 个文件，"
                    f"未匹配内容保留在隔离目录"
                )
            return details

    def _finalize_magnet_single_output(
                self,
                cloud_dir: str,
                target_name: str,
                target_file: Any,
                mediainfo: Any,
                subscribe: Any,
                season: Optional[int],
                episode: Optional[int],
                is_upgrade: bool = False,
                mode: str = "",
                replace_item: Optional[Dict[str, Any]] = None,
                directory_snapshot: Optional[Any] = None,
        ) -> bool:
            """完成 Magnet 单个匹配文件的元数据刮削、STRM 生成与媒体服务器通知。"""
            self._scrape_metadata(
                cloud_dir,
                target_name,
                mediainfo,
                season=season,
                episode=episode,
            )
            strm_path = None
            if self._strm_generate_enabled and self._strm_generator and self._local_resource_path:
                strm_path = self._owner._generate_strm(
                    cloud_dir, target_name, target_file=target_file, lookup_target=False
                )
                if strm_path:
                    if is_upgrade and mode != "coexist" and replace_item and directory_snapshot:
                        if not self._delete_upgrade_old_file(replace_item, directory_snapshot):
                            logger.debug(f"Magnet 洗版旧文件删除失败：{target_name}")
                            return False
                        self._delete_upgrade_old_strm(replace_item, replacement_path=strm_path)
                    self._media_server_notifier.notify(
                        path=strm_path, mediainfo=mediainfo, file_name=target_name
                    )
            elif self._local_resource_path:
                if is_upgrade and mode != "coexist" and replace_item and directory_snapshot:
                    if not self._delete_upgrade_old_file(replace_item, directory_snapshot):
                        logger.debug(f"Magnet 洗版旧文件删除失败：{target_name}")
                        return False
                    self._delete_upgrade_old_strm(replace_item)
                notify_path = self._owner.naming._resolve_resource_season_dir(
                    self._local_resource_path,
                    subscribe,
                    mediainfo,
                    max(1, int(season or 1)),
                )
                if notify_path:
                    self._media_server_notifier.notify(
                        path=notify_path, mediainfo=mediainfo, file_name=target_name
                    )
            return True

    def _persist_magnet_finalized_outputs(
                self,
                item: Dict[str, Any],
                pending_key: str,
                mediainfo: Any,
                media_data: Optional[Dict[str, Any]],
                history_records: List[Dict[str, Any]],
                details: List[Dict[str, Any]],
                success_episodes: List[int],
        ) -> Optional[List[Dict[str, Any]]]:
            """统一结算 Magnet 匹配或自愈产生的订阅状态并返回详情（v1.13.3：
            成功不再写插件 history——终态只走 _write_terminal_state，失败才进
            重试索引；跨盘成功但落盘自检未通过写一条修复行）。"""
            if not history_records:
                return None
            if any(not record.get("skip_history") for record in history_records):
                self._write_terminal_state(item, pending_key, "成功")
            item["success_episodes"] = (
                [] if item.get("transient_target") else success_episodes
            )
            item["notification_episodes"] = (
                success_episodes if mediainfo.type == MediaType.TV else []
            )
            if media_data is not None and not item.get("transient_target"):
                self._finish_pending_subscription(
                    item, media_data, mediainfo=mediainfo
                )
            return details

    def _try_recover_magnet_from_destination(
                self,
                item: Dict[str, Any],
                pending_key: str,
                mediainfo: Any,
                subscribe: Any,
        ) -> Optional[List[Dict[str, Any]]]:
            """当离线暂存目录文件为空时，检查目标媒体库是否已存在匹配文件（自愈机制）。"""
            season = item.get("season")
            episodes = []
            if mediainfo.type == MediaType.TV:
                for value in item.get("target_episodes") or []:
                    try:
                        ep = int(str(value or "0"))
                        if ep > 0:
                            episodes.append(ep)
                    except ValueError:
                        continue
                if not episodes:
                    return None
            else:
                episodes = [None]

            recovered_files = []
            for ep in episodes:
                cloud_dir, target_name = self._owner.naming._platform_target(
                    self._CLOUD_MEDIA_ROOT,
                    subscribe,
                    mediainfo,
                    item.get("file_name") or mediainfo.title,
                    season=max(1, int(season or 1)) if ep else None,
                    episode=ep,
                )
                if not cloud_dir or not target_name:
                    return None
                dest_file = self._cloud_query.get_cached_file(cloud_dir, target_name)
                if not dest_file:
                    lookup = self._cloud_directories.resolve_directory(cloud_dir)
                    if lookup.checked and lookup.directory_id is not None:
                        listing = self._cloud_directories.list_directory(lookup.directory_id)
                        if listing.checked:
                            dest_file = next(
                                (f for f in listing.files if f.name == target_name or (
                                        MediaFileParser.is_video(f.name) and (
                                    f"E{ep:02d}" in f.name.upper() if ep else True
                                )
                                )),
                                None
                            )
                if not dest_file:
                    return None
                recovered_files.append((ep, dest_file, cloud_dir, dest_file.name or target_name))

            if not recovered_files:
                return None

            logger.debug(f"离线任务自愈成功：{item.get('file_name')}")
            history_records = []
            details = []
            success_episodes = []
            share_url = str(item.get("share_url") or "")
            resource = item.get("resource") or {}

            for ep, target_file, cloud_dir, final_name in recovered_files:
                self._finalize_magnet_single_output(
                    cloud_dir=cloud_dir,
                    target_name=final_name,
                    target_file=target_file,
                    mediainfo=mediainfo,
                    subscribe=subscribe,
                    season=season,
                    episode=ep,
                )
                if ep:
                    success_episodes.append(int(ep))
                else:
                    success_episodes.append(1)

                episode_fields = (
                    {"season": int(season or 1), "episode": int(ep)}
                    if ep else {}
                )
                record = self._owner.transfer_details._build_transfer_history_item(
                    mediainfo=mediainfo,
                    subscribe=subscribe,
                    status="成功",
                    share_url=share_url,
                    file_name=final_name,
                    source_file_name=str(
                        item.get("staging_name") or item.get("source_name") or item.get("source_file_name") or final_name),
                    cloud_dir=cloud_dir,
                    resource=resource,
                    file_size=getattr(target_file, "size", 0) or 0,
                    source_sha1=str(getattr(target_file, "sha1", "") or ""),
                    rule_score=0,
                    upgrade=False,
                    **episode_fields,
                )
                history_records.append(record)
                detail = {
                    "type": record["type"],
                    "title": mediainfo.title,
                    "year": mediainfo.year,
                    "image": mediainfo.get_poster_image(),
                    "file_name": final_name,
                }
                if ep:
                    detail.update({"season": int(season or 1), "episodes": [int(ep)]})
                details.append(detail)

            if history_records:
                apply_landed = getattr(
                    self._owner.landed_verify, "apply_landed_verification_to_records", None
                )
                if callable(apply_landed):
                    apply_landed(subscribe, mediainfo, season, history_records)
            return self._persist_magnet_finalized_outputs(
                item=item,
                pending_key=pending_key,
                mediainfo=mediainfo,
                media_data=None,
                history_records=history_records,
                details=details,
                success_episodes=success_episodes,
            )
