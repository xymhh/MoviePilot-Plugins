# duplicates.py —— 兄弟去重 + 删除屏蔽登记（复用旧模块，不复制代码）。
"""同集兄弟 STRM 清理与删除屏蔽登记。

``cleanup_sibling_strms`` 的本体在 ``subscribe/engine/strm_duplicates.py``
（阶段 C 集成步骤再决定是否物理迁移），这里延迟 import 后转发：
``subscribe.engine`` 包拉起的依赖链很重（naming / core.media 等），
strm 包在模块级 import 它会在插件启动早期付出不必要的加载成本，
且与旧代码的导入死锁注释（utils/strm_export.py）同理，能晚则晚。
首次调用失败时按 fail-open 处理（返回 []），清理失败不影响生成主流程。

删除屏蔽（已定语义）：插件主动删的 ``.strm`` 须登记屏蔽，防 Emby
``library.deleted`` 触发深度删除连锁误删网盘视频（v1.31.6 事故）。
登记动作本身由壳注入的 ``on_strm_deleted`` 回调承担（壳里就是
``SyncHandler.suppress_strm_deletion``，含本地→媒体服务器路径翻译）；
这里只做防御式转发，回调缺失/抛错都不影响删除主流程。
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Callable, List, Optional

from ..utils.strm_deletion_suppression import (
    StrmDeletionSuppression,
    normalize_media_server_path,
    suppress_deleted_strm_path,
)

logger = logging.getLogger(__name__)

__all__ = [
    "StrmDeletionSuppression",
    "cleanup_sibling_strms",
    "normalize_media_server_path",
    "note_strm_deleted",
    "suppress_deleted_strm_path",
]

_cleanup_fn: Optional[Callable[..., List[Path]]] = None


def _load_cleanup_fn() -> Optional[Callable[..., List[Path]]]:
    """延迟加载旧 ``cleanup_sibling_strms``（首次调用时一次）。"""
    global _cleanup_fn
    if _cleanup_fn is not None:
        return _cleanup_fn
    try:
        from ..subscribe.engine.strm_duplicates import (
            cleanup_sibling_strms as old_cleanup,
        )
    except Exception as error:  # noqa: BLE001 - 旧模块不可用时清理直接跳过
        logger.warning(f"同集旧 STRM 清理不可用（旧模块加载失败）：{error}")
        return None
    _cleanup_fn = old_cleanup
    return _cleanup_fn


def cleanup_sibling_strms(
        local_dir: Any,
        written_path: Any,
        meta_factory: Any = None,
        episode_fallback: Any = None,
) -> List[Path]:
    """新 .strm 写成功后，删掉同目录下同集的旧 .strm（+ 同主干 .nfo）。

    旧语义（v1.31.0）：只删本地指针文件，不动网盘视频；单文件失败不影响
    其他兄弟；本函数永不抛错到生成主流程。
    """
    fn = _load_cleanup_fn()
    if fn is None:
        return []
    try:
        return list(fn(local_dir, written_path, meta_factory, episode_fallback) or [])
    except Exception as error:  # noqa: BLE001 - 清理失败不影响生成
        logger.warning(f"清理同集旧 STRM 失败：{written_path}，{error}")
        return []


def note_strm_deleted(
        path: Any,
        on_strm_deleted: Optional[Callable[[Any], None]] = None,
) -> bool:
    """插件主动删了一份 .strm：经 ``on_strm_deleted`` 登记删除屏蔽。

    回调缺失、非可调用或抛错时返回 False，不抛错（删除主流程不受影响）。
    """
    if on_strm_deleted is None or not callable(on_strm_deleted):
        return False
    try:
        on_strm_deleted(path)
    except Exception as error:  # noqa: BLE001 - 登记失败不影响删除主流程
        logger.debug(f"STRM 删除屏蔽登记失败：{path}（{error}）", exc_info=True)
        return False
    return True
