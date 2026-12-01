"""可观测（``telemetry/`` 包入口）。

``api_meter`` 是进程内线程安全的扁平计数器（调用次数 / 429 次数 /
上传字节 / 成功与失败），插件重载后归零；新驱动 ``driver-p115`` 的
上传 / 秒传 / 分片 / 429 四处都记在这里。熔断状态经
:func:`breaker_status` / :func:`get_telemetry_status` 查询（供设置页
与日志查看熔断开/关与上次触发时间）。
"""

from .meter import (
    ApiCallMeter,
    api_meter,
    breaker_status,
    format_snapshot,
    get_telemetry_status,
)

__all__ = [
    "ApiCallMeter",
    "api_meter",
    "breaker_status",
    "format_snapshot",
    "get_telemetry_status",
]
