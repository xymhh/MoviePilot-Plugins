"""dev.32 ``StrmUrlGetter``：pickcode/file_name → 插件 /redirect URL。

沿用 CSX 现有 ``emby/redirect.py`` 端点与 ``strm_url_template`` 模板语义，
本模块是 ``generator.StrmUrlGetter`` 的独立入口（架构分文件，便于单测）。
只依赖标准库。
"""

from __future__ import annotations

from typing import Any, Dict, Mapping, Optional

from .generator import (
    DEFAULT_BASE_URL,
    REDIRECT_PATH,
    REDIRECT_TEMPLATE,
    StrmTemplateError,
    StrmUrlGetter as _StrmUrlGetter,
)

__all__ = [
    "DEFAULT_BASE_URL",
    "REDIRECT_PATH",
    "REDIRECT_TEMPLATE",
    "StrmTemplateError",
    "StrmUrlGetter",
]


class StrmUrlGetter(_StrmUrlGetter):
    """与 ``generator.StrmUrlGetter`` 同语义的独立入口。"""

    def __init__(
            self,
            base_url: str = "",
            template: Optional[str] = None,
            provider_variables: Any = ("pickcode",),
    ) -> None:
        super().__init__(base_url, template, provider_variables)

    @staticmethod
    def template_values_from_dict(item: Mapping[str, Any]) -> Dict[str, str]:
        pickcode = item.get("pickcode") or item.get("pc") or ""
        return {"pickcode": str(pickcode).strip()} if pickcode else {}
