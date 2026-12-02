"""分享 STRM 失效清理 API（#46 strm，A 项）。

6 个端点（注册见 ``core/api/registration.py`` 的“#46 strm”界定块）：
scan / pending / execute / cancel / last_summary / missing_media。
本类只做参数解析与结果包装，清理逻辑在 ``strm/share_cleaner.py``，
清理器实例由插件侧 ``_get_share_strm_cleaner`` 懒建并缓存。
"""

from typing import Any, Dict, List, Optional

from app.log import logger

from ..delegation import OwnerDelegator

__all__ = ["ShareCleanupApi"]


class ShareCleanupApi(OwnerDelegator):
    """分享 STRM 失效清理的 HTTP API（OwnerDelegator：属性委托给插件）。"""

    def _cleaner(self) -> Any:
        getter = getattr(self, "_get_share_strm_cleaner", None)
        if not callable(getter):
            raise RuntimeError("分享 STRM 清理器未就绪")
        cleaner = getter()
        if cleaner is None:
            raise RuntimeError("分享 STRM 清理器未就绪")
        return cleaner

    def api_share_cleanup_scan(
            self, payload: Optional[Dict[str, Any]] = None,
    ) -> dict:
        """POST /share_cleanup/scan：扫描并校验分享 STRM。

        请求：{"roots": [目录, ...]}（可选，空=配置的清理目录）。
        响应 data：扫描摘要（scanned/share_groups/valid/invalid/pending/
        deleted/batch_id/delete_mode）。
        """
        payload = payload or {}
        roots = payload.get("roots")
        if roots is not None and not isinstance(roots, list):
            return {"success": False, "message": "roots 须为目录列表"}
        try:
            result = self._cleaner().scan(
                roots=[str(root) for root in roots] if roots else None,
            )
        except Exception as error:  # noqa: BLE001 - 统一回给前端
            logger.warning(f"分享 STRM 扫描失败：{error}")
            return {"success": False, "message": f"扫描失败：{error}"}
        if result.get("already_running"):
            return {"success": False, "already_running": True,
                    "message": result.get("message") or "已有清理在运行"}
        return {"success": bool(result.get("success", True)),
                "message": result.get("message") or "扫描完成",
                "data": result}

    def api_share_cleanup_pending(self) -> dict:
        """GET /share_cleanup/pending：当前待确认批次，无则 data 为 null。"""
        try:
            batch = self._cleaner().pending()
        except Exception as error:  # noqa: BLE001
            logger.warning(f"读取待确认批次失败：{error}")
            return {"success": False, "message": f"读取失败：{error}"}
        return {"success": True, "data": batch}

    def api_share_cleanup_execute(
            self, payload: Optional[Dict[str, Any]] = None,
    ) -> dict:
        """POST /share_cleanup/execute：执行待确认批次的删除。

        请求：{"batch_id": "..."}。批次只执行一次；正在运行的扫描/执行
        会返回 already_running。
        """
        payload = payload or {}
        batch_id = str(payload.get("batch_id") or "").strip()
        if not batch_id:
            return {"success": False, "message": "缺少 batch_id"}
        try:
            result = self._cleaner().execute(batch_id)
        except Exception as error:  # noqa: BLE001
            logger.warning(f"执行分享清理批次失败：{error}")
            return {"success": False, "message": f"执行失败：{error}"}
        if result.get("already_running"):
            return {"success": False, "already_running": True,
                    "message": result.get("message") or "已有清理在运行"}
        if not result.get("success"):
            return {"success": False,
                    "message": result.get("message") or "执行失败"}
        return {"success": True,
                "message": f"已删除 {result.get('removed', 0)} 个失效分享 STRM",
                "data": result}

    def api_share_cleanup_cancel(
            self, payload: Optional[Dict[str, Any]] = None,
    ) -> dict:
        """POST /share_cleanup/cancel：取消待确认批次（不删除任何文件）。"""
        payload = payload or {}
        batch_id = str(payload.get("batch_id") or "").strip()
        if not batch_id:
            return {"success": False, "message": "缺少 batch_id"}
        try:
            result = self._cleaner().cancel(batch_id)
        except Exception as error:  # noqa: BLE001
            logger.warning(f"取消分享清理批次失败：{error}")
            return {"success": False, "message": f"取消失败：{error}"}
        if not result.get("success"):
            return {"success": False,
                    "message": result.get("message") or "取消失败"}
        return {"success": True,
                "message": f"已取消待确认批次（{result.get('cancelled', 0)} 项）",
                "data": result}

    def api_share_cleanup_last_summary(self) -> dict:
        """GET /share_cleanup/last_summary：上次扫描/执行摘要，无则 data 为 null。"""
        try:
            summary = self._cleaner().last_summary()
        except Exception as error:  # noqa: BLE001
            logger.warning(f"读取分享清理摘要失败：{error}")
            return {"success": False, "message": f"读取失败：{error}"}
        return {"success": True, "data": summary}

    def api_share_cleanup_missing_media(
            self, limit: int = 100,
    ) -> dict:
        """GET /share_cleanup/missing_media：已登记的缺失媒体列表。"""
        try:
            count = max(0, int(limit or 0))
        except (TypeError, ValueError):
            count = 100
        try:
            entries: List[Dict[str, Any]] = self._cleaner().missing_media(
                limit=count,
            )
        except Exception as error:  # noqa: BLE001
            logger.warning(f"读取缺失媒体失败：{error}")
            return {"success": False, "message": f"读取失败：{error}"}
        return {"success": True, "data": entries}
