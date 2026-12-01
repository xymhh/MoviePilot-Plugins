"""签到包（重构阶段 E，checkin 部分）。

- ``service``：``CheckinService``——8 个渠道签到的编排、结算、通知与
  历史（渠道客户端只暴露 ``checkin(mode)``，动作由各渠道自己实现）。
- ``registry``：``get_checkin_definitions`` / ``get_checkin_schemas``——
  扫描 ``drive/`` 与 ``search/`` 各 ``definition.py`` 的签到契约并缓存。

8 个渠道的 ``definition.py`` 不动（只聚合）；契约基类
``CheckinDefinition`` / ``build_checkin_definition`` 仍在
``core/definitions.py``，不搬进本包。

定时服务 ``CloudSubscribe_Checkin``（cron 默认 ``0 8 * * *``）的注册
条件在壳（``core/api/registration.py``）：仅当有已启用且凭据就绪的
渠道时才注册；执行入口是 ``CheckinService.run_scheduled_checkins``。
"""

from __future__ import annotations

from .registry import get_checkin_definitions, get_checkin_schemas
from .service import CheckinService

__all__ = [
    "CheckinService",
    "get_checkin_definitions",
    "get_checkin_schemas",
]
