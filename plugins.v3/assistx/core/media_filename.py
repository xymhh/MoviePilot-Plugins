"""下载完成后生成标准点分媒体文件名（助手 X v2.3.0，方案 B）。

目标格式（无单集标题）：::

    <英文剧名>.<年份>.S<季>E<集>.<分辨率>.<平台>.<资源类型>.<音频>.<特效>.<视频编码>-<发布组>.<扩展名>

技术字段（分辨率/音频/特效/视频编码）优先用 ``ffprobe`` 读取真实码流信息；
平台/资源类型/发布组读不到，只能从原文件名、目录名、PanSou 标题等提示里
提取。剧名/年份/季集来自 ``media`` 身份（labels + TMDB API 补充）。

本模块只做“生成 + 同目录 ``os.replace`` 重命名”，**不调用 MP 的 rename API**
（已证实不可靠），也不做入库后的再次重命名（MP 自己的模板仍生效）。任何
异常都由调用方兜底：保留原文件名继续整理，绝不阻断下载后整理链路。
"""

from __future__ import annotations

import json
import logging
import os
import posixpath
import re
import subprocess
from typing import Any, Dict, List, Optional, Sequence, Tuple

try:
    from app.sdk.logging import logger
except ImportError:
    try:
        from app.log import logger
    except ImportError:
        logger = logging.getLogger(__name__)

__all__ = [
    "DEFAULT_FFPROBE_PATH",
    "FFPROBE_TIMEOUT_SECONDS",
    "probe_media",
    "extract_source_tags",
    "build_standard_name",
    "rename_for_organize",
]

#: 默认 ffprobe（MP 容器内 /usr/local/bin/ffprobe，8.1.1 已确认可用）。
DEFAULT_FFPROBE_PATH = "/usr/local/bin/ffprobe"
FFPROBE_TIMEOUT_SECONDS = 30

# ffprobe 真实字段 → 标准命名标签的映射表。
_CODEC_VIDEO = {
    "hevc": "H.265", "h265": "H.265", "x265": "H.265",
    "h264": "H.264", "avc": "H.264", "x264": "H.264",
    "av1": "AV1", "mpeg4": "MPEG-4", "mpeg2video": "MPEG-2",
}
_AUDIO_CODEC = {
    "eac3": "DDP", "ac3": "AC3", "aac": "AAC", "truehd": "TrueHD",
    "dts": "DTS", "flac": "FLAC", "mp3": "MP3", "opus": "Opus",
    "pcm_s16le": "PCM", "pcm_s24le": "PCM",
}
# 平台关键词 → 标准缩写（顺序无关，长词在前避免 NF 命中 Netflix 之外的词）。
_PLATFORM_ALIASES: Tuple[Tuple[Tuple[str, ...], str], ...] = (
    (("netflix", "nf"), "NF"),
    (("amazon", "amzn", "primevideo", "prime video"), "AMZN"),
    (("hbo", "max", "hmax"), "HBO"),
    (("disney", "dsnp", "disneyplus", "disney+"), "DSNP"),
    (("apple", "atvp", "appletv", "apple tv"), "ATVP"),
    (("hulu",), "HULU"),
    (("peacock", "pcok"), "PEACOCK"),
    (("paramount",), "PARAMOUNT"),
    (("crunchyroll",), "CRUNCHYROLL"),
    (("bbc",), "BBC"),
)
_SOURCE_TYPE_ALIASES: Tuple[Tuple[Tuple[str, ...], str], ...] = (
    (("web-dl", "webdl", "web dl"), "WEB-DL"),
    (("bluray", "blu-ray", "brrip"), "BluRay"),
    (("remux",), "Remux"),
    (("hdtv",), "HDTV"),
    (("webrip", "web-rip"), "WEBRip"),
    (("dvdrip",), "DVDRip"),
)
# 文件名兜底用的视频编码关键词（ffprobe 不可用时使用）。
# 说明：编码兜底改用 _codec_from_name 的正则（兼容 H.264 点分写法），此处不再使用。

# 匹配尺寸/画质/平台/资源类型/发布组时，点分名当作空格分隔的词处理。
_WORD_SEPARATOR_RE = re.compile(r"[._\s\[\]()]+")
_YEAR_RE = re.compile(r"(?:19|20)\d{2}")
_EPISODE_RE = re.compile(r"[Ss](\d{1,2})[._\s-]*[Ee](\d{1,4})|(?:^|[._\s-])[Ee](\d{1,4})(?=[._\s-]|$)")


def _text(value: Any) -> str:
    return str(value or "").strip()


def _words(text: Any) -> List[str]:
    """把文件名/标题/路径拆成小写词列表（含点分、括号等常见分隔符）。"""
    return [part for part in _WORD_SEPARATOR_RE.split(_text(text).lower()) if part]


def _match_alias(words: Sequence[str], aliases: Tuple[Tuple[Tuple[str, ...], str], ...]) -> str:
    """在词列表里找归一化分组；多词别名（WEB-DL / prime video）先匹配再回退单词。

    点分名 ``WEB-DL`` / ``web.dl`` 会被拆成两个词，因此多词别名按相邻词
    组合匹配；``DDP5.1`` 这类带数字的词则用子串兜底。
    """
    joined = " ".join(words)
    for keys, value in aliases:
        for key in keys:
            if " " in key:
                if key in joined:
                    return value
                # 连字符/点分形式拆成的相邻词（web + dl）。
                if key.replace(" ", "-") in joined or key.replace(" ", ".") in joined:
                    return value
            elif key in words or re.search(r"(?<![a-z0-9])" + re.escape(key) + r"(?![a-z0-9])", joined):
                return value
    return ""


def probe_media(path: Any, ffprobe_path: Optional[str] = None) -> Dict[str, Any]:
    """调用 ffprobe 解析媒体技术字段；失败返回空 dict，**不抛异常**。

    ``-v quiet -print_format json -show_format -show_streams`` 的输出中只取
    本模块需要的键，并把视频/音频流的字段提取成扁平标签：

    * ``resolution``：2160p/1080p/720p/480p（按视频流 height）；
    * ``video_codec``：H.265/H.264/AV1；
    * ``audio_codec``：DDP5.1.Atmos / AAC2.0 / TrueHD7.1 等；
    * ``effects``：DV / HDR10 / HLG 列表（SDR 省略）。

    ``ffprobe_path`` 可覆盖默认路径（配置 ``ffprobe_path``）；超时固定 30 秒。
    """
    target = _text(path)
    if not target:
        return {}
    binary = _text(ffprobe_path) or DEFAULT_FFPROBE_PATH
    command = [
        binary, "-v", "quiet", "-print_format", "json",
        "-show_format", "-show_streams", target,
    ]
    try:
        result = subprocess.run(
            command, capture_output=True, text=True, timeout=FFPROBE_TIMEOUT_SECONDS,
        )
    except (OSError, subprocess.SubprocessError) as error:
        logger.debug(f"ffprobe 探测失败（保留原文件名）：{type(error).__name__}: {error}")
        return {}
    if getattr(result, "returncode", 0) != 0:
        logger.debug(f"ffprobe 返回非零状态：{getattr(result, 'returncode', 'unknown')}")
        return {}
    try:
        payload = json.loads(result.stdout or "{}")
    except (ValueError, TypeError) as error:
        logger.debug(f"ffprobe 输出解析失败：{type(error).__name__}: {error}")
        return {}
    if not isinstance(payload, dict):
        return {}

    streams = payload.get("streams")
    videos = [
        item for item in (streams if isinstance(streams, list) else [])
        if isinstance(item, dict) and _text(item.get("codec_type")).lower() == "video"
        and not _text(item.get("codec_tag_string")).lower() in ("mjpeg", "png")
    ]
    audios = [
        item for item in (streams if isinstance(streams, list) else [])
        if isinstance(item, dict) and _text(item.get("codec_type")).lower() == "audio"
    ]

    tags: Dict[str, Any] = {}
    if videos:
        video = videos[0]
        tags["resolution"] = _resolution_from_dimensions(video.get("width"), video.get("height"))
        tags["video_codec"] = _CODEC_VIDEO.get(
            _text(video.get("codec_name")).lower(), ""
        )
        effects = _effects_from_video(video)
        if effects:
            tags["effects"] = effects
    if audios:
        audio = audios[0]
        # 多音轨时取第一条“主音轨”：优先带 Dolby Atmos 的流。
        for item in audios:
            if _is_atmos(item):
                audio = item
                break
        audio_tag = _audio_tag(audio)
        if audio_tag:
            tags["audio_codec"] = audio_tag
    return tags


def _resolution_from_dimensions(width: Any, height: Any) -> str:
    """按画幅宽度识别裁切宽屏，避免 3840×1608 被误标为 1080p。"""
    try:
        w, h = int(width), int(height)
    except (TypeError, ValueError):
        return _resolution_from_height(height)
    if w <= 0 or h <= 0:
        return ""
    # 宽屏常按宽度保留 UHD 档；竖屏与异常尺寸不按长边抬高档位。
    if w >= h:
        for minimum, label in ((7600, "4320p"), (3800, "2160p"),
                               (2500, "1440p"), (1900, "1080p"), (1250, "720p")):
            if w >= minimum:
                return label
    return _resolution_from_height(height)


def _resolution_from_height(height: Any) -> str:
    try:
        value = int(height)
    except (TypeError, ValueError):
        return ""
    if value >= 2100:
        return "2160p"
    if value >= 1000:
        return "1080p"
    if value >= 690:
        return "720p"
    if value >= 400:
        return "480p"
    return ""


def _is_atmos(stream: Dict[str, Any]) -> bool:
    """从 codec_name / profile / channel_layout / tag 判断 Dolby Atmos。"""
    haystack = " ".join(
        _text(stream.get(key)).lower()
        for key in ("codec_name", "profile", "channel_layout", "codec_tag_string")
    )
    tags = stream.get("tags")
    if isinstance(tags, dict):
        haystack += " " + " ".join(_text(v).lower() for v in tags.values())
    return "atmos" in haystack


def _audio_tag(stream: Dict[str, Any]) -> str:
    codec = _AUDIO_CODEC.get(_text(stream.get("codec_name")).lower(), "")
    if not codec:
        return ""
    channels = stream.get("channels")
    try:
        count = int(channels)
    except (TypeError, ValueError):
        count = 0
    # ffprobe 有些版本只给 channel_layout（如 5.1/7.1），从布局里的声道数兜底。
    layout = _text(stream.get("channel_layout")).lower()
    if not count and layout.startswith("5.1"):
        count = 6
    elif not count and layout.startswith("7.1"):
        count = 8
    elif not count and layout.startswith("stereo"):
        count = 2
    elif not count and layout.startswith("mono"):
        count = 1
    label = ""
    if count >= 8:
        label = "7.1"
    elif count >= 6:
        label = "5.1"
    elif count == 2:
        label = "2.0"
    elif count == 1:
        label = "1.0"
    parts = [codec + label if label else codec]
    if _is_atmos(stream):
        parts.append("Atmos")
    return ".".join(parts)


def _effects_from_video(video: Dict[str, Any]) -> List[str]:
    """DV / HDR10 / HLG（SDR 省略）。"""
    effects: List[str] = []
    lower_fields = [
        _text(video.get(key)).lower()
        for key in ("codec_tag_string", "profile", "color_transfer", "color_primaries", "color_space")
    ]
    side_data = video.get("side_data_list")
    if isinstance(side_data, list):
        for item in side_data:
            if isinstance(item, dict):
                lower_fields.extend(_text(value).lower() for value in item.values())
    tags = video.get("tags")
    if isinstance(tags, dict):
        lower_fields.extend(_text(value).lower() for value in tags.values())
    joined = " ".join(lower_fields)
    if any(key in joined for key in ("dovi", "dolby vision", "dolby_vision", "dvhe", "dvh1", "dav1")):
        # DV 通常叠在 HDR10 基础层上（Profile 8），只标 DV 即可，避免 DV.HDR10 冗余。
        return ["DV"]
    if "hlg" in joined or "arib-std-b67" in joined:
        effects.append("HLG")
    elif "smpte2084" in joined or "hdr10" in joined or "bt2020" in joined:
        effects.append("HDR10")
    return list(dict.fromkeys(effects))


def extract_source_tags(name_hint: Any) -> Dict[str, str]:
    """从文件名/目录名/PanSou 标题提取平台/发布组/资源类型/分辨率兜底。

    ``name_hint`` 可以是单个字符串（``4K HDR/07.mkv``）或其列表（原文件名 +
    目录名 + 标题）；按传入顺序拼接后统一解析。ffprobe 读不到这些字段，
    所以这里只做兜底：命中不了就返回空串，交给调用方省略点分段。
    """
    if isinstance(name_hint, (list, tuple, set)):
        hints = [_text(item) for item in name_hint if _text(item)]
    else:
        hints = [_text(name_hint)] if _text(name_hint) else []
    if not hints:
        return {}
    text = " ".join(hints)
    words = _words(text)
    # 发布组按每个提示单独取 basename 解析（拼接串会把多个文件名连在一起）。
    release_group = ""
    for hint in hints:
        release_group = _release_group(hint)
        if release_group:
            break
    tags: Dict[str, str] = {
        "platform": _match_alias(words, _PLATFORM_ALIASES),
        "source_type": _match_alias(words, _SOURCE_TYPE_ALIASES),
        "release_group": release_group,
        "resolution_fallback": _resolution_from_name(text),
        "video_codec_fallback": _codec_from_name(text),
    }
    return {key: value for key, value in tags.items() if value}


def _codec_from_name(text: str) -> str:
    """从文件名兜底识别视频编码（H.264/H.265/AV1），兼容 ``H.264`` 点分写法。"""
    lower = _text(text).lower()
    if re.search(r"(?<![a-z0-9])(?:h\.?\s?265|hevc|x265)(?![a-z0-9])", lower):
        return "H.265"
    if re.search(r"(?<![a-z0-9])(?:h\.?\s?264|avc|x264)(?![a-z0-9])", lower):
        return "H.264"
    if re.search(r"(?<![a-z0-9])av1(?![a-z0-9])", lower):
        return "AV1"
    return ""


def _release_group(text: str) -> str:
    """发布组：取文件名末尾 ``-组名``（场景命名惯例），否则 ``[组名]`` / ``@组名``。

    发布组是**最后一个连字符后的单个 token**（如 ``...H.265-FGTWeb``）。技术
    字段也用连字符（``WEB-DL``、``DDP5.1-Atmos``）但都靠前，所以「最后一个
    连字符后且不含点/空格的 token」即发布组；若该 token 是纯技术词或含点
    （说明只是 ``WEB-DL.DDP5.1...`` 这类技术串）则判为无发布组。
    """
    stem = posixpath.splitext(posixpath.basename(text.replace("\\", "/")))[0]
    if "-" in stem:
        candidate = stem.rsplit("-", 1)[1].strip("._[]()@ ")
        if candidate and "." not in candidate and " " not in candidate:
            technical = re.compile(
                r"^(?:web|dl|rip|bluray|remux|hdtv|hdr10?|dv|dolby|vision|"
                r"h264|h265|hevc|x264|x265|av1|ddp\d?|aac\d?|atmos|truehd|dts|"
                r"2160p|1080p|720p|480p|4k)$", re.I,
            )
            if re.search(r"[A-Za-z]", candidate) and not technical.match(candidate):
                return candidate
    match = re.search(r"[@\[]\s*([A-Za-z0-9][A-Za-z0-9._-]{1,30})\s*\]?\s*$", text)
    if match:
        return match.group(1).strip("._-")
    return ""


def _resolution_from_name(text: str) -> str:
    words = _words(text)
    if "2160p" in words or "4k" in words or "uhd" in words:
        return "2160p"
    if "1080p" in words or "fhd" in words:
        return "1080p"
    if "720p" in words or "hd" in words:
        return "720p"
    if "480p" in words or "sd" in words:
        return "480p"
    return ""


def _clean_part(value: Any) -> str:
    """把任意字段清洗成点分命名的一段（空格转点，非法字符去除）。"""
    text = _text(value)
    text = re.sub(r"[^\w\s.+-]", "", text, flags=re.UNICODE)
    text = re.sub(r"\s+", ".", text)
    return text.strip(".")


def _title_from_media(media: Dict[str, Any], language: str) -> str:
    """按 ``name_language`` 选剧名：en / original / title。"""
    title = _clean_part(media.get("title"))
    if language == "en":
        for key in ("en_title", "original_title", "title_en", "original_name"):
            candidate = _clean_part(media.get(key))
            if candidate:
                return candidate
        return title
    if language == "original":
        return _clean_part(media.get("original_title") or media.get("original_name")) or title
    return title


def _season_episode(media: Dict[str, Any], extra_hint: str = "") -> Tuple[str, str]:
    """从 media 取季/集；缺失时从 source_name + 落盘文件名兜底解析。

    ``extra_hint`` 传入落盘文件名（``opts.name`` + 扩展名，通常带 SxxExx）：
    纯数字原始名（``07.mkv``）在 source_name 里没有集号，但落盘名已被
    build_task_name 补上 SxxExx，故需一并解析。
    """
    season = media.get("season")
    try:
        season_num = int(str(season).strip()) if season not in (None, "") else 0
    except (TypeError, ValueError):
        season_num = 0
    episode = media.get("episode")
    try:
        episode_num = int(str(episode).strip()) if episode not in (None, "") else 0
    except (TypeError, ValueError):
        episode_num = 0
    if not (season_num > 0 and episode_num > 0):
        hint = " ".join(part for part in (_text(media.get("source_name")), _text(extra_hint)) if part)
        match = _EPISODE_RE.search(hint)
        if match:
            if match.group(1) is not None:
                season_num = season_num or int(match.group(1))
                episode_num = episode_num or int(match.group(2))
            else:
                episode_num = episode_num or int(match.group(3))
                season_num = season_num or 1
    season_tag = f"S{season_num:02d}" if season_num > 0 else ""
    episode_tag = f"E{episode_num:02d}" if episode_num > 0 else ""
    return season_tag, episode_tag


def build_standard_name(
    path: Any,
    media: Optional[Dict[str, Any]] = None,
    source_name: Any = None,
    *,
    ffprobe_path: Optional[str] = None,
    name_language: str = "en",
) -> str:
    """生成标准点分文件名（只返回文件名，不含目录、不含单集标题）。

    技术字段取 :func:`probe_media` 的真实码流信息（失败时按 ``source_name``
    兜底），身份字段取 ``media``（title/year/季集/en_title）。任一字段缺失
    就省略整个点分段，绝不留空点。生成失败（连剧名都没有）返回空串。
    """
    media = media if isinstance(media, dict) else {}
    target = _text(path)
    hints: List[str] = []
    if source_name is not None:
        if isinstance(source_name, (list, tuple, set)):
            hints.extend(_text(item) for item in source_name)
        else:
            hints.append(_text(source_name))
    if target:
        hints.append(posixpath.basename(target.replace("\\", "/")))
    hints = [item for item in hints if item]

    probed = probe_media(target, ffprobe_path=ffprobe_path) if target else {}
    source_tags = extract_source_tags(hints)

    parts: List[str] = []
    title = _title_from_media(media, name_language)
    if not title:
        # 没有剧名就无法生成有意义的文件名：返回空串，调用方保留原名。
        return ""
    parts.append(title)
    year = _clean_part(media.get("year"))
    if not year:
        year_match = _YEAR_RE.search(" ".join(hints))
        year = year_match.group(0) if year_match else ""
    if year:
        parts.append(year)
    season_tag, episode_tag = _season_episode(media, " ".join(hints))
    if season_tag and episode_tag:
        parts.append(season_tag + episode_tag)

    resolution = _text(probed.get("resolution")) or source_tags.get("resolution_fallback", "")
    if resolution:
        parts.append(resolution)
    platform = source_tags.get("platform", "")
    if platform:
        parts.append(platform)
    source_type = source_tags.get("source_type", "")
    if source_type:
        parts.append(source_type)
    audio = _text(probed.get("audio_codec"))
    if audio:
        parts.append(audio)
    effects = probed.get("effects")
    if isinstance(effects, (list, tuple)):
        parts.extend(_clean_part(item) for item in effects if _clean_part(item))
    video_codec = _text(probed.get("video_codec")) or source_tags.get("video_codec_fallback", "")
    if video_codec:
        parts.append(video_codec)

    extension = posixpath.splitext(target)[1].lower() or ".mkv"
    group = source_tags.get("release_group", "")
    stem = ".".join(part for part in parts if part)
    if not stem:
        return ""
    if group:
        stem += "-" + group
    return stem + extension


def rename_for_organize(
    path: Any,
    media: Optional[Dict[str, Any]] = None,
    source_name: Any = None,
    *,
    ffprobe_path: Optional[str] = None,
    name_language: str = "en",
) -> str:
    """把 ``path`` 在同目录重命名为标准点分名，返回**最终** file_name。

    * 目标名与当前名相同 → 不动作，直接返回原名；
    * 目标名已存在（其它文件）→ 追加 ``.1`` / ``.2`` …，绝不覆盖；
    * 生成/探测/重命名任何异常 → 返回原文件名，由调用方继续整理。

    ``path`` 是 MP 容器内路径（如 ``/downloads/xxx.mkv``），本函数在文件系统
    上直接 ``os.replace``（同目录、原子操作），让 MP 立即看到新文件名。
    """
    current_path = _text(path)
    current_name = posixpath.basename(current_path.replace("\\", "/"))
    try:
        final_name = build_standard_name(
            current_path, media, source_name,
            ffprobe_path=ffprobe_path, name_language=name_language,
        )
    except Exception as error:  # noqa: BLE001 - 标准化失败保留原名继续整理
        logger.warning(f"标准文件名生成失败，保留原名：{type(error).__name__}: {error}")
        return current_name
    if not final_name or final_name == current_name:
        return current_name

    directory = posixpath.dirname(current_path) or "."
    final_path = posixpath.join(directory, final_name)
    stem, extension = posixpath.splitext(final_name)
    suffix = 0
    while os.path.exists(final_path) and posixpath.normpath(final_path) != posixpath.normpath(current_path):
        suffix += 1
        candidate = f"{stem}.{suffix}{extension}"
        final_path = posixpath.join(directory, candidate)
        final_name = candidate
        if suffix > 999:  # 极端情况：放弃重命名，保留原名
            return current_name
    try:
        os.replace(current_path, final_path)
    except OSError as error:  # noqa: BLE001 - 同名/权限问题都保留原名
        logger.warning(
            f"标准文件名重命名失败，保留原名 {current_name}：{type(error).__name__}: {error}"
        )
        return current_name
    return final_name
