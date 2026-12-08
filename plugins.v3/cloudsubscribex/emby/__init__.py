"""Emby 302 反代（``emby/`` 包入口）。

播放链路：STRM 命中时 302 到 115 直链（经 :mod:`emby.redirect` 换链，
直链缓存 TTL 45 分钟），其余请求透传 Emby；``PlaybackInfo`` 仅在能换链
时改写 STRM 的 ``DirectStreamUrl``，否则整条链路降级透传。

反代默认监听 3010 端口（``_emby_proxy_port``），uvicorn 跑在守护线程里，
启动失败只记日志、不阻塞插件主流程。

子模块都是懒加载的：``emby/__init__`` 顶层不 import 任何子模块，
这样 ``from ..emby.redirect import ...`` 不会把 fastapi 带进不需要它的
导入链（测试环境里没有 fastapi，生产 MP 自带）。
"""

__all__ = [
    "DEFAULT_PORT",
    "EmbyProxyApi",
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

_PROXY_NAMES = {
    "DEFAULT_PORT",
    "EmbyProxyApi",
    "EmbyProxyApp",
    "EmbyProxyService",
    "EmbyProxyStats",
    "emby_proxy_status",
    "get_emby_proxy",
    "restart_emby_proxy",
    "start_emby_proxy",
    "stop_emby_proxy",
}

_RULES_NAMES = {"StrmFileCache", "StrmLink"}


def __getattr__(name: str):
    """按需从子模块取：``RedirectApi`` 来自 :mod:`emby.redirect`，
    代理服务来自 :mod:`emby.proxy`，规则来自 :mod:`emby.rules`。"""
    if name in __all__:
        if name == "RedirectApi":
            from .redirect import RedirectApi

            return RedirectApi
        if name in _PROXY_NAMES:
            from . import proxy as _proxy

            return getattr(_proxy, name)
        if name in _RULES_NAMES:
            from . import rules as _rules

            return getattr(_rules, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__():
    return sorted(__all__)
