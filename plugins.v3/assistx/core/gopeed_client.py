"""Gopeed 外部下载器客户端（REST API v1）。

从 CSX ``downloader/gopeed/client.py`` 移植精简：只与 Gopeed 服务端通话，
不依赖 CSX / app.* 模块。令牌只放请求头 ``X-Api-Token``，不写日志或异常消息。
"""

from __future__ import annotations

import logging
import re
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional
from urllib.parse import quote

import requests

try:
    from app.sdk.logging import logger
except ImportError:
    try:
        from app.log import logger
    except ImportError:
        logger = logging.getLogger(__name__)

__all__ = [
    "DEFAULT_CONNECTIONS",
    "GopeedClient",
    "GopeedError",
    "GopeedPaused",
    "GopeedStopped",
]

DEFAULT_CONNECTIONS = 0
RESOLVE_TIMEOUT = 120.0


def _redact_message(value: Any) -> str:
    """脱敏 Gopeed 外部 msg：URL、token、cookie 等不得进日志。"""
    text = str(value or "").strip().replace("\n", " ")
    text = re.sub(r"https?://\S+", "<url>", text, flags=re.I)
    text = re.sub(
        r"(?i)(token|cookie|authorization|secret|password)([^=:\s]*)\s*[:=]\s*\S+",
        r"\1\2=<redacted>", text,
    )
    return text[:200]


def _safe_int(value: Any) -> int:
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError):
        return 0


def _normalize_resolved_file(item: Dict[str, Any]) -> Dict[str, Any]:
    """归一化 Gopeed 2.0 resolve 文件项：file_id 取 req.labels.fid。"""
    req = item.get("req") if isinstance(item.get("req"), dict) else {}
    labels = req.get("labels") if isinstance(req.get("labels"), dict) else {}
    file_id = str(labels.get("fid") or item.get("id") or item.get("file_id") or "")
    return {
        "name": str(item.get("name") or ""),
        "size": _safe_int(item.get("size")),
        "path": str(item.get("path") or ""),
        "ctime": item.get("ctime"),
        "req": req,
        "file_id": file_id,
        "id": file_id,
    }


class GopeedError(RuntimeError):
    """Gopeed REST 调用失败（异常消息不得包含接口令牌）。"""


class GopeedStopped(InterruptedError, RuntimeError):
    """调用方请求停止下载。"""


class GopeedPaused(GopeedError):
    """Gopeed 任务被暂停（挂起态，不是失败）。"""

    def __init__(self, task_id: str = ""):
        super().__init__(f"Gopeed 任务已暂停：task_id={task_id}")
        self.task_id = str(task_id or "")


def expected_landed_path(path: str, name: str) -> str:
    """按 Gopeed 的 opts.path + opts.name 得到预期落盘路径。"""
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
        self._session = requests.Session()
        self._session.trust_env = False
        self._request_fn = request_fn or self._session.request

    @property
    def base_url(self) -> str:
        return self._base_url

    def close(self) -> None:
        try:
            self._session.close()
        except Exception as error:  # noqa: BLE001
            logger.debug(f"关闭 Gopeed 会话失败：{error}")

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
        timeout: Optional[float] = None,
    ) -> Dict[str, Any]:
        if not self._base_url:
            raise GopeedError("Gopeed 地址未配置")
        url = f"{self._base_url}{path}"
        try:
            response = self._request_fn(
                method, url, headers=self._headers(), json=json_body,
                params=params,
                timeout=(max(1.0, float(timeout)) if timeout is not None else self._timeout),
            )
        except requests.exceptions.Timeout as error:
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
            code = payload.get("code")
            msg = _redact_message(payload.get("msg"))
            detail = f"：{msg[:200]}" if msg else ""
            raise GopeedError(f"Gopeed 返回错误码：{code}{detail}")
        return payload if isinstance(payload, dict) else {}

    def download_dir(self) -> str:
        """读取 Gopeed 服务端实际下载目录（GET /api/v1/config）。"""
        payload = self._request("GET", "/api/v1/config")
        data = payload.get("data") if isinstance(payload, dict) else {}
        if not isinstance(data, dict):
            return ""
        return str(data.get("downloadDir") or "").strip()

    def info(self) -> Dict[str, Any]:
        """连通性 / 版本探测（GET /api/v1/info）。"""
        return self._request("GET", "/api/v1/info")

    def resolve(self, url: str) -> Dict[str, Any]:
        """解析一个链接（触发 Gopeed 扩展），返回归一化文件清单。"""
        payload = self._request(
            "POST", "/api/v1/resolve",
            json_body={"req": {"url": str(url or "")}},
            timeout=RESOLVE_TIMEOUT,
        )
        data = payload.get("data")
        if isinstance(data, dict):
            res = data.get("res")
            if isinstance(res, dict):
                files = res.get("files") or []
                return {
                    "id": str(data.get("id") or ""),
                    "name": str(res.get("name") or ""),
                    "size": _safe_int(res.get("size")),
                    "files": [
                        _normalize_resolved_file(item)
                        for item in files if isinstance(item, dict)
                    ],
                }
            if "res" in data:
                return {}
            return data
        if isinstance(data, list):
            return {"files": [_normalize_resolved_file(item) for item in data if isinstance(item, dict)]}
        return {}

    def create_task(
        self,
        url: str,
        headers: Optional[Dict[str, str]] = None,
        path: str = "",
        name: str = "",
        select_files: Optional[List[int]] = None,
        connections: int = DEFAULT_CONNECTIONS,
        labels: Optional[Dict[str, Any]] = None,
    ) -> str:
        """按直链建任务，返回任务 ID。"""
        body = {
            "req": {
                "url": str(url or ""),
                "labels": dict(labels or {}),
                "extra": {"header": dict(headers or {})},
            },
            "opts": {"name": str(name or ""), "path": str(path or "")},
        }
        if select_files is not None:
            body["opts"]["selectFiles"] = [int(index) for index in select_files]
        if int(connections or 0) > 0:
            body["opts"]["extra"] = {"connections": int(connections)}
        return self._create_task_request(body)

    def create_task_by_share(
        self,
        share_url: str,
        path: str,
        name: str = "",
        select_files: Optional[List[int]] = None,
        connections: int = DEFAULT_CONNECTIONS,
        labels: Optional[Dict[str, Any]] = None,
    ) -> str:
        """按分享链接建任务（交给 Gopeed 扩展解析），返回任务 ID。

        ``labels`` 会原样写进 ``req.labels``（用于写入媒体身份，供下载完成后
        自动触发 MP 整理时读回）；缺省为空字典。
        """
        body = {
            "req": {
                "url": str(share_url or ""),
                "labels": dict(labels or {}),
                "extra": {"header": {}},
            },
            "opts": {"name": str(name or ""), "path": str(path or "")},
        }
        if select_files is not None:
            body["opts"]["selectFiles"] = [int(index) for index in select_files]
        if int(connections or 0) > 0:
            body["opts"]["extra"] = {"connections": int(connections)}
        return self._create_task_request(body)

    def _create_task_request(self, body: Dict[str, Any]) -> str:
        payload = self._request("POST", "/api/v1/tasks", json_body=body)
        task_id = str(payload.get("data") or "")
        if not task_id:
            raise GopeedError("Gopeed 创建任务未返回任务 ID")
        logger.debug(f"Gopeed 任务已创建：task_id={task_id}")
        return task_id

    def list_tasks(self) -> List[Dict[str, Any]]:
        """全量任务列表（data.tasks）。"""
        payload = self._request("GET", "/api/v1/tasks")
        data = payload.get("data")
        tasks = data.get("tasks") if isinstance(data, dict) else data
        return [item for item in (tasks or []) if isinstance(item, dict)]

    def get_task(self, task_id: str) -> Dict[str, Any]:
        """取单个任务快照。"""
        payload = self._request(
            "GET", f"/api/v1/tasks/{quote(str(task_id), safe='')}"
        )
        data = payload.get("data")
        return data if isinstance(data, dict) else {}

    def pause_task(self, task_id: str) -> None:
        self._request("PUT", f"/api/v1/tasks/{quote(str(task_id), safe='')}/pause")

    def continue_task(self, task_id: str) -> None:
        """继续一个已暂停的 Gopeed 任务。"""
        self._request("PUT", f"/api/v1/tasks/{quote(str(task_id), safe='')}/continue")

    def delete_task(self, task_id: str, force: bool = False) -> None:
        """删除任务；force=True 时连已下载文件一起删。"""
        suffix = "?force=true" if force else ""
        self._request("DELETE", f"/api/v1/tasks/{quote(str(task_id), safe='')}{suffix}")

    def wait_until_done(
        self,
        task_id: str,
        poll_interval: float = 1.0,
        timeout: Optional[float] = None,
        progress_callback: Optional[Callable[[int, int], None]] = None,
        stop_requested: Optional[Callable[[], bool]] = None,
    ) -> Dict[str, Any]:
        """轮询单个任务到 done（简化版，保留暂停/失败/超时语义）。"""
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
            done = _safe_int(progress.get("downloaded"))
            meta = task.get("meta") if isinstance(task.get("meta"), dict) else {}
            resource = meta.get("res") if isinstance(meta.get("res"), dict) else {}
            total = _safe_int(resource.get("size"))
            reported = max(reported, done)
            if status == "done":
                if progress_callback and (reported or total):
                    progress_callback(reported, total)
                return task
            if status == "pause":
                raise GopeedPaused(task_id)
            if status in {"error", "removed"}:
                raise GopeedError(
                    f"Gopeed 任务未完成：status={status}，task_id={task_id}"
                )
            if deadline is not None and time.monotonic() >= deadline:
                raise GopeedError(f"Gopeed 任务轮询超时：task_id={task_id}")
            if progress_callback and (reported or total):
                progress_callback(reported, total)
            time.sleep(max(0.01, float(poll_interval or 1.0)))
