"""运行状态、离线任务与历史操作 API。"""

import asyncio
import json
import time
from threading import Thread
from typing import Any, Dict, List, Optional

from app.core.config import global_vars
from app.log import logger
from fastapi import Request
from fastapi.responses import StreamingResponse

from .page import clear_ui_options_cache
from ..cloud import CloudDriveCapability
from ..delegation import OwnerDelegator
from ..sync_pause import set_paused, snapshot
from ..services.runtime import sync_lock
from ..task_center import collect_tasks
from ...utils import clear_magnet_metadata_cache


class RuntimeApi(OwnerDelegator):
    def api_vue_stop_sync(self) -> dict:
        return self.api_stop_sync()

    def api_vue_stop_sync_task(self, payload: Dict[str, Any]) -> dict:
        return self.api_stop_sync_task(
            str((payload or {}).get("task_id") or ""),
        )

    def api_vue_runtime_status(self) -> dict:
        return self.api_runtime_status()

    async def api_vue_runtime_stream(self, request: Request) -> StreamingResponse:
        """以单条 SSE 连接推送运行态，合并高频进度变化。"""

        async def event_generator():
            last_revision = -1
            last_heartbeat = time.monotonic()
            yield "retry: 3000\n\n"
            try:
                while not global_vars.is_system_stopped:
                    if await request.is_disconnected():
                        break
                    revision = self._runtime_revision_value()
                    now = time.monotonic()
                    if revision != last_revision:
                        snapshot = self._runtime_snapshot()
                        last_revision = int(snapshot.get("revision") or 0)
                        payload = json.dumps(
                            snapshot, ensure_ascii=False, separators=(",", ":")
                        )
                        yield f"data: {payload}\n\n"
                        last_heartbeat = now
                    elif now - last_heartbeat >= 15:
                        yield ": keepalive\n\n"
                        last_heartbeat = now
                    await asyncio.sleep(0.5)
            except asyncio.CancelledError:
                return

        return StreamingResponse(
            event_generator(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "X-Accel-Buffering": "no",
            },
        )

    def api_vue_tasks(self, state: str = "all") -> dict:
        """统一任务中心：只读聚合非终态历史。"""
        try:
            store = self._get_data_store()
            store.initialize()
            with store.manager.session(write=False) as db:
                tasks = collect_tasks(db, state_filter=state)
            return {
                "success": True,
                "data": tasks,
                "total": len(tasks),
                "state": str(state or "all"),
                "paused": snapshot(self._sync_pause_repository()),
            }
        except Exception as error:  # noqa: BLE001 - API 失败返回结构统一
            logger.error(f"读取任务中心失败：{error}", exc_info=True)
            return {"success": False, "message": str(error), "data": []}

    def api_vue_sync_pause(self) -> dict:
        """读取全局转存暂停开关。"""
        return {
            "success": True,
            "data": snapshot(self._sync_pause_repository()),
        }

    def api_vue_set_sync_pause(self, payload: Dict[str, Any]) -> dict:
        """切换全局暂停：暂停后不再启动新转存，正在写的文件不打断。"""
        data = payload if isinstance(payload, dict) else {}
        if "paused" not in data:
            return {"success": False, "message": "缺少 paused 参数"}
        try:
            state = set_paused(
                bool(data.get("paused")),
                actor="任务中心",
                repository=self._sync_pause_repository(),
            )
        except Exception as error:  # noqa: BLE001 - API 失败返回结构统一
            logger.error(f"切换转存暂停失败：{error}", exc_info=True)
            return {"success": False, "message": str(error)}
        self._sync_pause_cache = None
        message = "已暂停转存，不再启动新转存" if state["paused"] else "已恢复转存"
        return {"success": True, "message": message, "data": state}

    def _sync_pause_repository(self) -> Any:
        """暂停开关用的仓储；库没就绪时返回 None（读按未暂停、写明确报错）。"""
        try:
            return self._get_data_store().repositories.runtime
        except Exception as error:  # noqa: BLE001 - 暂停开关故障不能拖垮调用方
            logger.warning(f"获取转存暂停开关仓储失败：{error}")
            return None

    def api_vue_offline_tasks(self, refresh: bool = False) -> dict:
        return self.api_offline_tasks(refresh)

    def api_vue_refresh_offline_tasks(self) -> dict:
        """显式刷新离线任务；周期读取保持只读缓存语义。"""
        return self.api_offline_tasks(refresh=True)

    def api_vue_delete_offline_task(self, payload: Dict[str, Any]) -> dict:
        return self.api_delete_offline_task(
            str((payload or {}).get("task_id") or ""),
            str((payload or {}).get("pending_key") or ""),
            delete_source_file=bool((payload or {}).get("delete_source_file", False)),
        )

    def api_vue_delete_offline_tasks(self, payload: Dict[str, Any]) -> dict:
        task_ids = [
            str(value).strip()
            for value in ((payload or {}).get("task_ids") or [])
            if str(value).strip()
        ]
        pending_keys = [
            str(value).strip()
            for value in ((payload or {}).get("pending_keys") or [])
            if str(value).strip()
        ]
        return self.api_delete_offline_tasks(
            task_ids,
            pending_keys,
            delete_source_file=bool((payload or {}).get("delete_source_file", False)),
        )

    def api_vue_retry_offline_tasks(self, payload: Dict[str, Any]) -> dict:
        pending_keys = [
            str(value).strip()
            for value in ((payload or {}).get("pending_keys") or [])
            if str(value).strip()
        ]
        task_ids = [
            str(value).strip()
            for value in ((payload or {}).get("task_ids") or [])
            if str(value).strip()
        ]
        return self.api_retry_offline_tasks(
            pending_keys,
            task_ids,
        )

    # 3.7.5：失败记录的 6 个处理器（clear/delete/delete_batch/retry/
    # retry_batch/mark_success）与 _retry_index_record_ids 已删（前端
    # 失败记录表删除后无调用方）；本方法保留——它是媒体服务器洗版入口，
    # 不是失败记录表接口。
    def api_vue_upgrade_history(self, payload: Dict[str, Any]) -> dict:
        """从媒体服务器内容发起洗版（v1.13.3：history 来源随转存记录页
        一起删除，只剩 media_server 入口）。"""
        data = payload or {}
        if not bool(getattr(self, "_enable_cloud_upgrade", False)):
            return {"success": False, "message": "请先在洗版设置中启用网盘洗版"}
        if getattr(self, "_sync_running", False) or sync_lock.locked():
            return {"success": False, "message": "已有订阅或洗版任务正在运行"}
        items = [
            value for value in ((data or {}).get("items") or [])
            if isinstance(value, dict)
        ]
        if not items:
            return {"success": False, "message": "请选择至少一个媒体库内容"}
        if len(items) > 200:
            return {"success": False, "message": "单次最多选择 200 个媒体内容"}
        try:
            targets = self._sync_handler.resolve_media_server_upgrade_targets(items)
        except Exception as error:
            logger.warning(f"媒体库洗版目标校验失败：{error}")
            return {"success": False, "message": str(error)}
        upgrade_request = {"source": "resolved", "targets": targets}
        Thread(
            target=self.sync_subscribes,
            kwargs={
                "upgrade_request": upgrade_request,
                # v1.29.7 阶段 1：媒体服务器洗版入口同样走漏斗（开关开时）；
                # is_upgrade 上下文随洗版薄入口进管线，replaced_from 格式
                # 沿用 v1.29.1（{file_id, cloud_dir, file_name, file_size}）。
                "funnel_route": bool(getattr(self, "_funnel_phase1_enabled", False)),
            },
            daemon=True,
            name="cloudsubscribe-history-upgrade",
        ).start()
        return {"success": True, "message": f"已提交 {len(items)} 个媒体库内容的洗版任务"}

    _CACHE_CATEGORIES = frozenset({
        "search", "cloud", "sync", "interface", "platform",
    })





    def api_vue_strm_full_scan(
            self, payload: Optional[Dict[str, Any]] = None
    ) -> dict:
        """手动触发 STRM 全量校准（后台线程执行）。"""
        del payload
        result = self._owner.run_strm_full_scan("手动")
        return {
            "success": bool(result.get("success")),
            "message": str(result.get("message") or ""),
        }

    def api_vue_organize_staging(
            self, payload: Optional[Dict[str, Any]] = None
    ) -> dict:
        """一键整理待整理目录（1.35.4）：execute=true 扫描并执行，false 只预览。"""
        payload = payload or {}
        try:
            result = self._owner.organize_staging(bool(payload.get("execute")))
        except Exception as error:  # noqa: BLE001 - 整理异常返回失败
            return {"success": False, "message": f"转存目录整理失败：{error}"}
        if isinstance(result, dict) and result.get("success"):
            result.setdefault(
                "message",
                "已开始扫描待整理目录" if not payload.get("execute") else "已开始扫描并执行",
            )
        return result if isinstance(result, dict) else {"success": False, "message": "整理未返回结果"}

    def api_vue_organize_staging_status(self) -> dict:
        """转存目录整理进度（1.35.4）。"""
        try:
            return self._owner.organize_staging_status()
        except Exception as error:  # noqa: BLE001 - 取状态异常返回失败
            return {"success": False, "message": f"读取整理状态失败：{error}"}

    def api_vue_organize_scan(
            self, payload: Optional[Dict[str, Any]] = None
    ) -> dict:
        """整理台 API：手动整理扫描（阶段 C；前端页面是阶段 E）。

        payload：source_path（空=待整理目录）、auto_execute、max_files、
        include_subtitles。整理服务未就绪时返回失败，不抛错。
        """
        try:
            result = self._owner.organize_scan(payload or {})
        except Exception as error:  # noqa: BLE001 - 整理异常返回失败
            return {"success": False, "message": f"整理扫描失败：{error}"}
        return result if isinstance(result, dict) else {"success": False, "message": "整理未返回结果"}

    def api_vue_organize_execute(
            self, payload: Optional[Dict[str, Any]] = None
    ) -> dict:
        """整理台 API：执行已就绪的整理分组（阶段 C）。"""
        try:
            result = self._owner.organize_execute(payload or {})
        except Exception as error:  # noqa: BLE001 - 整理异常返回失败
            return {"success": False, "message": f"整理执行失败：{error}"}
        return result if isinstance(result, dict) else {"success": False, "message": "整理未返回结果"}

    def api_vue_organize_status(
            self, payload: Optional[Dict[str, Any]] = None
    ) -> dict:
        """整理台 API：整理状态与最近历史（阶段 C）。"""
        del payload
        try:
            return self._owner.organize_status()
        except Exception as error:  # noqa: BLE001 - 取状态异常返回失败
            return {"success": False, "message": f"读取整理状态失败：{error}"}

    def api_vue_organize_stop(
            self, payload: Optional[Dict[str, Any]] = None
    ) -> dict:
        """整理台 API：停止在途的整理扫描/执行（阶段 C）。"""
        del payload
        try:
            result = self._owner.organize_stop()
        except Exception as error:  # noqa: BLE001 - 停止异常返回失败
            return {"success": False, "message": f"停止整理失败：{error}"}
        return result if isinstance(result, dict) else {"success": False, "message": "整理未返回结果"}

    def api_vue_organize_history(
            self, payload: Optional[Dict[str, Any]] = None
    ) -> dict:
        """整理台 API：最近 20 条整理历史（阶段 C）。"""
        del payload
        try:
            return self._owner.organize_history()
        except Exception as error:  # noqa: BLE001 - 取历史异常返回失败
            return {"success": False, "message": f"读取整理历史失败：{error}"}

    def api_vue_organize_cleanup(
            self, payload: Optional[Dict[str, Any]] = None
    ) -> dict:
        """整理台 API：清理源目录下的空子目录（阶段 C）。"""
        try:
            result = self._owner.organize_cleanup(payload or {})
        except Exception as error:  # noqa: BLE001 - 清理异常返回失败
            return {"success": False, "message": f"清理空目录失败：{error}"}
        return result if isinstance(result, dict) else {"success": False, "message": "整理未返回结果"}

    def api_vue_strm_increment(
            self, payload: Optional[Dict[str, Any]] = None
    ) -> dict:
        """手动触发 STRM 增量补齐（阶段 C；后台线程执行）。"""
        del payload
        result = self._owner.run_strm_increment("手动")
        return {
            "success": bool(result.get("success")),
            "message": str(result.get("message") or ""),
        }

    def api_vue_cleanup_residue(
            self, payload: Optional[Dict[str, Any]] = None
    ) -> dict:
        """手动清理 cloud-transfer-* 残留（跨盘传输半截文件）。"""
        del payload
        try:
            result = self._owner.cleanup_transfer_residue("手动")
            freed = int(result.get("freed_bytes") or 0) / (1024 * 1024)
            message = (
                f"已清理 {result.get('deleted_files')} 个残留文件，"
                f"释放 {freed:.1f} MB"
                if result.get("deleted_files")
                else "没有可清理的残留文件"
            )
            if result.get("skipped_recent") or result.get("skipped_active"):
                message += (
                    f"（跳过未过期 {result.get('skipped_recent')} 组、"
                    f"任务中 {result.get('skipped_active')} 组）"
                )
            return {"success": True, "message": message, "data": result}
        except Exception as error:  # noqa: BLE001
            logger.error(f"清理跨盘缓存残留失败：{error}")
            return {"success": False, "message": str(error)}

    def api_vue_clear_cache(
            self, payload: Optional[Dict[str, Any]] = None
    ) -> dict:
        requested = (payload or {}).get("categories")
        categories = (
            self._CACHE_CATEGORIES
            if requested is None
            else {
                str(value).strip().lower()
                for value in requested
                if str(value).strip().lower() in self._CACHE_CATEGORIES
            }
        )
        if not categories:
            return {"success": False, "message": "请至少选择一项缓存内容"}
        counts: Dict[str, int] = {}
        try:
            if "search" in categories:
                if self._search_handler:
                    counts.update(self._search_handler.clear_search_cache())
                counts["magnet_metadata"] = clear_magnet_metadata_cache()
            if "cloud" in categories and (
                    self._cloud_drive and self._cloud_drive.supports(
                    CloudDriveCapability.CACHE_MAINTENANCE
            )
            ):
                cache_service = self._cloud_drive.require(
                    CloudDriveCapability.CACHE_MAINTENANCE
                )
                counts.update(cache_service.clear_cache())
            if "sync" in categories and self._sync_handler:
                counts.update(self._sync_handler.clear_runtime_cache())
            if "interface" in categories:
                counts["ui_options"] = clear_ui_options_cache()
            if "platform" in categories:
                counts.update(self.clear_platform_cache())
            total = sum(int(value or 0) for value in counts.values())
            logger.info(
                f"插件缓存已清理：{total} 项，分类={','.join(sorted(categories))}"
            )
            return {
                "success": True,
                "message": f"缓存已清理，共移除 {total} 项",
                "data": {
                    "categories": sorted(categories),
                    "counts": counts,
                },
            }
        except Exception as error:
            logger.error(f"清理插件缓存失败：{error}")
            return {"success": False, "message": str(error)}
