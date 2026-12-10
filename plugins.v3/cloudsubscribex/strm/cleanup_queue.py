"""STRM 清理待确认队列。

借鉴 p115strmhelper：删除前按批次入队，由插件 UI/Telegram 确认后执行，
避免大库遍历不完整时误删。状态存插件私有库 runtime_store。
"""

from __future__ import annotations

import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = None  # 由调用方注入或默认模块 logger


class StrmCleanupQueue:
    NAMESPACE = "strm_cleanup_queue"
    KEY = "batches"

    def __init__(self, store: Any = None, logger_obj: Any = None) -> None:
        self._store = store
        global logger
        logger = logger_obj or logger

    def _load(self) -> Dict[str, Any]:
        if self._store is None:
            return {"batches": []}
        load = getattr(self._store, "load", None)
        if not callable(load):
            return {"batches": []}
        value = load(self.KEY, {})
        return value if isinstance(value, dict) else {"batches": []}

    def _save(self, data: Dict[str, Any]) -> None:
        save = getattr(self._store, "save", None)
        if callable(save):
            save(self.KEY, data)

    def append_batch(self, paths: List[str], *, remove_file: bool = False,
                     remove_dir: bool = False, scope: str = "full",
                     note: str = "") -> str:
        data = self._load()
        batches = data.setdefault("batches", [])
        request_id = uuid.uuid4().hex[:12]
        batches.append({
            "request_id": request_id,
            "created_at": int(time.time()),
            "status": "pending",
            "scope": scope,
            "paths": [str(path or "") for path in paths if str(path or "")],
            "remove_unless_file": bool(remove_file),
            "remove_unless_dir": bool(remove_dir),
            "note": str(note or ""),
        })
        self._save(data)
        return request_id

    def list_batches(self, status: str = "pending") -> List[Dict[str, Any]]:
        batches = self._load().get("batches", [])
        if status == "all":
            return list(batches)
        return [batch for batch in batches if batch.get("status") == status]

    def get_batch(self, request_id: str) -> Optional[Dict[str, Any]]:
        for batch in self._load().get("batches", []):
            if batch.get("request_id") == request_id:
                return batch
        return None

    def cancel_batch(self, request_id: str) -> bool:
        data = self._load()
        for batch in data.get("batches", []):
            if batch.get("request_id") == request_id:
                batch["status"] = "canceled"
                batch["resolved_at"] = int(time.time())
                self._save(data)
                return True
        return False

    def execute_batch(self, request_id: str, *, on_deleted: Any = None,
                      remove_related: Any = None, remove_empty_dirs: Any = None) -> Dict[str, Any]:
        data = self._load()
        for batch in data.get("batches", []):
            if batch.get("request_id") != request_id:
                continue
            if batch.get("status") != "pending":
                return {"ok": False, "error": "batch not pending", "deleted": []}
            deleted: List[str] = []
            failed: List[str] = []
            for raw in batch.get("paths", []):
                path = Path(str(raw))
                try:
                    if path.is_file() and not path.is_symlink():
                        path.unlink(missing_ok=True)
                        deleted.append(str(path))
                        if batch.get("remove_unless_file") and callable(remove_related):
                            remove_related(path)
                        if batch.get("remove_unless_dir") and callable(remove_empty_dirs):
                            remove_empty_dirs(path)
                        if callable(on_deleted):
                            on_deleted(path)
                except Exception as error:  # noqa: BLE001 - 单文件失败不影响批次
                    failed.append(str(path))
                    if logger is not None:
                        logger.warning(f"STRM 清理待删执行失败：{path}，{error}")
            batch["status"] = "done"
            batch["resolved_at"] = int(time.time())
            batch["deleted"] = deleted
            batch["failed"] = failed
            self._save(data)
            return {"ok": True, "deleted": deleted, "failed": failed}
        return {"ok": False, "error": "batch not found", "deleted": []}
