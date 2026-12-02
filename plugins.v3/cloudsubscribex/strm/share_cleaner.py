# share_cleaner.py —— 分享 STRM 失效清理（#46 strm，A 项）。
"""分享 STRM 失效清理：扫描 → 逐个校验 → 待确认队列 → 执行删除。

原版 115STRM X 的闭环是扫描 → 批量校验 → 待确认队列 → 删除
（``helper/strm/share/cleaner.py``）；CSX 之前只有 ``strm/service.py:490``
``clean_share_strm`` 手动单次清理，没有定时清理闭环。

关键依赖差异（已核实）：原版批量校验走 P115Center 的
``share_validate_snap``，CSX 没有 P115Center——这里改逐个调
``drive/p115/share.py`` 的 ``ShareService.check_share_status``
（内部走 ``client.share_snap`` + ``_rate_limited_call`` 限流 +
``_share_status_cache`` 状态缓存），按分享组分批、组间 sleep，防 115 限流。

注意：``emby/rules.py:383`` 的 ``parse_strm_content`` 只认 pickcode /
直链，不出分享三元组（share_code / receive_code / id）；分享 STRM 内容
是 ``/redirect?share_code=…&receive_code=…&id=…``，这里按 query 直接解析
（与 ``strm/export_tree.py`` 的 ``_strm_content_valid`` 同口径）。

删除只走一条实现：``StrmService.delete_share_strm_files``（与
``clean_share_strm`` 共用，见 ``strm/service.py``）；本模块不自己删文件。
执行删除前经 ``on_strm_deleted`` / 服务内屏蔽登记防 v1.31.6 事故重现
（登记逻辑在服务侧，与 ``clean_share_strm`` 同路）。
"""

from __future__ import annotations

import time
import uuid
from pathlib import Path
from threading import Lock
from typing import Any, Callable, Dict, Iterable, List, Optional
from urllib.parse import parse_qs, urlsplit

from app.log import logger

__all__ = [
    "ShareStrmCache",
    "ShareStrmCleaner",
    "build_share_url",
    "parse_share_strm_content",
]

#: 分享缓存命名空间（插件私有库 runtime_store）。
SHARE_CACHE_NAMESPACE = "share_strm_cache"
#: 清理状态命名空间（待确认批次 / 上次摘要 / 缺失媒体登记）。
CLEANUP_STATE_NAMESPACE = "share_strm_cleanup"
#: 分享缓存上限：超了丢最旧的，永不无限增长。
SHARE_CACHE_MAX_ENTRIES = 5000
#: 缺失媒体登记上限。
MISSING_MEDIA_MAX_ENTRIES = 500
#: 默认分批大小：每批校验的分享组数（组间 sleep 减速）。
DEFAULT_BATCH_SIZE = 20
#: 默认校验间隔（秒）：逐个 share_snap 之间的停顿，防 115 限流。
DEFAULT_CHECK_INTERVAL_SECONDS = 0.5


def parse_share_strm_content(text: str) -> Optional[Dict[str, str]]:
    """解析分享型 STRM 内容，返回分享三元组；不是分享 STRM 返回 None。"""
    content = str(text or "").strip().lstrip("\ufeff").strip()
    if not content:
        return None
    first_line = content.splitlines()[0].strip()
    if not first_line.startswith(("http://", "https://")):
        return None
    try:
        query = parse_qs(urlsplit(first_line).query, keep_blank_values=True)
    except Exception:  # noqa: BLE001 - 解析失败即不是分享 STRM
        return None

    def _first(key: str) -> str:
        values = query.get(key) or []
        return str(values[0] or "").strip() if values else ""

    share_code = _first("share_code")
    receive_code = _first("receive_code")
    file_id = _first("id")
    if not (share_code and receive_code and file_id):
        return None
    return {
        "share_code": share_code,
        "receive_code": receive_code,
        "file_id": file_id,
        "file_name": _first("file_name"),
    }


def build_share_url(share_code: str, receive_code: str) -> str:
    """由分享码拼回 115 分享链接（供 check_share_status 校验用）。"""
    from urllib.parse import urlencode

    return (
        f"https://115.com/s/{share_code}?"
        f"{urlencode({'password': str(receive_code or '')})}"
    )


def _status_field(status: Any, name: str, default: Any = None) -> Any:
    """ShareLinkStatus 对象或 dict 两种形态都读得到。"""
    if isinstance(status, dict):
        return status.get(name, default)
    return getattr(status, name, default)


class ShareStrmCache:
    """分享 STRM 缓存：``{share_code:receive_code:id} → {size, sha1}``。

    生成分享 STRM 时登记（见 ``StrmService.generate_share_strm``）；
    MP 整理覆盖判断（TransferOverwriteCheck）时查真实大小；
    分享失效删除时按需清掉对应登记（``delete_organize_records``）。
    持久化走插件私有库 ``runtime_store("share_strm_cache")``，未给时只放内存。
    """

    def __init__(self, store: Any = None) -> None:
        self._store = store
        self._entries: Dict[str, Dict[str, Any]] = {}
        if store is not None:
            try:
                loaded = store.load("entries", {}) or {}
                if isinstance(loaded, dict):
                    self._entries = {
                        str(key): dict(value)
                        for key, value in loaded.items()
                        if isinstance(value, dict)
                    }
            except Exception as error:  # noqa: BLE001 - 缓存读失败按空走
                logger.debug(f"分享缓存加载失败，按空缓存处理：{error}")

    @staticmethod
    def cache_key(share_code: str, receive_code: str, file_id: str) -> str:
        return f"{share_code}:{receive_code}:{file_id}"

    def register(
            self, share_code: str, receive_code: str, file_id: str,
            size: Any = None, sha1: str = "",
    ) -> None:
        key = self.cache_key(share_code, receive_code, str(file_id or ""))
        if not share_code or not file_id:
            return
        try:
            size_value = int(size) if size is not None else 0
        except (TypeError, ValueError):
            size_value = 0
        self._entries[key] = {
            "size": max(0, size_value),
            "sha1": str(sha1 or ""),
        }
        if len(self._entries) > SHARE_CACHE_MAX_ENTRIES:
            oldest = next(iter(self._entries), None)
            if oldest is not None:
                self._entries.pop(oldest, None)
        self._persist()

    def lookup(
            self, share_code: str, receive_code: str, file_id: str,
    ) -> Optional[Dict[str, Any]]:
        entry = self._entries.get(
            self.cache_key(share_code, receive_code, str(file_id or ""))
        )
        return dict(entry) if entry else None

    def drop(self, share_code: str, receive_code: str, file_id: str) -> bool:
        removed = self._entries.pop(
            self.cache_key(share_code, receive_code, str(file_id or "")), None,
        ) is not None
        if removed:
            self._persist()
        return removed

    def drop_share(self, share_code: str, receive_code: str) -> int:
        prefix = f"{share_code}:{receive_code}:"
        doomed = [key for key in self._entries if key.startswith(prefix)]
        for key in doomed:
            self._entries.pop(key, None)
        if doomed:
            self._persist()
        return len(doomed)

    def _persist(self) -> None:
        if self._store is None:
            return
        try:
            self._store.save("entries", dict(self._entries))
        except Exception as error:  # noqa: BLE001 - 缓存写失败不影响主流程
            logger.debug(f"分享缓存持久化失败：{error}")


class _StateBucket:
    """清理状态存取：优先走插件私有库 runtime_store，否则放内存。"""

    def __init__(self, state_store: Any = None) -> None:
        self._memory: Dict[str, Any] = {}
        self._store = None
        if state_store is not None:
            runtime_store = getattr(state_store, "runtime_store", None)
            if callable(runtime_store):
                try:
                    self._store = runtime_store(CLEANUP_STATE_NAMESPACE)
                except Exception as error:  # noqa: BLE001
                    logger.debug(f"分享清理状态库初始化失败，用内存：{error}")
            elif hasattr(state_store, "load") and hasattr(state_store, "save"):
                self._store = state_store

    def load(self, key: str, default: Any = None) -> Any:
        if self._store is not None:
            try:
                return self._store.load(key, default)
            except Exception as error:  # noqa: BLE001
                logger.debug(f"分享清理状态读取失败：{key}：{error}")
        return self._memory.get(key, default)

    def save(self, key: str, value: Any) -> None:
        self._memory[key] = value
        if self._store is not None:
            try:
                self._store.save(key, value)
            except Exception as error:  # noqa: BLE001
                logger.debug(f"分享清理状态保存失败：{key}：{error}")


class ShareStrmCleaner:
    """分享 STRM 失效清理：扫描本地分享 STRM → 逐个校验 → 待确认 → 执行。

    ``delete_mode``：``confirm``（默认，失效先进待确认队列，人工执行）/
    ``immediate``（扫描到失效直接删除，需显式开）。``scan`` 与 ``execute``
    互斥（``already_running``），防止定时与手动重叠。
    """

    def __init__(
            self,
            *,
            roots: Iterable[str] = (),
            share_service: Any = None,
            strm_service: Any = None,
            state_store: Any = None,
            share_cache: Optional[ShareStrmCache] = None,
            media_refresh: Any = None,
            mediainfo_scheduler: Optional[Callable[..., int]] = None,
            delete_mode: str = "confirm",
            delete_nfo: bool = False,
            delete_empty_dirs: bool = False,
            delete_organize_records: bool = False,
            register_missing_media: bool = False,
            batch_size: int = DEFAULT_BATCH_SIZE,
            check_interval_seconds: float = DEFAULT_CHECK_INTERVAL_SECONDS,
            notify: Optional[Callable[[str, str], None]] = None,
    ) -> None:
        self._roots = [str(root or "").strip() for root in roots if str(root or "").strip()]
        self._share_service = share_service
        self._strm_service = strm_service
        self._state = _StateBucket(state_store)
        self._share_cache = share_cache
        self._media_refresh = media_refresh
        self._mediainfo_scheduler = mediainfo_scheduler
        self._delete_mode = (
            "immediate" if str(delete_mode or "").strip().lower() == "immediate"
            else "confirm"
        )
        self._delete_nfo = bool(delete_nfo)
        self._delete_empty_dirs = bool(delete_empty_dirs)
        self._delete_organize_records = bool(delete_organize_records)
        self._register_missing_media = bool(register_missing_media)
        self._batch_size = max(1, int(batch_size or DEFAULT_BATCH_SIZE))
        self._check_interval_seconds = max(0.0, float(check_interval_seconds or 0))
        self._notify = notify
        self._lock = Lock()

    # -- 扫描 --

    def _iter_share_strms(self, roots: List[str]) -> Iterable[Path]:
        for root in roots:
            base = Path(root)
            if not base.is_dir():
                continue
            try:
                yield from (
                    path for path in base.rglob("*.strm") if path.is_file()
                )
            except OSError as error:  # noqa: BLE001 - 单个根遍历失败跳过
                logger.warning(f"分享 STRM 扫描遍历失败：{root}（{error}）")

    def _check_share(self, share_code: str, receive_code: str) -> Dict[str, Any]:
        """逐个校验一个分享：复用 ShareService.check_share_status（share_snap）。"""
        share_url = build_share_url(share_code, receive_code)
        check = getattr(self._share_service, "check_share_status", None)
        if not callable(check):
            return {"valid": False, "reason": "分享服务不可用，无法校验"}
        try:
            status = check(share_url)
        except Exception as error:  # noqa: BLE001 - 校验异常按未知处理，不误删
            return {"valid": False, "reason": f"校验异常：{error}", "unknown": True}
        if _status_field(status, "is_valid", False):
            return {"valid": True, "reason": ""}
        reason = str(_status_field(status, "error_message", "") or "").strip()
        if _status_field(status, "is_expired", False):
            reason = reason or "分享已过期"
        elif _status_field(status, "is_cancelled", False):
            reason = reason or "分享已取消"
        elif _status_field(status, "is_deleted", False):
            reason = reason or "分享文件已删除"
        else:
            reason = reason or str(_status_field(status, "status_text", "") or "分享已失效")
        return {"valid": False, "reason": reason}

    def scan(self, roots: Optional[Iterable[str]] = None) -> Dict[str, Any]:
        """扫描分享 STRM 并逐个校验；失效默认进待确认队列。"""
        if not self._lock.acquire(blocking=False):
            return {"success": False, "already_running": True,
                    "message": "已有分享 STRM 清理在运行"}
        started_at = time.time()
        try:
            return self._scan_locked(roots, started_at)
        finally:
            self._lock.release()

    def _scan_locked(
            self, roots: Optional[Iterable[str]], started_at: float,
    ) -> Dict[str, Any]:
        scan_roots = (
            [str(root or "").strip() for root in roots if str(root or "").strip()]
            if roots is not None else list(self._roots)
        )
        summary: Dict[str, Any] = {
            "success": True,
            "scanned": 0,
            "share_groups": 0,
            "valid": 0,
            "invalid": 0,
            "pending": 0,
            "deleted": 0,
            "skipped_not_share": 0,
            "invalid_content": 0,
            "unknown": 0,
            "delete_mode": self._delete_mode,
            "batch_id": "",
            "started_at": started_at,
        }
        if not scan_roots:
            summary["message"] = "未配置分享 STRM 清理目录"
            self._save_summary(summary, started_at)
            return summary
        if self._share_service is None:
            summary["success"] = False
            summary["message"] = "分享服务未就绪，无法校验分享状态"
            self._save_summary(summary, started_at)
            return summary

        grouped: Dict[tuple, List[Dict[str, Any]]] = {}
        for path in self._iter_share_strms(scan_roots):
            summary["scanned"] += 1
            try:
                content = path.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                summary["invalid_content"] += 1
                continue
            parsed = parse_share_strm_content(content)
            if parsed is None:
                summary["skipped_not_share"] += 1
                continue
            key = (parsed["share_code"], parsed["receive_code"])
            grouped.setdefault(key, []).append({
                "path": str(path),
                "share_code": parsed["share_code"],
                "receive_code": parsed["receive_code"],
                "file_id": parsed["file_id"],
                "file_name": parsed["file_name"] or path.stem,
            })
        summary["share_groups"] = len(grouped)

        invalid_items: List[Dict[str, Any]] = []
        checked = 0
        for (share_code, receive_code), items in sorted(grouped.items()):
            result = self._check_share(share_code, receive_code)
            checked += 1
            if checked % self._batch_size == 0:
                logger.info(
                    f"分享 STRM 校验进度：{checked}/{len(grouped)} 个分享"
                )
            if self._check_interval_seconds > 0 and checked < len(grouped):
                time.sleep(self._check_interval_seconds)
            if result.get("valid"):
                summary["valid"] += len(items)
                continue
            if result.get("unknown"):
                summary["unknown"] += len(items)
                continue
            summary["invalid"] += len(items)
            for item in items:
                invalid_items.append({**item, "reason": result.get("reason", "")})
        if invalid_items and self._register_missing_media:
            self._register_missing(invalid_items)
        if invalid_items and self._delete_mode == "immediate":
            deleted = self._execute_items(invalid_items, batch_id="")
            summary["deleted"] = deleted.get("removed", 0)
        elif invalid_items:
            batch_id = uuid.uuid4().hex[:12]
            batch = {
                "batch_id": batch_id,
                "status": "pending",
                "created_at": time.time(),
                "items": invalid_items,
            }
            self._state.save("pending_batch", batch)
            summary["pending"] = len(invalid_items)
            summary["batch_id"] = batch_id
        summary["message"] = (
            f"分享 STRM 扫描完成：{summary['scanned']} 个文件、"
            f"{summary['share_groups']} 个分享，有效 {summary['valid']}、"
            f"失效 {summary['invalid']}、待确认 {summary['pending']}、"
            f"已删 {summary['deleted']}"
        )
        self._save_summary(summary, started_at)
        if invalid_items and self._notify is not None:
            try:
                self._notify(
                    "分享 STRM 失效清理",
                    summary["message"]
                    + ("（已直接删除）" if self._delete_mode == "immediate"
                       else "（待确认后执行删除）"),
                )
            except Exception as error:  # noqa: BLE001 - 通知失败不影响结论
                logger.debug(f"分享清理通知失败：{error}")
        logger.info(summary["message"])
        return summary

    def _save_summary(self, summary: Dict[str, Any], started_at: float) -> None:
        summary["finished_at"] = time.time()
        summary["duration_seconds"] = round(summary["finished_at"] - started_at, 1)
        self._state.save("last_summary", dict(summary))

    def _register_missing(self, items: List[Dict[str, Any]]) -> None:
        """登记缺失媒体（供缺失媒体端点与后续补下使用）。"""
        existing = self._state.load("missing_media", []) or []
        if not isinstance(existing, list):
            existing = []
        known = {str(entry.get("path") or "") for entry in existing
                 if isinstance(entry, dict)}
        now = time.time()
        for item in items:
            if str(item.get("path") or "") in known:
                continue
            existing.append({
                "path": str(item.get("path") or ""),
                "share_code": item.get("share_code", ""),
                "receive_code": item.get("receive_code", ""),
                "file_id": item.get("file_id", ""),
                "file_name": item.get("file_name", ""),
                "reason": item.get("reason", ""),
                "registered_at": now,
            })
        self._state.save(
            "missing_media", existing[-MISSING_MEDIA_MAX_ENTRIES:],
        )

    # -- 待确认队列 --

    def pending(self) -> Optional[Dict[str, Any]]:
        """当前待确认批次，未建或已处理完返回 None。"""
        batch = self._state.load("pending_batch", None)
        if not isinstance(batch, dict) or batch.get("status") != "pending":
            return None
        return dict(batch)

    def cancel(self, batch_id: str) -> Dict[str, Any]:
        """取消待确认批次（不删除任何文件）。"""
        batch = self.pending()
        if batch is None or str(batch.get("batch_id") or "") != str(batch_id or ""):
            return {"success": False, "message": "待确认批次不存在或已处理"}
        batch["status"] = "cancelled"
        batch["cancelled_at"] = time.time()
        self._state.save("pending_batch", None)
        self._state.save("last_cancelled_batch", batch)
        logger.info(f"分享 STRM 待确认批次已取消：{batch_id}（{len(batch.get('items') or [])} 项）")
        return {"success": True, "batch_id": batch_id,
                "cancelled": len(batch.get("items") or [])}

    def execute(self, batch_id: str) -> Dict[str, Any]:
        """执行待确认批次的删除（claim 语义：批次只执行一次）。"""
        if not self._lock.acquire(blocking=False):
            return {"success": False, "already_running": True,
                    "message": "已有分享 STRM 清理在运行"}
        try:
            batch = self.pending()
            if batch is None or str(batch.get("batch_id") or "") != str(batch_id or ""):
                return {"success": False, "message": "待确认批次不存在或已处理"}
            batch["status"] = "executing"
            self._state.save("pending_batch", batch)
            items = list(batch.get("items") or [])
            result = self._execute_items(items, batch_id=batch_id)
            batch["status"] = "done"
            batch["finished_at"] = time.time()
            batch["result"] = result
            self._state.save("pending_batch", None)
            self._state.save("last_batch", batch)
            summary = self.last_summary() or {}
            summary["deleted"] = result.get("removed", 0)
            summary["batch_id"] = batch_id
            self._state.save("last_summary", summary)
            return {"success": True, "batch_id": batch_id, **result}
        finally:
            self._lock.release()

    def _execute_items(
            self, items: List[Dict[str, Any]], batch_id: str,
    ) -> Dict[str, Any]:
        """删除一批失效分享 STRM：只走 StrmService.delete_share_strm_files。"""
        delete = getattr(self._strm_service, "delete_share_strm_files", None)
        if not callable(delete):
            return {"success": False, "removed": 0, "missing": 0,
                    "message": "STRM 服务未就绪，无法执行删除"}
        paths = [Path(str(item.get("path") or "")) for item in items
                 if str(item.get("path") or "").strip()]
        try:
            result = delete(
                paths,
                delete_nfo=self._delete_nfo,
                delete_empty_dirs=self._delete_empty_dirs,
            ) or {}
        except Exception as error:  # noqa: BLE001 - 删除失败整体返回，不抛错
            logger.error(f"分享 STRM 批量删除失败：{error}")
            return {"success": False, "removed": 0, "missing": 0,
                    "message": f"删除失败：{error}"}
        removed_paths = result.get("removed_paths") or []
        removed = int(result.get("removed", 0) or 0)
        refreshed: Dict[str, Any] = {}
        if removed_paths and self._media_refresh is not None:
            refreshed = self._refresh_deleted(removed_paths)
            if refreshed and self._mediainfo_scheduler is not None:
                try:
                    self._mediainfo_scheduler(list(removed_paths), dict(refreshed))
                except Exception as error:  # noqa: BLE001 - 触发失败不影响删除结论
                    logger.debug(f"分享清理后媒体信息触发失败：{error}")
        if self._delete_organize_records and self._share_cache is not None:
            # 整理记录：MP 侧整理历史由 MP 自己管理，这里清的是本插件
            # 登记的分享缓存（生成时登记的 {size, sha1}），避免失效条目残留。
            dropped = 0
            for item in items:
                if self._share_cache.drop(
                        str(item.get("share_code") or ""),
                        str(item.get("receive_code") or ""),
                        str(item.get("file_id") or ""),
                ):
                    dropped += 1
            result["cache_dropped"] = dropped
        return {
            "success": True,
            "removed": removed,
            "missing": int(result.get("missing", 0) or 0),
            "removed_paths": [str(path) for path in removed_paths],
            "cache_dropped": result.get("cache_dropped", 0),
            "media_refresh": refreshed,
        }

    def _refresh_deleted(self, paths: List[Path]) -> Dict[str, Any]:
        refresh = getattr(self._media_refresh, "refresh_media_servers", None)
        if not callable(refresh):
            return {}
        try:
            return dict(refresh(paths=list(paths), update_type="Deleted") or {})
        except Exception as error:  # noqa: BLE001 - 刷新失败不影响删除结论
            logger.warning(f"分享清理后媒体服务器刷新失败：{error}")
            return {}

    # -- 摘要 / 缺失媒体 --

    def last_summary(self) -> Optional[Dict[str, Any]]:
        summary = self._state.load("last_summary", None)
        return dict(summary) if isinstance(summary, dict) else None

    def missing_media(self, limit: int = 100) -> List[Dict[str, Any]]:
        entries = self._state.load("missing_media", []) or []
        if not isinstance(entries, list):
            return []
        try:
            count = max(0, int(limit or 0))
        except (TypeError, ValueError):
            count = 100
        return [dict(entry) for entry in entries[-count:] if isinstance(entry, dict)]
