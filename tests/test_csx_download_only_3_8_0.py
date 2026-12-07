"""3.8.0 下载只到本地 + 分享直存（任务 6）。

CSX 主链路不再自己上传到 115 媒体库：

- 跨盘来源（夸克等）恒为仅下载到本地：不传 download_only 也一样，
  ``driver.upload_file`` 永不调用，成功 method 恒为 ``"download_only"``，
  本地文件归 MP 整理所有（任务结束不删），整理钩子不触发；
- ``download_only`` 参数与任务字典字段保留作签名兼容（调用方与旧测
  仍传它），但不再选择上传路径；115 来源传 True 仍报错；
- 每日上传额度预检与累加已随上传分支删除：``TransferService`` 构造
  不再接受 ``quota`` 参数（额度对象本身保留，p115 驱动上传仍用它）；
- ``transfer_ops._organize_uploaded_file`` / ``_staging_root`` 已删，
  跨盘本地文件直接交 MP 整理；``_organize_after_save``（115 内直存
  整理台）与 ``organize_after_upload`` 开关保留。

加载方式：与 test_backpressure_3_2_0 同款隔离包名（``csx380dl``），
不碰全局 ``cloudsubscribex.*``，避免顺序污染；驱动与下载器全是替身，
不碰真机、不碰 115。
"""

from __future__ import annotations

import ast
import importlib.util
import os
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

REPO_ROOT = Path(__file__).resolve().parent.parent
PLUGIN_DIR = REPO_ROOT / "plugins.v3" / "cloudsubscribex"

_PKG = "csx380dl"


def _ensure_pkg(name: str, path: Path | None = None) -> types.ModuleType:
    module = sys.modules.get(name)
    if module is None:
        module = types.ModuleType(name)
        module.__path__ = [str(path)] if path else []
        sys.modules[name] = module
    parent_name, _, child = name.rpartition(".")
    if parent_name and child:
        parent = sys.modules.get(parent_name)
        if parent is not None:
            setattr(parent, child, module)
    return module


def _load(name: str, relpath: str) -> types.ModuleType:
    path = REPO_ROOT / relpath
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    module.__package__ = name.rsplit(".", 1)[0]
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _stub_module(name: str, **attrs: object) -> types.ModuleType:
    module = types.ModuleType(name)
    for key, value in attrs.items():
        setattr(module, key, value)
    sys.modules[name] = module
    parent_name, _, child = name.rpartition(".")
    if parent_name and child:
        parent = sys.modules.get(parent_name)
        if parent is not None:
            setattr(parent, child, module)
    return module


_ensure_pkg(_PKG, PLUGIN_DIR)
_ensure_pkg(f"{_PKG}.transfer_engine", PLUGIN_DIR / "transfer_engine")
_ensure_pkg(f"{_PKG}.downloader", PLUGIN_DIR / "downloader")


class _FakeSpeedSampler:
    def update(self, done: int) -> float:
        return 0.0


def _fake_normalize_file_info(file_info):
    if isinstance(file_info, dict):
        return {
            "id": str(file_info.get("id") or ""),
            "name": str(file_info.get("name") or ""),
            "size": int(file_info.get("size") or 0),
            "sha1": str(file_info.get("sha1") or ""),
            "md5": str(file_info.get("md5") or ""),
        }
    return {}


_stub_module(
    f"{_PKG}.downloader.base",
    normalize_file_info=_fake_normalize_file_info,
)
_stub_module(
    f"{_PKG}.downloader.download",
    _SpeedSampler=_FakeSpeedSampler,
)

backpressure_module = _load(
    f"{_PKG}.transfer.backpressure",
    "plugins.v3/cloudsubscribex/transfer_engine/backpressure.py",
)
hooks_module = _load(
    f"{_PKG}.transfer.hooks",
    "plugins.v3/cloudsubscribex/transfer_engine/hooks.py",
)
service_module = _load(
    f"{_PKG}.transfer.service",
    "plugins.v3/cloudsubscribex/transfer_engine/service.py",
)

TransferService = service_module.TransferService
DebouncedOrganizeTrigger = hooks_module.DebouncedOrganizeTrigger

PAYLOAD = b"0123456789"
TRANSFER_DIR = "/转存"


class _FakeProvider:
    """115 目标盘替身：find_file 按预置文件回，move_files 记调用。"""

    def __init__(self, existing=None):
        self.existing = dict(existing or {})
        self.move_calls = []

    def find_file(self, target_path, name):
        return self.existing.get(str(name or ""))

    def move_files(self, moves):
        self.move_calls.extend(moves)
        return {}


class _FakeDriver:
    """115 驱动替身：upload_file 必须永不调用（3.8.0 的核心断言）。"""

    def __init__(self, provider):
        self.provider = provider
        self.upload_calls = []

    def upload_file(self, local_path, target, sha1=None):
        self.upload_calls.append((local_path, target))
        return {"success": True, "reused": False, "bytes_uploaded": 0}


class _FakeDownloader:
    """夸克下载器替身：写出定长文件；fail 时抛错。"""

    def __init__(self, payload=PAYLOAD, fail=False):
        self.payload = payload
        self.fail = fail
        self.download_calls = []

    def download(self, info, download_dir, progress_cb=None):
        self.download_calls.append(dict(info))
        if self.fail:
            raise RuntimeError("夸克直链失效")
        path = Path(download_dir) / str(info.get("name") or "file.mkv")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(self.payload)
        return str(path)


def _wait_task(service, task_id, timeout=10.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        task = service.get(task_id)
        if task is not None and task["status"] not in TransferService.ACTIVE:
            return task
        time.sleep(0.05)
    return service.get(task_id)


class DownloadOnlyByDefaultTests(unittest.TestCase):
    """跨盘来源恒为仅下载到本地（上传分支已删）。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.download_dir = os.path.join(self._tmp.name, "downloads")
        self.provider = _FakeProvider()
        self.driver = _FakeDriver(self.provider)
        self.downloader = _FakeDownloader()
        self.hook_calls = []
        trigger = DebouncedOrganizeTrigger(debounce_seconds=0)
        trigger.bind_trigger(lambda paths: self.hook_calls.append(list(paths)))
        self.service = TransferService(
            driver=self.driver,
            downloaders={"quark": self.downloader},
            transfer_dir=TRANSFER_DIR,
            download_dir=self.download_dir,
            organize_trigger=trigger,
        )

    def _create_quark(self, name="剧集.mkv", **kwargs):
        task = self.service.create_from_cloud_file(
            "quark",
            {"id": "q1", "name": name, "size": len(PAYLOAD)},
            "115", TRANSFER_DIR, name,
            **kwargs,
        )
        return _wait_task(self.service, task["id"])

    def test_default_flag_still_downloads_only(self):
        """不传 download_only（默认 False）也只下载到本地，不上传。"""
        done = self._create_quark()
        self.assertEqual(done["status"], "success", done)
        self.assertEqual(done["method"], "download_only")
        self.assertEqual(done["uploaded_bytes"], 0)
        local_path = done["result_local_path"]
        self.assertTrue(local_path.startswith(self.download_dir))
        self.assertTrue(Path(local_path).is_file())
        self.assertEqual(Path(local_path).read_bytes(), PAYLOAD)
        self.assertEqual(self.driver.upload_calls, [])
        self.assertEqual(len(self.downloader.download_calls), 1)
        # 本地文件归 MP 整理所有：任务结束不删；本地路径不触发整理钩子。
        self.assertTrue(Path(self.download_dir, "剧集.mkv").is_file())
        self.assertEqual(self.hook_calls, [])

    def test_download_only_flag_kept_for_compat(self):
        """download_only=True 照常工作；任务字典仍记录该字段（签名兼容）。"""
        task = self.service.create_from_cloud_file(
            "quark",
            {"id": "q1", "name": "剧集.mkv", "size": len(PAYLOAD)},
            "115", TRANSFER_DIR, "剧集.mkv",
            download_only=True,
        )
        self.assertTrue(task["download_only"])
        done = _wait_task(self.service, task["id"])
        self.assertEqual(done["status"], "success", done)
        self.assertEqual(done["method"], "download_only")
        self.assertEqual(self.driver.upload_calls, [])
        task2 = self.service.create_from_cloud_file(
            "quark",
            {"id": "q2", "name": "另一集.mkv", "size": len(PAYLOAD)},
            "115", TRANSFER_DIR, "另一集.mkv",
        )
        self.assertFalse(task2["download_only"])
        _wait_task(self.service, task2["id"])

    def test_failed_download_cleans_local_file(self):
        """下载失败仍记 failed；本地无残留（finally 清理还在）。"""
        failing = _FakeDownloader(fail=True)
        service = TransferService(
            driver=self.driver,
            downloaders={"quark": failing},
            transfer_dir=TRANSFER_DIR,
            download_dir=self.download_dir,
        )
        task = service.create_from_cloud_file(
            "quark",
            {"id": "q1", "name": "剧集.mkv", "size": len(PAYLOAD)},
            "115", TRANSFER_DIR, "剧集.mkv",
        )
        done = _wait_task(service, task["id"])
        self.assertEqual(done["status"], "failed", done)
        self.assertIn("夸克直链失效", done["error"])
        self.assertFalse(Path(self.download_dir, "剧集.mkv").exists())
        self.assertEqual(self.driver.upload_calls, [])

    def test_quota_parameter_removed(self):
        """每日上传额度预检已删：构造不再接受 quota 参数。"""
        with self.assertRaises(TypeError):
            TransferService(
                driver=self.driver,
                downloaders={"quark": self.downloader},
                quota=SimpleNamespace(),
            )

    def test_115_source_reuse_unchanged(self):
        """115 来源：目标已存在同名同大小文件 → reuse，不下载不上传。"""
        provider = _FakeProvider({"剧集.mkv": {
            "id": "n1", "name": "剧集.mkv", "size": len(PAYLOAD),
        }})
        driver = _FakeDriver(provider)
        service = TransferService(
            driver=driver,
            downloaders={"quark": self.downloader},
            transfer_dir=TRANSFER_DIR,
            download_dir=self.download_dir,
        )
        task = service.create_from_cloud_file(
            "115",
            {"id": "f1", "name": "剧集.mkv", "size": len(PAYLOAD)},
            "115", TRANSFER_DIR, "剧集.mkv",
        )
        done = _wait_task(service, task["id"])
        self.assertEqual(done["status"], "success", done)
        self.assertEqual(done["method"], "reuse")
        self.assertEqual(self.downloader.download_calls, [])
        self.assertEqual(driver.upload_calls, [])

    def test_115_source_download_only_still_rejected(self):
        """115 来源 + download_only=True 仍报错（文件已在 115 内）。"""
        task = self.service.create_from_cloud_file(
            "115",
            {"id": "f1", "name": "剧集.mkv", "size": len(PAYLOAD)},
            "115", TRANSFER_DIR, "剧集.mkv",
            download_only=True,
        )
        done = _wait_task(self.service, task["id"])
        self.assertEqual(done["status"], "failed", done)
        self.assertIn("不支持仅下载", done["error"])


class DeletedUploadBranchTests(unittest.TestCase):
    """AST 钉死删除：上传方法与额度消费不在源码里；直存整理台保留。"""

    def _source(self, relpath):
        return (REPO_ROOT / relpath).read_text()

    def test_transfer_service_has_no_upload_branch(self):
        source = self._source(
            "plugins.v3/cloudsubscribex/transfer_engine/service.py"
        )
        tree = ast.parse(source)
        method_names = {
            node.name
            for node in ast.walk(tree)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        }
        self.assertNotIn("_quota", source)
        self.assertNotIn("can_start", source)
        self.assertNotIn("driver.upload_file", source)
        self.assertIn("_run_downloader_source", method_names)
        self.assertIn("_run_115_source", method_names)

    def test_transfer_ops_upload_helper_deleted(self):
        source = self._source(
            "plugins.v3/cloudsubscribex/subscribe/engine/transfer_ops.py"
        )
        tree = ast.parse(source)
        method_names = {
            node.name
            for node in ast.walk(tree)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        }
        self.assertNotIn("_organize_uploaded_file", method_names)
        self.assertNotIn("_staging_root", method_names)
        # 直存整理台保留：115 分享直存仍可走 CSX 整理入库。
        self.assertIn("_organize_after_save", method_names)
        self.assertIn("_resolve_organize_target", method_names)
        self.assertIn("_organize_after_upload_enabled", method_names)

    def test_organize_after_upload_key_kept(self):
        """organize_after_upload 键保留（仍控制直存整理台），默认关。"""
        source = self._source(
            "plugins.v3/cloudsubscribex/core/config.py"
        )
        self.assertIn('"organize_after_upload": False', source)


if __name__ == "__main__":
    unittest.main()
