# duplicates.py —— 兄弟去重 + 删除屏蔽登记（复用旧模块，不复制代码）。
"""同集兄弟 STRM 清理与删除屏蔽登记。

``cleanup_sibling_strms`` 的本体在 ``subscribe/engine/strm_duplicates.py``
（阶段 C 集成步骤再决定是否物理迁移），这里只持注册回调：
本体所在模块在导入末尾向这里注册（import 即注册，P5-5/P5-8 同款），
本模块不再 import subscribe 包——P5-10 断 ``strm→subscribe`` 边。
未注入时按 fail-open 处理（返回 []），清理失败不影响生成主流程。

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
    "register_cleanup_fn",
    "suppress_deleted_strm_path",
]

#: 同集旧 STRM 清理本体（``subscribe/engine/strm_duplicates.py`` 的
#: ``cleanup_sibling_strms``），由本体所在模块在导入末尾注册；未注入时为 None，
#: 清理按 fail-open 跳过。本模块绝不 import subscribe 包（P5-10）。
_cleanup_fn: Optional[Callable[..., List[Path]]] = None


def register_cleanup_fn(fn: Optional[Callable[..., List[Path]]]) -> None:
    """注册同集旧 STRM 清理本体（本体模块导入末尾自注册用；可重复注册，后者覆盖前者）。

    ``fn`` 为 None 时清空注册（清理退回 fail-open）。非可调用值直接
    拒绝，避免调用时才炸在生成主流程里。
    """
    global _cleanup_fn
    if fn is not None and not callable(fn):
        raise TypeError("cleanup_fn 须可调用或为 None")
    _cleanup_fn = fn


def _load_cleanup_fn() -> Optional[Callable[..., List[Path]]]:
    """取已注册的清理本体；未注册时返回 None（fail-open，清理直接跳过）。"""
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
