# -*- coding: utf-8 -*-
"""CSX 3.8.0 任务 4/5：漏斗删除后旧流水线冒烟测试。

任务 5 先确认：漏斗各阶段开关默认全关时旧流水线是默认路径，漏斗
只是叠加的门禁/拦截；唯一缺口是订阅结算门禁
（movie.py / television.py 的 _subscribe_has_active_funnel_rows）
fail-closed——漏斗组件缺失时返回 True，订阅永远不结算。
任务 4 已删漏斗并一并补了该缺口：结算守卫与漏斗方法整段删除，
四处结算点（movie.py 两处、television.py 两处）改为直接结算。

本文件验证删除后的状态：

- 全仓无 funnel 残留：plugins.v3 下全部 .py（除两条 alembic 历史
  迁移：建表的 20261121_06 与删表的 20261203_01）都不含 funnel。
- 直出 STRM：_generate_or_queue_strm_batch 不再认 funnel_route，
  带该标记的项也当场生成 STRM（旧直出路）。
- 离线监控计数：全部待终态项都计入，不再跳过任何项。
- 结算无门禁：movie.py / television.py 里 check_and_finish_subscribe
  不再被任何漏斗守卫包裹。

加载方式：全部用 AST 从真实源码抽取函数执行，不加载任何插件模块——
test_subscribe_phase_d 的加载器会改全局模块状态（先加载它会让
test_driver_p115_phase_a 等 5 项失败，顺序污染），本文件绝不 import 它。
"""
import ast
import logging
import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict, List, Optional, Tuple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
V3_ROOT = os.path.join(REPO_ROOT, "plugins.v3", "cloudsubscribex")
_LOGGER = logging.getLogger("test_csx_old_pipeline_smoke_3_8_0")

# alembic 历史迁移：建表那条是已执行过的历史，删表那条是本次的新迁移；
# 两者含 funnel_queue 是历史说明，不算残留。
_ALLOWED_FUNNEL_FILES = {
    os.path.join(
        "core", "database", "alembic", "versions",
        "20261121_06_add_funnel_queue.py",
    ),
    os.path.join(
        "core", "database", "alembic", "versions",
        "20261203_01_drop_funnel_queue.py",
    ),
}


def _read_v3(relative_path):
    with open(os.path.join(V3_ROOT, relative_path), encoding="utf-8") as handle:
        return handle.read()


def _extract_function(path, name):
    """从真实源码抽取一个函数定义并执行，返回可调用对象。"""
    with open(os.path.join(REPO_ROOT, path), encoding="utf-8") as handle:
        tree = ast.parse(handle.read())
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name:
            code = ast.Module(body=[node], type_ignores=[])
            namespace = {
                "logger": _LOGGER,
                # 抽取的函数签名里有 typing 注解与模块级名字，exec 时须有这些名字。
                "Any": Any, "Dict": Dict, "List": List, "Optional": Optional,
                "Tuple": Tuple, "Path": Path, "MediaInfo": object,
            }
            exec(compile(code, path, "exec"), namespace)  # noqa: S102 - 测试抽取真实源码
            return namespace[name]
    raise AssertionError(f"{path} 中找不到函数 {name}")


_generate_or_queue_strm_batch = _extract_function(
    "plugins.v3/cloudsubscribex/subscribe/engine/offline_mixin.py",
    "_generate_or_queue_strm_batch",
)
_count_offline_monitor_pending = _extract_function(
    "plugins.v3/cloudsubscribex/subscribe/engine/postprocess.py",
    "_count_offline_monitor_pending",
)


class FunnelDeletionTests(unittest.TestCase):
    """删完 grep：v3 生产代码无 funnel 残留引用。"""

    def test_no_funnel_references_in_v3_python(self):
        offenders = []
        for root, _dirs, files in os.walk(V3_ROOT):
            for name in files:
                if not name.endswith(".py"):
                    continue
                full = os.path.join(root, name)
                rel = os.path.relpath(full, V3_ROOT)
                if rel in _ALLOWED_FUNNEL_FILES:
                    continue
                with open(full, encoding="utf-8") as handle:
                    for lineno, line in enumerate(handle, 1):
                        if "funnel" in line.lower():
                            offenders.append(f"{rel}:{lineno}:{line.strip()}")
        self.assertEqual(offenders, [])

    def test_funnel_module_file_deleted(self):
        self.assertFalse(os.path.exists(
            os.path.join(V3_ROOT, "subscribe", "engine", "funnel.py")
        ))

    def test_funnel_config_keys_deleted(self):
        config = _read_v3(os.path.join("core", "config.py"))
        for key in (
            "funnel_enabled", "funnel_phase1_enabled",
            "funnel_phase2_enabled", "funnel_phase3_enabled",
            "funnel_target_dir", "funnel_trigger",
            "funnel_inflight_lease_seconds", "funnel_max_attempts",
            "funnel_dedup_strict", "funnel_scan_dry_run",
            "funnel_recent_done_window_hours",
        ):
            self.assertNotIn(f'"{key}"', config)


class DirectStrmTests(unittest.TestCase):
    """旧直出路：不再认 funnel_route，一律当场生成 STRM。"""

    def _make_handler(self):
        calls = {"generate": [], "queued": []}
        handler = SimpleNamespace(
            _organize_after_transfer=True,
            _cloud_query=SimpleNamespace(
                get_cached_file=lambda cloud_dir, file_name: SimpleNamespace(
                    name=file_name
                ),
            ),
            _generate_strm=lambda *args, **kwargs: (
                calls["generate"].append(args) or Path("/media/test.strm")
            ),
            _scrape_metadata_batch=lambda *args, **kwargs: None,
            _queue_file_finalize_batch=lambda items, *args, **kwargs: (
                calls["queued"].extend(items) or {}
            ),
        )
        return handler, calls

    def test_old_pipeline_generates_strm_directly(self):
        """无 funnel_route 且 staging==cloud：当场生成 STRM。"""
        handler, calls = self._make_handler()
        results = _generate_or_queue_strm_batch(
            handler,
            [{
                "result_key": "k1", "staging_dir": "/Alist/影视/moviepilot/转存/",
                "cloud_dir": "/Alist/影视/moviepilot/转存/",
                "file_name": "Test.S01E01.mkv",
            }],
            mediainfo=SimpleNamespace(),
        )
        self.assertEqual(results["k1"], (Path("/media/test.strm"), ""))
        self.assertEqual(len(calls["generate"]), 1)
        self.assertEqual(calls["queued"], [])

    def test_funnel_route_flag_is_now_ignored(self):
        """删漏斗后：带 funnel_route=True 的旧项也不再入队，同样直出。"""
        handler, calls = self._make_handler()
        results = _generate_or_queue_strm_batch(
            handler,
            [{
                "result_key": "k2", "staging_dir": "/Alist/影视/moviepilot/转存/",
                "cloud_dir": "/Alist/影视/moviepilot/转存/",
                "file_name": "Test.S01E01.mkv", "funnel_route": True,
            }],
            mediainfo=SimpleNamespace(),
        )
        self.assertEqual(results["k2"], (Path("/media/test.strm"), ""))
        self.assertEqual(len(calls["generate"]), 1)
        self.assertEqual(calls["queued"], [])


class SettlementGateRemovedTests(unittest.TestCase):
    """订阅结算不再被漏斗守卫包裹（任务 5 的缺口已补）。

    fail-closed 的 _subscribe_has_active_funnel_rows 已删，四处结算点
    （movie.py 快路径与转存成功、television.py 快路径与末尾）直接调
    check_and_finish_subscribe。
    """

    def test_settlement_guard_method_deleted(self):
        for rel in (
            os.path.join("subscribe", "engine", "movie.py"),
            os.path.join("subscribe", "engine", "television.py"),
        ):
            self.assertNotIn("_subscribe_has_active_funnel_rows", _read_v3(rel))

    def test_movie_settles_unconditionally(self):
        source = _read_v3(os.path.join("subscribe", "engine", "movie.py"))
        self.assertEqual(source.count("check_and_finish_subscribe"), 2)

    def test_tv_settles_unconditionally(self):
        source = _read_v3(os.path.join("subscribe", "engine", "television.py"))
        source += _read_v3(os.path.join("subscribe", "engine", "television_flow.py"))
        self.assertGreaterEqual(source.count("check_and_finish_subscribe"), 2)
        self.assertNotIn("funnel_pending_upgrade_episodes", source)
        self.assertNotIn("recent_done_episodes", source)


class PostprocessOfflineCountTests(unittest.TestCase):
    """离线监控计数：漏斗已删，全部待终态项都计入。"""

    def test_all_pending_items_counted(self):
        pending = {
            "a": {"funnel_route": True, "file_name": "A.mkv"},
            "b": {"file_name": "B.mkv"},
        }
        self.assertEqual(
            _count_offline_monitor_pending(SimpleNamespace(), pending), 2
        )
        self.assertEqual(
            _count_offline_monitor_pending(
                SimpleNamespace(), [{"file_name": "C.mkv"}]
            ),
            1,
        )


class RetryNoFunnelTests(unittest.TestCase):
    """历史重试不再有漏斗分支。"""

    def test_retry_has_no_funnel_methods(self):
        retry = _read_v3(os.path.join("subscribe", "engine", "retry.py"))
        self.assertNotIn("_retry_funnel_row", retry)
        self.assertNotIn("_has_funnel_row", retry)


if __name__ == "__main__":
    unittest.main()
