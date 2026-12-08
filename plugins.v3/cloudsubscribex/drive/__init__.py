"""网盘驱动包。

P5-4：7 家 definition 模块在此显式 import，各自模块级的
``@DriverRegistry.register`` 在包导入时完成注册（bootstrap 之前）；
注册完成后 ``ensure_registered()`` 断言注册表非空——注册缺失时立刻
报错，而不是等 ``collect_definitions_defaults()`` 静默丢默认值。
``discover()`` 的目录扫描已删除，注册表只认显式注册。
"""

from ..domain.driver_registry import DriverRegistry, get_driver_definitions
from .alipan.definition import AliPanDriverDefinition  # noqa: F401 - 显式注册用导入
from .guangya.definition import GuangyaDriverDefinition  # noqa: F401 - 显式注册用导入
from .p115.definition import P115DriverDefinition  # noqa: F401 - 显式注册用导入
from .p123.definition import P123DriverDefinition  # noqa: F401 - 显式注册用导入
from .quark.definition import QuarkDriverDefinition  # noqa: F401 - 显式注册用导入
from .tianyi.definition import TianyiDriverDefinition  # noqa: F401 - 显式注册用导入
from .yun139.definition import Yun139DriverDefinition  # noqa: F401 - 显式注册用导入

# P5-4：注册表非空断言（注册缺失时立刻报错，见 domain/driver_registry）。
DriverRegistry.ensure_registered()

__all__ = [
    "AliPanDriverDefinition",
    "DriverRegistry",
    "GuangyaDriverDefinition",
    "P115DriverDefinition",
    "P123DriverDefinition",
    "QuarkDriverDefinition",
    "TianyiDriverDefinition",
    "Yun139DriverDefinition",
    "get_driver_definitions",
]
