"""兼容转接：DriverRegistry 已在 P5-4 搬到 domain/driver_registry.py，本模块只留重导出。

老 import 路径照常用；新代码请直接从 domain.driver_registry import。
``discover()`` 的目录扫描已删除：注册表只认 7 家 definition 模块的显式
注册（``drive/__init__.py`` 显式 import 触发，见 P5 计划 P5-4）。
"""

from ..domain.driver_registry import DriverRegistry, get_driver_definitions

__all__ = [
    "DriverRegistry",
    "get_driver_definitions",
]
