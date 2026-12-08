"""Gopeed 外部下载器客户端（REST API v1）。

只负责与 Gopeed 服务端通话：解析链接、建任务、轮询到完成。不碰
``app.*``（日志 import 懒加载 + try/兜底，测试桩环境可直接 import；
A+B 轮模块级硬 import 曾一次炸掉 9 个测试文件），不调 TMDB、不做
选集（选集在 ``domain/share_unpack``），不回落内置下载器——Gopeed
侧异常直接抛错（Howard 2026-12-08 定）。

安全约束：接口令牌只放进请求头 ``X-Api-Token``，绝不写日志、历史、
通知或异常消息。``GopeedError`` 的消息里只有状态码/错误码，不含令牌。

接口按 Gopeed 2.0.0 公开 REST API + V2 参考（``core/gopeed.py``）
重写，代码不搬、只搬设计。第 0 步实测（令牌未到位）之前，版本、
连接数、resolve 响应形状均未核实——客户端只按已知的稳定形态写，
不确定部分不硬编（见 ``DEFAULT_CONNECTIONS`` 的注释）。
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import requests

try:
    from app.log import logger
except Exception:  # noqa: BLE001 - 测试桩环境无 app.*，退回标准日志
    import logging

    logger = logging.getLogger(__name__)

__all__ = [
    "DEFAULT_CONNECTIONS",
    "GopeedClient",
    "GopeedError",
    "GopeedStopped",
    "expected_landed_path",
]

#: 任务级连接数默认值：0 = 不显式传 ``opts.extra.connections``，沿用
#: Gopeed 服务端全局设置（V2 ``gopeed.py:101-103`` 同款规则）。
#: 第 0 步实测的连接数值仍待定（令牌未到位，版本/连接数/resolve 形状
#: 均未核实）：实测填值后改这里，不要在任何位置写 256——V2 的
#: ``DEFAULT_CONNECTIONS = 256`` 是按 Gopeed 1.9.3 写的，已过期，
#: 2.0.0 恢复后全局连接数据历史记录已掉回 16。
DEFAULT_CONNECTIONS = 0


class GopeedError(RuntimeError):
    """Gopeed REST 调用失败（异常消息不得包含接口令牌）。"""


class GopeedStopped(InterruptedError, RuntimeError):
    """调用方请求停止下载（兼容内置下载器的 InterruptedError 语义）。"""


def expected_landed_path(path: str, name: str) -> str:
    """第 3 步用：Gopeed 按 ``opts.path`` + ``opts.name`` 落盘，预期路径
    即两者拼接；实际落盘后按大小校验，改名副本由第 3 步的服务归位。"""
    base = str(path or "").strip() or "/"
    return str(Path(base) / str(name or "").strip())


class GopeedClient:
    """Gopeed REST API 客户端（base_url + X-Api-Token 请求头）。"""

    def __init__(
        self,
        base_url: str,
        token: str = "",
        timeout: float = 15.0,
        request_fn: Optional[Callable[..., Any]] = None,
    ):
        self._base_url = str(base_url or "").strip().rstrip("/")
        self._token = str(token or "").strip()
        self._timeout = max(1.0, float(timeout or 15.0))
        # 可注入的 HTTP 调用（默认 requests.request）：测试传假 transport，
        # 不走真实网络；生产保持 requests 行为一字不差。
        self._request_fn = request_fn or requests.request

    @property
    def base_url(self) -> str:
        return self._base_url

    def _headers(self) -> Dict[str, str]:
        headers = {"Accept": "application/json"}
        if self._token:
            headers["X-Api-Token"] = self._token
        return headers

    def _request(
        self,
        method: str,
        path: str,
        json_body: Optional[dict] = None,
        params: Optional[dict] = None,
    ) -> Dict[str, Any]:
        if not self._base_url:
            raise GopeedError("Gopeed 地址未配置")
        url = f"{self._base_url}{path}"
        try:
            response = self._request_fn(
                method,
                url,
                headers=self._headers(),
                json=json_body,
                params=params,
                timeout=self._timeout,
            )
        except requests.exceptions.Timeout as error:
            # 超时单独报，不把底层异常（可能含 URL）原样带出。
            raise GopeedError("连接 Gopeed 超时") from error
        except requests.RequestException as error:
            raise GopeedError("连接 Gopeed 失败") from error
        if response.status_code == 401:
            raise GopeedError("Gopeed 鉴权失败（HTTP 401），请检查接口令牌")
        if response.status_code >= 400:
            raise GopeedError(f"Gopeed 接口异常：HTTP {response.status_code}")
        try:
            payload = response.json()
        except ValueError as error:
            raise GopeedError("Gopeed 返回了非 JSON 响应") from error
        if isinstance(payload, dict) and payload.get("code") not in (0, None):
            raise GopeedError(f"Gopeed 返回错误码：{payload.get('code')}")
        return payload if isinstance(payload, dict) else {}

    def info(self) -> Dict[str, Any]:
        """连通性 / 版本探测（``GET /api/v1/info``）。"""
        return self._request("GET", "/api/v1/info")

    def resolve(self, url: str) -> Dict[str, Any]:
        """解析一个链接（触发匹配的扩展 onResolve，如夸克扩展）。

        返回 Gopeed 的解析结果（``data``）：含任务名与多文件清单
        （``files``，每项含 ``name`` / ``size`` / ``path`` / ``id``）；
        扩展未命中或链接无效时 Gopeed 返回错误码，由 ``_request``
        转为 GopeedError。``data`` 是 list 时包成 ``{"files": [...]}``，
        直接喂 ``domain.share_unpack.unpack_shares``。
        """
        payload = self._request(
            "POST",
            "/api/v1/resolve",
            json_body={"req": {"url": str(url or "")}},
        )
        data = payload.get("data")
        if isinstance(data, dict):
            return data
        if isinstance(data, list):
            return {"files": data}
        return {}

    def create_task(
        self,
        url: str,
        headers: Optional[Dict[str, str]] = None,
        path: str = "",
        name: str = "",
        select_files: Optional[List[int]] = None,
        connections: int = DEFAULT_CONNECTIONS,
    ) -> str:
        """按直链建任务，返回任务 ID。

        ``path`` + ``name`` 就是落盘位置（预期路径见
        ``expected_landed_path``）；``select_files`` 只传已拆包选中的
        文件序号；``connections`` 只在大于 0 时显式传
        ``opts.extra.connections``，否则沿用 Gopeed 服务端全局设置。
        """
        body = {
            "req": {
                "url": str(url or ""),
                "labels": {},
                "extra": {"header": dict(headers or {})},
            },
            "opts": {
                "name": str(name or ""),
                "path": str(path or ""),
                "selectFiles": [int(index) for index in (select_files or [])],
            },
        }
        if int(connections or 0) > 0:
            body["opts"]["extra"] = {"connections": int(connections)}
        payload = self._request("POST", "/api/v1/tasks", json_body=body)
        task_id = str(payload.get("data") or "")
        if not task_id:
            raise GopeedError("Gopeed 创建任务未返回任务 ID")
        logger.debug(f"Gopeed 任务已创建：task_id={task_id}")
        return task_id

    def create_task_by_share(
        self,
        share_url: str,
        path: str,
        name: str = "",
        select_files: Optional[List[int]] = None,
        connections: int = DEFAULT_CONNECTIONS,
    ) -> str:
        """按分享链接建任务（交给匹配的扩展解析，如夸克扩展）。

        ``req.url`` 就是分享链接本身（``https://pan.quark.cn/s/<id>``），
        扩展在 Gopeed 侧完成转存/取直链；``opts.selectFiles`` 只传已拆包
        选中的文件序号，``opts.extra.connections`` 传连接数（>0 才写）。
        """
        body = {
            "req": {
                "url": str(share_url or ""),
                "labels": {},
                "extra": {"header": {}},
            },
            "opts": {
                "name": str(name or ""),
                "path": str(path or ""),
                "selectFiles": [int(index) for index in (select_files or [])],
            },
        }
        if int(connections or 0) > 0:
            body["opts"]["extra"] = {"connections": int(connections)}
        payload = self._request("POST", "/api/v1/tasks", json_body=body)
        task_id = str(payload.get("data") or "")
        if not task_id:
            raise GopeedError("Gopeed 创建任务未返回任务 ID")
        logger.debug(f"Gopeed 任务已创建：task_id={task_id}")
        return task_id

    def list_tasks(self) -> List[Dict[str, Any]]:
        """全量任务列表（``data.tasks``）。"""
        payload = self._request("GET", "/api/v1/tasks")
        data = payload.get("data")
        if isinstance(data, dict):
            tasks = data.get("tasks")
        else:
            tasks = data
        return [item for item in (tasks or []) if isinstance(item, dict)]

    def get_task(self, task_id: str) -> Dict[str, Any]:
        """取单个任务快照（``GET /api/v1/tasks/{id}`` 的 ``data``）。"""
        payload = self._request("GET", f"/api/v1/tasks/{task_id}")
        data = payload.get("data")
        return data if isinstance(data, dict) else {}

    def pause_task(self, task_id: str) -> None:
        self._request("PUT", f"/api/v1/tasks/{task_id}/pause")

    def delete_task(self, task_id: str, force: bool = False) -> None:
        # force=True：Gopeed 连同已下载文件一起删（?force=true）。
        suffix = "?force=true" if force else ""
        self._request("DELETE", f"/api/v1/tasks/{task_id}{suffix}")

    def wait_until_done(
        self,
        task_id: str,
        poll_interval: float = 1.0,
        timeout: Optional[float] = None,
        progress_callback: Optional[Callable[[int, int], None]] = None,
        stop_requested: Optional[Callable[[], bool]] = None,
    ) -> Dict[str, Any]:
        """轮询单个任务直到 done，返回最后一次任务快照。

        进度字段是 ``progress.downloaded``，总量回退到
        ``meta.res.size``；任务进入 error / pause / removed 即抛错；
        ``timeout``（秒，None = 不限）到时抛错；``stop_requested``
        为真时按停止语义抛 ``GopeedStopped``。
        """
        deadline = None
        if timeout is not None:
            deadline = time.monotonic() + max(0.0, float(timeout))
        reported = 0
        while True:
            if stop_requested and stop_requested():
                raise GopeedStopped("下载已停止")
            task = self.get_task(task_id)
            status = str(task.get("status") or "").strip().lower()
            progress = task.get("progress") if isinstance(task.get("progress"), dict) else {}
            try:
                done = max(0, int(progress.get("downloaded") or 0))
            except (TypeError, ValueError):
                done = 0
            meta = task.get("meta") if isinstance(task.get("meta"), dict) else {}
            resource = meta.get("res") if isinstance(meta.get("res"), dict) else {}
            try:
                total = max(0, int(resource.get("size") or 0))
            except (TypeError, ValueError):
                total = 0
            if done > reported:
                reported = done
            if progress_callback and (reported or total):
                progress_callback(reported, total)
            if status == "done":
                logger.debug(f"Gopeed 任务完成：task_id={task_id}")
                return task
            if status in {"error", "pause", "removed"}:
                raise GopeedError(
                    f"Gopeed 任务未完成：status={status}，task_id={task_id}"
                )
            if deadline is not None and time.monotonic() >= deadline:
                raise GopeedError(f"Gopeed 任务轮询超时：task_id={task_id}")
            time.sleep(max(0.01, float(poll_interval or 1.0)))
