"""3.8.0：转存结果补写 MP 整理历史。

- CSX 自己整理入库的项（mp_organize reason == "organized"，无
  triggered_at）不再被守卫跳过：backfill_strm_history 与新增的
  backfill_transfer_history 都会写；MP 真触发整理的项（带
  triggered_at）仍跳过（MP 自己已写），skip_history 项仍跳过，
  写失败绝不阻断转存。
- 转存完成点（transfer_ops 直存尾巴）：只有 CSX 整理时调
  backfill_transfer_history，dest 取整理后的媒体库目标路径；
  MP 整理 / already_in_library / 非视频 / 整理没接手时不写，
  留给后处理 STRM 分支，由媒体路径映射提供真实目标。
- 去重仍靠 stage_insert_if_source_absent 的 (src, src_storage)
  唯一索引：转存时写过一次，后处理不再重复写。
"""

from __future__ import annotations

import os
import sys
import unittest
from types import SimpleNamespace

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__))))

import plugin_env  # noqa: E402
from plugin_env import (  # noqa: E402
    OwnerDelegator,
    ensure_package,
    load_module,
    register_package,
)
# 先 import：它在模块级装好 app 占位包并把 v3 包路径注册好；本文件
# 自己的 install_app_mocks() 若放在它之后会把 core 包绑回 v2
#（plugin_env.PLUGIN_ROOT 指向 plugins.v3），所以这里不再另调。
from test_transfer_fallback_3_2_0 import _make_ops  # noqa: E402

# history_backfill 的相对导入（...core / ...core.media / .utils）走
# v3 真实文件：包路径显式注册到 v3（install_app_mocks 默认绑 v2）。
_ORIG_BIND_REAL_PATH = plugin_env._bind_real_path
plugin_env._bind_real_path = lambda module, parts: None
try:
    for _name, _path in [
        ("cloudsubscribex", "plugins.v3/cloudsubscribex"),
        ("cloudsubscribex.core", "plugins.v3/cloudsubscribex/core"),
        ("cloudsubscribex.subscribe", "plugins.v3/cloudsubscribex/subscribe"),
        ("cloudsubscribex.subscribe.engine",
         "plugins.v3/cloudsubscribex/subscribe/engine"),
    ]:
        register_package(_name, paths=[_path])
finally:
    plugin_env._bind_real_path = _ORIG_BIND_REAL_PATH

ensure_package("cloudsubscribex.core").OwnerDelegator = OwnerDelegator
# ensure_package 会把 core 包 __path__ 重新绑回 v2（见
# test_transfer_fallback_3_2_0.py 同款注释）；把 v3 路径重新钉死。
register_package(
    "cloudsubscribex.core", paths=["plugins.v3/cloudsubscribex/core"]
)
# 下面两个真实模块加载会盖掉 test_transfer_fallback 的桩：
# transfer_ops._resolve_organize_target 在调用时才懒加载
# ``from .utils import resolve_effective_mediainfo``，fallback 测试
# 指望它是桩（MagicMock，恒真）；盖成真实函数后
# test_named_uses_organize_one 会回落 MP 整理。先快照，tearDownModule
# 里恢复（history_backfill 在加载时已绑定真实 format_episode_ranges，
# 恢复桩不影响本文件用例）。
_SAVED_UTILS_MODULE = sys.modules.get("cloudsubscribex.subscribe.engine.utils")
_SAVED_MEDIA_MODULE = sys.modules.get("cloudsubscribex.core.media")
load_module(
    "cloudsubscribex.core.media",
    "plugins.v3/cloudsubscribex/core/media.py",
)
load_module(
    "cloudsubscribex.subscribe.engine.utils",
    "plugins.v3/cloudsubscribex/subscribe/engine/utils.py",
)
_backfill_module = load_module(
    "cloudsubscribex.subscribe.engine.history_backfill",
    "plugins.v3/cloudsubscribex/subscribe/engine/history_backfill.py",
)
HistoryBackfillService = _backfill_module.HistoryBackfillService


def tearDownModule():
    if _SAVED_UTILS_MODULE is not None:
        sys.modules["cloudsubscribex.subscribe.engine.utils"] = _SAVED_UTILS_MODULE
    if _SAVED_MEDIA_MODULE is not None:
        sys.modules["cloudsubscribex.core.media"] = _SAVED_MEDIA_MODULE

_TV_CLOUD_DIR = "/Alist/影视/moviepilot/转存"
_TV_FILE = "多喜一家人 {tmdb-294498} - S01E09 - 第9集.mkv"
_TV_STRM = "/strm/115网盘/剧集/多喜一家人 - S01E09.strm"
_TV_TARGET = (
    "/Alist/影视/moviepilot/媒体库/剧集/国产剧/多喜一家人 (2026)"
    " {tmdb-294498}/Season 1/多喜一家人 {tmdb-294498} - S01E09 - 第9集.mkv"
)


def _tv_item(**extra):
    item = {
        "cloud_dir": _TV_CLOUD_DIR,
        "file_name": _TV_FILE,
        "size": 100,
        "season": 1,
        "episode": 9,
    }
    item.update(extra)
    return item


def _tv_detail(**extra):
    detail = {
        "type": "电视剧",
        "title": "多喜一家人",
        "year": "2026",
        "season": 1,
        "episodes": [9],
        "size": 100,
        "category": "国产剧",
    }
    detail.update(extra)
    return detail


class _RecordingOper:
    """stage_insert_if_source_absent 的记录型桩：按 MP 唯一索引语义，
    同一 (src, src_storage) 第二次返回 created=False。"""

    def __init__(self):
        self.calls = []
        self._seen = set()

    def stage_insert_if_source_absent(self, values):
        self.calls.append(dict(values))
        key = (values.get("src"), values.get("src_storage"))
        if key in self._seen:
            return {"id": 1}, False
        self._seen.add(key)
        return {"id": 1}, True


class _FailingOper:
    def stage_insert_if_source_absent(self, values):
        raise RuntimeError("db down")


class _RecordingBackfill:
    """transfer_ops 直存尾巴用的记录型补写服务。"""

    def __init__(self):
        self.calls = []

    def backfill_transfer_history(self, **kwargs):
        self.calls.append(kwargs)
        return True


class BackfillServiceTests(unittest.TestCase):
    def _service(self, oper=None):
        return HistoryBackfillService(SimpleNamespace(), history_oper=oper)

    def test_csx_organized_strm_item_is_backfilled(self):
        """CSX 自己整理的 strm 项：mp_organize 无 triggered_at，必须写。"""
        oper = _RecordingOper()
        service = self._service(oper)
        item = _tv_item(mp_organize={
            "reason": "organized", "target": _TV_TARGET,
        })
        self.assertTrue(service.backfill_strm_history(
            item=item, strm_path=_TV_STRM, detail=_tv_detail(),
        ))
        self.assertEqual(len(oper.calls), 1)
        self.assertEqual(oper.calls[0]["dest"], _TV_TARGET)

    def test_strm_backfill_uses_actual_media_path(self):
        oper = _RecordingOper()
        service = self._service(oper)
        item = _tv_item(media_path=_TV_TARGET)
        self.assertTrue(service.backfill_strm_history(
            item=item, strm_path=_TV_STRM, detail=_tv_detail(),
        ))
        self.assertEqual(oper.calls[0]["dest"], _TV_TARGET)
        self.assertEqual(oper.calls[0]["files"], [_TV_TARGET])

    def test_mp_organized_strm_item_is_still_skipped(self):
        """MP 真触发整理的项：MP 自己已写，绝不能多写一行。"""
        oper = _RecordingOper()
        service = self._service(oper)
        item = _tv_item(mp_organize={
            "triggered_at": 123.0, "src_path": "/Alist/转存/x.mkv",
        })
        self.assertFalse(service.backfill_strm_history(
            item=item, strm_path=_TV_STRM, detail=_tv_detail(),
        ))
        self.assertEqual(oper.calls, [])

    def test_skip_history_still_skipped(self):
        oper = _RecordingOper()
        service = self._service(oper)
        item = _tv_item(skip_history=True)
        self.assertFalse(service.backfill_strm_history(
            item=item, strm_path=_TV_STRM, detail=_tv_detail(),
        ))
        self.assertEqual(oper.calls, [])

    def test_transfer_backfill_writes_organized_target(self):
        oper = _RecordingOper()
        service = self._service(oper)
        item = _tv_item(mp_organize={
            "reason": "organized", "target": _TV_TARGET,
        })
        self.assertTrue(service.backfill_transfer_history(
            item=item, dest_path=_TV_TARGET, detail=_tv_detail(),
        ))
        self.assertEqual(len(oper.calls), 1)
        self.assertEqual(oper.calls[0]["dest"], _TV_TARGET)
        self.assertEqual(
            oper.calls[0]["src"], f"{_TV_CLOUD_DIR}/{_TV_FILE}"
        )

    def test_transfer_backfill_skips_mp_organized(self):
        oper = _RecordingOper()
        service = self._service(oper)
        item = _tv_item(mp_organize={"triggered_at": 123.0})
        self.assertFalse(service.backfill_transfer_history(
            item=item, dest_path=_TV_TARGET, detail=_tv_detail(),
        ))
        self.assertEqual(oper.calls, [])

    def test_transfer_backfill_skips_skip_history(self):
        oper = _RecordingOper()
        service = self._service(oper)
        self.assertFalse(service.backfill_transfer_history(
            item=_tv_item(skip_history=True),
            dest_path=_TV_TARGET, detail=_tv_detail(),
        ))
        self.assertEqual(oper.calls, [])

    def test_transfer_backfill_skips_empty_dest(self):
        oper = _RecordingOper()
        service = self._service(oper)
        self.assertFalse(service.backfill_transfer_history(
            item=_tv_item(), dest_path="", detail=_tv_detail(),
        ))
        self.assertEqual(oper.calls, [])

    def test_transfer_backfill_dedups_by_src(self):
        """转存时写过一次，后处理 strm 分支不再重复写（先写者胜）。"""
        oper = _RecordingOper()
        service = self._service(oper)
        item = _tv_item(mp_organize={
            "reason": "organized", "target": _TV_TARGET,
        })
        self.assertTrue(service.backfill_transfer_history(
            item=item, dest_path=_TV_TARGET, detail=_tv_detail(),
        ))
        # 第二次尝试写同一 src：stage_insert_if_source_absent 返回
        # created=False，服务返回 False，不产生第二行。
        self.assertFalse(service.backfill_strm_history(
            item=item, strm_path=_TV_STRM, detail=_tv_detail(),
        ))
        self.assertEqual(oper.calls[0]["dest"], _TV_TARGET)

    def test_transfer_backfill_failure_never_blocks(self):
        service = self._service(_FailingOper())
        self.assertFalse(service.backfill_transfer_history(
            item=_tv_item(), dest_path=_TV_TARGET, detail=_tv_detail(),
        ))


class DirectSaveBackfillTests(unittest.TestCase):
    """_backfill_direct_save_history：只在 CSX 整理时写，dest 取目标路径。"""

    def _ops(self):
        ops, owner = _make_ops(organize_after_upload=True)
        recording = _RecordingBackfill()
        owner.history_backfill = recording
        return ops, owner, recording

    def _media(self):
        return {
            "tmdb_id": 294498,
            "media_type": "TV",
            "season": 1,
            "year": 2026,
            "media_title": "多喜一家人",
            "target_episodes": [9],
        }

    def test_csx_organized_writes_with_target_dest(self):
        ops, _owner, recording = self._ops()
        result = ops._backfill_direct_save_history(
            {"id": "f1", "name": _TV_FILE, "episode": 9},
            "/Alist/影视/moviepilot/转存", _TV_FILE, self._media(),
            {"reason": "organized", "target": _TV_TARGET},
        )
        self.assertTrue(result)
        self.assertEqual(len(recording.calls), 1)
        call = recording.calls[0]
        self.assertEqual(call["dest_path"], _TV_TARGET)
        self.assertEqual(call["item"]["cloud_dir"], "/Alist/影视/moviepilot/转存")
        self.assertEqual(call["item"]["file_name"], _TV_FILE)
        self.assertEqual(call["detail"]["title"], "多喜一家人")
        self.assertEqual(call["detail"]["type"], "电视剧")

    def test_mp_organized_does_not_write(self):
        ops, _owner, recording = self._ops()
        result = ops._backfill_direct_save_history(
            {"id": "f1", "name": _TV_FILE},
            "/Alist/影视/moviepilot/转存", _TV_FILE, self._media(),
            {"triggered_at": 123.0, "src_path": "/Alist/转存/x.mkv"},
        )
        self.assertFalse(result)
        self.assertEqual(recording.calls, [])

    def test_organize_not_triggered_does_not_write(self):
        """整理没接手（disabled/失败）：留给后处理 strm 分支，这里不写。"""
        ops, _owner, recording = self._ops()
        for mp_info in (
            {"reason": "disabled", "message": "MP 整理已关闭"},
            {"reason": "organize_failed", "message": "整理失败"},
            None,
        ):
            self.assertFalse(ops._backfill_direct_save_history(
                {"id": "f1", "name": _TV_FILE},
                "/Alist/影视/moviepilot/转存", _TV_FILE, self._media(),
                mp_info,
            ))
        self.assertEqual(recording.calls, [])

    def test_already_in_library_and_non_video_do_not_write(self):
        ops, _owner, recording = self._ops()
        self.assertFalse(ops._backfill_direct_save_history(
            {"id": "f1", "name": _TV_FILE},
            "/Alist/影视/moviepilot/转存", _TV_FILE, self._media(),
            {"reason": "already_in_library"},
        ))
        media = self._media()
        media["media_type"] = ""
        self.assertFalse(ops._backfill_direct_save_history(
            {"id": "f1", "name": _TV_FILE},
            "/Alist/影视/moviepilot/转存", _TV_FILE, media,
            {"reason": "organized", "target": _TV_TARGET},
        ))
        self.assertEqual(recording.calls, [])

    def test_missing_backfill_service_does_not_raise(self):
        ops, owner, _recording = self._ops()
        owner.history_backfill = None
        self.assertFalse(ops._backfill_direct_save_history(
            {"id": "f1", "name": _TV_FILE},
            "/Alist/影视/moviepilot/转存", _TV_FILE, self._media(),
            {"reason": "organized", "target": _TV_TARGET},
        ))

    def test_movie_media_type_maps_to_movie(self):
        ops, _owner, recording = self._ops()
        media = self._media()
        media["media_type"] = "MOVIE"
        media["media_title"] = "测试电影"
        ops._backfill_direct_save_history(
            {"id": "f1", "name": "测试电影.mkv"},
            "/Alist/影视/moviepilot/转存", "测试电影.mkv", media,
            {"reason": "organized", "target": "/Alist/媒体库/电影/测试电影.mkv"},
        )
        self.assertEqual(recording.calls[0]["detail"]["type"], "电影")


if __name__ == "__main__":
    unittest.main()
