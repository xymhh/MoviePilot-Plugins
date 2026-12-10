"""Gopeed kill switch 接 MP 通知（Copaw 复审非阻断项）。

on_kill_switch 只定义了回调口、没人传通知回调时，跳闸只记日志，
Howard 在 MP 里看不到下载停了。service_init 在构造 Gopeed 服务时
传入 _notify_gopeed_kill_switch（发 MP 通知）；服务侧回调本身的
触发行为已由 test_gopeed_strategy 的 kill switch 测试覆盖，
这里只验通知方法与接线。
"""

import ast
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from plugin_env import ensure_package, load_module, register_mock  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent

register_mock("app.log", logger=MagicMock())
ensure_package("cloudsubscribex")
ensure_package("cloudsubscribex.bootstrap")

service_init_module = load_module(
    "cloudsubscribex.bootstrap.service_init",
    "plugins.v3/cloudsubscribex/bootstrap/service_init.py",
)
ServiceInitMixin = service_init_module.ServiceInitMixin


class KillSwitchNotifyTests(unittest.TestCase):
    def _mixin(self, post_message=None, ntype="plugin"):
        mixin = ServiceInitMixin.__new__(ServiceInitMixin)
        mixin.post_message = post_message
        mixin._notification_type = ntype
        return mixin

    def test_notify_sends_mp_message(self):
        calls = []
        mixin = self._mixin(post_message=lambda **kwargs: calls.append(kwargs))
        mixin._notify_gopeed_kill_switch(
            "Gopeed 连续不可用已跳闸：3 次 transient 失败"
        )
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0]["mtype"], "plugin")
        self.assertIn("Gopeed 下载跳闸", calls[0]["title"])
        self.assertIn("3 次 transient 失败", calls[0]["text"])

    def test_notify_failure_does_not_raise(self):
        def _boom(**kwargs):
            raise RuntimeError("通知挂了")

        mixin = self._mixin(post_message=_boom)
        mixin._notify_gopeed_kill_switch("Gopeed 连续不可用已跳闸")

    def test_service_init_passes_on_kill_switch(self):
        """接线锁定：构造 GopeedDownloadService 时必须传 on_kill_switch。"""
        tree = ast.parse(
            (REPO_ROOT / "plugins.v3" / "cloudsubscribex" / "bootstrap"
             / "service_init.py").read_text(encoding="utf-8")
        )
        calls = [
            node for node in ast.walk(tree)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "GopeedDownloadService"
        ]
        self.assertEqual(len(calls), 1)
        keywords = {
            kw.arg for kw in calls[0].keywords if kw.arg is not None
        }
        self.assertIn("on_kill_switch", keywords)


if __name__ == "__main__":
    unittest.main()
