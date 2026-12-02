# resume.py —— 断点续传状态：upload_id + 已完成分片号持久化。
"""断点续传状态（``ResumeStore``）。

``upload_id`` + 已完成分片号（分片号 → ETag）持久化到一个 JSON 文件。

3.7.8：明确砍掉跨次续传——``engine.upload_via_oss2`` 每次都全新
``init_multipart_upload`` 拿新 ``upload_id``，绝不复用旧 ``upload_id``、
绝不把旧 etag 交给新 ``upload_id``（旧实现按 object_name 匹配就认旧
分片，object_name 每次 init 都可能变，旧 etag 交给新 upload_id 会导致
complete 失败）。本类只保留同次 abort 后的状态记录（失败时保存本次已传
分片、成功时清除），不作为下一次上传的恢复依据。P115DiskX 本来就没有
跨次续传（upload_id 只在内存里，失败即 abort）。

- 路径由构造参数传入；默认在用户数据目录下
  （``~/.local/share/cloudsubscribex/driver-p115-resume.json``）。
- 写文件是原子的（写临时文件后 ``os.replace``），读损坏时返回空
  状态而不是抛错；线程安全（进程内一把锁）。
- 一条记录的形态：``{upload_id, object_name, bucket, local_path,
  size, part_size, parts: {分片号: etag}, updated_at}``。
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

#: 默认状态文件位置（插件数据目录下）。
DEFAULT_RESUME_PATH = (
    Path.home() / ".local" / "share" / "cloudsubscribex"
    / "driver-p115-resume.json"
)

__all__ = ["ResumeStore", "DEFAULT_RESUME_PATH"]


class ResumeStore:
    """断点续传状态的 JSON 持久化存储。

    ``key`` 由调用方定（建议 ``"{目标路径}:{大小}:{sha1}"``，同一文件
    多次上传共用一条记录）。全部方法都是实例方法。
    """

    def __init__(self, state_path: Any = None) -> None:
        self.state_path = Path(state_path) if state_path else DEFAULT_RESUME_PATH
        self._lock = threading.RLock()
        self._cache: Optional[Dict[str, Any]] = None

    # -- 内部 --

    def _read_all(self) -> Dict[str, Any]:
        """读全量状态（内存有缓存时直接返回；文件损坏返回空 dict）。"""
        with self._lock:
            if self._cache is not None:
                return dict(self._cache)
            data: Dict[str, Any] = {}
            try:
                if self.state_path.exists():
                    raw = self.state_path.read_text(encoding="utf-8")
                    parsed = json.loads(raw) if raw.strip() else {}
                    if isinstance(parsed, dict):
                        data = parsed
            except Exception as error:  # noqa: BLE001 - 状态损坏不阻塞上传
                logger.warning("读取断点续传状态失败（按空处理）：%s", error)
                data = {}
            self._cache = data
            return dict(data)

    def _write_all(self, data: Dict[str, Any]) -> None:
        """原子写全量状态（临时文件 + os.replace）。"""
        with self._lock:
            self.state_path.parent.mkdir(parents=True, exist_ok=True)
            tmp_path = self.state_path.with_suffix(".tmp")
            tmp_path.write_text(
                json.dumps(data, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            os.replace(tmp_path, self.state_path)
            self._cache = dict(data)

    # -- 公开接口 --

    def save(self, key: str, state: Dict[str, Any]) -> None:
        """保存一条上传状态（覆盖同 key 的旧记录）。"""
        data = self._read_all()
        record = dict(state or {})
        record["updated_at"] = time.time()
        parts = record.get("parts") or {}
        record["parts"] = {str(k): str(v) for k, v in dict(parts).items()}
        data[str(key)] = record
        self._write_all(data)

    def load(self, key: str) -> Optional[Dict[str, Any]]:
        """取一条上传状态；不存在返回 None。"""
        data = self._read_all()
        record = data.get(str(key))
        if not isinstance(record, dict):
            return None
        return dict(record)

    def mark_part(self, key: str, part_number: int, etag: Optional[str] = None) -> None:
        """标记一个分片已完成（写 ETag；无 ETag 时记空串占位）。"""
        data = self._read_all()
        record = data.get(str(key))
        if not isinstance(record, dict):
            record = {"upload_id": None, "parts": {}}
        parts = dict(record.get("parts") or {})
        parts[str(int(part_number))] = str(etag or "")
        record["parts"] = parts
        record["updated_at"] = time.time()
        data[str(key)] = record
        self._write_all(data)

    def completed_parts(self, key: str) -> Dict[int, str]:
        """取一条记录已完成的分片（{分片号: etag}）。"""
        record = self.load(key)
        if not record:
            return {}
        parts = record.get("parts") or {}
        result: Dict[int, str] = {}
        for number, etag in dict(parts).items():
            try:
                result[int(number)] = str(etag)
            except (TypeError, ValueError):
                continue
        return result

    def get_upload_id(self, key: str) -> Optional[str]:
        """取一条记录的 upload_id（无记录返回 None）。"""
        record = self.load(key)
        if not record:
            return None
        upload_id = record.get("upload_id")
        return str(upload_id) if upload_id else None

    def list_keys(self) -> List[str]:
        """列出全部有状态的 key。"""
        return list(self._read_all().keys())

    def clear(self, key: Optional[str] = None) -> None:
        """清一条记录（``key`` 为空时清空全部记录）。"""
        if key is None:
            self._write_all({})
            return
        data = self._read_all()
        data.pop(str(key), None)
        self._write_all(data)
