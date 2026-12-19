"""STRM2 只读判重的季集身份解析，不依赖 MoviePilot 宿主。

文件名的 SxxExx 标签优先于其它文件名季号；文件无季号时才取最近的
显式季目录（含扫描根）。请求的目标季仅用于过滤，绝不作为未知季的缺省。
"""

from __future__ import annotations

import re
from pathlib import PurePosixPath
from typing import Optional

_TAG = re.compile(r"S(\d{1,3})[\s._-]*E(\d{1,4})(?!\d)", re.IGNORECASE)
_NUMBER = r"(?:\d{1,4}|[零〇一二两兩三四五六七八九十百千]+)"
_RANGE = r"[-~～–—至到]"
_CN_SEASON = re.compile(rf"第\s*({_NUMBER})\s*季")
_EN_SEASON = re.compile(r"(?<![A-Za-z])Season[\s._-]*(\d{1,3})(?!\d)", re.IGNORECASE)
_SEASON_RANGE = re.compile(
    rf"Season[\s._-]*(\d{{1,3}})\s*{_RANGE}\s*(\d{{1,3}})", re.IGNORECASE,
)
_BARE_SEASON = re.compile(r"(?:^|[^0-9A-Za-z])S(\d{1,3})(?![0-9A-Za-z])", re.IGNORECASE)
_CN_EPISODE = re.compile(
    rf"第\s*({_NUMBER})\s*(?:[集话話]\s*)?"
    rf"(?:{_RANGE}\s*第?\s*({_NUMBER})\s*)?[集话話]"
)
_EPISODE = re.compile(r"(?<![A-Za-z0-9])EP?(\d{1,4})(?!\d)", re.IGNORECASE)
_BARE_EPISODE = re.compile(
    r"(?:^|[-–—\s\[])(\d{1,4})(?=$|[^0-9A-Za-z]|v\d)", re.IGNORECASE,
)
_RANGE_END = re.compile(
    rf"\s*{_RANGE}\s*(?:S(?P<season>\d{{1,3}})[\s._-]*)?"
    r"(?:EP?)?(?P<episode>\d{1,4})(?=$|[^0-9A-Za-z]|[ev]\d)", re.IGNORECASE,
)
_NEXT_EPISODE = re.compile(
    r"[\s._-]*EP?(\d{1,4})(?=$|[^0-9A-Za-z]|[ev]\d)", re.IGNORECASE,
)
_NOT_EPISODES = {480, 576, 720, 1080, 2160, 4320}
_CN_DIGITS = dict(zip("零〇一二两兩三四五六七八九", (0, 0, 1, 2, 2, 2, 3, 4, 5, 6, 7, 8, 9)))
_CN_UNITS = {"十": 10, "百": 100, "千": 1000}


def _number(text: str) -> int:
    if text.isdecimal():
        return int(text)
    if not any(char in _CN_UNITS for char in text):
        return int("".join(str(_CN_DIGITS[char]) for char in text))
    total = digit = 0
    for char in text:
        if char in _CN_UNITS:
            total += (digit or 1) * _CN_UNITS[char]
            digit = 0
        else:
            digit = _CN_DIGITS[char]
    return total + digit


def _season_markers(text: str) -> set[int]:
    seasons = {int(tag.group(1)) for tag in _TAG.finditer(text)}
    seasons.update(_number(tag.group(1)) for tag in _CN_SEASON.finditer(text))
    seasons.update(int(tag.group(1)) for tag in _BARE_SEASON.finditer(text))
    seasons.update(int(tag.group(1)) for tag in _EN_SEASON.finditer(text))
    season_range = _SEASON_RANGE.fullmatch(text.strip())
    if season_range:
        seasons.add(int(season_range.group(2)))
    if text.strip().casefold() in {"special", "specials", "特别篇", "特別篇", "特典"}:
        seasons.add(0)
    return seasons


def _episode_chain(text: str, end: int, first: int, season: Optional[int] = None) -> set[int]:
    """展开 E01E02、E01-E03、E01-03；跨季范围不作同季展开。"""
    episodes = {first} if first > 0 else set()
    previous = first
    while end < len(text):
        match = _RANGE_END.match(text, end)
        if match:
            explicit = match.group("season")
            if explicit is not None and int(explicit) != season:
                break
            number = int(match.group("episode"))
            if 0 < previous <= number:
                episodes.update(range(previous, number + 1))
        else:
            match = _NEXT_EPISODE.match(text, end)
            if not match:
                break
            number = int(match.group(1))
            if number > 0:
                episodes.add(number)
        previous, end = number, match.end()
    return episodes


def _untagged_episodes(text: str) -> set[int]:
    chinese = list(_CN_EPISODE.finditer(text))
    if chinese:
        episodes: set[int] = set()
        for match in chinese:
            first = _number(match.group(1))
            last = _number(match.group(2)) if match.group(2) is not None else first
            if 0 < first <= last:
                episodes.update(range(first, last + 1))
        return episodes
    tagged = list(_EPISODE.finditer(text))
    if tagged:
        return set().union(*(
            _episode_chain(text, match.end(), int(match.group(1))) for match in tagged
        ))
    for match in _BARE_EPISODE.finditer(text):
        first = int(match.group(1))
        # 无 E/集 标签的年份、分辨率不猜成集号。
        if 0 < first <= 999 and first not in _NOT_EPISODES:
            return _episode_chain(text, match.end(), first)
    return set()


def episode_numbers_for_season(
        name: str, relative_path: str, root_path: str, season: int,
) -> set[int]:
    """给定树节点，只返回可以明确归属目标季的正集号。

    文件显式季号 > 最近季目录 > 扫描根及其父目录；同一层有相互冲突的
    季号时不猜。整剧根的 E01/第1集/01 等无季散文件返回空集合。
    """
    text = PurePosixPath(str(name or "").replace("\\", "/")).name
    target = int(season)
    tags = list(_TAG.finditer(text))
    if tags:
        episodes: set[int] = set()
        for tag in tags:
            file_season = int(tag.group(1))
            if file_season == target:
                episodes.update(_episode_chain(text, tag.end(), int(tag.group(2)), file_season))
        return episodes
    seasons = _season_markers(text)
    if not seasons:
        root = PurePosixPath(str(root_path or "").replace("\\", "/"))
        relative = PurePosixPath(str(relative_path or text).replace("\\", "/"))
        for component in reversed((*root.parts, *relative.parts[:-1])):
            seasons = _season_markers(component)
            if seasons:
                break
    if seasons != {target}:
        return set()
    # Season 02 - 07 / S2 - 07 的季号不能被纯数字集号兜底再次消费。
    for pattern in (_CN_SEASON, _EN_SEASON, _BARE_SEASON):
        text = pattern.sub(" ", text)
    return _untagged_episodes(text)
