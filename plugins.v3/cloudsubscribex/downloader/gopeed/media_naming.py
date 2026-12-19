"""本地视频主流探测、模板校正与下载文件名处理。"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
from pathlib import Path


def _sanitize_name(name: str, *, download_task: bool = True) -> str:
    """落盘文件名消歧：去路径分隔符与首尾空白，空则返回空串。"""
    value = str(name or "").strip().replace("/", "_").replace("\\", "_")
    # Gopeed 2.0 limits names to 100 UTF-8 bytes. Leave room for path claims.
    claimed = re.search(r" [(]csx-[a-f0-9]{12}(?:-[0-9]+)?[)](?=[.][^.]+$)", value)
    if not download_task:
        # Local rename happens after Gopeed completes: retain quality/codec tags.
        return value if len(value.encode("utf-8")) <= 255 else ""
    if len(value.encode("utf-8")) > 60 and not (claimed and len(value.encode("utf-8")) <= 100):
        suffix = Path(value).suffix
        if len(suffix.encode("utf-8")) > 12:
            suffix = ""
        digest = hashlib.sha256(value.encode("utf-8")).hexdigest()[:12]
        budget = 60 - len(suffix.encode("utf-8")) - 13
        stem = value[:-len(suffix)] if suffix else value
        value = stem.encode("utf-8")[:budget].decode("utf-8", errors="ignore") + "-" + digest + suffix
    return value


_VIDEO_SUFFIXES = frozenset({".mp4", ".mkv", ".m4v", ".mov", ".avi", ".ts", ".m2ts", ".webm"})


_CLAIM = re.compile(r" \(csx-[a-f0-9]{12}(?:-\d+)?\)$")
_SOURCE_TAG = re.compile(r"(?<![a-z0-9])(?:WEB[. -]?DL|WEBRip|Blu[. -]?Ray|BDRip|HDTV|DVDRip|REMUX)(?![a-z0-9])", re.I)
_SIZE_TAG = re.compile(r"(?<![a-z0-9])(?:\d{3,4}[pi]|[248]k|uhd|\d{3,4}x\d{3,4})(?![a-z0-9])", re.I)
_VIDEO_TAG = re.compile(r"(?<![a-z0-9])(?:[hx][. -]?26[45]|hevc|avc|av1|vp9|xvid|divx|mpeg[. -]?[24])(?![a-z0-9])", re.I)
_AUDIO_TAG = re.compile(
    r"(?<![a-z0-9])(?:aac|e?ac-?3|ddp|dd\+?|dts(?:-hd(?:[. -]?ma)?)?|truehd|flac|opus|mp3|atmos|pcm|vorbis)"
    r"(?:[. -]?[12578]\.[01](?:ch)?)?(?:[. -]atmos)?(?![a-z0-9])", re.I,
)


def _split_release(stem: str) -> tuple[str, str]:
    """只识别格式标签之后的发布组，不把 WEB-DL、下载摘要或标题当作发布组。"""
    match = re.search(r"-([a-zA-Z0-9_]{2,32})$", stem)
    patterns = (_VIDEO_TAG, _AUDIO_TAG, _SIZE_TAG, _SOURCE_TAG)
    if (match and not re.fullmatch(r"[a-f0-9]{12}", match[1])
            and not any(pattern.fullmatch(match[1]) for pattern in patterns)):
        for pattern in patterns:
            if any(tag.end() == match.start() for tag in pattern.finditer(stem)):
                return stem[:match.start()], match[0]
    return stem, ""


def _probe_tags(source: Path) -> tuple[str | None, str | None, str | None]:
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-protocol_whitelist", "file",
         "-format_whitelist", "mov,matroska,mpegts,avi", "-show_entries",
         "stream=codec_type,codec_name,width,height,field_order,channels:stream_disposition=attached_pic,default",
         "-of", "json", str(source.absolute())],
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        timeout=6, check=True,
    )
    streams = json.loads(probe.stdout)["streams"]

    def primary(kind):
        return max((s for s in streams if s.get("codec_type") == kind
                    and not s.get("disposition", {}).get("attached_pic")),
                   key=lambda s: s.get("disposition", {}).get("default", 0), default={})

    video, audio = primary("video"), primary("audio")
    if not video:
        return None, None, None
    height, width = video.get("height"), video.get("width")
    order = video.get("field_order")
    resolution = None
    if isinstance(height, int) and height > 0:
        # 按宽度归档到标准档位（Howard 2026-12-18 定）：宽银幕裁黑边后
        # 实际高度千奇百怪（1920x800/960），分享命名惯例按宽度叫
        # 720p/1080p/2160p。绝不用 3840x2160 宽x高写法，MP 会把
        # NxN 当季集号（真机超级倒霉日无法识别）。
        tier = None
        if isinstance(width, int) and width > 0:
            for min_width, label in (
                (3200, 2160), (1600, 1080), (1100, 720), (800, 576),
            ):
                if width >= min_width:
                    tier = label
                    break
            else:
                tier = 480
        base = tier if tier is not None else height
        resolution = f"{base}i" if order in ("tt", "bb", "tb", "bt") else f"{base}p"
    # 音频统一写 MP 改名模板认得的写法（Howard 2026-12-18 定写全）：
    # EAC3 会被 MP 整理改名丢掉，DDP5.1 能保留；AC3 同理写 DD5.1。
    channels = audio.get("channels")
    layout = {8: "7.1", 6: "5.1", 2: "2.0", 1: "1.0"}.get(channels)
    codec_name = audio.get("codec_name")
    if codec_name == "eac3":
        sound = f"DDP{layout}" if layout else "DDP"
    elif codec_name == "ac3":
        sound = f"DD{layout}" if layout else "DD"
    else:
        sound = {"aac": "AAC", "flac": "FLAC", "dts": "DTS",
                 "truehd": "TrueHD", "opus": "Opus", "mp3": "MP3",
                 "vorbis": "Vorbis"}.get(codec_name)
    codec = {"h264": "H.264", "hevc": "H.265", "av1": "AV1", "vp9": "VP9",
             "mpeg2video": "MPEG2", "mpeg4": "MPEG4"}.get(video.get("codec_name"))
    return resolution, sound, codec


def _stream_name(landed: str, planned: str, original: str = "") -> str:
    """每个新落盘视频均核验主流。无法确认的字段保留原值，失败不影响整理。"""
    source = Path(landed)
    name = Path(planned or source.name)
    if source.suffix.lower() not in _VIDEO_SUFFIXES or name.suffix.lower() != source.suffix.lower():
        return planned
    try:
        resolution, sound, codec = _probe_tags(source)
        if not any((resolution, sound, codec)):
            return planned

        claim = _CLAIM.search(source.stem) or _CLAIM.search(name.stem)
        stem, group = _split_release(_CLAIM.sub("", name.stem))
        # Gopeed 下载任务名可能已被压缩成摘要。只从原始分享名取可识别的来源及发布组。
        raw_name = Path(original or source.name)
        if raw_name.suffix.lower() == source.suffix.lower():
            raw, release = _split_release(_CLAIM.sub("", raw_name.stem))
            if not planned and _sanitize_name(raw_name.name) == _CLAIM.sub("", source.stem) + source.suffix:
                # 可确认是同一任务时，使用未截短的原名，避免摘要丢失集号或来源。
                stem = raw
            group = group or release
            origin = _SOURCE_TAG.search(raw)
            if origin and not _SOURCE_TAG.search(stem):
                stem += "." + origin[0]

        for pattern, tag in ((_SIZE_TAG, resolution), (_AUDIO_TAG, sound), (_VIDEO_TAG, codec)):
            if not tag:
                continue
            # 原位校正，避免把标题、来源、季集或发布组一并重写。
            stem, count = pattern.subn(tag, stem)
            if not count:
                stem += "." + tag
        if not _SOURCE_TAG.search(stem):
            # 来源写全（Howard 2026-12-18 定）：原名没带来源时默认
            # WEB-DL（网盘分享绝大多数是流媒体源），插在分辨率之后。
            size_match = _SIZE_TAG.search(stem)
            if size_match:
                stem = stem[:size_match.end()] + ".WEB-DL" + stem[size_match.end():]
            else:
                stem += ".WEB-DL"
        tail = group + (claim[0] if claim else "") + name.suffix
        result = stem + tail
        if len(result.encode()) > 255:
            # 优先缩短标题，保留季集、格式、发布组和消歧身份。
            cut = re.search(r"(?i)S\d{1,3}E\d{1,4}", stem) or _SIZE_TAG.search(stem)
            if not cut:
                return planned
            digest = hashlib.sha256(result.encode()).hexdigest()[:12]
            tail = "-" + digest + "." + stem[cut.start():] + tail
            budget = 255 - len(tail.encode())
            if budget < 1:
                return planned
            result = stem[:cut.start()].encode()[:budget].decode(errors="ignore") + tail
        return _sanitize_name(result, download_task=False) or planned
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError, AttributeError):
        return planned
