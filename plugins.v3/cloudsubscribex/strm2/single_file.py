"""单文件生成共用 STRM2 镜像计划与原子写盘，只隔离已核实且允许清理的旧链接。

调用方给出的 cloud_dir/file_name 是移动完成后的目标；115 move 返回值可能
仍带源 path，不能拿它覆盖目标。MP 整理事件的 storage/path 则是实际入库文件，
优先使用该绝对路径，避免 target_diritem 只是上层目录时把季目录拍平。
"""

from __future__ import annotations

import logging
import os
import time
from pathlib import Path, PurePosixPath
from typing import Any, Mapping, Optional

from ..domain.cloud import CloudDriveCapability
from ..utils.storage_identity import is_p115_storage
from .full import apply_overwrite_mode
from .generator import StrmTemplateError, StrmUrlGetter

from .scope import excluded_directory

logger = logging.getLogger(__name__)

__all__ = ["generate_single_file"]

def _field(item: Any, key: str, default: Any = "") -> Any:
    value = item.get(key, default) if isinstance(item, Mapping) else getattr(item, key, default)
    return value if value is not None else default


def _cloud_path(value: Any) -> PurePosixPath:
    text = str(value or "").strip().replace("\\", "/")
    path = PurePosixPath("/" + text.lstrip("/"))
    if ".." in path.parts:
        raise StrmTemplateError(f"非法网盘路径：{value}")
    return path


def _location(cloud_dir: str, file_name: str, target: Any) -> tuple[PurePosixPath, str]:
    name = str(file_name or "").strip()
    # MP StorageChain 的 target_item.path 是最终文件全路径；普通 move/cache
    # 模型上的 path/_cloud_dir 可能仍指向转存目录，继续以调用方为准。
    if is_p115_storage(_field(target, "storage")):
        target_path = str(_field(target, "path")).strip().replace("\\", "/")
        if target_path.startswith("/"):
            path = _cloud_path(target_path)
            return path.parent, path.name
    if not name or name in (".", "..") or "/" in name or "\\" in name:
        raise StrmTemplateError(f"非法单文件名称：{file_name}")
    if not str(cloud_dir or "").strip():
        raise StrmTemplateError("单文件生成缺少网盘目录")
    return _cloud_path(cloud_dir), name


def _find_file(provider: Any, cloud_dir: str, name: str) -> Any:
    """只查精确父目录；支持 dict 与驱动 DirectoryLookup/DirectoryListing。"""
    if provider is None:
        return None
    try:
        query = provider
        require = getattr(provider, "require", None)
        supports = getattr(provider, "supports", None)
        if callable(require) and callable(supports):
            if supports(CloudDriveCapability.FILE_QUERY):
                query = require(CloudDriveCapability.FILE_QUERY)
            elif supports(CloudDriveCapability.DIRECTORY_READ):
                query = require(CloudDriveCapability.DIRECTORY_READ)
            else:
                return None
        find = getattr(query, "find_file", None)
        if callable(find):
            return find(cloud_dir, name)
        resolve = getattr(query, "resolve_directory", None)
        listing = getattr(query, "list_directory", None)
        if not callable(resolve) or not callable(listing):
            return None
        result = resolve(cloud_dir)
        if not _field(result, "checked", True) or _field(result, "error", None):
            return None
        directory_id = _field(result, "dir_id", None)
        if directory_id is None:
            directory_id = _field(result, "directory_id", None)
        if directory_id is None:
            return None
        items = listing(directory_id)
        if items is None or not _field(items, "checked", True):
            return None
        items = _field(items, "files", items)
        return next((item for item in items if str(_field(item, "name")).strip() == name), None)
    except Exception as error:  # noqa: BLE001 - 查询失败不写盘、不触发清理
        logger.debug("STRM2 单文件查询失败：%s/%s：%s", cloud_dir, name, error, exc_info=True)
        return None


def _is_directory(target: Any) -> bool:
    return bool(_field(target, "is_dir", False) or _field(target, "is_directory", False)
                or str(_field(target, "type")) == "dir")


def _season_aliases(generator, parent, key):
    """Only query cloud folders already represented in the local TV mirror."""
    from .version_selection import show_id
    import re

    root = Path(generator.mirror_root)
    tv = root / '剧集'
    if not tv.is_dir() or tv.is_symlink() or root.resolve() != root.absolute():
        return
    for current, names, _ in os.walk(tv):
        names[:] = [name for name in names if not excluded_directory(name)]
        season = Path(current)
        if not re.fullmatch(r'(?i)Season[ ._-]*0*' + str(key[2]), season.name):
            continue
        relative = PurePosixPath(season.relative_to(root))
        if relative == parent or show_id(season.parent.name) != key[1]:
            continue
        if season.is_dir() and season.resolve() == season.absolute() and not season.is_mount():
            yield relative


def _directory_videos(generator, reader, directory, parent):
    from .pan_tree import FileEntry, _resolve, _list

    directory_id = _resolve(reader, str(directory))
    for raw in _list(reader, directory_id, str(directory)):
        if _is_directory(raw):
            continue
        filename = str(_field(raw, 'name')).strip()
        if not filename or PurePosixPath(filename).name != filename or '\\' in filename:
            raise ValueError('Invalid sibling file name')
        item = FileEntry.from_mapping({
            'name': filename, 'path': (parent / filename).as_posix(),
            'id': _field(raw, 'id') or _field(raw, 'fileid'),
            'size': _field(raw, 'size'), **StrmUrlGetter.template_values(raw),
        })
        if generator.relative_path(item) and generator.blacklist_match(filename) is None:
            yield item


def _select_from_directory(generator, provider, directory, relative, name):
    """Use the same fresh sibling inventory as a full scan for a late MP event."""
    from .version_selection import select_versions, _group

    require = getattr(provider, 'require', None)
    reader = require(CloudDriveCapability.DIRECTORY_READ) if callable(require) else provider
    refresh = getattr(reader, 'refresh_directories', None)
    if callable(refresh):
        refresh()
    parent = PurePosixPath(relative).parent
    siblings = list(_directory_videos(generator, reader, directory, parent))
    target = next((item for item in siblings if item.name == name), None)
    if target is None:
        return None
    key = _group(target, generator.relative_path(target))
    if key[0] == 'episode':
        root = _cloud_path(getattr(generator, 'pan_media_root', '/'))
        for alias in _season_aliases(generator, parent, key):
            siblings.extend(_directory_videos(generator, reader, root / alias, alias))
    group = [item for item in siblings if _group(item, generator.relative_path(item)) == key]
    selected, _, _ = select_versions(generator, group)
    if len(selected) != 1:
        return None
    return selected[0], [item for item in group if item is not selected[0]]


def generate_single_file(
        service: Any,
        cloud_dir: str,
        file_name: str,
        target_file: Any = None,
        lookup_target: bool = True,
        log_success: bool = True,
        *,
        provider: Any = None,
) -> Optional[Path]:
    """以 STRM2 的根、相对路径、URL、黑名单和覆写模式生成单个文件。

    返回可用的 STRM 路径（skip/smart 无变化也返回），失败或黑名单返回 None。
    仅在 largest 自动清理开启且核实旧链接内容后，隔离同集旧 STRM。
    """
    config = getattr(service, "config", {}) or {}
    if not config.get("strm2_enabled", True):
        return None
    generator = getattr(service, "generator", None)
    if generator is None:
        return None
    provider = provider if provider is not None else getattr(service, "provider", None)
    try:
        if _is_directory(target_file):
            return None
        directory, name = _location(cloud_dir, file_name, target_file)
        root = _cloud_path(getattr(generator, "pan_media_root", "/"))
        try:
            relative = (directory / name).relative_to(root).as_posix()
        except ValueError:
            logger.info("STRM2 单文件生成跳过：%s/%s 不在网盘媒体根 %s 内", directory, name, root)
            return None
        entry = {"name": name, "path": relative}
        # 黑名单在远端查询前把关；plan.skip 仍保留路径，供全量/增量的
        # 期望集合使用。单文件不需要建立期望集合，只返回未生成。
        if generator.blacklist_match(name) is not None or not generator.relative_path(entry):
            return None
        alternatives = []
        started_ns = time.time_ns()
        if getattr(generator, 'upgrade_mode', None) == 'largest':
            try:
                selected = _select_from_directory(generator, provider, directory, relative, name)
            except Exception as error:
                logger.warning('STRM2 无法核实候选版本，保留已有链接：%s', error)
                return None
            if selected is None:
                return None
            selected, alternatives = selected
            name, relative = selected.name, selected.path
            directory = root / PurePosixPath(relative).parent
            if relative != entry['path'] or selected.pickcode:
                target_file = selected
            entry = {'name': name, 'path': relative}
        if target_file is None and lookup_target:
            target_file = _find_file(provider, str(directory), name)
        if target_file is None or _is_directory(target_file):
            return None
        values = StrmUrlGetter.template_values(target_file)
        required = generator.url_getter.variables - {"base_url", "file_name", "file_path"}
        if any(not values.get(key) for key in required):
            # move 返回值可能缺 pickcode，按最终目录/文件名精确重查一次。
            refreshed = _find_file(provider, str(directory), name)
            if refreshed is not None and not _is_directory(refreshed):
                values = StrmUrlGetter.template_values(refreshed)
        entry.update(values)
        plan = generator.plan(entry)
        if plan is None or plan.get("skip"):
            return None
        path = Path(plan["path"])
        mode = config.get("strm2_overwrite_mode", generator.overwrite_mode)
        outcome = apply_overwrite_mode(path, plan["content"], mode)
        if alternatives and str(mode).strip().lower() != 'skip':
            from .reconcile import quarantine_versions
            try:
                result = quarantine_versions(generator, selected, alternatives,
                                             getattr(service, 'remove_unless', None), started_ns)
                if result and result.get('incomplete'):
                    logger.warning('STRM2 旧版本隔离未完成')
            except (OSError, ValueError) as error:
                logger.warning('STRM2 旧版本隔离失败：%s', error)
        if log_success:
            logger.debug("STRM2 单文件 %s：%s", outcome, path)
        if outcome in ("created", "updated"):
            refresh = getattr(getattr(service, "media_refresh_service", None), "refresh", None)
            if callable(refresh):
                try:
                    refresh([path], update_type="Updated" if outcome == "updated" else "Created")
                except Exception as error:  # noqa: BLE001 - 刷新失败不影响生成结论
                    logger.debug("STRM2 单文件刷新失败：%s：%s", path, error, exc_info=True)
        return path
    except (OSError, ValueError, TypeError) as error:
        logger.warning("STRM2 单文件生成失败：%s/%s：%s", cloud_dir, file_name, error)
        return None
