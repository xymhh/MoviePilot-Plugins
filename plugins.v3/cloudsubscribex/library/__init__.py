"""媒体库（library）：整理进库代码的收敛地（P2 第 3 步）。

- ``service``：``OrganizeService``——扫描式整理（扫源目录 → 识别 →
  成组 → 批量移动 → 隔离 → 清理空目录），plain 类、构造注入。
- ``plan``：扫描 / 成组纯函数（复用 ``utils/organize_plan.py``）+
  增量扫描（目录 modify_time 快照跳过未变目录）。
- ``recognize``：识别收敛（复用 ``media_resolve.py``）。
- ``media_resolve``：媒体识别收敛（拼 MetaInfo + 调一次识别器）。

本包不走 ``CloudDriveRegistry`` 与 ``OwnerDelegator``：驱动、命名
服务、识别器、STRM 服务、配置与快照状态全部由插件壳构造注入。
"""

from .media_resolve import build_recognition_meta, recognize_once
from .plan import QUARANTINE_DIR
from .recognize import recognize_package
from .service import GroupPlan, OrganizeService, TargetFile

__all__ = [
    "OrganizeService",
    "GroupPlan",
    "TargetFile",
    "QUARANTINE_DIR",
    "recognize_package",
    "build_recognition_meta",
    "recognize_once",
]
