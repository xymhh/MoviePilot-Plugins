"""Emby 媒体信息提取：触发神医助手注册的 Emby 计划任务。

媒体库刷新后，对缺媒体信息的新文件按路径触发 Emby 的 ``Extract MediaInfo``
计划任务（神医助手注册的标准计划任务）。只调 Emby 标准计划任务接口
（``GET /emby/ScheduledTasks`` + ``POST /emby/ScheduledTasks/Running/{id}``），
社区版就能用，**不需要 PRO**。

注意：CSX 没有第二通道——全仓库没有 ``SyncMediaInfo`` / ``P115Center``，
那是 115STRM X 的“中心服务查询 + 推送”路径，不要在这里补中心服务。
本模块只有 Emby 任务触发这一路。

触发语义（与 ``subscribe/engine/media_server.py`` 一致）：
- 任务名 ``Extract MediaInfo``；同一台服务器 300 秒冷却（5 分钟内最多触发一次）；
- 按 Emby 视角路径查 ``/emby/Items`` 精确匹配文件，找不到时最多 4 次尝试
  （首次 + 3 次重试）；Timer 首次 10 秒、重试 15 秒；等待队列上限 256。
- #46 strm：文件已找到、只是触发 POST 失败时，有限延迟重试一次
  （15 秒后），仍失败就放弃，不无限制重试。
"""

from __future__ import annotations

import time
from pathlib import Path
from threading import RLock, Timer
from typing import Any, Callable, Dict, Optional, Tuple

from app.log import logger
from app.utils.http import RequestUtils

from ...utils.path_map import map_local_to_server_path

try:
    from app.helper.mediaserver import MediaServerHelper
except ImportError:  # MP v3 新路径
    from app.application.mediaserver import MediaServerHelper

#: 神医助手在 Emby「计划任务」里注册的任务名。
MEDIAINFO_TASK_NAME = "Extract MediaInfo"
#: 同一媒体服务器触发该任务的冷却时间（秒），避免成批剧集反复触发全库任务。
MEDIAINFO_TASK_COOLDOWN_SECONDS = 300.0
#: 按路径找不到文件时的最多尝试次数（首次 + 3 次重试）。
MEDIAINFO_MAX_ATTEMPTS = 4
#: 首次调度的等待秒数（等 Emby 先把新文件入库）。
MEDIAINFO_FIRST_DELAY_SECONDS = 10
#: 重试调度的等待秒数。
MEDIAINFO_RETRY_DELAY_SECONDS = 15
#: 等待队列上限，超了丢最早的。
MEDIAINFO_TIMER_LIMIT = 256

__all__ = [
    "MEDIAINFO_TASK_NAME",
    "MEDIAINFO_TASK_COOLDOWN_SECONDS",
    "MEDIAINFO_MAX_ATTEMPTS",
    "MEDIAINFO_FIRST_DELAY_SECONDS",
    "MEDIAINFO_RETRY_DELAY_SECONDS",
    "MEDIAINFO_TIMER_LIMIT",
    "EmbyMediainfoTrigger",
    "emby_refresh_connection",
]


def emby_refresh_connection(service: Any) -> Optional[Tuple[str, str]]:
    """读取 Emby 刷新所需连接信息（host, api_key），不依赖用户 ID。"""
    emby_config = service.config.config or {}
    instance = service.instance
    host = str(
        emby_config.get("host") or getattr(instance, "_host", "") or ""
    ).strip().rstrip("/")
    api_key = str(
        emby_config.get("apikey") or getattr(instance, "_apikey", "") or ""
    ).strip()
    if not host or not api_key:
        return None
    if not host.startswith(("http://", "https://")):
        host = f"http://{host}"
    return host, api_key


class EmbyMediainfoTrigger:
    """Emby 媒体信息提取任务的触发器：调度 + 按路径查找 + 触发计划任务。

    依赖全部可注入（单测可传替身，不发真实请求）：
    - ``connection_fn(name)``：取 ``(host, api_key, user_id)``，无则 ``None``；
    - ``request_fn(url, params, method, timeout)``：返回 ``(response, 错误描述)``。
    不传时走 MP 的 ``MediaServerHelper`` / ``RequestUtils`` 默认实现。
    全部方法是实例方法。
    """

    def __init__(
        self,
        path_mappings: str = "",
        connection_fn: Optional[Callable[[str], Any]] = None,
        request_fn: Optional[Callable[..., Tuple[Any, Optional[str]]]] = None,
    ):
        self.path_mappings = str(path_mappings or "")
        self._connection_fn = connection_fn
        self._request_fn = request_fn
        self._lock = RLock()
        self._timers: Dict[str, Timer] = {}
        self._task_recent: Dict[str, float] = {}
        #: #46 strm：已为某条路径做过一次“触发失败”延迟重试的键
        #: （name\0path）；重试过一次仍失败就放弃，不无限制重试。
        self._trigger_retried: set = set()
        self._closed = False

    # ------------------------------------------------------------------ 连接
    def connection(self, name: str) -> Optional[Tuple[str, str, str]]:
        """取指定 Emby 服务器的连接信息 ``(host, api_key, user_id)``。"""
        if self._connection_fn is not None:
            try:
                result = self._connection_fn(name)
            except Exception as error:  # noqa: BLE001 - 连接解析失败按未连接处理
                logger.debug(f"Emby 媒体信息提取连接解析失败：{name}（{error}）")
                return None
            if not result:
                return None
            host, api_key, user_id = result
            return str(host or ""), str(api_key or ""), str(user_id or "")
        service = MediaServerHelper().get_service(name=name, type_filter="emby")
        if not service or service.instance.is_inactive():
            return None
        connection = emby_refresh_connection(service)
        user_id = str(service.instance.get_user() or "").strip()
        if not connection or not user_id:
            return None
        host, api_key = connection
        return host, api_key, user_id

    def map_to_server_path(self, path: Path | str) -> str:
        """把 MP 侧本地路径翻译成媒体服务器侧路径。"""
        return map_local_to_server_path(path, self.path_mappings)

    def _emby_request(
        self,
        url: str,
        params: Dict[str, Any],
        method: str = "get",
        timeout: int = 15,
    ) -> Tuple[Optional[Any], Optional[str]]:
        """请求 Emby，返回 ``(response, 错误描述)``。

        ``RequestUtils.get_res/post_res`` 在连接异常时返回 ``None``，
        旧代码直接 ``with`` 它，抛出的 ``TypeError: 'NoneType' object does
        not support the context manager protocol`` 会把真实原因吞掉。
        这里统一用 ``raise_exception=True`` 并原样带出异常类型与消息。
        """
        if self._request_fn is not None:
            try:
                return self._request_fn(
                    url, params, method=method, timeout=timeout,
                )
            except Exception as error:  # noqa: BLE001 - 诊断信息需要原样保留
                return None, f"{type(error).__name__}: {error}"
        try:
            return RequestUtils(timeout=timeout).request(
                method=method,
                url=url,
                params=params,
                raise_exception=True,
            ), None
        except Exception as error:  # noqa: BLE001 - 诊断信息需要原样保留
            return None, f"{type(error).__name__}: {error}"

    # ------------------------------------------------------------------ 调度
    def schedule(self, name: str, path: Path, attempt: int = 1) -> None:
        """调度一次媒体信息提取：首次 10 秒后、重试 15 秒后触发。

        同一 ``(name, path)`` 重复调度先取消旧 timer；等待队列满 256 时
        丢最早的。
        """
        key = f"{name}\0{path.as_posix()}"

        def trigger() -> None:
            with self._lock:
                self._timers.pop(key, None)
                if self._closed:
                    return
            self.trigger_for_path(name, path, attempt)

        timer = Timer(
            MEDIAINFO_FIRST_DELAY_SECONDS if attempt == 1
            else MEDIAINFO_RETRY_DELAY_SECONDS,
            trigger,
        )
        timer.daemon = True
        with self._lock:
            if self._closed:
                return
            previous = self._timers.get(key)
            if previous:
                previous.cancel()
            elif len(self._timers) >= MEDIAINFO_TIMER_LIMIT:
                oldest_key = next(iter(self._timers))
                self._timers.pop(oldest_key).cancel()
                logger.warning(
                    "Emby 媒体信息提取等待队列已达上限，已丢弃最早任务"
                )
            self._timers[key] = timer
            timer.start()

    def last_triggered_at(self, name: str) -> Optional[float]:
        """上次成功触发（或任务已在跑）该服务器任务的时间戳，未触发过为 None。"""
        with self._lock:
            return self._task_recent.get(name)

    def close(self) -> None:
        """停止全部待触发 timer；配置重载或插件停止时调用。"""
        with self._lock:
            self._closed = True
            timers = list(self._timers.values())
            self._timers.clear()
            self._trigger_retried.clear()
        for timer in timers:
            timer.cancel()

    # ------------------------------------------------------------------ 触发
    def trigger_extract_task(
        self, name: str, host: str, api_key: str,
    ) -> bool:
        """触发媒体服务器上的媒体信息提取任务（神医助手注册的计划任务）。"""
        now = time.time()
        with self._lock:
            last = self._task_recent.get(name, 0.0)
            if now - last < MEDIAINFO_TASK_COOLDOWN_SECONDS:
                return False

        response, error = self._emby_request(
            f"{host}/emby/ScheduledTasks", {"api_key": api_key},
        )
        status_text = f"状态码 {getattr(response, 'status_code', None)}"
        if error or response is None or getattr(response, "status_code", None) != 200:
            logger.warning(
                f"Emby 计划任务查询失败，跳过媒体信息提取：{name}，"
                f"原因：{error or status_text}"
            )
            return False
        try:
            tasks = response.json() or []
        except Exception as error:  # noqa: BLE001 - 响应非 JSON 时给出原始错误
            logger.warning(f"Emby 计划任务响应解析失败：{name}，原因：{error}")
            return False

        wanted = MEDIAINFO_TASK_NAME.strip().lower()
        target = next(
            (
                task for task in tasks
                if str(task.get("Name") or "").strip().lower() == wanted
            ),
            None,
        )
        if not target:
            logger.warning(
                f"未找到媒体信息提取任务（{MEDIAINFO_TASK_NAME}），"
                f"跳过触发：{name}"
            )
            return False

        task_id = target.get("Id")
        state = str(target.get("State") or "").strip().lower()
        if state in {"running", "cancelling"}:
            with self._lock:
                self._task_recent[name] = now
            logger.debug(f"媒体信息提取任务正在运行，无需重复触发：{name}")
            return True
        if not task_id:
            logger.warning(f"媒体信息提取任务缺少 Id，跳过触发：{name}")
            return False

        response, error = self._emby_request(
            f"{host}/emby/ScheduledTasks/Running/{task_id}",
            {"api_key": api_key},
            method="post",
            timeout=20,
        )
        status_code = getattr(response, "status_code", None)
        if error or status_code not in (200, 204):
            logger.warning(
                f"媒体信息提取任务触发失败：{name}，"
                f"原因：{error or f'状态码 {status_code}'}"
            )
            return False
        with self._lock:
            self._task_recent[name] = now
        return True

    def trigger_for_path(
        self, name: str, path: Path, attempt: int = 1,
    ) -> None:
        """按路径在 Emby 里找到文件后触发提取任务；找不到且未超 4 次则重试调度。"""
        connection = self.connection(name)
        if not connection:
            logger.warning(f"Emby 媒体信息提取配置无效或服务未连接：{name}")
            return
        host, api_key, _user_id = connection
        # #46 strm：冷却期内直接跳过（不查 Items 也不触发），避免冷却期
        # 的 False 被下面“触发失败重试”误判成 POST 失败而多一次重试。
        last = self.last_triggered_at(name)
        if last is not None and time.time() - last < MEDIAINFO_TASK_COOLDOWN_SECONDS:
            logger.debug(f"Emby 媒体信息提取冷却期内，跳过触发：{name}")
            return
        file_path = self.map_to_server_path(path)
        response, error = self._emby_request(
            f"{host}/emby/Items",
            {
                "Path": file_path,
                "Recursive": "true",
                "Fields": "Path",
                "IncludeItemTypes": "Movie,Episode,Folder,Series",
                "api_key": api_key,
            },
        )
        if error or response is None:
            logger.warning(
                f"Emby 媒体信息提取请求失败：{name} - {file_path}，原因：{error or '无响应'}"
            )
            if attempt < MEDIAINFO_MAX_ATTEMPTS:
                self.schedule(name, path, attempt + 1)
            return
        status_code = getattr(response, "status_code", None)
        if status_code != 200:
            logger.warning(
                f"Emby 媒体信息提取查询失败：{name} - {file_path}，状态码：{status_code}"
            )
            if attempt < MEDIAINFO_MAX_ATTEMPTS:
                self.schedule(name, path, attempt + 1)
            return
        try:
            items = (response.json() or {}).get("Items", [])
        except Exception as parse_error:  # noqa: BLE001 - 响应非 JSON 时给出原始错误
            logger.warning(
                f"Emby 媒体信息提取响应解析失败：{name} - {file_path}，原因：{parse_error}"
            )
            return

        item_id = next(
            (
                item.get("Id")
                for item in items
                if str(item.get("Path") or "").replace("\\", "/")
                   == file_path
            ),
            None,
        )
        if not item_id:
            if attempt < MEDIAINFO_MAX_ATTEMPTS:
                self.schedule(name, path, attempt + 1)
            else:
                logger.warning(
                    f"Emby 入库后仍未找到媒体项，跳过媒体信息提取：{name} - {file_path}"
                    f"（本地路径 {path.as_posix()}；检查媒体服务器路径映射）"
                )
            return

        if self.trigger_extract_task(name, host, api_key):
            with self._lock:
                self._trigger_retried.discard(f"{name}\0{path.as_posix()}")
            logger.info(f"已触发 Emby 媒体信息提取任务：{name} <- {file_path}")
            return
        # #46 strm：文件已找到、只是触发 POST 失败（Emby 繁忙/瞬断）时，
        # 有限延迟重试一次（15 秒后，attempt=2 走重试档）；已重试过一次
        # 仍失败就放弃，不无限制重试。找不到文件的重试仍走上面的
        # MEDIAINFO_MAX_ATTEMPTS 预算，两者不叠加。
        retry_key = f"{name}\0{path.as_posix()}"
        with self._lock:
            already_retried = retry_key in self._trigger_retried
            if not already_retried:
                self._trigger_retried.add(retry_key)
        if not already_retried:
            logger.warning(
                f"Emby 媒体信息提取触发失败，15 秒后有限重试一次："
                f"{name} <- {file_path}"
            )
            self.schedule(name, path, attempt=2)
        else:
            with self._lock:
                self._trigger_retried.discard(retry_key)
            logger.warning(
                f"Emby 媒体信息提取触发失败（已重试一次），放弃："
                f"{name} <- {file_path}"
            )
