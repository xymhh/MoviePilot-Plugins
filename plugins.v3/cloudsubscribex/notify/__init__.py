"""通知（``notify/`` 包入口）。

只装两样：转存完成 Webhook（:class:`WebhookHandler`）与有后端消费的
通知模板（:mod:`notify.templates`：洗版 / 签到 / 深度删除三键）。
发送侧不动：各业务模块的 ``post_message`` 调用点与
``subscribe/engine/notify.py`` 的 ``SyncNotificationService`` 保持原样。

模板是懒加载的：``notify/__init__`` 顶层只 import 不依赖 jinja2 的
Webhook，这样 ``from ..notify.webhook import ...``（如 handlers 包）
不会把 jinja2 模板依赖带进不需要它的导入链。
"""

from .webhook import WebhookHandler

__all__ = [
    "DEFAULT_TEMPLATES",
    "LEGACY_DEFAULT_TEMPLATES",
    "TEMPLATE_VARIABLES",
    "WebhookHandler",
    "apply_runtime_updates",
    "now_text",
    "render_template",
    "resolve_template",
    "upgrade_legacy_templates",
]


def __getattr__(name: str):
    """模板相关名字按需从 :mod:`notify.templates` 取（需要 jinja2）。"""
    if name in __all__ and name != "WebhookHandler":
        from . import templates as _templates

        return getattr(_templates, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__():
    return sorted(__all__)
