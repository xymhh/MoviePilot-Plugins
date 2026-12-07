"""1.9.76 真机冲突修复：fallback 下负缓存不拦截 / 不自我续期 / 运行期同步 / 代理 request 层注入。

对应 2026-11-12 线上事故：用户把「秒传未命中处理」切到「回落普通上传」并配了代理，
任务仍被「6 分钟前已确认未命中（115），24 小时内不再下载」拦住并走 aborted。
"""
import ast
import os
import re
import unittest

current_dir = os.path.dirname(os.path.abspath(__file__))
project_root = os.path.dirname(current_dir)

TRANSFER = "plugins.v3/cloudsubscribex/transfer/service.py"
INIT = "plugins.v3/cloudsubscribex/__init__.py"
CLIENT = "plugins.v3/cloudsubscribex/drive/p115/client.py"


def read(rel):
    with open(os.path.join(project_root, rel), encoding="utf-8") as handle:
        return handle.read()


class TestRapidMissAborted(unittest.TestCase):
    """从 AST 单独抽出异常类执行，避免加载整条 transfer 依赖链。"""

    @classmethod
    def setUpClass(cls):
        tree = ast.parse(read(TRANSFER))
        node = next(
            n for n in tree.body
            if isinstance(n, ast.ClassDef) and n.name == "RapidMissAborted"
        )
        namespace = {}
        exec(compile(ast.Module(body=[node], type_ignores=[]), "<ast>", "exec"), namespace)
        cls.exception_cls = namespace["RapidMissAborted"]

class TestNegativeCacheWiring(unittest.TestCase):
    def setUp(self):
        self.transfer = read(TRANSFER)
        self.init = read(INIT)
        self.client = read(CLIENT)

    def test_proxy_no_longer_fake_wraps_request_layer(self):
        """1.9.78 真机核实 request 层包装无效，已移除；注入改到 OSS 数据面。"""
        self.assertNotIn("types.MethodType", self.client)
        self.assertNotIn("115 上传代理已生效（request 层注入", self.client)

