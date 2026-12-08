"""无状态数字/大小格式化助手（P5-4：从 drive/common.py 搬入 utils）。

``format_size`` 内部调宿主 ``app.utils.string.StringUtils``，进不了
domain，只能落 utils。宿主导入做 try/except 降级：测试环境无宿主桩时
``StringUtils`` 为 None，走手动格式化分支；宿主桩返回非 str（如
MagicMock）时同样回落手动分支，不把 Mock 写进文案。
"""

from __future__ import annotations

from typing import Any, Optional

from app.log import logger

try:
    from app.utils.string import StringUtils
except Exception:  # pragma: no cover - 测试环境无宿主桩时降级
    StringUtils = None


def safe_int(value: Any) -> int:
    """将外部接口值转换为整数，空值和非法值按 0 处理。"""
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def positive_int(value: Any) -> Optional[int]:
    """将外部接口值转换为正整数，空值或非正值返回 None。"""
    val = safe_int(value)
    return val if val > 0 else None


def format_size(value: Any, default: str = "") -> str:
    """通过 MoviePilot 平台工具格式化外部字节值。"""
    size = safe_int(value)
    if size <= 0 and default:
        return default
    if StringUtils is not None:
        format_fn = getattr(StringUtils, "format_size", None)
        if callable(format_fn):
            try:
                result = format_fn(max(0, size))
            except Exception:
                logger.debug("format_size 分支忽略异常", exc_info=True)
            else:
                # 宿主桩（MagicMock）会返回非 str：回落手动分支，不把 Mock 写进文案。
                if isinstance(result, str):
                    return result
    amount = float(size)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if amount < 1024 or unit == "TB":
            digits = 0 if amount >= 100 else 1
            return f"{amount:.{digits}f} {unit}"
        amount /= 1024
    return default or "0 B"
