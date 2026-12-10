"""dev.32 STRM2 测试公共加载器：只加载纯逻辑模块，不触发插件 __init__。

``cloudsubscribex/__init__.py`` 需要 MoviePilot 宿主（fastapi 等），本地缺依赖；
strm2 的核心模块只依赖标准库 + domain.cloud，这里注册一个空壳包并指向真实
源码目录，绕过重 __init__，让新单测本地可跑（CI 仍可加载完整插件）。
"""

import sys
import types
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
PLUGIN_DIR = REPO / "plugins.v3" / "cloudsubscribex"


def load_strm2_modules():
    """注册轻量包并返回 (generator, full, pan_tree, localtree, increment, remove_unless)。"""
    for name, path in (
        ("cloudsubscribex", PLUGIN_DIR),
        ("cloudsubscribex.strm2", PLUGIN_DIR / "strm2"),
        ("cloudsubscribex.domain", PLUGIN_DIR / "domain"),
    ):
        module = sys.modules.get(name)
        if module is None:
            module = types.ModuleType(name)
            module.__path__ = [str(path)]
            sys.modules[name] = module
    import importlib

    def _load(name):
        return importlib.import_module(f"cloudsubscribex.strm2.{name}")

    return (
        _load("generator"), _load("full"), _load("pan_tree"),
        _load("localtree"), _load("increment"), _load("remove_unless"),
    )
