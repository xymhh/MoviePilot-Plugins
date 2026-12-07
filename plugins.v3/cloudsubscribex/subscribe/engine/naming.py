"""兼容转接：实现已在 P2 第 3 步搬到 library/，本模块只留重导出。

老 import 路径照常用；新代码请直接从 library import。
"""

from ...library.naming import (
    Any,
    CategoryHelper,
    CloudFile,
    Dict,
    DirectoryHelper,
    FileManagerModule,
    FileMatcher,
    List,
    MediaFileParser,
    MediaInfo,
    MediaType,
    MetaInfo,
    Optional,
    OwnerDelegator,
    Path,
    Set,
    SyncNamingService,
    TransHandler,
    Tuple,
    _KNOWN_TV_TYPE_FOLDERS,
    _TMDB_TAG_RE,
    classify_media,
    episode_from_name,
    format_episode_ranges,
    logger,
    media_identity,
    normalize_platform_cache_key,
    parse_season_episode,
    re,
    rescue_tail_episodes_from_names,
)
