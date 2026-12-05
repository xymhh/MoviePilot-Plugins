"""Storage alias fallback for transfer settlement lookups.

MoviePilot stores a transfer-history row with the storage reference supplied by
the caller. Legacy callers use a display name (for example ``115网盘Plus``),
while V3 callers use the canonical instance id (``storage-...``). A settlement
lookup keyed on only one form misses the other, and an overwrite-declined item
then becomes an endless pending replay. This module only resolves aliases; it
never writes.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any


def _default_resolver(storage: str) -> Any:
    from app.sdk.services import StorageHelper

    return StorageHelper().get_storage(storage)


def storage_candidates(
    storage: str | None,
    resolver: Callable[[str], Any] | None = None,
) -> list[str]:
    """Return equivalent storage references, original value first."""
    refs: list[str] = []

    def add(value: Any) -> None:
        if not isinstance(value, str):
            return
        value = value.strip()
        if value and value not in refs:
            refs.append(value)

    add(storage)
    if not storage:
        return refs
    resolve = resolver or _default_resolver
    try:
        conf = resolve(storage)
    except Exception:  # noqa: BLE001 - host resolver may raise anything
        conf = None
    if conf is not None:
        for attr in ("name", "type", "id"):
            add(getattr(conf, attr, None))
    return refs


def find_prior_success(
    staging: Any,
    source: Any,
    *,
    candidates: Iterable[str] | None = None,
) -> Any | None:
    """Find the prior success row for a source path across storage aliases."""
    path = getattr(source, "path", None)
    storage = getattr(source, "storage", None)
    if not path:
        return None
    refs = list(candidates) if candidates is not None else storage_candidates(storage)
    for ref in refs:
        try:
            prior = staging.get_success_by_src(path, ref)
        except Exception:  # noqa: BLE001,S112 - one bad alias must not abort lookup
            continue
        if prior is not None and getattr(prior, "dest", None):
            return prior
    return None


def resolve_staged_history(
    stage_history: Callable[[Any], Any],
    staging: Any,
    source: Any,
    *,
    candidates: Iterable[str] | None = None,
) -> Any | None:
    """Use the normal staged history, falling back to a prior success row.

    The fallback is required by MoviePilot's overwrite-declined path: its
    ``stage_history`` is a lookup that returns ``None`` when the stored storage
    reference differs from the current task. Returning that ``None`` upstream
    raises ``整理历史暂存失败`` and replays the pending item forever.
    """
    history = stage_history(staging)
    if history is None:
        history = find_prior_success(staging, source, candidates=candidates)
    return history
