"""
处理器模块
包含搜索、同步、订阅、API等处理逻辑
"""
from ..notify.webhook import WebhookHandler  # noqa: F401 - 不经 notify/__init__，避免拉入 jinja2 模板依赖
from ..search_core.service import SearchHandler, SearchService as SearchService
from ..subscribe.engine.media_server import MediaServerNotifier
from .subscription import SubscribeHandler
from ..subscribe.engine import SyncHandler

__all__ = [
    "SearchHandler",
    "SyncHandler",
    "SubscribeHandler",
    "WebhookHandler",
    "MediaServerNotifier",
]
