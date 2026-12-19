"""Issue #32 STRM health alert regressions."""

import ast
import unittest

RUNTIME = "plugins.v3/cloudsubscribex/core/services/runtime.py"


class StrmHealthAlertIssue32Test(unittest.TestCase):
    def test_default_playback_url_is_not_an_alert(self):
        source = open(RUNTIME, encoding="utf-8").read()
        self.assertNotIn('"播放地址未填写，当前使用默认地址 "', source)

    def test_listening_port_suppresses_false_warning(self):
        tree = ast.parse(open(RUNTIME, encoding="utf-8").read())
        condition = next(
            node for node in ast.walk(tree)
            if isinstance(node, ast.If)
            and isinstance(node.test, ast.BoolOp)
            and any(isinstance(item, ast.Subscript) and isinstance(item.slice, ast.Constant)
                    and item.slice.value == "listening" for item in ast.walk(node.test))
            and any(isinstance(item, ast.Constant) and item.value == "warning"
                    for item in ast.walk(node))
        )
        self.assertIsInstance(condition.test, ast.BoolOp)
        self.assertIsInstance(condition.test.op, ast.And)
        self.assertIn("listening", ast.unparse(condition.test))

    def test_warning_condition_keeps_failure_case(self):
        source = open(RUNTIME, encoding="utf-8").read()
        self.assertIn('proxy["enabled"] and not proxy["running"] and not proxy["listening"]', source)
        self.assertIn("Emby 反代已开启但未运行", source)
        self.assertIn('connect_ex(("127.0.0.1", port)) == 0', source)


if __name__ == "__main__":
    unittest.main()
