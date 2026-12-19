"""dev.32 remove_unless 族（strm / file / dir + 阈值 + 稳定点 + 确认模式）。

语义照搬 PSH（与 CSX 旧 ``utils/strm_export.remove_unless_strms`` 对齐）：

* 待删 = 本地镜像树 .strm − 本轮期望集合；只删本地指针，不动网盘视频。
* 占比 ``rp = |本地数 − 期望数| / 本地数 × 100``（PSH
  ``compare_entry_counts`` 的数量差口径）；``rp > max_threshold`` 时
  先攒数据点，连续 3 次稳定（CV ≤ stable_threshold/100）才删。
* ``rp <= max_threshold`` 直接删；有失败 / 本地空 / 期望空 / 期望不到本地
  一半时一律跳过（dev.22 防误删）。
* ``confirm_mode=none`` 直接删；``plugin_ui`` 进确认队列；
  ``telegram`` 走 CSX 通知渠道（无渠道则降级 plugin_ui 并记日志）。
"""

from __future__ import annotations

import logging
import statistics
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Set

from .localtree import scan_local_tree

logger = logging.getLogger(__name__)

__all__ = ["RemoveUnlessService", "is_stable", "remove_unless_paths"]

CONFIRM_MODES = ("none", "plugin_ui", "telegram")
STABLE_POINTS = 3


def is_stable(counts: Iterable[int], stable_threshold: float) -> bool:
    """连续 3 个数据点的变异系数 ≤ 阈值（0 视为完全稳定）。"""
    values = [int(value) for value in counts]
    if len(values) < STABLE_POINTS:
        return False
    mean = statistics.mean(values[-STABLE_POINTS:])
    if mean == 0:
        return all(value == 0 for value in values[-STABLE_POINTS:])
    return statistics.pstdev(values[-STABLE_POINTS:]) / mean <= float(stable_threshold)


def remove_unless_paths(
        root: Any,
        expected_paths: Iterable[Any],
        *,
        history_store: Any = None,
        history_key: str = "",
        scope: str = "",
        max_threshold: float = 20,
        stable_threshold: float = 3,
        delete_related_files: bool = False,
        delete_empty_dirs: bool = False,
        has_failures: bool = False,
        dry_run: bool = False,
        on_deleted: Optional[Callable[[Path], None]] = None,
) -> Dict[str, Any]:
    """纯函数式 remove_unless：返回统计 + 待删/已删路径。"""
    result: Dict[str, Any] = {
        "local_count": 0, "expected_count": 0, "remove_count": 0,
        "ratio_percent": 0.0, "deleted": [], "deferred": False, "skipped": "",
    }
    base = Path(str(root or "")).expanduser()
    if not base.is_dir():
        result["skipped"] = "local_root_missing"
        return result
    local_tree = scan_local_tree(base, strm_only=True)
    local_paths = {
        str(entry.path.resolve()) for entry in local_tree.entries.values()
        if not entry.is_dir
    }
    expected: Set[str] = set()
    for path in expected_paths or ():
        text = str(path or "").strip()
        if not text:
            continue
        candidate = Path(text)
        expected.add(
            str(candidate.resolve()) if candidate.is_absolute()
            else str((base / candidate).resolve())
        )
    local_count = len(local_paths)
    expected_count = len(expected)
    remove_count = abs(local_count - expected_count)
    result.update({
        "local_count": local_count,
        "expected_count": expected_count,
        "remove_count": remove_count,
        "ratio_percent": (remove_count / local_count * 100) if local_count else 0.0,
    })
    if has_failures:
        result["skipped"] = "has_failures"
        return result
    if local_count == 0:
        result["skipped"] = "empty_local"
        return result
    if expected_count == 0:
        result["skipped"] = "empty_expected"
        return result
    if expected_count * 2 < local_count:
        result["skipped"] = "expected_too_small"
        result["deferred"] = True
        _save_history_store(history_store, history_key, [remove_count])
        return result

    def _load_history() -> List[int]:
        if history_store is None:
            return []
        try:
            saved = history_store.load(history_key, [])
        except Exception as error:  # noqa: BLE001 - 历史读失败按空处理
            logger.debug(f"STRM2 remove_unless 历史读取失败：{error}", exc_info=True)
            return []
        if not isinstance(saved, list):
            return []
        counts: List[int] = []
        for item in saved:
            try:
                counts.append(int(item))
            except (TypeError, ValueError):
                continue
        return counts

    def _save_history(counts: List[int]) -> None:
        _save_history_store(history_store, history_key, counts)

    if result["ratio_percent"] > float(max_threshold):
        counts = _load_history()
        counts.append(remove_count)
        if len(counts) < STABLE_POINTS:
            _save_history(counts)
            result.update(deferred=True, skipped="over_threshold_collecting")
            return result
        if not is_stable(counts, float(stable_threshold) / 100.0):
            _save_history([remove_count])
            result.update(deferred=True, skipped="unstable")
            return result
        _save_history([])
    else:
        if _load_history():
            _save_history([])

    to_delete = [path for path in local_paths if path not in expected]
    deleted: List[str] = []
    for text in to_delete:
        path = Path(text)
        if dry_run:
            deleted.append(text)
            continue
        try:
            path.unlink()
        except OSError as error:  # noqa: BLE001 - 单条失败不影响整批
            logger.debug(f"STRM2 remove_unless 删除失败：{path}：{error}", exc_info=True)
            continue
        deleted.append(text)
        if callable(on_deleted):
            try:
                on_deleted(path)
            except Exception as error:  # noqa: BLE001 - 登记失败不阻断后续清理
                logger.warning(f"STRM2 删除屏蔽登记失败：{path}：{error}")
        if delete_related_files:
            for suffix in (".nfo", ".jpg"):
                companion = path.with_suffix(suffix)
                try:
                    companion.unlink(missing_ok=True)
                except OSError as error:  # noqa: BLE001 - 关联文件失败忽略
                    logger.debug(f"STRM2 关联文件删除失败：{companion}：{error}", exc_info=True)
        if delete_empty_dirs:
            parent = path.parent
            while parent != base and base in parent.parents:
                try:
                    if any(parent.iterdir()):
                        break
                    parent.rmdir()
                except OSError:  # noqa: silent - 非空/权限不足时停
                    break
                parent = parent.parent
    result["deleted"] = deleted
    return result


def _save_history_store(history_store: Any, history_key: str, counts: List[int]) -> None:
    if history_store is None:
        return
    try:
        history_store.save(history_key, list(counts))
    except Exception as error:  # noqa: BLE001 - 持久化失败只记日志
        logger.debug(f"STRM2 remove_unless 历史保存失败：{error}", exc_info=True)


class RemoveUnlessService:
    """按配置驱动 remove_unless，plugin_ui 模式入 CSX 确认队列。"""

    def __init__(
            self,
            mirror_root: str,
            *,
            history_store: Any = None,
            cleanup_queue: Any = None,
            notify_fn: Optional[Callable[[str], bool]] = None,
            max_threshold: int = 20,
            stable_threshold: int = 3,
            remove_strm: bool = False,
            remove_dir: bool = False,
            remove_file: bool = False,
            confirm_mode: str = "none",
    ) -> None:
        self.mirror_root = str(mirror_root or "")
        self.history_store = history_store
        self.cleanup_queue = cleanup_queue
        self.notify_fn = notify_fn
        self.max_threshold = max(0, int(max_threshold or 0))
        self.stable_threshold = max(0, int(stable_threshold or 0))
        self.remove_strm = bool(remove_strm)
        self.remove_dir = bool(remove_dir)
        self.remove_file = bool(remove_file)
        self.confirm_mode = str(confirm_mode or "none").strip().lower()
        if self.confirm_mode not in CONFIRM_MODES:
            self.confirm_mode = "none"
        self.last_result: Dict[str, Any] = {}

    def run(
            self,
            *,
            expected_paths: Iterable[Any] = (),
            scope: str = "full",
            has_failures: bool = False,
            on_deleted: Optional[Callable[[Path], None]] = None,
    ) -> Dict[str, Any]:
        if not self.remove_strm:
            return {"skipped": "disabled"}
        effective_mode = self.confirm_mode
        if effective_mode == "telegram" and self.notify_fn is None:
            logger.warning(
                "STRM2 remove_unless：telegram 确认渠道未配置，降级为 plugin_ui"
            )
            effective_mode = "plugin_ui"
        dry_run = effective_mode != "none"
        result = remove_unless_paths(
            self.mirror_root,
            expected_paths,
            history_store=self.history_store,
            history_key=f"strm2:{scope}",
            scope=scope,
            max_threshold=self.max_threshold,
            stable_threshold=self.stable_threshold,
            delete_related_files=self.remove_file,
            delete_empty_dirs=self.remove_dir,
            has_failures=has_failures,
            dry_run=dry_run,
            on_deleted=on_deleted,
        )
        if result.get("deleted") and dry_run:
            if effective_mode == "telegram" and self.notify_fn is not None:
                try:
                    sent = bool(self.notify_fn(
                        f"STRM2 remove_unless（{scope}）待删 {len(result['deleted'])} 份"
                    ))
                except Exception as error:  # noqa: BLE001 - 通知失败降级 plugin_ui
                    logger.warning(f"STRM2 telegram 确认通知失败：{error}")
                    sent = False
                if not sent:
                    effective_mode = "plugin_ui"
            if effective_mode == "plugin_ui" and self.cleanup_queue is not None:
                append = getattr(self.cleanup_queue, "append_batch", None)
                if callable(append):
                    request_id = append(
                        list(result["deleted"]),
                        remove_file=self.remove_file,
                        remove_dir=self.remove_dir,
                        scope=f"strm2-{scope}",
                        note="dev.32 目录镜像 remove_unless 确认",
                    )
                    result["request_id"] = request_id
        self.last_result = result
        return result
