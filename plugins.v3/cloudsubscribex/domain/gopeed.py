"""Gopeed 客户端协议（第 1 步立契约，第 3 步的下载服务依赖它）。

纯层（只用标准库）：第 3 步的 Gopeed 下载服务只按这份协议调客户端，
不 import 具体实现；具体客户端在 ``downloader/gopeed/client.py``。

方法返回的都是普通 dict / list：``resolve`` 的 ``files`` 清单直接喂
``domain.share_unpack.unpack_shares``（第 2 步），不需要再包一层对象。
"""

from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional, Protocol, runtime_checkable


@runtime_checkable
class GopeedClientProtocol(Protocol):
    """Gopeed REST 客户端的最小契约（结构类型，不用显式继承）。

    安全约束（实现方必须遵守）：接口令牌只放进请求头 ``X-Api-Token``，
    绝不写日志、历史、通知或异常消息。
    """

    def resolve(self, url: str) -> Dict[str, Any]:
        """解析一个链接（触发匹配的扩展，如夸克扩展）。

        返回归一化后的解析结果（第 0 步实测的 Gopeed 2.0.0 形状）：
        ``{"id", "name", "size", "files": [...]}``，``files`` 每项含
        ``name`` / ``size`` / ``path`` / ``ctime`` / ``req``（直链请求，
        不透明，绝不写日志）与 ``file_id`` / ``id``（取
        ``req.labels.fid``；2.0.0 的文件项本身没有顶层 ``id``）。
        ``res`` 为空时返回空 dict（调用方当 transient 重试）。
        """
        ...

    def create_task(
        self,
        url: str,
        headers: Optional[Dict[str, str]] = None,
        path: str = "",
        name: str = "",
        select_files: Optional[List[int]] = None,
        connections: int = 0,
    ) -> str:
        """按直链建任务，返回任务 ID。

        ``path`` + ``name`` 就是第 3 步要的落盘位置（预期路径见
        ``downloader.gopeed.expected_landed_path``）；``select_files``
        只传已拆包选中的文件序号；``connections`` 只在大于 0 时显式传
        ``opts.extra.connections``，否则沿用 Gopeed 服务端全局设置。
        """
        ...

    def create_task_by_share(
        self,
        share_url: str,
        path: str,
        name: str = "",
        select_files: Optional[List[int]] = None,
        connections: int = 0,
    ) -> str:
        """按分享链接建任务（交给匹配的扩展解析），返回任务 ID。

        ``req.url`` 就是分享链接本身；``select_files`` 只传已拆包选中的
        文件序号；``connections`` 语义同 ``create_task``。
        """
        ...

    def info(self) -> Dict[str, Any]:
        """连通性 / 版本探测（``GET /api/v1/info``，完整响应体原样返回）。"""
        ...

    def get_task(self, task_id: str) -> Dict[str, Any]:
        """取单个任务快照（``GET /api/v1/tasks/{id}`` 的 ``data``）。"""
        ...

    def wait_until_done(
        self,
        task_id: str,
        poll_interval: float = 1.0,
        timeout: Optional[float] = None,
        progress_callback: Optional[Callable[[int, int], None]] = None,
        stop_requested: Optional[Callable[[], bool]] = None,
    ) -> Dict[str, Any]:
        """轮询单个任务直到 done，返回最后一次任务快照。

        任务进入 error / pause / removed 或轮询超时时抛错；
        ``stop_requested`` 为真时按停止语义抛错。
        """
        ...
