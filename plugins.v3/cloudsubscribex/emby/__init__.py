"""Emby 302 反代（``emby/`` 包入口）。

播放链路：STRM 命中时 302 到 115 直链（经 :mod:`emby.redirect` 换链，
直链缓存 TTL 45 分钟），其余请求透传 Emby；``PlaybackInfo`` 仅在能换链
时改写 STRM 的 ``DirectStreamUrl``，否则整条链路降级透传。

反代默认监听 3010 端口（``_emby_proxy_port``），uvicorn 跑在守护线程里，
启动失败只记日志、不阻塞插件主流程。
"""

from .proxy import (
    DEFAULT_PORT,
    EmbyProxyApp,
    EmbyProxyService,
    EmbyProxyStats,
    emby_proxy_status,
    get_emby_proxy,
    restart_emby_proxy,
    start_emby_proxy,
    stop_emby_proxy,
)
from .redirect import RedirectApi
from .rules import StrmFileCache, StrmLink

__all__ = [
    "DEFAULT_PORT",
    "EmbyProxyApp",
    "EmbyProxyService",
    "EmbyProxyStats",
    "RedirectApi",
    "StrmFileCache",
    "StrmLink",
    "emby_proxy_status",
    "get_emby_proxy",
    "restart_emby_proxy",
    "start_emby_proxy",
    "stop_emby_proxy",
]
