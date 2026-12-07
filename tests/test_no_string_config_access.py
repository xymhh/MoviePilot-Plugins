"""架构门禁（P4）：已迁移的模块不得用字符串键访问插件配置。

配置收敛后，插件配置只走 PluginSettings（bootstrap/settings.py）：
_apply_plugin_config 解析一次，向下传对象。_apply_* 方法与已迁移的
模块必须读 settings.<field>，不得再写 config.get("...") / cfg.get("...")。

覆盖范围（只锁已迁完的部分）：
- bootstrap/config_apply.py 里的 5 个 _apply_* 方法（方法级 AST 扫描；
  P3 第二步后 _apply_* 全迁出，__init__.py 里已无）；
- bootstrap/config_apply.py、bootstrap/settings.py、
  core/api/page.py（整文件扫描，_apply_plugin_config 本体除外）。
不覆盖（原因见各处注释，改它们要另立项）：
- __init__.py 的 _apply_plugin_config 本体：它拥有原始 dict
  （normalize / changed_keys diff / 持久化 / 解析一次）；
- search/registry.py：config 字典要传给各渠道定义做工厂入参，
  两处读只是未应用时的兜底；
- core/subscribe/service.py：动态键 auto_subscribe_{provider}_enabled
  没法收成静态字段；
- drive/*/definition.py、driver/、search/*/definition.py：
  读的是各驱动/渠道自己的配置字典，不是插件配置；
- core/config_normalize.py、core/api/config.py、
  core/p115diskx_migration.py：本身就是在摆弄原始配置字典；
- search/subs_filter.py、core/definitions.py：动态键/逐搜过滤参数；
- subscribe/engine/：Copaw P3 的地盘。
"""

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugins.v3" / "cloudsubscribex"

APPLY_METHODS_INIT = set()  # P3 第二步后 __init__.py 里已无 _apply_* 方法，全在 config_apply.py。

APPLY_METHODS_CONFIG_APPLY = {
    "_apply_search_config",
    "_apply_tg_monitor_config",
    "_apply_notification_config",
    "_apply_base_config",
    "_apply_sync_config",
}

WHOLE_FILES = (
    PLUGIN / "bootstrap" / "config_apply.py",
    PLUGIN / "bootstrap" / "settings.py",
    PLUGIN / "core" / "api" / "page.py",
)


def _string_key_get_calls(tree: ast.AST) -> list[str]:
    """找出对 config/cfg 用字符串字面量键的 .get 调用。

    _apply_plugin_config 本体除外：它拥有原始 dict（normalize /
    changed_keys diff / 持久化 / 解析一次），见模块 docstring。
    """
    # 先标出 _apply_plugin_config 的行范围，落在里面的调用不算。
    excluded = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == "_apply_plugin_config":
            excluded.update(range(node.lineno, node.end_lineno + 1))
    found = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        if getattr(node, "lineno", 0) in excluded:
            continue
        func = node.func
        if not isinstance(func, ast.Attribute) or func.attr != "get":
            continue
        if not isinstance(func.value, ast.Name) or func.value.id not in ("config", "cfg"):
            continue
        if node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
            found.append(f"config.get({node.args[0].value!r})@{node.lineno}")
    return found


def _function_node(tree: ast.AST, name: str) -> ast.FunctionDef | None:
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name:
            return node
    return None


def test_apply_methods_use_settings_not_string_keys():
    init_tree = ast.parse((PLUGIN / "__init__.py").read_text(encoding="utf-8"))
    offenders = []
    for name in sorted(APPLY_METHODS_INIT):
        func = _function_node(init_tree, name)
        assert func is not None, f"找不到 {name}，改名请同步更新本测试"
        for hit in _string_key_get_calls(func):
            offenders.append(f"__init__.py::{name}::{hit}")
    # _apply_search_config / _apply_tg_monitor_config 在 config_apply.py 里
    apply_tree = ast.parse((PLUGIN / "bootstrap" / "config_apply.py").read_text(encoding="utf-8"))
    for name in sorted(APPLY_METHODS_CONFIG_APPLY):
        func = _function_node(apply_tree, name)
        assert func is not None, f"找不到 {name}，改名请同步更新本测试"
        for hit in _string_key_get_calls(func):
            offenders.append(f"bootstrap/config_apply.py::{name}::{hit}")
    assert offenders == [], f"_apply_* 里字符串键读配置回归（改读 settings.<field>）：{offenders}"


def test_migrated_files_have_no_string_key_config_access():
    offenders = []
    for path in WHOLE_FILES:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for hit in _string_key_get_calls(tree):
            offenders.append(f"{path.relative_to(ROOT)}::{hit}")
    assert offenders == [], f"已迁移文件里字符串键读配置回归：{offenders}"


if __name__ == "__main__":
    import unittest

    unittest.main()
