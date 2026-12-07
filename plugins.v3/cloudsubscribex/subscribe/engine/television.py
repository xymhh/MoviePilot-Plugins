"""电视剧订阅搜索、匹配与转存流程。"""

from datetime import date
from typing import Any, Dict, List, Optional, Set

from app.log import logger
from app.schemas.types import MediaType
from app.utils.string import StringUtils

from .television_flow import TelevisionFlowMixin
from .candidate_filter import (
    episode_miss_seen,
    remember_episode_miss,
    remember_mismatch,
)
from .utils import normalize_season
from .media_server import MediaServerResolver
from ...core import OwnerDelegator
from ...core.failure import apply_failure
from ...core.services.skip_stats import SkipStatsCollector
from ...core.state import (
    STAGE_TRANSFERRING,
    STAGE_VERIFYING,
    STATUS_DOWNLOADING,
    STATUS_PENDING_CONFIRM,
    STATUS_PROCESSING,
    transition,
)


class TelevisionSyncProcessor(OwnerDelegator, TelevisionFlowMixin):
    """处理电视剧订阅同步。"""

    @staticmethod
    def _share_title_mismatch(
            share_files: Any,
            mediainfo: Any,
            resource_title: str,
            season: Any = None,
    ) -> bool:
        """分享根目录标题守卫（延迟导入，避免测试环境缺少 utils 包）。"""
        from ...utils import FileMatcher
        return FileMatcher.share_title_mismatch(
            share_files, mediainfo, resource_title, season
        )

    @staticmethod
    def _season_episode_air_dates(mediainfo: Any, season: int) -> Dict[int, str]:
        """获取目标季每集的播出日期，优先使用 TMDB 分集数据。"""
        result: Dict[int, str] = {}
        tmdb_id = getattr(mediainfo, "tmdb_id", None)
        if tmdb_id is None and isinstance(mediainfo, dict):
            tmdb_id = mediainfo.get("tmdb_id")
        if tmdb_id:
            try:
                from app.chain.tmdb import TmdbChain
                episodes = TmdbChain().tmdb_episodes(
                    tmdbid=int(tmdb_id),
                    season=int(season),
                    episode_group=getattr(mediainfo, "episode_group", None),
                ) or []
            except Exception as error:  # noqa: BLE001
                logger.debug(f"读取 TMDB 分集播出日期失败：{tmdb_id} S{season}：{error}")
                episodes = []
            for episode in episodes:
                if isinstance(episode, dict):
                    number = episode.get("episode_number")
                    air_date = episode.get("air_date")
                else:
                    number = getattr(episode, "episode_number", None)
                    air_date = getattr(episode, "air_date", None)
                try:
                    number = int(number)
                except (TypeError, ValueError):
                    continue
                text = str(air_date or "").strip()[:10]
                if number > 0 and text:
                    result[number] = text
            if result:
                return result

        # 兼容测试桩或宿主已把分集数据塞进 season_info 的情况。
        season_info = getattr(mediainfo, "season_info", None)
        if season_info is None and isinstance(mediainfo, dict):
            season_info = mediainfo.get("season_info")
        for info in season_info or []:
            if isinstance(info, dict):
                season_number = info.get("season_number")
                episodes = info.get("episodes") or []
            else:
                season_number = getattr(info, "season_number", None)
                episodes = getattr(info, "episodes", None) or []
            try:
                if int(season_number) != int(season):
                    continue
            except (TypeError, ValueError):
                continue
            for episode in episodes:
                if isinstance(episode, dict):
                    number = episode.get("episode_number")
                    air_date = episode.get("air_date")
                else:
                    number = getattr(episode, "episode_number", None)
                    air_date = getattr(episode, "air_date", None)
                try:
                    number = int(number)
                except (TypeError, ValueError):
                    continue
                text = str(air_date or "").strip()[:10]
                if number > 0 and text:
                    result[number] = text
        return result

