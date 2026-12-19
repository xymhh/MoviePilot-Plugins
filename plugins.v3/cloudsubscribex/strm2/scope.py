"""Shared directory exclusions for cloud reads, local mirrors and MP events."""
from pathlib import PurePosixPath


_PRIVATE = frozenset({'私人', '私人目录', '私密', '私密目录', '隐私', '隐私目录', 'private'})


def excluded_directory(path) -> bool:
    parts = PurePosixPath(str(path).replace('\\', '/')).parts
    return any(part.strip().casefold() in _PRIVATE for part in parts)
