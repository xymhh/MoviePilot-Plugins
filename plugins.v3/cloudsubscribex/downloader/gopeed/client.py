"""Gopeed 外部下载器客户端（REST API v1）。

只负责与 Gopeed 服务端通话：解析链接、建任务、轮询到完成。不碰
``app.*``（日志 import 懒加载 + try/兜底，测试桩环境可直接 import；
A+B 轮模块级硬 import 曾一次炸掉 9 个测试文件），不调 TMDB、不做
选集（选集在 ``domain/share_unpack``），不回落内置下载器——Gopeed
侧异常直接抛错（Howard 2026-12-08 定）。

安全约束：接口令牌只放进请求头 ``X-Api-Token``，绝不写日志、历史、
通知或异常消息。``GopeedError`` 只带操作路由、请求标识和脱敏错误，不含令牌。

接口按 Gopeed 2.0.0 公开 REST API + V2 参考（``core/gopeed.py``）
重写，代码不搬、只搬设计。第 0 步已补核（2026-12-08，持令牌实测）：
版本 2.0.0、服务端全局 HTTP 连接数 256、resolve 响应形状为
``data = {"id": str, "res": {name, size, range, hash, files: [...]}}``，
文件项键为 ``ctime / name / path / req / size``，**没有顶层 ``id``**
（文件 ID 取 ``req.labels.fid``，不透明串）；``req.url`` 即直链、
``req.extra.header`` 为直链请求头；resolve 单次耗时 21–30 秒，
且首次可回空 ``res``（当 transient 处理）。
"""

from __future__ import annotations

import hmac
import re
import secrets
import time
import uuid
from pathlib import Path
from urllib.parse import quote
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
    "GopeedPaused",
    "GopeedStopped",
    "expected_landed_path",
]

#: 任务级连接数默认值：0 = 不显式传 ``opts.extra.connections``，沿用
#: Gopeed 服务端全局设置（V2 ``gopeed.py:101-103`` 同款规则）。
#: 第 0 步实测（2026-12-08）：服务端全局 HTTP 连接数确为 256，但按
#: Copaw 评审“不写 256”，这里仍为 0——全局已是 256，无须显式覆盖。
DEFAULT_CONNECTIONS = 0

#: ``resolve`` 单次调用超时（秒）：实测 Gopeed 扩展解析真实分享耗时
#: 21–30 秒，默认 15 秒不够；只放宽 resolve，其余调用仍用实例超时。
RESOLVE_TIMEOUT = 120.0

# 同一进程内关联任务，不提供可离线枚举的稳定任务摘要。
_TASK_REF_KEY = secrets.token_bytes(32)


def _redact_message(value: Any) -> str:
    """脱敏 Gopeed 外部 msg：URL、token、cookie 等不得进日志/通知。"""
    text = str(value or "").strip().replace("\n", " ")
    text = re.sub(r"https?://\S+", "<url>", text, flags=re.I)
    text = re.sub(r"(?i)((?:proxy-)?authorization)\s*[:=]\s*(?:bearer|basic)\s+\S+", r"\1=<redacted>", text)
    text = re.sub(r"(?i)(token|cookie|authorization|secret|password)([^=:\s]*)\s*[:=]\s*\S+", r"\1\2=<redacted>", text)
    return text[:200]


def _request_context(method: str, path: str) -> str:
    """只记录已知接口模板；任务用进程内 HMAC 关联，不带主机、请求体或查询参数。"""
    safe_method = method if method in {"GET", "POST", "PUT", "DELETE"} else "UNKNOWN"
    route = path.split("?", 1)[0]
    task_ref = ""
    if route not in {"/api/v1/info", "/api/v1/config", "/api/v1/resolve", "/api/v1/tasks"}:
        task_match = re.fullmatch(r"/api/v1/tasks/([^/]+)(/(?:pause|continue))?", route)
        if task_match:
            route = "/api/v1/tasks/{task_id}" + (task_match.group(2) or "")
            task_ref = " task_ref=" + hmac.new(
                _TASK_REF_KEY, task_match.group(1).encode(), "sha256"
            ).hexdigest()[:12]
        else:
            route = "/<unknown>"
    return f"{safe_method} {route} request_id={uuid.uuid4().hex[:12]}{task_ref}"


def _safe_int(value: Any) -> int:
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError):
        return 0


def _normalize_resolved_file(item: Dict[str, Any]) -> Dict[str, Any]:
    """把 2.0.0 resolve 的文件项归一化：补 ``file_id`` / ``id``。

    文件项本身没有顶层 ``id``；文件 ID 取 ``req.labels.fid``（夸克
    文件 ID，不透明串），没有时为空串。``req`` 原样保留（直链回落要
    用 ``req.url`` 与 ``req.extra.header``），调用方绝不把它写日志。
    """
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
    """Gopeed REST 调用失败；重试原因与诊断上下文分开保存。"""

    def __init__(self, message: str = "", *, request_context: str = "") -> None:
        self.reason = message
        self.request_context = request_context
        super().__init__(
            f"{message}（{request_context}）" if request_context else message
        )


class GopeedStopped(InterruptedError, RuntimeError):
    """调用方请求停止下载（兼容内置下载器的 InterruptedError 语义）。"""


class GopeedPaused(GopeedError):
    """Gopeed 任务被暂停（挂起态，不是失败）。

    暂停与停止的区别：任务记录与半成品文件都保留在 Gopeed 侧，
    调 ``continue`` 可断点续传。调用链必须把它与 GopeedError /
    GopeedStopped 区分开——暂停绝不能走失败清理（删任务、删半成品）。
    """

    def __init__(self, task_id: str = ""):
        super().__init__(f"Gopeed 任务已暂停：task_id={task_id}")
        self.task_id = str(task_id or "")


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
        # 可注入的 HTTP 调用（测试传假 transport）；生产 Session 不走环境代理。
        self._session = requests.Session()
        self._session.trust_env = False
        self._request_fn = request_fn or self._session.request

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
        timeout: Optional[float] = None,
    ) -> Dict[str, Any]:
        if not self._base_url:
            raise GopeedError("Gopeed 地址未配置")
        context = _request_context(method, path)
        url = f"{self._base_url}{path}"
        try:
            response = self._request_fn(
                method,
                url,
                headers=self._headers(),
                json=json_body,
                params=params,
                timeout=(
                    max(1.0, float(timeout))
                    if timeout is not None
                    else self._timeout
                ),
            )
        except requests.exceptions.Timeout:
            # 底层异常可能含 URL/请求头，抑制标准 traceback 展示原异常。
            raise GopeedError("连接 Gopeed 超时", request_context=context) from None
        except requests.RequestException:
            raise GopeedError("连接 Gopeed 失败", request_context=context) from None
        if response.status_code == 401:
            raise GopeedError(
                "Gopeed 鉴权失败（HTTP 401），请检查接口令牌", request_context=context
            )
        if response.status_code >= 400:
            raise GopeedError(
                f"Gopeed 接口异常：HTTP {response.status_code}", request_context=context
            )
        try:
            payload = response.json()
        except ValueError:
            raise GopeedError("Gopeed 返回了非 JSON 响应", request_context=context) from None
        if isinstance(payload, dict) and payload.get("code") not in (0, None):
            # 错误码之外把 Gopeed 的 msg 也带上：扩展常在 msg 里写真正原因
            #（如 code 1000“网盘空间不足、分享已失效”，只报错误码会误导）。
            code = str(payload.get("code"))
            msg = str(payload.get("msg") or "")
            if self._token:
                code = code.replace(self._token, "<redacted>")
                msg = msg.replace(self._token, "<redacted>")
            code = _redact_message(code)
            msg = _redact_message(msg)
            detail = f"：{msg[:200]}" if msg else ""
            raise GopeedError(f"Gopeed 返回错误码：{code}{detail}", request_context=context)
        return payload if isinstance(payload, dict) else {}

    def download_dir(self) -> str:
        """读取 Gopeed 服务端实际下载目录（``/api/v1/config`` 的
        ``downloadDir``）。只返回目录字符串，不记录/打印完整响应。
        """
        payload = self._request("GET", "/api/v1/config")
        data = payload.get("data") if isinstance(payload, dict) else {}
        if not isinstance(data, dict):
            return ""
        return str(data.get("downloadDir") or "").strip()

    def info(self) -> Dict[str, Any]:
        """连通性 / 版本探测（``GET /api/v1/info``）。"""
        return self._request("GET", "/api/v1/info")

    def resolve(self, url: str) -> Dict[str, Any]:
        """解析一个链接（触发匹配的扩展 onResolve，如夸克扩展）。

        返回归一化后的解析结果（第 0 步实测的 2.0.0 形状）：
        ``{"id", "name", "size", "files": [...]}``，其中 ``files`` 每项
        含 ``name`` / ``size`` / ``path`` / ``ctime`` / ``req``（直链
        请求，不透明）与 ``file_id`` / ``id``（取 ``req.labels.fid``，
        2.0.0 的文件项本身没有顶层 ``id``）。``res`` 为空时（扩展首次
        调用偶发，code 仍为 0）返回空 dict，由调用方当 transient 重试。
        旧形态（``data`` 直接含 ``files``、或 ``data`` 是 list）仍原样
        兼容。扩展未命中或链接无效时 Gopeed 返回错误码，由 ``_request``
        转为 GopeedError。``files`` 直接喂
        ``domain.share_unpack.unpack_shares``。
        """
        payload = self._request(
            "POST",
            "/api/v1/resolve",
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
                        for item in files
                        if isinstance(item, dict)
                    ],
                }
            if "res" in data:
                # res 为空（扩展未返回结果）：空 dict，调用方当 transient 处理。
                return {}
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
        labels: Optional[Dict[str, Any]] = None,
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
                "labels": dict(labels or {}),
                "extra": {"header": dict(headers or {})},
            },
            "opts": {
                "name": str(name or ""),
                "path": str(path or ""),
            },
        }
        if select_files is not None:
            body["opts"]["selectFiles"] = [int(index) for index in select_files]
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
            },
        }
        if select_files is not None:
            body["opts"]["selectFiles"] = [int(index) for index in select_files]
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
        payload = self._request("GET", f"/api/v1/tasks/{quote(str(task_id), safe='')}")
        data = payload.get("data")
        return data if isinstance(data, dict) else {}

    def pause_task(self, task_id: str) -> None:
        self._request("PUT", f"/api/v1/tasks/{quote(str(task_id), safe='')}/pause")

    def continue_task(self, task_id: str) -> None:
        """继续一个已暂停的 Gopeed 任务（断点续传，半成品保留）。"""
        self._request("PUT", f"/api/v1/tasks/{quote(str(task_id), safe='')}/continue")

    def delete_task(self, task_id: str, force: bool = False) -> None:
        # force=True：Gopeed 连同已下载文件一起删（?force=true）。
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
        """轮询单个任务直到 done，返回最后一次任务快照。

        进度字段是 ``progress.downloaded``，总量回退到
        ``meta.res.size``；任务进入 error / removed 即抛错；
        进入 pause 抛 ``GopeedPaused``（挂起态，调用方不得当失败
        清理）；``timeout``（秒，None = 不限）到时抛错；``stop_requested``
        为真时按停止语义抛 ``GopeedStopped``。

        终态判定在进度回调之前：暂停的任务一旦被外部（或本插件）
        pause，下一轮先看到 pause 态抛 GopeedPaused，进度回调里
        的停止检查（转存层 stop_event）才不会抢先把暂停当取消清理掉。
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
            if status == "done":
                # 完成时仍上报最终进度（调用方靠它把进度刷到 100%），
                # 再返回；pause / error 时不回调——回调里的停止检查
                # 会把挂起/失败误报成取消。
                if progress_callback and (reported or total):
                    progress_callback(reported, total)
                logger.debug(f"Gopeed 任务完成：task_id={task_id}")
                return task
            if status == "pause":
                raise GopeedPaused(task_id)
            if status in {"error", "removed"}:
                raise GopeedError(
                    f"Gopeed 任务未完成：status={status}，task_id={task_id}"
                )
            if deadline is not None and time.monotonic() >= deadline:
                raise GopeedError(f"Gopeed 任务轮询超时：task_id={task_id}")
            # 即使快照缺少计数也要触发运行中的磁盘水位检查。
            if progress_callback:
                progress_callback(reported, total)
            time.sleep(max(0.01, float(poll_interval or 1.0)))
