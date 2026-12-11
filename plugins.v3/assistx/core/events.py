"""事件钩子占位：助手 X 不订阅任何 MP 事件。"""

from __future__ import annotations

from typing import Any, Dict


class AssistXEvents:
    """空实现，保留扩展点但不注册任何定时任务/事件处理。"""

    @staticmethod
    def get_service() -> list:
        return []

    @staticmethod
    def get_command() -> list:
        return []

    @staticmethod
    def handle_event(event: Any = None, data: Dict[str, Any] = None) -> None:
        return None
