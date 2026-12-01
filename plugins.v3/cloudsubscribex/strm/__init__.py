# strm/ —— CSX 重构阶段 C：STRM 生成服务（只做 STRM，不做整理）。
"""STRM 生成服务（阶段 C）。

内容形态（已定决策 1）：沿用插件 ``/redirect`` 302 端点形态
（``StrmGenerator`` 现状），不改直链；新驱动 ``provider.export_strm``
只当取直链的工具方法，不作 STRM 内容来源。

本包只做纯生成 + 全量/增量/校验 + 分享/迁移；待终态队列
（``_queue_file_finalize``）留在 ``SyncHandler``（阶段 D 范围），
不实现 ``_generate_or_queue_strm(_batch)`` 的队列逻辑。

复用（直接 import，不复制代码；物理迁移由集成步骤统一做）：
- ``utils/strm.py``：``StrmGenerator`` / 分享型 STRM helper（见 generator.py）
- ``utils/strm_scan.py``：全量遍历 + 断点续扫（见 scan.py）
- ``utils/strm_export.py``：增量导出树比对 + 孤儿清扫（见 export_tree.py）
- ``drive/p115/strm_export.py``：``P115StrmExport`` 导出目录树（见 export_tree.py，
  阶段 C 已把该类物理搬入 ``strm/export_tree.py``，旧文件已删）
- ``subscribe/engine/strm_duplicates.py``：``cleanup_sibling_strms``（见 duplicates.py）
- ``utils/strm_deletion_suppression.py``：删除屏蔽登记（见 duplicates.py）
- ``utils/legacy_strm.py``：旧 STRM 迁移（见 service.py）

新驱动只返回 dict（``list_directory`` → ``List[Dict]``），旧工具要的是
``CloudFile`` / ``DirectoryLookup`` / ``DirectoryListing`` 形态：
适配层在 scan.py（目录读写适配）与 generator.py（dict → 模板变量适配），
不改 ``driver/p115``（阶段 A 已推 PR）。
"""

from .generator import (
    DEFAULT_VIDEO_EXTENSIONS,
    StrmGenerator,
    StrmTemplateError,
    build_share_strm_url,
    create_generator,
    plan_share_strm_files,
    reference_values_from_dict,
    template_values_complete,
)
from .service import StrmService

__all__ = [
    "DEFAULT_VIDEO_EXTENSIONS",
    "StrmGenerator",
    "StrmService",
    "StrmTemplateError",
    "build_share_strm_url",
    "create_generator",
    "plan_share_strm_files",
    "reference_values_from_dict",
    "template_values_complete",
]
