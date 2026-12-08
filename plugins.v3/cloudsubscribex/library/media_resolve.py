"""确定一次整理/命名用的有效 MediaInfo（v1.24.0 从 platform.py 与
organize.py 抽出，现居本模块）。

P5-9 之前本模块还收敛另两件（按标题拼 MetaInfo 的
``build_recognition_meta``、调一次识别器的 ``recognize_once``）；
那两件已搬回 ``core/services/media_resolve.py``（platform_agent 与
library/recognize 都要调它们，放 library 会让 core→library 成环），
本模块只留不调识别器的这一件。``recognize_media`` 的宿主适配器导入
随那两件一起搬走——本模块不再 import core 包。
"""

from __future__ import annotations

import copy
from typing import Any

from app.log import logger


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
