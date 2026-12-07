"""PostprocessService：整理编排、批量云端变更与单文件后处理主流程。"""

from __future__ import annotations

import copy
import time
import uuid
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict, List, Optional, Set, Tuple

from app.db import SessionFactory
from app.db.models.subscribe import Subscribe
from app.db.subscribe_oper import SubscribeOper
from app.log import logger
from app.schemas.types import MediaType

from .postprocess_types import PostprocessBatchContext
from .mp_organize import PLUGIN_TRIGGER_DOWNLOADER
from .utils import extract_ed2k_filename, normalize_season
from ...core import CloudDriveCapability, OwnerDelegator
from ...core.failure import apply_failure, failure_retryable_of
from ...search.subs_filter import anime_file_candidates
from ...utils import MediaFileParser
from ...utils.strm_deletion_suppression import suppress_deleted_strm_path
from ..terminal import TerminalQueue


class PostprocessOrganizeMixin:
    def _postprocess_steps(
                self, item: Optional[Dict[str, Any]] = None
        ) -> List[Dict[str, str]]:
            item = item or {}
            task_type = str(item.get("task_type") or "share").strip().lower()
            waiting_offline = task_type in {"magnet", "ed2k", "offline"} and not bool(
                item.get("offline_completed") or item.get("moved_at")
            )
            has_subtitles = bool((item or {}).get("subtitles"))
            strm_enabled = bool(
                self._strm_generate_enabled
                and self._strm_generator
                and self._local_resource_path
            )
            metadata_enabled = bool(
                self._metadata_scraper
                and self._local_resource_path
                and (self._nfo_scrape_enabled or self._image_scrape_enabled)
            )
            return [
                {
                    "key": key,
                    "label": "等待离线下载" if key == "locate" and waiting_offline else label,
                }
                for key, label in self._POSTPROCESS_STEPS
                if not (key == "strm" and not strm_enabled)
                   and not (key == "subtitle" and not has_subtitles)
                   and not (key == "metadata" and not metadata_enabled)
                   and not (key == "notify" and not self._notify)
            ]

    def _prepare_postprocess_context(
                self,
                force: bool = False,
                pending_keys: Optional[Set[str]] = None,
                offline_tasks: Optional[List[Dict[str, Any]]] = None,
                offline_tasks_valid: Optional[bool] = None,
        ) -> Optional[PostprocessBatchContext]:
            """初始化后处理批次会话上下文，完成到期任务筛选与租约锁定。"""
            if (
                    not self._get_data
                    or not self._cloud_directories
                    or not self._cloud_query
                    or not self._cloud_mutations
            ):
                return None
            with self._offline_pending_lock:
                # 阶段 D：待处理表经 terminal 队列读（状态机 + 终态事件归属）；
                # 队列未建好时按旧路直接读插件数据。
                terminal_queue = self._terminal_queue_or_none()
                if terminal_queue is not None:
                    pending = terminal_queue.load_pending()
                else:
                    pending = self._get_data(self._OFFLINE_PENDING_KEY) or {}
                if not pending:
                    return None

                now = time.time()
                due_keys = self._due_pending_keys(
                    pending, now, force=force, pending_keys=pending_keys
                )
                if not due_keys:
                    return PostprocessBatchContext(
                        pending=pending,
                        pending_snapshot=copy.deepcopy(pending),
                        due_keys=[],
                        now=now,
                        monitor_token="",
                        task_map={},
                        tasks_valid=False,
                        subscribe_cache={},
                    )

                monitor_token = uuid.uuid4().hex
                for key in due_keys:
                    item = pending[key]
                    item["_monitor_token"] = monitor_token
                    item["_monitor_until"] = now + self._OFFLINE_MONITOR_LEASE_SECONDS
                    # 阶段 D：到期即 running 态（pending → running）；终态时
                    # _write_terminal_state 再盖 done/failed。
                    if terminal_queue is not None:
                        terminal_queue.stamp_running(item)
                self._save_offline_pending(pending)
                pending_snapshot = copy.deepcopy(pending)

            subscribe_ids = {
                int((pending.get(key) or {}).get("subscribe_id") or 0)
                for key in due_keys
                if int((pending.get(key) or {}).get("subscribe_id") or 0) > 0
            }
            subscribe_cache: Dict[int, Any] = {}
            if subscribe_ids:
                try:
                    with SessionFactory() as db:
                        subscribes = db.query(Subscribe).filter(
                            Subscribe.id.in_(sorted(subscribe_ids))
                        ).all()
                        subscribe_cache = {
                            int(subscribe.id): subscribe for subscribe in subscribes
                        }
                    for subscribe_id in subscribe_ids - set(subscribe_cache):
                        subscribe_cache[subscribe_id] = None
                except Exception as error:
                    logger.debug(f"批量读取后处理订阅失败，将按需查询：{error}", exc_info=True)

            needs_offline = any(
                str((pending.get(key) or {}).get("task_type") or "share")
                in {"ed2k", "magnet", "offline"}
                for key in due_keys
            )
            tasks = offline_tasks
            if needs_offline and tasks is None and self._offline_tasks:
                snapshot = self._offline_tasks.get_offline_task_list_snapshot(
                    force=True,
                )
                tasks = snapshot.get("tasks") or []
                offline_tasks_valid = bool(snapshot.get("refresh_ok"))
            tasks_valid = bool(offline_tasks_valid)
            task_map: Dict[str, Any] = {}
            for task in (tasks or []):
                task_id = str(task.get("id") or "").upper()
                if task_id:
                    task_map[task_id] = task
                native_id = str(task.get("native_id") or "").upper()
                if native_id and native_id not in task_map:
                    task_map[native_id] = task

            return PostprocessBatchContext(
                pending=pending,
                pending_snapshot=pending_snapshot,
                due_keys=due_keys,
                now=now,
                monitor_token=monitor_token,
                task_map=task_map,
                tasks_valid=tasks_valid,
                subscribe_cache=subscribe_cache,
            )

    def _mp_organize_tracker(self) -> Any:
            """返回 MP 整理轮询器（每轮 finalize 新建）。

            MP 侧调用很便宜：历史是单条精确查询，队列是内存列表。
            """
            from ...core.services.mp_organize_tracker import MpOrganizeTracker

            return MpOrganizeTracker()

    def _execute_batch_cloud_mutations(self, ctx: PostprocessBatchContext) -> None:
            """统一执行洗版旧文件批量避让、新文件批量重命名与批量移动。"""
            if not self._cloud_batch_mutations:
                return

            # 1. 洗版旧文件批量备份避让
            upgrade_backup_groups: Dict[str, Dict[str, Dict[str, Any]]] = {}
            for pending_key in ctx.due_keys:
                item = ctx.pending.get(pending_key) or {}
                task_type = str(item.get("task_type") or "share")
                task = ctx.task_map.get(
                    str(item.get("task_id") or pending_key).upper()
                )
                if (
                        task_type == "magnet"
                        or (task_type in {"ed2k", "offline"} and not bool(
                    task and task.get("completed")
                ))
                        or not item.get("upgrade")
                        or str(item.get("upgrade_mode") or self._upgrade_mode) == "coexist"
                        or item.get("upgrade_old_backed_up")
                ):
                    continue
                old_dir = str(
                    item.get("upgrade_old_cloud_dir")
                    or item.get("cloud_dir") or "/"
                ).rstrip("/") or "/"
                old_name = str(item.get("upgrade_old_file_name") or "").strip()
                old_id = str(item.get("upgrade_old_file_id") or "").strip()
                directory_valid, old_index = self._cloud_directory_snapshot(
                    old_dir, ctx.directory_snapshots
                )
                if not directory_valid:
                    continue
                old_file = next(
                    (
                        value for value in old_index.values()
                        if old_id and str(getattr(value, "id", "")) == old_id
                    ),
                    None,
                ) or old_index.get(old_name)
                if not old_file:
                    continue
                backup_name = self._upgrade_backup_name(
                    old_name, item.get("task_id") or pending_key
                )
                upgrade_backup_groups.setdefault(old_dir, {})[pending_key] = {
                    "item": old_file,
                    "target_name": backup_name,
                }
                item["upgrade_backup_name"] = backup_name

            for old_dir, rename_items in upgrade_backup_groups.items():
                renamed = self._cloud_batch_mutations.rename_files(
                    old_dir, rename_items
                )
                for pending_key, backup_file in renamed.items():
                    item = ctx.pending.get(pending_key)
                    if not item:
                        continue
                    item["upgrade_old_backed_up"] = True
                    item["upgrade_old_file_id"] = str(
                        getattr(backup_file, "id", "")
                        or item.get("upgrade_old_file_id") or ""
                    )
                    old_item_info = rename_items.get(pending_key)
                    if old_item_info:
                        ctx.sync_rename(old_dir, old_item_info["item"], backup_file)

            organize_enabled = getattr(self, "_organize_after_transfer", True)

            # 2. 批量重命名
            rename_groups: Dict[str, Dict[str, Dict[str, Any]]] = {}
            for pending_key in ctx.due_keys:
                item = ctx.pending.get(pending_key) or {}
                task_type = str(item.get("task_type") or "share").strip().lower()
                is_replacement = item.get("upgrade") and str(
                    item.get("upgrade_mode") or self._upgrade_mode
                ) != "coexist"
                if (
                        task_type in {"magnet", "ed2k", "offline"}
                        or item.get("moved_at")
                        or (is_replacement and not item.get("upgrade_old_backed_up"))
                ):
                    continue
                task = ctx.task_map.get(
                    str(item.get("task_id") or pending_key).upper()
                )
                staging_dir = str(
                    item.get("staging_dir") or item.get("cloud_dir") or "/"
                ).rstrip("/") or "/"
                directory_valid, file_index = self._cloud_directory_snapshot(
                    staging_dir, ctx.directory_snapshots
                )
                if not directory_valid:
                    continue
                file_name = str(item.get("file_name") or pending_key)
                staging_name = str(
                    item.get("staging_name") or item.get("file_name") or ""
                )
                task_name = str((task or {}).get("name") or "").strip()

                # 1. 暂存目录已存在目标文件名的，说明已重命名就绪，直接进入待移动队列
                if file_name and file_name in file_index:
                    ctx.prepared_files[pending_key] = file_index[file_name]
                    continue

                # 2. 定位待重命名源文件（支持哈希、暂存名、任务名、容错与季集定位）
                target_hash = self._extract_item_hash(item)
                source_file = self._locate_cloud_file(
                    staging_dir,
                    [staging_name, task_name],
                    target_hash,
                    ctx,
                    item=item,
                )

                if source_file:
                    if not organize_enabled or getattr(source_file, "name", "") == file_name:
                        ctx.prepared_files[pending_key] = source_file
                        continue
                    rename_groups.setdefault(staging_dir, {})[pending_key] = {
                        "item": source_file,
                        "target_name": file_name,
                    }

            for staging_dir, rename_items in rename_groups.items():
                first_key = next(iter(rename_items), "")
                first_item = ctx.pending.get(first_key) or {}
                if first_item:
                    self._update_postprocess_progress(
                        first_item,
                        first_key,
                        "organize",
                        f"批量重命名 {len(rename_items)} 个文件",
                    )
                renamed = self._cloud_batch_mutations.rename_files(
                    staging_dir, rename_items
                )
                for pending_key, target_file in renamed.items():
                    item = ctx.pending.get(pending_key)
                    if not item:
                        continue
                    item["staging_name"] = item["file_name"]
                    ctx.prepared_files[pending_key] = target_file
                    orig_info = rename_items.get(pending_key)
                    if orig_info:
                        ctx.sync_rename(staging_dir, orig_info["item"], target_file)

            # 3. 批量移动
            move_groups: Dict[str, Dict[str, Any]] = {}
            organize_enabled = getattr(self, "_organize_after_transfer", True)
            for pending_key, target_file in ctx.prepared_files.items():
                item = ctx.pending.get(pending_key) or {}
                staging_dir = str(item.get("staging_dir") or "/").rstrip("/") or "/"
                final_dir = str(item.get("cloud_dir") or "/").rstrip("/") or "/"
                if staging_dir == final_dir or not organize_enabled:
                    # 整理关闭时：将 cloud_dir 修正为转存路径，文件保留在原位
                    if not organize_enabled and staging_dir != final_dir:
                        item["cloud_dir"] = staging_dir
                        item["file_name"] = getattr(target_file, "name", item.get("file_name") or "")
                        logger.debug(
                            f"转存后整理已关闭，保留在转存目录（批量阶段）：{staging_dir}/{getattr(target_file, 'name', '')}"
                        )
                    item["moved_at"] = ctx.now
                    ctx.moved_files[pending_key] = target_file
                    continue
                move_groups.setdefault(final_dir, {})[pending_key] = target_file

            for final_dir, move_items in move_groups.items():
                first_key = next(iter(move_items), "")
                first_item = ctx.pending.get(first_key) or {}
                if first_item:
                    self._update_postprocess_progress(
                        first_item,
                        first_key,
                        "organize",
                        f"批量移动 {len(move_items)} 个文件",
                    )
                moved = self._cloud_batch_mutations.move_files(
                    move_items, final_dir
                )
                for pending_key, target_file in moved.items():
                    item = ctx.pending.get(pending_key)
                    if not item:
                        continue
                    item["moved_at"] = ctx.now
                    ctx.moved_files[pending_key] = target_file
                    ctx.sync_move(item.get("staging_dir") or "/", final_dir, target_file)

    def _track_mp_organize_stall(
                self,
                item: Dict[str, Any],
                mp_organize: Dict[str, Any],
                state: str,
                now: float,
        ) -> None:
            """MP 队列 state 不变满 15 分钟时把停滞文案写进 pending 项，但不 abort。

            MP 是单线程串行队列，队头卡住时后续任务只能排队；这里只提示，
            不自动取消/重试 MP 队列任务。文案存在 pending 项的
            mp_organize_status_text 字段上，随后处理批次一起落盘（Phase 4：
            _MP_ORGANIZING 内存登记表已删，下载页改从 pending 记录推导
            “整理中”态）；state 一变就清掉，避免旧文案残留。
            """
            from ...core.services.mp_organize_tracker import (
                MP_ORGANIZE_QUEUE_STALL_SECONDS,
            )

            wait = item.get("mp_organize_wait")
            if not isinstance(wait, dict):
                wait = {}
            last_state = str(wait.get("last_state") or "")
            last_change_at = float(wait.get("last_change_at") or 0)
            if last_state != state or not last_change_at:
                item["mp_organize_wait"] = {
                    "last_state": state,
                    "last_change_at": now,
                }
                item.pop("mp_organize_status_text", None)
                return
            if now - last_change_at < MP_ORGANIZE_QUEUE_STALL_SECONDS:
                return
            item["mp_organize_status_text"] = "整理停滞（队头阻塞，后续任务排队中）"

    def _organize_and_finalize_single_item(
                self, item: Dict[str, Any], pending_key: str, ctx: PostprocessBatchContext
        ) -> None:
            """执行单文件的物理定位、自愈匹配、重命名/移动、洗版替换、字幕与 STRM 生成。"""
            task_type = str(item.get("task_type") or "share").strip().lower()
            file_name = str(item.get("file_name") or pending_key)
            created_at = float(item.get("created_at") or ctx.now)

            already_moved = bool(item.get("moved_at"))
            staging_dir = str(
                item.get("cloud_dir") if already_moved
                else item.get("staging_dir") or item.get("cloud_dir") or "/"
            ).rstrip("/") or "/"
            staging_name = (
                file_name if already_moved
                else str(item.get("staging_name") or file_name)
            )

            if not already_moved and task_type in {"ed2k", "offline"} and getattr(self, "_organize_after_transfer", True):
                current_final = str(item.get("cloud_dir") or "").rstrip("/") or "/"
                if current_final == staging_dir:
                    try:
                        calc_media, _ = self._owner.transfer_details._restore_pending_media_context(item, pending_key)
                        sub_id = int(item.get("subscribe_id") or 0)
                        calc_sub = ctx.subscribe_cache.get(sub_id)
                        if calc_media:
                            season_val = max(1, int(item.get("season") or 1)) if calc_media.type == MediaType.TV else None
                            ep_list = [int(v) for v in (item.get("target_episodes") or []) if int(v) > 0]
                            ep_val = ep_list[0] if ep_list else (
                                int(item.get("episode")) if item.get("episode") else None
                            )
                            dyn_dir, dyn_name = self._owner.naming._platform_target(
                                self._CLOUD_MEDIA_ROOT, calc_sub, calc_media,
                                staging_name, season=season_val, episode=ep_val
                            )
                            if dyn_dir:
                                item["cloud_dir"] = dyn_dir
                                source_suffix = Path(staging_name).suffix
                                if source_suffix and not dyn_name.endswith(source_suffix):
                                    dyn_name = f"{Path(dyn_name).stem}{source_suffix}"
                                item["file_name"] = dyn_name
                                file_name = dyn_name
                    except Exception as dyn_err:
                        logger.debug(f"动态计算离线文件目标媒体路径异常：{dyn_err}", exc_info=True)

            target_file = ctx.moved_files.get(pending_key) or ctx.prepared_files.get(pending_key)
            target_hash = self._extract_item_hash(item)

            # v1.12.6 C：带 MP 整理身份的项先轮询 MP 链：MP 还在整理/排队时只
            # 复查、不计 fail_count；MP 已失败时以 MP 原因 abort；MP 已成功时
            # 按历史 dest 精确路径定位，跳过平铺目录扫描。
            mp_organize = item.get("mp_organize")
            mp_dest_missed = False
            mp_dest_path = ""
            mp_dest_parent = ""
            if (
                    isinstance(mp_organize, dict) and mp_organize
                    and not target_file and not already_moved
            ):
                mp_action, mp_found, mp_dest_dir = self._poll_mp_organize_state(
                    item, pending_key, mp_organize, ctx
                )
                if mp_action in {"retry", "abort"}:
                    return
                if mp_action == "located":
                    target_file = mp_found
                    already_moved = True
                    staging_dir = mp_dest_dir or staging_dir
                    # Phase 3a 第 11 项：本地 file_name 跟着 MP 的实际落盘名
                    # 走（_poll_mp_organize_state 里已把 item["file_name"]
                    # 同步成 dest 文件名），后续 STRM/终态都用真实名。
                    file_name = str(item.get("file_name") or file_name)
                elif mp_action == "dest_missed":
                    mp_dest_missed = True
                    # found_file 位是 MP 历史 dest 完整路径字符串。
                    mp_dest_path = mp_found if isinstance(mp_found, str) else ""
                    mp_dest_parent = mp_dest_dir or ""

            # 仅在尚未就绪物理文件时才执行网盘检索与状态广播，避免重复检查与多余推送
            if not target_file:
                self._update_postprocess_progress(
                    item, pending_key, "locate", f"在 {staging_dir} 定位 {staging_name}"
                )
                task = ctx.task_map.get(str(item.get("task_id") or pending_key).upper())
                task_name = str((task or {}).get("name") or "").strip() if task_type in {"ed2k", "offline"} else ""
                ed2k_url_name = extract_ed2k_filename(str(item.get("share_url") or ""))
                res_file_list = (item.get("resource") or {}).get("file_list")
                res_file_name = str(res_file_list[0]).strip() if isinstance(res_file_list, list) and res_file_list else ""
                candidate_names = [file_name, staging_name, task_name, ed2k_url_name, res_file_name]
                target_file = self._locate_cloud_file(staging_dir, candidate_names, target_hash, ctx, item=item)
                if target_file:
                    ctx.prepared_files[pending_key] = target_file

            if not target_file and not already_moved:
                final_dir = str(item.get("cloud_dir") or "/").rstrip("/") or "/"
                if final_dir != staging_dir:
                    final_candidates = [file_name, staging_name, task_name, ed2k_url_name, res_file_name]
                    final_target = self._locate_cloud_file(final_dir, final_candidates, target_hash, ctx, item=item)
                    if final_target:
                        target_file = final_target
                        item["moved_at"] = ctx.now
                        already_moved = True
                        staging_dir = final_dir
                        ctx.moved_files[pending_key] = final_target
                        if getattr(final_target, "name", "") != file_name:
                            source_suffix = Path(final_target.name).suffix
                            if source_suffix and not file_name.endswith(source_suffix):
                                file_name = f"{Path(file_name).stem}{source_suffix}"
                                item["file_name"] = file_name
                            if self._cloud_mutations.rename_file(final_dir, final_target, file_name):
                                renamed_target = self._cloud_query.get_cached_file(final_dir, file_name)
                                if renamed_target:
                                    ctx.sync_rename(final_dir, target_file, renamed_target)
                                    target_file = renamed_target
                                    ctx.moved_files[pending_key] = renamed_target
                        logger.info(
                            f"后处理在最终目录找到文件并就绪，继续生成STRM："
                            f"{final_dir}/{getattr(target_file, 'name', file_name)}"
                        )

            if not target_file:
                if mp_dest_missed:
                    # v1.26.0：MP 历史已成功但 dest 精确查找不到文件（MP 改名/
                    # 嵌套入库，插件按自己算的路径定位不到）——不再无限复查。
                    # 先在 dest 父目录做一次模糊定位（含递归子目录）；命中则
                    # 按已定位继续走正常流程；仍找不到则以 MP 历史成功为准
                    # 直接 commit，STRM 由后续增量补齐生成。
                    fuzzy = self._fuzzy_locate_in_dest_parent(
                        item, pending_key, mp_dest_path, mp_dest_parent, ctx
                    )
                    if fuzzy is not None:
                        target_file = fuzzy
                        already_moved = True
                        staging_dir = mp_dest_parent or staging_dir
                        ctx.moved_files[pending_key] = fuzzy
                        found_name = str(getattr(fuzzy, "name", "") or "").strip()
                        if found_name:
                            file_name = found_name
                            item["file_name"] = found_name
                        item["moved_at"] = ctx.now
                        logger.info(
                            "MP 整理已成功但 dest 精确查找不到，模糊定位命中："
                            f"{staging_dir}/{found_name or file_name}"
                        )
                    else:
                        self._commit_mp_organize_success(
                            item, pending_key, mp_dest_path, mp_dest_parent, ctx
                        )
                        return
                if not target_file:
                    # v1.26.0：模糊定位命中后 target_file 已就绪，跳过定位失败
                    # 计数与重试调度，直接落到下面的正常流程（STRM/终态）。
                    # Phase 4：定位失败的计数与超时只调 _finalize_failure（阈值与
                    # 超时在 service.py 一处定义）。能走到这里的项没有 mp_organize
                    # 身份——带身份的项已在前面走 _poll_mp_organize_state，MP 整理
                    # 等待不受 2 次/120 秒约束，只受 MP 90 分钟总超时约束；这里的
                    # 2 次/120 秒只约束插件自己的定位步骤。
                    # 若是普通转存/整理或已完成下载的离线任务，最多允许重试 1 次（给网盘极短暂的元数据刷新时间）；
                    # 只有正在下载中的离线任务才允许重试更多次
                    is_offline_downloading = (
                            task_type in {"ed2k", "magnet", "offline"}
                            and not bool(item.get("download_completed_at"))
                    )
                    ready_at = float(item.get("download_completed_at") or created_at)
                    timeout_seconds = (
                        self._OFFLINE_TIMEOUT if is_offline_downloading
                        else self._FINALIZE_LOCATE_TIMEOUT_SECONDS
                    )
                    if self._finalize_failure(
                            item, pending_key, now=ctx.now, ready_at=ready_at,
                            timeout_seconds=timeout_seconds,
                    ):
                        reason = (
                            f"网盘文件定位失败（在转存路径 {staging_dir} 及目标路径均未找到匹配文件，已尝试 {item.get('fail_count', 0)} 次）"
                        )
                        self._abort_single_item(item, pending_key, reason, ctx)
                    else:
                        self._schedule_finalize_retry(item, ctx.now)
                    return

            if item.get("upgrade") and str(
                    item.get("upgrade_mode") or self._upgrade_mode
            ) != "coexist":
                self._update_postprocess_progress(
                    item, pending_key, "organize", "替换旧版本文件"
                )
                replaced_file = self._replace_upgrade_file(
                    item=item,
                    pending_key=pending_key,
                    target_file=target_file,
                    staging_dir=staging_dir,
                    file_name=file_name,
                    now=ctx.now,
                    directory_snapshot=lambda d: self._cloud_directory_snapshot(d, ctx.directory_snapshots),
                )
                if not replaced_file:
                    return
                target_file = replaced_file
                already_moved = True

            if not already_moved and not getattr(self, "_organize_after_transfer", True):
                item["cloud_dir"] = staging_dir
                item["file_name"] = getattr(target_file, "name", staging_name)
                item["moved_at"] = ctx.now
                already_moved = True
                logger.debug(
                    f"转存后整理已关闭，保留在转存目录：{staging_dir}/{item['file_name']}"
                )

            if not already_moved:
                self._update_postprocess_progress(
                    item, pending_key, "organize", "重命名并移动到媒体目录"
                )
                if target_file.name != file_name:
                    source_suffix = Path(target_file.name).suffix
                    if source_suffix and not file_name.endswith(source_suffix):
                        file_name = f"{Path(file_name).stem}{source_suffix}"
                        item["file_name"] = file_name
                    staging_valid, staging_index = self._cloud_directory_snapshot(
                        staging_dir, ctx.directory_snapshots
                    )
                    if staging_valid and file_name in staging_index and str(staging_index[file_name].id) == str(
                            target_file.id):
                        target_file = staging_index[file_name]
                    else:
                        orig_target = target_file
                        if not self._cloud_mutations.rename_file(
                                staging_dir, target_file, file_name
                        ):
                            if self._finalize_failure(item, pending_key):
                                self._abort_single_item(
                                    item, pending_key, f"网盘文件重命名失败，已重试 {item.get('fail_count', 0)} 次", ctx
                                )
                            else:
                                self._schedule_finalize_retry(item, ctx.now)
                            return
                        item["staging_name"] = file_name
                        target_file = self._cloud_query.get_cached_file(
                            staging_dir, file_name
                        )
                        if not target_file:
                            if self._finalize_failure(item, pending_key):
                                self._abort_single_item(
                                    item, pending_key, f"重命名后定位失败，已重试 {item.get('fail_count', 0)} 次", ctx
                                )
                            else:
                                self._schedule_finalize_retry(item, ctx.now)
                            return
                        ctx.sync_rename(staging_dir, orig_target, target_file)

                final_dir = str(item["cloud_dir"]).rstrip("/") or "/"
                if staging_dir != final_dir:
                    final_valid, final_index = self._cloud_directory_snapshot(
                        final_dir, ctx.directory_snapshots
                    )
                    existing_in_final = final_index.get(file_name) if final_valid else None
                    source_size = int(item.get("file_size") or getattr(target_file, "size", 0) or 0)
                    existing_size = int(getattr(existing_in_final, "size", 0) or 0)
                    matched_hash = False
                    for algo in self._supported_hash_algorithms():
                        source_val = str(getattr(target_file, algo, "") or item.get(f"source_{algo}") or item.get(
                            algo) or "").strip().upper()
                        existing_val = str(getattr(existing_in_final, algo, "") or "").strip().upper()
                        if source_val and existing_val and source_val == existing_val:
                            matched_hash = True
                            break
                    matched_existing = bool(
                        existing_in_final and (
                                matched_hash
                                or (source_size > 0 and existing_size > 0 and abs(source_size - existing_size) <= 1024)
                                or (existing_size > 0 and not source_size)
                                or str(existing_in_final.id) == str(target_file.id)
                        )
                    )
                    if matched_existing:
                        logger.debug(
                            f"媒体目录已存在目标文件，自愈复用并跳过移动：{final_dir}/{file_name}"
                        )
                        if str(existing_in_final.id) != str(target_file.id):
                            try:
                                self._cloud_mutations.delete_file(target_file.id)
                            except Exception as clean_err:
                                logger.debug(f"清理暂存区多余副本失败：{clean_err}", exc_info=True)
                        moved_file = existing_in_final
                    else:
                        moved_file = self._cloud_mutations.move_file(
                            target_file, item["cloud_dir"], file_name
                        )
                else:
                    moved_file = target_file
                if not moved_file:
                    final_valid, final_index = self._cloud_directory_snapshot(
                        final_dir, ctx.directory_snapshots
                    )
                    if final_valid and file_name in final_index:
                        moved_file = final_index[file_name]
                        logger.debug(
                            f"移动操作返回失败但在目标目录找到文件，自愈恢复：{final_dir}/{file_name}"
                        )
                    else:
                        if self._finalize_failure(item, pending_key):
                            self._abort_single_item(
                                item, pending_key, f"移动到媒体目录失败，已重试 {item.get('fail_count', 0)} 次", ctx
                            )
                        else:
                            self._schedule_finalize_retry(item, ctx.now)
                        return
                ctx.sync_move(staging_dir, final_dir, moved_file)
                target_file = self._dedupe_moved_duplicate(
                    final_dir, file_name, moved_file
                )
                item["moved_at"] = ctx.now

            context_key = self._media_context_key(item)
            cached_context = (
                ctx.media_context_cache.get(context_key) if context_key else None
            )
            if cached_context:
                media, media_data = cached_context
                item["mediainfo"] = media_data
            else:
                media, media_data = self._owner.transfer_details._restore_pending_media_context(
                    item, pending_key
                )
                resolved_key = context_key or self._media_context_key(item)
                if resolved_key and media:
                    ctx.media_context_cache[resolved_key] = (media, media_data)

            if not getattr(self, "_organize_after_transfer", True):
                # 整理已关闭：跳过元数据刮削、跳过 STRM 生成与字幕整理，直接就绪终态
                self._finalize_ready_item(
                    item, pending_key, None, media, media_data, ctx
                )
                return

            if (
                    not self._strm_generate_enabled
                    or not self._strm_generator
                    or not self._local_resource_path
            ):
                if item.get("subtitles") and getattr(self, "_organize_subtitles", True):
                    self._update_postprocess_progress(
                        item, pending_key, "subtitle", "检查并整理伴随字幕"
                    )
                    if not self._owner.subtitles._finalize_subtitle_files(
                            item, lambda d: self._cloud_directory_snapshot(d, ctx.directory_snapshots)
                    ):
                        logger.debug(f"伴随字幕整理未完成，跳过字幕继续处理视频主文件：{file_name}")
                self._finalize_after_metadata(
                    item, pending_key, file_name, None, media, media_data, ctx
                )
                return


            self._update_postprocess_progress(
                item, pending_key, "strm", "生成并校验 STRM 文件"
            )
            strm_path = self._owner._generate_strm(
                item["cloud_dir"], file_name, target_file=target_file
            )
            if strm_path and not self._strm_file_ready(strm_path):
                logger.error(f"STRM 生成后文件不存在或为空：{strm_path}")
                strm_path = None
            if strm_path:
                if item.get("subtitles") and getattr(self, "_organize_subtitles", True):
                    self._update_postprocess_progress(
                        item, pending_key, "subtitle", "检查并整理伴随字幕"
                    )
                    if not self._owner.subtitles._finalize_subtitle_files(
                            item, lambda d: self._cloud_directory_snapshot(d, ctx.directory_snapshots), strm_path=strm_path
                    ):
                        logger.debug(f"伴随字幕整理未完成，跳过字幕继续处理视频主文件：{file_name}")
                if not self._strm_file_ready(strm_path):
                    logger.error(f"洗版后 STRM 文件不存在或为空：{strm_path}")
                    self._schedule_finalize_retry(item, ctx.now)
                    return
                self._finalize_after_metadata(
                    item, pending_key, file_name, strm_path, media, media_data, ctx
                )
                return

            ready_at = float(item.get("download_completed_at") or created_at)
            if ctx.now - ready_at >= self._FILE_FINALIZE_TIMEOUT:
                # 与 _abort_single_item 同口径结算：写失败历史、清队列、推任务终态、
                # 发失败通知；此前这里内联结算，不推任务终态也不通知，文件静默失败。
                self._abort_single_item(
                    item, pending_key, "文件已下载但30分钟内仍无法生成 STRM", ctx
                )
            else:
                self._schedule_finalize_retry(item, ctx.now)

    def _process_due_items(
                self, ctx: PostprocessBatchContext,
        ) -> None:
            """按序调度处理所有到期的后处理任务。"""
            for pending_key in ctx.due_keys:
                item = ctx.pending.get(pending_key)
                if not item:
                    continue
                if self._should_skip_for_stop(item, pending_key, ctx):
                    continue
                if item.get("finalize_dead"):
                    self._handle_finalize_dead_item(item, pending_key, ctx)
                    continue
                try:
                    self._dispatch_due_item(item, pending_key, ctx)
                except Exception as error:
                    # v1.26.0：单项异常只记 ERROR、计一次失败并调度重试，不拖垮
                    # 同组其余项与批次收尾（_flush_batch_postprocess）。
                    logger.error(
                        f"后处理单项异常：{pending_key}"
                        f"（{item.get('file_name') or ''}），{error}",
                        exc_info=True,
                    )
                    if pending_key not in ctx.pending:
                        # 本轮内已结算（commit/abort）后才抛的异常：终态已定，
                        # 不再二次结算，只记日志。
                        continue
                    try:
                        if self._finalize_failure(item, pending_key):
                            self._abort_single_item(
                                item, pending_key, f"后处理异常：{error}", ctx
                            )
                        else:
                            self._schedule_finalize_retry(item, ctx.now)
                    except Exception as settle_error:
                        logger.error(
                            f"后处理单项异常后结算失败：{pending_key}，{settle_error}",
                            exc_info=True,
                        )
                if pending_key in ctx.pending:
                    self._expire_overdue_pending_item(item, pending_key, ctx)

    def _flush_batch_postprocess(self, ctx: PostprocessBatchContext) -> None:
            """批次后处理收尾：批量回收洗版旧文件、批量提交订阅集数、发送批次聚合通知。"""
            if ctx.upgrade_delete_batch:
                gated: Dict[str, Dict[str, Any]] = dict(ctx.upgrade_delete_batch)
                if gated:
                    delete_ids = list(dict.fromkeys(
                        value["file_id"] for value in gated.values()
                    ))
                    deleted_ids = {
                        str(file_id) for file_id in
                        self._cloud_batch_mutations.delete_files(delete_ids)
                    }
                    for pending_key, value in gated.items():
                        item = value["item"]
                        if str(value["file_id"]) not in deleted_ids:
                            self._schedule_finalize_retry(item, ctx.now)
                            continue
                        item["upgrade_old_deleted"] = True
                        self._commit_single_item(
                            item,
                            pending_key,
                            value["strm_path"],
                            value["media"],
                            value["media_data"],
                            ctx,
                        )
                    success_count = len(deleted_ids & set(map(str, delete_ids)))
                    total_count = len(delete_ids)
                    logger.info(
                        f"洗版旧文件批量回收完成：成功 {success_count}/{total_count} 个"
                    )
                    if success_count < total_count:
                        logger.warning(
                            f"洗版旧文件有 {total_count - success_count} 个回收失败，"
                            "已保留后处理任务等待重试"
                        )

            for batch in ctx.subscription_batches.values():
                completion_item = batch["item"]
                completion_item["success_episodes"] = sorted(batch["episodes"])
                completion_item["notification_episodes"] = sorted(
                    batch["episodes"]
                )
                self._finish_pending_subscription(
                    completion_item,
                    batch["media_data"],
                    mediainfo=batch["mediainfo"],
                )

            if ctx.finalized_details:
                if self._notify and ctx.notification_contexts:
                    progress_item, progress_key = ctx.notification_contexts[-1]
                    self._update_postprocess_progress(
                        progress_item,
                        progress_key,
                        "notify",
                        f"汇总发送 {len(ctx.finalized_details)} 个文件的完成通知",
                    )
                self._owner.transfer_details._send_finalized_batch(ctx.finalized_details)
