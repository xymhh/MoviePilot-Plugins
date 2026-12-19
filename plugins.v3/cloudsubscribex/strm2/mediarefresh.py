"""dev.32 媒体服务器刷新（Emby）+ emby mediainfo 队列。

整合 CSX 既有散落逻辑（``strm/service.py::_refresh_and_schedule_mediainfo``、
``subscribe/engine/media_refresh.py``）：新增/变化路径 ≤500 逐路径刷新，
超过 500 改全库刷新；刷新成功后按开关触发媒体信息提取。
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional

logger = logging.getLogger(__name__)

MEDIAINFO_PATH_LIMIT = 500

__all__ = ["MediaRefreshService", "MEDIAINFO_PATH_LIMIT"]


class MediaRefreshService:
    """STRM2 媒体刷新门面（依赖注入，便于测试）。"""

    def __init__(
            self,
            refresh_fn: Optional[Callable[..., Dict[str, Any]]] = None,
            mediainfo_scheduler: Optional[Callable[..., int]] = None,
            *,
            enabled: bool = True,
            mediainfo_enabled: bool = True,
            delay_seconds: int = 0,
    ) -> None:
        self.refresh_fn = refresh_fn
        self.mediainfo_scheduler = mediainfo_scheduler
        self.enabled = bool(enabled)
        self.mediainfo_enabled = bool(mediainfo_enabled)
        self.delay_seconds = max(0, int(delay_seconds or 0))
        self.last_result: Dict[str, Any] = {}

    def refresh(self, paths: Iterable[Any], update_type: str = "Created") -> Dict[str, Any]:
        """按新增/变化路径刷新；>500 条改全库刷新。"""
        if not self.enabled or self.refresh_fn is None:
            return {}
        unique: List[Path] = list(dict.fromkeys(Path(path) for path in paths))
        if not unique:
            return {}
        full = len(unique) > MEDIAINFO_PATH_LIMIT
        if full:
            logger.info(
                f"STRM2 变动 {len(unique)} 个文件超过按路径刷新上限 "
                f"{MEDIAINFO_PATH_LIMIT}，改全库刷新"
            )
            target: Optional[List[Path]] = None
        else:
            target = unique
        try:
            result = dict(self.refresh_fn(paths=target, update_type=update_type) or {})
        except Exception as error:  # noqa: BLE001 - 刷新失败不影响 STRM 主流程
            logger.warning(f"STRM2 媒体服务器刷新失败：{error}")
            return {}
        if not full and result and self.mediainfo_enabled:
            self._schedule_mediainfo(unique, result)
        self.last_result = result
        return result

    def _schedule_mediainfo(self, paths: List[Path], refreshed: Dict[str, Any]) -> int:
        if self.mediainfo_scheduler is None:
            return 0
        ok_names = {
            str(name) for name, outcome in refreshed.items() if outcome != "failed"
        }
        if not ok_names:
            return 0
        try:
            scheduled = int(
                self.mediainfo_scheduler(
                    list(paths), service_names=ok_names, delay=self.delay_seconds
                ) or 0
            )
        except TypeError:
            try:
                scheduled = int(self.mediainfo_scheduler(list(paths), ok_names) or 0)
            except Exception as error:  # noqa: BLE001 - 触发失败不影响主流程
                logger.debug(f"STRM2 Emby 媒体信息调度失败：{error}", exc_info=True)
                return 0
        except Exception as error:  # noqa: BLE001 - 触发失败不影响主流程
            logger.debug(f"STRM2 Emby 媒体信息调度失败：{error}", exc_info=True)
            return 0
        if scheduled:
            logger.debug(f"STRM2 已调度 Emby 媒体信息提取：{scheduled} 次")
        return scheduled
