"""dev.32 全量同步（目录镜像）+ 写队列。

写队列语义对齐 PSH ``__io_writer_worker``：缓冲 64 条批量落盘；
覆盖模式三档 ``skip`` / ``smart`` / ``always``（PSH ``never``=skip，
CSX dev.29 默认 smart）。目录镜像下一个 115 文件对应一个 STRM，
天然不重复；递归遍历见 ``pan_tree.py``。
"""

from __future__ import annotations

import logging
import os
import tempfile
import time
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Mapping, Optional

from .pan_tree import PanTreeScanError, iter_media_tree

logger = logging.getLogger(__name__)

__all__ = ["FullSyncService", "WriteQueue", "apply_overwrite_mode"]

VALID_MODES = ("skip", "smart", "always")


def apply_overwrite_mode(path: Path, content: str, mode: str) -> str:
    """写一条 STRM，返回 ``created`` / ``updated`` / ``skipped``。

    三档：skip=存在即跳；smart=读旧内容按 UTF-8 比对，一致才跳；
    always=无条件写。写盘原子替换（临时文件 + os.replace），避免
    Emby 读到半截内容。非法 mode 按 smart 兜底。
    """
    normalized = str(mode or "smart").strip().lower()
    if normalized not in VALID_MODES:
        normalized = "smart"
    path = Path(path)
    existed = path.exists()
    if existed:
        if normalized == "skip":
            return "skipped"
        if normalized == "smart":
            try:
                if path.read_text(encoding="utf-8", errors="replace") == content:
                    return "skipped"
            except OSError as error:  # noqa: BLE001 - 读失败按内容不一致重写
                logger.debug(f"STRM2 旧内容读取失败，按更新处理：{path}：{error}", exc_info=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent)
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(content)
        os.replace(temp_name, path)
    except Exception:
        try:
            os.unlink(temp_name)
        except OSError:  # noqa: silent
            pass
        raise
    return "created" if not existed else "updated"


class WriteQueue:
    """缓冲写队列：满 ``buffer`` 条自动刷盘，也可显式 flush/finish。"""

    def __init__(self, buffer: int = 64, overwrite_mode: str = "smart",
                 on_write: Optional[Callable[[Path], None]] = None) -> None:
        self.buffer_size = max(1, int(buffer or 64))
        self.overwrite_mode = str(overwrite_mode or "smart").strip().lower()
        if self.overwrite_mode not in VALID_MODES:
            self.overwrite_mode = "smart"
        self.on_write = on_write
        self.pending: List[tuple[Path, str]] = []
        self.stats: Dict[str, int] = {
            "created": 0, "updated": 0, "skipped": 0, "errors": 0,
        }
        self.written_paths: List[Path] = []

    def add(self, path: Any, content: str) -> None:
        self.pending.append((Path(path), str(content or "")))
        if len(self.pending) >= self.buffer_size:
            self.flush()

    def flush(self) -> None:
        pending, self.pending = self.pending, []
        for path, content in pending:
            try:
                outcome = apply_overwrite_mode(path, content, self.overwrite_mode)
            except OSError as error:
                self.stats["errors"] += 1
                logger.warning(f"STRM2 写盘失败：{path}：{error}")
                continue
            self.stats[outcome] = self.stats.get(outcome, 0) + 1
            if outcome in ("created", "updated"):
                self.written_paths.append(path)
                if self.on_write is not None:
                    self.on_write(path)

    def finish(self) -> Dict[str, Any]:
        self.flush()
        return dict(self.stats, written_paths=list(self.written_paths))


class FullSyncService:
    """目录镜像式全量同步。

    输入：115 媒体根 + 本地镜像根 + 驱动（DIRECTORY_READ）。逐条递归遍历
    的 ``FileEntry`` 规划镜像路径与内容，交给 ``WriteQueue`` 批量落盘。
    超时或读取失败时把不完整状态写入 ``state_store``（strm2 命名空间），
    下次从根重扫，已写文件由覆盖策略去重。
    """

    def __init__(
            self,
            generator: Any,
            provider: Any = None,
            *,
            state_store: Any = None,
            time_budget_seconds: float = 0.0,
            remove_unless_service: Any = None,
            media_refresh: Any = None,
            progress: Optional[Callable[[Dict[str, Any]], None]] = None,
    ) -> None:
        self.generator = generator
        self.provider = provider
        self.state_store = state_store
        self.time_budget_seconds = max(0.0, float(time_budget_seconds or 0.0))
        self.remove_unless_service = remove_unless_service
        self.media_refresh = media_refresh
        self.progress = progress
        self.last_stats: Dict[str, Any] = {}

    # ---- 断点（strm2 命名空间） ----
    def _state_key(self) -> str:
        root = str(getattr(self.generator, "mirror_root", "") or "")
        pan = str(getattr(self.generator, "pan_media_root", "/") or "/")
        return f"strm2:full:{root}|{pan}"

    def _load_state(self) -> Dict[str, Any]:
        load = getattr(self.state_store, "load", None)
        if not callable(load):
            return {}
        try:
            value = load(self._state_key(), {})
        except Exception as error:  # noqa: BLE001 - 断点不可用时按新轮走
            logger.debug(f"STRM2 断点读取失败：{error}", exc_info=True)
            return {}
        return dict(value) if isinstance(value, Mapping) else {}

    def _save_state(self, state: Dict[str, Any]) -> None:
        save = getattr(self.state_store, "save", None)
        if callable(save):
            try:
                save(self._state_key(), state)
            except Exception as error:  # noqa: BLE001 - 断点写入失败不阻断同步
                logger.warning(f"STRM2 断点保存失败：{error}")

    def current_state(self) -> Dict[str, Any]:
        """当前断点状态（/strm2/status 用；无断点返回空 dict）。"""
        state = self._load_state()
        return dict(state) if isinstance(state, dict) else {}
    def _clear_state(self) -> None:
        delete = getattr(self.state_store, "delete", None)
        if callable(delete):
            try:
                delete(self._state_key())
            except Exception as error:
                logger.warning("STRM2 断点清理失败：%s", error)
            return
        clear = getattr(self.state_store, "clear", None)
        if callable(clear):
            try:
                clear(self._state_key(), {})
            except Exception as error:  # noqa: BLE001 - 清断点失败不阻断同步
                logger.debug(f"STRM2 断点清理失败：{error}", exc_info=True)

    # ---- 主流程 ----
    def run(
            self,
            entries: Optional[Iterable[Any]] = None,
            *,
            overwrite_mode: Optional[str] = None,
            remove_unless: Optional[bool] = None,
            do_media_refresh: bool = True,
    ) -> Dict[str, Any]:
        """执行一次全量同步，返回统计 dict。

        ``entries`` 显式给定时跳过驱动遍历（供测试/断点恢复注入）；
        未给定时走 ``provider`` 的 DIRECTORY_READ 递归遍历。
        """
        mode = overwrite_mode or getattr(self.generator, "overwrite_mode", "smart") or "smart"
        stats: Dict[str, Any] = {
            "directories": 0, "files": 0, "created": 0, "updated": 0,
            "skipped": 0, "errors": 0, "interrupted": 0, "resumed": 0,
            "scan_complete": False, "incomplete": True, "scan_errors": [],
        }
        remote_scan = entries is None
        directories = set()
        started_ns = time.time_ns()
        if remote_scan:
            entries = iter_media_tree(
                str(getattr(self.generator, "pan_media_root", "/") or "/"),
                self.provider, refresh=True,
            )
        previous = self._load_state()
        if previous:
            stats["resumed"] = 1
        deadline = (
            time.monotonic() + self.time_budget_seconds
            if self.time_budget_seconds > 0 else None
        )
        queue = WriteQueue(
            buffer=int(getattr(self.generator, "writer_buffer", 0) or 64),
            overwrite_mode=mode,
        )
        expected: List[str] = []
        candidates = []
        interrupted = False
        try:
            for entry in entries:
                if deadline is not None and time.monotonic() >= deadline:
                    interrupted = True
                    break
                if getattr(entry, "is_dir", False):
                    stats["directories"] += 1
                    directories.add(entry.path)
                    continue
                stats["files"] += 1
                if getattr(self.generator, "upgrade_mode", None) == "largest":
                    candidates.append(entry)
                    continue
                try:
                    plan = self.generator.plan(entry)
                    if plan is None:
                        continue
                    expected.append(str(plan["path"].resolve(strict=False)))
                    if plan.get("skip"):
                        stats["skipped"] += 1
                        continue
                    queue.add(plan["path"], plan["content"])
                except Exception as error:  # noqa: BLE001 - 单条规划失败计入错误
                    stats["errors"] += 1
                    logger.warning(f"STRM2 规划失败：{getattr(entry, 'path', '')}：{error}")
            else:
                stats["scan_complete"] = True
        except PanTreeScanError as error:
            stats["scan_errors"].extend(error.errors)
            logger.warning(f"STRM2 全量树读取不完整：{error}")
        except Exception as error:  # noqa: BLE001 - 注入/惰性迭代器失败也不能触发清理
            stats["scan_errors"].append({
                "operation": "iterate",
                "path": str(getattr(self.generator, "pan_media_root", "/") or "/"),
                "message": str(error),
            })
            logger.warning(f"STRM2 全量树遍历失败：{error}")
        stats["errors"] += len(stats["scan_errors"])
        if interrupted:
            stats["interrupted"] = 1
            stats["scan_errors"].append({
                "operation": "budget",
                "path": str(getattr(self.generator, "pan_media_root", "/") or "/"),
                "message": "full scan time budget exhausted; retry from root",
            })
            stats['errors'] += 1
        if stats['scan_complete'] and not stats['errors'] and candidates:
            from .version_selection import select_versions
            try:
                chosen, _, suppressed = select_versions(self.generator, candidates)
                stats['suppressed_versions'] = suppressed
                for entry in chosen:
                    plan = self.generator.plan(entry)
                    if plan is None:
                        continue
                    expected.append(str(plan['path'].resolve(strict=False)))
                    if plan.get('skip'):
                        stats['skipped'] += 1
                    else:
                        queue.add(plan['path'], plan['content'])
            except Exception as error:
                stats['errors'] += 1
                logger.warning('STRM2 版本选择或写入失败：%s', error)
        queue.flush()
        for key in ('created', 'updated', 'skipped', 'errors'):
            stats[key] += queue.stats[key]
        written = queue.written_paths
        stats['expected_count'] = len(set(expected))
        stats['expected_paths'] = expected
        stats['written_paths'] = [str(path) for path in written]
        stats['incomplete'] = not stats['scan_complete'] or bool(stats['errors'])
        cleanup = self.remove_unless_service
        should_cleanup = bool(cleanup) and remove_unless is not False
        if queue.overwrite_mode == 'skip' and stats.get('suppressed_versions'):
            # An existing winner may still contain a stale URL in skip mode.
            should_cleanup = False
            stats['remove_unless'] = {'skipped': 'unverified_version', 'deleted': []}
        if stats["incomplete"]:
            # A partial 115 tree must never be interpreted as a deletion baseline.
            self._save_state({
                "incomplete": True,
                "scan_complete": bool(stats["scan_complete"]),
                "retry_from_root": True,
                "expected_paths": expected,
                "files": stats["files"],
                "errors": stats["errors"],
                "scan_errors": stats["scan_errors"],
                "started_at": time.time(),
            })
            if should_cleanup:
                stats["remove_unless"] = {"skipped": "incomplete_scan", "deleted": []}
        else:
            self._clear_state()
            if should_cleanup and remote_scan and getattr(cleanup, 'remove_dir', False) is True and cleanup.confirm_mode == 'none':
                from .reconcile import quarantine_stale
                try:
                    result = quarantine_stale(
                        self.generator.mirror_root, expected, directories,
                        scan_started_ns=started_ns, cleanup=cleanup,
                        on_deleted=getattr(self.generator, 'on_strm_deleted', None),
                    )
                except (OSError, ValueError) as error:
                    logger.warning('STRM2 目录隔离失败 %s', error)
                    result = {'incomplete': True, 'error': 'io_error'}
                stats['remove_unless'] = result
                if result.get('incomplete'):
                    stats['errors'] += 1
                    stats['incomplete'] = True
            elif should_cleanup:
                stats['remove_unless'] = cleanup.run(
                    expected_paths=expected, scope='full',
                    on_deleted=getattr(self.generator, 'on_strm_deleted', None),
                )
        if do_media_refresh and written and self.media_refresh is not None:
            stats['media_refresh'] = self.media_refresh.refresh(written)
        if self.progress is not None:
            self.progress(stats)
        self.last_stats = stats
        return stats
