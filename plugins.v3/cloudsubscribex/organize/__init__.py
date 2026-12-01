"""整理服务（重构阶段 C，整理部分）：新 ``organize`` 包入口。

- ``service``：``OrganizeService``——扫描式整理（扫源目录 → 识别 →
  成组 → 批量移动 → 隔离 → 清理空目录），plain 类、构造注入。
- ``plan``：扫描 / 成组纯函数（复用 ``utils/organize_plan.py``）+
  增量扫描（目录 modify_time 快照跳过未变目录）。
- ``recognize``：识别收敛（复用 ``core/services/media_resolve.py``）。

本包不走 ``CloudDriveRegistry`` 与 ``OwnerDelegator``：驱动、命名
服务、识别器、STRM 服务、配置与快照状态全部由插件壳构造注入。
"""

from __future__ import annotations

from .plan import QUARANTINE_DIR
from .service import GroupPlan, OrganizeService, TargetFile

__all__ = [
    "OrganizeService",
    "GroupPlan",
    "TargetFile",
    "QUARANTINE_DIR",
]
