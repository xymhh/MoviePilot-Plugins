"""Match MoviePilot storage instance ids with their configured type/name."""

from collections.abc import Mapping
from typing import Any


def _configured_storages() -> list[Any]:
    try:
        from app.application.configuration import get_configured_system_config
        from app.schemas.types import SystemConfigKey

        entries = get_configured_system_config().get(SystemConfigKey.Storages)
        if isinstance(entries, list):
            return entries
    except Exception:
        pass
    try:
        from app.application.storage import StorageHelper

        return list(StorageHelper.get_storagies())
    except Exception:
        return []


def storage_instance(name: Any) -> str:
    """Resolve a configured alias once before binding a move receipt."""
    name = str(name or "")
    ids = set()
    for entry in _configured_storages():
        fields = {key: str((entry.get(key) if isinstance(entry, Mapping) else getattr(entry, key, None)) or "")
                  for key in ("id", "name", "type")}
        if fields["id"] == name:
            return name
        if name and name in fields.values() and fields["id"]:
            ids.add(fields["id"])
    if len(ids) > 1:
        raise ValueError("目标存储别名对应多个实例")
    return next(iter(ids), name)


def storage_matches(actual: Any, expected: Any) -> bool:
    """Aliases must occur in one registry entry; distinct instance ids stay distinct."""
    actual, expected = str(actual or ""), str(expected or "")
    if not actual or not expected:
        return False
    if actual == expected:
        return True
    for entry in _configured_storages():
        values = {str((entry.get(key) if isinstance(entry, Mapping) else getattr(entry, key, None)) or "")
                  for key in ("id", "name", "type")} - {""}
        if actual in values and expected in values:
            return True
    return False


def is_p115_storage(storage: Any) -> bool:
    return any(storage_matches(storage, name) for name in ("u115", "115网盘Plus"))
