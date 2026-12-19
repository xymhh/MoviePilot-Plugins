"""dev.32 STRM2 API 端点实现（由 MoviePilotRegistration 注册）。

保留旧端点路径（内部改调 strm2）：
- ``POST /strm/full_scan``、``POST /strm/increment``（迁移到新入口）
- ``GET /strm_cleanup/pending|execute|cancel``（确认队列语义对齐）
新增：
- ``GET /strm2/status``
- ``POST /strm2/full_scan``、``POST /strm2/increment``
- ``POST /strm2/dedup_scan``
"""

from __future__ import annotations

import logging
from typing import Any, Dict

logger = logging.getLogger(__name__)

__all__ = [
    "STRM2_ROUTES",
    "api_strm2_status",
    "api_strm2_full_scan",
    "api_strm2_increment",
    "api_strm2_dedup_scan",
    "api_strm_cleanup_pending",
    "api_strm_cleanup_execute",
    "api_strm_cleanup_cancel",
]


#: ``get_api()`` 注册片段；endpoint 字符串由注册类解析为自身方法。
STRM2_ROUTES = (
    {
        "path": "/strm2/status",
        "endpoint": "api_strm2_status",
        "methods": ["GET"],
        "auth": "bear",
        "summary": "STRM2 全量/增量运行状态、上次统计与断点",
    },
    {
        "path": "/strm2/full_scan",
        "endpoint": "api_strm2_full_scan",
        "methods": ["POST"],
        "auth": "bear",
        "summary": "STRM2 目录镜像全量同步",
    },
    {
        "path": "/strm2/increment",
        "endpoint": "api_strm2_increment",
        "methods": ["POST"],
        "auth": "bear",
        "summary": "STRM2 目录镜像增量同步（addition-only）",
    },
    {
        "path": "/strm2/dedup_scan",
        "endpoint": "api_strm2_dedup_scan",
        "methods": ["POST"],
        "auth": "bear",
        "summary": "扫描镜像根下历史重复 STRM（只登记不删）",
    },
)


def _service(owner: Any) -> Any:
    strm2 = getattr(owner, "_strm2_service", None)
    if strm2 is not None:
        return strm2
    # 旧服务薄壳转发：老实例还挂着 _strm_service（委托到 strm2）
    return getattr(owner, "_strm_service", None)


def api_strm2_status(owner: Any) -> Dict[str, Any]:
    service = _service(owner)
    if service is None:
        return {"running": False, "last_stats": {}, "checkpoint": {}, "error": "STRM2 服务未就绪"}
    try:
        status = dict(service.status() or {})
    except Exception as error:  # noqa: BLE001 - 状态查询失败返回可读错误
        logger.debug(f"STRM2 状态读取失败：{error}", exc_info=True)
        return {"running": False, "last_stats": {}, "checkpoint": {}, "error": str(error)}
    return status


def _scan_succeeded(stats: Dict[str, Any]) -> bool:
    """skipped 数字是正常跳写计数，文字是本轮未执行的原因。"""
    skipped = stats.get("skipped")
    skipped_reason = isinstance(skipped, str) and bool(skipped)
    return not bool(skipped_reason or stats.get("errors") or stats.get("incomplete"))


def api_strm2_full_scan(owner: Any) -> Dict[str, Any]:
    service = _service(owner)
    if service is None:
        return {"success": False, "message": "STRM2 服务未就绪"}
    try:
        result = service.full_scan()
    except Exception as error:  # noqa: BLE001 - 全量失败给前端明确提示
        logger.warning(f"STRM2 全量同步失败：{error}")
        return {"success": False, "message": str(error)}
    return {
        "success": _scan_succeeded(result),
        "message": f"STRM2 全量完成：新增 {result.get('created', 0)}，更新 {result.get('updated', 0)}",
        "stats": result,
    }


def api_strm2_increment(owner: Any) -> Dict[str, Any]:
    service = _service(owner)
    if service is None:
        return {"success": False, "message": "STRM2 服务未就绪"}
    try:
        result = service.increment_scan()
    except Exception as error:  # noqa: BLE001 - 增量失败给前端明确提示
        logger.warning(f"STRM2 增量同步失败：{error}")
        return {"success": False, "message": str(error)}
    return {
        "success": _scan_succeeded(result),
        "message": f"STRM2 增量完成：新增 {result.get('created', 0)}",
        "stats": result,
    }


def api_strm2_dedup_scan(owner: Any) -> Dict[str, Any]:
    service = _service(owner)
    if service is None:
        return {"success": False, "message": "STRM2 服务未就绪"}
    try:
        result = service.dedup_scan()
    except Exception as error:  # noqa: BLE001
        return {"success": False, "message": str(error)}
    return {"success": True, **result}


def api_strm_cleanup_pending(owner: Any, status: str = "pending") -> Dict[str, Any]:
    service = _service(owner)
    if service is None:
        return {"ok": False, "error": "STRM2 服务未就绪", "items": []}
    return {"ok": True, "items": service.cleanup_pending(status)}


def api_strm_cleanup_execute(owner: Any, request_id: str) -> Dict[str, Any]:
    service = _service(owner)
    if service is None:
        return {"ok": False, "error": "STRM2 服务未就绪"}
    result = service.cleanup_execute(request_id)
    return {"ok": bool(result.get("ok")), **result}


def api_strm_cleanup_cancel(owner: Any, request_id: str) -> Dict[str, Any]:
    service = _service(owner)
    if service is None:
        return {"ok": False, "error": "STRM2 服务未就绪"}
    return {"ok": service.cleanup_cancel(request_id)}
