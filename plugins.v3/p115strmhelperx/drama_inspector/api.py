"""
剧集查询接口层：只查不删，不提供任何删除接口。

由插件 Api 类的同名方法薄薄包一层后注册到 get_api()。
"""

from typing import Any, Dict, Optional

from ..schemas.api import ApiResponse
from .service import DramaInspectorService


def _ttl_hours() -> int:
    try:
        from ..core.config import configer

        return int(configer.drama_inspector_result_ttl_hours or 24)
    except Exception:
        return 24


def status_api(service: DramaInspectorService) -> ApiResponse:
    """当前状态：是否在扫、进度、上次扫描（带是否过期）。"""
    try:
        return ApiResponse(data=service.status(ttl_hours=_ttl_hours()))
    except Exception as e:
        return ApiResponse(code=1, msg=str(e))


def scan_api(service: DramaInspectorService, payload: Optional[Dict[str, Any]] = None) -> ApiResponse:
    """开始扫描（后台线程，立即返回）。"""
    try:
        scope = (payload or {}).get("scope") or "all"
        ok, msg = service.start_scan(scope=scope)
        if not ok:
            return ApiResponse(code=1, msg=msg)
        return ApiResponse(data={"status": "running", "msg": msg})
    except Exception as e:
        return ApiResponse(code=1, msg=str(e))


def result_api(
    service: DramaInspectorService,
    region: Optional[str] = None,
    status_filter: Optional[str] = None,
) -> ApiResponse:
    """取最新一次扫描结果。"""
    try:
        return ApiResponse(data=service.result(region=region, status_filter=status_filter))
    except Exception as e:
        return ApiResponse(code=1, msg=str(e))


def refresh_drama_api(
    service: DramaInspectorService, payload: Optional[Dict[str, Any]] = None
) -> ApiResponse:
    """单部剧重新识别。"""
    try:
        payload = payload or {}
        tmdb_id = payload.get("tmdb_id")
        if not tmdb_id:
            return ApiResponse(code=1, msg="缺少 tmdb_id")
        season = payload.get("season")
        ok, data = service.refresh_drama(int(tmdb_id), int(season) if season is not None else None)
        if not ok:
            return ApiResponse(code=1, msg=str(data))
        return ApiResponse(data={"ok": True, "drama": data})
    except Exception as e:
        return ApiResponse(code=1, msg=str(e))
