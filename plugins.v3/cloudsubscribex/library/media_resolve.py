"""媒体识别收敛（v1.24.0 从 platform.py 与 organize.py 抽出）。

三处原来各写一份的识别逻辑：
* ``PlatformIntegrationService._recognize_subscribe_media``（按订阅对象识别），
* ``PlatformIntegrationService._recognize_agent_media``（按标题识别），
* ``OrganizeService._recognize_package``（按整包识别），

公共部分只有两件事：① 按标题/类型/季集拼 MetaInfo；② 调一次识别器
（有去重缓存的 ``_recognize_media_once``，没有就直调 ``recognize_media``）。
本模块只收敛这两件，各调用方原有的输入输出形状不变：
订阅路径的 media_source/media_id/legacy_ids 透传、agent 路径的类型校验与
季号回填、organize 路径的“识别器不存在时直调”兜底，都还留在调用方。
"""

from __future__ import annotations

import copy
from typing import Any

from app.log import logger

# 宿主类型只在运行时存在：模块级硬导入会在单测环境（无 app.* 桩，
# 或 core 包只是占位）直接炸掉本模块；改 try/except 兜底为 None，
# 用到时再明确报错。必须保持模块级属性（而非函数内延迟导入）：
# 一是调用方打桩靠它（test_service_split 往 media_resolve 上贴
# MetaInfo/recognize_media 的替身）；二是桩只在加载期存在，
# 函数内现取可能已撤掉。
try:
    from app.core.metainfo import MetaInfo
except Exception:  # noqa: BLE001 - 单测环境无宿主类型
    MetaInfo = None  # type: ignore[assignment]
try:
    from app.schemas.types import MediaType
except Exception:  # noqa: BLE001 - 单测环境无宿主类型
    MediaType = None  # type: ignore[assignment]
try:
    from ..core.media import recognize_media
except Exception:  # noqa: BLE001 - 单测环境 core 包可能只是占位
    recognize_media = None  # type: ignore[assignment]


#: build_recognition_meta 里“不碰该字段”的哨兵：调用方传了值（含 None）
#: 就原样赋值——订阅路径原来就是 ``meta.year = None`` 显式赋值（会清掉
#: 标题里解析出的年份），不能把它当成“不传”；没传哨兵才保持 MetaInfo 原值。
_UNSET = object()


def build_recognition_meta(
        title: str,
        media_type: Any = _UNSET,
        year: Any = _UNSET,
        season: Any = _UNSET,
        episode: Any = _UNSET,
) -> MetaInfo:
    """拼一次识别用的 MetaInfo：标题 + 可选的类型/年/季/集。

    只做“赋值”本身，不替调用方做 max()/条件判断——原来三处在这上面
    各不相同（订阅路径 year 恒赋值、agent 路径 media_type 为空时不写
    type 且 begin_season 原值直赋、organize 路径季集先 max(1, …)），
    那些判断还留在调用方。``_candidate_for_tmdb_id`` 不用它：那处刻意
    不写 meta.type（只把 mtype 当 recognize_media 的参数传），形状不同、
    保持原样。
    """
    if MetaInfo is None or MediaType is None:
        raise RuntimeError("宿主未提供 MetaInfo/MediaType，无法拼识别元数据")
    meta = MetaInfo(str(title or ""))
    if media_type is not _UNSET:
        meta.type = (
            media_type
            if isinstance(media_type, MediaType)
            else MediaType.MOVIE if str(media_type or "").strip().lower() == "movie"
            else MediaType.TV
        )
    if year is not _UNSET:
        meta.year = year
    if season is not _UNSET:
        meta.begin_season = season
    if episode is not _UNSET:
        meta.begin_episode = episode
    return meta


def recognize_once(recognizer: Any, chain: Any, cache_key: Any, **kwargs: Any):
    """调一次媒体识别：有去重识别器就走它，没有就直调 recognize_media。

    ``recognizer`` 是 ``_recognize_media_once(key, **kwargs)`` 形态的可调用
    对象（SyncHandler 上那份带缓存 + 并发去重）；传 None 时退回直调，
    与 OrganizeService 原来的 getattr 兜底行为一致。``cache=True`` 由
    调用方放进 kwargs（原来三处都是这么传的）。
    """
    if recognizer is not None:
        return recognizer(cache_key, **kwargs)
    if recognize_media is None:
        raise RuntimeError("宿主未提供 recognize_media，无法直调识别")
    return recognize_media(chain, **kwargs)


def _build_minimal_mediainfo(media: Any) -> Any:
    """用 media 字典拼一个最小 MediaInfo（title/tmdb_id/year/season/
    category 有就带上，type 必须能确定）；拼不出 type 时返回 None。"""
    if not isinstance(media, dict):
        return None
    try:
        from app.core.context import MediaInfo
        from app.schemas.types import MediaType
    except Exception as error:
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
            mtype = MediaType.TV
        elif text in ("movie", "电影"):
            mtype = MediaType.MOVIE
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
        return MediaInfo(**kwargs)
    except Exception as error:
        logger.debug(f"拼最小 MediaInfo 失败：{error}", exc_info=True)
        return None


def resolve_effective_mediainfo(
        mediainfo: Any = None,
        media: Any = None,
        subscribe: Any = None,
        enrich: Any = None,
) -> Any:
    """确定一次整理/命名用的有效 MediaInfo（Phase 3a 第 6 项：唯一实现，
    现居 ``library/media_resolve.py``）。

    - mediainfo 非空直接用它；否则用 media 字典拼最小 MediaInfo
      （拼不出 type 时返回 None——没有类型时 DirectoryHelper.get_dir
      会按 priority 0 回落到“夸克追更”条目，解析出的目标目录是错的，
      不如直接不触发）。
    - subscribe 非空时先深拷贝再调 enrich（订阅标题/年份/分类覆盖），
      不改调用方传入的 mediainfo。
    两处旧实现（mp_organize 的 ``(mediainfo, media)`` 与 naming 的
    ``(subscribe, mediainfo)``）都只是本函数的薄适配，签名保持不变。
    """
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
        except Exception:
            logger.debug("订阅信息覆盖 MediaInfo 失败", exc_info=True)
    return effective
