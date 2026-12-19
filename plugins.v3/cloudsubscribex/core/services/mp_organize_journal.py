"""Persist MP submission intent before calling MP; reconcile uncertain work read-only.

Uses the existing runtime repository and MpOrganizeTracker. No worker or second
MP queue: OfflineTaskService drives reconciliation through its registered timer.
"""
from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path, PurePosixPath
import copy
import hashlib
import json
import threading
import time
import uuid
from typing import Any, Dict, Optional

from .mp_organize_tracker import MpOrganizeTracker, MP_ORGANIZE_WAIT_TIMEOUT_SECONDS

_LOCK = threading.RLock()
_RUN_ID = uuid.uuid4().hex
_ACTIVE = {"submitting", "submitted", "unknown"}
# 失败和待复核只停止提交，不释放本地下载占位。允许 MP 人工修复后只读对账。
_RECHECK = _ACTIVE | {"failed", "manual_review"}
_RESERVED_DOWNLOADS = {}
_FAILED_SLOT_TTL_SECONDS = 7 * 24 * 60 * 60


def _holds_download_slot(record: dict) -> bool:
    """失败与人工复核行不阻塞新下载，活动整理继续占槽。"""
    return record.get("status") in _ACTIVE

def source_key(path: str, storage: str = "local", fingerprint: Any = None) -> str:
    identity = json.dumps(
        fingerprint, sort_keys=True, separators=(",", ":"), default=str
    ) if fingerprint else ""
    return hashlib.sha256(f"{storage}\0{path}\0{identity}".encode()).hexdigest()


def get_mp_organize_journal(owner: Any, required: bool = False):
    """Resolve the real plugin store; isolated legacy adapters may lack a host."""
    plugin = getattr(owner, "_plugin", None) or owner
    getter = getattr(plugin, "_get_data_store", None)
    if not callable(getter):
        if required or getattr(owner, "_plugin", None) is not None:
            raise RuntimeError("MP 整理持久存储不可用，尚未提交")
        return None
    return MpOrganizeJournal(getter().runtime_store("mp_organize_journal"))


class MpOrganizeJournal:
    def __init__(self, store: Any, tracker: Any = None):
        self.store = store
        self.tracker = tracker or MpOrganizeTracker()

    def _load(self) -> Dict[str, Any]:
        value = self.store.load("state")
        if value is None:
            return {"version": 1, "files": {}, "batches": {}}
        if not isinstance(value, dict) or value.get("version") != 1:
            raise RuntimeError("MP 整理持久状态格式异常，停止自动提交")
        if not isinstance(value.get("files"), dict) or not isinstance(value.get("batches"), dict):
            raise RuntimeError("MP 整理持久状态缺少文件清单，停止自动提交")
        return copy.deepcopy(value)

    def _save(self, state: Dict[str, Any]) -> None:
        result = self.store.save("state", copy.deepcopy(state))
        # RuntimeStateStore.save historically returns None. Verify its committed
        # value too, so a swallowed storage failure never authorizes a submit.
        if result is False or self.store.load("state") != state:
            raise RuntimeError("MP 整理状态未能持久化，停止自动提交")

    @contextmanager
    def download_slot(self, directory: str, limit: int):
        """同进程按下载目录预留。MP 登记后由持久回执接替下载占位。"""
        root = PurePosixPath(directory)
        with _LOCK:
            pending = sum(
                1 for record in self._load()["files"].values()
                if (record.get("src_storage") or "local") == "local"
                and root in PurePosixPath(record.get("src_path") or "").parents
                and _holds_download_slot(record)
            )
            reserved = _RESERVED_DOWNLOADS.get(root, 0)
            allowed = pending + reserved < limit
            if allowed:
                _RESERVED_DOWNLOADS[root] = reserved + 1
        try:
            yield allowed
        finally:
            if allowed:
                with _LOCK:
                    _RESERVED_DOWNLOADS[root] -= 1
                    if not _RESERVED_DOWNLOADS[root]:
                        del _RESERVED_DOWNLOADS[root]

    def get_file(self, path: str, storage: str = "local") -> Optional[Dict[str, Any]]:
        with _LOCK:
            files = self._load()["files"]
            legacy = files.get(source_key(path, storage))
            matches = [
                row for row in files.values()
                if row.get("src_path") == path
                and (row.get("src_storage") or "local") == storage
            ]
            if not matches:
                return legacy
            return max(
                matches,
                key=lambda row: row.get("triggered_at") or row.get("updated_at") or 0,
            )

    def files(self) -> list:
        with _LOCK:
            return list(self._load()["files"].values())

    def update_file(self, path: str, storage: str = "local", **fields: Any) -> None:
        with _LOCK:
            data = self._load()
            record_key = source_key(path, storage)
            key = record_key if record_key in data["files"] else next(
                (key for key, value in data["files"].items()
                 if value.get("src_path") == path
                 and (value.get("src_storage") or "local") == storage),
                None,
            )
            if key is None:
                return
            data["files"][key].update(copy.deepcopy(fields))
            self._save(data)

    def record_local_residue(self, path: str, *, reason: str = "already_in_library",
                             size: Any = None, media: Any = None) -> Dict[str, Any]:
        """记录已落盘但未提交 MP 的原片。保留已有提交身份，禁止后台重放。"""
        if not path or reason != "already_in_library":
            raise ValueError("本地残留缺少路径或跳过原因异常")
        key = source_key(path)
        with _LOCK:
            state = self._load()
            prior = state["files"].get(key)
            if prior is not None:
                return prior
            record = dict(src_path=path, src_storage="local", status="local_residue",
                          reason=reason, updated_at=time.time(), message="媒体库已有，未提交整理，本地原片保留")
            if isinstance(size, int) and size > 0:
                record["size"] = size
            if isinstance(media, dict):
                episodes = media.get("target_episodes")
                episode = media.get("episode")
                if isinstance(episodes, (list, tuple)) and len(episodes) == 1:
                    episode = episodes[0]
                for field, value in (("tmdbid", media.get("tmdbid") or media.get("tmdb_id")),
                                     ("season", media.get("season")), ("episode", episode)):
                    if str(value).isdigit():
                        record[field] = int(value)
            state["files"][key] = record
            self._save(state)
            return record

    def mark_download_inspected(self, batch_id: str) -> None:
        with _LOCK:
            data = self._load()
            data["batches"][batch_id]["recovery_inspected"] = True
            self._save(data)

    def submit(self, info: Dict[str, Any], submit_fn: Any) -> tuple:
        fingerprint = info.get("source_fingerprint")
        key = source_key(info["src_path"], info.get("src_storage") or "local", fingerprint)
        with _LOCK:
            state = self._load()
            prior = state["files"].get(key)
            if prior is not None:
                if info.get("transfer_type") == "move" and Path(info["src_path"]).exists():
                    from .mp_move_cleanup import capture_source

                    if prior.get("source_identity") != capture_source(info):
                        return False, {"reason": "manual_review", "message": "源路径已被新文件占用，禁止复用旧回执"}
                fingerprint_fields = (
                    "source_fingerprint", "target_dir", "target_storage",
                    "tmdbid", "season", "episode", "media_type",
                )
                has_fingerprint = bool(info.get("source_fingerprint"))
                if not has_fingerprint or all(
                    prior.get(field) == info.get(field) for field in fingerprint_fields
                ):
                    return self._result(prior)
                # Same path is a new submission when source identity or target
                # metadata changed. Replace the stale journal row below.
            record = copy.deepcopy(info)
            if record.get("transfer_type") == "move" or "size_upgrade" in record:
                from .mp_move_cleanup import capture_source

                if record.get("transfer_type") != "move":
                    raise ValueError("按大小替换需要移动整理")
                record["source_identity"] = capture_source(record)
            record.update(journal_id=key, status="submitting", triggered_at=time.time())
            record["history_baseline"] = self.tracker.capture_baseline(record)
            state["files"][key] = record
            self._save(state)  # Must commit before the external side effect.
        try:
            accepted, message = submit_fn()
        except Exception:
            accepted, message = None, "MP 提交结果无法确认，等待历史对账，禁止自动重复提交"
        with _LOCK:
            try:
                state = self._load()
                record = state["files"][key]
                if record.get("status") in _ACTIVE:
                    record.update(status="submitted" if accepted else ("unknown" if accepted is None else "failed"),
                                  message=str(message or ("已提交 MP，等待实际整理回执" if accepted else
                                                         "MP 提交结果未知" if accepted is None else "MP 拒绝整理")),
                                  updated_at=time.time())
                    self._save(state)
            except Exception:
                # The submitting intent remains durable even if receipt storage
                # fails. Return that identity to existing subscription tracking.
                record.update(status="unknown", message="MP 提交后状态保存失败，等待历史对账")
            return self._result(record)

    @staticmethod
    def _result(record: Dict[str, Any]) -> tuple:
        result = copy.deepcopy(record)
        if result.get("status") == "local_residue":
            return False, result
        if result.get("status") in {"failed", "manual_review"}:
            result["reason"] = "manual_review" if result["status"] == "manual_review" else "mp_failed"
            return False, result
        return True, result

    def _recover_cleanup(self, key, record):
        """The process stopped between the one-shot claim and the final commit."""
        from .mp_move_cleanup import verify_completed_cleanup

        identity = copy.deepcopy(record)
        identity.pop("move_proof", None)
        state, _, dest = self.tracker.poll_for_reconcile(identity)
        proof = identity.get("move_proof")
        if state != "succeeded" or not proof or dest != proof.get("path"):
            return
        try:
            verify_completed_cleanup(record, proof)
        except Exception:
            # Unavailable storage or changed identities must retain the hold.
            return
        with _LOCK:
            data = self._load()
            current = data["files"].get(key)
            if current != record:
                return
            now = time.time()
            current.pop("cleanup_pending", None)
            current.update(status="success", dest_path=dest, local_cleanup="moved",
                           completed_at=now, updated_at=now, message="移动清理已通过只读复核")
            self._save(data)

    def reconcile(self) -> None:
        with _LOCK:
            files = list(self._load()["files"].items())
        for key, record in files:
            if record.get("status") not in _RECHECK:
                continue
            if record.get("cleanup_started_at"):
                if (record.get("cleanup_pending") is True and record.get("status") == "manual_review"
                        and record.get("transfer_type") == "move" and key == record.get("journal_id")):
                    self._recover_cleanup(key, record)
                continue
            identity = dict(record)
            if record.get("transfer_type") == "move":
                state, detail, dest = self.tracker.poll_for_reconcile(identity)
            else:
                state, detail, dest = self.tracker.poll(identity)
            expired = time.time() - float(record.get("triggered_at") or time.time()) > MP_ORGANIZE_WAIT_TIMEOUT_SECONDS
            running = expired and state == "running" and self.tracker.is_running_in_queue(record)
            with _LOCK:
                data = self._load()
                current = data["files"].get(key)
                if current != record:
                    continue
                if state == "succeeded" and dest and current.get("transfer_type") == "move":
                    from .mp_move_cleanup import finish_move

                    proof = identity.get("move_proof")
                    try:
                        if not proof or proof["path"] != dest or key != current.get("journal_id"):
                            raise ValueError("移动回执身份缺失")
                        # Persist a one-shot claim before any destructive action. After an
                        # interrupted delete we cannot infer whether the backend applied it.
                        current.update(status="manual_review", cleanup_started_at=time.time(), cleanup_pending=True,
                                       message="移动清理结果待确认，请核查源文件与云端目标", move_proof=proof)
                        self._save(data)
                        current["local_cleanup"] = finish_move(current, proof)
                    except Exception as error:
                        state, detail = "manual_review", f"移动清理未完成，需人工复核：{error}"
                    current.pop("cleanup_pending", None)
                if state == "succeeded" and dest:
                    current.update(status="success", dest_path=dest, completed_at=time.time())
                elif state in {"failed", "manual_review"}:
                    current["status"] = state
                    if identity.get("last_failed_history_id"):
                        current["last_failed_history_id"] = identity["last_failed_history_id"]
                elif current["status"] in {"failed", "manual_review"} and not running:
                    # 队列消失或后端暂不可用不能抹掉已知失败原因。
                    continue
                elif expired and not running:
                    current["status"] = "manual_review"
                    detail = "MP 提交结果长时间无法确认，请在 MP 核查，禁止自动重复提交"
                elif state in {"queued", "running"}:
                    current["status"] = "submitted"
                else:
                    current["status"] = "unknown"
                if current == record and current.get("message") == detail:
                    continue  # 定时对账无需反复写入同一条失败回执。
                current.update(message=detail, updated_at=time.time())
                self._save(data)

    def begin_batch(self, share_urls: list, tmdbid: int) -> tuple:
        digest = hashlib.sha256((str(tmdbid) + "\0" + "\0".join(sorted(share_urls))).encode()).hexdigest()
        batch_id = "gopeed:" + digest
        with _LOCK:
            data = self._load()
            prior = data["batches"].get(batch_id)
            if prior is not None:
                return batch_id, False
            data["batches"][batch_id] = {
                "batch_id": batch_id, "share_count": len(share_urls), "tmdbid": tmdbid,
                "download_status": "downloading", "run_id": _RUN_ID,
                "created_at": time.time(), "files": {}, "failures": [],
                "unrecognized": [], "specials": [],
            }
            self._save(data)
            return batch_id, True

    def selected(self, batch_id: str, manifest: list) -> None:
        with _LOCK:
            data = self._load()
            data["batches"][batch_id]["manifest"] = copy.deepcopy(manifest)
            self._save(data)

    def landed(self, batch_id: str, path: str, media_type: Any = None) -> None:
        if not path:
            return
        with _LOCK:
            data = self._load()
            batch = data["batches"][batch_id]
            batch["files"].setdefault(path, {"path": path})
            if media_type:
                batch["media_type"] = media_type
            self._save(data)

    def finish_download(self, batch_id: str, result: Dict[str, Any], error: str = "") -> None:
        with _LOCK:
            data = self._load()
            batch = data["batches"][batch_id]
            for path in result.get("landed") or []:
                batch["files"].setdefault(path, {"path": path})
            for field in ("unrecognized", "specials", "failures", "media_type", "handoff_blocked"):
                if field in result:
                    batch[field] = copy.deepcopy(result[field])
            batch.update(download_status="failed" if error or batch["failures"] else "complete",
                         error=error, download_finished_at=time.time())
            self._save(data)

    def update_batch_file(self, batch_id: str, path: str, **fields: Any) -> None:
        with _LOCK:
            data = self._load()
            item = data["batches"][batch_id]["files"].setdefault(path, {"path": path})
            item.update(copy.deepcopy(fields))
            self._save(data)

    def batches(self) -> list:
        with _LOCK:
            data = self._load()
            changed = False
            for batch in data["batches"].values():
                if batch["download_status"] == "downloading" and batch.get("run_id") != _RUN_ID:
                    batch.update(download_status="unknown", error="下载期间服务重启，保留已落盘文件；未确认部分请人工核查")
                    changed = True
            if changed:
                self._save(data)
            return list(data["batches"].values())

    def batch(self, batch_id: str) -> Optional[Dict[str, Any]]:
        return next((item for item in self.batches() if item["batch_id"] == batch_id), None)

    def pending_count(self) -> int:
        self.batches()  # Detect an interrupted download after process restart.
        with _LOCK:
            data = self._load()
            total = sum(
                record.get("status") in _ACTIVE
                or (record.get("status") == "success" and record.get("strm_status") not in {"success", "disabled", "failed"})
                for record in data["files"].values()
            )
            for batch in data["batches"].values():
                if batch["download_status"] == "downloading" or (
                    batch["download_status"] == "unknown" and not batch.get("recovery_inspected")
                ):
                    total += 1
                for path, item in batch["files"].items():
                    if batch.get("handoff_blocked"):
                        continue
                    record = data["files"].get(source_key(path)) or item
                    if record.get("status") not in {"success", "failed", "manual_review", "skipped"}:
                        total += 1
                    elif record.get("status") == "success" and item.get("strm_status") not in {"success", "disabled", "failed"}:
                        total += 1
            return total
