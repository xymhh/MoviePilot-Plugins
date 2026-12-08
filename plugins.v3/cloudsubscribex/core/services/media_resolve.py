"""媒体识别收敛（P5-9 搬回 core：实现原居 library/media_resolve.py）。

三处原来各写一份的识别逻辑：
* ``PlatformIntegrationService._recognize_subscribe_media``（按订阅对象识别），
* ``PlatformIntegrationService._recognize_agent_media``（按标题识别），
* ``OrganizeService._recognize_package``（按整包识别），

公共部分只有两件事：① 按标题/类型/季集拼 MetaInfo；② 调一次识别器
（有去重缓存的 ``_recognize_media_once``，没有就直调 ``recognize_media``）。

P2 第 3 步曾把这两个 helper 搬到 library/；P5-9 搬回 core——
``core/services/platform_agent.py`` 与 ``library/recognize.py`` 都要调它们，
放 library 会让 core→library 成环，放 core 则两边都只是包内/单向引用。
``library/media_resolve.py`` 只留 ``resolve_effective_mediainfo``
（整理/命名用的有效 MediaInfo，不调识别器）。

宿主类型与识别适配器只在运行时存在：模块级硬导入会在单测环境（无
app.* 桩，或 core 包只是占位）直接炸掉本模块；改 try/except 兜底为
None，用到时再明确报错。必须保持模块级属性（而非函数内延迟导入）：
一是调用方打桩靠它（test_service_split 往本模块贴 MetaInfo/
recognize_media 的替身）；二是桩只在加载期存在，函数内现取可能已撤掉。
``recognize_media`` 在此是包内导入（``..media``，宿主 chain 识别适配器，
调 MP chain/oper）——不出 core 包，不产生跨包边。
"""

from __future__ import annotations

from typing import Any

# 宿主类型只在运行时存在：模块级硬导入会在单测环境（无 app.* 桩，
# 或 core 包只是占位）直接炸掉本模块；改 try/except 兜底为 None，
# 用到时再明确报错。必须保持模块级属性（而非函数内延迟导入）：
# 一是调用方打桩靠它（test_service_split 往本模块贴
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
    from ..media import recognize_media
except Exception:  # noqa: BLE001 - 单测环境 core 包可能只是占位
    recognize_media = None  # type: ignore[assignment]

__all__ = ["build_recognition_meta", "recognize_once"]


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
    调用方放进 kwargs（原来三处都是这么传的）。直调读模块级
    ``recognize_media``（调用时现取，测试桩贴上来即生效）。
    """
    if recognizer is not None:
        return recognizer(cache_key, **kwargs)
    if recognize_media is None:
        raise RuntimeError("宿主未提供 recognize_media，无法直调识别")
    return recognize_media(chain, **kwargs)
