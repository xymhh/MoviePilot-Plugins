"""多分享拆包选集：按（剧，季，集）分组，每集只留最大的一个文件。

纯函数（标准库 + ``app.log``），不调 TMDB、不碰网络、不碰 ``app.*``。

输入是各分享 resolve 出来的文件清单（第 3 步的 Gopeed service 调
``resolve`` 拿到什么就传什么）；输出是第 3 步按分享回推 ``selectFiles``
要用的选集结果：每集选中的文件 + 它来自哪个分享，未识别与特别篇
另列清单，调用方人工处理。

分组键是 ``(group, season, episode)``，其中 ``group`` 带命名空间：

- ``t:<tmdbid>``——tmdbid 已知时用它分组。tmdbid 的来源按优先级是：
  分享级上下文（订阅/搜索已识别的 tmdbid，随分享条目传进来）→
  调用级 ``tmdbid`` 参数 → 文件名里嵌的 ``{tmdb-<id>}`` 标签。
  任务上下文最优先，文件名标签只当兜底。
- ``n:<归一化标题>``——tmdbid 未知时，标题先走
  ``domain.matching.normalize_title`` 归一化再分组。``t:`` 与 ``n:``
  两类键永远不可能撞到一起（同名不同剧也不会误组到一起）。

同集取舍：只比大小，留最大的；大小相等留先解析到的那一个并记日志
（开放决策 4：只比大小）。

特别篇 / OVA（S00 等，季号为 0，或集号为 0）：不参与跨分享选集，
单独放在 ``specials`` 里，调用方以后看得到、能覆盖（开放决策 3）。

未识别：解析不出季/集，或有集号但标题为空又没有 tmdbid（标题歧义），
进 ``unrecognized`` 清单，不参与选集，也绝不静默丢弃（开放决策 9）。

已知局限（照 V2 同款行为，未在本步扩大范围）：

- 一个文件只认第一个集号标记；多集连播文件（如 ``S01E01E02``）按
  首集参与选集，另一集不单独占位。
- 文件清单里不按扩展名过滤：非视频文件解析不出集号时同样进未识别
  清单，由调用方决定怎么处理。
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from app.log import logger

from .episode_parse import CN_EPISODE_PATTERN, EPISODE_TAG_PATTERN
from .matching import normalize_title

# SxxExx 之后才试的兜底：裸 E02（无季号时按第 1 季算，照 V2）。
_BARE_EPISODE_PATTERN = re.compile(r"(?:^|[\s._-])[Ee](\d{1,3})(?=\D|$)", re.I)
# 文件名里嵌的 tmdbid 标签，如 {tmdb-223911}。
_TMDB_TAG_PATTERN = re.compile(r"\{tmdb-(\d+)\}", re.I)

_REASON_NO_EPISODE = "no-episode"
_REASON_AMBIGUOUS_TITLE = "ambiguous-title"
_REASON_EMPTY_NAME = "empty-name"


@dataclass(frozen=True)
class SelectedFile:
    """选中的文件：某集跨分享取最大后剩下的那一个。"""

    file: Any  # 原始文件条目（dict 或对象），第 3 步按它回推 selectFiles
    share: str  # 文件来自哪个分享（分享链接 / ID / 标识）
    group: str  # 分组命名空间：t:<tmdbid> 或 n:<归一化标题>
    season: int
    episode: int
    name: str
    size: int
    file_id: str = ""  # 文件在分享里的 ID（有才填，供 selectFiles 复核用）


@dataclass(frozen=True)
class UnrecognizedFile:
    """未识别文件：解析不出季/集，或标题歧义，不参与选集。"""

    file: Any
    share: str
    name: str
    reason: str  # no-episode / ambiguous-title / empty-name
    file_id: str = ""  # 文件在分享里的 ID（有才填）


@dataclass(frozen=True)
class SpecialFile:
    """特别篇 / OVA（S00 等）：不参与跨分享选集，单独保留待覆盖。"""

    file: Any
    share: str
    season: int
    episode: int
    name: str
    size: int
    file_id: str = ""


@dataclass(frozen=True)
class UnpackResult:
    """拆包选集结果：选中、未识别、特别篇三份清单。"""

    selected: List[SelectedFile] = field(default_factory=list)
    unrecognized: List[UnrecognizedFile] = field(default_factory=list)
    specials: List[SpecialFile] = field(default_factory=list)


def _field(item: Any, *keys: str) -> Any:
    """从 dict 或对象上按顺序取第一个非空字段。"""
    for key in keys:
        if isinstance(item, dict):
            value = item.get(key)
        else:
            value = getattr(item, key, None)
        if value is not None and value != "":
            return value
    return None


def _file_name(item: Any) -> str:
    return str(_field(item, "name", "file_name") or "")


def _file_size(item: Any) -> int:
    try:
        return max(0, int(_field(item, "size") or 0))
    except (TypeError, ValueError):
        return 0


def _file_id(item: Any) -> str:
    return str(_field(item, "id", "file_id") or "")


def _share_tmdbid(share: Any) -> Optional[str]:
    raw = _field(share, "tmdbid", "tmdb_id")
    if raw is None:
        return None
    text = str(raw).strip()
    if not text or text == "0":
        return None
    return text


def _share_files(share: Any) -> List[Any]:
    files = _field(share, "files")
    if files is None:
        return []
    if isinstance(files, (str, bytes)):
        return []
    return list(files)


def _share_label(share: Any) -> str:
    return str(_field(share, "share", "share_url", "share_id", "url", "id", "label") or "")


def parse_episode(name: str) -> Optional[Tuple[str, int, int]]:
    """从文件名解析 ``(标题, 季, 集)``，解析不出集号返回 None。

    标题取集号标记之前的部分（未归一化的原始标题，调用方要归一化时
    再走 ``normalize_title``）。季号缺省时按第 1 季算；季号或集号为 0
    时原样返回，由调用方判特别篇。
    """
    base = str(name or "").strip()
    if not base:
        return None
    stem = os.path.splitext(base)[0]
    match = EPISODE_TAG_PATTERN.search(stem)
    if match:
        season, episode = int(match.group(1)), int(match.group(2))
        return (stem[:match.start()].strip(), season, episode)
    match = CN_EPISODE_PATTERN.search(stem)
    if match:
        return (stem[:match.start()].strip(), 1, int(match.group(1)))
    match = _BARE_EPISODE_PATTERN.search(stem)
    if match:
        return (stem[:match.start()].strip(), 1, int(match.group(1)))
    return None


def _group_for(
    parsed_title: str, name: str, share_tmdbid: Optional[str], call_tmdbid: Optional[str]
) -> str:
    """算分组命名空间：有 tmdbid 用 ``t:``，否则标题归一化后用 ``n:``。"""
    tmdbid = share_tmdbid or call_tmdbid
    if tmdbid is None:
        tag = _TMDB_TAG_PATTERN.search(str(name or ""))
        if tag:
            tmdbid = tag.group(1)
    if tmdbid:
        return f"t:{tmdbid}"
    return f"n:{normalize_title(parsed_title)}"


def unpack_shares(shares: Any, tmdbid: Any = None) -> UnpackResult:
    """把多个分享 resolve 出来的文件清单合起来拆包选集。

    ``shares`` 是分享条目的可迭代对象，每个条目是 dict 或对象，含
    ``files``（文件清单）与可选的 ``share``（分享标识：链接 / ID /
    备注）、``tmdbid``（该分享的任务上下文 tmdbid）。单个 dict（带
    ``files`` 键）或 ``None`` 也接受，分别当作一个分享与空输入；不带
    ``files`` 的裸文件清单当作一个匿名分享。文件条目是 dict（含
    ``name``/``size``/``id``，也认 ``file_name``/``file_id``）或对象
    （同名属性）。

    ``tmdbid`` 是调用级任务上下文 tmdbid（订阅/搜索已识别的），分享级
    有值时分享级优先。返回 :class:`UnpackResult`：每集最大的选中文件
    （带来源分享）、未识别清单、特别篇清单。
    """
    call_tmdbid = None
    if tmdbid is not None:
        text = str(tmdbid).strip()
        if text and text != "0":
            call_tmdbid = text

    if shares is None:
        entries: List[Any] = []
    elif isinstance(shares, dict) and "files" in shares:
        entries = [shares]
    elif isinstance(shares, (str, bytes)):
        entries = []
    else:
        try:
            entries = list(shares)
        except TypeError:
            entries = []

    result = UnpackResult()
    best: Dict[Tuple[str, int, int], SelectedFile] = {}
    order: List[Tuple[str, int, int]] = []
    total = 0
    title_grouped = 0
    ties = 0

    for share in entries:
        if isinstance(share, dict) and "files" in share:
            files = _share_files(share)
            label = _share_label(share)
            share_id = _share_tmdbid(share)
        elif hasattr(share, "files"):
            files = _share_files(share)
            label = _share_label(share)
            share_id = _share_tmdbid(share)
        elif isinstance(share, (list, tuple, set)):
            # 裸文件清单：当作一个匿名分享（无标识，第 3 步无法按分享
            # 回推 selectFiles，但选集本身仍正确）。
            files = list(share)
            label = ""
            share_id = None
        else:
            # 既不是分享条目也不是文件清单：畸形输入，直接跳过。
            continue
        for item in files:
            total += 1
            name = _file_name(item)
            size = _file_size(item)
            if not name:
                result.unrecognized.append(
                    UnrecognizedFile(
                        file=item,
                        share=label,
                        name=name,
                        reason=_REASON_EMPTY_NAME,
                        file_id=_file_id(item),
                    )
                )
                continue
            parsed = parse_episode(name)
            if parsed is None:
                result.unrecognized.append(
                    UnrecognizedFile(
                        file=item,
                        share=label,
                        name=name,
                        reason=_REASON_NO_EPISODE,
                        file_id=_file_id(item),
                    )
                )
                continue
            title, season, episode = parsed
            if season == 0 or episode == 0:
                result.specials.append(
                    SpecialFile(
                        file=item,
                        share=label,
                        season=season,
                        episode=episode,
                        name=name,
                        size=size,
                        file_id=_file_id(item),
                    )
                )
                continue
            group = _group_for(title, name, share_id, call_tmdbid)
            if group.startswith("n:"):
                title_grouped += 1
                if not group[2:]:
                    # 有集号但标题归一化后为空、又没有 tmdbid：标题歧义，
                    # 不参与选集，进未识别清单人工处理。
                    result.unrecognized.append(
                        UnrecognizedFile(
                            file=item,
                            share=label,
                            name=name,
                            reason=_REASON_AMBIGUOUS_TITLE,
                            file_id=_file_id(item),
                        )
                    )
                    continue
            key = (group, season, episode)
            current = best.get(key)
            if current is None:
                best[key] = SelectedFile(
                    file=item,
                    share=label,
                    group=group,
                    season=season,
                    episode=episode,
                    name=name,
                    size=size,
                    file_id=_file_id(item),
                )
                order.append(key)
            elif size > current.size:
                best[key] = SelectedFile(
                    file=item,
                    share=label,
                    group=group,
                    season=season,
                    episode=episode,
                    name=name,
                    size=size,
                    file_id=_file_id(item),
                )
            elif size == current.size:
                ties += 1
                logger.info(
                    "拆包选集同集大小相同，保留先解析到的："
                    f"{group} S{season:02d}E{episode:02d}，"
                    f"保留 {current.name}（{current.size}），"
                    f"跳过 {name}（{size}）。"
                )

    result.selected.extend(best[key] for key in order)
    if title_grouped:
        logger.info(
            "拆包按标题+季+集分组："
            f"{title_grouped}/{total} 个文件没有 tmdbid，标题归一化后按 "
            "n:<标题> 分组，每集只留最大的一个。"
        )
    if total:
        logger.info(
            f"拆包选集：{total} 个文件按集取最大后选中 {len(result.selected)} 个，"
            f"特别篇 {len(result.specials)} 个，未识别 {len(result.unrecognized)} 个，"
            f"同集大小相同 {ties} 次。"
        )
    return result


def group_selected_by_share(result: UnpackResult) -> Dict[str, List[SelectedFile]]:
    """把选中的文件按来源分享分组，供第 3 步按分享回推 selectFiles。"""
    grouped: Dict[str, List[SelectedFile]] = {}
    for selected in result.selected or []:
        grouped.setdefault(selected.share, []).append(selected)
    return grouped
