"""
剧集查询测试共用加载器：模型文件用 importlib 直加载，db_manager 父包用假模块顶替宿主链。

各测试文件共用同一个假 Base，保证模型只加载一次、表只注册一份。
"""

import importlib
import sys
import types
from pathlib import Path

from sqlalchemy.orm import DeclarativeBase

PLUGIN = Path(__file__).resolve().parent.parent


class DramaTestBase(DeclarativeBase):
    pass


def load_drama_modules():
    """加载模型 / store / service 模块（幂等，多文件共用）。"""
    if "p115strmhelperx.drama_inspector.service" in sys.modules:
        return (
            sys.modules["p115strmhelperx.drama_inspector.store"],
            sys.modules["p115strmhelperx.drama_inspector.service"],
        )
    pkg = types.ModuleType("p115strmhelperx")
    pkg.__path__ = [str(PLUGIN)]
    sys.modules.setdefault("p115strmhelperx", pkg)
    dbm = types.ModuleType("p115strmhelperx.db_manager")
    dbm.P115StrmHelperXBase = DramaTestBase
    sys.modules["p115strmhelperx.db_manager"] = dbm
    models_pkg = types.ModuleType("p115strmhelperx.db_manager.models")
    models_pkg.__path__ = [str(PLUGIN / "db_manager" / "models")]
    sys.modules["p115strmhelperx.db_manager.models"] = models_pkg
    drama_pkg = types.ModuleType("p115strmhelperx.drama_inspector")
    drama_pkg.__path__ = [str(PLUGIN / "drama_inspector")]
    sys.modules["p115strmhelperx.drama_inspector"] = drama_pkg
    importlib.import_module("p115strmhelperx.db_manager.models.drama_inspector")
    store = importlib.import_module("p115strmhelperx.drama_inspector.store")
    service = importlib.import_module("p115strmhelperx.drama_inspector.service")
    return store, service
