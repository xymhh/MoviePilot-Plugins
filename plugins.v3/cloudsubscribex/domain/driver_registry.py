"""网盘驱动注册表（P5-4：从 drive/scanner.py 搬入 domain）。

只依赖 ``DriverDefinition`` + 标准库（domain 门禁：不得 import 插件包
或 ``app.*``，``app.log`` 除外；本模块连 ``app.log`` 都不用）。

显式注册，不再目录扫描：7 家 ``drive/*/definition.py`` 各自用
``@DriverRegistry.register`` 修饰定义类；``drive/__init__.py`` 显式
import 7 个 definition 模块触发注册（bootstrap 之前）。``discover()``
的目录扫描已删除——只搬文件、不删扫描，等于把边藏进
``importlib.import_module`` 字符串里，不是真解耦（P5 计划 P5-4“诚实点”）。

``register`` 是幂等的：同一 id 反复注册同一类是 no-op；不同类抢同一 id
时后者覆盖（与旧 ``discover()`` 的覆盖语义一致）。
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Type

from .definitions import DriverDefinition


class DriverRegistry:
    """网盘驱动注册中心：显式注册的自描述规范与元数据。"""

    _definitions: Dict[str, Type[DriverDefinition]] = {}

    @classmethod
    def register(
        cls, definition_cls: Type[DriverDefinition]
    ) -> Type[DriverDefinition]:
        """显式注册一个网盘驱动规范；亦可作类装饰器使用。"""
        if definition_cls and getattr(definition_cls, "id", None):
            cls._definitions[definition_cls.id] = definition_cls
        return definition_cls

    @classmethod
    def ensure_registered(cls) -> None:
        """注册表非空断言：显式注册缺失时立刻报错，而不是静默丢默认值。

        ``core/config.py`` 的 ``collect_definitions_defaults()`` 外层
        try/except 会把注册缺失吞成“默认值缺失”，故注册点
        （``drive/__init__.py``）在 import 7 家 definition 模块后调本方法。
        """
        assert cls._definitions, (
            "DriverRegistry 为空：7 家 definition 模块未注册；"
            "检查 drive/__init__.py 是否显式 import 了它们（P5-4）"
        )

    @classmethod
    def get_definitions(cls) -> List[Type[DriverDefinition]]:
        """按配置排序返回所有已注册的网盘驱动定义。"""
        return sorted(cls._definitions.values(), key=lambda d: getattr(d, "order", 100))

    @classmethod
    def get_driver_schemas(cls, context: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
        """生成所有网盘驱动的动态表单元数据，直接下发给前端进行自适应渲染。"""
        schemas = []
        for def_cls in cls.get_definitions():
            subtab = {
                "value": def_cls.id,
                "title": def_cls.name,
                "icon": def_cls.icon,
            }
            groups = [g.to_dict() for g in def_cls.get_config_groups(context)]
            schemas.append({
                "id": def_cls.id,
                "subtab": subtab,
                "groups": groups,
            })
        return schemas


def get_driver_definitions() -> List[Type[DriverDefinition]]:
    """获取所有已注册的网盘驱动定义列表。"""
    return DriverRegistry.get_definitions()
