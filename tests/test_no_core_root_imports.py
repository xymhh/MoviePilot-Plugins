"""架构门禁：插件源码不得从 core 包根导入符号。

历史上 `core/__init__.py` 同时拉起 cloud/search/drive_manager/delegation
等 20+ 模块，任何 `from ..core import X` 都会在热重载时放大依赖环，曾两次
触发 `_ModuleLock` 死锁。所有调用方必须直连叶子模块
（`core.delegation` / `core.search` / `core.cloud` / `notify.templates`）。
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugins.v3" / "cloudsubscribex"

ROOT_IMPORT = re.compile(
    r"^\s*from\s+(?:\.\.core|\.core|cloudsubscribex\.core)\s+import\s",
    re.MULTILINE,
)


def test_no_core_root_imports():
    offenders = []
    for path in PLUGIN.rglob("*.py"):
        if path.name == "__init__.py" and path.parent.name == "core":
            continue
        if "__pycache__" in path.parts:
            continue
        text = path.read_text(encoding="utf-8")
        if ROOT_IMPORT.search(text):
            offenders.append(str(path.relative_to(ROOT)))
    assert offenders == [], f"core 根导入回归（改走叶子模块）：{offenders}"


if __name__ == "__main__":
    import unittest

    unittest.main()
