"""Reconcile a completed 115 directory snapshot with the local STRM mirror.

Stale mirror entries are moved intact to a sibling quarantine with a recovery
manifest. Source media in 115 is never modified and no mirror file is unlinked.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import stat
import tempfile
import time
from pathlib import Path
from typing import Any, Iterable, Set

from .scope import excluded_directory

logger = logging.getLogger(__name__)

__all__ = ["quarantine_stale"]

_MEDIA_SIDECARS = {".nfo", ".jpg", ".jpeg", ".png", ".ass", ".ssa", ".srt", ".sub", ".sup", ".vtt", ".idx", ".smi", ".mks"}
_MEDIA_DIR = re.compile(r'\{tmdb-\d+\}$|^Season \d+$', re.I)


def _snapshot_paths(root: Path, values: Iterable[Any]) -> Set[Path]:
    paths: Set[Path] = set()
    for raw in values or ():
        value = Path(str(raw or ""))
        candidate = Path(os.path.abspath(value if value.is_absolute() else root / value))
        if candidate != root and root not in candidate.parents:
            raise ValueError("remote snapshot path escapes mirror root")
        paths.add(candidate)
    return paths


def _identity(path: Path) -> tuple[int, int, int, int, int]:
    info = path.lstat()
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def _stable_tree(path: Path, started_ns: int, allowed: set[str]) -> bool:
    """Only quarantine stable trees with no symlinks or mount points."""
    pending = [path]
    while pending:
        current = pending.pop()
        info = current.lstat()
        if info.st_mtime_ns >= started_ns or info.st_ctime_ns >= started_ns:
            return False
        if stat.S_ISDIR(info.st_mode):
            if excluded_directory(current.name) or current.is_mount():
                return False
            pending.extend(current.iterdir())
        elif not stat.S_ISREG(info.st_mode) or current.suffix.lower() not in allowed:
            return False
    return True


def _write_manifest(path: Path, record: dict[str, Any]) -> None:
    fd, temporary = tempfile.mkstemp(prefix=".manifest-", dir=path.parent)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(record, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        directory_fd = os.open(path.parent, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
    except Exception:
        try:
            os.unlink(temporary)
        except OSError:
            logger.debug("STRM2 临时清单清理失败：%s", temporary, exc_info=True)
        raise


def quarantine_stale(
        root: Any,
        expected_paths: Iterable[Any],
        expected_directories: Iterable[Any],
        *,
        scan_started_ns: int, cleanup: Any, on_deleted: Any = None,
) -> dict[str, Any]:
    """Reconcile a complete, nonempty remote snapshot without deleting content.

    Missing local folders are moved wholesale, including NFOs and subtitles.
    Orphan STRMs and media sidecars are moved individually. Empty expected remote
    libraries, incomplete scans, recent changes, symlinks, and unsafe paths fail
    closed. The quarantine is a same-filesystem sibling of the mirror.
    """
    result: dict[str, Any] = {"moved": [], "directories": 0, "files": 0}
    base = Path(str(root or "")).expanduser()
    if base == base.parent or not base.is_absolute() or base.is_symlink() or not base.is_dir() or base.resolve() != base:
        result["skipped"] = "unsafe_root"
        return result
    expected_files = _snapshot_paths(base, expected_paths)
    expected_dirs = _snapshot_paths(base, expected_directories)
    if not expected_files or not expected_dirs:
        result["skipped"] = "empty_snapshot"
        return result
    for path in tuple(expected_files | expected_dirs):
        expected_dirs.update(path.parents)

    directories: list[Path] = []
    files: list[Path] = []
    def walk_error(error: OSError) -> None:
        raise error
    for current, names, filenames in os.walk(base, topdown=True, followlinks=False, onerror=walk_error):
        parent = Path(current)
        names[:] = sorted(name for name in names if not excluded_directory(name))
        filenames.sort()
        for name in names:
            path = parent / name
            if path.is_symlink() or path.is_mount():
                raise OSError("symlink found in mirror; refusing reconciliation")
            directories.append(path)
        for name in filenames:
            path = parent / name
            if path.is_symlink():
                raise OSError("symlink found in mirror; refusing reconciliation")
            files.append(path)

    local_strms = [path for path in files if path.suffix.lower() == ".strm"]
    local_paths = {path.relative_to(base).as_posix() for path in local_strms}
    expected_paths = {path.relative_to(base).as_posix() for path in expected_files}
    extra_paths = local_paths - expected_paths
    missing_paths = expected_paths - local_paths
    digest = lambda paths: hashlib.sha256("\n".join(sorted(paths)).encode("utf-8")).hexdigest()
    result.update({
        'local_strm_count': len(local_paths), 'expected_strm_count': len(expected_paths),
        'extra_strm_count': len(extra_paths), 'missing_strm_count': len(missing_paths),
        'extra_strm_sha256': digest(extra_paths), 'missing_strm_sha256': digest(missing_paths),
        'local_strm_sha256': digest(local_paths), 'expected_strm_sha256': digest(expected_paths),
        'missing_strm_sample': sorted(missing_paths)[:20],
    })

    allowed = set(_MEDIA_SIDECARS) if cleanup.remove_file else set()
    if cleanup.remove_strm:
        allowed.add('.strm')
    selected_dirs = []
    protected = 0
    for path in directories:
        if path in expected_dirs or path.parent not in expected_dirs or not _MEDIA_DIR.search(path.name):
            continue
        if _stable_tree(path, scan_started_ns, allowed):
            selected_dirs.append(path)
        else:
            protected += 1
    selected = set(selected_dirs)
    scoped_strms = {
        path for path in local_strms
        if path.parent in expected_dirs or any(path == directory or directory in path.parents for directory in selected)
    }
    result["scoped_local_strm_count"] = len(scoped_strms)
    if len(expected_files) * 2 < len(scoped_strms):
        result["skipped"] = "remote_snapshot_too_small"
        return result
    stale_files = {}
    obsolete = scoped_strms - expected_files
    result['extra_strm_sample'] = sorted(path.relative_to(base).as_posix() for path in obsolete)[:20]
    if cleanup.remove_strm:
        for path in obsolete:
            if selected.intersection(path.parents) or path.parent not in expected_dirs:
                continue
            identity = _identity(path)
            if not path.is_file() or max(identity[3:]) >= scan_started_ns:
                protected += 1
                continue
            stale_files[path] = identity
    scoped_directories = {path for path in directories if path.parent in expected_dirs or path in selected}
    if (len(selected) * 100 > max(1, len(scoped_directories)) * cleanup.max_threshold or
            len(obsolete) * 100 > max(1, len(scoped_strms)) * cleanup.max_threshold):
        return dict(result, skipped='over_threshold', deferred=True)

    # Keep same-stem metadata/subtitles with an orphan STRM when sidecar cleanup is enabled.
    if cleanup.remove_file:
        stale_strm = [path for path in stale_files if path.suffix.lower() == '.strm']
        for pointer in stale_strm:
            for companion in pointer.parent.iterdir():
                if (companion == pointer or companion.is_symlink() or not companion.is_file()
                        or companion.suffix.lower() not in _MEDIA_SIDECARS
                        or companion.stem.casefold() != pointer.stem.casefold()):
                    continue
                try:
                    identity = _identity(companion)
                except FileNotFoundError:
                    continue
                if identity[3] < scan_started_ns and identity[4] < scan_started_ns:
                    stale_files[companion] = identity
                else:
                    protected += 1

    moves = [(path, True, _identity(path)) for path in selected_dirs]
    moves += [(path, False, stale_files[path]) for path in sorted(stale_files, key=str)]
    result.update({"candidates": len(moves), "protected": protected})
    if not moves:
        return result

    return _quarantine(base, moves, scan_started_ns, result, obsolete, on_deleted, allowed)


def quarantine_versions(generator, winner, alternatives, cleanup, started_ns):
    """Only isolate proven old pointers from this event's verified episode group."""
    if not alternatives or not getattr(cleanup, 'remove_strm', False) or cleanup.confirm_mode != 'none':
        return
    base = Path(generator.mirror_root).expanduser()
    if (not base.is_absolute() or base == base.parent or base.resolve() != base
            or Path(cleanup.mirror_root).expanduser() != base):
        return
    path = generator.local_path(winner)
    winner_identity = _identity(path)
    if not path.is_file() or path.read_bytes() != generator.render(winner).encode():
        return
    moves = []
    seen = {path}
    for entry in alternatives:
        old = generator.local_path(entry)
        if old in seen or not old.is_file():
            continue
        seen.add(old)
        identity = _identity(old)
        if max(identity[3:]) >= started_ns or not entry.pickcode:
            continue
        expected = generator.render(entry).encode()
        if identity[2] == len(expected) and old.read_bytes() == expected:
            moves.append((old, False, identity))
    if not moves or len(moves) * 100 > len(seen) * cleanup.max_threshold:
        return
    result = {'moved': [], 'directories': 0, 'files': 0}
    return _quarantine(base, moves, started_ns, result, {m[0] for m in moves},
                       getattr(generator, 'on_strm_deleted', None), set(), winner=(path, winner_identity))


def _quarantine(base, moves, scan_started_ns, result, obsolete, on_deleted, allowed, *, winner=None):
    protected = result.get('protected', 0)
    parent = base.parent
    if parent.is_symlink() or parent.resolve() != parent or parent.stat().st_dev != base.stat().st_dev:
        result["skipped"] = "unsafe_quarantine_parent"
        return result
    quarantine = parent / ".csx-strm-orphans"
    if quarantine == base or quarantine.is_symlink() or (quarantine.exists() and not quarantine.is_dir()):
        result["skipped"] = "unsafe_quarantine"
        return result
    quarantine.mkdir(mode=0o700, exist_ok=True)
    batch = Path(tempfile.mkdtemp(prefix=time.strftime("%Y%m%dT%H%M%S", time.gmtime()) + "-", dir=quarantine))
    manifest = batch / "manifest.json"
    record: dict[str, Any] = {"version": 1, "mirror_root": str(base), "scan_started_ns": int(scan_started_ns), "planned": [], "moved": [], "failed": []}
    for source, is_dir, identity in moves:
        record["planned"].append({"relative": source.relative_to(base).as_posix(), "is_dir": is_dir, "identity": list(identity)})
    _write_manifest(manifest, record)
    for source, is_dir, identity in moves:
        item = {"relative": source.relative_to(base).as_posix(), "is_dir": is_dir, "identity": list(identity)}
        try:
            if source.is_symlink() or source.resolve() != source or base not in source.parents:
                raise OSError("unsafe source path")
            if winner and _identity(winner[0]) != winner[1]:
                raise OSError("selected STRM changed during reconciliation")
            if _identity(source) != identity:
                raise OSError("source changed after scan")
            if is_dir and not _stable_tree(source, scan_started_ns, allowed):
                protected += 1
                result["protected"] = protected
                continue
            destination = batch / source.relative_to(base)
            destination.parent.mkdir(parents=True, exist_ok=True)
            if os.path.lexists(destination) or destination.resolve() != destination:
                raise OSError("unsafe quarantine destination")
            os.rename(source, destination)
            item.update({"quarantined": str(destination), "size": identity[2]})
            record["moved"].append(item)
            result["moved"].append(str(source))
            result["directories" if is_dir else "files"] += 1
            _write_manifest(manifest, record)
        except OSError as error:
            item["error"] = type(error).__name__
            record["failed"].append(item)
            _write_manifest(manifest, record)
            result["incomplete"] = True
            result["error"] = "io_error"
            break

    if callable(on_deleted):
        for path in obsolete:
            if not path.exists():
                try:
                    on_deleted(path)
                except Exception:
                    result['callback_failed'] = True
    result["quarantine"] = str(batch)
    result["manifest"] = str(manifest)
    return result
