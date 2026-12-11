"""Versioned per-file organizer journal. Save callbacks must commit atomically.

States submitted/unknown/manual_review are never an invitation to send another POST.
A persisted submitting record is unknown after restart: MP may already own the work.
"""
from __future__ import annotations

import copy
import hashlib
from typing import Any, Dict


STATUSES = frozenset({"pending", "no_source_file", "submitting", "submitted", "unknown",
                      "succeeded", "failed", "retry_wait", "skipped", "manual_review"})


def file_key(task_id: str, source_path: str) -> str:
    return hashlib.sha256((task_id + "\0" + source_path).encode()).hexdigest()


def restore_state(value: Any) -> Dict[str, Any]:
    if value is None or value == {}:
        return {"version": 1, "tasks": {}, "files": {}}
    if not isinstance(value, dict) or value.get("version") != 1:
        raise ValueError("Unsupported organizer journal")
    state = copy.deepcopy(value)
    if not isinstance(state.get("tasks"), dict) or not isinstance(state.get("files"), dict):
        raise ValueError("Invalid organizer journal")
    for key, record in state["files"].items():
        if (not isinstance(record, dict) or record.get("key") != key
                or record.get("status") not in STATUSES
                or not record.get("task_id") or not record.get("source_path")):
            raise ValueError("Invalid organizer file record")
        if record["status"] == "submitting":
            record["status"] = "unknown"
            record["reason"] = "interrupted_submission"
    for task_id, manifest in state["tasks"].items():
        if (not isinstance(manifest, dict) or not isinstance(manifest.get("file_keys"), list)
                or any(key not in state["files"] or state["files"][key]["task_id"] != task_id
                       for key in manifest["file_keys"])):
            raise ValueError("Invalid organizer task manifest")
    return state
