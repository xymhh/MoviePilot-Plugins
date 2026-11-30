"""极简落盘支撑组件（CloudSubscribeLite 瘦身重构第 2 批）。

第 1 批新建的 ``LandingService``（``landing.py``）落盘本身已不走
``SyncHandler``，但搜索开场 / 分享解析 / 目标命名 / 文件匹配仍借
``handlers/sync/`` 里的旧组件（``subscribe_flow`` /
``resource_transfer`` / ``naming`` / ``file_matching`` / ``metadata``）。
本模块把 LandingService **实际调用**的最小路径从旧组件里抽出来，
``handlers/sync/`` 删掉后落盘链不断。

抽取口径（只抽实际调用的路径，不整文件搬）：
- ``subscribe_flow.py`` 全文 141 行：三个方法全被 ``land_subscribe`` 用，
  原样搬移（``LandingSubscribeFlow``）。
- ``matching.py`` 全文 163 行：两个方法全被用，原样搬移
  （``LandingFileMatching``）。
- ``resources.py``：只抽 ``land_subscribe`` / ``land_item`` 链用到的
  方法（分享校验、文件列表、批次组装、来源路由、跨盘判定等）及其
  直接 helper；磁力历史占位（``_append_magnet_pending_history``）、
  资源历史元数据、转移历史状态等随旧 transfer_details 一起删。
- ``naming.py``：只抽目标命名与网盘扫描（``_platform_target``、
  ``_scan_cloud_resource_episodes``、``_find_cloud_movie_file``、
  ``_summarize_share_episodes`` 及其直接 helper）；本地资源目录扫描
  （``_get_local_resource_files`` / ``_scan_local_resource_episodes``）
  无调用方，不抽。
- ``metadata.py``：只抽 ``_subscribe_mediainfo`` /
  ``_recognize_media_once`` / ``_set_task_phase`` /
  ``repair_subscribe_tmdb_id``（后者是 ``sync.py`` 订阅收集阶段修
  TMDB ID 用的）；日历、延期、季页面解析等不抽。
- ``service.py``：只抽静态口径（预算键、离线键、路径规范化）与
  ``transfer_ops`` 的暂存清理、驱动路径映射。
- ``utils.py``：5 个小函数原样搬移；``candidate_filter.py`` 全文搬移
  （纯函数，无宿主依赖）。

新组件不再用 ``OwnerDelegator`` 委托链：所有宿主句柄都经
``LandingSupport`` 显式解析（插件实例属性优先，缺失即 None），
避免旧链那种“属性在 SyncHandler 处断掉还静默走默认值”的坑。
季目录列目录不再走 6 小时 TTL 的 ``_season_listing_cache``（旧链
曾因此漏判重复落盘，见 episode_dedup 的 v1.29.10 注释），每次现查。

第 3 批瘦身 ``core/transfer.py`` 时本模块不受影响（只调
``CrossTransferTaskManager`` 的公开方法）。
"""

from __future__ import annotations

import copy
import re
import threading
import time
from concurrent.futures import Future
from pathlib import Path, PurePosixPath
from types import SimpleNamespace
from typing import Any, Dict, List, Mapping, Optional, Set, Tuple
from urllib.parse import unquote, urlsplit

from app.core.context import MediaInfo
from app.core.metainfo import MetaInfo
from app.db.subscribe_oper import SubscribeOper
from app.log import logger
from app.schemas.types import MediaType

try:
    from app.domain.episode import format_ranges as platform_format_ranges
except Exception:  # noqa: BLE001
    platform_format_ranges = None

try:
    from app.helper.directory import DirectoryHelper
except Exception:  # noqa: BLE001
    try:
        from app.application.directory import DirectoryHelper
    except Exception:  # noqa: BLE001
        DirectoryHelper = None

try:
    from app.modules.filemanager import FileManagerModule
    from app.modules.filemanager.transhandler import TransHandler
except Exception:  # noqa: BLE001
    FileManagerModule = None
    TransHandler = None

try:
    from app.sdk.classification import classify_media
except Exception:  # noqa: BLE001
    classify_media = None

try:
    from app.modules.themoviedb.category import CategoryHelper
except Exception:  # noqa: BLE001
    CategoryHelper = None

from .. import (
    CloudDriveCapability,
    CloudDriveProvider,
    CloudFile,
    SearchCapability,
)
from .skip_stats import SkipStatsCollector
from ..episode_parse import parse_season_episode
from ..media import (
    apply_media_identity,
    legacy_media_ids,
    media_identity,
    recognize_media,
    search_medias,
    tmdb_id_of,
    tmdb_identity_update,
)
from ..share_link import canonicalize_share_url
from ...drive.scanner import get_driver_definitions
from ...search.types import (
    CANDIDATE_RESOURCE_TYPES,
    normalize_resource_type,
    resource_type_from_url,
    resource_type_name,
)
from ...utils import FileMatcher, MediaFileParser, parse_magnet_metadata
from ...utils.cache import create_platform_ttl_cache, normalize_platform_cache_key
from ...utils.share_recognize import (
    episode_from_name,
    rescue_tail_episodes_from_names,
)


# ----------------------------------------------------------------------
# 小工具：原 handlers/sync/utils.py（仅落盘链用到的函数，原样搬移）
# ----------------------------------------------------------------------

def _build_minimal_mediainfo(media: Any) -> Any:
    """用 media 字典拼一个最小 MediaInfo（title/tmdb_id/year/season/
    category 有就带上，type 必须能确定）；拼不出 type 时返回 None。"""
    if not isinstance(media, dict):
        return None
    try:
        from app.core.context import MediaInfo as _MediaInfo
        from app.schemas.types import MediaType as _MediaType
    except Exception as error:  # noqa: BLE001
        logger.debug(
            f"MP 整理触发不可用（宿主未提供 MediaInfo）：{error}",
            exc_info=True,
        )
        return None
    raw_type = media.get("media_type")
    if raw_type is None:
        return None
    if isinstance(raw_type, str):
        text = raw_type.strip().lower()
        if text in ("tv", "电视剧", "电视剧集"):
            mtype = _MediaType.TV
        elif text in ("movie", "电影"):
            mtype = _MediaType.MOVIE
        else:
            return None
    else:
        mtype = raw_type
    kwargs: dict = {"type": mtype}
    title = media.get("media_title") or media.get("title")
    if title:
        kwargs["title"] = str(title)
    for key in ("tmdb_id", "year", "season", "category"):
        if media.get(key) not in (None, ""):
            kwargs[key] = media[key]
    try:
        return _MediaInfo(**kwargs)
    except Exception as error:  # noqa: BLE001
        logger.debug(f"拼最小 MediaInfo 失败：{error}", exc_info=True)
        return None


def resolve_effective_mediainfo(
        mediainfo: Any = None,
        media: Any = None,
        subscribe: Any = None,
        enrich: Any = None,
) -> Any:
    """确定一次整理/命名用的有效 MediaInfo（原 handlers/sync/utils.py）。"""
    effective = mediainfo
    if effective is None:
        effective = _build_minimal_mediainfo(media)
    if effective is None:
        return None
    if subscribe is None:
        return effective
    effective = copy.deepcopy(effective)
    if enrich is not None:
        try:
            enriched = enrich(subscribe, effective)
            if enriched is not None:
                effective = enriched
        except Exception:  # noqa: BLE001
            logger.debug("订阅信息覆盖 MediaInfo 失败", exc_info=True)
    return effective


def extract_ed2k_filename(url: str) -> str:
    """从 ED2K 链接中解析提取原始文件名。"""
    if not url or not str(url).strip().lower().startswith("ed2k://|file|"):
        return ""
    parts = str(url).strip().split("|")
    if len(parts) > 2 and parts[2]:
        return unquote(parts[2]).strip()
    return ""


def format_episode_ranges(episodes) -> str:
    """把集数集合压缩为 E01-E03、E05 形式，优先使用平台原生 format_ranges。"""
    if not episodes:
        return "无"
    numbers = sorted({int(ep) for ep in episodes if str(ep).isdigit() or isinstance(ep, int)})
    if not numbers:
        return "无"
    if platform_format_ranges:
        try:
            result = platform_format_ranges(numbers)
            if result:
                return result
        except Exception:  # noqa: BLE001
            logger.debug("format_episode_ranges 分支忽略异常", exc_info=True)
    ranges = []
    start = previous = numbers[0]
    for number in numbers[1:]:
        if number == previous + 1:
            previous = number
            continue
        ranges.append(f"E{start:02d}" if start == previous else f"E{start:02d}-E{previous:02d}")
        start = previous = number
    ranges.append(f"E{start:02d}" if start == previous else f"E{start:02d}-E{previous:02d}")
    return "、".join(ranges)


def normalize_season(value: Any, default: int = 1) -> int:
    """规范化季号：None 或空字符串回退默认季号；0 表示特别篇 S00。"""
    try:
        return max(0, int(default if value is None or value == "" else value))
    except (TypeError, ValueError):
        return default


# ----------------------------------------------------------------------
# 候选预筛：原 handlers/sync/candidate_filter.py（全文搬移，纯函数）
# ----------------------------------------------------------------------

_CJK_STRONG = (
    "有声书", "有声小说", "有声剧", "广播剧", "听书", "电子书", "专辑", "单曲",
)
_ASCII_STRONG = ("EPUB", "MOBI", "AZW3")
_ASCII_WEAK = ("FLAC", "APE", "WAV", "MP3", "AAC", "DSD", "OST")
_CJK_WEAK = ("无损", "母带", "原声带", "原声大碟", "主题曲", "插曲")

_VIDEO_SIGNAL = re.compile(
    r"(?<![A-Z0-9])(?:4K|8K|2160P?|1080P?|720P?|480P?|WEB-?DL|WEBRIP|BLURAY|BDRIP|"
    r"HDTV|HDTVRIP|REMUX|HEVC|AVC|H\.?26[45]|X26[45]|HDR|SDR|DOLBY|DV|"
    r"S\d{1,2}\s*E\d{1,4}|E\d{1,4})(?![A-Z0-9])",
    re.IGNORECASE,
)

_MISMATCH_TTL = 24 * 60 * 60
_MISMATCH_MAXSIZE = 4000

_mismatch_lock = threading.Lock()
_mismatch_records: Dict[Tuple[str, str], float] = {}


def _has_video_signal(text: str) -> bool:
    """标题里是否有影视信号（分辨率/片源/编码/集号）。"""
    return bool(_VIDEO_SIGNAL.search(text))


def non_video_reason(resource_title: str) -> Optional[str]:
    """标题命中音频/电子书特征时返回原因，否则返回 None。"""
    text = str(resource_title or "").strip()
    if not text:
        return None
    upper = text.upper()
    for marker in _ASCII_STRONG:
        if re.search(rf"(?<![A-Z0-9]){marker}(?![A-Z0-9])", upper):
            return f"疑似非影视资源（{marker}）"
    for marker in _CJK_STRONG:
        if marker in text:
            return f"疑似非影视资源（{marker}）"
    if not _has_video_signal(text):
        for marker in _ASCII_WEAK:
            if re.search(rf"(?<![A-Z0-9]){marker}(?![A-Z0-9])", upper):
                return f"疑似非影视资源（{marker}）"
        for marker in _CJK_WEAK:
            if marker in text:
                return f"疑似非影视资源（{marker}）"
    return None


def _memo_key(share_url: str, resource_title: str) -> Tuple[str, str]:
    return (str(share_url or "").strip(), str(resource_title or "").strip())


def mismatch_seen(share_url: str, resource_title: str) -> bool:
    """该 (链接, 标题) 是否已在 24h 内被判为标题不符。"""
    key = _memo_key(share_url, resource_title)
    now = time.time()
    with _mismatch_lock:
        expires_at = _mismatch_records.get(key)
        if expires_at is None:
            return False
        if expires_at <= now:
            _mismatch_records.pop(key, None)
            return False
        return True


def remember_mismatch(share_url: str, resource_title: str) -> None:
    """记录一次标题不符，供后续扫描跳过。"""
    key = _memo_key(share_url, resource_title)
    if not key[0]:
        return
    now = time.time()
    with _mismatch_lock:
        if len(_mismatch_records) >= _MISMATCH_MAXSIZE:
            expired = [k for k, exp in _mismatch_records.items() if exp <= now]
            for item in expired:
                _mismatch_records.pop(item, None)
            if len(_mismatch_records) >= _MISMATCH_MAXSIZE:
                _mismatch_records.clear()
        _mismatch_records[key] = now + _MISMATCH_TTL


_EPISODE_MISS_TTL = 6 * 60 * 60  # 6 小时负缓存
_episode_miss_records: Dict[Tuple[str, str, int], Tuple[float, Set[int]]] = {}
_episode_miss_lock = threading.Lock()


def remember_episode_miss(
    share_url: str,
    resource_title: str,
    season: int,
    available_episodes: Set[int],
    ttl: float = _EPISODE_MISS_TTL,
) -> None:
    """记录一次集号差（资源含有的集数与缺失集不匹配），避免同批资源每轮扫描重复列目录。"""
    key = (str(share_url or "").strip(), str(resource_title or "").strip(), int(season or 1))
    if not key[0]:
        return
    now = time.time()
    with _episode_miss_lock:
        if len(_episode_miss_records) >= _MISMATCH_MAXSIZE:
            expired = [k for k, (exp, _) in _episode_miss_records.items() if exp <= now]
            for item in expired:
                _episode_miss_records.pop(item, None)
            if len(_episode_miss_records) >= _MISMATCH_MAXSIZE:
                _episode_miss_records.clear()
        _episode_miss_records[key] = (now + ttl, set(available_episodes or ()))


def episode_miss_seen(
    share_url: str,
    resource_title: str,
    season: int,
    missing_episodes: Set[int],
) -> bool:
    """若指定 (URL, 标题, 季) 在 6h 内记录的可用集数与当前缺失集完全无交集，返回 True 跳过列目录。"""
    key = (str(share_url or "").strip(), str(resource_title or "").strip(), int(season or 1))
    now = time.time()
    with _episode_miss_lock:
        record = _episode_miss_records.get(key)
        if record is None:
            return False
        expires_at, available = record
        if expires_at <= now:
            _episode_miss_records.pop(key, None)
            return False
        if not (set(missing_episodes or ()) & available):
            return True
        return False


# ----------------------------------------------------------------------
# 跨盘暂存引用计数 + 清理：原 handlers/sync/transfer_ops.py（仅清理用到的部分）
# ----------------------------------------------------------------------

_STAGING_REFS: Dict[str, int] = {}
_STAGING_REFS_LOCK = threading.Lock()


def _staging_ref_key(staged_path: str, item: Any) -> str:
    """暂存文件绝对路径字符串（引用计数键）；缺路径或缺文件名时为空。"""
    name = str(getattr(item, "name", "") or "")
    base = str(staged_path or "").strip().rstrip("/")
    if not name or not base:
        return ""
    return f"{base}/{name}"


def _release_staging_ref(key: str) -> int:
    """归零返回 0（可删）；否则返回剩余引用数（必须跳过删除）。"""
    if not key:
        return 0
    with _STAGING_REFS_LOCK:
        remaining = _STAGING_REFS.get(key, 0) - 1
        if remaining > 0:
            _STAGING_REFS[key] = remaining
            return remaining
        _STAGING_REFS.pop(key, None)
        return 0


def _cleanup_cross_transfer_staging(
        source: CloudDriveProvider,
        staged_path: str = "",
        item: Optional[CloudFile] = None,
) -> None:
    """清理跨盘转存生成的临时源盘文件。

    同一暂存路径被多个任务共用时按引用计数归零才删（1.6.47 兜底）。
    注意：绝对不能删除 staged_path 目录本身！因为该目录直接复用用户配置的转存路径。
    """
    if not source or not source.supports(CloudDriveCapability.FILE_MUTATION):
        return
    if item and getattr(item, "id", None):
        ref_key = _staging_ref_key(staged_path, item)
        remaining = _release_staging_ref(ref_key)
        if remaining > 0:
            logger.debug(
                f"跨盘暂存文件仍被其它任务使用，跳过清理：{ref_key}"
                f"（剩余引用 {remaining}）"
            )
            return
        try:
            mutation = source.require(CloudDriveCapability.FILE_MUTATION)
            mutation.delete_file(item.id)
            logger.debug(f"已清理源盘跨盘临时文件：{getattr(item, 'name', '')} ({item.id})")
        except Exception as error:  # noqa: BLE001
            logger.debug(f"清理源盘跨盘临时文件失败：{error}", exc_info=True)


class _TransferOpsFacade:
    """只给 LandingService 用的 transfer_ops 最小替身：仅暂存清理。"""

    _cleanup_cross_transfer_staging = staticmethod(_cleanup_cross_transfer_staging)


# ----------------------------------------------------------------------
# 静态口径：原 handlers/sync/service.py（落盘链用到的部分，原样搬移）
# ----------------------------------------------------------------------

def _normalize_cloud_path(path: str) -> str:
    return str(PurePosixPath("/" + str(path or "/").strip().lstrip("/")))


def _configured_transfer_paths(plugin: Any) -> Dict[str, str]:
    """按驱动自描述读取各网盘的转存路径，新增网盘无需改动此处。"""
    paths = {}
    for definition_cls in get_driver_definitions():
        key = definition_cls.get_transfer_path_key()
        if not key:
            continue
        val = getattr(plugin, f"_{key}", None) or "/"
        paths[definition_cls.id] = val
    return paths


def _configured_media_paths(plugin: Any) -> Dict[str, str]:
    """按驱动自描述读取各网盘的媒体库目录，新增网盘无需改动此处。"""
    paths = {}
    for definition_cls in get_driver_definitions():
        key = definition_cls.get_media_path_key()
        if not key:
            continue
        val = getattr(plugin, f"_{key}", None) or "/"
        paths[definition_cls.id] = val
    return paths


def subscription_budget_key(
        subscribe: Any, media_type: Optional[MediaType] = None
) -> str:
    """生成普通转存和洗版共用的订阅积分键。"""
    resolved_type = media_type or {
        MediaType.MOVIE.value: MediaType.MOVIE,
        MediaType.TV.value: MediaType.TV,
    }.get(str(getattr(subscribe, "type", "") or ""))
    tmdb_id = str(tmdb_id_of(subscribe) or "")
    identity = (
        f"tmdb_{tmdb_id}"
        if tmdb_id
        else str(getattr(subscribe, "name", "") or "").strip()
    )
    if resolved_type == MediaType.MOVIE:
        return f"{identity}_movie"
    season = max(1, int(getattr(subscribe, "season", 1) or 1))
    return f"{identity}_S{season}"


_OFFLINE_RESOURCE_URL_RE = re.compile(
    r"ed2k://\|file\|[^|\r\n]+\|\d+\|[0-9A-Fa-f]{32}"
    r"(?:\|(?:h|p)=[^|\r\n]+)*\|/|magnet:\?[^\s\r\n]+",
    re.IGNORECASE,
)


def _normalize_offline_key(key_or_url: str) -> str:
    """将离线任务/资源链接规范化为全局唯一指纹键，确保黑名单与排重的准确性和唯一性。"""
    text = str(key_or_url or "").strip()
    if not text:
        return ""
    if text.lower().startswith("magnet:?"):
        match = re.search(r"xt=urn:btih:([0-9a-fA-F]{40}|[2-7a-zA-Z]{32})", text, re.I)
        if match:
            return f"magnet:{match.group(1).upper()}"
    match_ed2k = re.search(r"ed2k://\|file\|[^|]+\|(\d+)\|([0-9a-fA-F]{32})", text, re.I)
    if match_ed2k:
        return f"ed2k:{match_ed2k.group(2).upper()}"
    if text.lower().startswith(("http://", "https://", "ftp://")):
        return text.split("#")[0].strip().lower()
    return text.upper()


# ----------------------------------------------------------------------
# LandingSupport：宿主句柄显式解析 + 媒体识别（原 metadata.py 最小部分）
# ----------------------------------------------------------------------

_RUNTIME_CACHE_TTL = 6 * 60 * 60


class LandingSupport:
    """落盘链的共享上下文：插件句柄 + 媒体识别 + 任务阶段回写。

    所有属性都惰性地从插件实例上解析（插件属性是配置的真正落点，
    ``_apply_plugin_config`` 写到那里）；解析不到即 None，调用方按
    “未就绪”处理，不再像旧 ``SyncHandler`` 那样在构造时一次性快照。
    """

    def __init__(self, plugin: Any):
        self._plugin = plugin
        self._skip_reason_local = threading.local()
        self._media_recognition_lock = threading.RLock()
        self._platform_media_recognition_lock = threading.Lock()
        self._media_recognition_cache = create_platform_ttl_cache(
            "landing:media_recognition", self,
            maxsize=256, ttl=_RUNTIME_CACHE_TTL,
        )
        self._media_recognition_inflight: Dict[Tuple[Any, ...], Future] = {}
        self._platform_root_lock = threading.RLock()
        self._platform_root_cache = create_platform_ttl_cache(
            "landing:platform_roots", self,
            maxsize=256, ttl=_RUNTIME_CACHE_TTL,
        )
        self._resource_season_dir_lock = threading.RLock()
        self._resource_season_dir_cache = create_platform_ttl_cache(
            "landing:resource_season_dirs", self,
            maxsize=256, ttl=_RUNTIME_CACHE_TTL,
        )
        self._transfer_paths_cache: Optional[Dict[str, str]] = None
        self._media_paths_cache: Optional[Dict[str, str]] = None

    # -- 插件句柄（惰性解析）-------------------------------------------
    @property
    def plugin(self) -> Any:
        return self._plugin

    @property
    def search_handler(self) -> Any:
        return getattr(self._plugin, "_search_handler", None)

    @property
    def chain(self) -> Any:
        return getattr(self._plugin, "chain", None)

    @property
    def subscribe_handler(self) -> Any:
        return getattr(self._plugin, "_subscribe_handler", None)

    @property
    def cloud_drive(self) -> Any:
        return getattr(self._plugin, "_cloud_drive", None)

    @property
    def cloud_drive_registry(self) -> Any:
        return getattr(self._plugin, "_cloud_drive_registry", None)

    @property
    def cross_transfer_manager(self) -> Any:
        return getattr(self._plugin, "_cross_transfer_manager", None)

    @property
    def skip_stats(self) -> Any:
        return getattr(self._plugin, "_skip_stats", None)

    @property
    def task_update(self) -> Any:
        return getattr(self._plugin, "_update_sync_task", None)

    def _optional_cloud_service(self, capability: CloudDriveCapability):
        drive = self.cloud_drive
        if not drive or not drive.supports(capability):
            return None
        try:
            return drive.require(capability)
        except Exception:  # noqa: BLE001 - 能力缺失按不可用
            return None

    @property
    def share_transfer(self) -> Any:
        return self._optional_cloud_service(CloudDriveCapability.SHARE_TRANSFER)

    @property
    def offline_download(self) -> Any:
        return self._optional_cloud_service(CloudDriveCapability.OFFLINE_DOWNLOAD)

    @property
    def cloud_directories(self) -> Any:
        return self._optional_cloud_service(CloudDriveCapability.DIRECTORY_READ)

    # -- 配置开关（插件实例属性优先，旧 SyncHandler 上的副本不再读）----
    def config_flag(self, name: str, default: bool = False) -> bool:
        value = getattr(self._plugin, f"_{name}", None)
        return bool(value) if value is not None else bool(default)

    @property
    def cross_transfer_enabled(self) -> bool:
        return self.config_flag("cross_transfer_enabled", False)

    @property
    def cross_transfer_media_types(self) -> Set[str]:
        raw = getattr(self._plugin, "_cross_transfer_media_types", None)
        if raw is None:
            raw = ("movie", "tv")
        return {
            LandingResourceTransfer._normalize_cross_transfer_media_type(value)
            for value in (raw or ("movie", "tv"))
        }

    @property
    def organize_after_transfer(self) -> bool:
        # 旧 SyncHandler 写死 True（v1.30.0：转存后整理恒开）。
        return True

    @property
    def type_folder_enabled(self) -> bool:
        return bool(getattr(self._plugin, "_type_folder_enabled", False))

    @property
    def type_folder_movie(self) -> str:
        return str(getattr(self._plugin, "_type_folder_movie", "电影") or "").strip().strip("/") or "电影"

    @property
    def type_folder_tv(self) -> str:
        return str(getattr(self._plugin, "_type_folder_tv", "剧集") or "").strip().strip("/") or "剧集"

    @property
    def upgrade_mode(self) -> str:
        raw = str(getattr(self._plugin, "_upgrade_mode", "largest") or "largest").strip().lower()
        return raw if raw in {"coexist", "replace", "largest", "smallest"} else "largest"

    # -- 网盘路径 --------------------------------------------------------
    @property
    def cloud_transfer_paths(self) -> Dict[str, str]:
        if self._transfer_paths_cache is None:
            try:
                paths = _configured_transfer_paths(self._plugin)
            except Exception:  # noqa: BLE001 - 读不到按空映射
                paths = {}
            self._transfer_paths_cache = {
                str(key).strip().lower(): _normalize_cloud_path(value)
                for key, value in dict(paths or {}).items()
                if str(key).strip()
            }
        return self._transfer_paths_cache

    @property
    def cloud_media_paths(self) -> Dict[str, str]:
        if self._media_paths_cache is None:
            try:
                paths = _configured_media_paths(self._plugin)
            except Exception:  # noqa: BLE001
                paths = {}
            self._media_paths_cache = {
                str(key).strip().lower(): _normalize_cloud_path(value)
                for key, value in dict(paths or {}).items()
                if str(key).strip()
            }
        return self._media_paths_cache

    @property
    def cloud_transfer_path(self) -> str:
        drive = self.cloud_drive
        drive_key = getattr(drive, "key", "") if drive else ""
        raw = self.cloud_transfer_paths.get(str(drive_key or "").strip().lower()) if drive_key else None
        return str(raw or "/").strip().rstrip("/") or "/"

    @property
    def cloud_media_root(self) -> str:
        drive = self.cloud_drive
        drive_key = getattr(drive, "key", "") if drive else ""
        raw = self.cloud_media_paths.get(str(drive_key or "").strip().lower()) if drive_key else None
        return _normalize_cloud_path(raw or "/")

    # -- 停止 / 计时 / 离线判定 ------------------------------------------
    def stop_requested(self) -> bool:
        checker = getattr(self._plugin, "_stop_requested", None)
        if callable(checker):
            try:
                return bool(checker())
            except Exception:  # noqa: BLE001
                return False
        return False

    @staticmethod
    def timed_call(name: str, func, *args, **kwargs):
        """旧 _timed_sync_call 的最小版：直接调用，不再记阶段耗时指标。"""
        return func(*args, **kwargs)

    def _is_offline_url(self, url: str) -> bool:
        service = self.offline_download
        return bool(service and service.is_offline_url(url))

    def _is_ed2k_url(self, url: str) -> bool:
        service = self.offline_download
        return bool(service and service.is_ed2k_url(url))

    def _is_magnet_url(self, url: str) -> bool:
        service = self.offline_download
        return bool(service and service.is_magnet_url(url))

    def resource_log_reference(self, share_url: str) -> str:
        """格式化资源引用日志，输出规范化唯一键，避免输出过长 Tracker 参数。"""
        url = str(share_url or "").strip()
        norm = _normalize_offline_key(url)
        return norm or (url.split("&")[0] if self._is_magnet_url(url) else url)

    # -- 单订阅未转存原因（线程隔离，旧 SyncHandler._last_skip_reason 同款）
    @property
    def last_skip_reason(self) -> str:
        return str(getattr(self._skip_reason_local, "value", "") or "")

    @last_skip_reason.setter
    def last_skip_reason(self, value: Any) -> None:
        self._skip_reason_local.value = str(value or "")

    # -- 任务阶段回写（原 metadata._set_task_phase）----------------------
    @staticmethod
    def _idle_search_state() -> Dict[str, Any]:
        return {
            "search_active": False,
            "search_channels": [],
            "search_total_results": 0,
        }

    def set_task_phase(
            self,
            subscribe: Any,
            phase: Optional[str] = None,
            progress: Optional[int] = None,
            clear_search: bool = False,
            **extra_kwargs,
    ) -> None:
        """回写订阅任务的真实处理阶段。"""
        task_update = self.task_update
        if not task_update:
            return
        task_id = (
            f"media:{subscription_budget_key(subscribe)}"
            if bool(getattr(subscribe, "_transient_target", False))
            else f"subscribe:{getattr(subscribe, 'id', '')}"
        )
        update_data = dict(extra_kwargs)
        if phase is not None:
            update_data["phase"] = str(phase)
        if progress is not None:
            update_data["progress"] = max(0, min(100, int(progress)))
        if clear_search:
            for key, val in self._idle_search_state().items():
                update_data.setdefault(key, val)
        try:
            task_update(task_id, **update_data)
        except Exception:  # noqa: BLE001 - 阶段回写失败不影响主流程
            logger.debug("回写订阅任务阶段失败", exc_info=True)

    # -- 媒体识别（原 metadata._recognize_media_once / _subscribe_mediainfo）
    def recognize_media_once(self, key: Tuple[Any, ...], **kwargs: Any):
        cache_key = normalize_platform_cache_key(key)
        with self._media_recognition_lock:
            cached = self._media_recognition_cache.get(cache_key)
            if cached is not None:
                return cached
            future = self._media_recognition_inflight.get(key)
            owner = future is None
            if owner:
                future = Future()
                self._media_recognition_inflight[key] = future
        if not owner:
            return future.result()
        try:
            # 媒体识别链包含非线程安全的远端客户端游标，不并发调用。
            with self._platform_media_recognition_lock:
                mediainfo = self.timed_call(
                    "media_recognition", recognize_media, self.chain, **kwargs
                )
        except BaseException as error:
            future.set_exception(error)
            with self._media_recognition_lock:
                if self._media_recognition_inflight.get(key) is future:
                    self._media_recognition_inflight.pop(key, None)
            raise
        if mediainfo:
            with self._media_recognition_lock:
                self._media_recognition_cache.set(cache_key, mediainfo)
        future.set_result(mediainfo)
        with self._media_recognition_lock:
            if self._media_recognition_inflight.get(key) is future:
                self._media_recognition_inflight.pop(key, None)
        return mediainfo

    def subscribe_mediainfo(
            self, subscribe: Any, media_type: MediaType, *,
            cache: bool = True,
    ) -> Optional[MediaInfo]:
        """优先复用订阅卡片信息，仅在关键字段缺失时回退媒体识别。"""
        title = str(getattr(subscribe, "name", "") or "").strip()
        try:
            tmdb_id = int(tmdb_id_of(subscribe) or 0)
        except (TypeError, ValueError):
            tmdb_id = 0
        media_category = str(
            getattr(subscribe, "media_category", "") or ""
        ).strip()
        if title and tmdb_id > 0 and media_category:
            try:
                mediainfo = MediaInfo(
                    type=media_type,
                    title=title,
                    year=getattr(subscribe, "year", None),
                    tmdb_id=tmdb_id,
                )
                apply_media_identity(mediainfo, "themoviedb", tmdb_id)
                for source_field, media_field in (
                        ("doubanid", "douban_id"),
                        ("bangumiid", "bangumi_id"),
                        ("anilistid", "anilist_id"),
                        ("original_title", "original_title"),
                        ("poster", "poster_path"),
                        ("backdrop", "backdrop_path"),
                        ("description", "overview"),
                        ("vote", "vote_average"),
                        ("release_date", "release_date"),
                        ("media_category", "category"),
                        ("episode_group", "episode_group"),
                ):
                    value = (
                        legacy_media_ids(subscribe).get(source_field)
                        if source_field in {
                            "doubanid", "bangumiid", "anilistid"
                        }
                        else getattr(subscribe, source_field, None)
                    )
                    if value in (None, "") or not hasattr(
                            mediainfo, media_field
                    ):
                        continue
                    try:
                        setattr(mediainfo, media_field, value)
                    except (AttributeError, TypeError, ValueError):
                        logger.debug("_subscribe_mediainfo 分支忽略异常", exc_info=True)
                logger.debug(
                    f"复用订阅卡片媒体信息：{title}（TMDB={tmdb_id}，分类={media_category}）"
                )
                return mediainfo
            except (TypeError, ValueError) as error:
                logger.debug(
                    f"订阅卡片媒体信息无效，回退平台识别：{title} - {error}",
                    exc_info=True,
                )
        meta = MetaInfo(title)
        meta.year = getattr(subscribe, "year", None)
        meta.type = media_type
        season = (
            int(getattr(subscribe, "season", 0) or 1)
            if media_type == MediaType.TV else 0
        )
        if season:
            meta.begin_season = season
        source, media_id = media_identity(subscribe)
        legacy_ids = legacy_media_ids(subscribe)
        recognized = self.recognize_media_once(
            (
                "subscribe_fallback", media_type.value,
                source, media_id, title,
                getattr(subscribe, "year", None), season, bool(cache),
            ),
            meta=meta,
            mtype=media_type,
            media_source=source,
            media_id=media_id,
            **legacy_ids,
            cache=cache,
        )
        if recognized and hasattr(subscribe, "episode_group") and getattr(subscribe, "episode_group", None):
            try:
                recognized.episode_group = getattr(subscribe, "episode_group")
            except (AttributeError, TypeError, ValueError):
                logger.debug("_subscribe_mediainfo 分支忽略异常", exc_info=True)
        return recognized

    # -- TMDB ID 修复（原 metadata.repair_subscribe_tmdb_id，供 sync.py 收集阶段用）
    @staticmethod
    def _tmdb_id_from_media(value: Any) -> int:
        raw_id = (
            value.get("id") or value.get("tmdb_id")
            if isinstance(value, dict)
            else getattr(value, "tmdb_id", None)
        )
        try:
            return max(0, int(raw_id or 0))
        except (TypeError, ValueError):
            return 0

    @staticmethod
    def _normalized_media_title(value: Any) -> str:
        return re.sub(r"[\W_]+", "", str(value or "").casefold())

    @classmethod
    def _tmdb_title_variants(cls, value: Any, media_type: MediaType) -> Set[str]:
        """生成可用于订阅回填的标题变体，去掉剧集季标记和常见宣传后缀。"""
        raw = str(value or "").strip()
        if not raw:
            return set()
        values = {raw}
        if media_type == MediaType.TV:
            values.add(re.sub(
                r"(?:\s*第\s*\d+\s*季|\s*第[一二三四五六七八九十百]+季|\s*season\s*\d+|\s*s\d{1,2})$",
                "",
                raw,
                flags=re.IGNORECASE,
            ).strip())
        return {
            cls._normalized_media_title(item)
            for item in values
            if cls._normalized_media_title(item)
        }

    def _match_tmdb_search_candidate(
            self,
            subscribe: Any,
            media_type: MediaType,
            candidates: List[Any],
    ) -> int:
        """按类型、年份和标题别名评分，只有最高分唯一时才回填。"""
        expected_titles = self._tmdb_title_variants(
            getattr(subscribe, "name", ""), media_type
        )
        expected_year = str(getattr(subscribe, "year", "") or "").strip()
        subscribe_season, _ = parse_season_episode(
            str(getattr(subscribe, "name", "") or "")
        )
        season_specific_tv = (
                media_type == MediaType.TV
                and subscribe_season is not None
        )
        scores: Dict[int, int] = {}
        for candidate in candidates or []:
            candidate_type = getattr(candidate, "type", None)
            if candidate_type != media_type:
                continue
            candidate_year = str(getattr(candidate, "year", "") or "").strip()
            if (
                    not season_specific_tv
                    and expected_year
                    and candidate_year
                    and candidate_year != expected_year
            ):
                continue
            candidate_titles: Set[str] = set()
            for field in (
                    "title", "original_title", "en_title", "hk_title",
                    "tw_title", "sg_title", "original_name", "name",
            ):
                candidate_titles.update(
                    self._tmdb_title_variants(getattr(candidate, field, ""), media_type)
                )
            names = getattr(candidate, "names", None) or []
            for name in names:
                candidate_titles.update(self._tmdb_title_variants(name, media_type))
            if not expected_titles or not expected_titles.intersection(candidate_titles):
                continue
            if tmdb_id := self._tmdb_id_from_media(candidate):
                score = 3 if self._tmdb_title_variants(
                    getattr(candidate, "title", ""), media_type
                ).intersection(expected_titles) else 2
                scores[tmdb_id] = max(scores.get(tmdb_id, 0), score)
        if not scores:
            return 0
        best_score = max(scores.values())
        best_ids = [tmdb_id for tmdb_id, score in scores.items() if score == best_score]
        return best_ids[0] if len(best_ids) == 1 else 0

    def repair_subscribe_tmdb_id(self, subscribe: Any) -> bool:
        """在订阅收集阶段使用平台媒体链修复缺失的 TMDB ID。"""
        if tmdb_id_of(subscribe):
            return True
        media_type = {
            MediaType.MOVIE.value: MediaType.MOVIE,
            MediaType.TV.value: MediaType.TV,
        }.get(str(getattr(subscribe, "type", "") or ""))
        subscribe_id = int(getattr(subscribe, "id", 0) or 0)
        if not media_type or subscribe_id <= 0:
            return False
        tmdb_id = 0
        candidates: List[Any] = []
        source_douban_id = str(
            legacy_media_ids(subscribe).get("doubanid") or ""
        ).strip()
        if source_douban_id:
            for candidate in SubscribeOper().list() or []:
                if int(getattr(candidate, "id", 0) or 0) == subscribe_id:
                    continue
                candidate_douban_id = str(
                    legacy_media_ids(candidate).get("doubanid") or ""
                ).strip()
                if candidate_douban_id != source_douban_id:
                    continue
                candidate_type = str(getattr(candidate, "type", "") or "")
                if candidate_type != getattr(subscribe, "type", ""):
                    continue
                tmdb_id = self._tmdb_id_from_media({
                    "id": tmdb_id_of(candidate)
                })
                if tmdb_id:
                    logger.debug(
                        f"订阅复用同豆瓣身份的 TMDB 映射："
                        f"{getattr(subscribe, 'name', '')} -> {tmdb_id}"
                    )
                    break
        source_lookups = (
            (
                "doubanid",
                "get_tmdbinfo_by_doubanid",
                legacy_media_ids(subscribe).get("doubanid"),
            ),
            (
                "bangumiid",
                "get_tmdbinfo_by_bangumiid",
                legacy_media_ids(subscribe).get("bangumiid"),
            ),
        )
        for source_name, method_name, source_id in source_lookups:
            if tmdb_id:
                break
            lookup = getattr(self.chain, method_name, None)
            if not source_id or not callable(lookup):
                continue
            try:
                kwargs = (
                    {"doubanid": str(source_id), "mtype": media_type}
                    if source_name == "doubanid"
                    else {"bangumiid": int(source_id)}
                )
                result = self.timed_call(
                    "subscribe_tmdb_repair", lookup, **kwargs
                )
                tmdb_id = self._tmdb_id_from_media(result)
            except Exception as error:  # noqa: BLE001
                logger.debug(
                    f"订阅 TMDB ID 自动修复的 {source_name} 映射失败："
                    f"{getattr(subscribe, 'name', '')} - {error}"
                    , exc_info=True
                )
            if tmdb_id:
                break
        if not tmdb_id:
            meta = MetaInfo(str(getattr(subscribe, "name", "") or ""))
            meta.year = getattr(subscribe, "year", None)
            meta.type = media_type
            try:
                search_metas = [meta]
                if meta.year:
                    relaxed_meta = MetaInfo(
                        str(getattr(subscribe, "name", "") or "")
                    )
                    relaxed_meta.type = media_type
                    search_metas.append(relaxed_meta)
                seen_ids = set()
                for search_meta in search_metas:
                    rows = self.timed_call(
                        "subscribe_tmdb_repair",
                        search_medias,
                        self.chain,
                        meta=search_meta,
                        source="themoviedb",
                    ) or []
                    for row in rows:
                        row_id = self._tmdb_id_from_media(row)
                        if row_id and row_id not in seen_ids:
                            seen_ids.add(row_id)
                            candidates.append(row)
                tmdb_id = self._match_tmdb_search_candidate(
                    subscribe, media_type, candidates
                )
            except Exception as error:  # noqa: BLE001
                logger.debug(
                    f"订阅 TMDB ID 自动修复的标题查询失败："
                    f"{getattr(subscribe, 'name', '')} - {error}"
                    , exc_info=True
                )
        if not tmdb_id:
            try:
                recognized = self.recognize_media_once(
                    (
                        "subscribe_tmdb_repair",
                        media_type.value,
                        getattr(subscribe, "name", ""),
                        getattr(subscribe, "year", None),
                    ),
                    meta=meta,
                    mtype=media_type,
                    tmdbid=None,
                    doubanid=legacy_media_ids(subscribe).get("doubanid"),
                    cache=True,
                )
                tmdb_id = self._tmdb_id_from_media(recognized)
            except Exception as error:  # noqa: BLE001
                logger.debug(
                    f"订阅 TMDB ID 自动修复的媒体识别失败："
                    f"{getattr(subscribe, 'name', '')} - {error}"
                    , exc_info=True
                )
        if not tmdb_id:
            logger.debug(
                f"订阅 TMDB ID 自动修复未找到安全匹配："
                f"{getattr(subscribe, 'name', '')} "
                f"({getattr(subscribe, 'year', '')})，"
                f"标题候选={len(candidates)}"
            )
            return False
        identity_update = tmdb_identity_update(subscribe, tmdb_id)
        try:
            updated = SubscribeOper().update(subscribe_id, identity_update)
        except Exception as error:  # noqa: BLE001
            logger.debug(
                f"订阅 TMDB ID 自动回填失败："
                f"{getattr(subscribe, 'name', '')} -> {tmdb_id} - {error}"
            )
            return False
        if not updated:
            logger.debug(f"订阅 TMDB ID 自动回填失败：订阅 {subscribe_id} 不存在")
            return False
        for field, value in identity_update.items():
            setattr(subscribe, field, value)
        logger.info(
            f"订阅 TMDB 身份已自动回填："
            f"{getattr(subscribe, 'name', '')} -> {tmdb_id}"
        )
        return True

    # -- 临时媒体目标（原 handlers/sync/media_targets.build_transient_media_target）
    @staticmethod
    def _transient_target_defaults() -> Dict[str, Any]:
        return {
            "id": 0,
            "doubanid": None,
            "bangumiid": None,
            "anilistid": None,
            "media_source": None,
            "media_id": None,
            "media_category": None,
            "media_category_id": None,
            "episode_group": None,
            "filter_groups": None,
            "sites": None,
            "include": None,
            "exclude": None,
            "quality": None,
            "resolution": None,
            "effect": None,
            "audio_quality": None,
            "audio_format": None,
            "min_bitrate": None,
            "min_bit_depth": None,
            "min_sample_rate": None,
            "filter": None,
            "custom_words": None,
            "save_path": None,
            "downloader": None,
            "keyword": None,
            "note": [],
            "episode_priority": {},
            "best_version": False,
            "best_version_full": None,
            "current_priority": None,
            "search_imdbid": None,
            "search_interval": None,
            "manual_total_episode": None,
            "total_tracks": None,
            "music_type": None,
            "poster": None,
            "date": None,
            "username": None,
            "state": "N",
        }

    def build_transient_media_target(
            self,
            media: Dict[str, Any],
            target_id: int = -1,
            episodes: Optional[Set[int]] = None,
            manual_upgrade: bool = False,
            manual_baseline: Optional[Dict[str, Any]] = None,
    ) -> Any:
        """将订阅外媒体转换为同步链可消费的临时目标（无订阅卡片的手动转存用）。

        洗版参数 ``manual_upgrade`` / ``manual_baseline`` 只保留签名兼容，
        瘦身后不再走洗版基线；落盘只按缺集补。
        """
        from ...search.matching import positive_int

        media_type = (
            MediaType.TV
            if str(media.get("media_type") or media.get("type") or "").strip().lower()
               in {"tv", MediaType.TV.value.lower()}
            else MediaType.MOVIE
        )
        title = str(media.get("title") or media.get("name") or "").strip()
        tmdb_id = positive_int(media.get("tmdb_id") or media.get("tmdbid"))
        if not title or not tmdb_id:
            raise ValueError("媒体目标缺少标题或 TMDB ID")
        season = normalize_season(media.get("season")) if media_type == MediaType.TV else None
        selected_episodes = sorted({
            int(value)
            for value in (
                episodes if episodes is not None else media.get("episodes") or []
            )
            if int(value) > 0
        })
        target_data = self._transient_target_defaults()
        target_data.update({
            "id": int(target_id),
            "name": title,
            "year": media.get("year"),
            "type": media_type.value,
            "tmdbid": tmdb_id,
            "doubanid": media.get("douban_id") or media.get("doubanid"),
            "bangumiid": media.get("bangumi_id") or media.get("bangumiid"),
            "season": season,
            "start_episode": min(selected_episodes) if selected_episodes else 1,
            "total_episode": max(selected_episodes) if selected_episodes else 0,
            "lack_episode": len(selected_episodes) if media_type == MediaType.TV else 0,
            "episode_group": media.get("episode_group"),
            "_transient_target": True,
            "_manual_upgrade": bool(manual_upgrade),
            "_target_episodes": list(selected_episodes),
            "_manual_media_baseline": dict(manual_baseline or {}),
        })
        target = SimpleNamespace(**target_data)
        target.to_dict = lambda: {
            k: list(v) if isinstance(v, (set, frozenset)) else v
            for k, v in target.__dict__.items()
        }
        return target


# ----------------------------------------------------------------------

# ----------------------------------------------------------------------
# 瘦组件 1：订阅入口公共流程（原 handlers/sync/subscribe_flow.py 全文搬移）
# ----------------------------------------------------------------------

class LandingSubscribeFlow:
    """订阅入口公共流程：开场准备 + 资源搜索。"""

    def __init__(self, support: LandingSupport):
        self._support = support

    def check_subscribe_stopped(self) -> bool:
        """入口停止检查：停了就记原因返回 True（调用方直接 return）。"""
        self._support.last_skip_reason = ""
        if self._support.stop_requested():
            self._support.last_skip_reason = "已手动停止"
            return True
        return False

    def prepare_subscribe_entry(
            self,
            subscribe,
            media_type: MediaType,
            manual_resources: Optional[List[Dict[str, Any]]] = None,
            mediainfo_kwargs: Optional[Dict[str, Any]] = None,
    ) -> Optional[Tuple[bool, str, MediaInfo]]:
        """开场准备：返回 (track_points, sub_key, mediainfo)，进不去返回 None。"""
        track_points = not manual_resources
        sub_key = subscription_budget_key(subscribe, media_type)
        search_handler = self._support.search_handler
        if track_points and search_handler:
            search_handler.reset_subscription_budgets(sub_key)
        mediainfo: MediaInfo = self._support.subscribe_mediainfo(
            subscribe, media_type, **(mediainfo_kwargs or {})
        )
        if not mediainfo:
            logger.warning(f"无法识别媒体信息：{subscribe.name}")
            self._support.last_skip_reason = "无法识别媒体信息"
            return None
        return track_points, sub_key, mediainfo

    def collect_subscribe_resources(
            self,
            subscribe,
            mediainfo: MediaInfo,
            media_type: MediaType,
            *,
            manual_resources: Optional[List[Dict[str, Any]]] = None,
            season: Optional[int] = None,
            target_episodes: Optional[Any] = None,
            target_episode_air_dates: Optional[Dict[int, str]] = None,
            phase_label: str = "搜索候选资源",
            phase_progress: int = 45,
    ) -> Tuple[List[str], Dict[str, List[Dict[str, Any]]]]:
        """查资源：返回 (source_order, source_results)，没源时返回 ([], {})。"""
        support = self._support
        if manual_resources:
            support.set_task_phase(
                subscribe, "处理手动网盘资源", phase_progress
            )
            return ["manual"], {
                "manual": [dict(resource) for resource in manual_resources]
            }
        search_handler = support.search_handler
        if media_type == MediaType.MOVIE:
            source_order = search_handler.get_enabled_sources(
                media_type=MediaType.MOVIE
            )
        else:
            source_order = search_handler.get_enabled_sources()
        if not source_order:
            return [], {}
        support.set_task_phase(subscribe, phase_label, phase_progress)

        def on_search_progress(data: Dict[str, Any]) -> None:
            completed = data.get("completed", 0)
            total = max(1, data.get("total", 1))
            current_prog = 45 + int((completed / total) * 20)  # 45% -> 65%
            support.set_task_phase(
                subscribe,
                data.get("summary") or phase_label,
                current_prog,
                search_active=data.get("active", False),
                search_channels=data.get("channels", []),
                search_total_results=data.get("total_results", 0),
            )

        search_kwargs: Dict[str, Any] = {}
        if season is not None:
            search_kwargs["season"] = season
        if target_episodes is not None:
            search_kwargs["target_episodes"] = target_episodes
        if target_episode_air_dates is not None:
            search_kwargs["target_episode_air_dates"] = target_episode_air_dates
        source_results = search_handler.search_sources(
            sources=source_order,
            mediainfo=mediainfo,
            media_type=media_type,
            subscribe=subscribe,
            progress_callback=on_search_progress,
            **search_kwargs,
        )
        return source_order, source_results


# ----------------------------------------------------------------------
# 瘦组件 2：文件匹配（原 handlers/sync/matching.py 全文搬移）
# ----------------------------------------------------------------------

class LandingFileMatching:
    """只负责从已读取的文件树中选择媒体文件。"""

    def __init__(self, support: LandingSupport):
        self._support = support

    def _match_episode_files(
            self,
            files: list,
            mediainfo: MediaInfo,
            subscribe,
            season: int,
            episodes: List[int],
            require_media_match: bool = True,
    ) -> Dict[int, tuple]:
        """按结构收集剧集候选，再使用规则组选择文件。"""
        episode_list = list(dict.fromkeys(int(value) for value in episodes))
        candidates = FileMatcher.episode_candidates(
            files,
            season,
            episode_list,
            mediainfo=mediainfo if require_media_match else None,
        )
        results = {}
        for episode in episode_list:
            episode_candidates = candidates.get(episode) or []
            selected, priority = self._support.search_handler.select_file_candidate(
                episode_candidates, mediainfo, subscribe
            )
            results[episode] = selected, priority
            if selected and len(episode_candidates) > 1:
                selected_path = str(
                    selected.get("_relative_path")
                    or selected.get("name")
                    or ""
                ).strip()
                logger.debug(
                    f"{mediainfo.title_year} S{season:02d}E{episode:02d} "
                    f"存在 {len(episode_candidates)} 个版本，平台规则选择："
                    f"{selected_path}（优先级 {priority}）"
                )
        return results

    def _match_movie_file(
            self,
            files: list,
            mediainfo: MediaInfo,
            subscribe,
            resource_title: str = "",
            require_media_match: bool = True,
            explicit_selection: bool = False,
    ) -> tuple:
        """按媒体文件结构收集电影候选，再使用规则组选择。"""
        from ...search.matching import resource_title_matches

        matched = self._support.search_handler.select_file_candidate(
            FileMatcher.movie_candidates(
                files,
                mediainfo=mediainfo if require_media_match else None,
            ),
            mediainfo,
            subscribe,
        )
        if matched[0] or not require_media_match:
            return matched if matched[0] else (None, 0)

        # 用户在预览面板显式勾选过文件：候选已被收敛为该选择，直接按体积取最大视频。
        fallback = FileMatcher.movie_candidates(files)
        if not fallback:
            return None, 0

        if explicit_selection:
            actual = max(fallback, key=lambda item: int(item.get("size") or 0))
            scoring_item = dict(actual)
            scoring_item["name"] = (
                f"{str(resource_title).strip()}{Path(str(actual.get('name') or '')).suffix}"
            )
            _, score = self._support.search_handler.select_file_candidate(
                [scoring_item], mediainfo, subscribe
            )
            logger.info(
                f"按用户显式选择转存电影文件：{actual.get('name')}（评分 {score}）"
            )
            return actual, score

        # 跨盘文件名被网盘混淆时的多维兜底：
        # 1. 标题匹配证据：支持 resource_title 或 视频父目录名（支持去括号年份、连字符与书名号）
        expected_titles = [
            getattr(mediainfo, key, None)
            for key in ("title", "en_title", "original_title", "original_name")
        ]
        names = getattr(mediainfo, "names", None)
        if isinstance(names, (list, tuple, set)):
            expected_titles.extend(names)
        expected_titles = [str(t).strip() for t in expected_titles if str(t or "").strip()]
        expected_year = getattr(mediainfo, "year", None)

        def _title_evidence_matches(evidence_text: str) -> bool:
            if not evidence_text:
                return False
            if FileMatcher.media_name_matches(evidence_text, mediainfo):
                return True
            if resource_title_matches(evidence_text, expected_titles, expected_year=expected_year, strict_year=False):
                return True
            cleaned_spaced = re.sub(r"[\-——《》【】\[\]（）\(\)·#_]", " ", evidence_text)
            cleaned_spaced = re.sub(r"\s+", " ", cleaned_spaced).strip()
            if resource_title_matches(cleaned_spaced, expected_titles, expected_year=expected_year, strict_year=False):
                return True
            cleaned_dense = re.sub(r"[\-——《》【】\[\]（）\(\)·#_\s]", "", evidence_text).casefold()
            for exp in expected_titles:
                exp_clean = re.sub(r"[\-——《》【】\[\]（）\(\)·#_\s]", "", str(exp)).casefold()
                if len(exp_clean) >= 2 and exp_clean in cleaned_dense:
                    return True
            return False

        has_title_match = _title_evidence_matches(resource_title)
        if not has_title_match:
            for item in fallback:
                rel = str(item.get("_relative_path") or item.get("relative_path") or item.get("parent_path") or "")
                parts = PurePosixPath(rel).parts
                for dir_part in parts[:-1]:
                    if _title_evidence_matches(dir_part):
                        has_title_match = True
                        break
                if has_title_match:
                    break

        if not has_title_match:
            return None, 0

        # 2. 视频候选选择：单视频直接采用；多视频若最大视频占主导地位（体积主导且非广告），采用最大视频
        if len(fallback) == 1:
            actual = fallback[0]
        else:
            sorted_by_size = sorted(fallback, key=lambda item: int(item.get("size") or 0), reverse=True)
            biggest = sorted_by_size[0]
            second = sorted_by_size[1] if len(sorted_by_size) > 1 else None
            big_size = int(biggest.get("size") or 0)
            sec_size = int(second.get("size") or 0) if second else 0
            if big_size >= 300 * 1024 * 1024 and (sec_size == 0 or big_size >= sec_size * 1.5):
                actual = biggest
            else:
                return None, 0

        scoring_item = dict(actual)
        scoring_item["name"] = (
            f"{str(resource_title).strip()}{Path(str(actual.get('name') or '')).suffix}"
        )
        selected, score = self._support.search_handler.select_file_candidate(
            [scoring_item], mediainfo, subscribe
        )
        return (actual, score) if selected else (None, 0)
# 瘦组件 3：候选资源解析、校验与网盘 Provider 路由
# （原 handlers/sync/resources.py 的落盘链最小子集）
# ----------------------------------------------------------------------

class LandingResourceTransfer:
    """统一搜索候选到网盘转存能力之间的适配（瘦版）。

    不含的部分（随旧 transfer_details / finalize 一起删）：
    磁力历史占位、资源历史元数据、转移历史状态。
    """

    _TITLE_SEASON_PATTERN = re.compile(
        r"(?<![A-Za-z0-9])[Ss]\s*0*(\d{1,3})(?!\d)|"
        r"第\s*0*(\d{1,3})\s*季"
    )

    #: 单集视频体积下限：低于它的「剧集」基本都是预告/花絮/假种。
    MIN_EPISODE_BYTES = 100 * 1024 * 1024

    def __init__(self, support: LandingSupport):
        self._support = support

    @staticmethod
    def _is_cloud_resource_url(value: str) -> bool:
        return str(value or "").strip().lower().startswith("cloud://")

    @classmethod
    def _cloud_resource_provider_key(cls, value: str) -> str:
        if not cls._is_cloud_resource_url(value):
            return ""
        return str(urlsplit(str(value).strip()).netloc or "").strip().lower()

    def _is_direct_cloud_resource_url(self, value: str) -> bool:
        source_key = self._cloud_resource_provider_key(value)
        target_key = str(getattr(self._support.cloud_drive, "key", "") or "").strip().lower()
        return not source_key or not target_key or source_key == target_key

    @classmethod
    def _cloud_resource_path(cls, value: str) -> str:
        if not cls._is_cloud_resource_url(value):
            return ""
        path = unquote(urlsplit(str(value or "").strip()).path or "/")
        return str(PurePosixPath("/" + path.replace("\\", "/").lstrip("/")))

    def _list_cloud_resource_files(
            self, path: str, provider_key: str = ""
    ) -> List[Dict[str, Any]]:
        """递归列出所选网盘目录，并保留每个文件的真实源目录。"""
        support = self._support
        source_drive = support.cloud_drive
        if provider_key and support.cloud_drive_registry:
            try:
                source_drive = support.cloud_drive_registry.get(provider_key)
            except KeyError:
                return []
        if not source_drive or not source_drive.supports(CloudDriveCapability.DIRECTORY_READ):
            return []
        directory_service = source_drive.require(CloudDriveCapability.DIRECTORY_READ)
        lookup = directory_service.resolve_directory(path)
        if not lookup.checked:
            raise RuntimeError(f"读取网盘资源路径失败：{path}")
        if lookup.directory_id is None:
            return []
        files = []
        root_path = PurePosixPath(path)
        stack = [(path, str(lookup.directory_id))]
        visited = set()
        while stack:
            current_path, directory_id = stack.pop()
            if directory_id in visited:
                continue
            visited.add(directory_id)
            listing = directory_service.list_directory(directory_id)
            if not listing.checked:
                raise RuntimeError(f"读取网盘资源目录失败：{current_path}")
            for item in listing.files:
                if item.is_directory:
                    child_path = str(PurePosixPath(current_path) / item.name)
                    stack.append((child_path, str(item.id)))
                    continue
                current_posix_path = PurePosixPath(current_path)
                try:
                    relative_parent = current_posix_path.relative_to(root_path)
                except ValueError:
                    relative_parent = current_posix_path
                relative_path = str(relative_parent / item.name).lstrip("/")
                files.append({
                    **dict(item),
                    "cloud_path": current_path,
                    "cloud_provider": provider_key,
                    "_relative_path": relative_path,
                    "_cloud_file": item,
                })
        return files

    @staticmethod
    def _resource_preview_episodes(
            resource: Dict[str, Any], season: int
    ) -> Set[int]:
        """读取搜索阶段已取得的文件预览，不额外请求网盘接口。"""
        preview_episodes = resource.get("preview_episodes") or {}
        values = preview_episodes.get(
            str(season), preview_episodes.get(season, [])
        )
        episodes = set()
        for value in values or []:
            try:
                episodes.add(int(value))
            except (TypeError, ValueError):
                continue
        return episodes

    @staticmethod
    def _resource_title_episodes(title: str, season: int) -> Set[int]:
        """从资源标题读取明确的单集信息，不为汇总标题猜测集数。"""
        text = str(title or "").strip()
        if not text:
            return set()
        episodes: Set[int] = set()
        season_number = int(season or 1)
        season_pattern = re.compile(
            r"[Ss](\d{1,2})[Ee]\s*0*(\d{1,4})"
            r"(?:\s*[-~～–—至到]\s*[Ee]?\s*0*(\d{1,4}))?"
        )
        for match in season_pattern.finditer(text):
            if int(match.group(1)) != season_number:
                continue
            start = int(match.group(2))
            end = int(match.group(3) or start)
            if start <= end and end - start <= 999:
                episodes.update(range(start, end + 1))
        unscoped_text = season_pattern.sub(
            lambda match: " " * len(match.group(0)), text
        )
        for pattern in (
                re.compile(
                    r"(?<!\d)第\s*0*(\d{1,4})"
                    r"(?:\s*[-~～–—至到]\s*0*(\d{1,4}))?\s*集"
                ),
                re.compile(
                    r"(?<![A-Za-z0-9])[Ee][Pp]?\s*0*(\d{1,4})"
                    r"(?:\s*[-~～–—至到]\s*[EePp]?\s*0*(\d{1,4}))?(?!\d)"
                ),
                re.compile(
                    r"\[(?:EP|E)?\s*0*(\d{1,3})\s*[-~～–—至到]\s*(?:EP|E)?\s*0*(\d{1,3})(?:v\d)?"
                    r"(?:\s*(?:合集|全集|Fin|End|完|话|話|集|\+SP|\+OVA))?[^\]]*\]",
                    re.IGNORECASE,
                ),
        ):
            for match in pattern.finditer(unscoped_text):
                start = int(match.group(1))
                end = int(match.group(2) or start)
                if end < start or end - start > 999:
                    continue
                episodes.update(range(start, end + 1))
        for match in re.finditer(r"(?:\[|[\s\-_(（])全\s*0*(\d{1,3})\s*[话話集](?:\]|[\s\-_)）]|$)", unscoped_text,
                                 re.IGNORECASE):
            total = int(match.group(1))
            if 0 < total <= 200:
                episodes.update(range(1, total + 1))
        return {episode for episode in episodes if episode > 0}

    @classmethod
    def _resource_title_seasons(cls, title: str) -> Set[int]:
        """提取标题中明确声明的季号。"""
        seasons = set()
        for match in cls._TITLE_SEASON_PATTERN.finditer(str(title or "")):
            value = match.group(1) or match.group(2)
            if value and int(value) > 0:
                seasons.add(int(value))
        return seasons

    @staticmethod
    def _magnet_resource_title(resource: Dict[str, Any]) -> str:
        """合并所有来源可能携带的 Magnet 发布标题。"""
        metadata = resource.get("magnet_metadata") or {}
        values = (
            resource.get("title"),
            resource.get("description"),
            resource.get("name"),
            resource.get("raw_title"),
            resource.get("rawTitle"),
            resource.get("release_name"),
            resource.get("magnet_name"),
            resource.get("magnet_uri_name"),
            resource.get("torrent_name"),
            metadata.get("display_name"),
        )
        return " ".join(dict.fromkeys(
            str(value or "").strip() for value in values if str(value or "").strip()
        ))

    @classmethod
    def _prepare_magnet_resource(
            cls, resource: Dict[str, Any], share_url: str
    ) -> str:
        """统一补全 Magnet URI 展示名和轻量集数预览，不请求远端 torrent 元数据。"""
        metadata = dict(resource.get("magnet_metadata") or {})
        provider_text = cls._magnet_resource_title(resource)
        parsed = parse_magnet_metadata(share_url, provider_text=provider_text)
        if parsed:
            for key, value in parsed.items():
                if value and not metadata.get(key):
                    metadata[key] = value
            if metadata:
                resource["magnet_metadata"] = metadata
            if parsed.get("display_name"):
                resource["magnet_uri_name"] = parsed["display_name"]
                if not resource.get("magnet_name"):
                    resource["magnet_name"] = parsed["display_name"]
            if parsed.get("preview_episodes") and not resource.get("preview_episodes"):
                resource["preview_episodes"] = parsed["preview_episodes"]
        return cls._magnet_resource_title(resource)

    @classmethod
    def _magnet_title_episodes(
            cls, resource: Dict[str, Any], season: int
    ) -> Set[int]:
        """从统一标题和来源结构化集数字段提取明确集数。"""
        episodes = cls._resource_title_episodes(
            cls._magnet_resource_title(resource), season
        )
        season_value = resource.get("season")
        try:
            season_matches = season_value in (None, "") or int(season_value) == int(season)
        except (TypeError, ValueError):
            season_matches = False
        if season_matches:
            episode_values = resource.get("episodes")
            if not isinstance(episode_values, (list, tuple, set)):
                episode_values = [episode_values or resource.get("episode")]
            for value in episode_values:
                try:
                    episode = int(value)
                except (TypeError, ValueError):
                    episodes.update(
                        cls._resource_title_episodes(f"E{value}", season)
                    )
                else:
                    if episode > 0:
                        episodes.add(episode)
            try:
                start = int(resource.get("episode_start") or 0)
                end = int(resource.get("episode_end") or start)
            except (TypeError, ValueError):
                start = end = 0
            if 0 < start <= end and end - start <= 999:
                episodes.update(range(start, end + 1))
        return episodes

    @classmethod
    def _magnet_title_seasons(cls, resource: Dict[str, Any]) -> Set[int]:
        """从统一标题和来源结构化字段提取明确季号。"""
        seasons = cls._resource_title_seasons(
            cls._magnet_resource_title(resource)
        )
        try:
            structured = int(resource.get("season") or 0)
        except (TypeError, ValueError):
            structured = 0
        if structured > 0:
            seasons.add(structured)
        return seasons

    @staticmethod
    def _extract_url_filename(url: str) -> str:
        if not url:
            return ""
        ed2k_name = extract_ed2k_filename(url)
        if ed2k_name:
            return ed2k_name
        text = str(url).strip()
        if text.lower().startswith("magnet:"):
            match = re.search(r"[?&]dn=([^&]+)", text)
            if match:
                return unquote(match.group(1)).strip()
        return ""

    def _expand_resource_urls(
            self,
            resources: List[Dict[str, Any]],
            resource_index: int,
            resource: Dict[str, Any],
            value: Any,
    ) -> str:
        """展开列表或字符串中的多条离线链接，后续条目不重复计算积分。"""
        raw_values = value if isinstance(value, (list, tuple)) else [value]
        urls = []
        seen_urls = set()
        for raw_value in raw_values:
            text = str(raw_value or "").replace("｜", "|").strip()
            if not text:
                continue
            matches = list(_OFFLINE_RESOURCE_URL_RE.finditer(text))
            extracted = [match.group(0).strip() for match in matches]
            remainder = _OFFLINE_RESOURCE_URL_RE.sub("", text).strip()
            candidates = extracted if extracted and not remainder else [text]
            for url in candidates:
                if url in seen_urls:
                    continue
                seen_urls.add(url)
                urls.append(url)
        if not urls:
            return ""
        resource["url"] = urls[0]
        resource["need_unlock"] = False
        resource["need_access"] = False
        file_list = [str(f).strip() for f in (resource.get("file_list") or []) if str(f or "").strip()]
        first_name = (
            file_list[0]
            if file_list and len(file_list) > 0
            else self._extract_url_filename(urls[0])
        )
        if first_name:
            resource["title"] = first_name
            resource["file_name"] = first_name
            resource["file_list"] = [first_name]
        if len(urls) > 1:
            expanded = []
            for i, url in enumerate(urls[1:], 1):
                item = copy.deepcopy(resource)
                item["url"] = url
                item["unlock_points"] = 0
                name = (
                    file_list[i]
                    if file_list and i < len(file_list)
                    else self._extract_url_filename(url)
                )
                if name:
                    item["title"] = name
                    item["file_name"] = name
                    item["file_list"] = [name]
                expanded.append(item)
            resources[resource_index + 1:resource_index + 1] = expanded
            source_name = str(resource.get("source") or "资源源").upper()
            logger.debug(
                f"{source_name} 同一资源包含 {len(urls)} 条链接，"
                "已展开处理且积分仅计一次"
            )
        return urls[0]

    def _resolve_candidate_resource_url(
            self,
            resources: List[Dict[str, Any]],
            resource_index: int,
            resource: Dict[str, Any],
            search_label: str,
            log_prefix: str = "",
    ) -> str:
        """统一处理积分搜索源的延迟解锁，并展开一次返回的多条链接。"""
        support = self._support
        search_handler = support.search_handler
        share_url = str(resource.get("url") or "").strip()
        if share_url:
            return self._expand_resource_urls(
                resources, resource_index, resource, share_url
            )
        if not (
                resource.get("need_unlock") or resource.get("need_access")
        ):
            return ""
        resource_ref = str(resource.get("resource_ref") or "").strip()
        if not resource_ref:
            return ""
        source = str(resource.get("source") or "").strip().lower()
        try:
            target_season = max(1, int(resource.get("target_season") or 1))
        except (TypeError, ValueError):
            target_season = 1
        target_episodes = set()
        for value in resource.get("target_episodes") or []:
            try:
                episode = int(value)
            except (TypeError, ValueError):
                continue
            if episode > 0:
                target_episodes.add(episode)
        remark_episodes = self._resource_preview_episodes(
            resource, target_season
        )
        if (
                resource.get("preview_episodes_authoritative")
                and target_episodes
                and remark_episodes
                and not (target_episodes & remark_episodes)
        ):
            prefix = f"{log_prefix} " if log_prefix else ""
            logger.debug(
                f"{prefix}{source.upper()} 预览已明确不覆盖当前缺集，"
                f"跳过详情预览与解锁：resource_ref={resource_ref}"
            )
            return ""
        try:
            unlock_points = int(resource.get("unlock_points") or 0)
        except (TypeError, ValueError):
            unlock_points = 0
        prefix = f"{log_prefix} " if log_prefix else ""
        resource_title = str(resource.get("title") or "").strip()
        if not (
                search_handler.supports(
                    source, SearchCapability.RESOURCE_UNLOCK
                )
                and search_handler.supports(
            source, SearchCapability.POINT_BUDGET
        )
        ):
            logger.debug(
                f"{prefix}跳过 {source.upper()} 资源 {resource_title}："
                "渠道未声明资源解锁和积分预算能力"
            )
            return ""
        has_budget = search_handler.has_unlock_budget(
            source, unlock_points
        )
        source_label = search_handler.source_name(source)
        if not has_budget:
            logger.debug(
                f"{prefix}跳过 {source_label} 资源 {resource_title}："
                f"需要 {unlock_points} 积分，当前预算不足"
            )
            return ""
        action_label = "获取免费资源链接" if unlock_points <= 0 else "消耗积分解锁"
        media_page_url = str(resource.get("media_page_url") or "").strip()
        media_page_suffix = f"，媒体页：{media_page_url}" if media_page_url else ""
        logger.info(
            f"{prefix}遇到尚未取得链接的 {source_label} 资源 {resource_title} "
            f"(resource_ref: {resource_ref})，尝试{action_label}{media_page_suffix}"
        )
        unlocked = search_handler.unlock_resource(
            source, resource, search_label=search_label
        )
        if support.stop_requested() or not unlocked:
            if not support.stop_requested():
                logger.error(
                    f"{prefix}未能取得 {source_label} 资源链接：{resource_title}"
                )
            return ""
        return self._expand_resource_urls(
            resources, resource_index, resource, unlocked
        )

    def _record_skip_candidate(
            self,
            kind: str,
            share_url: str,
            reason: str = "",
            resource_label: str = "",
            resource_title: str = "",
            season: Any = None,
            episode: Any = None,
    ) -> None:
        """记录被跳过的候选资源；统计缺失或异常时静默忽略，绝不影响转存主流程。"""
        try:
            collector = self._support.skip_stats
            if collector is None:
                return
            resource_type = resource_type_from_url(share_url)
            provider = (
                resource_type_name(resource_type, "")
                if resource_type
                else str(resource_label or "").strip()
            ) or "未知来源"
            collector.record(
                kind,
                provider,
                reason=reason,
                reference=self._support.resource_log_reference(share_url),
                resource_title=resource_title,
                season=season,
                episode=episode,
            )
        except Exception:  # noqa: BLE001 - 统计失败不得影响转存主流程
            return

    def _validate_resource_url(
            self,
            share_url: str,
            resource_label: str = "分享链接",
            log_prefix: str = "",
            resource_title: str = "",
    ) -> bool:
        """使用对应 Provider 的统一能力校验资源链接。"""
        support = self._support
        provider = self._resource_provider_for_url(share_url)
        share_service = (
            provider.require(CloudDriveCapability.SHARE_TRANSFER)
            if provider else support.share_transfer
        )
        if not share_service:
            return False
        status = support.timed_call(
            "share_validation", share_service.check_share_status, share_url
        )
        if status.is_valid:
            return True
        prefix = f"{log_prefix} " if log_prefix else ""
        logger.debug(
            f"{prefix}{resource_label}无效："
            f"{support.resource_log_reference(share_url)}，原因：{status.status_text}"
        )
        self._record_skip_candidate(
            SkipStatsCollector.KIND_INVALID,
            share_url,
            reason=status.status_text,
            resource_label=resource_label,
            resource_title=resource_title,
        )
        return False

    @staticmethod
    def _explicit_selection_values(
            resource: Optional[Dict[str, Any]],
    ) -> Tuple[List[str], List[str]]:
        """读取资源上用户显式勾选的文件标识（预览面板单个/批量转存）。"""
        if not isinstance(resource, dict):
            return [], []
        raw_ids = resource.get("target_file_ids")
        raw_names = resource.get("target_file_names")
        ids = [
            str(value).strip()
            for value in (raw_ids if isinstance(raw_ids, (list, tuple, set)) else [])
            if str(value or "").strip()
        ]
        names = [
            str(value).strip()
            for value in (raw_names if isinstance(raw_names, (list, tuple, set)) else [])
            if str(value or "").strip()
        ]
        return ids, names

    @staticmethod
    def _filter_files_by_explicit_selection(
            files: List[Dict[str, Any]],
            target_file_ids: Optional[List[str]] = None,
            target_file_names: Optional[List[str]] = None,
            log_prefix: str = "",
    ) -> List[Dict[str, Any]]:
        """把分享文件收敛到用户显式选中的条目，未命中时回退原始列表。"""
        selected_ids = {
            str(value).strip()
            for value in (target_file_ids or [])
            if str(value or "").strip()
        }
        selected_names = {
            str(value).strip().casefold()
            for value in (target_file_names or [])
            if str(value or "").strip()
        }
        if not selected_ids and not selected_names:
            return files
        selected: List[Dict[str, Any]] = []
        for item in files:
            file_id = str(
                item.get("id") or item.get("file_id") or item.get("fid") or ""
            ).strip()
            if file_id and file_id in selected_ids:
                selected.append(item)
                continue
            relative = str(
                item.get("relative_path") or item.get("parent_path") or ""
            ).strip()
            name = str(item.get("name") or "").strip()
            segments = {
                segment.strip().casefold()
                for segment in f"{relative}/{name}".split("/")
                if segment.strip()
            }
            if name.casefold() in selected_names or segments & selected_names:
                selected.append(item)
        if not selected:
            logger.warning(
                f"{log_prefix + ' ' if log_prefix else ''}显式选择的文件未在分享中找到，"
                f"回退为全部候选：ids={sorted(selected_ids)} names={sorted(selected_names)}"
            )
            return files
        logger.info(
            f"{log_prefix + ' ' if log_prefix else ''}已按用户选择收敛候选文件："
            f"{len(selected)}/{len(files)}"
        )
        return selected

    def _validated_resource_files(
            self,
            share_url: str,
            resource_title: str = "",
            target_season: Optional[int] = None,
            log_prefix: str = "",
            target_file_ids: Optional[List[str]] = None,
            target_file_names: Optional[List[str]] = None,
            recognition_work_id: Optional[int] = None,
            recognition_season: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        """校验分享并读取文件列表，供电影、剧集和洗版共同使用。"""
        support = self._support
        share_url = canonicalize_share_url(share_url)
        if self._is_cloud_resource_url(share_url):
            files = self._list_cloud_resource_files(
                self._cloud_resource_path(share_url),
                self._cloud_resource_provider_key(share_url),
            )
            files = list(MediaFileParser.iter_files(files))
            if not files:
                logger.debug(f"所选网盘路径没有可处理文件：{self._cloud_resource_path(share_url)}")
            return files
        if resource_title:
            skip_reason = non_video_reason(resource_title)
            if skip_reason:
                logger.debug(f"跳过候选：{skip_reason} - {resource_title}")
                self._record_skip_candidate(
                    SkipStatsCollector.KIND_MISMATCH,
                    share_url,
                    reason=skip_reason,
                    resource_label=resource_title,
                    resource_title=resource_title,
                )
                return []
        if mismatch_seen(share_url, resource_title):
            logger.debug(
                f"跳过候选：24h 内已判定标题不符 - {resource_title or support.resource_log_reference(share_url)}"
            )
            return []
        if not self._validate_resource_url(
                share_url,
                resource_label="分享链接",
                log_prefix=log_prefix,
                resource_title=resource_title,
        ):
            return []
        kwargs = {}
        if target_season is not None:
            kwargs["target_season"] = target_season
        if log_prefix:
            kwargs["log_prefix"] = log_prefix
        provider = self._resource_provider_for_url(share_url)
        share_service = (
            provider.require(CloudDriveCapability.SHARE_TRANSFER)
            if provider else support.share_transfer
        )
        if not share_service:
            return []
        try:
            files = support.timed_call(
                "share_listing",
                share_service.list_share_files,
                share_url,
                **kwargs,
            ) or []
        except Exception as err:  # noqa: BLE001
            prefix = f"{log_prefix} " if log_prefix else ""
            logger.warning(
                f"{prefix}读取分享文件列表失败：{support.resource_log_reference(share_url)}，原因：{err}"
            )
            self._record_skip_candidate(
                SkipStatsCollector.KIND_INVALID,
                share_url,
                reason=f"读取分享失败：{err}",
                resource_label="分享链接",
                resource_title=resource_title,
            )
            return []
        files = list(MediaFileParser.iter_files(files))
        if not files:
            label = resource_title or support.resource_log_reference(share_url)
            logger.debug(
                f"{log_prefix + ' ' if log_prefix else ''}分享链接无内容：{label}"
            )
            self._record_skip_candidate(
                SkipStatsCollector.KIND_EMPTY,
                share_url,
                reason="无可用文件",
                resource_label="分享链接",
                resource_title=resource_title,
            )
            return files
        files = self._drop_undersized_media(
            files,
            log_prefix=log_prefix,
            resource_title=resource_title,
        )
        if not files:
            label = resource_title or support.resource_log_reference(share_url)
            logger.info(
                f"{log_prefix + ' ' if log_prefix else ''}"
                f"分享链接内视频体积全部异常，跳过：{label}"
            )
            self._record_skip_candidate(
                SkipStatsCollector.KIND_INVALID,
                share_url,
                reason="视频体积异常（疑似预告/花絮/假种）",
                resource_label="分享链接",
                resource_title=resource_title,
            )
            return files
        files = self._apply_share_recognition(
            files,
            resource_title=resource_title,
            work_id=recognition_work_id,
            season=recognition_season,
            explicit_selection=bool(target_file_ids or target_file_names),
            log_prefix=log_prefix,
        )
        if not files:
            return files
        return self._filter_files_by_explicit_selection(
            files,
            target_file_ids,
            target_file_names,
            log_prefix=log_prefix,
        )

    def _drop_undersized_media(
            self,
            files: List[Dict[str, Any]],
            log_prefix: str = "",
            resource_title: str = "",
    ) -> List[Dict[str, Any]]:
        """丢弃体积明显不足的视频文件（字幕/NFO/图片等非视频一律保留）。

        体积未知（``size <= 0``）时不做判断，避免误伤不返回大小的驱动。
        """
        from ...utils.organize_plan import is_video

        kept: List[Dict[str, Any]] = []
        dropped: List[str] = []
        for item in files or []:
            if not isinstance(item, dict) or item.get("is_dir"):
                kept.append(item)
                continue
            name = str(item.get("name") or item.get("file_name") or "")
            size = int(item.get("size") or item.get("file_size") or 0)
            if size > 0 and is_video(name) and size < self.MIN_EPISODE_BYTES:
                dropped.append(f"{name}({size / 1024 / 1024:.1f}MB)")
                continue
            kept.append(item)
        if dropped:
            prefix = f"{log_prefix} " if log_prefix else ""
            logger.warning(
                f"{prefix}丢弃 {len(dropped)} 个体积异常的视频文件"
                f"（<{self.MIN_EPISODE_BYTES // 1024 // 1024}MB）："
                f"{'、'.join(dropped[:3])}{' 等' if len(dropped) > 3 else ''}"
                f" - {resource_title or '分享链接'}"
            )
        return kept

    def _apply_share_recognition(
            self,
            files: List[Dict[str, Any]],
            resource_title: str = "",
            work_id: Optional[int] = None,
            season: Optional[int] = None,
            explicit_selection: bool = False,
            log_prefix: str = "",
    ) -> List[Dict[str, Any]]:
        """按识别计划收敛文件（M2-4）。

        只接管「剧集 + 有 TMDB 身份 + 知道季号 + 用户没手选文件」这一种情况；
        任何异常只记 debug，原样返回（识别层不许成为新的失败点）。
        """
        prefix = f"{log_prefix} " if log_prefix else ""
        try:
            from ...utils.share_identity import plan_for_share
            from ...utils.share_scan import (
                filter_by_plan,
                normalize_entries,
                plan_action,
                recognition_mode,
                summarize,
            )

            if recognition_mode(work_id, season, explicit_selection) != "plan":
                return files
            entries = normalize_entries(files)
            if not entries:
                return files
            plan = plan_for_share(entries, work_id=work_id, season=season)
            stats = summarize(entries)
            label = (resource_title or "")[:40]
            if plan_action(plan) == "block":
                logger.info(
                    f"{prefix}识别计划[{plan['status']}:{plan['reason']}] 不转存"
                    f"（文件 {stats['files']}，主版本 {plan.get('group') or '-'}）"
                    f" - {label}"
                )
                return []
            selected = filter_by_plan(files, plan)
            if not selected:
                logger.warning(
                    f"{prefix}识别计划选中 0 个文件（路径映射失败），保守回退整包"
                    f" - {label}"
                )
                return files
            dropped = len(files) - len(selected)
            logger.info(
                f"{prefix}识别计划[ready] 转 {len(selected)} 个 / 丢 {dropped} 个"
                f"（文件 {stats['files']}，主版本 {plan.get('group') or '-'}"
                f"{'，含补齐' if plan.get('mixed_quality') else ''}） - {label}"
            )
            return selected
        except Exception:  # noqa: BLE001 - 识别层不许影响主流程
            logger.debug("识别计划失败（回退现有管线）", exc_info=True)
            return files

    def preview_resource_files(self, share_url: str) -> List[Dict[str, Any]]:
        """只读校验分享链接并列举媒体文件，供无订阅入口识别内容。"""
        return self._validated_resource_files(
            share_url,
            resource_title="Telegram 分享链接",
            log_prefix="快速识别",
        )

    @staticmethod
    def _supported_resource_type(
            resource: Dict[str, Any], share_url: str
    ) -> str:
        """识别候选资源类型：先取显式声明，再按域名匹配（规则见 search.types）。"""
        resource_type = normalize_resource_type(
            resource.get("resource_type") or resource.get("pan_type") or ""
        )
        if resource_type:
            return resource_type
        normalized_url = str(share_url).strip().lower()
        if normalized_url.startswith("cloud://"):
            return "cloud"
        if normalized_url.startswith("ed2k://"):
            return "ed2k"
        if normalized_url.startswith("magnet:?"):
            return "magnet"
        # 历史行为：无法识别来源的候选按 115 分享处理。
        return resource_type_from_url(normalized_url) or "115"

    def _is_cross_drive_resource(
            self, resource: Dict[str, Any], share_url: str = ""
    ) -> bool:
        """判断候选是否必须经过跨盘下载上传。"""
        support = self._support
        if not support.cloud_drive:
            return False
        actual_url = str(share_url or resource.get("url") or "").strip()
        if self._supported_resource_type(resource, share_url) == "cloud":
            return not self._is_direct_cloud_resource_url(actual_url)
        if actual_url and not support._is_offline_url(actual_url):
            source = self._resource_provider_for_url(actual_url)
            if source:
                return source.key != support.cloud_drive.key
        resource_type = self._supported_resource_type(resource, actual_url)
        return not support.cloud_drive.supports_resource_type(
            normalize_resource_type(resource_type)
        )

    def _normalize_candidate_resource_type(self, resource: Dict[str, Any]) -> str:
        """获取并规范化候选资源的类型键（与 resource_type_order 配置保持一致）。"""
        rtype = normalize_resource_type(
            resource.get("resource_type") or resource.get("pan_type") or ""
        )
        if rtype in CANDIDATE_RESOURCE_TYPES:
            return rtype
        url = str(resource.get("url") or "").strip()
        if url:
            if self._support._is_ed2k_url(url):
                return "ed2k"
            if self._support._is_magnet_url(url):
                return "magnet"
            if self._support._is_offline_url(url):
                return "ed2k"
            detected = self._supported_resource_type(resource, url)
            if detected:
                return detected.lower()
        return rtype or "unknown"

    def _build_transfer_resource_batches(
            self,
            sources: List[str],
            source_results: Mapping[str, List[Dict[str, Any]]],
    ) -> List[Tuple[str, List[Dict[str, Any]], bool]]:
        """严格按用户配置的资源类型优先级（resource_type_order）组织并发搜索候选批次。

        先按资源类型优先级全局排序，同类型按搜索源优先级组织；跨盘转存批次置于最后。
        """
        support = self._support
        search_handler = support.search_handler
        configured_types = list(
            getattr(search_handler, "_resource_type_order_config", None) or []
        )
        if not configured_types and support.cloud_drive:
            configured_types = [support.cloud_drive.key.lower(), "ed2k", "magnet"]

        direct_by_type: Dict[str, Dict[str, List[Dict[str, Any]]]] = {}
        cross_by_source: Dict[str, List[Dict[str, Any]]] = {}
        total_direct_count = 0
        total_cross_count = 0

        for source in sources or []:
            for resource in source_results.get(source) or []:
                if self._is_cross_drive_resource(resource):
                    cross_by_source.setdefault(source, []).append(resource)
                    total_cross_count += 1
                else:
                    rtype = self._normalize_candidate_resource_type(resource)
                    direct_by_type.setdefault(rtype, {}).setdefault(source, []).append(resource)
                    total_direct_count += 1

        ordered_batches: List[Tuple[str, List[Dict[str, Any]], bool]] = []
        ordered_type_keys = [t for t in configured_types if t in direct_by_type]
        remaining_type_keys = [t for t in direct_by_type if t not in configured_types]

        for rtype in ordered_type_keys + remaining_type_keys:
            sources_map = direct_by_type[rtype]
            for source in sources or []:
                items = sources_map.get(source)
                if items:
                    ordered_batches.append((source, items, False))

        for source in sources or []:
            items = cross_by_source.get(source)
            if items:
                ordered_batches.append((source, items, True))

        if total_direct_count or total_cross_count:
            type_summary = " > ".join(ordered_type_keys + remaining_type_keys)
            logger.debug(
                f"并发搜索候选：分享 {total_direct_count} 个（{type_summary}），"
                f"跨盘 {total_cross_count} 个（最后处理）"
            )
        return ordered_batches

    def _resource_provider_for_url(
            self, share_url: str
    ) -> Optional[CloudDriveProvider]:
        support = self._support
        registry = support.cloud_drive_registry
        if not registry:
            return support.cloud_drive
        key = self._supported_resource_type({}, share_url)
        if key == "cloud":
            source_key = self._cloud_resource_provider_key(share_url)
            if source_key and registry:
                try:
                    return registry.get(source_key)
                except KeyError:
                    return None
            return support.cloud_drive
        try:
            return registry.get(normalize_resource_type(key))
        except KeyError:
            return support.cloud_drive if key == "115" else None

    @staticmethod
    def _normalize_cross_transfer_media_type(value: Any) -> str:
        normalized = str(getattr(value, "name", value) or "").strip().lower()
        return {
            "电影": "movie",
            "电视剧": "tv",
            "mediatype.movie": "movie",
            "mediatype.tv": "tv",
        }.get(normalized, normalized)

    @staticmethod
    def _cloud_file_from_dict(item: Dict[str, Any]) -> CloudFile:
        existing = item.get("_cloud_file")
        if isinstance(existing, CloudFile):
            return existing
        return CloudFile(
            id=str(item.get("id") or ""),
            name=str(item.get("name") or ""),
            is_directory=False,
            size=int(item.get("size") or 0),
            sha1=str(item.get("sha1") or ""),
            md5=str(item.get("md5") or ""),
            native=item,
        )

    def _is_supported_resource(
            self, resource: Dict[str, Any], share_url: str
    ) -> bool:
        support = self._support
        if not support.cloud_drive:
            return False
        resource_type = self._supported_resource_type(resource, share_url)
        if resource_type == "cloud":
            source = self._resource_provider_for_url(share_url)
            if not source or not source.supports(CloudDriveCapability.DIRECTORY_READ):
                return False
            if self._is_direct_cloud_resource_url(share_url):
                return all(
                    support.cloud_drive.supports(capability)
                    for capability in (
                        CloudDriveCapability.FILE_QUERY,
                        CloudDriveCapability.FILE_MUTATION,
                    )
                )
            return bool(
                support.cross_transfer_enabled
                and source.supports(CloudDriveCapability.FILE_QUERY)
                and source.supports(CloudDriveCapability.FILE_DOWNLOAD)
                and support.cloud_drive.supports(CloudDriveCapability.LOCAL_UPLOAD)
                and support.cloud_drive.supports(CloudDriveCapability.FILE_QUERY)
            )
        is_manual_override = bool(
            resource.get("source") == "manual"
            or resource.get("is_cross")
            or resource.get("_manual")
        )
        if not support.cloud_drive.supports_resource_type(resource_type):
            if not support.cross_transfer_enabled and not is_manual_override:
                return False
            source = self._resource_provider_for_url(share_url)
            if not source or not source.supports(
                    CloudDriveCapability.SHARE_TRANSFER
            ):
                return False
            if not source.supports(CloudDriveCapability.FILE_QUERY):
                return False
            if not source.supports(CloudDriveCapability.FILE_DOWNLOAD):
                return False
            if not support.cloud_drive.supports(CloudDriveCapability.LOCAL_UPLOAD):
                return False
            if not support.cloud_drive.supports(CloudDriveCapability.FILE_QUERY):
                return False
        if resource_type in {"ed2k", "magnet"}:
            return support.offline_download is not None
        source = self._resource_provider_for_url(share_url)
        return bool(
            source and source.supports(CloudDriveCapability.SHARE_TRANSFER)
        )


# ----------------------------------------------------------------------
# 瘦组件 4：媒体命名、目标分类路径与网盘扫描
# （原 handlers/sync/naming.py 的落盘链最小子集）
# ----------------------------------------------------------------------

#: MP 文件名识别能解析的 TMDB 标记：{tmdb-123}、[tmdb-123]、{tmdbid-123} 等。
_TMDB_TAG_RE = re.compile(r"[\[{]tmdb(?:id)?-\d+[\]}]", re.IGNORECASE)
#: 标题后紧跟的年份，如“ (2026)”；标记插在年份后面。
_YEAR_SUFFIX_RE = re.compile(r" \((\d{4})\)")


def _with_tmdb_tag(file_name: str, mediainfo: MediaInfo) -> str:
    """目标文件名里加上 ``{tmdb-<id>}`` 标记，供 MP 识别用。"""
    tmdb_id = getattr(mediainfo, "tmdb_id", None)
    try:
        tmdb_number = int(tmdb_id) if tmdb_id is not None else 0
    except (TypeError, ValueError):
        return file_name
    if tmdb_number <= 0:
        return file_name
    if _TMDB_TAG_RE.search(file_name):
        return file_name
    title = str(getattr(mediainfo, "title", "") or "").strip()
    if not title or not file_name.startswith(title):
        return file_name
    rest = file_name[len(title):]
    year_match = _YEAR_SUFFIX_RE.match(rest)
    if year_match:
        head = title + year_match.group(0)
        rest = rest[len(year_match.group(0)):]
    else:
        head = title
    return f"{head} {{tmdb-{tmdb_number}}}{rest}"


class LandingNaming:
    """负责媒体分类根目录、重命名路径生成以及网盘资源目录扫描（瘦版）。

    不含的部分：本地资源目录扫描（``_get_local_resource_files`` /
    ``_scan_local_resource_episodes``，无调用方）。
    """

    def __init__(self, support: LandingSupport):
        self._support = support

    def _platform_classified_root(
            self,
            root_path: str,
            subscribe,
            mediainfo: MediaInfo,
    ) -> Optional[Path]:
        """缓存分类根目录，避免逐集重复执行相同目录规则。"""
        support = self._support
        media_source, media_id = media_identity(mediainfo)
        type_folder = self._type_folder_name(mediainfo)
        key = (
            str(root_path),
            type_folder,
            media_source,
            media_id,
            getattr(mediainfo, "tmdb_id", None),
            getattr(mediainfo, "title", None),
            getattr(mediainfo, "year", None),
            getattr(mediainfo, "type", None),
            getattr(mediainfo, "category", None),
            getattr(subscribe, "id", None),
            getattr(subscribe, "media_category", None),
        )
        cache_key = normalize_platform_cache_key(key)
        platform_root_lock = support._platform_root_lock
        platform_root_cache = support._platform_root_cache

        if platform_root_lock and platform_root_cache and cache_key in platform_root_cache:
            return platform_root_cache.get(cache_key)

        category_name = self._resolve_classification_category(subscribe, mediainfo)
        if category_name:
            if not getattr(mediainfo, "category", None):
                mediainfo.category = category_name
            if not getattr(mediainfo, "library_category", None):
                mediainfo.library_category = category_name

        directory = DirectoryHelper().get_dir(media=mediainfo, include_unsorted=False) if DirectoryHelper else None
        resolved = None
        if directory:
            updates = {"library_path": root_path}
            if hasattr(directory, "model_copy"):
                target_directory = directory.model_copy(deep=True, update=updates)
            else:
                target_directory = directory.copy(deep=True, update=updates)
            classified_root = TransHandler().get_dest_dir(
                mediainfo=mediainfo,
                target_dir=target_directory,
            )
            if classified_root:
                resolved = Path(classified_root)
                if getattr(target_directory, "library_category_folder", True) and category_name:
                    resolved_posix = resolved.as_posix().rstrip("/")
                    cat_posix = category_name.strip("/")
                    if not resolved_posix.endswith(cat_posix):
                        resolved = resolved / cat_posix
        if resolved is None:
            media_type_value = getattr(
                getattr(mediainfo, "type", None), "value", None
            )
            if media_type_value in {
                MediaType.MOVIE.value,
                MediaType.TV.value,
            }:
                resolved = Path(str(root_path or "/"))
                if not type_folder:
                    resolved = resolved / media_type_value
                if category_name:
                    resolved = resolved / category_name.strip("/")

        if resolved is not None:
            resolved = self._with_type_folder(resolved, root_path, type_folder)

        if platform_root_lock and platform_root_cache:
            with platform_root_lock:
                platform_root_cache.set(cache_key, resolved)
        return resolved

    def _type_folder_name(self, mediainfo: MediaInfo) -> str:
        """按媒体类型返回媒体库一级目录名；未启用该功能或类型未知时返回空串。"""
        support = self._support
        if not support.type_folder_enabled:
            return ""
        media_type = getattr(mediainfo, "type", None)
        if media_type == MediaType.MOVIE:
            name = support.type_folder_movie
        elif media_type == MediaType.TV:
            name = support.type_folder_tv
        else:
            return ""
        return str(name or "").strip().strip("/")

    @staticmethod
    def _with_type_folder(resolved: Path, root_path: str, type_folder: str) -> Path:
        """在媒体库根目录下插入媒体类型一级目录，重复调用保持幂等。"""
        if not type_folder:
            return resolved
        base = Path(str(root_path or "/"))
        try:
            relative = resolved.relative_to(base)
        except ValueError:
            return resolved
        if relative.parts and relative.parts[0] == type_folder:
            return resolved
        return base / type_folder / relative

    def _platform_rename_path(
            self,
            root_path: str,
            subscribe,
            mediainfo: MediaInfo,
            source_name: str,
            season: int = None,
            episode: int = None,
    ) -> Optional[Path]:
        """使用当前分类目录和重命名模板生成完整目标路径。"""
        effective_media = self._effective_mediainfo(subscribe, mediainfo)
        classified_root = self._platform_classified_root(
            root_path, subscribe, effective_media
        )
        if not classified_root:
            return None
        custom_words_list = None
        if subscribe and getattr(subscribe, "custom_words", None):
            cw = subscribe.custom_words
            custom_words_list = [w for w in (cw.split("\n") if isinstance(cw, str) else list(cw)) if w.strip()]
        meta = MetaInfo(source_name, custom_words=custom_words_list)
        meta.type = effective_media.type
        meta.year = getattr(subscribe, "year", None) or effective_media.year
        if season is not None:
            meta.begin_season = season
        if episode is not None:
            if hasattr(meta, "set_episode"):
                meta.set_episode(episode)
            else:
                meta.begin_episode = episode
        relative_name = FileManagerModule.recommend_name(meta, effective_media)
        if not relative_name:
            clean_title = effective_media.title or getattr(subscribe, "name", "") or "Unknown"
            clean_year = getattr(subscribe, "year", None) or effective_media.year or ""
            year_part = f" ({clean_year})" if clean_year else ""
            source_suffix = Path(source_name).suffix or ".mp4"
            if effective_media.type == MediaType.TV:
                s_num = normalize_season(season)
                e_num = max(1, int(episode or 1))
                relative_name = f"{clean_title}{year_part}/Season {s_num}/{clean_title} - S{s_num:02d}E{e_num:02d}{source_suffix}"
            else:
                relative_name = f"{clean_title}{year_part}/{clean_title}{year_part}{source_suffix}"
        # 文件名里带上 {tmdb-<id>} 标记：MP 识别直接用该 id，不靠标题猜
        # 多版本；只改文件名部分，目录部分不动。
        relative_path = Path(relative_name)
        tagged_name = _with_tmdb_tag(relative_path.name, effective_media)
        if tagged_name != relative_path.name:
            relative_path = relative_path.with_name(tagged_name)
        return classified_root / relative_path

    def _platform_target_file(
            self,
            root_path: str,
            subscribe,
            mediainfo: MediaInfo,
            source_name: str,
            season: int = None,
            episode: int = None,
    ) -> Optional[Path]:
        """生成平台目标文件路径。"""
        return self._platform_rename_path(
            root_path, subscribe, mediainfo, source_name, season, episode
        )

    def _platform_target(
            self,
            root_path: str,
            subscribe,
            mediainfo: MediaInfo,
            source_name: str,
            season: int = None,
            episode: int = None,
    ) -> Tuple[str, str]:
        """生成平台分类后的目标目录和规范文件名。"""
        full_path = self._platform_target_file(
            root_path, subscribe, mediainfo, source_name, season, episode
        )
        if not full_path:
            return "", ""
        parent_posix = full_path.parent.as_posix()
        if not parent_posix.startswith("/"):
            parent_posix = "/" + parent_posix.lstrip("/")
        return parent_posix, full_path.name

    @classmethod
    def _match_category_from_yaml(cls, mediainfo: MediaInfo) -> str:
        """从 /config/category.yaml 读取并匹配分类规则兜底。"""
        yaml_path = Path("/config/category.yaml")
        if not yaml_path.exists():
            return ""
        try:
            import yaml
            with open(yaml_path, "r", encoding="utf-8") as f:
                data = yaml.safe_load(f)
        except Exception:  # noqa: BLE001
            return ""
        if not isinstance(data, dict):
            return ""

        media_type = getattr(mediainfo, "type", None)
        type_key = "tv" if media_type == MediaType.TV else ("movie" if media_type == MediaType.MOVIE else None)
        if not type_key or type_key not in data:
            return ""

        type_rules = data.get(type_key) or {}
        if not isinstance(type_rules, dict):
            return ""

        origin_countries = [str(c).strip().upper() for c in (getattr(mediainfo, "origin_country", None) or [])]
        prod_countries = [str(c).strip().upper() for c in (getattr(mediainfo, "production_countries", None) or [])]
        all_countries = set(origin_countries + prod_countries)

        original_language = str(getattr(mediainfo, "original_language", "") or "").strip().lower()

        genre_ids = {str(gid) for gid in (getattr(mediainfo, "genre_ids", None) or [])}
        for g in getattr(mediainfo, "genres", None) or []:
            if isinstance(g, dict) and g.get("id"):
                genre_ids.add(str(g["id"]))

        for cat_name, conditions in type_rules.items():
            if not conditions:
                return str(cat_name).strip()
            if not isinstance(conditions, dict):
                continue
            matched = True
            if "genre_ids" in conditions:
                expected_genres = {str(item).strip() for item in str(conditions["genre_ids"]).split(",") if
                                   item.strip()}
                if not (genre_ids & expected_genres):
                    matched = False
            country_cond = conditions.get("origin_country") or conditions.get("production_countries")
            if country_cond and matched:
                expected_countries = {str(item).strip().upper() for item in str(country_cond).split(",") if
                                      item.strip()}
                if not (all_countries & expected_countries):
                    matched = False
            if "original_language" in conditions and matched:
                expected_langs = {str(item).strip().lower() for item in str(conditions["original_language"]).split(",")
                                  if item.strip()}
                if original_language not in expected_langs:
                    matched = False
            if matched:
                return str(cat_name).strip()
        return ""

    @classmethod
    def _resolve_classification_category(
            cls,
            subscribe,
            mediainfo: MediaInfo,
    ) -> str:
        """多级解析当前媒体的二级分类：订阅显式分类 → 媒体已有分类 →
        宿主统一分类服务 → 宿主门面 → /config/category.yaml 兜底。"""
        sub_cat = getattr(subscribe, "media_category", None) or getattr(subscribe, "media_category_id", None)
        if sub_cat and str(sub_cat).strip():
            return str(sub_cat).strip()

        invalid_categories = {"电影", "电视剧", "tv", "movie", "未知", "default", "none"}
        for attr in ("library_category", "category"):
            val = getattr(mediainfo, attr, None)
            if val and str(val).strip() and str(val).strip().lower() not in invalid_categories:
                return str(val).strip()

        if classify_media:
            try:
                classified = classify_media(mediainfo)
                for attr in ("library_category", "category"):
                    val = getattr(classified, attr, None)
                    if val and str(val).strip() and str(val).strip().lower() not in invalid_categories:
                        return str(val).strip()
            except Exception:  # noqa: BLE001
                logger.debug("_resolve_classification_category 分支忽略异常", exc_info=True)

        if CategoryHelper:
            try:
                cat_helper = CategoryHelper()
                tmdb_info = getattr(mediainfo, "tmdb_info", None)
                if not tmdb_info and hasattr(mediainfo, "to_dict"):
                    try:
                        tmdb_info = mediainfo.to_dict()
                    except Exception:  # noqa: BLE001
                        tmdb_info = None
                if tmdb_info and isinstance(tmdb_info, dict):
                    media_type = getattr(mediainfo, "type", None)
                    cat = ""
                    if media_type == MediaType.TV:
                        cat = cat_helper.get_tv_category(tmdb_info)
                    elif media_type == MediaType.MOVIE:
                        cat = cat_helper.get_movie_category(tmdb_info)
                    if cat and str(cat).strip() and str(cat).strip().lower() not in invalid_categories:
                        return str(cat).strip()
            except Exception:  # noqa: BLE001
                logger.debug("_resolve_classification_category 分支忽略异常", exc_info=True)

        cat_from_yaml = cls._match_category_from_yaml(mediainfo)
        if cat_from_yaml and cat_from_yaml.lower() not in invalid_categories:
            return cat_from_yaml

        return ""

    @classmethod
    def _enrich_mediainfo_with_subscribe(
            cls, subscribe, mediainfo: MediaInfo
    ) -> MediaInfo:
        """用订阅卡片的展示信息覆盖媒体副本（标题/年份/分类）。"""
        subscribe_title = str(getattr(subscribe, "name", "") or "").strip()
        if subscribe_title:
            mediainfo.title = subscribe_title
        subscribe_year = getattr(subscribe, "year", None)
        if subscribe_year:
            mediainfo.year = subscribe_year

        cat = cls._resolve_classification_category(subscribe, mediainfo)
        if cat:
            mediainfo.category = cat
            mediainfo.library_category = cat
            if classify_media and getattr(mediainfo, "classification", None) is None:
                try:
                    c = classify_media(mediainfo)
                    if getattr(c, "classification", None) is not None:
                        mediainfo.classification = c.classification
                except Exception:  # noqa: BLE001
                    logger.debug("_effective_mediainfo 分支忽略异常", exc_info=True)
        return mediainfo

    @classmethod
    def _effective_mediainfo(cls, subscribe, mediainfo: MediaInfo) -> MediaInfo:
        """使用订阅卡片的展示信息与平台分类生成整理专用媒体副本。"""
        return resolve_effective_mediainfo(
            mediainfo=mediainfo,
            subscribe=subscribe,
            enrich=cls._enrich_mediainfo_with_subscribe,
        )

    def _resolve_resource_season_dir(
            self,
            resource_root: str,
            subscribe,
            mediainfo: MediaInfo,
            season: int
    ) -> Optional[Path]:
        """使用平台的目录分类和命名规则生成媒体季目录。"""
        if not resource_root or not mediainfo:
            return None

        media_type = getattr(getattr(mediainfo, "type", None), "value", None)
        media_source, media_id = media_identity(mediainfo)
        cache_key = (
            str(resource_root),
            media_type or str(getattr(mediainfo, "type", "") or ""),
            media_source,
            media_id,
            getattr(mediainfo, "tmdb_id", None),
            getattr(mediainfo, "title", None),
            getattr(mediainfo, "year", None),
            getattr(mediainfo, "category", None),
            getattr(subscribe, "id", None),
            getattr(subscribe, "name", None),
            getattr(subscribe, "year", None),
            getattr(subscribe, "media_category", None),
            int(season or 0),
        )
        platform_cache_key = normalize_platform_cache_key(cache_key)
        season_lock = self._support._resource_season_dir_lock
        season_cache = self._support._resource_season_dir_cache

        if season_lock and season_cache:
            with season_lock:
                if platform_cache_key in season_cache:
                    return season_cache.get(platform_cache_key)

        resolved = None
        try:
            rename_path = self._platform_rename_path(
                root_path=resource_root,
                subscribe=subscribe,
                mediainfo=mediainfo,
                source_name=getattr(subscribe, "name", None) or mediainfo.title,
                season=season,
                episode=1,
            )
            if rename_path:
                resolved = rename_path.parent
        except Exception as error:  # noqa: BLE001
            logger.debug(f"资源路径解析失败：{mediainfo.title_year}，{error}", exc_info=True)

        if season_lock and season_cache:
            with season_lock:
                season_cache.set(platform_cache_key, resolved)
        return resolved

    @staticmethod
    def _parse_resource_episode_names(
            file_names,
            season: int,
            start_episode: Optional[int] = None,
            total_episode: Optional[int] = None,
            subscribe: Any = None,
    ) -> Set[int]:
        """使用元数据解析器从文件名提取目标季集数，支持订阅卡片的自定义词与偏移规则。"""
        found_episodes = set()
        custom_words_list = None
        if subscribe and getattr(subscribe, "custom_words", None):
            cw = subscribe.custom_words
            custom_words_list = [w for w in (cw.split("\n") if isinstance(cw, str) else list(cw)) if w.strip()]

        for file_name in file_names:
            file_season, episodes = parse_season_episode(
                Path(str(file_name)).stem,
                custom_words_list,
                season=season,
            )
            if file_season != season:
                continue
            for episode in episodes:
                if start_episode is not None and episode < start_episode:
                    continue
                if total_episode and episode > total_episode:
                    continue
                found_episodes.add(int(episode))
        return found_episodes

    @staticmethod
    def _is_extra_clip(name: str) -> bool:
        """排除预告/花絮/样片这类同目录附属视频，避免误判为已有版本。"""
        stem = Path(str(name or "")).stem.lower()
        return any(
            word in stem
            for word in ("sample", "trailer", "preview", "花絮", "预告", "样片")
        )

    def _season_dir_files(
            self,
            subscribe,
            mediainfo: MediaInfo,
            season: int,
    ) -> Tuple[bool, str, List[Dict[str, Any]]]:
        """列出目标季目录里的正片文件，返回 ``(是否拿到实测数据, 目录路径, 文件条目)``。

        原 ``episode_dedup._season_dir_files`` 的最小版：**不走 6 小时 TTL
        的季目录快照**（旧链曾因此漏判重复落盘），每次现查；目录不存在
        按实测空目录处理（verified=True）。
        """
        cloud_media_root = self._support.cloud_media_root
        try:
            cloud_dir = self._resolve_resource_season_dir(
                cloud_media_root, subscribe, mediainfo, season
            )
        except Exception as error:  # noqa: BLE001
            logger.debug(f"判重季目录解析失败：{mediainfo.title_year}，{error}")
            return False, "", []
        if not cloud_dir:
            return False, "", []
        cloud_directories = self._support.cloud_directories
        if not cloud_directories:
            return False, "", []
        lookup = cloud_directories.resolve_directory(cloud_dir.as_posix())
        if not lookup.checked:
            return False, "", []
        if lookup.directory_id is None:
            # 目录确实不存在（而不是请求失败）：该季一盘皆无，按实测空目录处理
            return True, cloud_dir.as_posix(), []
        listing = cloud_directories.list_directory(lookup.directory_id)
        if not listing.checked:
            return False, "", []
        cloud_path = cloud_dir.as_posix()
        files: List[Dict[str, Any]] = []
        for item in listing.files:
            if getattr(item, "is_directory", False):
                continue
            name = str(getattr(item, "name", "") or "")
            if not MediaFileParser.is_video(name) or self._is_extra_clip(name):
                continue
            files.append({
                "file_id": str(getattr(item, "id", "") or ""),
                "file_name": name,
                "cloud_dir": cloud_path,
                "file_size": int(getattr(item, "size", 0) or 0),
            })
        return True, cloud_path, files

    def _scan_cloud_resource_episode_files(
            self,
            subscribe,
            mediainfo: MediaInfo,
            season: int,
            start_episode: int,
            total_episode: int,
    ) -> Tuple[bool, Dict[int, CloudFile], str]:
        """一次读取目标季目录，返回真实存在的逐集网盘文件。"""
        verified, cloud_path, files = self._season_dir_files(
            subscribe, mediainfo, season
        )
        if not verified:
            return False, {}, cloud_path
        episode_files: Dict[int, CloudFile] = {}
        upgrade_mode = self._support.upgrade_mode
        for item in files:
            name = str(item.get("file_name") or "")
            if not MediaFileParser.is_video(name):
                continue
            episodes = self._parse_resource_episode_names(
                [name], season, start_episode, total_episode, subscribe=subscribe
            )
            candidate = CloudFile(
                id=str(item.get("file_id") or ""),
                name=name,
                is_directory=False,
                size=int(item.get("file_size") or 0),
            )
            for episode in episodes:
                current = episode_files.get(episode)
                if not current:
                    episode_files[episode] = candidate
                    continue
                current_size = int(getattr(current, "size", 0) or 0)
                candidate_size = int(getattr(candidate, "size", 0) or 0)
                prefer_candidate = (
                    candidate_size < current_size
                    if upgrade_mode == "smallest"
                    else candidate_size > current_size
                )
                if prefer_candidate:
                    episode_files[episode] = candidate
        return True, episode_files, cloud_path

    def _cloud_drive_name(self) -> str:
        """当前目标网盘名称，未获取到时回退为通用称呼。"""
        return str(getattr(self._support.cloud_drive, "name", "") or "网盘")

    def _scan_cloud_resource_episodes(
            self,
            subscribe,
            mediainfo: MediaInfo,
            season: int,
            start_episode: int,
            total_episode: int,
    ) -> Tuple[bool, Set[int], str]:
        """扫描平台规则生成的网盘季目录；目录不存在时不创建。"""
        valid, episode_files, cloud_path = self._scan_cloud_resource_episode_files(
            subscribe=subscribe,
            mediainfo=mediainfo,
            season=season,
            start_episode=start_episode,
            total_episode=total_episode,
        )
        drive_name = self._cloud_drive_name()
        label = f"{drive_name}媒体路径 {cloud_path}" if cloud_path else f"{drive_name}媒体路径"
        return valid, set(episode_files), label

    def _find_cloud_movie_file(
            self,
            subscribe,
            mediainfo: MediaInfo,
    ) -> Optional[Tuple[str, str, CloudFile]]:
        """检查平台规则生成的网盘电影目录，不递归扫描其他路径。

        目录内任一视频文件即视为已有版本（不再要求文件名与模板一致），
        避免命名模板变更后同一电影被重复转存。
        """
        cloud_media_root = self._support.cloud_media_root
        try:
            cloud_dir, expected_name = self._platform_target(
                cloud_media_root,
                subscribe,
                mediainfo,
                f"{getattr(subscribe, 'name', None) or mediainfo.title}.mkv",
            )
        except Exception as error:  # noqa: BLE001
            logger.debug(
                f"{self._cloud_drive_name()}电影目标路径计算失败：{mediainfo.title_year}，{error}"
            )
            return None
        cloud_directories = self._support.cloud_directories
        if not cloud_directories:
            return None
        lookup = cloud_directories.resolve_directory(cloud_dir)
        if not lookup.checked or lookup.directory_id is None:
            return None
        expected_stem = Path(expected_name).stem
        listing = cloud_directories.list_directory(lookup.directory_id)
        if not listing.checked:
            return None
        fallback: Optional[Tuple[str, str, CloudFile]] = None
        for item in listing.files:
            if item.is_directory:
                continue
            name = item.name
            path = Path(name)
            if not MediaFileParser.is_video(name):
                continue
            if path.stem == expected_stem:
                return cloud_dir, name, item
            if fallback is None:
                fallback = (cloud_dir, name, item)
        return fallback

    @staticmethod
    def _summarize_share_episodes(
            files: List[dict], season: int, mediainfo: Optional[MediaInfo] = None
    ) -> Tuple[int, Set[int]]:
        """递归统计分享中的实际视频数量和目标季集数。"""
        video_count = 0
        episodes = set()
        unresolved: List[str] = []

        def walk(items: List[dict]):
            nonlocal video_count
            for item in items or []:
                if item.get("is_dir"):
                    walk(item.get("children") or [])
                    continue
                name = str(item.get("name") or "")
                if not MediaFileParser.is_video(name):
                    continue
                video_count += 1
                episode = FileMatcher.episode_from_file(item, season, mediainfo)
                if episode is not None:
                    episodes.add(episode)
                else:
                    unresolved.append(name)

        walk(files)
        if not episodes:
            episodes = rescue_tail_episodes_from_names(unresolved)
        elif unresolved:
            for name in unresolved:
                episode = episode_from_name(name, season)
                if episode is not None:
                    episodes.add(episode)
        return video_count, episodes

    @staticmethod
    def _format_episode_ranges(episodes: Set[int]) -> str:
        """把集数集合压缩为 E01-E03、E05 形式，优先使用平台工具。"""
        return format_episode_ranges(episodes)


# ----------------------------------------------------------------------
# 门面：给 LandingService 用的 SyncHandler 最小替身
# ----------------------------------------------------------------------

class LandingComponents:
    """只暴露落盘链用到的 SyncHandler 属性 surface。

    ``LandingService`` 之前经 ``self._sync_handler()`` 取这些属性；
    第 2 批起改从这里取，``handlers/sync/`` 删掉后落盘链不断。
    """

    def __init__(self, support: LandingSupport):
        self._support = support
        self.subscribe_flow = LandingSubscribeFlow(support)
        self.resource_transfer = LandingResourceTransfer(support)
        self.naming = LandingNaming(support)
        self.file_matching = LandingFileMatching(support)
        self.transfer_ops = _TransferOpsFacade()

    @property
    def _cloud_transfer_path(self) -> str:
        return self._support.cloud_transfer_path

    @property
    def _cloud_transfer_paths(self) -> Dict[str, str]:
        return self._support.cloud_transfer_paths

    @property
    def _cloud_drive(self) -> Any:
        return self._support.cloud_drive

    @property
    def _cross_transfer_manager(self) -> Any:
        return self._support.cross_transfer_manager

    @property
    def _share_transfer(self) -> Any:
        return self._support.share_transfer

    @property
    def _cross_transfer_media_types(self) -> Set[str]:
        return self._support.cross_transfer_media_types

    @property
    def _CLOUD_MEDIA_ROOT(self) -> str:
        return self._support.cloud_media_root

    @property
    def _subscribe_handler(self) -> Any:
        return self._support.subscribe_handler

    def _stop_requested(self) -> bool:
        return self._support.stop_requested()

    def _is_offline_url(self, url: str) -> bool:
        return self._support._is_offline_url(url)

    def _is_magnet_url(self, url: str) -> bool:
        return self._support._is_magnet_url(url)


def build_landing_components(plugin: Any) -> LandingComponents:
    """为指定插件实例建一套落盘支撑组件。"""
    return LandingComponents(LandingSupport(plugin))
