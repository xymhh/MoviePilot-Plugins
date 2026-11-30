"""候选提交的统一入口（频道监控并入搜索渠道 · P2a）。

背景：频道监控命中订阅后直接调 ``SyncApi.api_vue_start_manual_sync``，搜索链路则
走「候选 → 判定 → 转存」。两条入口各自组装 payload，导致同一件事有两套参数、
两套日志，也无法回答「这个候选是谁发现的、后来落地了没有」。

本模块只做**一件事**：把「推送型渠道发现的候选」收敛到一个函数
``submit_candidate()``——统一清洗链接、统一带 ``via``、统一写候选账本，
底层走极简落盘模块 ``LandingService.land_candidate``（瘦身重构第 1 批，
不再经 ``SyncApi.api_vue_start_manual_sync`` → ``SyncHandler``）。

架构：``docs/plan/2026-10-28-频道监控并入搜索渠道-架构.md`` 第 4 节 Phase 1。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

try:  # 单测环境可能不注入宿主日志
    from app.log import logger
except Exception:  # noqa: BLE001
    import logging

    logger = logging.getLogger(__name__)

#: 手动转存接口单次链接上限；超出部分截断。TG 自动转存按 20 切块
# （core/tg_monitor.py BATCH_LINK_LIMIT），在 50 上限下留足余量。
MAX_LINKS = 50


@dataclass
class Candidate:
    """推送型渠道发现的一条候选（一条频道消息）。"""

    links: List[str] = field(default_factory=list)
    title: str = ""
    subscribe_id: int = 0
    channel: str = ""
    message_id: int = 0
    #: 候选来源批次，用于账本按 run 聚合；留空表示单条提交。
    run_id: str = ""

    def via(self) -> str:
        """人类可读来源标识，如 ``tg:@QukanMovie/12281``。"""
        if not self.channel:
            return "push"
        if not self.message_id:
            return f"tg:{self.channel}"
        return f"tg:{self.channel}/{self.message_id}"

    def clean_links(self) -> List[str]:
        """去空、去重、截断到上限。"""
        seen: List[str] = []
        for link in self.links or []:
            text = str(link or "").strip()
            if text and text not in seen:
                seen.append(text)
            if len(seen) >= MAX_LINKS:
                break
        return seen


@dataclass
class SubmitResult:
    """提交结果：既给账本用，也直接回给频道监控判定成功/失败。"""

    success: bool
    message: str = ""
    via: str = ""
    links: int = 0
    raw: Dict[str, Any] = field(default_factory=dict)

    def to_payload(self) -> Dict[str, Any]:
        """保持 ``{"success", "message"}`` 契约，附加来源标识。"""
        payload = dict(self.raw or {})
        payload["success"] = bool(self.success)
        payload["message"] = self.message
        payload["discovered_via"] = self.via
        return payload


def _landing_service(owner: Any):
    """取极简落盘服务：插件组件缓存优先，否则直建（第 1 批落盘入口）。"""
    plugin = getattr(owner, "_plugin", None) or owner
    getter = getattr(plugin, "_get_component", None)
    if callable(getter):
        try:
            from .landing import LandingService

            return getter(LandingService)
        except Exception as error:  # noqa: BLE001 - 缓存取不到就直建
            logger.debug(f"取落盘服务失败（直建）：{error}", exc_info=True)
    from .landing import LandingService

    return LandingService(plugin)


def submit_candidate(
        owner: Any,
        candidate: Candidate,
        *,
        wait: bool = True,
        extra_payload: Optional[Dict[str, Any]] = None,
) -> SubmitResult:
    """提交一条推送候选：清洗链接 → 极简落盘模块直落盘。

    瘦身重构第 1 批：不再经 ``SyncApi.api_vue_start_manual_sync`` →
    ``SyncExecutionService._do_sync`` → ``SyncHandler``，而是直接调
    ``LandingService.land_candidate``（同步落盘；``wait`` 参数保留兼容，
    落盘本身就是同步完成的）。失败原因随 SubmitResult 回给频道监控。
    """
    links = candidate.clean_links()
    via = candidate.via()
    if not links:
        result = SubmitResult(success=False, message="没有可转存的网盘链接", via=via)
        return result

    titles: Dict[str, str] = {}
    title = str(candidate.title or "").strip()
    if title:
        # 频道消息标题比订阅名更贴近真实资源，电影单文件兜底靠它
        titles = {link: title for link in links}
    extra = dict(extra_payload or {})
    if isinstance(extra.get("resource_titles"), dict):
        titles.update({
            str(link): str(name or "")
            for link, name in extra["resource_titles"].items()
        })
    target_episodes = extra.get("target_episodes")

    try:
        service = _landing_service(owner)
        raw = service.land_candidate(
            links=links,
            title=title,
            subscribe_id=int(candidate.subscribe_id or 0),
            target_episodes=target_episodes,
            resource_titles=titles or None,
        ) or {}
    except Exception as error:  # noqa: BLE001 - 提交异常要作为失败回给监控
        logger.warning(f"提交候选失败（{via}）：{error}")
        result = SubmitResult(success=False, message=str(error), via=via, links=len(links))
        return result

    if not isinstance(raw, dict):
        raw = {"success": bool(raw), "message": ""}
    result = SubmitResult(
        success=bool(raw.get("success")),
        message=str(raw.get("message") or ""),
        via=via,
        links=len(links),
        raw=raw,
    )
    return result
