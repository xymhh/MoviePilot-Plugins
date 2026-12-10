"""STRM 清理队列：待确认/执行/取消的最小回归。"""
import unittest
from pathlib import Path
import tempfile

import importlib.util

_MODULE_PATH = Path(__file__).resolve().parents[1] / "plugins.v3/cloudsubscribex/strm/cleanup_queue.py"
_SPEC = importlib.util.spec_from_file_location("csx_strm_cleanup_queue", _MODULE_PATH)
_MODULE = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_MODULE)
StrmCleanupQueue = _MODULE.StrmCleanupQueue


class _Store:
    def __init__(self):
        self.data = {}
    def load(self, key, default=None):
        return self.data.get(key, default)
    def save(self, key, value):
        self.data[key] = value


class StrmCleanupQueueTests(unittest.TestCase):
    def test_append_execute_cancel(self):
        store = _Store()
        queue = StrmCleanupQueue(store=store)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "stale.strm"
            path.write_text("old", encoding="utf-8")
            rid = queue.append_batch([str(path)], note="unit")
            self.assertEqual(len(queue.list_batches()), 1)
            result = queue.execute_batch(rid)
            self.assertTrue(result["ok"])
            self.assertEqual(result["deleted"], [str(path)])
            self.assertFalse(path.exists())
            self.assertEqual(queue.list_batches(), [])

            rid2 = queue.append_batch(["/tmp/none.strm"])
            self.assertTrue(queue.cancel_batch(rid2))
            self.assertEqual(queue.list_batches(), [])


if __name__ == "__main__":
    unittest.main()
