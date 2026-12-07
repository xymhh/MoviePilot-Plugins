"""PostprocessService：终态索引落盘、待处理记录收敛与结算收尾。"""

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

from .mp_organize import PLUGIN_TRIGGER_DOWNLOADER
from .utils import extract_ed2k_filename, normalize_season
from ...core import CloudDriveCapability, OwnerDelegator
from ...core.failure import apply_failure, failure_retryable_of
from ...search.subs_filter import anime_file_candidates
from ...utils import MediaFileParser
from ...utils.strm_deletion_suppression import suppress_deleted_strm_path
from ..terminal import TerminalQueue


class PostprocessTerminalMixin:
    def _dedupe_moved_duplicate(
                self,
                final_dir: str,
                file_name: str,
                moved_file: Any,
        ) -> Any:
            """移动后兜底：115 同名自动改名为「xxx (1).ext」时，删掉同内容副本。

            并发中继/两个整理任务同时移动同一集时，115 不会覆盖而是生成 (1)。
            只要基础名文件仍在、大小与哈希一致，就保留基础名文件，删除刚生成的副本。
            """
            moved_name = str(getattr(moved_file, "name", "") or "")
            if not moved_file or moved_name == file_name:
                return moved_file
            base_stem = Path(file_name).stem
            suffix = Path(file_name).suffix
            if (
                    not moved_name.startswith(f"{base_stem} (")
                    or Path(moved_name).suffix.lower() != suffix.lower()
            ):
                return moved_file
            valid, index = self._cloud_directory_snapshot(final_dir)
            base_file = index.get(file_name) if valid else None
            if not base_file or str(getattr(base_file, "id", "")) == str(getattr(moved_file, "id", "")):
                return moved_file
            moved_size = int(getattr(moved_file, "size", 0) or 0)
            base_size = int(getattr(base_file, "size", 0) or 0)
            same_size = bool(moved_size and base_size and abs(moved_size - base_size) <= 1024)
            same_hash = False
            hash_compared = False
            for algo in self._supported_hash_algorithms():
                left = str(getattr(moved_file, algo, "") or "").strip().upper()
                right = str(getattr(base_file, algo, "") or "").strip().upper()
                if left and right:
                    hash_compared = True
                    if left == right:
                        same_hash = True
                        break
            # 有哈希时以哈希为准；只有两边都拿不到哈希才退回大小比较。
            same_content = same_hash if hash_compared else same_size
            if not same_content:
                logger.warning(
                    f"目标目录已有同名文件但内容不同，保留两份待人工确认："
                    f"{final_dir}/{file_name} 与 {moved_name}"
                )
                return moved_file
            if self._cloud_mutations.delete_file(getattr(moved_file, "id", "")):
                logger.info(
                    f"已清理并发移动产生的同内容副本：{final_dir}/{moved_name}"
                )
                return base_file
            logger.warning(f"同内容副本清理失败，保留待重试：{final_dir}/{moved_name}")
            return moved_file

    def _terminal_queue_or_none(self) -> Optional[TerminalQueue]:
            """阶段 D：终态队列（SyncHandler.__init__ 建，经 owner 委托取）。

            未建好（__new__ 构造的测试 handler / 旧调用）返回 None，调用方
            按旧路走。isinstance 守卫：测试里的 MagicMock 替身不算队列。
            """
            queue = getattr(self, "_terminal_queue", None)
            return queue if isinstance(queue, TerminalQueue) else None

    @staticmethod
    def _queue_subscription_completion(
                item: Dict[str, Any],
                media: Any,
                media_data: Dict[str, Any],
                ctx: PostprocessBatchContext,
        ) -> None:
            """记录已完成的订阅集数，供批次结束时聚合更新订阅进度。"""
            if item.get("transient_target"):
                return
            episode_values = (
                    item.get("success_episodes")
                    or item.get("notification_episodes")
                    or item.get("target_episodes")
                    or ([item.get("episode")] if item.get("episode") else [])
            )
            episodes = set()
            for value in episode_values:
                try:
                    episode = int(value or 0)
                except (TypeError, ValueError):
                    continue
                if episode > 0:
                    episodes.add(episode)
            if not media or not episodes:
                return
            key = (
                int(item.get("subscribe_id") or 0),
                int(getattr(media, "tmdb_id", 0) or 0),
                int(item.get("season") or 0),
                str(item.get("task_type") or "share").strip().lower(),
            )
            batch = ctx.subscription_batches.setdefault(key, {
                "item": copy.deepcopy(item),
                "mediainfo": media,
                "media_data": dict(media_data or {}),
                "episodes": set(),
            })
            batch["episodes"].update(episodes)

    def _pending_item_to_terminal_record(
                self, item: Dict[str, Any], pending_key: str, status: str
        ) -> Optional[Dict[str, Any]]:
            """把后处理项拼成 history 形状的记录 dict，供终态写入重试索引。

            字段只取后处理项自身 + 序列化 mediainfo + 分享平台推导的跨盘信息
            （与 history 建记录时同一口径，history.py:122-141）；share_url 或
            file_name 缺失时算不出 record_id，返回 None。
            """
            share_url = str(item.get("share_url") or "").strip()
            file_name = str(item.get("file_name") or "").strip()
            if not share_url or not file_name:
                return None
            media = item.get("mediainfo") or {}
            if not isinstance(media, dict):
                media = {}
            media_type = media.get("type")
            if hasattr(media_type, "value"):
                media_type = media_type.value
            created_at = float(item.get("created_at") or 0)
            record_time = (
                time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(created_at))
                if created_at > 0 else ""
            )
            record: Dict[str, Any] = {
                "time": record_time,
                "share_url": share_url,
                "file_name": file_name,
                "source_file_name": str(item.get("staging_name") or file_name),
                "file_size": int(item.get("file_size") or 0),
                "source_sha1": str(item.get("source_sha1") or ""),
                "source_md5": "",
                "tmdb_id": media.get("tmdb_id"),
                "title": str(media.get("title") or item.get("title") or file_name),
                "type": str(media_type or ""),
                "season": item.get("season"),
                "episode": item.get("episode"),
                "year": str(media.get("year") or "") or None,
                "cloud_dir": str(item.get("cloud_dir") or ""),
                "finalize_key": pending_key,
                "status": status,
                "stage": "",
                "transfer_mode": "",
                "source_drive_key": "",
                "target_drive_key": "",
            }
            try:
                source_provider = self._owner.resource_transfer._resource_provider_for_url(share_url)
                target_drive = getattr(self, "_cloud_drive", None)
                if (
                        source_provider is not None
                        and target_drive is not None
                        and getattr(source_provider, "key", None)
                        and getattr(target_drive, "key", None)
                        and source_provider.key != target_drive.key
                ):
                    record.update({
                        "transfer_mode": "cross",
                        "source_drive_key": str(source_provider.key),
                        "target_drive_key": str(target_drive.key),
                    })
            except Exception as error:  # noqa: BLE001 - 跨盘信息拿不到时按同盘处理
                logger.debug(f"推导跨盘信息失败，按同盘处理：{error}", exc_info=True)
            return record

    def _write_terminal_state(
                self, item: Dict[str, Any], pending_key: str, status: str,
                reason: str = "", sync_monitor: bool = True,
        ) -> bool:
            """写后处理终态（§4.4）：成功不再写插件 history——MP 整理历史是
            唯一载体；失败写进 retry_index（只写可重试的）；跨盘成功但落盘
            自检未通过写一条修复行。始终返回 True——结算不再因找不到历史
            记录而重排队，旧 _resolve_history_record 的 10 次重排队与补写
            逻辑随 history 一起删除。

            Phase 4 第 7 项：终态同时回写频道监控（_sync_finalize_outcome_to_
            monitor），成功/失败都写；sync_monitor=False 只用于用户主动删
            除/停止的任务——那不是 finalize 的终态，不应改监控条目。

            Phase 4 第 1 项：重试索引的终态写入只允许三处（本方法是其一）——
            ① finalize 终态（本方法）、② 同步结果落盘 persist_sync_results、
            ③ 重试执行（retry.py 的 _upsert_retry_index_row /
            _delete_retry_index_row）。_reconcile_pending_state 只同步
            pending 存储的字段差分，绝不碰重试索引；不要在这里之外再加
            第四处写入，否则“失败”会在展示面与索引里反复横跳。
            """
            if sync_monitor:
                self._sync_finalize_outcome_to_monitor(item, status, reason)
            # 阶段 D：终态状态机 + 终态完成事件（terminal 模块）。只有真正的
            # finalize 终态才发事件：用户主动删除/停止（sync_monitor=False）
            # 不是终态，不发（与 _sync_finalize_outcome_to_monitor 同口径）。
            if sync_monitor:
                terminal_queue = self._terminal_queue_or_none()
                if terminal_queue is not None:
                    terminal_queue.record_terminal_outcome(
                        item, pending_key, status, reason
                    )
            if status == "成功":
                self._delete_terminal_index_row(item, pending_key)
                self._write_repair_row_if_unlanded(item, pending_key)
                return True
            record = self._pending_item_to_terminal_record(item, pending_key, "失败")
            if record is None:
                logger.warning(
                    f"终态失败无法写入重试索引（缺 share_url/file_name）："
                    f"{item.get('file_name') or pending_key}"
                )
                return True
            apply_failure(record, reason or "转存失败")
            if not failure_retryable_of(record):
                return True
            try:
                from ...core.retry_index import record_to_index_row
            except Exception as error:  # noqa: BLE001 - 索引模块不可用时只记日志
                logger.debug(f"重试索引模块不可用，失败终态未写入：{error}", exc_info=True)
                return True
            row = record_to_index_row(record, "失败")
            if row is None:
                return True
            try:
                get_store = getattr(self, "_get_data_store", None)
                if callable(get_store):
                    get_store().repositories.retry_index.upsert_row(row)
            except Exception as error:  # noqa: BLE001 - 索引写失败不阻塞终态结算
                logger.debug(f"失败终态写重试索引失败：{error}", exc_info=True)
            return True

    def _delete_terminal_index_row(
                self, item: Dict[str, Any], pending_key: str
        ) -> None:
            """成功终态：删掉该记录在重试索引里的旧行（失败/处理中行已无
            重试价值）。删行失败不阻塞结算；跨盘待修复行由
            _write_repair_row_if_unlanded 随后重新 upsert。"""
            record = self._pending_item_to_terminal_record(item, pending_key, "成功")
            if record is None:
                return
            try:
                from ...core.retry_index import retry_record_id
                record_id = retry_record_id(record)
                if not record_id:
                    return
                get_store = getattr(self, "_get_data_store", None)
                if callable(get_store):
                    get_store().repositories.retry_index.delete_by_record_ids(
                        [record_id]
                    )
            except Exception as error:  # noqa: BLE001 - 删行失败不阻塞成功结算
                logger.debug(f"成功终态删除重试索引旧行失败：{error}", exc_info=True)

    def _write_repair_row_if_unlanded(
                self, item: Dict[str, Any], pending_key: str
        ) -> None:
            """跨盘成功终态：落盘自检未通过时写一条修复行进重试索引
            （status 成功、landed False，供瘦页重试）。同盘成功不写——
            MP 整理历史是唯一载体；自检拿不到实测数据（landed None）也不写。"""
            record = self._pending_item_to_terminal_record(item, pending_key, "成功")
            if record is None or str(record.get("transfer_mode") or "") != "cross":
                return
            verify = getattr(self._owner.landed_verify, "verify_landed_records", None)
            if not callable(verify):
                return
            try:
                infos = verify([record]) or {}
            except Exception as error:  # noqa: BLE001 - 自检失败不阻塞成功结算
                logger.debug(f"落盘自检失败，跳过修复行写入：{error}", exc_info=True)
                return
            info = infos.get(id(record)) or {}
            if info.get("landed") is not False:
                return
            record["landed"] = False
            try:
                from ...core.retry_index import record_to_index_row
            except Exception as error:  # noqa: BLE001 - 索引模块不可用时只记日志
                logger.debug(f"重试索引模块不可用，修复行未写入：{error}", exc_info=True)
                return
            row = record_to_index_row(record, "成功")
            if row is None:
                return
            try:
                get_store = getattr(self, "_get_data_store", None)
                if callable(get_store):
                    get_store().repositories.retry_index.upsert_row(row)
                    logger.warning(
                        f"跨盘转存成功但落盘自检未通过，已记修复行："
                        f"{record.get('file_name') or pending_key}"
                    )
            except Exception as error:  # noqa: BLE001 - 索引写失败不阻塞成功结算
                logger.debug(f"修复行写重试索引失败：{error}", exc_info=True)

    def _log_episode_telemetry(
                self,
                item: Dict[str, Any],
                pending_key: str,
                outcome: str,
                now: float,
        ) -> None:
            """终态耗时行（1.12.17 Phase 0-10，速度面验收的观测手段）。

            一集只在终态记一行：总耗时、下载段、MP 整理等待段（有 MP 整
            理身份时）+ 进程累计 115 API 快照。MP 整理内的上传发生在 MP
            链里，不在插件计时内——那段就是“整理等待”。只在终态记
            （提交成功 / abort / 死任务），重试中途不记，避免刷屏。
            计量是观测手段：telemetry 解析失败时静默跳过，绝不能影响结算。
            """
            try:
                from ...telemetry import api_meter, format_snapshot
            except Exception:
                return
            try:
                now = float(now) if now else time.time()
                file_name = str(item.get("file_name") or pending_key)
                created_at = float(item.get("created_at") or now)
                total = max(0.0, now - created_at)
                segments = [f"总={total:.1f}s"]
                downloaded_at = item.get("download_completed_at")
                if downloaded_at:
                    segments.append(
                        f"下载={max(0.0, float(downloaded_at) - created_at):.1f}s"
                    )
                mp_organize = item.get("mp_organize")
                if isinstance(mp_organize, dict) and mp_organize.get("triggered_at"):
                    segments.append(
                        "整理等待="
                        f"{max(0.0, now - float(mp_organize['triggered_at'])):.1f}s"
                    )
                size = item.get("size") or item.get("file_size")
                size_text = ""
                if size:
                    size_text = f" {float(size) / 1048576:.2f}MB"
                ep_text = ""
                try:
                    season = int(item.get("season") or 0)
                    episode = int(item.get("episode") or 0)
                    if season and episode:
                        ep_text = f" S{season:02d}E{episode:02d}"
                except (TypeError, ValueError):
                    ep_text = ""
                logger.info(
                    f"集耗时：{file_name}{ep_text}{size_text} 结果={outcome} "
                    f"{' '.join(segments)} "
                    f"累计={format_snapshot(api_meter.snapshot())}"
                )
            except Exception as error:
                logger.debug(f"集耗时记录失败：{error}", exc_info=True)

    def _finalize_ready_item(
                self,
                item: Dict[str, Any],
                pending_key: str,
                strm_path: Optional[Path],
                media: Any,
                media_data: Dict[str, Any],
                ctx: PostprocessBatchContext,
        ) -> None:
            """处理就绪项的洗版旧文件删除并最终提交。"""
            is_replacement = item.get("upgrade") and str(
                item.get("upgrade_mode") or self._upgrade_mode
            ) != "coexist"
            if is_replacement and self._cloud_batch_mutations:
                backup_id = self._upgrade_old_file_id(
                    item, lambda d: self._cloud_directory_snapshot(d, ctx.directory_snapshots)
                )
                if backup_id:
                    ctx.upgrade_delete_batch[pending_key] = {
                        "item": item,
                        "file_id": backup_id,
                        "strm_path": strm_path,
                        "media": media,
                        "media_data": media_data,
                    }
                    return
            if is_replacement and not self._delete_upgrade_old_file(
                    item, lambda d: self._cloud_directory_snapshot(d, ctx.directory_snapshots)
            ):
                if self._finalize_failure(item, pending_key):
                    return
                self._schedule_finalize_retry(item, ctx.now)
                return
            self._commit_single_item(
                item, pending_key, strm_path, media, media_data, ctx
            )

    def _commit_mp_organize_success(
                self,
                item: Dict[str, Any],
                pending_key: str,
                dest_path: str,
                dest_parent: str,
                ctx: PostprocessBatchContext,
        ) -> None:
            """MP 整理历史已成功、模糊定位仍找不到文件时直接结算。

            文件已确认在媒体库（MP 整理历史成功是唯一账本），继续等定位不会
            有变化。文件名以 MP 历史 dest 为准同步；STRM 本轮尽量生成，生成
            不了记 WARNING（由后续 STRM 增量补齐兜底），不要静默丢 STRM。
            元数据刮削跳过：文件已由 MP 整理入库，插件按自己算的路径去刮削
            只会找错地方。
            """
            dest_name = Path(str(dest_path or "")).name
            if dest_name:
                item["file_name"] = dest_name
            item["moved_at"] = ctx.now
            media, media_data = self._owner.transfer_details._restore_pending_media_context(
                item, pending_key
            )
            strm_path = None
            if (
                    self._strm_generate_enabled
                    and self._strm_generator
                    and self._local_resource_path
                    and dest_parent
                    and dest_name
            ):
                try:
                    strm_path = self._owner._generate_strm(
                        dest_parent, dest_name
                    )
                except Exception as error:
                    logger.debug(
                        f"dest_missed 结算时 STRM 生成异常：{error}", exc_info=True
                    )
                    strm_path = None
                if not strm_path:
                    logger.warning(
                        "MP 整理已成功但文件定位不到，STRM 未生成"
                        "（待 STRM 增量补齐）："
                        f"{dest_path or pending_key}"
                    )
            self._finalize_ready_item(item, pending_key, strm_path, media, media_data, ctx)

    def _expire_overdue_pending_item(
                self, item: Dict[str, Any], pending_key: str, ctx: PostprocessBatchContext
        ) -> bool:
            """v1.26.0 绝对过期：自首次出现起超限仍未结算，强制 abort 进失败记录。

            时钟用 first_seen_at（重登记时保留，不可重置），不用 created_at。
            老记录缺 first_seen_at 时以 created_at 回填并记 INFO，本轮不直接
            过期（给主修复一次结算机会，下一轮再按回填值判定）。
            与 _abort_single_item 同口径：写失败历史、清队列、推任务终态、发失败通知。
            :return: 是否已过期 abort。
            """
            first_seen = item.get("first_seen_at")
            if first_seen is None:
                first_seen = float(item.get("created_at") or ctx.now)
                item["first_seen_at"] = first_seen
                logger.info(
                    f"后处理记录补记首次出现时间：{item.get('file_name') or pending_key}"
                )
                return False
            if ctx.now - float(first_seen) <= self._PENDING_ABSOLUTE_TIMEOUT_SECONDS:
                return False
            self._abort_single_item(
                item, pending_key,
                "后处理超时（超过 "
                f"{int(self._PENDING_ABSOLUTE_TIMEOUT_SECONDS // 3600)} 小时未完成）",
                ctx,
            )
            return True

    def _reconcile_pending_state(self, ctx: PostprocessBatchContext) -> Dict[str, int]:
            """将批次处理结果协调写回持久化存储，并更新前端任务进度状态。

            只做一件事：把 ctx.pending 里本批处理过的项与持久化存储里的同
            代项做字段差分同步（改了的字段写回、删了的字段清掉、已终态的项
            出队）。Phase 4 第 1 项：本方法绝不碰重试索引——终态写索引只
            允许 finalize（_write_terminal_state）、persist_sync_results
            与重试执行三处；这里即使看到失败项也不写行、不删行。
            """
            with self._offline_pending_lock:
                current_pending = self._get_data(self._OFFLINE_PENDING_KEY) or {}
                for pending_key in ctx.due_keys:
                    original_item = ctx.pending_snapshot.get(pending_key)
                    processed_item = ctx.pending.get(pending_key)
                    current_item = current_pending.get(pending_key)
                    if current_item is None or original_item is None:
                        continue
                    if current_item.get("_monitor_token") != ctx.monitor_token:
                        continue
                    generation = (
                        original_item.get("created_at"),
                        original_item.get("share_url"),
                        original_item.get("file_name"),
                        original_item.get("task_type"),
                    )
                    current_generation = (
                        current_item.get("created_at"),
                        current_item.get("share_url"),
                        current_item.get("file_name"),
                        current_item.get("task_type"),
                    )
                    if generation != current_generation:
                        continue
                    if processed_item is None:
                        current_pending.pop(pending_key, None)
                        continue
                    processed_item.pop("_monitor_token", None)
                    processed_item.pop("_monitor_until", None)
                    for field in set(original_item) | set(processed_item):
                        if original_item.get(field) == processed_item.get(field):
                            continue
                        if field in processed_item:
                            current_item[field] = copy.deepcopy(processed_item[field])
                        else:
                            current_item.pop(field, None)
                self._save_offline_pending(current_pending)
                pending_count = len(current_pending)

            result = {
                "checked": len(ctx.due_keys),
                "completed": ctx.completed,
                "failed": ctx.failed,
                "pending": pending_count,
            }
            task_items = {
                pending_key: item
                for pending_key in ctx.due_keys
                if (item := ctx.pending_snapshot.get(pending_key))
                   and self._postprocess_task_id(item)
            }
            if self._postprocess_task_update:
                for pending_key, item in task_items.items():
                    if pending_key in current_pending:
                        waiting_item = current_pending.get(pending_key) or item
                        is_offline = str(waiting_item.get("task_type") or "share") in {"magnet", "ed2k", "offline"}
                        retry_at = float(waiting_item.get("next_check_at") or ctx.now)
                        mins = max(1, int(max(0, retry_at - ctx.now) + 59) // 60)
                        wait_detail = f"等待离线下载完成（将在 {mins} 分钟后复查）" if is_offline else f"等待文件就绪（将在 {mins} 分钟后复查）"
                        self._postprocess_task_update(
                            self._postprocess_task_id(waiting_item),
                            _pending_key=pending_key,
                            postprocess_active=True,
                            postprocess_step="locate",
                            postprocess_detail=wait_detail,
                        )
                    else:
                        self._postprocess_task_update(
                            self._postprocess_task_id(item),
                            _pending_key=pending_key,
                            postprocess_active=False,
                            postprocess_detail="",
                        )
            # v1.29.7 阶段 1 修补 4：喂给离线监控的计数只含非漏斗行（开关开启时
            # 漏斗行由漏斗 worker 驱动）；result["pending"] 仍为总数（上报口径不变）。
            self._notify_offline_pending_changed(
                self._count_offline_monitor_pending(current_pending)
            )
            return result

    def _finalize_failure(
                self, item: Dict[str, Any], pending_key: str, max_failures: Optional[int] = None,
                now: Optional[float] = None, ready_at: Optional[float] = None,
                timeout_seconds: Optional[float] = None,
        ) -> bool:
            """记录一次后处理实际失败（如重命名/移动/定位缺失）。

            达到连续失败上限后返回 True，并将任务标记为死任务（finalize_dead），
            由后续监控扫描彻底移出队列并记录失败历史与通知，终止无限重试。

            阈值与超时只在 service.py（SyncHandler）定义一处：离线任务用
            _FINALIZE_MAX_FAILURES，其余用 _FINALIZE_MAX_FAILURES_LOCAL。
            now/ready_at/timeout_seconds 同时给出时，定位等待超时也判死——
            但超时只约束插件自己的定位/移动步骤；MP 整理等待走
            _poll_mp_organize_state（90 分钟总超时），不走这里。
            """
            task_type = str(item.get("task_type") or "share").strip().lower()
            is_offline = task_type in {"ed2k", "magnet", "offline"}
            threshold = max_failures if max_failures is not None else (
                self._FINALIZE_MAX_FAILURES if is_offline else self._FINALIZE_MAX_FAILURES_LOCAL
            )
            fail_count = int(item.get("fail_count") or 0) + 1
            item["fail_count"] = fail_count
            timed_out = (
                now is not None and ready_at is not None and timeout_seconds is not None
                and float(now) - float(ready_at) >= float(timeout_seconds)
            )
            if fail_count < threshold and not timed_out:
                return False
            if fail_count >= threshold:
                item["finalize_dead"] = True
                item["next_check_at"] = 0.0
                logger.error(
                    self._FINALIZE_DEAD_LOG.format(
                        fail_count, str(item.get("file_name") or pending_key)
                    )
                )
            return True
