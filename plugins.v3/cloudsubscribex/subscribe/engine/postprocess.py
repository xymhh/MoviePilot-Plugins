"""离线任务完成检测与文件后处理。"""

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

from .postprocess_types import (  # noqa: F401 - 兼容旧导入
    DirectoryFileIndex,
    PostprocessBatchContext,
)
from .postprocess_magnet import PostprocessMagnetMixin
from .postprocess_organize import PostprocessOrganizeMixin
from .postprocess_terminal import PostprocessTerminalMixin
from .mp_organize import PLUGIN_TRIGGER_DOWNLOADER
from .utils import extract_ed2k_filename, normalize_season
from ...core import CloudDriveCapability, OwnerDelegator
from ...core.failure import apply_failure, failure_retryable_of
from ...search.subs_filter import anime_file_candidates
from ...utils import MediaFileParser
from ...utils.strm_deletion_suppression import suppress_deleted_strm_path
from ..terminal import TerminalQueue






class PostprocessService(OwnerDelegator, PostprocessMagnetMixin, PostprocessTerminalMixin, PostprocessOrganizeMixin):
    """监控待处理文件并完成重命名、STRM和历史状态更新。"""

    _POSTPROCESS_STEPS = (
        ("locate", "检查并定位文件"),
        ("organize", "重命名与移动"),
        ("strm", "生成 STRM"),
        ("subtitle", "处理字幕"),
        ("metadata", "刮削元数据"),
        ("commit", "登记完成状态"),
        ("notify", "消息通知"),
    )

    _FINALIZE_DEAD_LOG = "文件后处理连续失败 {} 次，已终止重试：{}"
    _FINALIZE_DEAD_REASON = "文件后处理连续失败 {} 次，已停止自动重试"
    _FINALIZE_DEAD_TITLE = "网盘文件后处理失败"
    _FINALIZE_DEAD_TEXT = (
        "{}\n\n连续 {} 次后处理失败，已停止自动重试，"
        "请检查网盘文件与媒体目录状态"
    )

    def _supported_hash_algorithms(self) -> frozenset[str]:
        """动态获取当前目标网盘支持的文件哈希校验算法集合。"""
        cloud_drive = getattr(self, "_cloud_drive", None)
        if cloud_drive and cloud_drive.supports(CloudDriveCapability.RAPID_UPLOAD):
            try:
                rapid = cloud_drive.require(CloudDriveCapability.RAPID_UPLOAD)
                algorithms = getattr(rapid, "algorithms", None)
                if algorithms:
                    return frozenset(str(a).lower() for a in algorithms)
            except Exception:
                logger.debug("_supported_hash_algorithms 分支忽略异常", exc_info=True)
        return frozenset({"sha1", "md5"})

    def _cloud_directory_snapshot(
            self,
            cloud_dir: str,
            cache: Optional[Dict[str, Tuple[bool, DirectoryFileIndex]]] = None,
    ) -> Tuple[bool, DirectoryFileIndex]:
        """获取并缓存网盘目录下的文件双索引。"""
        normalized_dir = str(cloud_dir or "").rstrip("/")
        if cache is not None and normalized_dir in cache:
            return cache[normalized_dir]
        lookup = self._cloud_directories.resolve_directory(normalized_dir)
        algorithms = self._supported_hash_algorithms()
        if not lookup.checked:
            result = (False, DirectoryFileIndex(algorithms=algorithms))
        elif lookup.directory_id is None:
            result = (True, DirectoryFileIndex(algorithms=algorithms))
        else:
            listing = self._cloud_directories.list_directory(lookup.directory_id)
            if not listing.checked:
                result = (False, DirectoryFileIndex(algorithms=algorithms))
            else:
                result = (True, DirectoryFileIndex(listing.files, algorithms=algorithms))
        if cache is not None:
            cache[normalized_dir] = result
        return result

    @staticmethod
    def _postprocess_task_id(item: Dict[str, Any]) -> str:
        subscribe_id = int(item.get("subscribe_id") or 0)
        if subscribe_id > 0:
            return f"subscribe:{subscribe_id}"
        sub_key = str(item.get("sub_key") or "").strip()
        return f"media:{sub_key}" if sub_key else ""


    def _update_postprocess_progress(
            self,
            item: Dict[str, Any],
            pending_key: str,
            step: str,
            detail: str = "",
    ) -> None:
        """通过现有任务运行态推送当前文件和处理步骤。"""
        if not self._postprocess_task_update:
            return
        task_id = self._postprocess_task_id(item)
        if not task_id:
            return
        steps = self._postprocess_steps(item)
        step_index = next(
            (
                index for index, value in enumerate(steps)
                if value["key"] == step
            ),
            None,
        )
        if step_index is None:
            return
        self._postprocess_task_update(
            task_id,
            _pending_key=pending_key,
            current_file=str(item.get("file_name") or "").strip(),
            postprocess_active=True,
            postprocess_detail=str(detail or "").strip(),
            postprocess_step=step,
            postprocess_step_index=step_index,
            postprocess_step_total=len(steps),
            postprocess_steps=steps,
        )

    def _cleanup_failed_offline_task(
            self, item: Dict[str, Any], reason: str
    ) -> None:
        """失败后仅记录日志，保留离线任务及已下载文件，避免误删用户云端资产。"""
        task_id = str(item.get("task_id") or "").strip().upper()
        if not task_id:
            return
        logger.warning(
            f"Magnet 后处理未完成，保留离线任务及已下载文件：{task_id}，原因：{reason}"
        )

    @staticmethod
    def _upgrade_backup_name(file_name: str, task_id: str) -> str:
        """仅在原文件名后追加短任务 ID，避免隐藏文件和冗长标记。"""
        source = Path(str(file_name or ""))
        short_id = "".join(
            value for value in str(task_id or "") if value.isalnum()
        )[:10]
        if not short_id:
            short_id = uuid.uuid4().hex[:10]
        return f"{source.stem}-{short_id}{source.suffix}"

    def _due_pending_keys(
            self,
            pending: Dict[str, Dict[str, Any]],
            now: float,
            force: bool = False,
            pending_keys: Optional[Set[str]] = None,
    ) -> List[str]:
        selected = set(pending_keys or [])
        return [
            key
            for key, item in pending.items()
            if (not selected or key in selected)
               and (bool(selected and key in selected) or now >= float(item.get("_monitor_until") or 0))
               and (force or now >= float(item.get("next_check_at") or 0))
        ]

    @staticmethod
    def _media_context_key(item: Dict[str, Any]) -> Optional[Tuple[Any, ...]]:
        subscribe_id = int(item.get("subscribe_id") or 0)
        if subscribe_id > 0:
            return "subscribe", subscribe_id
        sub_key = str(item.get("sub_key") or "").strip()
        if sub_key:
            return "sub_key", sub_key
        media_data = item.get("mediainfo") or {}
        media_id = (
                media_data.get("tmdb_id")
                or media_data.get("douban_id")
                or media_data.get("media_id")
        )
        if not media_id:
            return None
        return (
            "media",
            str(media_data.get("type") or ""),
            str(media_id),
            int(item.get("season") or 0),
        )

    @staticmethod
    def _offline_media_group_key(
            item: Dict[str, Any], pending_key: str
    ) -> Tuple[Any, ...]:
        media_data = item.get("mediainfo") or {}
        media_type = str(media_data.get("type") or item.get("type") or "")
        media_id = (
                media_data.get("tmdb_id")
                or media_data.get("douban_id")
                or media_data.get("media_id")
        )
        if media_id:
            return "media", media_type, str(media_id)
        title = str(media_data.get("title") or item.get("title") or "").strip()
        if title:
            return (
                "title",
                media_type,
                title.casefold(),
                str(media_data.get("year") or item.get("year") or ""),
            )
        subscribe_id = int(item.get("subscribe_id") or 0)
        if subscribe_id > 0:
            return "subscribe", subscribe_id
        sub_key = str(item.get("sub_key") or "").strip()
        if sub_key:
            return "sub_key", sub_key
        return "pending", pending_key

    def get_due_offline_task_groups(
            self,
            force: bool = False,
            pending_keys: Optional[Set[str]] = None,
    ) -> List[Dict[str, Any]]:
        """按媒体聚合当前到期任务；同一媒体由单个工作线程顺序处理。"""
        if not self._get_data:
            return []
        with self._offline_pending_lock:
            pending = self._get_data(self._OFFLINE_PENDING_KEY) or {}
        now = time.time()
        due_keys = self._due_pending_keys(
            pending, now, force=force, pending_keys=pending_keys
        )
        groups: Dict[Tuple[Any, ...], Dict[str, Any]] = {}
        for pending_key in due_keys:
            item = pending[pending_key]
            group_key = self._offline_media_group_key(item, pending_key)
            group = groups.setdefault(group_key, {
                "pending_keys": set(),
                "needs_offline": False,
                "task_ids": set(),
            })
            group["pending_keys"].add(pending_key)
            group["needs_offline"] = group["needs_offline"] or str(
                item.get("task_type") or "share"
            ) in {"ed2k", "magnet"}
            task_id = str(item.get("task_id") or "").strip().upper()
            if task_id:
                group["task_ids"].add(task_id)
        return list(groups.values())

    @staticmethod
    def _strm_file_ready(strm_path: Optional[Path]) -> bool:
        try:
            return bool(
                strm_path
                and strm_path.is_file()
                and strm_path.stat().st_size > 0
            )
        except OSError:
            return False

    def _delete_upgrade_old_strm(
            self,
            item: Dict[str, Any],
            replacement_path: Optional[Path] = None,
    ) -> None:
        """新 STRM 就绪后清理路径不同的旧版本 STRM。"""
        if not self._strm_generator or not self._local_resource_path:
            return
        old_dir = str(item.get("upgrade_old_cloud_dir") or "").strip()
        old_name = str(item.get("upgrade_old_file_name") or "").strip()
        if not old_dir or not old_name:
            return
        try:
            strm_path = self._strm_generator.local_path(
                local_root=self._local_resource_path,
                cloud_root=self._CLOUD_MEDIA_ROOT,
                cloud_dir=old_dir,
                file_name=old_name,
            )
            if replacement_path and (
                    strm_path.resolve(strict=False)
                    == replacement_path.resolve(strict=False)
            ):
                return
            if strm_path.is_file():
                strm_path.unlink()
                # v1.31.6：洗版清掉的旧版 .strm 也会触发 Emby
                # library.deleted，登记屏蔽——否则连锁会按季集匹配把
                # 刚入库的新版视频也删掉。
                suppress_deleted_strm_path(self, strm_path)
                logger.debug(f"洗版清理旧 STRM：{strm_path}")
        except (OSError, ValueError) as error:
            logger.debug(f"洗版清理旧 STRM 失败：{old_dir}/{old_name}，{error}", exc_info=True)


    def _replace_upgrade_file(
            self,
            item: Dict[str, Any],
            pending_key: str,
            target_file: Any,
            staging_dir: str,
            file_name: str,
            now: float,
            directory_snapshot,
    ) -> Optional[Any]:
        """将新文件移入目标位置；旧文件仅临时避让，等待最终提交删除。"""
        final_dir = str(item.get("cloud_dir") or "/").rstrip("/") or "/"
        old_dir = str(item.get("upgrade_old_cloud_dir") or final_dir).rstrip("/") or "/"
        old_name = str(item.get("upgrade_old_file_name") or "").strip()
        old_id = str(item.get("upgrade_old_file_id") or "").strip()
        backup_name = str(item.get("upgrade_backup_name") or "").strip()
        old_file = None
        if old_id or old_name:
            old_valid, old_index = directory_snapshot(old_dir)
            if old_valid:
                old_file = next(
                    (value for value in old_index.values()
                     if old_id and str(getattr(value, "id", "")) == old_id),
                    None,
                )
                old_file = old_file or old_index.get(old_name)

        if not item.get("upgrade_old_backed_up") and old_file and (
                str(getattr(old_file, "id", "")) != str(getattr(target_file, "id", ""))
        ):
            backup_name = backup_name or (
                self._upgrade_backup_name(
                    old_name, item.get("task_id") or pending_key
                )
            )
            logger.debug(
                f"洗版临时备份旧文件：{old_dir}/{old_name} -> {backup_name}"
            )
            if not self._cloud_mutations.rename_file(old_dir, old_file, backup_name):
                logger.debug(f"洗版替换无法备份旧文件：{old_dir}/{old_name}")
                return None
            item["upgrade_old_backed_up"] = True
            item["upgrade_backup_name"] = backup_name
            item["upgrade_old_file_id"] = str(getattr(old_file, "id", "") or old_id)

        if not item.get("moved_at"):
            if target_file.name != file_name:
                if not self._cloud_mutations.rename_file(staging_dir, target_file, file_name):
                    if item.get("upgrade_old_backed_up") and old_file:
                        if self._cloud_mutations.rename_file(old_dir, old_file, old_name):
                            item.pop("upgrade_old_backed_up", None)
                        else:
                            logger.error(
                                f"洗版新文件重命名失败且旧文件恢复失败：{old_dir}/{backup_name}"
                            )
                    self._schedule_finalize_retry(item, now)
                    return None
                item["staging_name"] = file_name
                target_file = self._cloud_query.get_cached_file(staging_dir, file_name)
                if not target_file:
                    self._schedule_finalize_retry(item, now)
                    return None
            moved_file = (
                target_file if staging_dir == final_dir
                else self._cloud_mutations.move_file(target_file, final_dir, file_name)
            )
            if not moved_file:
                if item.get("upgrade_old_backed_up") and old_file:
                    if self._cloud_mutations.rename_file(old_dir, old_file, old_name):
                        item.pop("upgrade_old_backed_up", None)
                    else:
                        logger.error(
                            f"洗版新文件移动失败且旧文件恢复失败：{old_dir}/{backup_name}"
                        )
                self._schedule_finalize_retry(item, now)
                return None
            item["moved_at"] = now
            target_file = self._dedupe_moved_duplicate(
                final_dir, file_name, moved_file
            )

        return target_file

    def _upgrade_old_file_id(
            self,
            item: Dict[str, Any],
            directory_snapshot,
    ) -> str:
        """解析已备份旧文件的真实 ID，供单个或批量回收复用。"""
        if item.get("upgrade_old_deleted") or not item.get("upgrade_old_backed_up"):
            return ""
        old_dir = str(
            item.get("upgrade_old_cloud_dir") or item.get("cloud_dir") or "/"
        ).rstrip("/") or "/"
        backup_name = str(item.get("upgrade_backup_name") or "").strip()
        backup_id = str(item.get("upgrade_old_file_id") or "").strip()
        if backup_id:
            return backup_id
        if not backup_name:
            return ""
        _, backup_index = directory_snapshot(old_dir)
        backup_file = backup_index.get(backup_name)
        return str(getattr(backup_file, "id", "") or "") if backup_file else ""

    def _delete_upgrade_old_file(
            self,
            item: Dict[str, Any],
            directory_snapshot,
    ) -> bool:
        """新文件及 STRM 就绪后，提交洗版并删除临时避让的旧文件。"""
        if item.get("upgrade_old_deleted") or not item.get("upgrade_old_backed_up"):
            return True
        old_dir = str(
            item.get("upgrade_old_cloud_dir") or item.get("cloud_dir") or "/"
        ).rstrip("/") or "/"
        backup_name = str(item.get("upgrade_backup_name") or "").strip()
        backup_id = self._upgrade_old_file_id(item, directory_snapshot)
        if backup_id and self._cloud_mutations.delete_file(backup_id):
            item["upgrade_old_deleted"] = True
        if item.get("upgrade_old_deleted"):
            logger.debug(f"洗版完成，已删除旧文件：{old_dir}/{backup_name}")
            return True
        logger.debug(f"洗版新文件已就绪，旧文件删除待重试：{old_dir}/{backup_name}")
        return False

    def _apply_replacement_deletion(
            self,
            item: Dict[str, Any],
            pending_key: str,
            media: Any,
    ) -> List[Dict[str, Any]]:
        """替换正式步骤（v1.29.1）：新版确认入库后才删旧版。

        只在 ``_commit_single_item`` 里调用（终态已写之后）。返回实际删除
        的旧版本（主旧版本 + 额外旧版本），每条只有真实字段（file_id /
        cloud_dir / file_name / file_size），供详情 ``replaced_from`` 与通知
        类型派生用。删失败只记 warning，不抛异常、不阻塞提交。

        主旧版本沿用 finalize 门的删除结果（``upgrade_old_deleted`` 为真
        才算删了）；额外旧版本在这里删——此前在 television/movie 转存成功
        块里删（新文件刚落盘、甚至离线提交刚登记时就删），失败/超时会丢旧版。
        """
        replaced: List[Dict[str, Any]] = []
        if item.get("upgrade_old_deleted"):
            old_id = str(item.get("upgrade_old_file_id") or "").strip()
            old_name = str(item.get("upgrade_old_file_name") or "").strip()
            old_dir = str(item.get("upgrade_old_cloud_dir") or "").strip()
            if old_id or old_name:
                replaced.append({
                    "file_id": old_id,
                    "cloud_dir": old_dir,
                    "file_name": old_name,
                    "file_size": int(item.get("upgrade_old_size") or 0),
                })
        extra_versions = item.get("dedup_extra_old_versions") or []
        if extra_versions:
            try:
                deleted = self._owner.episode_dedup._apply_episode_dedup(
                    list(extra_versions),
                    new_score=int(item.get("dedup_new_score") or 0),
                    new_size=int(item.get("dedup_new_size") or 0),
                    subscribe=None,
                    mediainfo=media,
                    season=int(item.get("season") or 0),
                    episode=int(item.get("episode") or 0),
                )
                replaced.extend(deleted or [])
            except Exception as error:  # noqa: BLE001 - 删旧失败不阻塞提交
                logger.warning(
                    f"洗版额外旧版本删除异常（已忽略）：{pending_key}，{error}"
                )
        return replaced




    def _extract_item_hash(self, item: Dict[str, Any]) -> str:
        """根据当前目标网盘动态支持的文件算法，从待办项中提取匹配的文件哈希。"""
        for algo in self._supported_hash_algorithms():
            val = item.get(f"source_{algo}") or item.get(algo)
            if val:
                return str(val).strip().upper()
        for fallback in ("source_sha1", "sha1", "source_md5", "md5"):
            val = item.get(fallback)
            if val:
                return str(val).strip().upper()
        return ""

    def _match_cloud_file_in_index(
            self,
            file_index: Any,
            candidate_names: List[str],
            target_hash: str,
            item: Optional[Dict[str, Any]] = None,
    ) -> Optional[Any]:
        """在已取到的文件索引里按 1–4 策略匹配（Phase 3a 第 5 项：
        单层快照与递归树共用的同一套匹配逻辑）。

        1. 精确名称 O(1)；2. 哈希 O(1)；3. 边界前后缀与网盘重名副本
        容错（如 URL 截断名、特殊编码名或 115 自动生成的 "(1)"、
        "_1" 副本）；4. 剧集季集 O(1) 索引智能定位。
        """
        # 1. 精确名称查找 (O(1))
        for name in candidate_names:
            if name and name in file_index:
                return file_index[name]

        # 2. 哈希查找 (O(1))
        clean_hash = str(target_hash or "").strip().upper()
        if clean_hash and hasattr(file_index, "get_by_hash"):
            found = file_index.get_by_hash(clean_hash)
            if found:
                return found

        # 3. 边界前后缀与网盘重名副本容错匹配 (如 URL 截断名、特殊编码名或 115 自动生成的 "(1)"、"_1" 副本)
        for candidate_name in candidate_names:
            if not candidate_name:
                continue
            cand_stem = Path(candidate_name).stem.lower()
            cand_ext = Path(candidate_name).suffix.lower()
            for fname, fobj in file_index.items():
                if candidate_name.endswith(fname) or fname.endswith(candidate_name):
                    return fobj
                fname_stem = Path(fname).stem.lower()
                fname_ext = Path(fname).suffix.lower()
                if cand_stem and fname_stem and (fname_stem.startswith(cand_stem) or cand_stem.startswith(fname_stem)):
                    if not cand_ext or not fname_ext or cand_ext == fname_ext:
                        return fobj

        # 4. 剧集季集 O(1) 索引智能定位 (避免重复对所有文件循环正则解析)
        if item:
            target_season = item.get("season")
            target_eps = item.get("success_episodes") or item.get("notification_episodes")
            target_ep = target_eps[0] if isinstance(target_eps, list) and target_eps else item.get("episode")
            if target_season is None or target_ep is None:
                for cand in candidate_names:
                    if cand:
                        se = MediaFileParser.extract_season_episode(cand)
                        if se:
                            if target_season is None:
                                target_season = se[0]
                            if target_ep is None:
                                target_ep = se[1]
                            break
            if target_season is not None and target_ep is not None:
                try:
                    t_season_int = int(target_season)
                    t_ep_int = int(target_ep)
                    if hasattr(file_index, "get_by_season_episode"):
                        found = file_index.get_by_season_episode(t_season_int, t_ep_int)
                        if found:
                            return found
                except (ValueError, TypeError):
                    logger.debug("_locate_cloud_file 分支忽略异常", exc_info=True)

        return None

    def _locate_cloud_files_in_tree(
            self, root_path: str, max_depth: int = 6
    ) -> List[Any]:
        """递归列出某目录树下的全部文件（Phase 3a 第 5 项：递归树定位
        的唯一原语；_locate_cloud_file 的递归策略与 magnet finalize
        共用）。列目录失败时返回 []（不抛），调用方按“没找到”处理。
        """
        root = str(root_path or "").strip()
        if not root:
            return []
        try:
            files = self._cloud_query.list_files_recursive(
                root, max_depth=max_depth
            )
        except Exception as error:
            logger.debug(f"递归列目录失败：{root}，{error}", exc_info=True)
            return []
        return list(files or [])

    def _locate_cloud_file(
            self,
            dir_path: str,
            candidate_names: List[str],
            target_hash: str,
            ctx: PostprocessBatchContext,
            item: Optional[Dict[str, Any]] = None,
            dest_path: Optional[str] = None,
            recursive: bool = False,
    ) -> Optional[Any]:
        """在指定网盘目录下定位目标物理文件（Phase 3a 第 5 项：唯一实现）。

        策略按顺序、命中即返：
        0. dest 策略（dest_path 非空时）：只对 dest 父目录取快照、按
           dest 文件名精确查；查不到直接返回 None，不进后续策略
           （dest 是 MP 历史的精确路径，模糊匹配会抓错文件）。
        1–4. 单层快照匹配（见 _match_cloud_file_in_index：精确名 /
           哈希 / 前后缀容错 / 季集索引）。
        5. 递归树策略（recursive=True 时）：递归列出 dir_path 下的
           文件树，对树里的文件复用同一套 1–4 策略。
        """
        if dest_path:
            dest = str(dest_path or "").strip()
            if not dest:
                return None
            dest_parent = str(Path(dest).parent)
            dest_name = Path(dest).name
            if not dest_name:
                return None
            valid, file_index = self._cloud_directory_snapshot(
                dest_parent, ctx.directory_snapshots
            )
            if not valid or not file_index or dest_name not in file_index:
                return None
            return file_index[dest_name]
        if not dir_path:
            return None
        valid, file_index = self._cloud_directory_snapshot(dir_path, ctx.directory_snapshots)
        # 只看 valid：空目录的快照是空 dict（falsy），但它是有效实测数据，
        # 仍要进递归树策略（文件可能在子目录里）；无效快照才直接返回。
        if not valid or file_index is None:
            return None
        found = self._match_cloud_file_in_index(
            file_index, candidate_names, target_hash, item
        )
        if found is not None:
            return found
        if not recursive:
            return None
        tree_files = self._locate_cloud_files_in_tree(dir_path)
        if not tree_files:
            return None
        return self._match_cloud_file_in_index(
            DirectoryFileIndex(tree_files), candidate_names, target_hash, item
        )


    def _locate_cloud_file_by_dest(
            self, dest_path: str, ctx: PostprocessBatchContext
    ) -> Optional[Any]:
        """按 MP 历史 dest 的完整嵌套路径直查文件。

        薄包装：唯一实现见 _locate_cloud_file 的 dest 策略（精确路径，
        不进模糊/季集兜底）。MP 整理出的文件在“剧名/Season 1/”两层
        子目录下，平铺扫描看不见；这里只对 dest 的父目录取一次单层
        快照、按精确文件名查。
        """
        return self._locate_cloud_file(
            "", [], "", ctx, dest_path=dest_path
        )

    def _has_existing_cloud_file(
            self, item: Dict[str, Any], pending_key: str, ctx: PostprocessBatchContext
    ) -> bool:
        """检查任务对应的物理文件是否已在暂存目录或最终媒体目录就位，命中时复用对象避免二次定位。"""
        task = ctx.task_map.get(str(item.get("task_id") or pending_key).upper())
        if bool(item.get("moved_at") or (task and task.get("completed"))):
            return True
        cached_file = ctx.moved_files.get(pending_key) or ctx.prepared_files.get(pending_key)
        if cached_file:
            return True
        staging_dir = str(item.get("staging_dir") or item.get("cloud_dir") or "/").rstrip("/") or "/"
        final_dir = str(item.get("cloud_dir") or "/").rstrip("/") or "/"
        task_name = str((task or {}).get("name") or "").strip()
        candidate_names = [
            str(item.get("file_name") or ""),
            str(item.get("staging_name") or ""),
            task_name,
            extract_ed2k_filename(str(item.get("share_url") or "")),
        ]
        target_hash = self._extract_item_hash(item)
        found = self._locate_cloud_file(staging_dir, candidate_names, target_hash, ctx, item=item)
        if found:
            ctx.prepared_files[pending_key] = found
            return True
        if final_dir != staging_dir:
            found = self._locate_cloud_file(final_dir, candidate_names, target_hash, ctx, item=item)
            if found:
                ctx.moved_files[pending_key] = found
                item["moved_at"] = ctx.now
                item["staging_dir"] = final_dir
                return True
        return False



    def _sync_finalize_outcome_to_monitor(
            self, item: Dict[str, Any], status: str, reason: str = "",
    ) -> None:
        """finalize 终态回写频道监控（Phase 4 第 7 项）。

        按 pending 项的 share_url 找监控条目；监控不可用（无插件宿主、
        监控未初始化、回写抛异常）时静默跳过，绝不阻塞终态结算。
        share_url 为空的项（本地文件、手动提交无链接等）没有监控条目
        可写，直接返回。
        """
        share_url = str(item.get("share_url") or "").strip()
        if not share_url:
            return
        plugin = getattr(self, "_plugin", None)
        if plugin is None:
            return
        try:
            from ...tg.monitor import get_channel_monitor

            monitor = get_channel_monitor(plugin)
            monitor.apply_finalize_outcome(
                share_url,
                int(item.get("subscribe_id") or 0),
                success=(status == "成功"),
                reason=reason,
                file_name=str(item.get("file_name") or ""),
            )
        except Exception as error:  # noqa: BLE001 - 监控回写失败不阻塞终态
            logger.debug(f"finalize 终态回写频道监控失败：{error}", exc_info=True)



    def get_pending_finalize_tasks(self) -> List[Dict[str, Any]]:
        """返回等待115文件就绪、重命名或生成STRM的持久任务。"""
        if not self._get_data:
            return []
        with self._offline_pending_lock:
            pending = self._get_data(self._OFFLINE_PENDING_KEY) or {}
            return [copy.deepcopy({**item, "pending_key": key}) for key, item in pending.items()]

    def delete_pending_finalize_tasks(
            self,
            pending_keys: Set[str],
            task_ids: Optional[Set[str]] = None,
    ) -> int:
        """删除用户明确取消的待后处理任务，并把失败终态记进重试索引。"""
        removed_keys, pending_count, removed_items = self._remove_pending_finalize_tasks(
            pending_keys,
            task_ids=task_ids,
        )
        if not removed_keys:
            return 0
        for pending_key, item in removed_items.items():
            self._write_terminal_state(
                item, pending_key, "失败", "后处理任务已由用户删除",
                sync_monitor=False,
            )
        self._notify_offline_pending_changed(pending_count)
        return len(removed_keys)

    def stop_pending_finalize_tasks(self, pending_keys: Set[str]) -> int:
        """安全停止后移除尚未提交的后处理任务，并把失败终态记进重试索引。"""
        removed_keys, pending_count, removed_items = self._remove_pending_finalize_tasks(
            pending_keys
        )
        if not removed_keys:
            return 0
        for pending_key, item in removed_items.items():
            self._write_terminal_state(
                item, pending_key, "失败", "后处理任务已由用户停止",
                sync_monitor=False,
            )
        self._notify_offline_pending_changed(pending_count)
        return len(removed_keys)

    def _remove_pending_finalize_tasks(
            self,
            pending_keys: Set[str],
            task_ids: Optional[Set[str]] = None,
    ) -> Tuple[Set[str], int, Dict[str, Dict[str, Any]]]:
        """仅移除待后处理状态；调用方负责写终态和状态通知。"""
        keys = {str(value or "").strip() for value in pending_keys if str(value or "").strip()}
        normalized_task_ids = {
            str(value or "").strip().upper()
            for value in (task_ids or set())
            if str(value or "").strip()
        }
        if (not keys and not normalized_task_ids) or not self._get_data:
            return set(), 0, {}
        with self._offline_pending_lock:
            pending = self._get_data(self._OFFLINE_PENDING_KEY) or {}
            removed_keys = {
                key for key, item in pending.items()
                if key in keys
                   or str((item or {}).get("task_id") or "").strip().upper()
                   in normalized_task_ids
            }
            if not removed_keys:
                return set(), self._count_offline_monitor_pending(pending), {}
            removed_items = {
                key: copy.deepcopy(pending[key]) for key in removed_keys
            }
            for key in removed_keys:
                pending.pop(key, None)
            self._save_offline_pending(pending)
            return removed_keys, self._count_offline_monitor_pending(pending), removed_items


    def _commit_single_item(
            self,
            item: Dict[str, Any],
            pending_key: str,
            strm_path: Optional[Path],
            media: Any,
            media_data: Dict[str, Any],
            ctx: PostprocessBatchContext,
    ) -> None:
        """单项后处理完成后立即结算终态并将通知入队，避免中途停止丢失已完成项。"""
        self._update_postprocess_progress(
            item, pending_key, "commit", "更新终态和订阅进度"
        )
        if item.get("upgrade") and str(
                item.get("upgrade_mode") or self._upgrade_mode
        ) != "coexist":
            self._delete_upgrade_old_strm(
                item, replacement_path=strm_path
            )
        self._write_terminal_state(item, pending_key, "成功")
        # v1.29.1：替换正式步骤——终态已写（新版已确认入库）后才删旧版。
        # 删失败只记 warning，不阻塞已入库的成功结果；replaced_from 供
        # 详情与通知类型派生（_notify_pending_file_finalized 在后）。
        try:
            replaced_from = self._apply_replacement_deletion(item, pending_key, media)
        except Exception as error:  # noqa: BLE001 - 删旧失败不阻塞提交
            logger.warning(f"洗版旧版本删除异常（已忽略）：{pending_key}，{error}")
            replaced_from = []
        if replaced_from:
            item["replaced_from"] = replaced_from
        self._queue_subscription_completion(item, media, media_data, ctx)
        detail = self._owner.transfer_details._notify_pending_file_finalized(
            item,
            pending_key,
            strm_path,
            mediainfo=media,
            media_data=media_data,
            finish_subscription=media is None,
            subscribe_cache=ctx.subscribe_cache,
        )
        if detail:
            ctx.finalized_details.append(detail)
            ctx.notification_contexts.append((item, pending_key))
            # v1.28.1：直出 strm 时补写一条 MP 整理历史（用户 2026-11-20
            # 定方向 A）。守卫在 backfill 内部：MP 真触发整理的分支
            # （mp_organize 带 triggered_at，MP 自己已写）与 skip_history
            # 项不写；3.8.0 起 CSX 自己整理的项（reason == "organized"，
            # 无 triggered_at）不再被跳过。写失败不阻断转存（backfill
            # 内部全程 try/except）。
            # v1.29.8 阶段 2 复核修正：这行调用不能删——阶段 2 开关关时 TG
            # 仍走直出 strm 路，MP 不写历史，删了 #/history 就看不到这些
            # 转存；漏斗 MP 整理项本来就被内部守卫跳过，恢复调用不会给
            # 漏斗项多写一行。补写服务本体保留到阶段 4 再删。
            try:
                self._owner.history_backfill.backfill_strm_history(
                    item=item,
                    strm_path=strm_path,
                    media=media,
                    media_data=media_data,
                    detail=detail,
                )
            except Exception as error:
                logger.debug(f"补写 MP 整理历史异常：{error}", exc_info=True)
        if not strm_path:
            logger.debug(f"文件后处理完成：{item.get('file_name') or pending_key}")
        ctx.pending.pop(pending_key, None)
        ctx.committed_keys.add(pending_key)
        task_id = self._postprocess_task_id(item)
        if task_id and self._postprocess_task_update:
            self._postprocess_task_update(
                task_id,
                _pending_key=pending_key,
                file_completed=True,
                postprocess_active=False,
                postprocess_detail="文件处理完成",
            )
        ctx.completed += 1
        self._log_episode_telemetry(item, pending_key, "成功", getattr(ctx, "now", None))

    def _abort_single_item(
            self,
            item: Dict[str, Any],
            pending_key: str,
            reason: str,
            ctx: PostprocessBatchContext,
            notify: bool = True,
    ) -> None:
        """单项后处理定位或执行失败后，彻底结算该项，失败记入重试索引，
        并通知前端停止该项。"""
        logger.warning(
            f"文件后处理失败并停止：{item.get('file_name') or pending_key}，原因：{reason}"
        )
        self._write_terminal_state(item, pending_key, "失败", reason)
        # 终态失败统一走已有的死任务失败通知口径（同一标题/文案、同一 _notify 开关）：
        # 此前只有 finalize_dead 路径会通知，直接 abort（定位失败、离线超时等）
        # 静默结算，用户收不到任何完成/失败通知——手动转存的跨盘文件一旦走到
        # 这里就表现为「下载完了但没有通知」。死任务路径的通知调用已并入此处，
        # 同一项只会通知一次；用户主动停止（notify=False）不发失败通知，
        # 停止流程本身已有「任务已停止」通知。
        if notify:
            self._notify_finalize_dead(item, pending_key)
        # 1.35.6：失败即删本地——跨盘只下载到本地的那份不再留着等
        # 「12 小时保留期」，否则上传卡死/整理超时会把下载盘吃满
        # （2026-11-24 实测：13 个文件 47GB 因为「MP 整理超时」全躺在
        # /downloads）。重试会重新下载，这是明确取舍。
        self._remove_local_download(item, pending_key, ctx)
        ctx.pending.pop(pending_key, None)
        ctx.committed_keys.add(pending_key)
        ctx.failed += 1
        self._log_episode_telemetry(item, pending_key, "失败", getattr(ctx, "now", None))
        task_id = self._postprocess_task_id(item)
        if task_id and self._postprocess_task_update:
            self._postprocess_task_update(
                task_id,
                _pending_key=pending_key,
                file_completed=True,
                item_failed=True,
                postprocess_active=False,
                postprocess_detail=f"定位失败：{reason}",
            )

    def _remove_local_download(
            self,
            item: Dict[str, Any],
            pending_key: str,
            ctx: PostprocessBatchContext,
    ) -> None:
        """失败即删本地下载文件（1.35.6）。

        只删「跨盘缓存目录里、名字与本次任务产物一致」的那份；同一文件仍被
        其它在途记录引用时跳过（同源多集复用同一缓存的情况）。
        """
        root = str(getattr(self, "_cross_transfer_download_path", "") or "").strip()
        if not root:
            return
        base = Path(root)
        if not base.is_dir():
            return
        names = []
        for key in ("staging_name", "file_name"):
            name = str((item or {}).get(key) or "").strip()
            if name and name not in names:
                names.append(name)
        if not names:
            return
        # 其它在途记录还引用同名文件时不删（避免打断兄弟任务）。
        for other_key, other in (ctx.pending or {}).items():
            if other_key == pending_key or not isinstance(other, dict):
                continue
            for key in ("staging_name", "file_name"):
                if str(other.get(key) or "").strip() in names:
                    logger.info(
                        f"整理失败，但本地文件仍被其它任务引用，暂不删除："
                        f"{other.get(key)}"
                    )
                    return
        deleted = 0
        freed = 0
        for name in names + [f"{name}.aria2" for name in names]:
            target = base / name
            try:
                if not target.is_file():
                    continue
                size = int(target.stat().st_size or 0)
                target.unlink()
                deleted += 1
                freed += size
            except OSError as error:  # noqa: BLE001 - 删不掉不影响失败结算
                logger.debug(
                    f"删除本地下载文件失败：{target}（{error}）", exc_info=True
                )
        if deleted:
            logger.info(
                f"整理失败已删除本地下载文件 {deleted} 个，"
                f"释放 {freed / (1024 * 1024):.1f} MB"
            )



    def _finalize_after_metadata(
            self,
            item: Dict[str, Any],
            pending_key: str,
            file_name: str,
            strm_path: Optional[Path],
            media: Any,
            media_data: Dict[str, Any],
            ctx: PostprocessBatchContext,
    ) -> None:
        """元数据刮削后推进最终确认。"""
        if (
                getattr(self, "_organize_after_transfer", True)
                and media
                and self._metadata_scraper
                and self._local_resource_path
                and (self._nfo_scrape_enabled or self._image_scrape_enabled)
        ):
            self._update_postprocess_progress(
                item, pending_key, "metadata", "刮削当前文件元数据"
            )
            self._scrape_metadata_batch([{
                "cloud_dir": item["cloud_dir"],
                "file_name": file_name,
                "notification_episodes": (
                    [item.get("episode")] if item.get("episode") else []
                ),
            }], media, season=item.get("season"))
        self._finalize_ready_item(
            item, pending_key, strm_path, media, media_data, ctx
        )


    def _count_offline_monitor_pending(self, pending) -> int:
        """离线监控服务的待终态行数。

        口径与 ``SyncHandler.count_offline_monitor_pending`` 一致：
        ``pending`` 可为待终态映射（key → item）或待终态行列表。
        """
        if isinstance(pending, dict):
            items = pending.values()
        else:
            items = pending or []
        return len(list(items))

    def _should_skip_for_stop(
            self, item: Dict[str, Any], pending_key: str, ctx: PostprocessBatchContext
    ) -> bool:
        """任务收到停止请求时，核验网盘中是否已有现成文件，保护已有物理文件不被遗弃。"""
        if not self._stop_requested():
            return False
        if not self._has_existing_cloud_file(item, pending_key, ctx):
            logger.info(f"任务停止：目标文件尚未就绪，安全跳过并终止：{item.get('file_name') or pending_key}")
            self._abort_single_item(
                item, pending_key, "任务已被用户主动停止，终止后处理", ctx,
                notify=False,
            )
            return True
        return False

    def _handle_finalize_dead_item(
            self, item: Dict[str, Any], pending_key: str, ctx: PostprocessBatchContext
    ) -> None:
        """处理达到连续失败上限的死任务。"""
        fail_count = int(item.get("fail_count") or 0)
        reason = self._FINALIZE_DEAD_REASON.format(fail_count)
        self._abort_single_item(item, pending_key, reason, ctx)





    def _fuzzy_locate_in_dest_parent(
            self,
            item: Dict[str, Any],
            pending_key: str,
            dest_path: str,
            dest_parent: str,
            ctx: PostprocessBatchContext,
    ) -> Optional[Any]:
        """在 MP 历史 dest 的父目录做模糊定位（哈希/前后缀/季集，含递归子目录）。

        dest 精确查找失败时调用：MP 会改名并嵌进子目录（剧集“剧名/Season 1/”、
        电影“电影名 (年份) {tmdbid}/”），平铺精确名查不到不代表文件不在库。
        命中返回文件对象，未命中返回 None（调用方以 MP 历史为准直接结算）。
        """
        parent = str(dest_parent or "").strip()
        if not parent:
            return None
        dest_name = Path(str(dest_path or "")).name
        candidate_names = [
            str(item.get("file_name") or ""),
            str(item.get("staging_name") or ""),
            dest_name,
            extract_ed2k_filename(str(item.get("share_url") or "")),
        ]
        res_file_list = (item.get("resource") or {}).get("file_list")
        if isinstance(res_file_list, list) and res_file_list:
            candidate_names.append(str(res_file_list[0]).strip())
        return self._locate_cloud_file(
            parent,
            candidate_names,
            self._extract_item_hash(item),
            ctx,
            item=item,
            recursive=True,
        )




    def _dispatch_due_item(
            self, item: Dict[str, Any], pending_key: str, ctx: PostprocessBatchContext
    ) -> None:
        """单项分发：离线类先轮询离线就绪，磁力走磁力收尾，其余走整理收尾。"""
        task_type = str(item.get("task_type") or "share").strip().lower()
        if task_type in {"magnet", "ed2k", "offline"}:
            task, ready = self._poll_offline_ready(item, pending_key, ctx)
            if not ready:
                return
            if task_type == "magnet":
                self._finalize_magnet_due_item(item, pending_key, ctx, task)
                return
        self._organize_and_finalize_single_item(item, pending_key, ctx)




    def monitor_offline_strm_tasks(
            self,
            force: bool = False,
            pending_keys: Optional[Set[str]] = None,
            offline_tasks: Optional[List[Dict[str, Any]]] = None,
            offline_tasks_valid: Optional[bool] = None,
    ) -> Dict[str, int]:
        """检查离线下载和网盘文件后处理；手动刷新可立即重试指定任务。"""
        try:
            ctx = self._prepare_postprocess_context(
                force=force,
                pending_keys=pending_keys,
                offline_tasks=offline_tasks,
                offline_tasks_valid=offline_tasks_valid,
            )
        except Exception as error:
            # v1.26.0：批次初始化异常不再直抛给调度器（只进主日志、插件侧
            # 静默），在插件日志记 ERROR 并返回带待处理数的 result，监控继续下一轮。
            logger.error(f"后处理批次初始化失败：{error}", exc_info=True)
            try:
                pending_count = len(self.get_pending_finalize_tasks())
            except Exception:
                pending_count = 0
            return {"checked": 0, "completed": 0, "failed": 0, "pending": pending_count}
        if not ctx:
            return {"checked": 0, "completed": 0, "failed": 0, "pending": 0}
        if not ctx.due_keys:
            return {"checked": 0, "completed": 0, "failed": 0, "pending": len(ctx.pending)}

        try:
            self._execute_batch_cloud_mutations(ctx)
            self._process_due_items(ctx)
            self._flush_batch_postprocess(ctx)
        finally:
            result = self._reconcile_pending_state(ctx)
        return result





    def _schedule_finalize_retry(self, item: Dict[str, Any], now: float) -> None:
        check_index = min(
            int(item.get("check_index") or 0) + 1,
            len(self._OFFLINE_CHECK_DELAYS) - 1,
        )
        item["check_index"] = check_index
        retry_at = now + self._OFFLINE_CHECK_DELAYS[check_index]
        if str(item.get("task_type") or "share") in {"ed2k", "magnet", "offline"}:
            created_at = float(item.get("created_at") or now)
            retry_at = min(retry_at, created_at + self._OFFLINE_TIMEOUT)
        item["next_check_at"] = retry_at
        retry_minutes = max(1, int(max(0, retry_at - now) + 59) // 60)
        logger.debug(
            f"文件后处理尚未完成：{item.get('file_name')}，"
            f"{retry_minutes} 分钟后复查"
        )


    def _notify_finalize_dead(
            self, item: Dict[str, Any], pending_key: str
    ) -> None:
        post_msg = getattr(self, "_post_message", None) or getattr(self, "post_message", None)
        if not post_msg or not getattr(self, "_notify", False):
            return
        try:
            post_msg(
                mtype=self._notification_type,
                title=self._FINALIZE_DEAD_TITLE,
                text=self._FINALIZE_DEAD_TEXT.format(
                    str(item.get("file_name") or pending_key),
                    max(1, int(item.get("fail_count") or 0)),
                ),
            )
        except Exception as error:
            logger.debug(f"后处理失败通知发送异常：{error}", exc_info=True)
