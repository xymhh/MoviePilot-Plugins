"""签到契约读取端口（P5-5：core→checkin 断环的反转点）。

core 不再直接 import checkin 包，改为读本端口；checkin/registry.py
在 import 时把自己的聚合函数注册进来（聚合逻辑与缓存仍在
checkin/registry.py，本模块不复制、不持有任何定义数据）。

未注册时返回空结果（fail-open，与 core/config.py 外层 try/except
的降级一致）。生产环境插件根 ``__init__.py:81`` 常驻 import checkin，
注册一定先于任何一次读取发生；单测里只读 core 路径、不 import checkin
的文件（如 test_phase_d_cleanup）拿到空结果，与此前“桩成空”的意图一致。
"""

from __future__ import annotations

from typing import Any, Callable, Dict, Optional

from .definitions import CheckinDefinition

_DEFINITIONS_PROVIDER: Optional[Callable[[], Dict[str, CheckinDefinition]]] = None
_SCHEMAS_PROVIDER: Optional[Callable[[], Dict[str, Any]]] = None


def register_checkin_provider(
    definitions_fn: Callable[[], Dict[str, CheckinDefinition]],
    schemas_fn: Callable[[], Dict[str, Any]],
) -> None:
    """注册签到定义的唯一来源（checkin/registry.py 在 import 时调用）。

    幂等覆盖：重复注册同一对函数是 no-op 语义的覆盖，不报错。
    """
    global _DEFINITIONS_PROVIDER, _SCHEMAS_PROVIDER
    _DEFINITIONS_PROVIDER = definitions_fn
    _SCHEMAS_PROVIDER = schemas_fn


def get_checkin_definitions() -> Dict[str, CheckinDefinition]:
    """返回已注册的签到提供方自描述（与 checkin.registry 同一对象）。"""
    if _DEFINITIONS_PROVIDER is None:
        return {}
    return _DEFINITIONS_PROVIDER()


def get_checkin_schemas() -> Dict[str, Any]:
    """返回签到前端 schemas（与 checkin.registry 同一返回语义：深拷贝）。"""
    if _SCHEMAS_PROVIDER is None:
        return {"providers": [], "groups": []}
    return _SCHEMAS_PROVIDER()
