"""Resolve competing playback targets before any STRM is written."""
from collections import defaultdict
from pathlib import PurePosixPath
import re

from .episode_identity import episode_numbers_for_season
from .pan_tree import FileEntry


_TAG = re.compile(r'(?i)(?<![a-z0-9])S(\d{1,3})[ ._-]*E(\d{1,4})(?!\d)')
_PART = re.compile(r'(?i)(?:part|pt|cd|disc|disk)[ ._-]*\d+|[上下]集|[上下]篇|预告|花絮|特辑|trailer|sample|extras?|bonus|behind.the.scenes')


def show_id(folder):
    matches = re.findall(r'\{tmdb(?:-|id=)([0-9]+)\}', folder, re.I)
    return matches[0] if len(matches) == 1 and matches[0].strip('0') else None


def _group(entry, relative):
    # Only merge explicit single episodes of one identified show, never extras or packs.
    path = PurePosixPath(relative)
    tags = list(_TAG.finditer(entry.name))
    if len(tags) == 1 and not _PART.search(entry.name) and relative.startswith('剧集/'):
        season, episode = map(int, tags[0].groups())
        folder = re.fullmatch(r'(?i)Season[ ._-]*(\d+)', path.parent.name)
        tmdb = show_id(path.parent.parent.name)
        if (folder and season > 0 and int(folder[1]) == season and episode > 0
                and tmdb
                and episode_numbers_for_season(entry.name, relative, '/', season) == {episode}):
            return ('episode', tmdb, season, episode)
    return ('path', relative)


def _rank(entry):
    return (-entry.size, entry.name, str(entry.id), entry.pickcode, entry.path)


def select_versions(generator, entries):
    """Return selected entries, paths needing a smart refresh and suppressed count."""
    if getattr(generator, 'upgrade_mode', None) != 'largest':
        return entries, set(), 0
    groups = defaultdict(list)
    retained = []
    for raw in entries:
        entry = FileEntry.from_mapping(raw) if isinstance(raw, dict) else raw
        if getattr(entry, 'is_dir', False):
            retained.append(entry)
            continue
        relative = generator.relative_path(entry)
        if not relative or generator.blacklist_match(entry.name) is not None:
            retained.append(entry)
            continue
        groups[_group(entry, relative)].append(entry)
    refresh = set()
    suppressed = 0
    for versions in groups.values():
        if len(versions) == 1:
            retained.extend(versions)
            # The path can survive a replacement even when its old playback URL cannot.
            refresh.add(generator.relative_path(versions[0]))
            continue
        if any(item.size <= 0 for item in versions):
            # Never drop distinct paths based on incomplete size information.
            if len({generator.relative_path(v) for v in versions}) != len(versions):
                raise ValueError('Ambiguous STRM target with unknown file size')
            retained.extend(versions)
            continue
        winner = min(versions, key=_rank)
        retained.append(winner)
        refresh.add(generator.relative_path(winner))
        suppressed += len(versions) - 1
    return retained, refresh, suppressed
