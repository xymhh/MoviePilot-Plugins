"""分享文件清单获取（助手 X v2.1.4）。

复用现有 ``core.gopeed_client.GopeedClient.resolve``（已返回按 resolve
顺序对齐的文件清单），对外提供 ``list_share_files``：失败返回 [] 并记
warning，绝不把直链 / 令牌写进日志。

v2.0.4 / v2.1.4：Gopeed resolve 是重操作（单次 18-43 秒），并发/偶发超时
会抛 ``GopeedError``。对 ``GopeedError`` 按 1s/4s/8s 最多重试 3 次，仍失败
才返回 []；一旦成功即返回这一份完整清单，全流程复用、绝不二次 resolve
（夸克扩展每次 resolve 都会转存，重复转存被限流报 1000 提取失败）。
"""

from __future__ import annotations

import logging
import time
from typing import Any, Dict, List, Optional

from .gopeed_client import GopeedError

logger = logging.getLogger(__name__)

__all__ = ["list_share_files", "share_files_from_service"]

#: resolve 失败（GopeedError）后的重试间隔序列（秒）；测试可 monkeypatch 为 0。
_RESOLVE_RETRY_INTERVALS = (1.0, 4.0, 8.0)
#: resolve 失败后最多重试次数（按 _RESOLVE_RETRY_INTERVALS 逐个间隔）。
_RESOLVE_RETRIES = len(_RESOLVE_RETRY_INTERVALS)


def _client_of(service: Any) -> Optional[Any]:
    """从 Gopeed 服务 / API / 插件实例上取 Gopeed 客户端。"""
    if service is None:
        return None
    candidate = getattr(service, "client", None)
    if candidate is not None and callable(getattr(candidate, "resolve", None)):
        return candidate
    api = getattr(service, "api", None)
    candidate = getattr(api, "gopeed_service", None) if api is not None else None
    if candidate is not None:
        return _client_of(candidate)
    candidate = getattr(service, "gopeed_service", None)
    if candidate is not None and candidate is not service:
        return _client_of(candidate)
    return None


def list_share_files(share_url: str, client: Any = None) -> List[Dict[str, Any]]:
    """解析一个分享的文件清单（resolve 顺序即 selectFiles 索引顺序）。

    ``client`` 为空时从 ``service`` 推断（见 :func:`share_files_from_service`）；
    失败返回空列表并记 warning（日志只含分享链接，不含直链与令牌）。
    """
    url = str(share_url or "").strip()
    if not url:
        return []
    resolved_client = client if client is not None and callable(
        getattr(client, "resolve", None)
    ) else _client_of(client)
    if resolved_client is None:
        logger.warning(f"读取分享文件清单失败：Gopeed 客户端不可用（{url}）")
        return []
    attempt = 0
    while True:
        try:
            result = resolved_client.resolve(url)
            break
        except Exception as error:  # noqa: BLE001 - 单个分享失败不影响整批
            # 仅对 GopeedError（resolve 超时/接口失败）重试，其它异常直接放弃。
            retryable = isinstance(error, GopeedError) or type(error).__name__ == "GopeedError"
            if retryable and attempt < _RESOLVE_RETRIES:
                interval = _RESOLVE_RETRY_INTERVALS[attempt]
                attempt += 1
                logger.warning(
                    f"读取分享文件清单失败，{interval:g} 秒后重试"
                    f"（第 {attempt}/{_RESOLVE_RETRIES} 次）：{url}"
                    f"（{type(error).__name__}: {error}）"
                )
                time.sleep(interval)
                continue
            logger.warning(
                f"读取分享文件清单失败：{url}（{type(error).__name__}: {error}）"
            )
            return []
    if not isinstance(result, dict):
        return []
    return [
        item for item in (result.get("files") or [])
        if isinstance(item, dict)
    ]


def share_files_from_service(service: Any, share_url: str) -> List[Dict[str, Any]]:
    """从服务实例上取客户端再读文件清单（编排层便捷入口）。"""
    return list_share_files(share_url, client=_client_of(service))
