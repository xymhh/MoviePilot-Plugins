"""兼容转接：实现已在 P2 第 1 步搬到 search_core/，本模块只留重导出。

老 import 路径照常用；新代码请直接从 search_core import。
"""

from ...search_core.pinglian.client import (
    base64,
    threading,
    time,
    Any,
    Callable,
    Dict,
    Optional,
    urlparse,
    logger,
    PinglianCaptchaRecognizer,
    AccountActionGate,
    RequestGate,
    gated_idempotent_request,
    gated_request,
    normalize_proxies,
    request_error_summary,
    requests,
    _format_datetime,
    PinglianError,
    PinglianClient,
)

__all__ = [
    "base64",
    "threading",
    "time",
    "Any",
    "Callable",
    "Dict",
    "Optional",
    "urlparse",
    "logger",
    "PinglianCaptchaRecognizer",
    "AccountActionGate",
    "RequestGate",
    "gated_idempotent_request",
    "gated_request",
    "normalize_proxies",
    "request_error_summary",
    "requests",
    "PinglianError",
    "PinglianClient",
]
