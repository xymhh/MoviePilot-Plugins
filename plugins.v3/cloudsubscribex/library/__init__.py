"""媒体库（library）：整理进库代码的收敛地（P2 第 3 步）。

- ``service``：``OrganizeService``——扫描式整理（扫源目录 → 识别 →
  成组 → 批量移动 → 隔离 → 清理空目录），plain 类、构造注入。
- ``plan``：扫描 / 成组纯函数（复用 ``utils/organize_plan.py``）+
  增量扫描（目录 modify_time 快照跳过未变目录）。
- ``recognize``：识别收敛（复用 ``core/services/media_resolve.py``）。
- ``media_resolve``：确定一次整理/命名用的有效 MediaInfo
  （``resolve_effective_mediainfo``）；拼 MetaInfo + 调一次识别器的
  两个 helper（``build_recognition_meta`` / ``recognize_once``）已在
  P5-9 搬回 ``core/services/media_resolve.py``，包懒导出仍留壳指向新家。
- ``naming`` / ``media_targets`` / ``mp_organize``：命名、媒体库目标、
  直存后触发 MP 整理。

本包不走 ``CloudDriveRegistry`` 与 ``OwnerDelegator``：驱动、命名
服务、识别器、STRM 服务、配置与快照状态全部由插件壳构造注入。

导出是懒加载（PEP 562 ``__getattr__``）：子模块里有重依赖
（``media_targets`` 要 ``app.chain``、``naming`` 要
``app.modules.filemanager``），包 ``__init__`` 不能在导入任一子模块
时就全拉起来，否则精简测试环境下 ``from ...library.naming import ...``
这类子模块导入会先炸在包初始化上。
"""

from __future__ import annotations

from typing import Any

__all__ = [
    "OrganizeService",
    "GroupPlan",
    "TargetFile",
    "QUARANTINE_DIR",
    "recognize_package",
    "build_recognition_meta",
    "recognize_once",
    "SyncNamingService",
    "MediaTargetsService",
    "MpOrganizeMixin",
    "PLUGIN_TRIGGER_DOWNLOADER",
]

_LAZY_EXPORTS = {
    "OrganizeService": (".service", "OrganizeService"),
    "GroupPlan": (".service", "GroupPlan"),
    "TargetFile": (".service", "TargetFile"),
    "QUARANTINE_DIR": (".plan", "QUARANTINE_DIR"),
    "recognize_package": (".recognize", "recognize_package"),
    # P5-9：两 helper 已搬回 core/services/media_resolve.py，懒导出留壳
    # 指向新家（字符串 import，不产生 AST 边；真实依赖在 recognize.py）。
    "build_recognition_meta": ("..core.services.media_resolve", "build_recognition_meta"),
    "recognize_once": ("..core.services.media_resolve", "recognize_once"),
    "SyncNamingService": (".naming", "SyncNamingService"),
    "MediaTargetsService": (".media_targets", "MediaTargetsService"),
    "MpOrganizeMixin": (".mp_organize", "MpOrganizeMixin"),
    "PLUGIN_TRIGGER_DOWNLOADER": (
        ".mp_organize",
        "PLUGIN_TRIGGER_DOWNLOADER",
    ),
}


def __getattr__(name: str) -> Any:
    """懒导出：只在调用方真的取用某个名字时才加载对应子模块。"""
    if name in _LAZY_EXPORTS:
        import importlib

        module_name, attr = _LAZY_EXPORTS[name]
        module = importlib.import_module(module_name, __package__)
        return getattr(module, attr)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
