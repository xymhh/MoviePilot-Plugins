"""MP native manual HTTP organizer and media identity helpers.

The download watcher submits original source paths. MP owns naming, directory and
overwrite rules; only a completed per-file receipt confirms success.
"""

from __future__ import annotations

import json
import logging
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

try:
    from app.sdk.logging import logger
except ImportError:
    try:
        from app.log import logger
    except ImportError:
        logger = logging.getLogger(__name__)

__all__ = [
    "GOPEED_DOWNLOAD_ROOT",
    "MP_DOWNLOAD_ROOT",
    "ASSISTX_TMDB_ID",
    "ASSISTX_SEASON",
    "ASSISTX_EPISODE",
    "ASSISTX_MEDIA_TYPE",
    "ASSISTX_TITLE",
    "ASSISTX_YEAR",
    "ASSISTX_EN_TITLE",
    "ASSISTX_SOURCE_NAME",
    "ASSISTX_LABEL_KEYS",
    "VIDEO_EXTENSIONS",
    "gopeed_path_to_mp",
    "build_media_labels",
    "media_from_labels",
    "is_assistx_task",
    "clean_media_title",
    "fetch_mediainfo",
    "trigger_mp_organize",
    "submit_mp_organize",
    "reconcile_mp_organize",
    "capture_mp_history_baseline",
    "manual_transfer_payload",
    "normalize_manual_receipt",
]

#: Gopeed 容器内下载根目录（与 MP 的 /downloads 是同一个宿主机目录）。
GOPEED_DOWNLOAD_ROOT = "/app/Downloads"
#: MoviePilot 容器内下载根目录。
MP_DOWNLOAD_ROOT = "/downloads"

#: 建任务时写入 Gopeed ``req.labels`` 的媒体身份键。
ASSISTX_TMDB_ID = "assistx_tmdb_id"
ASSISTX_SEASON = "assistx_season"
ASSISTX_EPISODE = "assistx_episode"
ASSISTX_MEDIA_TYPE = "assistx_media_type"
ASSISTX_TITLE = "assistx_title"
#: v2.3.0：下载后生成标准文件名所需的补充身份（年份/英文名/原始资源提示）。
ASSISTX_YEAR = "assistx_year"
ASSISTX_EN_TITLE = "assistx_en_title"
ASSISTX_SOURCE_NAME = "assistx_source_name"
ASSISTX_LABEL_KEYS = (
    ASSISTX_TMDB_ID, ASSISTX_SEASON, ASSISTX_EPISODE, ASSISTX_MEDIA_TYPE, ASSISTX_TITLE,
    ASSISTX_YEAR, ASSISTX_EN_TITLE, ASSISTX_SOURCE_NAME,
)

#: 视为视频的扩展名（字幕等 companion 文件不触发整理）。
VIDEO_EXTENSIONS = frozenset({
    ".mkv", ".mp4", ".avi", ".iso", ".ts", ".m2ts", ".mov",
    ".wmv", ".flv", ".webm", ".rmvb", ".rm", ".m4v", ".mpg", ".mpeg",
})


def gopeed_path_to_mp(path: Any) -> str:
    """Gopeed 容器路径 → MP 容器路径（同一宿主机目录，仅替换前缀）。

    * ``/app/Downloads/xxx`` → ``/downloads/xxx``
    * ``/downloads/xxx`` → 原样返回（已经是 MP 路径）
    * 其它路径原样返回，记 debug（不猜测映射）
    """
    text = str(path or "").strip()
    if not text:
        return ""
    if text == GOPEED_DOWNLOAD_ROOT:
        return MP_DOWNLOAD_ROOT
    if text.startswith(GOPEED_DOWNLOAD_ROOT + "/"):
        return MP_DOWNLOAD_ROOT + text[len(GOPEED_DOWNLOAD_ROOT):]
    if text == MP_DOWNLOAD_ROOT or text.startswith(MP_DOWNLOAD_ROOT + "/"):
        return text
    logger.debug(f"下载路径不在 Gopeed/MP 下载根下，原样使用：{text}")
    return text


def _clean(value: Any) -> str:
    return str(value or "").strip()


def build_media_labels(media: Optional[Dict[str, Any]] = None) -> Dict[str, str]:
    """把媒体身份字典转成可写入 Gopeed ``req.labels`` 的字符串标签。

    只写非空字段；``tmdb_id`` 为 0/空视为缺失（不写）。
    """
    if not isinstance(media, dict):
        return {}
    labels: Dict[str, str] = {}
    tmdb = _clean(media.get("tmdb_id"))
    if tmdb and tmdb != "0":
        labels[ASSISTX_TMDB_ID] = tmdb
    season = media.get("season")
    if season is not None and _clean(season) != "":
        labels[ASSISTX_SEASON] = _clean(season)
    episode = media.get("episode")
    if episode is not None and _clean(episode) != "":
        labels[ASSISTX_EPISODE] = _clean(episode)
    media_type = _clean(media.get("media_type"))
    if media_type:
        labels[ASSISTX_MEDIA_TYPE] = media_type
    title = _clean(media.get("title"))
    if title:
        labels[ASSISTX_TITLE] = title
    # v2.3.0：年份/英文名/原始资源提示，供下载后生成标准点分文件名。
    year = _clean(media.get("year"))
    if year:
        labels[ASSISTX_YEAR] = year
    en_title = _clean(media.get("en_title"))
    if en_title:
        labels[ASSISTX_EN_TITLE] = en_title
    source_name = _clean(media.get("source_name"))
    if source_name:
        labels[ASSISTX_SOURCE_NAME] = source_name
    return labels


def media_from_labels(labels: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """从 Gopeed 任务 ``meta.req.labels`` 读回媒体身份（:func:`build_media_labels` 的逆）。"""
    if not isinstance(labels, dict):
        return {}
    media: Dict[str, Any] = {}
    tmdb = labels.get(ASSISTX_TMDB_ID)
    if tmdb not in (None, "", 0, "0"):
        media["tmdb_id"] = str(tmdb).strip()
    season = labels.get(ASSISTX_SEASON)
    if season not in (None, ""):
        try:
            media["season"] = int(str(season).strip())
        except (TypeError, ValueError):
            media["season"] = str(season).strip()
    episode = labels.get(ASSISTX_EPISODE)
    if episode not in (None, ""):
        try:
            media["episode"] = int(str(episode).strip())
        except (TypeError, ValueError):
            media["episode"] = str(episode).strip()
    media_type = _clean(labels.get(ASSISTX_MEDIA_TYPE))
    if media_type:
        media["media_type"] = media_type
    title = _clean(labels.get(ASSISTX_TITLE))
    if title:
        media["title"] = title
    # v2.3.0：读回年份/英文名/原始资源提示。
    year = _clean(labels.get(ASSISTX_YEAR))
    if year:
        media["year"] = year
    en_title = _clean(labels.get(ASSISTX_EN_TITLE))
    if en_title:
        media["en_title"] = en_title
    source_name = _clean(labels.get(ASSISTX_SOURCE_NAME))
    if source_name:
        media["source_name"] = source_name
    return media


def is_assistx_task(labels: Optional[Dict[str, Any]] = None) -> bool:
    """任务是否由本插件创建（带任意 ``assistx_`` 标签）。

    轮询器据此只整理本插件建的任务，绝不碰 Gopeed 里其它来源的下载。
    """
    if not isinstance(labels, dict):
        return False
    return any(str(key).startswith("assistx_") for key in labels)


def _is_video(file_name: Any) -> bool:
    return Path(str(file_name or "")).suffix.lower() in VIDEO_EXTENSIONS


def _resolve_media_type(media_type: Any) -> Any:
    """把字符串/枚举形态的媒体类型转成宿主 ``MediaType``（拿不到返回 None）。"""
    raw = media_type
    text = _clean(getattr(raw, "value", raw)).lower()
    if not text:
        return None
    try:
        from app.schemas.types import MediaType
    except Exception:  # noqa: BLE001 - 宿主未提供时按无类型交给 MP 自行识别
        return None
    if text in ("tv", "电视剧", "剧集", "电视剧集", "series"):
        return MediaType.TV
    if text in ("movie", "电影", "films"):
        return MediaType.MOVIE
    return None


# --- v2.1.2: 用 MP HTTP API 取媒体信息（插件线程不能用宿主 Chain） ---------

#: MP API 兜底基址（插件与 MP 同容器）
DEFAULT_MP_API_BASE = "http://127.0.0.1:3000"

#: MP 搜索结果标题噪声：emoji、画质/编解码标签、发布组、集号。
_EMOJI_RE = re.compile(
    "["
    "\U0001F000-\U0001FAFF"  # emoji 扩展
    "\U00002600-\U000027BF"  # 杂符号/表情
    "\U0001F1E6-\U0001F1FF"  # 区域指示符
    "\U0000FE0F"             # emoji 变体选择符
    "\U00002190-\U000021FF"  # 箭头等符号
    "]"
)
_SEASON_EPISODE_RE = re.compile(r"\bS\d{1,2}\s*E\d{1,4}\b", re.I)
_QUALITY_TAG_RE = re.compile(
    r"\b(?:2160p|1080p|720p|4K|8K|WEB-?DL|BluRay|HDR10?|Dolby\s*Vision|"
    r"DDP(?:\s*\d(?:\.\d)?)*|AAC|HEVC|x265|H\.?264|REMUX)\b",
    re.I,
)
_RELEASE_GROUP_RE = re.compile(
    r"@\s*[A-Za-z0-9_.-]+|\[[A-Za-z0-9_.-]+\]", re.I
)


def _type_name(mtype: Any) -> str:
    """``MediaType``/字符串 → MP API 的 ``type_name`` 查询参数值。"""
    # FakeMediaType 等测试桩的枚举值是 "MediaType.MOVIE"，真实 MP 是 "movie"；
    # 两种形态都要覆盖。
    text = _clean(getattr(mtype, "value", mtype)).lower()
    if "movie" in text or "电影" in text:
        return "电影"
    return "电视剧"


def _clean_media_title(title: Any) -> str:
    """清洗 MP 搜索结果标题噪声（emoji、SxxExx、画质标签、发布组）。

    例：``📺 云初令 (2026) S01E05 ✨4K WEB-DL DDP 5 1`` → ``云初令 (2026)``。
    """
    text = _EMOJI_RE.sub(" ", _clean(title))
    text = _SEASON_EPISODE_RE.sub(" ", text)
    text = _QUALITY_TAG_RE.sub(" ", text)
    text = _RELEASE_GROUP_RE.sub(" ", text)
    text = re.sub(r"\s+", " ", text).strip(" -–—_")
    return text


def _split_title_year(title_year: Any) -> Tuple[str, str]:
    """从 ``云初令 (2026)`` 拆出 ``('云初令', '2026')``。"""
    text = _clean_media_title(title_year)
    match = re.search(r"^(.*?)\s*\((\d{4})\)\s*$", text)
    if match:
        return match.group(1).strip(), match.group(2)
    return text, ""


def _mp_api_base() -> str:
    """插件配置 mp_base_url 优先，失败兜底容器内 127.0.0.1:3000。"""
    base = ""
    try:
        from app.core.config import settings

        configured = getattr(settings, "MP_BASE_URL", None) or getattr(settings, "mp_base_url", None)
        base = _clean(configured)
    except Exception:  # noqa: BLE001 - 宿主配置不可用时用兜底基址
        pass
    return (base or DEFAULT_MP_API_BASE).rstrip("/")


def _api_token() -> str:
    """从宿主 settings 取 MP API token（只用于请求头，绝不写日志）。"""
    try:
        from app.core.config import settings

        token = _clean(getattr(settings, "API_TOKEN", None))
        if token:
            return token
    except Exception:  # host compatibility alias may be absent
        pass
    try:
        from app.runtime.settings import get_runtime_setting

        return _clean(get_runtime_setting("API_TOKEN"))
    except Exception:
        return ""


def _fetch_media_detail(tmdb_id: int, type_name: str) -> Optional[Dict[str, Any]]:
    """GET MP ``/api/v1/media/{id}`` 取媒体详情；失败返回 None（不抛异常）。"""
    token = _api_token()
    if not token:
        logger.debug("MP 整理：宿主未提供 API_TOKEN，跳过 MediaInfo 取数")
        return None
    query = urllib.parse.urlencode({
        "media_source": "themoviedb", "type_name": type_name,
    })
    url = f"{_mp_api_base()}/api/v1/media/{tmdb_id}?{query}"
    try:
        req = urllib.request.Request(url, headers={"X-API-KEY": token})
        with urllib.request.urlopen(req, timeout=10) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, OSError, ValueError, TypeError) as error:
        # 只记录 media_id 与异常类型，不打印 URL/token。
        logger.warning(
            f"MP 整理：按 media_id={tmdb_id} 取媒体信息失败（{type(error).__name__}），"
            "退回文件名识别（可能识别不出）"
        )
        return None
    except Exception as error:  # noqa: BLE001 - 任何异常都不能中断整理流程
        logger.warning(
            f"MP 整理：按 media_id={tmdb_id} 取媒体信息异常（{type(error).__name__}），"
            "退回文件名识别（可能识别不出）"
        )
        return None
    if not isinstance(payload, dict):
        return None
    data = payload.get("data")
    return data if isinstance(data, dict) else None


#: origin_country → MP 分类 回退推断表（API 未返回 category 时使用）。
_COUNTRY_CATEGORY_MAP = {
    "CN": "国产剧", "TW": "国产剧", "HK": "国产剧",
    "JP": "日韩剧", "KR": "日韩剧",
    "US": "欧美剧", "GB": "欧美剧",
}


def _normalize_country_list(origin_country: Any) -> list:
    """把 API 的 ``origin_country``（list/str/None）归一成大写国家码列表。"""
    if origin_country is None:
        return []
    if isinstance(origin_country, str):
        raw = re.split(r"[,/|]", origin_country)
    elif isinstance(origin_country, (list, tuple, set)):
        raw = list(origin_country)
    else:
        raw = [origin_country]
    codes: list = []
    for item in raw:
        code = _clean(item).upper()
        if code:
            codes.append(code)
    return codes


def _infer_category_from_country(origin_country: Any) -> str:
    """按 ``origin_country`` 推断 MP 分类。

    CN/TW/HK→国产剧、JP/KR→日韩剧、US/GB→欧美剧；推不出返回空串。
    """
    for code in _normalize_country_list(origin_country):
        category = _COUNTRY_CATEGORY_MAP.get(code)
        if category:
            return category
    return ""


def _build_mediainfo(data: Dict[str, Any], mtype: Any, season: Any = None) -> Any:
    """用 MP API 返回的详情构造 ``MediaInfo``（v2.2.2：带 category + 身份，容错补字段）。

    MP 分类校验要求 MediaInfo 带 ``category``（否则「按媒体类别整理」被拒，
    errmsg=「TMDB 信息未匹配到媒体分类，无法按媒体类别整理」）。因此：

    1. ``category`` 优先取 API 返回的 ``data['category']``；缺失时按
       ``origin_country`` 回退推断（CN/TW/HK→国产剧、JP/KR→日韩剧、
       US/GB→欧美剧）；仍推不出则返回 ``None``（让 MP 按文件名识别）。
    2. 先用基础字段（type/title/year/tmdb_id/season/category）构造；构造失败
       直接返回 ``None``（category 必须在）。
    3. 可选字段（origin_country/seasons/episode_run_time/first_air_date）逐个
       尝试补充，**单字段**构造失败只跳过该字段，绝不影响已带 category 的
       MediaInfo。字段类型/名称可能与 API 返回不同（season 是 dict/list、
       seasons 是 list 等），因此必须容错。
    4. v2.2.2：基础字段同时带 ``media_source='themoviedb'`` 与
       ``media_id=str(tmdb_id)``，让 MP ``resolve_media_identity`` 能从
       MediaInfo 解析出身份（否则整理历史 media_source/media_id 为 null，
       分类/目标目录判定失败）。
    5. v2.3.2：基础字段同时带 ``poster_path``/``backdrop_path``（API 返回非空
       才传），MP 整理历史 image 取自 ``mediainfo.get_message_image()``
       （backdrop 优先，回退 poster），不传时海报为空。
    """
    try:
        from app.core.context import MediaInfo
    except Exception as error:  # noqa: BLE001 - 宿主未提供时退回文件名识别
        logger.debug(f"MP 整理：MediaInfo 不可用：{type(error).__name__}: {error}")
        return None
    title = _clean(data.get("title"))
    year = _clean(data.get("year"))
    if not title:
        title, fallback_year = _split_title_year(data.get("title_year"))
        year = year or fallback_year
    tmdb_id = data.get("tmdb_id")
    try:
        tmdb_id = int(str(tmdb_id).strip()) if tmdb_id not in (None, "") else 0
    except (TypeError, ValueError):
        tmdb_id = 0
    if not title or tmdb_id <= 0:
        logger.warning("MP 整理：媒体详情缺标题或 tmdb_id，退回文件名识别（可能识别不出）")
        return None

    # category 是 MP 分类校验的关键：优先 API 值，缺失则按 origin_country 推断。
    origin_country = data.get("origin_country")
    category = _clean(data.get("category")) or _infer_category_from_country(origin_country)
    if not category:
        logger.warning(
            "MP 整理：媒体详情缺 category 且无法从 origin_country 推断，"
            "退回文件名识别（可能识别不出分类）"
        )
        return None

    # 基础字段（含 category）——构造失败则整个返回 None（category 必须在）。
    # v2.2.2：必须同时带 media_source/media_id，否则 MP resolve_media_identity
    # 从 MediaInfo 上解析不到身份（真机整理历史 media_source/media_id=null），
    # 分类/目标目录判定失败。media_source 用字符串 'themoviedb'（MP 会转成
    # MediaSource.TMDB），media_id 用 tmdb_id 的字符串形式。
    # v2.3.2：补海报字段——整理历史 image 取自 mediainfo.get_message_image()
    # （backdrop 优先、回退 poster），MP API 直接返回图 URL，有值就带进基础
    # kwargs；缺值时保持缺省（get_message_image 回空，MP 自行兜底）。
    base_kwargs: Dict[str, Any] = {
        "type": mtype, "title": title, "year": year,
        "tmdb_id": tmdb_id, "category": category,
        "media_source": "themoviedb", "media_id": str(tmdb_id),
    }
    if _clean(data.get("poster_path")):
        base_kwargs["poster_path"] = _clean(data.get("poster_path"))
    if _clean(data.get("backdrop_path")):
        base_kwargs["backdrop_path"] = _clean(data.get("backdrop_path"))
    if season is not None and _clean(season) != "":
        try:
            base_kwargs["season"] = int(str(season).strip())
        except (TypeError, ValueError):
            pass
    try:
        mediainfo = MediaInfo(**base_kwargs)
    except Exception as error:  # noqa: BLE001 - 构造失败退回文件名识别
        logger.warning(
            f"MP 整理：构造 MediaInfo 失败（{type(error).__name__}），退回文件名识别"
        )
        return None

    # 可选字段逐个尝试补充：任一字段类型/字段名与 API 不符时只跳过该字段。
    optional: Dict[str, Any] = {}
    country_codes = _normalize_country_list(origin_country)
    if country_codes:
        optional["origin_country"] = country_codes
    seasons = data.get("seasons")
    if isinstance(seasons, list) and seasons:
        optional["seasons"] = seasons
    if data.get("episode_run_time") is not None:
        optional["episode_run_time"] = data.get("episode_run_time")
    if _clean(data.get("first_air_date")):
        optional["first_air_date"] = _clean(data.get("first_air_date"))
    for key, value in optional.items():
        trial = {**base_kwargs, key: value}
        try:
            candidate = MediaInfo(**trial)
        except Exception as error:  # noqa: BLE001 - 单字段失败只跳过该字段
            logger.debug(
                f"MP 整理：MediaInfo 可选字段 {key} 构造失败，跳过："
                f"{type(error).__name__}: {error}"
            )
            continue
        base_kwargs = trial
        mediainfo = candidate
    return mediainfo


def _fetch_mediainfo(media: Dict[str, Any]) -> Any:
    """按 ``media['tmdb_id']`` 经 MP HTTP API 取详情，构造 MediaInfo（v2.1.2）。

    v2.1.1 用宿主 ``TmdbChain().get_info`` —— 该方法不存在，且插件线程里
    宿主 Chain 因“运行上下文尚未配置”不可用。现在改用标准库 ``urllib``
    调 MP 自己的 ``GET /api/v1/media/{id}``（X-API-KEY 鉴权），用返回的
    title/year/tmdb_id **以及 category**（缺失时按 origin_country 推断）
    构造 MediaInfo 交给 ``do_transfer(mediainfo=mi)``。

    v2.2.1：API 详情里的 ``category`` 是 MP 分类校验的关键，必须带进
    MediaInfo（否则整理报「未匹配到媒体分类」）。

    v2.2.2：同时带 ``media_source='themoviedb'`` 与 ``media_id=str(tmdb_id)``，
    否则 MP ``resolve_media_identity`` 从 MediaInfo 解析不到身份（整理历史
    media_source/media_id=null），分类/目标目录判定失败。无 tmdb_id / API
    失败 / 无 category 且推不出 / 构造失败均返回 None，调用方退回按文件名识别。

    v2.3.2：API 详情的 ``poster_path``/``backdrop_path`` 非空时透传给
    MediaInfo，供 MP 整理历史 ``get_message_image()`` 生成海报（backdrop 优先）。
    """
    tmdb_raw = media.get("tmdb_id")
    if tmdb_raw in (None, "", 0, "0"):
        return None
    try:
        tmdb_id = int(str(tmdb_raw).strip())
    except (TypeError, ValueError):
        return None
    if tmdb_id <= 0:
        return None
    mtype = _resolve_media_type(media.get("media_type"))
    if mtype is None:
        # 拿不到宿主 MediaType 时构造会失败，直接退回文件名识别。
        return None
    data = _fetch_media_detail(tmdb_id, _type_name(mtype))
    if data is None:
        return None
    mi = _build_mediainfo(data, mtype, season=media.get("season"))
    if mi is None and not _clean(data.get("title")):
        # API 没给标准标题时，用清洗后的 labels 标题兜底再试一次。
        raw_title = _clean_media_title(media.get("title"))
        if raw_title:
            mi = _build_mediainfo(
                {**data, "title": raw_title}, mtype, season=media.get("season")
            )
    return mi


# 公开别名（供测试与其它模块复用）
clean_media_title = _clean_media_title
fetch_mediainfo = _fetch_mediainfo



def manual_transfer_payload(source_path: str, media: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Native manual API input; MP resolves naming, directories and overwrite policy."""
    media = media or {}
    payload = {"fileitem": {"storage": "local", "type": "file", "path": source_path,
                            "name": Path(source_path).name,
                            "extension": Path(source_path).suffix.lstrip(".")}}
    media_id = media.get("tmdb_id") or media.get("media_id")
    if media_id not in (None, "", 0, "0"):
        payload.update(media_source="themoviedb", media_id=str(media_id))
    raw_type = str(media.get("media_type") or "").lower()
    if raw_type:
        payload["type_name"] = "电影" if "movie" in raw_type or "电影" in raw_type else "电视剧"
    if media.get("season") not in (None, ""):
        payload["season"] = int(media["season"])
    if media.get("episode") not in (None, ""):
        payload["episode_detail"] = str(media["episode"])
    return payload


def normalize_manual_receipt(payload: Any, source_path: str) -> Dict[str, Any]:
    """Only the matching completed item is proof of completion, never envelope success."""
    result = {"status": "unknown", "receipt": payload}
    if not isinstance(payload, dict):
        return result
    data = payload.get("data")
    items = data.get("items") if isinstance(data, dict) else None
    if isinstance(items, list):
        matching = [item for item in items if isinstance(item, dict)
                    and item.get("source") == source_path]
        if len(matching) != 1:
            return result
        item = matching[0]
        state = item.get("state")
        result.update(item_receipt=item, message=item.get("message"))
        result["status"] = {
            "accepted": "submitted", "completed": "succeeded", "failed": "failed",
            "retry_wait": "retry_wait", "skipped": "skipped", "manual_review": "manual_review",
        }.get(state, "unknown")
        if state == "completed" and item.get("success") is not True:
            result["status"] = "unknown"
        return result
    # Older MP versions only report acceptance. A negative envelope without a per-file
    # receipt cannot establish whether work was started, so keep it uncertain.
    if payload.get("success") is True:
        result["status"] = "submitted"
    return result


def _native_request(route: str, payload: Optional[Dict[str, Any]] = None) -> Any:
    token = _api_token()
    if not token:
        raise ValueError("MP API token unavailable")
    headers = {"X-API-KEY": token, "Content-Type": "application/json"}
    req = urllib.request.Request(
        _mp_api_base() + route, headers=headers,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None,
        method="POST" if payload is not None else "GET",
    )
    with urllib.request.urlopen(req, timeout=30) as response:
        return json.loads(response.read().decode("utf-8"))


def submit_mp_organize(source_path: str, media: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """POST exactly one source file to MP. Transport failures may have side effects."""
    import os

    if not source_path or not Path(source_path).is_absolute() or ".." in Path(source_path).parts:
        return {"status": "failed", "reason": "invalid_source"}
    if not _is_video(source_path):
        return {"status": "failed", "reason": "not_video"}
    if not os.path.isfile(source_path):
        return {"status": "no_source_file", "reason": "no_source_file"}
    if os.path.getsize(source_path) <= 0:
        return {"status": "no_source_file", "reason": "empty_source"}
    try:
        payload = manual_transfer_payload(source_path, media)
    except (TypeError, ValueError):
        return {"status": "failed", "reason": "invalid_media"}
    if not _api_token():
        return {"status": "failed", "reason": "unavailable", "message": "MP API token unavailable"}
    try:
        receipt = _native_request("/api/v1/transfer/manual?background=true", payload)
    except urllib.error.HTTPError as error:
        # Authentication/validation rejection cannot have scheduled a transfer. Other
        # responses (including server errors) may follow a partially committed request.
        status = "failed" if error.code in (400, 401, 403, 404, 405, 422) else "unknown"
        return {"status": status, "reason": "http_error", "http_status": error.code}
    except Exception as error:  # transport/decoding errors after POST are ambiguous
        return {"status": "unknown", "reason": "transport_unknown", "error_type": type(error).__name__}
    return normalize_manual_receipt(receipt, source_path)


def _history_epoch(value: Any) -> Optional[float]:
    from datetime import datetime

    if isinstance(value, (int, float)):
        return float(value)
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        # A timezone-free host history date cannot safely be compared with UTC.
        return parsed.timestamp() if parsed.tzinfo is not None else None
    except (TypeError, ValueError, OverflowError):
        return None


def _source_history(source: str) -> Optional[list]:
    query = urllib.parse.urlencode({"title": source, "page": 1, "count": 100})
    envelope = _native_request("/api/v1/history/transfer?" + query)
    if not isinstance(envelope, dict) or envelope.get("success") is not True:
        return None
    page = envelope.get("data")
    if not isinstance(page, dict) or not isinstance(page.get("list"), list):
        return None
    rows = page["list"]
    if int(page.get("total", len(rows))) > len(rows):
        return None
    return rows


def capture_mp_history_baseline(record: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """GET before submission; save all exact-source IDs to exclude old successful work."""
    try:
        rows = _source_history(record["source_path"])
    except Exception:
        return None
    if rows is None:
        return None
    ids = []
    for row in rows:
        if not isinstance(row, dict):
            return None
        item = row.get("src_fileitem") or {}
        path = item.get("path") if isinstance(item, dict) else None
        if (path or row.get("src")) == record["source_path"]:
            if row.get("id") is None:
                return None
            ids.append(str(row["id"]))
    return {"ids": ids, "captured_at": time.time()}


def reconcile_mp_organize(record: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Read-only reconciliation; require a unique recent history with exact identity.

    No match, ambiguous/naive dates or incomplete pages never authorize a resubmit.
    Hosts exposing a task id must return that same id in history to establish a match.
    """
    source = record.get("source_path")
    started = record.get("submitting_at")
    if not source or not isinstance(started, (int, float)):
        return None
    query = urllib.parse.urlencode({"title": source, "page": 1, "count": 100})
    try:
        envelope = _native_request("/api/v1/history/transfer?" + query)
    except Exception:
        return None
    if not isinstance(envelope, dict) or envelope.get("success") is not True:
        return None
    page = envelope.get("data")
    if not isinstance(page, dict) or not isinstance(page.get("list"), list):
        return None
    rows = page["list"]
    if int(page.get("total", len(rows))) > len(rows):
        return None
    item = record.get("item_receipt") or {}
    task_id = item.get("task_id") or item.get("transfer_task_id")
    media = record.get("media") or {}
    matches = []
    for row in rows:
        if not isinstance(row, dict) or row.get("origin") == "external":
            continue
        src_item = row.get("src_fileitem") or {}
        actual_source = src_item.get("path") if isinstance(src_item, dict) else None
        if (actual_source or row.get("src")) != source:
            continue
        if row.get("src_storage") not in (None, "", "local"):
            continue
        if task_id and str(row.get("transfer_task_id") or row.get("task_id") or "") != str(task_id):
            continue
        baseline = record.get("history_baseline")
        if isinstance(baseline, dict) and isinstance(baseline.get("ids"), list):
            # New exact-source history id proves this is not an old successful import,
            # even when the host's public date uses a timezone-free local clock.
            if row.get("id") is None or str(row["id"]) in baseline["ids"]:
                continue
        else:
            stamp = _history_epoch(row.get("date"))
            if stamp is None or stamp < started or (not task_id and stamp <= int(started)):
                continue
        if item.get("target") and row.get("dest") != item["target"]:
            continue
        if media.get("tmdb_id") and (str(row.get("media_id")) != str(media["tmdb_id"])
                                     or row.get("media_source") != "themoviedb"):
            continue
        if media.get("season") not in (None, "") and row.get("seasons") != f"S{int(media['season']):02d}":
            continue
        if media.get("episode") not in (None, "") and row.get("episodes") != f"E{int(media['episode']):02d}":
            continue
        matches.append(row)
    if len(matches) != 1:
        return None
    history = matches[0]
    if history.get("status") is True and history.get("dest"):
        return {"status": "succeeded", "receipt": envelope, "history": history}
    # A failed durable execution may still be retrying. Never automatically resubmit it.
    if history.get("status") is False:
        return {"status": "manual_review", "receipt": envelope, "history": history,
                "message": history.get("errmsg")}
    return None


def trigger_mp_organize(save_dir: str, file_name: str,
                        media: Optional[Dict[str, Any]] = None,
                        target_directory: Any = None, target_storage: Any = None
                        ) -> Tuple[bool, Optional[Dict[str, Any]]]:
    """Compatibility wrapper. Boolean means completed; inspect status for acceptance.

    Explicit target overrides are rejected: source rules in MP own the destination.
    """
    if target_directory is not None or target_storage is not None:
        return False, {"status": "failed", "reason": "target_override_not_supported"}
    if not save_dir or not file_name:
        return False, {"status": "failed", "reason": "no_source"}
    result = submit_mp_organize(str(Path(save_dir) / file_name), media)
    return result.get("status") == "succeeded", result
