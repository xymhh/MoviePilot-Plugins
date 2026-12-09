"""dev.21 任务 3：接 MP 整理完成事件，整理完立刻生成 STRM。

覆盖：
- ``core/hook/events.py``：``on_transfer_complete`` 先走 STRM 生成再走
  PT 洗版；STRM 步骤异常自吞，绝不打断洗版；只处理 115 存储
  （u115 / 115网盘Plus）的视频文件；蓝光原盘跳过（MP
  ``StorageChain.is_bluray_folder`` 判定）；非视频（字幕/音频事件
  天然落在这里）跳过；目录对之外跳过（复用 ``StrmService`` 的
  全量+增量目录对并集）。
- ``__init__.py``：TransferComplete / AudioTransferComplete /
  SubtitleTransferComplete 三个事件都注册到同一 handler。
- ``strm/service.py``：``is_video_name`` 与全量/增量扫描共用
  ``video_extensions`` 表；``generate_strm`` 写盘后立刻通知 Emby
  （dev.18 复用，本文件只断言接线不断言 dev.18 本身）。

旧代码上必须失败：本文件断言的是“事件进来 → 真实 .strm 落盘”；
旧 ``on_transfer_complete`` 只有 PT 洗版一路（且默认关），
``_generate_strm_on_transfer_complete`` 不存在，生成类用例全红。
"""

from __future__ import annotations

import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__))))

import plugin_env  # noqa: E402
from plugin_env import (  # noqa: E402
    OwnerDelegator,
    install_app_mocks,
    load_module,
    register_mock,
    register_package,
    set_media_type,
)

# --- PluginEventHandler：复用 test_resource_download_own_torrent_1_9_95 的加载块 ---


class _TorfError(Exception):
    pass


install_app_mocks(
    "app.core.event",
    "app.db.subscribe_oper",
    "app.schemas.event",
    "cloudsubscribex",
    "cloudsubscribex.core",
    "cloudsubscribex.core.hook",
    "cloudsubscribex.core.media",
    "cloudsubscribex.search",
    "cloudsubscribex.search_core.types",
)
set_media_type(movie="电影", tv="电视剧")
core_pkg = sys.modules["cloudsubscribex.core"]
core_pkg.OwnerDelegator = OwnerDelegator
register_mock("torf", Torrent=MagicMock(), TorfError=_TorfError)

events = load_module(
    "cloudsubscribex.core.hook.events",
    "plugins.v3/cloudsubscribex/core/hook/events.py",
)

# --- StrmService：复用 test_strm_dev18 的加载块（去掉插件本体/默认值部分） ---
install_app_mocks(
    "app.core", "app.core.cache", "app.core.context", "app.core.metainfo",
    "app.modules", "app.modules.filemanager",
    "app.modules.filemanager.transhandler",
    "app.utils", "app.utils.string", "app.db", "app.db.models",
    "app.helper", "app.core.config",
)
_ORIG_BIND_REAL_PATH = plugin_env._bind_real_path
plugin_env._bind_real_path = lambda module, parts: None
try:
    for _name, _path in [
        ("cloudsubscribex", "plugins.v3/cloudsubscribex"),
        ("cloudsubscribex.utils", "plugins.v3/cloudsubscribex/utils"),
        ("cloudsubscribex.core", "plugins.v3/cloudsubscribex/core"),
        ("cloudsubscribex.drive", "plugins.v3/cloudsubscribex/drive"),
        ("cloudsubscribex.drive.p115", "plugins.v3/cloudsubscribex/drive/p115"),
        ("cloudsubscribex.handlers", "plugins.v3/cloudsubscribex/handlers"),
        ("cloudsubscribex.subscribe.engine",
        "plugins.v3/cloudsubscribex/subscribe/engine"),
        ("cloudsubscribex.strm", "plugins.v3/cloudsubscribex/strm"),
    ]:
        register_package(_name, paths=[_path])

    import importlib.util

    from plugin_env import REPO_ROOT

    def _load_strm_package():
        path = os.path.join(REPO_ROOT, "plugins.v3/cloudsubscribex/strm/__init__.py")
        spec = importlib.util.spec_from_file_location(
            "cloudsubscribex.strm", path,
            submodule_search_locations=[os.path.dirname(path)],
        )
        pkg = importlib.util.module_from_spec(spec)
        pkg.__package__ = "cloudsubscribex.strm"
        sys.modules["cloudsubscribex.strm"] = pkg
        spec.loader.exec_module(pkg)
        return pkg

    _naming = sys.modules.get("cloudsubscribex.library.naming")
    if _naming is not None and "plugins.v3" not in str(
            getattr(_naming, "__file__", "")):
        sys.modules.pop("cloudsubscribex.library.naming", None)

    _UTILS_STRM = load_module(
        "cloudsubscribex.utils.strm", "plugins.v3/cloudsubscribex/utils/strm.py")
    load_module(
        "cloudsubscribex.utils.strm_scan", "plugins.v3/cloudsubscribex/utils/strm_scan.py")
    load_module(
        "cloudsubscribex.utils.strm_export", "plugins.v3/cloudsubscribex/utils/strm_export.py")
    load_module(
        "cloudsubscribex.utils.strm_deletion_suppression",
        "plugins.v3/cloudsubscribex/utils/strm_deletion_suppression.py")
    load_module(
        "cloudsubscribex.utils.legacy_strm",
        "plugins.v3/cloudsubscribex/utils/legacy_strm.py")
    _GENERATOR = load_module(
        "cloudsubscribex.strm.generator",
        "plugins.v3/cloudsubscribex/strm/generator.py")
    load_module(
        "cloudsubscribex.strm.scan", "plugins.v3/cloudsubscribex/strm/scan.py")
    load_module(
        "cloudsubscribex.strm.export_tree",
        "plugins.v3/cloudsubscribex/strm/export_tree.py")
    _DUPLICATES = load_module(
        "cloudsubscribex.strm.duplicates",
        "plugins.v3/cloudsubscribex/strm/duplicates.py")
    _STRM_DUP_ENGINE = load_module(
        "cloudsubscribex.subscribe.engine.strm_duplicates",
        "plugins.v3/cloudsubscribex/subscribe/engine/strm_duplicates.py")
    _SERVICE = load_module(
        "cloudsubscribex.strm.service",
        "plugins.v3/cloudsubscribex/strm/service.py")
    assert _DUPLICATES._cleanup_fn is _STRM_DUP_ENGINE.cleanup_sibling_strms, (
        "P5-10 自注册未生效：strm/duplicates 未持有引擎清理本体")
    _STRM_PKG = _load_strm_package()
finally:
    plugin_env._bind_real_path = _ORIG_BIND_REAL_PATH

StrmService = _SERVICE.StrmService
create_generator = _GENERATOR.create_generator

_UTILS_PKG = sys.modules["cloudsubscribex.utils"]
_UTILS_PKG.StrmGenerator = _UTILS_STRM.StrmGenerator
_UTILS_PKG.StrmTemplateError = _UTILS_STRM.StrmTemplateError

BASE_URL = "http://moviepilot-v3:3000"
CLOUD_ROOT = "/媒体库"
PICKCODE = "a1b2c3d4e5f6g7h8"  # 17 位字母数字（p115strmhelper 同款合法格式）


class FakeStorageChain:
    """StorageChain 替身：只记 is_bluray_folder 的判定。"""

    bluray_names = set()
    checked_names = []

    def is_bluray_folder(self, target):
        name = (
            target.get("name") if isinstance(target, dict)
            else getattr(target, "name", "")
        )
        FakeStorageChain.checked_names.append(str(name or ""))
        return str(name or "") in FakeStorageChain.bluray_names


register_mock("app.chain.storage", StorageChain=FakeStorageChain)


class FakeProvider:
    """generate_strm 用的最小 provider 替身：只实现 find_file。"""

    def find_file(self, path, name):
        if str(name or "").lower().endswith(".mkv"):
            return {"id": 1, "name": name, "is_dir": False,
                    "size": 1024, "pickcode": PICKCODE,
                    "path": f"{path.rstrip('/')}/{name}"}
        return None


class FakeMediaRefresh:
    """媒体服务器刷新替身：只记调用。"""

    def __init__(self):
        self.calls = []

    def refresh_media_servers(self, paths, update_type):
        self.calls.append((list(paths), update_type))
        return {"emby": "ok"}


def _make_service(provider, local_root, media_refresh=None, **kwargs):
    kwargs.setdefault("generator", create_generator(BASE_URL))
    kwargs.setdefault("local_root", str(local_root))
    kwargs.setdefault("cloud_root", CLOUD_ROOT)
    kwargs.setdefault("full_scan_interval_seconds", 0.0)
    kwargs.setdefault("full_sync_paths", [
        f"{local_root}/电影#/媒体库/电影",
        f"{local_root}/剧集#/媒体库/剧集",
    ])
    kwargs.setdefault("increment_sync_paths", [
        f"{local_root}/电影#/媒体库/电影",
        f"{local_root}/剧集#/媒体库/剧集",
    ])
    if media_refresh is not None:
        kwargs["media_refresh"] = media_refresh
    return StrmService(driver=provider, **kwargs)


def _make_target(
        storage="115网盘Plus", type="file", name="片名.mkv",
        path="/媒体库/电影/片名 (2024)/片名.mkv",
        pickcode=PICKCODE):
    return SimpleNamespace(
        storage=storage, type=type, name=name, path=path,
        pickcode=pickcode, fileid="123",
    )


def _make_event(target, cloud_dir="/媒体库/电影/片名 (2024)"):
    transferinfo = SimpleNamespace(
        target_item=target,
        target_diritem=SimpleNamespace(
            storage=getattr(target, "storage", "115网盘Plus"),
            type="dir", name="片名 (2024)", path=cloud_dir),
    )
    return SimpleNamespace(event_data={
        "transferinfo": transferinfo,
        "downloader": "115",
        "download_hash": "abc",
    })


def _make_handler(service, pt_upgrade=False, sync_handler=None):
    handler = events.PluginEventHandler()
    handler._enabled = True
    handler._strm_service = service
    handler._enable_pt_upgrade = pt_upgrade
    handler._sync_handler = sync_handler
    return handler


class TransferCompleteStrmTests(unittest.TestCase):
    def setUp(self):
        FakeStorageChain.bluray_names = set()
        FakeStorageChain.checked_names = []

    def test_transfer_complete_generates_strm(self):
        """整理完成事件进来 → 对应 .strm 生成，写完立刻通知 Emby。"""
        with tempfile.TemporaryDirectory() as tmp:
            refresh = FakeMediaRefresh()
            service = _make_service(FakeProvider(), tmp, media_refresh=refresh)
            handler = _make_handler(service)
            handler.on_transfer_complete(_make_event(_make_target()))
            expected = Path(tmp) / "电影" / "片名 (2024)" / "片名.strm"
            self.assertTrue(expected.is_file(), f"应生成 STRM：{expected}")
            self.assertIn(PICKCODE, expected.read_text(encoding="utf-8"))
            self.assertEqual(len(refresh.calls), 1)
            paths, update_type = refresh.calls[0]
            self.assertEqual(update_type, "Created")
            self.assertEqual(paths, [expected])

    def test_u115_storage_generates_strm(self):
        """MP 内置 115 存储（u115）同样生成。"""
        with tempfile.TemporaryDirectory() as tmp:
            service = _make_service(FakeProvider(), tmp)
            handler = _make_handler(service)
            handler.on_transfer_complete(_make_event(_make_target(storage="u115")))
            expected = Path(tmp) / "电影" / "片名 (2024)" / "片名.strm"
            self.assertTrue(expected.is_file(), f"应生成 STRM：{expected}")

    def test_dict_transferinfo_generates_strm(self):
        """事件重放后 transferinfo/target 是 dict 形态，同样生成。"""
        with tempfile.TemporaryDirectory() as tmp:
            service = _make_service(FakeProvider(), tmp)
            handler = _make_handler(service)
            transferinfo = {
                "target_item": {
                    "storage": "115网盘Plus", "type": "file",
                    "name": "片名.mkv",
                    "path": "/媒体库/电影/片名 (2024)/片名.mkv",
                    "pickcode": PICKCODE, "fileid": "123",
                },
                "target_diritem": {
                    "storage": "115网盘Plus", "type": "dir",
                    "name": "片名 (2024)",
                    "path": "/媒体库/电影/片名 (2024)",
                },
            }
            event = SimpleNamespace(event_data={
                "transferinfo": transferinfo,
                "downloader": "115", "download_hash": "abc",
            })
            handler.on_transfer_complete(event)
            expected = Path(tmp) / "电影" / "片名 (2024)" / "片名.strm"
            self.assertTrue(expected.is_file(), f"应生成 STRM：{expected}")

    def test_outside_sync_pairs_skipped(self):
        """云目录不在目录对里 → 不生成。"""
        with tempfile.TemporaryDirectory() as tmp:
            refresh = FakeMediaRefresh()
            service = _make_service(FakeProvider(), tmp, media_refresh=refresh)
            handler = _make_handler(service)
            target = _make_target(
                name="综艺.mkv",
                path="/媒体库/综艺/节目/综艺.mkv",
            )
            handler.on_transfer_complete(
                _make_event(target, cloud_dir="/媒体库/综艺/节目"))
            self.assertEqual(list(Path(tmp).rglob("*.strm")), [])
            self.assertEqual(refresh.calls, [])

    def test_subtitle_file_skipped(self):
        """字幕文件不生成（字幕走下载流程，不走 STRM）。"""
        with tempfile.TemporaryDirectory() as tmp:
            service = _make_service(FakeProvider(), tmp)
            handler = _make_handler(service)
            target = _make_target(
                name="片名.srt",
                path="/媒体库/电影/片名 (2024)/片名.srt",
                pickcode=None,
            )
            handler.on_transfer_complete(_make_event(target))
            self.assertEqual(list(Path(tmp).rglob("*.strm")), [])

    def test_audio_event_skipped(self):
        """AudioTransferComplete 事件：音频文件天然是空操作。"""
        with tempfile.TemporaryDirectory() as tmp:
            service = _make_service(FakeProvider(), tmp)
            handler = _make_handler(service)
            target = _make_target(
                name="片名.mp3",
                path="/媒体库/电影/片名 (2024)/片名.mp3",
                pickcode=None,
            )
            handler.on_transfer_complete(_make_event(target))
            self.assertEqual(list(Path(tmp).rglob("*.strm")), [])

    def test_local_storage_skipped(self):
        """本地存储目标不生成（只处理 115）。"""
        with tempfile.TemporaryDirectory() as tmp:
            service = _make_service(FakeProvider(), tmp)
            handler = _make_handler(service)
            handler.on_transfer_complete(
                _make_event(_make_target(storage="local")))
            self.assertEqual(list(Path(tmp).rglob("*.strm")), [])

    def test_bluray_folder_skipped(self):
        """蓝光原盘目录跳过（StorageChain 判定走了，且没生成）。"""
        FakeStorageChain.bluray_names = {"原盘.mkv"}
        with tempfile.TemporaryDirectory() as tmp:
            service = _make_service(FakeProvider(), tmp)
            handler = _make_handler(service)
            target = _make_target(
                type="dir", name="原盘.mkv",
                path="/媒体库/电影/原盘.mkv", pickcode=None,
            )
            handler.on_transfer_complete(
                _make_event(target, cloud_dir="/媒体库/电影/原盘.mkv"))
            self.assertEqual(list(Path(tmp).rglob("*.strm")), [])
            self.assertIn("原盘.mkv", FakeStorageChain.checked_names)

    def test_strm_disabled_skipped(self):
        """总开关 strm_generate_enabled 关 → 不生成。"""
        with tempfile.TemporaryDirectory() as tmp:
            service = _make_service(FakeProvider(), tmp, enabled=False)
            handler = _make_handler(service)
            handler.on_transfer_complete(_make_event(_make_target()))
            self.assertEqual(list(Path(tmp).rglob("*.strm")), [])

    def test_strm_failure_does_not_break_pt_upgrade(self):
        """STRM 步骤抛错也不打断 PT 洗版线程。"""
        service = MagicMock()
        service.is_video_name.return_value = True
        service.generate_strm.side_effect = RuntimeError("boom")
        done = threading.Event()
        sync_handler = SimpleNamespace(
            process_pt_upgrade=lambda data: done.set())
        handler = _make_handler(
            service, pt_upgrade=True, sync_handler=sync_handler)
        handler.on_transfer_complete(_make_event(_make_target()))
        self.assertTrue(done.wait(5), "STRM 抛错也不应打断洗版线程")


if __name__ == "__main__":
    unittest.main()
