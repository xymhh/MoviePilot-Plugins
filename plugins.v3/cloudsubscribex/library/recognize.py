"""整理识别收敛（重构阶段 C，整理部分）。

识别链（本地解析 → TMDB → 隔离）里“本地解析”在 ``plan.py``（经
``utils/organize_plan.py`` 的成组），这里只收敛“TMDB 识别”一步：
直接复用 ``core/services/media_resolve.py`` 的
``build_recognition_meta`` / ``recognize_once``，不复制代码、不自己
重写 TMDB 识别。

``recognizer`` 是 ``SyncHandler`` 上的 ``_recognize_media_once``（带
缓存 + 并发去重）；没有时 ``recognize_once`` 直调 ``core/media.py``
的 ``recognize_media``（MP 的识别链 → TMDB），与旧
``OrganizeService._recognize_package`` 的兜底行为一致。
识别收敛本体（``build_recognition_meta`` / ``recognize_once``）在
``core/services/media_resolve.py``（P5-9 自 library 搬回 core，
放 library 会让 core→library 成环）。
"""

from __future__ import annotations

import logging
from typing import Any, Optional

from app.schemas.types import MediaType

from ..core.services.media_resolve import build_recognition_meta, recognize_once
from ..utils.organize_plan import PackagePlan

logger = logging.getLogger(__name__)

__all__ = ["recognize_package"]


def recognize_package(
    package: PackagePlan,
    *,
    recognizer: Any = None,
    chain: Any = None,
) -> Optional[Any]:
    """识别一个作品包，返回 MP 的 MediaInfo，识别失败返回 None。

    季集先 ``max(1, …)`` 再拼 MetaInfo（旧 ``_recognize_package`` 的
    做法）；识别器内部抛错时不吞异常，由调用方（``OrganizeService``）
    记日志并把分组标为 unmatched。
    """
    if not package.videos:
        return None
    media_type = MediaType.TV if package.is_tv else MediaType.MOVIE
    if package.is_tv:
        season = max(1, int(package.videos[0].season or 1))
        episode = max(1, int(package.videos[0].episode or 1))
        meta = build_recognition_meta(
            package.pack_name, media_type, season=season, episode=episode
        )
    else:
        meta = build_recognition_meta(package.pack_name, media_type)
    kwargs: Any = {"meta": meta, "mtype": media_type, "cache": True}
    if recognizer is not None:
        key = (
            "organize",
            str(getattr(media_type, "value", media_type)),
            package.pack_name,
            getattr(meta, "year", None),
            package.videos[0].season if package.is_tv else None,
        )
        return recognize_once(recognizer, chain, key, **kwargs)
    return recognize_once(None, chain, None, **kwargs)
