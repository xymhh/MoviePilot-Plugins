"""pytest 收集配置：隔离尚未迁移到 v3 结构的 v2 回归测试。

``v3_quarantine.txt`` 每行一个文件（``#`` 后为隔离原因）。移植完成后从
清单删掉对应行即可回到 CI；这里刻意不做通配，避免新测试被静默吞掉。
"""

from pathlib import Path

_MANIFEST = Path(__file__).with_name("v3_quarantine.txt")


def _load_ignored() -> list[str]:
    if not _MANIFEST.is_file():
        return []
    ignored: list[str] = []
    for line in _MANIFEST.read_text(encoding="utf-8").splitlines():
        entry = line.split("#", 1)[0].strip()
        if entry:
            ignored.append(entry)
    return ignored


collect_ignore = _load_ignored()
