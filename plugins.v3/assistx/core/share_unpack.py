"""多分享拆包选集：按（剧，季，集）分组，每集按 分辨率>源质量>画质标签(DV/HDR>SDR)>大小 选最优。

从 CSX ``domain/share_unpack.py`` 移植并去宿主依赖（助手 X v2.0.0）：
纯函数（标准库 logging），不调 TMDB、不碰网络、不 import CSX / app.*。
集号正则与标题归一化在本模块内自带精简实现，语义与参考实现一致：

- 分组键 ``(group, season, episode)``，``group`` 带命名空间：
  ``t:<tmdbid>``（分享级 tmdbid > 调用级 tmdbid > 文件名 {tmdb-id} 标签）
  或 ``n:<归一化标题>``（两者永不撞组）。
- 同集跨分享取舍：分辨率高者优先，同分辨率源质量高者优先，再同则大文件优先；
  完全打平保留先解析到的那条并记日志。
- 特别篇（S00 / E00）进出 ``specials``，不参与跨分享选集。
- 解析不出季/集或标题歧义的文件进 ``unrecognized``，绝不静默丢弃。

已知局限（沿用参考实现）：一个文件只认第一个集号标记；不按扩展名过滤。
"""

from __future__ import annotations

import html
import logging
import os
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

# 集号解析正则（抄自 CSX domain/episode_parse.py，禁止 import CSX）
EPISODE_TAG_PATTERN = re.compile(r"[Ss](\d{1,2})[\s._-]*[Ee](\d{1,4})")
CN_EPISODE_PATTERN = re.compile(r"第\s*(\d{1,4})\s*[集话話]")

# 标题归一化正则（精简版 normalize_title：NFKC + html 反转义 + 去标点空白 + casefold）
_TITLE_SEPARATOR_RE = re.compile(
    r"[\s\u3000\-_:：~～·•丨｜|¦.,，。!！?？'\"“”‘’()（）\[\]【】/\\]+"
)

# SxxExx 之后才试的兜底：裸 E02（无季号时按第 1 季算）。
_BARE_EPISODE_PATTERN = re.compile(r"(?:^|[\s._-])[Ee](\d{1,3})(?=\D|$)", re.I)
# 文件名里嵌的 tmdbid 标签，如 {tmdb-223911}。
_TMDB_TAG_PATTERN = re.compile(r"\{tmdb-(\d+)\}", re.I)

# v2.2.4：中文网盘常见「纯数字集号文件名」（01.mkv / 05.mkv / 1.mkv / 001.mkv）。
# 只认 1-3 位纯数字（去扩展名后整体是数字）→ 集号 1-999；
# 1080 / 2026 这类 4 位数字（分辨率/年份）不匹配，仍算 unrecognized。
_PURE_NUMBER_PATTERN = re.compile(r"^\s*(\d{1,3})\s*$")

# v2.2.4：画质标签（同分辨率同源质量时的附加取舍项）：DV/HDR > SDR > 无标签。
_QUALITY_TAG_RANKS = (
    (2, re.compile(r"\bdv\b|\bdovi\b|\bdolby[.\s_-]*vision\b|杜比视界", re.I)),
    (1, re.compile(r"\bhdr(?:10\+?)?\b", re.I)),
)

# 画质解析：数字分辨率用词边界，避免 S01E07.2026.2160p 把集号/年份误当画质。
_RESOLUTION_LABELS = (
    (4320, re.compile(r"(?:^|[^0-9])(4320)p(?![0-9])|\b8k\b", re.I)),
    (2160, re.compile(r"(?:^|[^0-9])(2160)p(?![0-9])|\b4k\b|\buhd\b", re.I)),
    (1440, re.compile(r"(?:^|[^0-9])(1440)p(?![0-9])|\b2k\b", re.I)),
    (1080, re.compile(r"(?:^|[^0-9])(1080)p(?![0-9])|\bfhd\b", re.I)),
    (720, re.compile(r"(?:^|[^0-9])(720)p(?![0-9])|\bhd\b", re.I)),
    (480, re.compile(r"(?:^|[^0-9])(480)p(?![0-9])|\bsd\b", re.I)),
)
# 源质量粗分：REMUX > BluRay > WEB-DL > WEBRip > HDTV > 其它。
_SOURCE_RANKS = (
    (5, re.compile(r"\bremux\b", re.I)),
    (4, re.compile(r"\bblu[-_. ]?ray\b|\bbb[-_. ]?remux\b|\bbd\b|\bbdrip\b|\bbrrip\b", re.I)),
    (3, re.compile(r"\bweb[-_. ]?dl\b|\bweb[-_. ]?dlrip\b", re.I)),
    (2, re.compile(r"\bwebrip\b|\bweb\b", re.I)),
    (1, re.compile(r"\bhdtv\b", re.I)),
)

_REASON_NO_EPISODE = "no-episode"
_REASON_AMBIGUOUS_TITLE = "ambiguous-title"
_REASON_EMPTY_NAME = "empty-name"

__all__ = [
    "EPISODE_TAG_PATTERN", "CN_EPISODE_PATTERN", "normalize_title",
    "parse_resolution_score", "parse_source_rank", "parse_quality_tag_rank",
    "resolution_label",
    "SelectedFile", "UnrecognizedFile", "SpecialFile", "UnpackResult",
    "parse_episode", "parse_episode_from_item", "unpack_shares",
    "group_selected_by_share",
]


def _join_name_path(name: str, path: str) -> str:
    """把文件名与目录路径拼成一段文本，供画质/源质量合并解析。

    v2.2.4：纯数字文件名（01.mkv）本身没有画质信息，画质在目录 path 里
    （如 ``疾风劲草/4K``、``4K HDR 高码率``）。用一个空格拼接避免数字粘连。
    """
    return f"{str(name or '')} {str(path or '')}"


def parse_resolution_score(name: str, path: str = "") -> int:
    """从文件名（及可选目录路径）解析画质等级分（越高越清晰）；解析不出返回 0。

    大小写不敏感，按 4320/2160/1440/1080/720/480 从高到低匹配：
    ``2160p``/``4K``/``UHD``→2160，``1080p``/``FHD``→1080，
    ``720p``/``HD``→720，``480p``/``SD``→480。
    数字分辨率用 ``(?:^|[^0-9])<n>p(?![0-9])`` 边界，缩写词用 ``\\b``，
    因此 ``S01E07.2026.2160p`` 只会命中 2160p，不会把 07/2026 误判成画质。

    v2.2.4：``path``（Gopeed resolve 的目录相对路径，如 ``疾风劲草/4K``）
    会与文件名合并解析，纯数字文件名也能从目录名得到画质。
    """
    text = _join_name_path(name, path)
    for score, pattern in _RESOLUTION_LABELS:
        if pattern.search(text):
            return score
    return 0


def parse_source_rank(name: str, path: str = "") -> int:
    """源质量粗分：REMUX=5 > BluRay=4 > WEB-DL=3 > WEBRip=2 > HDTV=1 > 其它=0。

    v2.2.4：``path`` 与文件名合并解析，源质量也可能只写在目录名里。
    """
    text = _join_name_path(name, path)
    for rank, pattern in _SOURCE_RANKS:
        if pattern.search(text):
            return rank
    return 0


def parse_quality_tag_rank(name: str, path: str = "") -> int:
    """画质标签分：DV/DoVi/杜比视界=2 > HDR/HDR10=1 > SDR/无=0。

    v2.2.4：同分辨率、同源质量时用画质标签做附加取舍（DV/HDR > SDR）。
    """
    text = _join_name_path(name, path)
    for rank, pattern in _QUALITY_TAG_RANKS:
        if pattern.search(text):
            return rank
    return 0


def resolution_label(score: int) -> str:
    """画质分对应的短标签，供选集日志核对；未知返回 ``unknown``。"""
    return {
        4320: "8K", 2160: "4K", 1440: "1440p", 1080: "1080p",
        720: "720p", 480: "480p",
    }.get(int(score or 0), "unknown")


def normalize_title(value: object) -> str:
    """生成忽略空白、标点和大小写的标题指纹（CSX matching 精简抄写）。"""
    text = unicodedata.normalize("NFKC", html.unescape(str(value or ""))).casefold()
    return _TITLE_SEPARATOR_RE.sub("", text)


@dataclass(frozen=True)
class SelectedFile:
    """选中的文件：某集跨分享按 分辨率>源质量>画质标签>大小 选最优后剩下的那一个。"""

    file: Any  # 原始文件条目（dict 或对象），按它回推 selectFiles
    share: str  # 文件来自哪个分享（分享链接 / ID / 标识）
    group: str  # 分组命名空间：t:<tmdbid> 或 n:<归一化标题>
    season: int
    episode: int
    name: str
    size: int
    file_id: str = ""  # 文件在分享里的 ID（有才填，供 selectFiles 复核用）
    resolution: int = 0  # 画质分（parse_resolution_score）
    source_rank: int = 0  # 源质量分（parse_source_rank）
    quality_tag: int = 0  # 画质标签分（DV/HDR>SDR，parse_quality_tag_rank）

    @property
    def quality_key(self) -> Tuple[int, int, int, int]:
        """同集取舍的比较键：分辨率 > 源质量 > 画质标签(DV/HDR>SDR) > 大小。"""
        return (self.resolution, self.source_rank, self.quality_tag, self.size)


@dataclass(frozen=True)
class UnrecognizedFile:
    """未识别文件：解析不出季/集，或标题歧义，不参与选集。"""

    file: Any
    share: str
    name: str
    reason: str  # no-episode / ambiguous-title / empty-name
    file_id: str = ""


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


def _file_path(item: Any) -> str:
    """取文件项里的目录相对路径（Gopeed resolve 的 path，如 ``疾风劲草/4K``）。"""
    return str(_field(item, "path", "dir", "directory") or "")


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

    标题取集号标记之前的部分（未归一化）；季号缺省按第 1 季算；季号或
    集号为 0 时原样返回，由调用方判特别篇。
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


def _split_path_parts(path: str) -> List[str]:
    """把目录相对路径拆成各级目录名（兼容 ``/`` 与 ``\\``）。"""
    text = str(path or "").strip().replace("\\", "/").strip("/")
    if not text:
        return []
    return [part for part in text.split("/") if part]


def _title_from_path(path: str, name: str) -> str:
    """纯数字文件的标题候选：优先取目录路径的父目录名，无父目录用文件名去数字。

    ``疾风劲草/4K`` → ``疾风劲草``（去掉最后一段画质目录，取父目录名，用于
    分组命名空间，保证同一剧不同画质子目录能对齐到同一组）。
    兼容 ``path`` 含文件名的情况（如 ``疾风劲草/4K/05.mkv``）：先剥掉文件名段。
    """
    parts = _split_path_parts(path)
    base = os.path.basename(str(name or "").strip())
    if parts and base and parts[-1] == base:
        parts = parts[:-1]
    if len(parts) >= 2:
        return "/".join(parts[:-1])
    if len(parts) == 1:
        # 只有一级目录（没有父目录）：用它自身当标题候选。
        return parts[0]
    stem = os.path.splitext(base)[0]
    return re.sub(r"\d+", "", stem).strip()


def _parse_pure_number_episode(name: str) -> Optional[int]:
    """文件名主干整体是纯数字且 1<=n<=999 时返回集号，否则 None。

    ``01``/``1``/``001`` → 1；``1080``/``2026``（4 位）→ None（分辨率/年份）。
    """
    stem = os.path.splitext(str(name or "").strip())[0]
    match = _PURE_NUMBER_PATTERN.match(stem)
    if not match:
        return None
    value = int(match.group(1))
    return value if 1 <= value <= 999 else None


def parse_episode_from_item(item: Any) -> Optional[Tuple[str, int, int]]:
    """从文件项解析 ``(标题, 季, 集)``：先看文件名，再退回纯数字集号 + 目录标题。

    v2.2.4：中文网盘常见 ``01.mkv`` / ``05.mkv`` 这类纯数字文件名，剧名/画质
    在目录 path 里（如 ``疾风劲草/4K``）。此时集号取纯数字，季按 1，标题取
    目录父目录名用于分组。文件名本身能解析（SxxExx/第N集/Exx）时沿用原逻辑。
    """
    name = _file_name(item)
    parsed = parse_episode(name)
    if parsed is not None:
        return parsed
    episode = _parse_pure_number_episode(name)
    if episode is None:
        return None
    title = _title_from_path(_file_path(item), name)
    return (title, 1, episode)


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
    ``files``（文件清单）与可选的 ``share``（分享标识）、``tmdbid``
    （该分享的任务上下文 tmdbid）。单个 dict（带 ``files`` 键）或 None
    也接受；不带 ``files`` 的裸文件清单当作一个匿名分享。文件条目是
    dict（含 ``name``/``size``/``id``）或对象（同名属性）。

    返回 :class:`UnpackResult`：每集按 分辨率>源质量>画质标签>大小 选出的最优文件
    （带来源分享与画质标签）、未识别清单、特别篇清单。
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
    upgrades = 0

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
            # 裸文件清单：当作一个匿名分享（无法回推 selectFiles，但选集正确）。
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
                        file=item, share=label, name=name,
                        reason=_REASON_EMPTY_NAME, file_id=_file_id(item),
                    )
                )
                continue
            parsed = parse_episode_from_item(item)
            if parsed is None:
                result.unrecognized.append(
                    UnrecognizedFile(
                        file=item, share=label, name=name,
                        reason=_REASON_NO_EPISODE, file_id=_file_id(item),
                    )
                )
                continue
            title, season, episode = parsed
            if season == 0 or episode == 0:
                result.specials.append(
                    SpecialFile(
                        file=item, share=label, season=season, episode=episode,
                        name=name, size=size, file_id=_file_id(item),
                    )
                )
                continue
            group = _group_for(title, name, share_id, call_tmdbid)
            if group.startswith("n:"):
                title_grouped += 1
                if not group[2:]:
                    # 有集号但标题归一化后为空、又没有 tmdbid：标题歧义。
                    result.unrecognized.append(
                        UnrecognizedFile(
                            file=item, share=label, name=name,
                            reason=_REASON_AMBIGUOUS_TITLE, file_id=_file_id(item),
                        )
                    )
                    continue
            key = (group, season, episode)
            path = _file_path(item)
            resolution = parse_resolution_score(name, path)
            source_rank = parse_source_rank(name, path)
            quality_tag = parse_quality_tag_rank(name, path)
            candidate = SelectedFile(
                file=item, share=label, group=group, season=season,
                episode=episode, name=name, size=size, file_id=_file_id(item),
                resolution=resolution, source_rank=source_rank,
                quality_tag=quality_tag,
            )
            current = best.get(key)
            if current is None:
                best[key] = candidate
                order.append(key)
            elif candidate.quality_key > current.quality_key:
                upgrades += 1
                logger.info(
                    "拆包选集同集换更优："
                    f"{group} S{season:02d}E{episode:02d}，"
                    f"保留 {name}（{resolution_label(resolution)}/源{source_rank}/{size}），"
                    f"跳过 {current.name}（{resolution_label(current.resolution)}/"
                    f"源{current.source_rank}/{current.size}）。"
                )
                best[key] = candidate
            elif candidate.quality_key == current.quality_key:
                ties += 1
                logger.info(
                    "拆包选集同集画质、源质量与大小均相同，保留先解析到的："
                    f"{group} S{season:02d}E{episode:02d}，"
                    f"保留 {current.name}（{resolution_label(current.resolution)}/"
                    f"源{current.source_rank}/{current.size}），"
                    f"跳过 {name}（{resolution_label(resolution)}/{source_rank}/{size}）。"
                )
            else:
                logger.debug(
                    f"拆包选集同集保留更优：{group} S{season:02d}E{episode:02d}，"
                    f"保留 {current.name}（{resolution_label(current.resolution)}/"
                    f"源{current.source_rank}/{current.size}），"
                    f"跳过 {name}（{resolution_label(resolution)}/{source_rank}/{size}）。"
                )

    result.selected.extend(best[key] for key in order)
    if title_grouped:
        logger.info(
            "拆包按标题+季+集分组："
            f"{title_grouped}/{total} 个文件没有 tmdbid，标题归一化后按 "
            "n:<标题> 分组，每集按 分辨率>源质量>画质标签>大小 选最优。"
        )
    if total:
        logger.info(
            f"拆包选集：{total} 个文件按集选优后选中 {len(result.selected)} 个，"
            f"特别篇 {len(result.specials)} 个，未识别 {len(result.unrecognized)} 个，"
            f"画质升级 {upgrades} 次，同集完全打平 {ties} 次。"
        )
        for item in result.selected:
            logger.info(
                f"拆包选中：{item.group} S{item.season:02d}E{item.episode:02d} → "
                f"{item.name}（{resolution_label(item.resolution)}/源{item.source_rank}/"
                f"{item.size}，来自 {item.share or '匿名分享'}）。"
            )
    return result


def group_selected_by_share(result: UnpackResult) -> Dict[str, List[SelectedFile]]:
    """把选中的文件按来源分享分组，供按分享回推 selectFiles。"""
    grouped: Dict[str, List[SelectedFile]] = {}
    for selected in result.selected or []:
        grouped.setdefault(selected.share, []).append(selected)
    return grouped
