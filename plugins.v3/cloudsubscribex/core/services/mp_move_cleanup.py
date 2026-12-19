"""Guard CSX local -> cloud moves. Polling is read-only. Only the journal cleans up."""
from __future__ import annotations

import json
import os
from pathlib import Path, PurePosixPath
import re
import stat


class MoveMismatch(ValueError):
    pass


def _require(condition, message):
    if not condition:
        raise MoveMismatch(message)


def _path(value):
    path = PurePosixPath(value or '')
    _require(path.is_absolute() and path.root == '/' and '..' not in path.parts
             and str(path) == value and '\\' not in value and path.name, '文件路径异常')
    return path


def _fingerprint(st):
    _require(stat.S_ISREG(st.st_mode) and st.st_size > 0, '源不是非空普通文件')
    return dict(dev=st.st_dev, ino=st.st_ino, size=st.st_size,
                mtime_ns=st.st_mtime_ns, ctime_ns=st.st_ctime_ns)


def capture_source(info):
    path = Path(_path(info['src_path']))
    _require(info.get('src_storage') == 'local' and path.resolve(strict=True) == path,
             '移动源路径或存储异常')
    identity = _fingerprint(path.lstat())
    _require(info.get('size', identity['size']) == identity['size'], '源文件大小已变更')
    return identity


def _field(item, name):
    return item.get(name) if isinstance(item, dict) else getattr(item, name, None)


def _file(item, path, storage, size):
    if isinstance(item, str):
        item = json.loads(item)
    _require(_field(item, 'type') == 'file' and _field(item, 'path') == path
             and _field(item, 'storage') == storage
             and type(_field(item, 'size')) is int
             and _field(item, 'size') == size, '文件路径、存储或大小与提交身份不符')
    return str(_field(item, 'fileid') or '')


def _list(storage, parent):
    from app.chain.storage import StorageChain
    from app.schemas.file import FileItem

    directory = FileItem(type='dir', storage=storage, path=str(parent) + '/', name=parent.name)
    rows = StorageChain().list_files(fileitem=directory, recursion=False)
    _require(isinstance(rows, (list, tuple)) and rows, '网盘目录无法核验')
    return rows


def _actual(rows, path, storage, size, expected_id):
    matches = [item for item in rows if _field(item, 'path') == path]
    _require(len(matches) == 1, '网盘目标未找到或路径不唯一')
    fileid = _file(matches[0], path, storage, size)
    _require(not expected_id or fileid == expected_id, '网盘文件 ID 不符')
    return fileid


def verify_move(record, info):
    """Require a current, successful plugin-triggered move and a live directory entry."""
    src, dest = info['src_path'], record.dest
    target = _path(dest)
    storage = info.get('target_storage')
    size = (info.get('source_identity') or {}).get('size')
    _require(isinstance(info.get('history_baseline'), dict) and info.get('journal_id')
             and info.get('transfer_type') == 'move' and getattr(record, 'mode', None) == 'move'
             and getattr(record, 'status', None) is True
             and getattr(record, 'downloader', None) == info.get('trigger_downloader') == 'CloudSubscribeX'
             and getattr(record, 'src', None) == src and info.get('src_storage') == 'local'
             and storage and storage != 'local' and type(size) is int and size > 0
             and _path((info.get('target_dir') or '').rstrip('/')) in target.parents,
             '移动回执、来源或目标目录不符')
    _file(getattr(record, 'src_fileitem', None), src, 'local', size)
    expected_id = _file(getattr(record, 'dest_fileitem', None), dest, storage, size)
    fileid = _actual(_list(storage, target.parent), dest, storage, size, expected_id)
    return dict(path=dest, storage=storage, size=size, fileid=fileid, history_id=record.id)


def _same_title(info, old, target):
    previous = _path(old.get('path'))
    _require(previous.parent == target.parent and old.get('storage') == info['target_storage']
             and type(old.get('size')) is int and 0 < old['size'] < info['source_identity']['size'],
             '旧版目录、存储或大小不符')
    season, episode = old.get('season'), old.get('episode')
    for path in (previous, target):
        _require(path.suffix.lower() in {'.mkv', '.mp4', '.m4v', '.ts', '.m2ts', '.avi', '.mov', '.webm'},
                 '非视频文件')
        episodes = re.findall(r'(?i)(?<![a-z0-9])S(\d+)E(\d+)(?![a-z0-9]|[-~ ]+(?:E|S)?\d)', path.stem)
        if season is None and episode is None:
            tmdb = str(info.get('tmdbid') or '')
            _require(tmdb.isdigit() and '{tmdb-' + tmdb + '}' in target.parent.name
                     and not re.search(r'(?i)S\d+E\d+|trailer|sample|extra|幕后|预告', path.stem), '电影身份不确定')
        else:
            _require(len(episodes) == 1 and tuple(map(int, episodes[0])) == (season, episode)
                     and len(re.findall(r'(?i)S\d+E', path.stem)) == 1, '新旧版季集不一致')


def _remove_old(item):
    from app.chain.storage import StorageChain
    return StorageChain().delete_file(fileitem=item)


def _local(info, *, remove=False):
    path = Path(_path(info['src_path']))
    _require(path.parent.resolve(strict=True) == path.parent, '本地源目录已变更')
    fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        try:
            current = os.stat(path.name, dir_fd=fd, follow_symlinks=False)
        except FileNotFoundError:
            return 'moved'
        _require(_fingerprint(current) == info['source_identity'], '本地源文件身份已变更')
        if remove:
            os.unlink(path.name, dir_fd=fd)
            return 'removed'
    finally:
        os.close(fd)


def verify_completed_cleanup(info, proof):
    """只读确认中断前的清理结果。不得重新调用删除。"""
    _require(proof and proof == info.get('move_proof') and proof.get('history_id')
             and str(proof.get('fileid') or '').strip() not in ('', '0'), '移动回执不一致')
    target = _path(proof['path'])
    rows = _list(proof['storage'], target.parent)
    _actual(rows, proof['path'], proof['storage'], proof['size'], proof['fileid'])
    old = info.get('size_upgrade')
    if old is not None:
        for version in [old, *old.get('smaller_versions', [])]:
            _same_title(info, version, target)
            if version['path'] == proof['path']:
                continue
            old_id = str(version.get('fileid') or '')
            _require(old_id not in ('', '0') and all(
                _field(row, 'path') != version['path'] and str(_field(row, 'fileid')) != old_id
                for row in rows), '旧版仍在或无法确认')
    _require(_local(info) == 'moved', '本地源仍存在')


def finish_move(info, proof):
    """Re-read the live file before any deletion and again after removing an old version."""
    target = _path(proof['path'])
    storage = proof['storage']
    _require(storage == info['target_storage'] and proof['size'] == info['source_identity']['size'],
             '目标与源快照不符')
    _local(info)
    rows = _list(storage, target.parent)
    current_id = _actual(rows, proof['path'], storage, proof['size'], proof['fileid'])
    old = info.get('size_upgrade')
    if old is not None:
        versions = [old, *old.get('smaller_versions', [])]
        pending = []
        seen_ids = {current_id}
        for version in versions:
            _same_title(info, version, target)
            if version is not old:
                _require(old.get('episode') is not None and version['size'] < old['size'], '附加旧版不符')
            if version['path'] == proof['path']:
                continue
            old_id = str(version.get('fileid') or '')
            _require(current_id and old_id not in ('', '0') and old_id not in seen_ids, '新旧文件 ID 不确定')
            seen_ids.add(old_id)
            _actual(rows, version['path'], storage, version['size'], old_id)
            pending.append((version, old_id))

        for version, old_id in pending:
            for row in rows:
                name = PurePosixPath(_field(row, 'path') or '')
                if str(name) == proof['path'] or name.suffix.lower() not in {
                        '.mkv', '.mp4', '.m4v', '.ts', '.m2ts', '.avi', '.mov', '.webm', '.iso'}:
                    continue
                if old.get('episode') is not None and not re.search(
                        r'(?i)(?<![a-z0-9])S0*%dE0*%d(?![0-9])' % (old['season'], old['episode']), name.stem):
                    continue
                _require(0 < int(_field(row, 'size') or 0) <= old['size'], '同集或电影出现更大版本')
            _actual(rows, version['path'], storage, version['size'], old_id)
            item = next(row for row in rows if _field(row, 'path') == version['path'])
            _local(info)
            _require(_remove_old(item) is True, '旧版移除结果不确定')
            rows = _list(storage, target.parent)
            _actual(rows, proof['path'], storage, proof['size'], current_id)
            _require(all(_field(row, 'path') != version['path'] for row in rows), '旧版仍存在')
    return _local(info, remove=True)
