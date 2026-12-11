"""API 处理器：所有端点统一返回 ``{"success": bool, ...}``，不对外抛 500。"""

from __future__ import annotations

import logging
import os
import time
from typing import Any, Dict, List, Optional

try:
    from app.sdk.logging import logger
except ImportError:
    try:
        from app.log import logger
    except ImportError:
        logger = logging.getLogger(__name__)

from fastapi import Body, Request

from .config import (
    DEFAULT_CONFIG, PANSOU_CLOUD_TYPES, SECRET_KEYS,
    merge_config, normalize_config, sanitize_config,
)
from .gopeed_client import GopeedError
from .pansou_client import PanSouClient
from .gopeed_service import GopeedTaskService

__all__ = ["AssistXApi"]


def _body(payload: Any) -> Dict[str, Any]:
    return payload if isinstance(payload, dict) else {}


def _fail(message: str) -> Dict[str, Any]:
    return {"success": False, "message": str(message or "操作失败")}


def _safe_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _format_time(value: Any) -> str:
    try:
        return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(float(value)))
    except (TypeError, ValueError, OverflowError, OSError):
        return str(value or "")


def _status_label(status: Any) -> str:
    value = str(status or "").strip().lower()
    if value in {"done", "completed", "complete", "success", "finished", "seeding"}:
        return "完成"
    if value in {"paused", "pause", "stopped"}:
        return "已暂停"
    if value in {"failed", "error", "canceled", "cancelled", "aborted"}:
        return "失败"
    if value in {"queued", "pending", "waiting"}:
        return "等待"
    return "下载中"


def _task_view(task: Any) -> Dict[str, Any]:
    """Gopeed 原始任务 → 前端展示行（名称/状态/进度/大小/速度）。"""
    task = task if isinstance(task, dict) else {}
    meta = task.get("meta") if isinstance(task.get("meta"), dict) else {}
    req = meta.get("req") if isinstance(meta.get("req"), dict) else {}
    res = meta.get("res") if isinstance(meta.get("res"), dict) else {}
    opts = meta.get("opts") if isinstance(meta.get("opts"), dict) else {}
    progress = task.get("progress") if isinstance(task.get("progress"), dict) else {}
    labels = req.get("labels") if isinstance(req.get("labels"), dict) else {}
    downloaded = _safe_int(progress.get("downloaded"))
    size = _safe_int(res.get("size")) or _safe_int(task.get("size"))
    speed = _safe_int(task.get("speed")) or _safe_int(progress.get("speed"))
    return {
        "id": str(task.get("id") or ""),
        "name": str(task.get("name") or opts.get("name") or ""),
        "status": _status_label(task.get("status")),
        "raw_status": str(task.get("status") or ""),
        "percent": min(100.0, round(downloaded * 100 / size, 1)) if size > 0 else 0.0,
        "downloaded": downloaded,
        "size": size,
        "speed": speed,
        "tmdb_id": str(labels.get("assistx_tmdb_id") or ""),
        "season": labels.get("assistx_season"),
    }


class AssistXApi:
    """插件 API 端点集合，由主类 ``get_api()`` 注册。"""

    def __init__(
        self,
        config: Optional[Dict[str, Any]] = None,
        save_config_func=None,
        plugin=None,
    ):
        self.config = dict(DEFAULT_CONFIG)
        self._save_config_func = save_config_func
        self._plugin = plugin
        self.pansou_client: Optional[PanSouClient] = None
        self.gopeed_service: Optional[GopeedTaskService] = None
        if config:
            self.update_config(config)

    # -- 客户端生命周期 --

    def update_config(self, config: Dict[str, Any], *, force: bool = False) -> None:
        """应用已合并的完整配置并按需重建客户端。"""
        # 值类型归一化遵循插件配置的白名单转换
        merged = normalize_config(dict(self.config))
        merged.update({
            key: value for key, value in _body(config).items()
            if key in merged and value is not None
        })
        merged = normalize_config(merged)
        if merged == self.config and self.pansou_client is not None and not force:
            return
        self.config = merged
        self._rebuild_clients()

    def sync_from_plugin(self) -> None:
        """以宿主持久化为准确认运行时配置一致（只在宿主可读时）。"""
        plugin = self._plugin
        getter = getattr(plugin, "get_config", None)
        if not callable(getter):
            return
        try:
            host_config = getter()
        except Exception as error:  # noqa: BLE001 - 宿主不可读时沿用内存态
            logger.debug(f"读取宿主配置失败：{error}")
            return
        if (self._plugin is None or not isinstance(host_config, dict)
                or not host_config):
            return
        # 宿主返回的是无前缀键；旧版本/手工配置可能带前缀，统一剥掉。
        prefix = str(getattr(plugin, "plugin_config_prefix", "") or "")
        if prefix:
            host_config = {
                (key[len(prefix):] if key.startswith(prefix) else key): value
                for key, value in host_config.items()
            }
        host_config = {key: value for key, value in host_config.items()
                       if key in DEFAULT_CONFIG and value is not None
                       # 脱敏视图中的空串密钥不代表清空，一律不参与同步。
                       and not (key in SECRET_KEYS and not str(value or "").strip())}
        if not host_config:
            return
        merged = merge_config(self.config, host_config)
        if merged != self.config:
            self.config = merged
            self._sync_client_config()
        obj_dict = getattr(plugin, "__dict__", None)
        if isinstance(obj_dict, dict):
            obj_dict["_config"] = dict(merged)
            for key, value in merged.items():
                setattr(plugin, key, value)
            plugin._pansou_client = self.pansou_client

    def _sync_client_config(self) -> None:
        """把配置写回现有客户端，避免仅搜索范围变化时误重建会话。"""
        cfg = self.config
        client = self.pansou_client
        if client is not None:
            for attr, value in (
                ("base_url", str(cfg.get("pansou_url") or "").strip().rstrip("/")),
                ("username", str(cfg.get("pansou_username") or "")),
                ("password", str(cfg.get("pansou_password") or "")),
                ("auth_enabled", bool(cfg.get("pansou_auth_enabled"))),
                ("search_timeout", int(cfg.get("pansou_timeout") or 60)),
            ):
                if hasattr(client, attr):
                    setattr(client, attr, value)
        service = self.gopeed_service
        if service is not None:
            service.download_dir = str(cfg.get("gopeed_download_dir") or "").strip()
            service.max_concurrent = int(cfg.get("gopeed_max_concurrent") or 2)
            gopeed = getattr(service, "client", None)
            if gopeed is not None:
                if hasattr(gopeed, "_base_url"):
                    gopeed._base_url = str(cfg.get("gopeed_url") or "").strip().rstrip("/")
                if hasattr(gopeed, "_token"):
                    gopeed._token = str(cfg.get("gopeed_token") or "")

    def _rebuild_clients(self) -> None:
        cfg = self.config
        if self.pansou_client:
            self.pansou_client.close()
        self.pansou_client = PanSouClient(
            base_url=str(cfg.get("pansou_url") or ""),
            username=str(cfg.get("pansou_username") or ""),
            password=str(cfg.get("pansou_password") or ""),
            auth_enabled=bool(cfg.get("pansou_auth_enabled")),
            proxy=cfg.get("pansou_proxy") or None,
            search_timeout=int(cfg.get("pansou_timeout") or 60),
            get_data_func=getattr(self._plugin, "get_data", None),
            save_data_func=getattr(self._plugin, "save_data", None),
        )
        if self.gopeed_service and self.gopeed_service.client:
            self.gopeed_service.client.close()
        from .gopeed_client import GopeedClient

        self.gopeed_service = GopeedTaskService(
            client=GopeedClient(
                base_url=str(cfg.get("gopeed_url") or ""),
                token=str(cfg.get("gopeed_token") or ""),
            ),
            download_dir=str(cfg.get("gopeed_download_dir") or ""),
            max_concurrent=int(cfg.get("gopeed_max_concurrent") or 2),
        )

    def _ensure_fresh_client(self) -> Optional[PanSouClient]:
        """搜索前刷新宿主配置，并确保盘搜客户端使用最新配置。"""
        self.sync_from_plugin()
        cfg = normalize_config(self.config)
        if cfg != self.config:
            self.config = cfg
            self._rebuild_clients()
        if self.pansou_client is None:
            self._rebuild_clients()
        return self.pansou_client

    def _scope_debug(self) -> Dict[str, Any]:
        """返回运行时生效的搜索范围（仅非敏感键，供排查用）。"""
        return {
            "cloud_types": list(self.config.get("pansou_cloud_types") or []),
            "channels": list(self.config.get("pansou_channels") or []),
            "plugins": list(self.config.get("pansou_plugins") or []),
        }

    @staticmethod
    def _as_options(values: Any) -> List[Dict[str, str]]:
        """把健康接口的插件/频道字符串列表映射为去重的 {title, value}。"""
        if not isinstance(values, (list, tuple, set)):
            return []
        unique = list(dict.fromkeys(
            str(value).strip() for value in values if str(value or "").strip()
        ))
        return [{"title": value, "value": value} for value in unique]

    def close(self) -> None:
        if self.pansou_client:
            self.pansou_client.close()
            self.pansou_client = None
        if self.gopeed_service and self.gopeed_service.client:
            self.gopeed_service.client.close()
        self.gopeed_service = None

    # -- 搜索 / 下载 / 任务 --

    async def search(self, payload: Any = Body(default=None)) -> Dict[str, Any]:
        """POST /search：关键词搜索盘搜资源。"""
        body = _body(payload)
        keyword = str(body.get("keyword") or "").strip()
        if not keyword:
            return _fail("搜索关键词不能为空")
        media_id = str(body.get("media_id") or "").strip()
        client = self._ensure_fresh_client()
        if not client:
            return _fail("盘搜客户端未初始化")
        result = client.request_search(
            keyword=keyword,
            plugins=self.config.get("pansou_plugins") or [],
            channels=self.config.get("pansou_channels") or [],
            cloud_types=self.config.get("pansou_cloud_types") or [],
        )
        if result.get("error"):
            return _fail(result["error"])
        items = []
        for row in result.get("results") or []:
            if not isinstance(row, dict):
                continue
            links = row.get("links") or []
            for link in links if isinstance(links, list) else []:
                if not isinstance(link, dict):
                    continue
                items.append({
                    "title": str(link.get("work_title") or row.get("title") or "").strip(),
                    "resource_type": str(link.get("type") or "unknown"),
                    "size": "",  # PanSou 无统一大小字段，保留兼容
                    "share_url": str(link.get("url") or ""),
                    "password": str(link.get("password") or ""),
                    "source": str(row.get("source") or ""),
                    "datetime": str(row.get("datetime") or ""),
                    "files": [],
                })
        return {
            "success": True,
            "data": {
                "keyword": keyword,
                "media_id": media_id,
                "total": result.get("total", len(items)),
                "items": items,
            },
        }

    async def download(self, payload: Any = Body(default=None)) -> Dict[str, Any]:
        """POST /download：按分享链接与勾选文件创建 Gopeed 任务。"""
        body = _body(payload)
        share_url = str(body.get("share_url") or "").strip()
        if not share_url:
            return _fail("分享链接不能为空")
        file_ids = body.get("file_ids")
        if file_ids is not None and not isinstance(file_ids, (list, tuple)):
            return _fail("file_ids 必须是列表")
        if not self.gopeed_service:
            return _fail("Gopeed 客户端未初始化")
        try:
            result = self.gopeed_service.download(
                share_url=share_url,
                file_ids=file_ids,
                name=str(body.get("name") or ""),
            )
            return {"success": True, "data": result}
        except GopeedError as error:
            logger.warning(f"创建 Gopeed 任务失败：{error}")
            return _fail(str(error))
        except Exception as error:  # noqa: BLE001
            logger.error(f"创建下载任务失败：{error}")
            return _fail(f"创建下载任务失败：{error}")

    # -- 拆包取交集 + 按 MP 缺集下载（v2.0.0） --

    @staticmethod
    def _pack_payload(body: Dict[str, Any]) -> tuple[List[str], Any, Any, str, str]:
        urls = [
            str(item).strip() for item in (body.get("share_urls") or [])
            if str(item or "").strip()
        ]
        return (
            urls, body.get("tmdb_id"), body.get("season"),
            str(body.get("media_type") or "tv"),
            str(body.get("title") or "").strip(),
        )

    async def pack_plan(self, payload: Any = Body(default=None)) -> Dict[str, Any]:
        """POST /pack/plan：只算不下载，预览拆包取交集 + MP 缺集结果。"""
        from .pack_select import plan_pack_download

        body = _body(payload)
        urls, tmdb_id, season, media_type, title = self._pack_payload(body)
        if not urls:
            return _fail("share_urls 不能为空")
        try:
            plan = plan_pack_download(
                urls, tmdb_id=tmdb_id, season=season, plugin=self._plugin,
                media_type=media_type, title=title,
            )
        except Exception as error:  # noqa: BLE001
            logger.warning(f"拆包预览失败：{type(error).__name__}: {error}")
            return _fail(f"拆包预览失败：{error}")
        return {"success": True, "data": plan}

    async def pack_download(self, payload: Any = Body(default=None)) -> Dict[str, Any]:
        """POST /pack/download：拆包取交集并按 MP 缺集建 Gopeed 任务。"""
        from .pack_select import download_pack

        body = _body(payload)
        urls, tmdb_id, season, media_type, title = self._pack_payload(body)
        if not urls:
            return _fail("share_urls 不能为空")
        try:
            result = download_pack(
                urls, tmdb_id=tmdb_id, season=season, plugin=self._plugin,
                name=str(body.get("name") or ""), media_type=media_type,
                title=title,
            )
        except GopeedError as error:
            return _fail(str(error))
        except Exception as error:  # noqa: BLE001
            logger.warning(f"拆包下载失败：{type(error).__name__}: {error}")
            return _fail(f"拆包下载失败：{error}")
        return {"success": True, "data": result}

    async def mp_missing(
        self, tmdb_id: Any = None, season: Any = 1, media_type: str = "tv"
    ) -> Dict[str, Any]:
        """GET /mp/missing：只看 MP 缺集（调试用），None 表示不限制。"""
        from .mp_missing import missing_episodes

        try:
            episodes = missing_episodes(tmdb_id, media_type, season)
        except Exception as error:  # noqa: BLE001
            logger.warning(f"查询 MP 缺集失败：{type(error).__name__}: {error}")
            return _fail(f"查询 MP 缺集失败：{error}")
        return {
            "success": True,
            "data": {
                "tmdb_id": str(tmdb_id or ""),
                "season": season,
                "media_type": media_type,
                "missing": episodes,
                "unrestricted": episodes is None,
            },
        }

    async def tasks(self) -> Dict[str, Any]:
        """GET /tasks：Gopeed 任务列表与进度。"""
        if not self.gopeed_service:
            return _fail("Gopeed 客户端未初始化")
        try:
            return {"success": True, "data": {"tasks": self.gopeed_service.list_tasks()}}
        except GopeedError as error:
            return _fail(str(error))
        except Exception as error:  # noqa: BLE001
            logger.error(f"读取 Gopeed 任务失败：{error}")
            return _fail(f"读取任务列表失败：{error}")

    async def _task_action(self, task_id: Any, action: str) -> Dict[str, Any]:
        task_id = str(task_id or "").strip()
        if not task_id:
            return _fail("任务 ID 不能为空")
        if not self.gopeed_service:
            return _fail("Gopeed 客户端未初始化")
        try:
            if action == "pause":
                self.gopeed_service.pause_task(task_id)
            elif action == "resume":
                self.gopeed_service.resume_task(task_id)
            else:
                self.gopeed_service.delete_task(task_id)
            return {"success": True, "data": {"task_id": task_id, "action": action}}
        except GopeedError as error:
            return _fail(str(error))
        except Exception as error:  # noqa: BLE001
            logger.error(f"任务操作失败：{error}")
            return _fail(f"任务操作失败：{error}")

    async def task_pause(self, payload: Any = Body(default=None)) -> Dict[str, Any]:
        return await self._task_action(_body(payload).get("task_id"), "pause")

    async def task_resume(self, payload: Any = Body(default=None)) -> Dict[str, Any]:
        return await self._task_action(_body(payload).get("task_id"), "resume")

    async def task_delete(self, payload: Any = Body(default=None)) -> Dict[str, Any]:
        return await self._task_action(_body(payload).get("task_id"), "delete")

    # -- v2.4.0：下载管理 / 整理记录 --

    def _ready_dir(self) -> str:
        self.sync_from_plugin()
        ready_dir = str(self.config.get("transfer_ready_dir") or "/downloads/ready").rstrip("/")
        return ready_dir or "/downloads/ready"

    def _transfer_records(self) -> List[Dict[str, Any]]:
        plugin = self._plugin
        watcher = getattr(plugin, "_organize_watcher", None) if plugin is not None else None
        getter = getattr(watcher, "transfer_records", None)
        if not callable(getter):
            return []
        try:
            return list(getter() or [])
        except Exception as error:  # noqa: BLE001 - 记录不可读不影响接口
            logger.debug(f"读取中转记录失败：{type(error).__name__}: {error}")
            return []

    async def transfer_ready(self) -> Dict[str, Any]:
        """返回真实整理记录；旧中转文件只显示待核对，不推断入库成功。"""
        state_labels = {
            "pending": "等待整理", "no_source_file": "等待源文件",
            "downloaded": "等待整理", "waiting_source": "等待源文件",
            "submitting": "正在提交", "submitted": "MP 已接收",
            "accepted": "MP 已接收", "running": "整理中",
            "succeeded": "已入库", "organized": "已入库",
            "failed": "整理失败", "retry_wait": "等待重试",
            "unknown": "结果待确认", "manual_review": "需要核对",
            "skipped": "已跳过",
        }
        items = []
        known_paths = set()
        for raw in self._transfer_records():
            item = dict(raw)
            state = str(item.get("state") or item.get("status") or "unknown")
            source = str(item.get("source_path") or "")
            item.update(state=state, status=state_labels.get(state, "结果待确认"),
                        name=os.path.basename(source) or item.get("name") or "未知文件")
            reasons = {"legacy_processed": "旧版本已处理任务，待核对，不自动重复整理",
                       "manifest_identity_review": "文件季集信息不明确或与下载身份冲突，请在 MP 核对",
                       "no_source_file": "下载已完成，等待对应源文件可见",
                       "source_size_mismatch": "源文件大小与下载清单不一致，等待核对",
                       "interrupted_submission": "上次提交中断，正在核对 MP 结果"}
            item["message"] = item.get("message") or item.get("error") or reasons.get(item.get("reason"), "")
            item["record_id"] = item.get("record_id") or item.get("key") or ""
            known_paths.add(source)
            items.append(item)
        ready_dir = self._ready_dir()
        try:
            with os.scandir(ready_dir) as entries:
                for entry in entries:
                    if not entry.is_file() or entry.path in known_paths:
                        continue
                    stat = entry.stat()
                    items.append({
                        "name": entry.name, "source_path": entry.path, "size": stat.st_size,
                        "updated_at": stat.st_mtime, "state": "manual_review",
                        "status": "旧中转文件待核对", "legacy": True,
                        "message": "旧版本遗留文件，请在 MP 手动预览并整理；不会自动重复提交。",
                    })
        except OSError:
            pass
        items.sort(key=lambda row: float(row.get("updated_at") or 0), reverse=True)
        return {"success": True, "data": {"items": items, "total": len(items), "mode": "direct"}}


    async def transfer_retry(self, payload: Any = Body(default=None)) -> Dict[str, Any]:
        """仅重试明确未在 MP 执行中的失败文件。"""
        record_id = str(_body(payload).get("record_id") or "").strip()
        watcher = getattr(self._plugin, "_organize_watcher", None)
        if not watcher or not record_id:
            return _fail("整理服务未启动或记录 ID 为空")
        import asyncio
        try:
            accepted = await asyncio.to_thread(watcher.retry_file, record_id)
        except Exception as error:
            logger.warning("重试整理失败：%s", type(error).__name__)
            return _fail("重试失败，请查看整理记录")
        if not accepted:
            return _fail("该任务已提交或结果尚未确认，请先在 MP 核对整理状态")
        return {"success": True, "message": "已重试，请刷新整理记录"}

    async def downloads_active(self) -> Dict[str, Any]:
        """GET /downloads/active：Gopeed 原始任务的 JSON 视图（下载管理页）。"""
        if not self.gopeed_service:
            return _fail("Gopeed 客户端未初始化")
        try:
            tasks = self.gopeed_service.list_raw_tasks()
        except GopeedError as error:
            return _fail(str(error))
        except Exception as error:  # noqa: BLE001
            logger.error(f"读取下载任务失败：{error}")
            return _fail(f"读取任务列表失败：{error}")
        rows = [_task_view(task) for task in tasks or []]
        rows.sort(key=lambda row: row["id"])
        return {"success": True, "data": {"tasks": rows, "total": len(rows)}}

    async def downloads_action(
        self, task_id: Any, action: str
    ) -> Dict[str, Any]:
        """POST /downloads/{id}/pause|resume|delete：包装已有 Gopeed 操作。"""
        if action not in {"pause", "resume", "delete"}:
            return _fail("不支持的操作")
        return await self._task_action(task_id, action)

    async def downloads_pause(self, task_id: str = "") -> Dict[str, Any]:
        """POST /downloads/{task_id}/pause。"""
        return await self.downloads_action(task_id, "pause")

    async def downloads_resume(self, task_id: str = "") -> Dict[str, Any]:
        """POST /downloads/{task_id}/resume。"""
        return await self.downloads_action(task_id, "resume")

    async def downloads_delete(self, task_id: str = "") -> Dict[str, Any]:
        """POST /downloads/{task_id}/delete。"""
        return await self.downloads_action(task_id, "delete")

    # -- 状态 / 配置 --

    async def status(self) -> Dict[str, Any]:
        """GET /status：盘搜与 Gopeed 连通性。"""
        pansou_ok, pansou_error = False, ""
        gopeed_ok, gopeed_error = False, ""
        if self.pansou_client:
            health = self.pansou_client.health()
            pansou_ok = str(health.get("status") or "").lower() == "ok"
            pansou_error = str(health.get("error") or "")
        else:
            pansou_error = "盘搜客户端未初始化"
        if self.gopeed_service:
            try:
                self.gopeed_service.client.info()
                gopeed_ok = True
            except GopeedError as error:
                gopeed_error = str(error)
            except Exception as error:  # noqa: BLE001
                gopeed_error = f"连接失败：{error}"
        else:
            gopeed_error = "Gopeed 客户端未初始化"
        return {
            "success": True,
            "data": {
                "pansou": {"ok": pansou_ok, "error": pansou_error},
                "gopeed": {"ok": gopeed_ok, "error": gopeed_error},
            },
        }

    async def pansou_options(self) -> Dict[str, Any]:
        """GET /pansou/options：动态读取 plugins/channels 并给出 cloud_types。

        失败时返回空列表 + error 字段，不向外抛 500。
        """
        options: Dict[str, Any] = {
            "plugins": [],
            "channels": [],
            "cloud_types": list(PANSOU_CLOUD_TYPES),
        }
        client = self._ensure_fresh_client()
        if not client:
            options["error"] = "盘搜客户端未初始化"
            return {"success": True, "data": options}
        try:
            health = client.health()
        except Exception as error:  # noqa: BLE001 - 健康探测不能影响设置页
            options["error"] = f"读取盘搜选项失败：{error}"
            return {"success": True, "data": options}
        if str(health.get("status") or "").lower() == "error" or health.get("error"):
            options["error"] = str(health.get("error") or "健康检查失败")
        options["plugins"] = self._as_options(health.get("plugins"))
        options["channels"] = self._as_options(health.get("channels"))
        return {"success": True, "data": options}

    async def torrent(self, sid: str = "", sig: str = "") -> Any:
        """GET /torrent：合成种子接口（匿名，靠 sid + HMAC 签名鉴权）。

        直接委托给 mp_search.api_torrent，避免复制验签/快照逻辑。
        """
        from .mp_search import api_torrent

        return api_torrent(self._plugin, sid=sid, sig=sig)

    async def get_config(self) -> Dict[str, Any]:
        """GET /config：返回脱敏后的当前配置 + 运行时诊断。"""
        self.sync_from_plugin()
        return {"success": True, "data": sanitize_config(self.config),
                "debug": self._scope_debug()}

    async def save_config(self, payload: Any = Body(default=None)) -> Dict[str, Any]:
        """POST /config：只保存显式提交的键（密钥空串 = 未修改）。"""
        body = _body(payload)
        try:
            merged = merge_config(self.config, body)
            if self._save_config_func:
                # 宿主 update_config 只接受显式提交的键：剔除脱敏空串密钥，
                # 未出现的键也不写回，避免把空串覆盖到持久化配置。
                patch = {
                    key: value for key, value in body.items()
                    if key in DEFAULT_CONFIG
                    and not (key in SECRET_KEYS and not str(value or "").strip())
                }
                self._save_config_func(patch)
            self.update_config(merged, force=True)
        except Exception as error:  # noqa: BLE001
            logger.error(f"保存插件配置失败：{error}")
            return _fail(f"保存配置失败：{error}")
        return {"success": True, "data": sanitize_config(self.config),
                "debug": self._scope_debug()}
