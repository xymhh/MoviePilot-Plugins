"""Watch completed AssistX downloads and submit original files to MP's manual API.

No source renaming, movement, ready-directory staging or directory scans occur here.
Inject load_state_fn/save_state_fn to persist the versioned per-file journal. A save
must finish before any HTTP POST; an uncertain submission is only reconciled, never
blindly repeated. Old processed IDs require explicit review instead of re-importing.
"""
from __future__ import annotations

import copy
import logging
import os
import posixpath
import re
import threading
import time
from typing import Any, Callable, Dict, Iterable, List, Optional

from .mp_organize import (VIDEO_EXTENSIONS, gopeed_path_to_mp, is_assistx_task,
                          media_from_labels, normalize_manual_receipt,
                          reconcile_mp_organize, submit_mp_organize, capture_mp_history_baseline)
from .organize_state import STATUSES, file_key, restore_state
from .share_unpack import parse_episode

logger = logging.getLogger(__name__)
READY_DIR = "/downloads/ready"  # Deprecated compatibility/UI discovery only.
DONE_STATUSES = frozenset({"done", "completed", "complete", "seeding", "success", "finished"})


def task_labels(task: Dict[str, Any]) -> Dict[str, Any]:
    meta = task.get("meta") if isinstance(task.get("meta"), dict) else {}
    req = meta.get("req") if isinstance(meta.get("req"), dict) else {}
    labels = req.get("labels")
    return labels if isinstance(labels, dict) else (task.get("labels") or {})


def _video(path: Any) -> bool:
    return posixpath.splitext(str(path or ""))[1].lower() in VIDEO_EXTENSIONS


def _source(base: str, name: Any) -> str:
    raw = str(name or "").strip()
    path = raw if posixpath.isabs(raw) else posixpath.join(base, raw)
    if not raw or not posixpath.isabs(path) or ".." in path.split("/"):
        return ""
    return gopeed_path_to_mp(posixpath.normpath(path))


def _task_sources(task: Dict[str, Any], exists: Callable[[str], bool]) -> List[str]:
    """Use exact task manifest names, preserving nested paths and multi-file identity."""
    meta = task.get("meta") or {}
    opts, res = meta.get("opts") or {}, meta.get("res") or {}
    base = str(opts.get("path") or "")
    entries = res.get("files") if isinstance(res.get("files"), list) else []
    resources = [_source(base, item.get("path") or item.get("name"))
                 for item in entries if isinstance(item, dict)]
    videos = list(dict.fromkeys(path for path in resources if _video(path)))
    # opts.name overrides a single resource's physical name in Gopeed. With multiple
    # resources it is a task/directory name and must never collapse the manifest.
    if len(entries) <= 1:
        name = str(opts.get("name") or task.get("name") or "")
        ext = posixpath.splitext((videos or [str(res.get("name") or "")])[0])[1]
        if name and not _video(name) and ext.lower() in VIDEO_EXTENSIONS:
            name += ext
        preferred = _source(base, name)
        alternatives = [preferred, _source(base, res.get("name"))] + videos
        alternatives = list(dict.fromkeys(path for path in alternatives if _video(path)))
        for path in alternatives:
            if exists(path):
                return [path]
        return alternatives[:1]
    return videos


def task_landed_files(task: Dict[str, Any], scan_dir_fn: Optional[Callable] = None) -> List[str]:
    """Exact manifest paths only. Deprecated scanner argument is deliberately ignored."""
    if not isinstance(task, dict):
        return []
    # Legacy helper returns declared resource paths; the watcher separately resolves
    # the Gopeed single-file opts.name override with an existence check.
    meta = task.get("meta") or {}
    opts, res = meta.get("opts") or {}, meta.get("res") or {}
    entries = res.get("files") or []
    paths = [_source(str(opts.get("path") or ""), item.get("path") or item.get("name"))
             for item in entries if isinstance(item, dict)]
    videos = list(dict.fromkeys(path for path in paths if _video(path)))
    resource_name = _source(str(opts.get("path") or ""), res.get("name"))
    return videos or ([resource_name] if _video(resource_name) else _task_sources(task, lambda _: False))


def resolve_landed_files(task: Dict[str, Any], exists_fn: Optional[Callable] = None) -> List[str]:
    exists = exists_fn or os.path.isfile
    return [path for path in _task_sources(task, exists) if exists(path)]


class OrganizeWatcher:
    """Serial per-file submit/reconcile workflow, with injectable atomic persistence.

    organize_fn(path, media) and reconcile_fn(record) return normalized status dicts
    or raw native envelopes. Deprecated ready/move/rename constructor options are
    accepted for compatibility and never executed. processed is a migration hold list.
    """
    def __init__(self, list_tasks_fn: Callable[[], Iterable[Dict[str, Any]]],
                 interval: float = 30.0, processed: Optional[Iterable[str]] = None,
                 on_processed: Optional[Callable] = None, is_managed: Optional[Callable] = None,
                 file_exists_fn: Optional[Callable] = None, standardize_names: bool = True,
                 ffprobe_path: Optional[str] = None, name_language: str = "en",
                 rename_fn: Optional[Callable] = None, fetch_detail_fn: Optional[Callable] = None,
                 transfer_ready_dir: str = READY_DIR, move_fn: Optional[Callable] = None,
                 records_limit: int = 200, load_state_fn: Optional[Callable] = None,
                 save_state_fn: Optional[Callable] = None, organize_fn: Optional[Callable] = None,
                 reconcile_fn: Optional[Callable] = None, baseline_fn: Optional[Callable] = None,
                 file_size_fn: Optional[Callable] = None):
        self._list_tasks_fn = list_tasks_fn
        self._interval = max(1., float(interval or 30))
        self._file_exists = file_exists_fn or os.path.isfile
        self._file_size = file_size_fn or os.path.getsize
        self._baseline_fn = baseline_fn or (capture_mp_history_baseline if organize_fn is None else lambda record: None)
        self._require_baseline = organize_fn is None or baseline_fn is not None
        self._is_managed = is_managed or is_assistx_task
        self._on_processed = on_processed
        self._save_state_fn = save_state_fn
        self._organize_fn = organize_fn or submit_mp_organize
        self._reconcile_fn = reconcile_fn or reconcile_mp_organize
        self._state = restore_state(load_state_fn() if load_state_fn else None)
        self._state["legacy_processed"] = sorted(set(self._state.get("legacy_processed", []))
                                                  | {str(x) for x in (processed or [])})
        self._lock = threading.RLock()
        self._stop_event = threading.Event()
        self._thread = None
        self._transfer_ready_dir = transfer_ready_dir or READY_DIR

    def state_snapshot(self) -> Dict[str, Any]:
        with self._lock:
            return copy.deepcopy(self._state)

    def _commit(self, state: Dict[str, Any]) -> None:
        # Save first: failure never permits a POST or forgets an in-flight marker.
        if self._save_state_fn:
            self._save_state_fn(copy.deepcopy(state))
        self._state = state

    @property
    def transfer_ready(self) -> str:
        return self._transfer_ready_dir

    def transfer_records(self, limit: Optional[int] = None) -> List[Dict[str, Any]]:
        with self._lock:
            values = copy.deepcopy(list(self._state["files"].values()))
            values.sort(key=lambda item: item.get("created_at", 0))
            return values[-limit:] if limit and limit > 0 else values

    def processed_ids(self, limit: Optional[int] = None) -> List[str]:
        with self._lock:
            ids = [task_id for task_id, task in self._state["tasks"].items()
                   if task.get("file_keys") and all(self._state["files"][key]["status"] == "succeeded"
                                                    for key in task["file_keys"])]
            return ids[-limit:] if limit and limit > 0 else ids

    def is_processed(self, task_id: str) -> bool:
        return str(task_id) in self.processed_ids()

    def mark_processed(self, task_id: str) -> None:
        """Legacy callers may notify persistence only after evidence establishes success."""
        if not self.is_processed(task_id):
            raise ValueError("Cannot mark a task processed without completed per-file receipts")
        if self._on_processed:
            self._on_processed(str(task_id))

    def _register_task(self, task: Dict[str, Any]) -> None:
        task_id = str(task["id"])
        manifest = self._state["tasks"].get(task_id)
        if manifest and manifest.get("file_keys"):
            return  # Persisted manifest is stable, even if downloader metadata changes.
        labels = task_labels(task)
        media = media_from_labels(labels)
        paths = _task_sources(task, self._file_exists)
        state = self.state_snapshot()
        held = task_id in state["legacy_processed"]
        meta = task.get("meta") or {}
        state["tasks"][task_id] = {
            "task_id": task_id, "labels": copy.deepcopy(labels), "file_keys": [],
            "status": "manual_review" if held else "no_source_file",
            "manifest": {"name": task.get("name"), "opts": copy.deepcopy(meta.get("opts") or {}),
                         "files": [{key: item[key] for key in ("path", "name", "size") if key in item}
                                   for item in (meta.get("res") or {}).get("files", [])
                                   if isinstance(item, dict)]},
        }
        resources = (meta.get("res") or {}).get("files") or []
        for path in paths:
            expected_size = None
            for resource in resources:
                if not isinstance(resource, dict):
                    continue
                declared = _source(str((meta.get("opts") or {}).get("path") or ""),
                                   resource.get("path") or resource.get("name"))
                if len(resources) == 1 or declared == path:
                    raw_size = resource.get("size")
                    if isinstance(raw_size, (int, float)) and raw_size > 0:
                        expected_size = int(raw_size)
            if expected_size is None and len(resources) <= 1:
                raw_size = (meta.get("res") or {}).get("size")
                if isinstance(raw_size, (int, float)) and raw_size > 0:
                    expected_size = int(raw_size)
            file_media = copy.deepcopy(media)
            identity_review = False
            media_type = str(media.get("media_type") or "").lower()
            if len(paths) > 1 and "movie" not in media_type and "电影" not in media_type:
                # A pack-level episode label is not a per-file identity. Parse only
                # this manifest entry's original name, never neighbouring root files.
                filename = posixpath.basename(path)
                parsed = parse_episode(filename)
                explicit_season = re.search(r"(?i)S(\d{1,3})[ ._-]*E\d+", filename)
                file_media.pop("episode", None)
                if parsed:
                    file_media["episode"] = parsed[2]
                    if explicit_season:
                        parsed_season = parsed[1]
                        if media.get("season") not in (None, "") and int(media["season"]) != parsed_season:
                            identity_review = True
                        else:
                            file_media["season"] = parsed_season
                    elif media.get("season") in (None, ""):
                        file_media["season"] = parsed[1]
                    if len(re.findall(r"(?i)E\d+|第\s*\d+\s*[集话話]", filename)) > 1:
                        identity_review = True
                else:
                    identity_review = True
            key = file_key(task_id, path)
            state["tasks"][task_id]["file_keys"].append(key)
            state["files"][key] = {
                **copy.deepcopy(file_media), "key": key, "task_id": task_id, "source_path": path,
                "path": path, "name": posixpath.basename(path), "labels": copy.deepcopy(labels),
                "media": file_media, "status": "manual_review" if held or identity_review else "pending",
                "reason": "legacy_processed" if held else ("manifest_identity_review" if identity_review else None),
                "created_at": time.time(),
                "attempts": 0, "receipt": None, "receipts": [], "expected_size": expected_size,
                "size": 0, "target_path": None, "updated_at": time.time(),
            }
        self._commit(state)

    def _apply_result(self, key: str, result: Any, operation: str) -> None:
        state = self.state_snapshot()
        record = state["files"][key]
        if (operation in {"probe", "baseline"} and isinstance(result, dict)
                and record.get("status") == result.get("status")
                and record.get("reason") == result.get("reason")):
            return
        if not isinstance(result, dict) or result.get("status") not in STATUSES:
            result = normalize_manual_receipt(result, record["source_path"])
        if result.get("status") in {"pending", "submitting"}:
            result = {"status": "unknown", "reason": "invalid_result", "receipt": result}
        # Identity and the stable journal key never come from an MP response.
        for field in ("status", "reason", "receipt", "item_receipt", "history", "message", "http_status", "error_type"):
            if field in result:
                record[field] = copy.deepcopy(result[field])
        item_receipt = record.get("item_receipt") or {}
        history = record.get("history") or {}
        record["target_path"] = item_receipt.get("target") or history.get("dest") or record.get("target_path")
        record["updated_at"] = time.time()
        record["receipts"].append({"operation": operation, "at": record["updated_at"],
                                   "result": copy.deepcopy(result)})
        self._commit(state)

    def _submit_file(self, key: str) -> None:
        record = self._state["files"][key]
        if record["status"] not in {"pending", "no_source_file"}:
            return
        if not self._file_exists(record["source_path"]):
            self._apply_result(key, {"status": "no_source_file", "reason": "no_source_file"}, "probe")
            return
        try:
            size = self._file_size(record["source_path"])
        except OSError:
            size = 0
        if size <= 0 or (record.get("expected_size") and size != record["expected_size"]):
            self._apply_result(key, {"status": "no_source_file", "reason": "source_size_mismatch"}, "probe")
            return
        try:
            baseline = self._baseline_fn(copy.deepcopy(record))
        except Exception:
            baseline = None
        if self._require_baseline and not isinstance(baseline, dict):
            self._apply_result(key, {"status": "no_source_file", "reason": "history_baseline_unavailable",
                                     "message": "MP历史基线读取失败，尚未提交，稍后重试"}, "baseline")
            return
        state = self.state_snapshot()
        item = state["files"][key]
        item["size"] = size
        item["history_baseline"] = baseline
        item.update(status="submitting", submitting_at=time.time(), reason=None,
                    attempts=item.get("attempts", 0) + 1)
        self._commit(state)  # A failure here aborts without making the HTTP request.
        try:
            result = self._organize_fn(record["source_path"], copy.deepcopy(record["media"]))
        except Exception as error:
            result = {"status": "unknown", "reason": "submission_exception",
                      "error_type": type(error).__name__}
        self._apply_result(key, result, "submit")

    def _sync_tasks(self) -> int:
        state = self.state_snapshot()
        completed = []
        for task_id, manifest in state["tasks"].items():
            statuses = [state["files"][key]["status"] for key in manifest["file_keys"]]
            if statuses and all(status == "succeeded" for status in statuses):
                if manifest.get("status") != "succeeded":
                    completed.append(task_id)
                manifest["status"] = "succeeded"
            elif statuses:
                manifest["status"] = "pending"
        self._commit(state)
        for task_id in completed:
            try:
                self.mark_processed(task_id)
            except Exception:
                logger.warning("Processed callback failed for task %s", task_id)
        return len(completed)

    def reconcile_once(self) -> int:
        """GET-only reconciliation, also usable when the Gopeed task has disappeared."""
        with self._lock:
            for key, record in list(self._state["files"].items()):
                if (record["status"] not in {"submitted", "unknown", "retry_wait", "manual_review", "submitting"}
                        or record.get("reason") in {"legacy_processed", "manifest_identity_review"}):
                    continue
                try:
                    result = self._reconcile_fn(copy.deepcopy(record))
                except Exception as error:
                    logger.debug("MP reconciliation unavailable: %s", type(error).__name__)
                    continue
                if result is not None:
                    self._apply_result(key, result, "reconcile")
            return self._sync_tasks()

    def retry_file(self, key: str, confirm_not_submitted: bool = False) -> bool:
        """Explicit retry only. Uncertain/MP-owned work requires a caller confirmation.

        Call reconcile_once first. Confirmation asserts MP has no pending or applied
        transfer for this file; merely finding no history is insufficient proof.
        """
        with self._lock:
            record = self._state["files"].get(key)
            if not record or record["status"] == "succeeded":
                return False
            if record["status"] not in {"failed", "no_source_file", "pending"} and not confirm_not_submitted:
                return False
            state = self.state_snapshot()
            item = state["files"][key]
            item.update(status="pending", reason="explicit_retry", receipt=None)
            item.pop("item_receipt", None)
            item.pop("history", None)
            self._commit(state)
            self._submit_file(key)
            self._sync_tasks()
            return True

    def poll_once(self) -> int:
        with self._lock:
            completed = self.reconcile_once()
            try:
                tasks = list(self._list_tasks_fn() or [])
            except Exception as error:
                logger.debug("Download listing unavailable: %s", type(error).__name__)
                tasks = []
            for task in tasks:
                if (not isinstance(task, dict) or not task.get("id")
                        or str(task.get("status") or "").lower() not in DONE_STATUSES
                        or not self._is_managed(task_labels(task))):
                    continue
                self._register_task(task)
            # Journal work survives loss/removal of a Gopeed task.
            for key in list(self._state["files"]):
                if self._stop_event.is_set():
                    break
                self._submit_file(key)
            return completed + self._sync_tasks()

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> None:
        if self.running:
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run, name="assistx-organize-watch", daemon=True)
        self._thread.start()

    def stop(self) -> bool:
        self._stop_event.set()
        thread = self._thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=5)
            if thread.is_alive():
                return False  # caller must not start a replacement watcher yet
        self._thread = None
        return True

    def _run(self) -> None:
        while not self._stop_event.wait(self._interval):
            try:
                self.poll_once()
            except Exception as error:
                logger.warning("Organizer polling failed (%s)", type(error).__name__)
