# generator.py —— STRM 内容生成器（复用 utils/strm.py，不复制代码）。
"""STRM 内容生成器与模板变量适配。

``StrmGenerator`` 本体在 ``utils/strm.py``（阶段 C 集成步骤再物理迁移），
这里只做直接 re-export + 两件新驱动适配：

1. dict → 模板变量适配（已定决策 2）：新驱动 ``list_directory`` 返回
   dict（含 ``pickcode``），没有旧 ``_playback_reference.reference_values``
   方法；``reference_values_from_dict`` 在 strm 侧完成适配，不改 driver/p115。
2. ``create_generator``：壳接线用的构造 helper（base_url / template /
   provider_variables，默认 ``("pickcode",)``，与旧 115
   ``P115PlaybackReference.template_variables`` 一致）。
"""

from __future__ import annotations

from typing import Any, Dict, Iterable, Mapping, Optional

from ..utils.strm import (
    DEFAULT_VIDEO_EXTENSIONS,
    SHARE_QUERY_KEYS,
    StrmGenerator,
    StrmTemplateError,
    build_share_strm_url,
    plan_share_strm_files,
)

__all__ = [
    "DEFAULT_VIDEO_EXTENSIONS",
    "SHARE_QUERY_KEYS",
    "StrmGenerator",
    "StrmTemplateError",
    "build_share_strm_url",
    "create_generator",
    "plan_share_strm_files",
    "reference_values_from_dict",
    "template_values_complete",
]


def create_generator(
        base_url: str,
        template: Optional[str] = None,
        provider_variables: Iterable[str] = ("pickcode",),
) -> StrmGenerator:
    """按壳配置建 ``StrmGenerator``（base_url 为空时沿用旧行为：报模板错）。"""
    return StrmGenerator(
        base_url,
        template if template is not None else StrmGenerator.REDIRECT_TEMPLATE,
        provider_variables=provider_variables,
    )


def reference_values_from_dict(item: Any) -> Dict[str, str]:
    """新驱动 dict → STRM 模板变量 ``{pickcode, …}``。

    接受新驱动的 dict（``list_directory`` / ``find_file`` 的返回项）、
    旧 ``CloudFile``（``playback_values``）、以及 scan.py 的目录条目
    （``pickcode`` / ``playback_values`` 属性）。读不到 pickcode 时
    返回空 dict，调用方按“变量不全”处理（重查一次，仍不全则生成失败，
    不静默写出缺变量的 STRM）。
    """
    values: Dict[str, str] = {}
    mapping: Mapping[str, Any] = {}
    if isinstance(item, Mapping):
        mapping = item
    else:
        playback = getattr(item, "playback_values", None)
        if isinstance(playback, Mapping):
            mapping = dict(playback)
        pickcode = getattr(item, "pickcode", None)
        if pickcode:
            merged = dict(mapping)
            merged["pickcode"] = pickcode
            mapping = merged
    if not isinstance(mapping, Mapping):
        return values
    # 115 原始响应里 pickcode 也可能叫 pc；playback_values 里的同名键优先。
    pickcode = mapping.get("pickcode") or mapping.get("pc")
    if pickcode:
        values["pickcode"] = str(pickcode).strip()
    nested = mapping.get("playback_values")
    if isinstance(nested, Mapping):
        for key, value in nested.items():
            if value is not None and str(value).strip():
                values.setdefault(str(key), str(value).strip())
    return {key: value for key, value in values.items() if value}


def template_values_complete(
        template_values: Dict[str, str],
        required: Iterable[str],
) -> bool:
    """模板变量是否齐全：required 里的变量都得有非空值。"""
    return all(
        str((template_values or {}).get(name) or "").strip()
        for name in required
    )
