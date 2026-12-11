"""助手 X 插件入口。"""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional, Tuple

try:
    from app.sdk.logging import logger
except ImportError:
    try:
        from app.log import logger
    except ImportError:
        logger = logging.getLogger(__name__)

try:
    from app.sdk.plugin import _PluginBase
except ImportError:  # 测试桩：无 MP 宿主时提供最小基类
    class _PluginBase:
        def __init__(self, *args, **kwargs):
            pass

        def get_config(self) -> Dict[str, Any]:
            return {}

        def save_config(self, config: Dict[str, Any]) -> None:
            pass

        def get_data(self, key: str) -> Any:
            return None

        def save_data(self, key: str, value: Any) -> None:
            pass

try:
    from app.schemas.types import SystemConfigKey
except ImportError:  # 测试桩/老宿主无宿主枚举
    SystemConfigKey = None  # type: ignore[assignment]

from .core.api import AssistXApi
from .core.config import DEFAULT_CONFIG, merge_config, normalize_config, sanitize_config
from .core.downloader_view import (
    DOWNLOADER_NAME, DOWNLOADER_TYPE,
    ensure_downloader_entry, remove_downloader_entry,
)
from .core.events import AssistXEvents
from .core.hook import install_search_takeover, restore_search_takeover

__all__ = ["AssistX"]

# 供静态预检读取的字面量版本（MP 本地安装要求 plugin_version 为字面量）
PLUGIN_VERSION = "2.5.0"


class AssistX(_PluginBase):
    """极简 MoviePilot 插件：盘搜资源搜索 + Gopeed 下载。"""

    plugin_name = "助手 X"
    plugin_desc = "搜索网盘资源，使用 Gopeed 一键下载到本地。"
    plugin_icon = "mdi-download-multiple"
    plugin_version = "2.5.0"
    plugin_author = "muse-acp"
    author_url = "https://github.com/"
    plugin_config_prefix = "zhushoux_"
    plugin_order = 50
    auth_level = 1

    def __init__(self, config: dict = None):
        super().__init__()
        self._config = normalize_config(config if config is not None else self.get_config())
        # 配置属性（白名单约束，init_plugin 时 setattr）
        for key, value in self._config.items():
            setattr(self, key, value)
        self.api = AssistXApi(
            config=self._config,
            save_config_func=self._persist_config,
            plugin=self,
        )
        # 下载完成后提交 MP 原生整理并跟踪结果的轮询器。
        self._organize_watcher = None

    def _persist_config(self, config: Dict[str, Any]) -> None:
        """持久化已合并的完整配置（API 层已按“未提交键保留”规则合并）。"""
        merged = merge_config(self._config, config or {})
        self._config = merged
        for key, value in merged.items():
            setattr(self, key, value)
        self.api.update_config(merged, force=True)
        self._pansou_client = self.api.pansou_client
        try:
            self.update_config(merged)
        except AttributeError:
            # 测试桩/老宿主无 update_config：内存态已更新，不阻断
            pass
        self._ensure_downloader_entry()
        self._restart_organize_watcher()

    # -- 下载器条目登记（MP 下载管理页显示 Gopeed 标签） --

    def _downloader_key(self) -> Any:
        """宿主下载器系统配置键；无宿主枚举时返回 None。"""
        return getattr(SystemConfigKey, "Downloaders", None) if SystemConfigKey else None

    def _ensure_downloader_entry(self) -> None:
        """把 Gopeed 登记为 MP 第三方下载器（幂等，失败只告警）。"""
        key = self._downloader_key()
        systemconfig = getattr(self, "systemconfig", None)
        if key is None or systemconfig is None:
            return
        try:
            current = systemconfig.get(key) or []
            updated = ensure_downloader_entry(
                list(current), name=DOWNLOADER_NAME, type_name=DOWNLOADER_TYPE
            )
            if updated == [dict(item) for item in current if isinstance(item, dict)]:
                return
            systemconfig.set(key, updated)
        except Exception as error:  # noqa: BLE001 - 只影响下载页标签，不阻断插件
            logger.warning(f"登记 Gopeed 下载器条目失败：{type(error).__name__}: {error}")

    def _remove_downloader_entry(self) -> None:
        """精确移除本插件登记的 Gopeed 下载器条目（停止服务时调用）。"""
        key = self._downloader_key()
        systemconfig = getattr(self, "systemconfig", None)
        if key is None or systemconfig is None:
            return
        try:
            current = systemconfig.get(key) or []
            kept = remove_downloader_entry(
                list(current), name=DOWNLOADER_NAME, type_name=DOWNLOADER_TYPE
            )
            if len(kept) == len([item for item in current if isinstance(item, dict)]):
                return
            systemconfig.set(key, kept)
        except Exception as error:  # noqa: BLE001 - 停机清理失败不阻断
            logger.warning(f"移除 Gopeed 下载器条目失败：{type(error).__name__}: {error}")

    # -- 下载后原生整理与逐文件状态 --

    def _list_gopeed_raw_tasks(self) -> List[Dict[str, Any]]:
        """读取 Gopeed 原始任务列表（保留 meta，供轮询器取落盘路径/labels）。"""
        api = getattr(self, "api", None)
        service = getattr(api, "gopeed_service", None) if api is not None else None
        if service is None:
            return []
        getter = getattr(service, "list_raw_tasks", None)
        if callable(getter):
            try:
                return list(getter() or [])
            except Exception as error:  # noqa: BLE001 - Gopeed 离线时跳过
                logger.debug(f"读取 Gopeed 原始任务失败：{type(error).__name__}: {error}")
                return []
        client = getattr(service, "client", None)
        if client is not None:
            try:
                return list(client.list_tasks() or [])
            except Exception as error:  # noqa: BLE001
                logger.debug(f"读取 Gopeed 任务失败：{type(error).__name__}: {error}")
        return []

    def _load_processed_tasks(self) -> set:
        """从插件持久化数据读回已处理任务 id 集合（重启后不重复整理）。"""
        try:
            data = self.get_data("mp_organize_processed")
        except Exception:  # noqa: BLE001 - 读不到按空集合
            data = None
        if isinstance(data, (list, tuple, set)):
            return {str(item) for item in data if str(item or "").strip()}
        return set()

    def _save_processed_tasks(self, task_id: str = "") -> None:
        """把轮询器已处理任务 id（最近 500 条）持久化到插件数据。"""
        watcher = getattr(self, "_organize_watcher", None)
        if watcher is None:
            return
        try:
            self.save_data("mp_organize_processed", watcher.processed_ids(limit=500))
        except Exception as error:  # noqa: BLE001 - 持久化失败不影响整理
            logger.debug(f"持久化已处理任务失败：{type(error).__name__}: {error}")

    def _ensure_mp_monitor_setup(self) -> None:
        """兼容旧调用；直接整理模式不再自动改写 MP 目录或开启监控。"""
        return None

    def _load_organize_state(self) -> Dict[str, Any]:
        state = self.get_data("mp_organize_state_v1")
        return state if isinstance(state, dict) else {}

    def _save_organize_state(self, state: Dict[str, Any]) -> None:
        # 持久化失败必须阻止提交，避免重启后丢失幂等记录。
        self.save_data("mp_organize_state_v1", state)

    def _restart_organize_watcher(self) -> None:
        """下载完成后直接提交 MP 原生整理并恢复逐文件状态。"""
        if not self._stop_organize_watcher():
            logger.warning("旧整理线程尚未退出，暂不创建第二个整理线程")
            return
        if not bool(self._config.get("organize_after_download", True)):
            logger.info("下载后自动整理已关闭")
            return
        from .core.task_watch import OrganizeWatcher

        try:
            interval = int(self._config.get("organize_poll_interval_seconds", 30) or 30)
        except (TypeError, ValueError):
            interval = 30
        watcher = OrganizeWatcher(
            list_tasks_fn=self._list_gopeed_raw_tasks,
            interval=interval,
            processed=self._load_processed_tasks(),
            on_processed=self._save_processed_tasks,
            load_state_fn=self._load_organize_state,
            save_state_fn=self._save_organize_state,
        )
        self._organize_watcher = watcher
        watcher.start()

    def _stop_organize_watcher(self) -> bool:
        watcher = getattr(self, "_organize_watcher", None)
        if watcher is not None:
            try:
                if watcher.stop() is False:
                    return False
            except Exception as error:  # noqa: BLE001
                logger.warning(f"停止下载后整理轮询失败：{type(error).__name__}: {error}")
                return False
        self._organize_watcher = None
        return True

    # -- 生命周期 --

    def init_plugin(self, config: dict = None) -> None:
        """应用配置并初始化客户端（完整配置走“缺省回落默认”语义）。"""
        if isinstance(config, dict):
            self._config = merge_config(self._config, config)
            for key, value in self._config.items():
                setattr(self, key, value)
        self.api.update_config(self._config, force=True)
        self._pansou_client = self.api.pansou_client
        if bool(self._config.get("mp_search_enabled", True)):
            install_search_takeover(self)
        self._ensure_downloader_entry()
        self._restart_organize_watcher()
        logger.info("助手 X 初始化完成")

    def stop_service(self) -> bool:
        """释放 HTTP 会话、精确恢复搜索钩子并移除下载器条目。"""
        self._stop_organize_watcher()
        restore_search_takeover(self)
        self._remove_downloader_entry()
        try:
            if self.api:
                self.api.close()
            return True
        except Exception as error:  # noqa: BLE001
            logger.error(f"助手 X 停止失败：{error}")
            return False

    def get_state(self) -> bool:
        return bool(getattr(self, "enabled", True))

    # -- MP v3 契约 --

    @staticmethod
    def get_render_mode() -> Tuple[str, str]:
        """Vue 模块联邦渲染模式，资源目录 dist/assets。"""
        return "vue", "dist/assets"

    def get_form(self) -> Tuple[Optional[List[dict]], Dict[str, Any]]:
        """Vue 模式：返回默认配置字典。"""
        return None, dict(DEFAULT_CONFIG)

    def get_page(self) -> Optional[List[dict]]:
        """Vue 模式不使用 Vuetify 页面定义。"""
        return None

    def get_service(self) -> List[Dict[str, Any]]:
        return AssistXEvents.get_service()

    def get_command(self) -> List[Dict[str, Any]]:
        return AssistXEvents.get_command()

    def get_api(self) -> List[Dict[str, Any]]:
        """注册插件 API 路由。"""
        api = self.api
        return [
            {"path": "/search", "endpoint": api.search, "methods": ["POST"], "auth": "bear", "summary": "盘搜资源搜索"},
            {"path": "/download", "endpoint": api.download, "methods": ["POST"], "auth": "bear", "summary": "创建 Gopeed 下载任务"},
            {"path": "/tasks", "endpoint": api.tasks, "methods": ["GET"], "auth": "bear", "summary": "Gopeed 任务列表"},
            {"path": "/task/pause", "endpoint": api.task_pause, "methods": ["POST"], "auth": "bear", "summary": "暂停任务"},
            {"path": "/task/resume", "endpoint": api.task_resume, "methods": ["POST"], "auth": "bear", "summary": "继续任务"},
            {"path": "/task/delete", "endpoint": api.task_delete, "methods": ["POST"], "auth": "bear", "summary": "删除任务"},
            {"path": "/downloads/active", "endpoint": api.downloads_active, "methods": ["GET"], "auth": "bear", "summary": "下载管理：Gopeed 任务列表"},
            {"path": "/downloads/{task_id}/pause", "endpoint": api.downloads_pause, "methods": ["POST"], "auth": "bear", "summary": "暂停下载任务"},
            {"path": "/downloads/{task_id}/resume", "endpoint": api.downloads_resume, "methods": ["POST"], "auth": "bear", "summary": "继续下载任务"},
            {"path": "/downloads/{task_id}/delete", "endpoint": api.downloads_delete, "methods": ["POST"], "auth": "bear", "summary": "删除下载任务"},
            {"path": "/transfer/ready", "endpoint": api.transfer_ready, "methods": ["GET"], "auth": "bear", "summary": "逐文件整理记录与 MP 结果"},
            {"path": "/transfer/retry", "endpoint": api.transfer_retry, "methods": ["POST"], "auth": "bear", "summary": "重试明确未提交的失败整理"},
            {"path": "/status", "endpoint": api.status, "methods": ["GET"], "auth": "bear", "summary": "服务连通状态"},
            {"path": "/pansou/options", "endpoint": api.pansou_options, "methods": ["GET"], "auth": "bear", "summary": "盘搜插件/频道/网盘选项"},
            {"path": "/pack/plan", "endpoint": api.pack_plan, "methods": ["POST"], "auth": "bear", "summary": "拆包取交集预览（只算不下载）"},
            {"path": "/pack/download", "endpoint": api.pack_download, "methods": ["POST"], "auth": "bear", "summary": "拆包取交集并按 MP 缺集下载"},
            {"path": "/mp/missing", "endpoint": api.mp_missing, "methods": ["GET"], "auth": "bear", "summary": "查询 MP 订阅缺集"},
            {"path": "/config", "endpoint": api.get_config, "methods": ["GET"], "auth": "bear", "summary": "读取脱敏配置"},
            {"path": "/config", "endpoint": api.save_config, "methods": ["POST"], "auth": "bear", "summary": "保存配置"},
            {"path": "/torrent", "endpoint": api.torrent, "methods": ["GET"], "allow_anonymous": True, "summary": "合成种子（签名鉴权）"},
        ]

    # -- MP 原生搜索 / 下载模块 --

    def search_torrents(self, site=None, keyword=None, mtype=None, cat=None,
                        page=0, *args, **kwargs):
        """MP 搜索页入口：委托给 core.mp_search。"""
        from .core.mp_search import search_torrents

        return search_torrents(
            self, site=site, keyword=keyword, mtype=mtype, cat=cat, page=page,
            *args, **kwargs,
        )

    def api_torrent(self, sid: str = "", sig: str = ""):
        """MP 拉合成种子的入口（匿名端点）。"""
        from .core.mp_search import api_torrent

        return api_torrent(self, sid=sid, sig=sig)

    def download(self, content=None, download_dir=None, *args, **kwargs):
        """MP 下载入口：只接管本插件合成种子。"""
        from .core.mp_downloader import download

        return download(self, content, download_dir, *args, **kwargs)

    def list_torrents(self, status=None, hashs=None, downloader=None,
                      *args, **kwargs):
        """MP 下载页任务列表：返回 Gopeed 任务（按状态过滤）。"""
        from .core.mp_downloader import list_torrents

        return list_torrents(
            self, status=status, hashs=hashs, downloader=downloader,
            *args, **kwargs,
        )

    def delete_task(self, *args, **kwargs):
        from .core.mp_downloader import delete_task

        return delete_task(self, *args, **kwargs)

    def pause_task(self, *args, **kwargs):
        from .core.mp_downloader import pause_task

        return pause_task(self, *args, **kwargs)

    def resume_task(self, *args, **kwargs):
        from .core.mp_downloader import resume_task

        return resume_task(self, *args, **kwargs)

    def get_module(self) -> Dict[str, Any]:
        """向 MP v3 声明搜索/下载/任务管理能力（模块合同）。"""
        return {
            "search_torrents": self.search_torrents,
            "download": self.download,
            "list_torrents": self.list_torrents,
            "delete_task": self.delete_task,
            "pause_task": self.pause_task,
            "resume_task": self.resume_task,
        }

    # -- 配置快捷访问 --

    def get_safe_config(self) -> Dict[str, Any]:
        return sanitize_config(self._config)
