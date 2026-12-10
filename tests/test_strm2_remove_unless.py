"""dev.32 STRM2 remove_unless：占比阈值 / 稳定点 / 确认模式。"""

import tempfile
import unittest
from pathlib import Path

from _strm2_loader import load_strm2_modules

_, _, _, _, _, remove_mod = load_strm2_modules()
RemoveUnlessService = remove_mod.RemoveUnlessService
is_stable = remove_mod.is_stable
remove_unless_paths = remove_mod.remove_unless_paths


class _Store:
    def __init__(self):
        self.data = {}

    def load(self, key, default=None):
        return self.data.get(key, default)

    def save(self, key, value):
        self.data[key] = value


class _Queue:
    def __init__(self):
        self.batches = []

    def append_batch(self, paths, **kwargs):
        self.batches.append({"paths": list(paths), **kwargs})
        return f"req-{len(self.batches)}"


class TestStrm2RemoveUnless(unittest.TestCase):
    def test_threshold_small_delete_deferred_when_over(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a.strm").write_text("a", encoding="utf-8")
            (root / "b.strm").write_text("b", encoding="utf-8")
            store = _Store()
            result = remove_unless_paths(
                root, [str(root / "a.strm")],
                history_store=store, history_key="full",
                max_threshold=20, stable_threshold=3,
            )
            # |2-1|/2 = 50% > 20% → 不删，记 1 个数据点
            self.assertEqual(result["deleted"], [])
            self.assertTrue(result["deferred"])
            self.assertEqual(store.load("full"), [1])

    def test_stable_points_release_deletion(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ("a", "b", "c"):
                (root / f"{name}.strm").write_text(name, encoding="utf-8")
            store = _Store()
            store.save("full", [1, 1])
            result = remove_unless_paths(
                root, [str(root / "a.strm"), str(root / "b.strm")],
                history_store=store, history_key="full",
                max_threshold=20, stable_threshold=3,
            )
            # 3 点 [1,1,1] CV=0 ≤ 3% → 删掉 c.strm
            self.assertEqual([Path(p).name for p in result["deleted"]], ["c.strm"])
            self.assertEqual(store.load("full"), [])
            self.assertFalse((root / "c.strm").exists())

    def test_unstable_points_defer(self):
        self.assertFalse(is_stable([1, 2], 0.05))
        self.assertFalse(is_stable([1, 2, 9], 0.05))
        self.assertTrue(is_stable([2, 2, 2], 0.05))

    def test_confirm_mode_plugin_ui_queues(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a.strm").write_text("a", encoding="utf-8")
            (root / "b.strm").write_text("b", encoding="utf-8")
            queue = _Queue()
            store = _Store()
            store.save("strm2:full", [1, 1])
            service = RemoveUnlessService(
                str(root), history_store=store, cleanup_queue=queue,
                remove_strm=True, confirm_mode="plugin_ui",
                max_threshold=20, stable_threshold=3,
            )
            result = service.run(expected_paths=[str(root / "a.strm")], scope="full")
            self.assertEqual(len(queue.batches), 1)
            self.assertEqual(result["request_id"], "req-1")
            self.assertTrue((root / "b.strm").exists())  # dry_run：未真删

    def test_telegram_falls_back_to_plugin_ui_without_notifier(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ("a", "b", "c"):
                (root / f"{name}.strm").write_text(name, encoding="utf-8")
            queue = _Queue()
            store = _Store()
            store.save("strm2:full", [1, 1])
            service = RemoveUnlessService(
                str(root), history_store=store, cleanup_queue=queue,
                notify_fn=None, confirm_mode="telegram",
                remove_strm=True, max_threshold=20, stable_threshold=3,
            )
            result = service.run(
                expected_paths=[str(root / "a.strm"), str(root / "b.strm")], scope="full"
            )
            self.assertIn("request_id", result)
            self.assertEqual(len(queue.batches), 1)


if __name__ == "__main__":
    unittest.main()
