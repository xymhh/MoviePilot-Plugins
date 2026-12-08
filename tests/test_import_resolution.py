"""回归单测：插件树相对 import 解析（3.1.0 真机加载失败的回归防护）。

3.1.0 教训：重构搬模块后漏改的两处相对 import（``core.services -> core.checkin``、
``core.aria2 -> core.transfer``），名字 grep 查不出来，本地单测因桩遮住也没报，
真机安装直接加载失败（``No module named 'app.plugins.cloudsubscribex.core.checkin'``）。
P5-7 起 aria2 搬进 ``downloader/aria2``，下面夹具里的坏 import 同步改到新家
（``downloader.aria2 -> cloudsubscribex.transfer``）。

本测试遍历插件树所有 .py 文件，解析 AST，对每个相对 import 按层级解析成绝对
模块路径，检查对应 .py 文件或包 ``__init__.py`` 是否存在；修完后必须 0 缺失。

关键细节：对非 ``__init__.py`` 文件，包是所在目录，不是文件名（这个细节算错
会报上千个假阳性）。

纯标准库，不依赖插件运行环境（app.* 桩），unittest 跑。
"""

from __future__ import annotations

import ast
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
V3_DIR = REPO_ROOT / "plugins.v3"
PLUGIN_DIR = V3_DIR / "cloudsubscribex"


def file_package(path: Path, v3_dir: Path = V3_DIR) -> list[str]:
    """文件相对 plugins.v3 的包路径。

    ``__init__.py`` 的包是所在目录；其余 .py 的包也是所在目录（不是文件名）。
    """
    rel = path.relative_to(v3_dir)
    return list(rel.parts[:-1])


def resolve_import(pkg: list[str], node: ast.ImportFrom) -> list[str] | None:
    """相对 import 解析成绝对模块路径（点分列表）。

    level=1 为当前包；level 每多 1 上一级。越过包根返回 None。
    """
    level = node.level
    if level == 0:
        return None  # 绝对 import，不归本测试管
    if level - 1 > len(pkg):
        return None  # 越过包根
    base = pkg[: len(pkg) - (level - 1)]
    if node.module:
        base = base + node.module.split(".")
    return base


def module_file(parts: list[str], v3_dir: Path = V3_DIR) -> Path | None:
    """绝对模块路径对应的文件：<parts>.py 或 <parts>/__init__.py；不存在返回 None。"""
    if not parts:
        return None
    mod_path = v3_dir.joinpath(*parts)
    py_file = mod_path.with_suffix(".py")
    if py_file.is_file():
        return py_file
    init_file = mod_path / "__init__.py"
    if init_file.is_file():
        return init_file
    return None


def _top_level_names(path: Path) -> tuple[set[str], bool]:
    """目标模块顶层名字集合 + 是否定义了模块级 __getattr__（懒加载）。

    名字来源：顶层 def/class、顶层 import 别名、顶层赋值目标、__all__ 里的字符串、
    以及一层 if（如 if TYPE_CHECKING）里的顶层 import。
    """
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except (SyntaxError, UnicodeDecodeError):
        return set(), False
    names: set[str] = set()
    has_getattr = False

    def _collect_import_aliases(node: ast.ImportFrom | ast.Import) -> None:
        for alias in node.names:
            if alias.name == "*":
                continue
            names.add((alias.asname or alias.name).split(".")[0])

    def _collect_stmts(stmts: list[ast.stmt]) -> None:
        """收集一批顶层语句定义的名字；if/try 块向下递归一层（条件 import/赋值也是模块级名字）。"""
        nonlocal has_getattr
        for node in stmts:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                names.add(node.name)
                if node.name == "__getattr__":
                    has_getattr = True
            elif isinstance(node, ast.Import):
                _collect_import_aliases(node)
            elif isinstance(node, ast.ImportFrom):
                _collect_import_aliases(node)
            elif isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name):
                        names.add(target.id)
                        if target.id == "__all__" and isinstance(
                            node.value, (ast.List, ast.Tuple)
                        ):
                            for elt in node.value.elts:
                                if isinstance(elt, ast.Constant) and isinstance(
                                    elt.value, str
                                ):
                                    names.add(elt.value)
                    elif isinstance(target, ast.Tuple):
                        for elt in target.elts:
                            if isinstance(elt, ast.Name):
                                names.add(elt.id)
            elif isinstance(node, ast.AnnAssign) and isinstance(
                node.target, ast.Name
            ):
                names.add(node.target.id)
            elif isinstance(node, ast.If):
                _collect_stmts(node.body)
                _collect_stmts(node.orelse)
            elif isinstance(node, (ast.Try, ast.TryStar)):
                _collect_stmts(node.body)
                _collect_stmts(node.orelse)
                _collect_stmts(node.finalbody)
                for handler in node.handlers:
                    _collect_stmts(handler.body)

    _collect_stmts(tree.body)
    return names, has_getattr


def _is_submodule(parts: list[str], name: str, v3_dir: Path = V3_DIR) -> bool:
    """名字是否为目标模块下的子模块（<parts>/<name>.py 或 <parts>/<name>/__init__.py）。"""
    base = v3_dir.joinpath(*parts, name)
    return base.with_suffix(".py").is_file() or (base / "__init__.py").is_file()


def check_file(path: Path, v3_dir: Path = V3_DIR) -> list[str]:
    """检查单个文件的所有相对 import，返回问题描述列表（无问题为空列表）。"""
    problems: list[str] = []
    pkg = file_package(path, v3_dir)
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except (SyntaxError, UnicodeDecodeError) as exc:
        return [f"{path}: 无法解析: {exc}"]
    for node in ast.walk(tree):
        if not isinstance(node, ast.ImportFrom) or node.level == 0:
            continue
        rel = "." * node.level + (node.module or "")
        parts = resolve_import(pkg, node)
        if parts is None:
            problems.append(
                f"{path}:{node.lineno}: 相对 import 越过包根: {rel}"
            )
            continue
        target = module_file(parts, v3_dir)
        if target is None:
            problems.append(
                f"{path}:{node.lineno}: 相对 import 目标不存在: "
                f"{rel} -> {'.'.join(parts)}"
            )
            continue
        # 名字级检查（尽力而为）：目标模块里找不到名字、也不是子模块、
        # 且模块没有懒加载 __getattr__ 时才报。
        names, has_getattr = _top_level_names(target)
        if has_getattr:
            continue
        for alias in node.names:
            if alias.name == "*":
                continue
            name = alias.name
            if name in names:
                continue
            if _is_submodule(parts, name, v3_dir):
                continue
            problems.append(
                f"{path}:{node.lineno}: 名字 {name!r} 在 {'.'.join(parts)} 中不存在"
            )
    return problems


def check_tree(plugin_dir: Path = PLUGIN_DIR, v3_dir: Path = V3_DIR) -> list[str]:
    """检查整棵插件树，返回全部问题描述。"""
    problems: list[str] = []
    for path in sorted(plugin_dir.rglob("*.py")):
        problems.extend(check_file(path, v3_dir))
    return problems


class TestImportResolution(unittest.TestCase):
    def test_no_missing_relative_imports(self):
        """全树相对 import 全部解析通过，0 缺失（3.1.0 回归防护）。"""
        problems = check_tree()
        self.assertEqual(
            [],
            problems,
            "插件树存在无法解析的相对 import（共 %d 处）:\n%s"
            % (len(problems), "\n".join(problems[:50])),
        )

    def test_resolver_flags_known_bad_imports(self):
        """解析器能抓住 3.1.0 那类坏 import：修好后 0 缺失，修坏时报出来。"""
        with tempfile.TemporaryDirectory() as tmp:
            v3 = Path(tmp) / "plugins.v3"
            plugin = v3 / "cloudsubscribex"
            # 坏的：core.checkin 不存在、core.transfer 不存在
            bad_services = plugin / "core" / "services" / "__init__.py"
            bad_services.parent.mkdir(parents=True)
            bad_services.write_text(
                "from ..checkin.service import CheckinService\n", encoding="utf-8"
            )
            bad_aria2 = plugin / "downloader" / "aria2" / "service.py"
            bad_aria2.parent.mkdir(parents=True)
            bad_aria2.write_text(
                "from ..transfer import _LinkRefresher, _ProgressGate\n",
                encoding="utf-8",
            )
            problems = check_tree(plugin, v3)
            self.assertEqual(2, len(problems), problems)
            self.assertTrue(
                any("core.checkin" in p for p in problems), problems
            )
            self.assertTrue(
                any("downloader.transfer" in p for p in problems), problems
            )
            # 好的：目标存在且名字存在
            good_checkin = plugin / "checkin" / "service.py"
            good_checkin.parent.mkdir(parents=True)
            good_checkin.write_text(
                "class CheckinService:\n    pass\n", encoding="utf-8"
            )
            good_download = plugin / "downloader" / "base.py"
            good_download.parent.mkdir(parents=True, exist_ok=True)
            good_download.write_text(
                "class _LinkRefresher:\n    pass\n\n\nclass _ProgressGate:\n    pass\n",
                encoding="utf-8",
            )
            bad_services.write_text(
                "from ...checkin.service import CheckinService\n", encoding="utf-8"
            )
            bad_aria2.write_text(
                "from ..base import _LinkRefresher, _ProgressGate\n",
                encoding="utf-8",
            )
            self.assertEqual([], check_tree(plugin, v3))


if __name__ == "__main__":
    unittest.main()
