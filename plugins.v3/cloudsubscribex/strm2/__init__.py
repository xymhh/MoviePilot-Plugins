"""dev.32 目录镜像式 STRM 子系统（方案 A，照搬 p115strmhelper 语义）。

设计要点（与旧 ``strm/`` 的根本差别）：

* 115 媒体根 ``pan_media_root`` 与本地镜像根 ``mirror_root`` 逐级对应，
  一个云端视频文件对应一个同名（换扩展名为 ``.strm``）的本地文件，
  不再自行重算 MP 分类目录——从机制上消除三方目录不一致与重复 STRM。
* 遍历走 CSX 驱动抽象（``CloudDriveCapability.DIRECTORY_READ``，见
  ``pan_tree.py`` 的选择说明），不直接依赖 p115client 工具层。
* 旧 ``strm/`` 模块保留为薄壳，端点与调用方不变；新入口在 ``api.py``。

本包不 import p115strmhelper 的任何模块（只读参考）。
"""

from .generator import StrmGenerater, StrmUrlGetter, get_strm_filename
from .full import FullSyncService, WriteQueue
from .increment import IncrementSyncService, diff_trees
from .localtree import LocalEntry, LocalTree, scan_local_tree
from .mediarefresh import MediaRefreshService
from .pan_tree import FileEntry, iter_media_tree, iter_pan_tree, pan_tree_entries
from .remove_unless import RemoveUnlessService
from .service import Strm2Service

__all__ = [
    "FileEntry",
    "FullSyncService",
    "IncrementSyncService",
    "LocalEntry",
    "LocalTree",
    "MediaRefreshService",
    "RemoveUnlessService",
    "Strm2Service",
    "StrmGenerater",
    "StrmUrlGetter",
    "WriteQueue",
    "diff_trees",
    "get_strm_filename",
    "iter_media_tree",
    "iter_pan_tree",
    "pan_tree_entries",
    "scan_local_tree",
]
