"""失败记录页的服务端状态筛选（原 1.10.5 总览筛选）。

v1.23.0（§11 前端收敛第 1 项）：总览模式已删——插件主页直接进失败
记录页，mode prop、StatsGrid、MediaHub、overviewGroups/overviewFilter
与 handleStatSelect 一并删除；首屏仍默认只看失败（服务端 status 查询），
筛选 chip（× 清除）经 query-change 回写 historyStatus。用户 2026-11-18
定夺：MediaHub.vue / MediaDrawer.vue / StatsGrid.vue 三个孤儿文件随
v1.23.0 一并删除（抽屉的重试/删除本就是 HistoryTable 的行操作）。

3.1.5：失败记录页（PluginWorkbench.vue / HistoryTable.vue）已删，
本文件的页面断言随之删除；只留孤儿文件删除的断言。
3.4.0：StatsGrid.vue 从上游（odomu 1.7.x）原样移植回来，由
PluginWorkbench 任务页挂载，不再是孤儿文件，故从删除断言里去掉。
"""

import os
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read(rel_path: str) -> str:
    with open(os.path.join(REPO_ROOT, rel_path), encoding="utf-8") as f:
        return f.read()


class TestDeletedOrphanFiles(unittest.TestCase):
    def test_orphan_files_are_deleted(self):
        # 用户 2026-11-18 定夺：MediaHub / MediaDrawer / StatsGrid
        # 随 v1.23.0 一并删除（不再挂载，抽屉的重试/删除本就是
        # HistoryTable 的行操作）。3.4.0 起 StatsGrid.vue 从上游
        # 移植回来由 PluginWorkbench 挂载，不再是孤儿，故不在此列。
        for rel_path in (
            "frontend/cloudsubscribex/src/components/dashboard/MediaHub.vue",
            "frontend/cloudsubscribex/src/components/dashboard/MediaDrawer.vue",
        ):
            self.assertFalse(
                os.path.exists(os.path.join(REPO_ROOT, rel_path)),
                f"孤儿文件 {rel_path} 应已删除",
            )


if __name__ == "__main__":
    unittest.main()
