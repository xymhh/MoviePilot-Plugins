"""阶段 C（organize）单测：新 OrganizeService 走 driver-p115 的 dict API。

用仓库 tests/ 的 mock 环境 + unittest 跑（pytest 跑不起来）。
不发任何真实网络请求：115 一律用内存 FakeProvider 替身（实现
P115Provider 的 resolve/list/find/rename/move/delete 签名与返回形态），
TMDB 识别一律用假 recognizer，STRM 一律用假 strm_service。

覆盖：扫描分组（剧集/电影/字幕）、批量移动（新驱动签名、每批 100
分块）、增量扫描（modify_time 快照跳过未变目录、手动跑全量）、
隔离区、冲突跳过/改名、request_organize（父目录去重、防抖后触发、
进行中丢弃）、整理完调 STRM 生成、organize_one、清理空目录、
无驱动失败值、0 个 @classmethod。
"""

from __future__ import annotations

import importlib.util
import os
import sys
import time
import unittest
from pathlib import PurePosixPath
from types import SimpleNamespace

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__))))

from plugin_env import (  # noqa: E402
    REPO_ROOT,
    install_app_mocks,
    load_module,
    register_module,
    register_package,
    set_media_type,
)

ORGANIZE_BASE = "plugins.v3/cloudsubscribex/library"
ORGANIZE_PKG = "cloudsubscribex.library"


class _FakeMetaInfo:
    """app.core.metainfo.MetaInfo 最小桩（只存识别拼装用的字段）。"""

    def __init__(self, title=""):
        self.title = str(title or "")
        self.type = None
        self.year = None
        self.begin_season = None
        self.begin_episode = None


def _load_organize_modules():
    """加载 organize 新包 + 它直接 import 的现有模块（v3 真实文件）。"""
    install_app_mocks()
    set_media_type()
    # 无条件注册（不要用 "if absent"）：全量套件里排在前面的测试文件
    # 可能已注册了自己的 app.core.metainfo；media_resolve 在加载时
    # 绑定这个名字，沿用它们会让 MetaInfo.title 丢失（全量跑时 9 个
    # 用例因此失败，单文件跑时是好的）。本文件单测只认这里的桩。
    # 注意：app.core.metainfo 在仓库里没有真实模块（MP 运行时才有），
    # 打桩是唯一办法；但 cloudsubscribex.core.media 有真实 v3 模块，
    # 必须加载真实文件——打裸桩会遮住 media_identity，让后加载的
    # library/naming.py 导入失败（strm 用例因此挂掉）。
    register_module("app.core.metainfo", MetaInfo=_FakeMetaInfo)
    load_module(
        "cloudsubscribex.core.media",
        "plugins.v3/cloudsubscribex/core/media.py",
    )
    register_package("cloudsubscribex", paths=["plugins.v3/cloudsubscribex"])
    register_package(
        "cloudsubscribex.utils", paths=["plugins.v3/cloudsubscribex/utils"]
    )
    register_package(
        "cloudsubscribex.core", paths=["plugins.v3/cloudsubscribex/core"]
    )
    register_package(
        "cloudsubscribex.core.services",
        paths=["plugins.v3/cloudsubscribex/core/services"],
    )
    register_package(
        "cloudsubscribex.transfer_engine",
        paths=["plugins.v3/cloudsubscribex/transfer"],
    )
    register_package(ORGANIZE_PKG, paths=[ORGANIZE_BASE])
    mods = {}
    mods["organize_plan"] = load_module(
        "cloudsubscribex.utils.organize_plan",
        "plugins.v3/cloudsubscribex/utils/organize_plan.py",
    )
    # P5-9：识别收敛两 helper 已搬回 core/services/media_resolve.py，
    # library/media_resolve.py 只留 resolve_effective_mediainfo；
    # recognize.py 自 core 取两 helper，这里先加载新家（在 core.media
    # 之后，recognize 之前），mods 键名不变。
    mods["media_resolve"] = load_module(
        "cloudsubscribex.core.services.media_resolve",
        "plugins.v3/cloudsubscribex/core/services/media_resolve.py",
    )
    # load_module 的 _ensure_parents 会把 cloudsubscribex.core 的
    # __path__ 绑回 plugins.v3；organize/service.py 自 3.8.0 起 import
    # ..core.config_normalize（v2 没有），加载前把 v3 路径重新钉死。
    register_package(
        "cloudsubscribex.core", paths=["plugins.v3/cloudsubscribex/core"]
    )
    mods["plan"] = load_module(
        f"{ORGANIZE_PKG}.plan", f"{ORGANIZE_BASE}/plan.py"
    )
    mods["recognize"] = load_module(
        f"{ORGANIZE_PKG}.recognize", f"{ORGANIZE_BASE}/recognize.py"
    )
    mods["service"] = load_module(
        f"{ORGANIZE_PKG}.service", f"{ORGANIZE_BASE}/service.py"
    )
    mods["hooks"] = load_module(
        "cloudsubscribex.transfer_engine.hooks",
        "plugins.v3/cloudsubscribex/transfer_engine/hooks.py",
    )
    # 包 __init__：load_module 会把 __package__ 置成父包（错），这里按包加载。
    path = os.path.join(REPO_ROOT, ORGANIZE_BASE, "__init__.py")
    spec = importlib.util.spec_from_file_location(
        ORGANIZE_PKG, path, submodule_search_locations=[os.path.dirname(path)],
    )
    pkg = importlib.util.module_from_spec(spec)
    pkg.__package__ = ORGANIZE_PKG
    sys.modules[ORGANIZE_PKG] = pkg
    spec.loader.exec_module(pkg)
    mods["__init__"] = pkg
    return mods


MODS = _load_organize_modules()
OrganizeService = MODS["service"].OrganizeService
TargetFile = MODS["service"].TargetFile
OrganizePlan = MODS["plan"]


# ----------------------------------------------------------------------
# 替身：内存 115（P115Provider 的 dict API）、命名、识别、STRM
# ----------------------------------------------------------------------
class FakeProvider:
    """内存 115 树：实现新驱动的 dict API，目录 modify_time 随改动递增。"""

    def __init__(self):
        self._clock = 1700000000
        self.dirs = {}
        self._path_to_cid = {}
        self.next_id = 1
        self.rename_calls = []  # (path, [items])
        self.move_calls = []  # [[items]]
        self.delete_calls = []  # [[ids]]
        self.list_calls = 0
        self.sleep_on_list = 0.0
        self._new_dir("/", 0)

    def _tick(self):
        self._clock += 1
        return self._clock

    def _new_dir(self, path, cid):
        self.dirs[cid] = {"path": path, "items": [], "mtime": self._tick()}
        self._path_to_cid[path] = cid

    def _touch(self, cid):
        self.dirs[int(cid)]["mtime"] = self._tick()

    def mkdir(self, path):
        path = "/" + str(path or "/").strip("/")
        if path in self._path_to_cid:
            return self._path_to_cid[path]
        parent = PurePosixPath(path).parent.as_posix()
        parent_cid = self.mkdir(parent)
        cid = self.next_id
        self.next_id += 1
        self._new_dir(path, cid)
        self.dirs[parent_cid]["items"].append({
            "id": cid, "fileid": cid, "name": PurePosixPath(path).name,
            "path": path, "parent_path": parent, "is_dir": True,
            "type": "dir", "size": 0, "modify_time": self.dirs[cid]["mtime"],
            "pickcode": "",
        })
        self._touch(parent_cid)
        return cid

    def add_file(self, dir_path, name, size=100):
        cid = self.mkdir(dir_path)
        fid = self.next_id
        self.next_id += 1
        self.dirs[cid]["items"].append({
            "id": fid, "fileid": fid, "name": name,
            "path": f"{dir_path.rstrip('/')}/{name}",
            "parent_path": dir_path, "is_dir": False, "type": "file",
            "size": size, "modify_time": self._tick(),
            "pickcode": f"pc{fid}",
        })
        self._touch(cid)
        return fid

    def resolve_directory(self, path, create=False):
        path = "/" + str(path or "/").strip("/")
        cid = self._path_to_cid.get(path)
        if cid is None and create:
            cid = self.mkdir(path)
            return {"dir_id": cid, "path": path, "created": True, "error": None}
        if cid is None:
            return {"dir_id": None, "path": path, "created": False,
                    "error": f"目录不存在：{path}"}
        return {"dir_id": cid, "path": path, "created": False, "error": None}

    def list_directory(self, dir_id):
        self.list_calls += 1
        if self.sleep_on_list:
            time.sleep(self.sleep_on_list)
        entry = self.dirs.get(int(dir_id or 0))
        if entry is None:
            return []
        out = []
        for item in entry["items"]:
            item = dict(item)
            if item.get("is_dir"):
                item["modify_time"] = self.dirs[int(item["id"])]["mtime"]
            out.append(item)
        return out

    def find_file(self, path, name):
        resolved = self.resolve_directory(path)
        if resolved.get("dir_id") is None:
            return None
        for item in self.list_directory(resolved["dir_id"]):
            if item.get("name") == name:
                return dict(item)
        return None

    def rename_files(self, path, items):
        self.rename_calls.append((path, list(items or [])))
        renamed, errors = [], []
        resolved = self.resolve_directory(path)
        cid = resolved.get("dir_id")
        if cid is None:
            return {"success": False, "renamed": [], "failed": len(items or []),
                    "errors": [f"目录不存在：{path}"]}
        for item in items or []:
            if isinstance(item, dict):
                fid = item.get("file_id") or item.get("id")
                new_name = item.get("new_name") or item.get("name")
            else:
                fid, new_name = item[0], item[1]
            target = next(
                (i for i in self.dirs[cid]["items"] if str(i["id"]) == str(fid)),
                None,
            )
            if target is None:
                errors.append(f"{fid}：不存在")
                continue
            target["name"] = str(new_name)
            target["path"] = f"{target['parent_path'].rstrip('/')}/{new_name}"
            renamed.append(fid)
        self._touch(cid)
        return {"success": not errors, "renamed": renamed,
                "failed": len(items or []) - len(renamed), "errors": errors}

    def move_files(self, items):
        self.move_calls.append(list(items or []))
        moved, errors = [], []
        groups = {}
        for item in items or []:
            if isinstance(item, dict):
                entry = {
                    "file_id": item.get("file_id") or item.get("id"),
                    "target_dir": item.get("target_dir") or "/",
                    "new_name": item.get("new_name"),
                    "name": item.get("name"),
                    "size": item.get("size"),
                    "is_dir": item.get("is_dir", False),
                }
            else:
                entry = {"file_id": item[0], "target_dir": item[1],
                         "new_name": item[2] if len(item) > 2 else None,
                         "name": None, "size": None, "is_dir": False}
            groups.setdefault(entry["target_dir"], []).append(entry)
        for target_dir, entries in groups.items():
            resolved = self.resolve_directory(target_dir, create=True)
            target_cid = resolved.get("dir_id")
            if target_cid is None:
                errors.extend(f"{e['file_id']}：目标目录解析失败" for e in entries)
                continue
            for entry in entries:
                found = None
                for cid, data in self.dirs.items():
                    for it in data["items"]:
                        if str(it["id"]) == str(entry["file_id"]):
                            found = (cid, it)
                            break
                    if found:
                        break
                if found is None:
                    errors.append(f"{entry['file_id']}：不存在")
                    continue
                src_cid, item = found
                self.dirs[src_cid]["items"].remove(item)
                if entry.get("new_name"):
                    item["name"] = str(entry["new_name"])
                item["parent_path"] = target_dir
                item["path"] = f"{target_dir.rstrip('/')}/{item['name']}"
                self.dirs[target_cid]["items"].append(item)
                self._touch(src_cid)
                self._touch(target_cid)
                moved.append(entry["file_id"])
        return {"success": not errors, "moved": moved,
                "failed": len(items or []) - len(moved), "errors": errors}

    def delete_files(self, ids):
        self.delete_calls.append(list(ids or []))
        deleted, errors = [], []
        for fid in ids or []:
            found = None
            for cid, data in self.dirs.items():
                for it in data["items"]:
                    if str(it["id"]) == str(fid):
                        found = (cid, it)
                        break
                if found:
                    break
            if found is None:
                errors.append(f"{fid}：不存在")
                continue
            cid, item = found
            self.dirs[cid]["items"].remove(item)
            if item.get("is_dir"):
                self._drop_tree(item["id"])
                self._path_to_cid.pop(item.get("path", ""), None)
            self._touch(cid)
            deleted.append(fid)
        return {"success": not errors, "deleted": deleted,
                "failed": len(ids or []) - len(deleted), "errors": errors}

    def _drop_tree(self, cid):
        entry = self.dirs.pop(int(cid), None)
        if not entry:
            return
        for item in entry["items"]:
            self._path_to_cid.pop(item.get("path", ""), None)
            if item.get("is_dir"):
                self._drop_tree(item["id"])

    # -- 测试断言用的读接口 --
    def names(self, path):
        resolved = self.resolve_directory(path)
        if resolved.get("dir_id") is None:
            return None
        return sorted(
            item.get("name") for item in self.list_directory(resolved["dir_id"])
        )

    def exists(self, path):
        parent = PurePosixPath(path).parent.as_posix()
        name = PurePosixPath(path).name
        resolved = self.resolve_directory(parent)
        if resolved.get("dir_id") is None:
            return False
        return any(
            item.get("name") == name
            for item in self.list_directory(resolved["dir_id"])
        )


class FakeNaming:
    """SyncNamingService._platform_target 最小桩。"""

    def _platform_target(self, root_path, subscribe, media, source_name,
                         season=None, episode=None):
        title = getattr(media, "title", "未知")
        if season is not None and episode is not None:
            return (
                f"{root_path}/剧集/{title}/Season {season}",
                f"{title}.S{season:02d}E{episode:02d}.mkv",
            )
        return f"{root_path}/电影/{title}", f"{title}.mkv"


class FakeRecognizer:
    """_recognize_media_once 最小桩：按标题决定识别成功/失败。"""

    def __init__(self, unmatched_substrings=("无法识别",)):
        self.unmatched = tuple(unmatched_substrings)
        self.calls = []  # (key, meta.title, begin_season, begin_episode, mtype)

    def __call__(self, key, **kwargs):
        meta = kwargs.get("meta")
        mtype = kwargs.get("mtype")
        self.calls.append((
            key,
            getattr(meta, "title", None),
            getattr(meta, "begin_season", None),
            getattr(meta, "begin_episode", None),
            mtype,
        ))
        title = getattr(meta, "title", "") or ""
        if any(token in title for token in self.unmatched):
            return None
        return SimpleNamespace(title=title, year=2024, tmdb_id=123456)


class FakeStrmService:
    """新 strm 模块的 generate_strm 替身：只记调用。"""

    def __init__(self):
        self.calls = []  # (cloud_dir, file_name)

    def generate_strm(self, cloud_dir, file_name):
        self.calls.append((cloud_dir, file_name))
        return f"{cloud_dir}/{file_name}.strm"


def _make_service(provider, config=None, strm=None, recognizer=None,
                  use_getter=False):
    """建一个注入齐全的 OrganizeService（driver 用裸 provider 包装）。"""
    config = dict(config or {})
    strm = FakeStrmService() if strm is None else strm
    recognizer = FakeRecognizer() if recognizer is None else recognizer
    driver = SimpleNamespace(provider=provider)
    kwargs = {
        "naming": FakeNaming(),
        "recognizer": recognizer,
        "chain": object(),
        "media_root": "/媒体库",
        "strm_service": strm,
        "config_getter": lambda key, default: config.get(key, default),
        "state_store": {},
    }
    if use_getter:
        return OrganizeService(
            driver_getter=lambda: driver, **kwargs
        ), strm, recognizer
    return OrganizeService(driver, **kwargs), strm, recognizer


def _wait_phase(service, phases, timeout=10.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        phase = service.status()["data"].get("phase")
        if phase in phases:
            return phase
        time.sleep(0.02)
    return service.status()["data"].get("phase")


def _seed_basic_tree(provider):
    """一剧（2 集 + 1 字幕）+ 一部电影的标准待整理树。"""
    provider.add_file("/转存/某剧", "某剧.S01E01.mkv", size=1000)
    provider.add_file("/转存/某剧", "某剧.S01E01.zh.srt", size=10)
    provider.add_file("/转存/某剧", "某剧.S01E02.mkv", size=2000)
    provider.add_file("/转存/某电影", "某电影.mkv", size=3000)


class TestOrganizeScanAndExecute(unittest.TestCase):
    def test_scan_groups_tv_movie_subtitle(self):
        provider = FakeProvider()
        _seed_basic_tree(provider)
        service, _, _ = _make_service(provider)
        result = service.start_scan(source_path="/转存")
        self.assertTrue(result["success"])
        self.assertEqual(
            _wait_phase(service, {"ready", "failed", "cancelled"}), "ready"
        )
        state = service.status()["data"]
        self.assertEqual(state["stats"]["groups"], 2)
        self.assertEqual(state["stats"]["ready"], 2)
        self.assertEqual(state["stats"]["videos"], 3)
        self.assertEqual(state["stats"]["subtitles"], 1)
        groups = {group["key"]: group for group in state["groups"]}
        self.assertEqual(groups["某剧"]["episode_count"], 2)
        self.assertEqual(groups["某剧"]["subtitle_count"], 1)
        self.assertEqual(
            groups["某剧"]["target_dir"], "/媒体库/剧集/某剧/Season 1"
        )
        self.assertEqual(groups["某电影"]["media_type"], "movie")
        self.assertEqual(groups["某电影"]["target_dir"], "/媒体库/电影/某电影")

    def test_execute_batch_moves_and_generates_strm(self):
        provider = FakeProvider()
        _seed_basic_tree(provider)
        service, strm, _ = _make_service(provider)
        service.start_scan(source_path="/转存", auto_execute=True)
        self.assertEqual(
            _wait_phase(service, {"done", "failed", "cancelled"}), "done"
        )
        state = service.status()["data"]
        self.assertEqual(state["stats"]["done"], 4)  # 3 视频 + 1 字幕
        self.assertEqual(state["stats"]["failed"], 0)
        self.assertEqual(state["stats"]["skipped"], 0)
        self.assertEqual(
            provider.names("/媒体库/剧集/某剧/Season 1"),
            ["某剧.S01E01.mkv", "某剧.S01E01.zh.srt", "某剧.S01E02.mkv"],
        )
        self.assertEqual(
            provider.names("/媒体库/电影/某电影"), ["某电影.mkv"]
        )
        # 搬空的源目录被清理；STRM 只对视频调，不对字幕调。
        self.assertIsNone(provider.names("/转存/某剧"))
        self.assertIsNone(provider.names("/转存/某电影"))
        self.assertEqual(
            sorted(strm.calls),
            [
                ("/媒体库/剧集/某剧/Season 1", "某剧.S01E01.mkv"),
                ("/媒体库/剧集/某剧/Season 1", "某剧.S01E02.mkv"),
                ("/媒体库/电影/某电影", "某电影.mkv"),
            ],
        )
        history = service.history()["data"]
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["done"], 4)

    def test_execute_with_keys_subset(self):
        provider = FakeProvider()
        _seed_basic_tree(provider)
        service, _, _ = _make_service(provider)
        service.start_scan(source_path="/转存")
        self.assertEqual(
            _wait_phase(service, {"ready", "failed", "cancelled"}), "ready"
        )
        result = service.execute(keys=["某剧"])
        self.assertTrue(result["success"])
        self.assertEqual(
            _wait_phase(service, {"done", "failed", "cancelled"}), "done"
        )
        self.assertEqual(
            provider.names("/媒体库/剧集/某剧/Season 1"),
            ["某剧.S01E01.mkv", "某剧.S01E01.zh.srt", "某剧.S01E02.mkv"],
        )
        # 没选中的电影组留在原地。
        self.assertTrue(provider.exists("/转存/某电影/某电影.mkv"))

    def test_driver_getter_path(self):
        provider = FakeProvider()
        _seed_basic_tree(provider)
        service, _, _ = _make_service(provider, use_getter=True)
        service.start_scan(source_path="/转存", auto_execute=True)
        self.assertEqual(
            _wait_phase(service, {"done", "failed", "cancelled"}), "done"
        )
        self.assertEqual(service.status()["data"]["stats"]["done"], 4)

    def test_no_driver_fails_cleanly(self):
        service, _, _ = _make_service(None)
        service._driver = None  # _make_service 传了 provider=None 的包装
        result = service.start_scan(source_path="/转存")
        self.assertTrue(result["success"])  # 扫描线程起得来
        self.assertEqual(
            _wait_phase(service, {"failed", "done", "ready"}), "failed"
        )
        self.assertIn("网盘未登录", service.status()["data"]["message"])
        self.assertEqual(
            service.organize_one("/转存", "x.mkv", "/媒体库", "x.mkv"),
            {"success": False, "message": "网盘未就绪"},
        )


class TestBatchMoveNewDriverSignature(unittest.TestCase):
    def test_move_targets_batch_moves_without_renaming(self):
        # 3.2.0 Q6（Howard 2026-12-02 定）：CSX 只在下载时重命名，
        # 整理扫描不再改名。源文件已是标准名（与 FakeNaming 算出的
        # 目标名一致）时只移动、不调 rename_files。
        provider = FakeProvider()
        provider.add_file("/转存/某剧", "某剧.S01E01.mkv", size=1000)
        provider.add_file("/转存/某剧", "某剧.S01E02.mkv", size=2000)
        service, _, _ = _make_service(provider)
        service.start_scan(source_path="/转存")
        self.assertEqual(
            _wait_phase(service, {"ready", "failed", "cancelled"}), "ready"
        )
        plan = service._plans["某剧"]
        results = service._move_targets_batch(plan.targets, "skip")
        self.assertTrue(all(ok for ok, _, _ in results.values()))
        # 不改名：一次 rename_files 也不调。
        self.assertEqual(provider.rename_calls, [])
        # 移动：list 形态，item 自带 target_dir，不收 save_path。
        self.assertEqual(len(provider.move_calls), 1)
        move_items = provider.move_calls[0]
        self.assertTrue(all(
            isinstance(item, dict) and item.get("target_dir")
            == "/媒体库/剧集/某剧/Season 1"
            for item in move_items
        ))
        self.assertNotIn("save_path", str(provider.move_calls))

    def test_batch_chunk_size_from_config(self):
        provider = FakeProvider()
        for episode in range(1, 6):
            provider.add_file(
                "/转存/某剧", f"某剧.S01E{episode:02d}.mkv",
                size=1000 + episode,
            )
        service, _, _ = _make_service(
            provider, config={"organize_batch_size": 2}
        )
        service.start_scan(source_path="/转存")
        self.assertEqual(
            _wait_phase(service, {"ready", "failed", "cancelled"}), "ready"
        )
        plan = service._plans["某剧"]
        service._move_targets_batch(plan.targets, "skip")
        # 3.2.0 Q6：不再改名，rename_calls 恒为空；移动仍按配置分块。
        self.assertEqual(provider.rename_calls, [])
        move_sizes = [len(items) for items in provider.move_calls]
        self.assertEqual(move_sizes, [2, 2, 1])

    def test_move_target_single_file(self):
        provider = FakeProvider()
        provider.add_file("/转存/某剧", "某剧.S01E01.mkv", size=1000)
        service, _, _ = _make_service(provider)
        target = TargetFile(
            file_id=str(provider.find_file("/转存/某剧", "某剧.S01E01.mkv")["id"]),
            source_name="某剧.S01E01.mkv",
            source_dir="/转存/某剧",
            target_dir="/媒体库/剧集/某剧/Season 1",
            target_name="某剧.S01E01.mkv",
            episode=1,
        )
        ok, actual, reason = service._move_target(target, "skip")
        self.assertTrue(ok, reason)
        self.assertEqual(actual, "某剧.S01E01.mkv")
        self.assertTrue(provider.exists("/媒体库/剧集/某剧/Season 1/某剧.S01E01.mkv"))


class TestConflictAndQuarantine(unittest.TestCase):
    def _conflict_tree(self, provider):
        provider.add_file("/转存/某剧", "某剧.S01E01.mkv", size=1000)
        provider.add_file("/转存/某剧", "某剧.S01E02.mkv", size=2000)
        # 目标已存在同名文件。
        provider.add_file(
            "/媒体库/剧集/某剧/Season 1", "某剧.S01E01.mkv", size=1000
        )

    def test_conflict_skip_default(self):
        provider = FakeProvider()
        self._conflict_tree(provider)
        service, strm, _ = _make_service(provider)
        service.start_scan(source_path="/转存", auto_execute=True)
        self.assertEqual(
            _wait_phase(service, {"done", "failed", "cancelled"}), "done"
        )
        state = service.status()["data"]
        self.assertEqual(state["stats"]["done"], 1)
        self.assertEqual(state["stats"]["skipped"], 1)
        # 被跳过的文件留在原地、不覆盖目标。
        self.assertTrue(provider.exists("/转存/某剧/某剧.S01E01.mkv"))
        self.assertTrue(provider.exists("/媒体库/剧集/某剧/Season 1/某剧.S01E02.mkv"))
        self.assertEqual(len(strm.calls), 1)

    def test_conflict_suffix_policy(self):
        provider = FakeProvider()
        self._conflict_tree(provider)
        service, _, _ = _make_service(
            provider, config={"organize_conflict_policy": "suffix"}
        )
        service.start_scan(source_path="/转存", auto_execute=True)
        self.assertEqual(
            _wait_phase(service, {"done", "failed", "cancelled"}), "done"
        )
        state = service.status()["data"]
        self.assertEqual(state["stats"]["done"], 2)
        self.assertEqual(state["stats"]["skipped"], 0)
        self.assertTrue(provider.exists(
            "/媒体库/剧集/某剧/Season 1/某剧.S01E01 (2).mkv"
        ))

    def test_quarantine_unmatched(self):
        provider = FakeProvider()
        provider.add_file("/转存/某剧", "某剧.S01E01.mkv", size=1000)
        provider.add_file(
            "/转存/无法识别的剧", "无法识别的剧.S01E01.mkv", size=1000
        )
        service, _, _ = _make_service(provider)
        service.start_scan(source_path="/转存", auto_execute=True)
        self.assertEqual(
            _wait_phase(service, {"done", "failed", "cancelled"}), "done"
        )
        state = service.status()["data"]
        self.assertEqual(state["stats"]["unmatched"], 1)
        self.assertEqual(state["stats"]["quarantined"], 1)
        self.assertTrue(provider.exists(
            "/转存/_未识别/无法识别的剧/无法识别的剧.S01E01.mkv"
        ))
        self.assertFalse(provider.exists("/转存/无法识别的剧/无法识别的剧.S01E01.mkv"))
        # 隔离区文件下次扫描不再重复报 unmatched（被 filter 跳过）。
        service.start_scan(source_path="/转存")
        self.assertEqual(
            _wait_phase(service, {"ready", "failed", "cancelled"}), "ready"
        )
        self.assertEqual(service.status()["data"]["stats"]["unmatched"], 0)


class TestIncrementalScan(unittest.TestCase):
    def test_incremental_skips_unchanged_dirs(self):
        provider = FakeProvider()
        _seed_basic_tree(provider)
        service, _, _ = _make_service(provider)
        state_store = service._state_store

        service.start_scan(source_path="/转存", trigger="定时")
        self.assertEqual(
            _wait_phase(service, {"ready", "failed", "cancelled"}), "ready"
        )
        first_lists = provider.list_calls
        self.assertEqual(first_lists, 3)  # 根 + 某剧 + 某电影
        self.assertEqual(
            service.status()["data"]["stats"]["skipped_dirs"], 0
        )
        self.assertIn("scan_snapshot", state_store)

        service.start_scan(source_path="/转存", trigger="定时")
        self.assertEqual(
            _wait_phase(service, {"ready", "failed", "cancelled"}), "ready"
        )
        state = service.status()["data"]
        self.assertEqual(state["stats"]["skipped_dirs"], 2)
        self.assertEqual(provider.list_calls - first_lists, 1)  # 只列了根
        self.assertEqual(state["stats"]["ready"], 2)  # 快照里的条目仍在

        # 某剧新增一集（目录 mtime 变了）：只重扫某剧，电影仍跳过。
        provider.add_file("/转存/某剧", "某剧.S01E03.mkv", size=3000)
        before = provider.list_calls
        service.start_scan(source_path="/转存", trigger="定时")
        self.assertEqual(
            _wait_phase(service, {"ready", "failed", "cancelled"}), "ready"
        )
        state = service.status()["data"]
        self.assertEqual(state["stats"]["skipped_dirs"], 1)
        self.assertEqual(provider.list_calls - before, 2)  # 根 + 某剧
        groups = {g["key"]: g for g in state["groups"]}
        self.assertEqual(groups["某剧"]["episode_count"], 3)

    def test_manual_scan_is_full(self):
        provider = FakeProvider()
        _seed_basic_tree(provider)
        service, _, _ = _make_service(provider)
        service.start_scan(source_path="/转存", trigger="定时")
        self.assertEqual(
            _wait_phase(service, {"ready", "failed", "cancelled"}), "ready"
        )
        before = provider.list_calls
        service.start_scan(source_path="/转存", trigger="手动")
        self.assertEqual(
            _wait_phase(service, {"ready", "failed", "cancelled"}), "ready"
        )
        state = service.status()["data"]
        self.assertEqual(state["stats"]["skipped_dirs"], 0)
        self.assertEqual(provider.list_calls - before, 3)

    def test_incremental_disabled_by_config(self):
        provider = FakeProvider()
        _seed_basic_tree(provider)
        service, _, _ = _make_service(
            provider, config={"organize_increment_enabled": False}
        )
        service.start_scan(source_path="/转存", trigger="定时")
        self.assertEqual(
            _wait_phase(service, {"ready", "failed", "cancelled"}), "ready"
        )
        before = provider.list_calls
        service.start_scan(source_path="/转存", trigger="定时")
        self.assertEqual(
            _wait_phase(service, {"ready", "failed", "cancelled"}), "ready"
        )
        self.assertEqual(
            service.status()["data"]["stats"]["skipped_dirs"], 0
        )
        self.assertEqual(provider.list_calls - before, 3)

    def test_scan_source_pure_incremental(self):
        provider = FakeProvider()
        _seed_basic_tree(provider)
        result, snapshot, info = OrganizePlan.scan_source(provider, "/转存")
        self.assertEqual(len(result.entries), 4)
        self.assertEqual(info["skipped_dirs"], 0)
        before = provider.list_calls
        result2, _snapshot2, info2 = OrganizePlan.scan_source(
            provider, "/转存", snapshot=snapshot
        )
        self.assertEqual(len(result2.entries), 4)
        self.assertEqual(info2["skipped_dirs"], 2)
        self.assertEqual(provider.list_calls - before, 1)


class TestRequestOrganize(unittest.TestCase):
    def _spy_start_scan(self, service):
        calls = []
        original = service.start_scan
        service.start_scan = lambda *args, **kwargs: (
            calls.append((args, kwargs)), original(*args, **kwargs)
        )[1]
        return calls

    def test_request_organize_dedupes_parents_one_scan(self):
        provider = FakeProvider()
        _seed_basic_tree(provider)
        service, _, _ = _make_service(provider)
        calls = self._spy_start_scan(service)
        service.request_organize([
            "/转存/某剧/某剧.S01E01.mkv",
            "/转存/某剧/某剧.S01E02.mkv",
            "/转存/某电影/某电影.mkv",
        ])
        self.assertEqual(len(calls), 1)
        _args, kwargs = calls[0]
        self.assertEqual(kwargs["source_path"], "/转存")  # 公共父目录
        self.assertTrue(kwargs["auto_execute"])
        self.assertEqual(
            _wait_phase(service, {"done", "failed", "cancelled"}), "done"
        )
        self.assertEqual(service.status()["data"]["stats"]["done"], 4)

    def test_request_organize_single_parent(self):
        provider = FakeProvider()
        _seed_basic_tree(provider)
        service, _, _ = _make_service(provider)
        calls = self._spy_start_scan(service)
        service.request_organize(["/转存/某剧/某剧.S01E01.mkv"])
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][1]["source_path"], "/转存/某剧")

    def test_request_organize_discards_when_busy(self):
        provider = FakeProvider()
        _seed_basic_tree(provider)
        provider.sleep_on_list = 0.3  # 扫描被拖慢，制造“进行中”窗口
        service, _, _ = _make_service(provider)
        calls = self._spy_start_scan(service)
        service.start_scan(source_path="/转存", trigger="手动")
        self.assertEqual(len(calls), 1)
        service.request_organize(["/转存/某剧/某剧.S01E01.mkv"])
        self.assertEqual(len(calls), 1)  # 进行中：本次请求丢弃，不排队
        self.assertEqual(
            _wait_phase(service, {"ready", "failed", "cancelled"}), "ready"
        )

    def test_debounced_trigger_binds_service(self):
        provider = FakeProvider()
        _seed_basic_tree(provider)
        service, _, _ = _make_service(provider)
        calls = self._spy_start_scan(service)
        trigger = MODS["hooks"].DebouncedOrganizeTrigger(
            trigger=service, debounce_seconds=60.0
        )
        # 一次批量转存的多次完成只攒成一次触发。
        trigger.request_organize(["/转存/某剧/某剧.S01E01.mkv"])
        trigger.request_organize(["/转存/某剧/某剧.S01E02.mkv"])
        trigger.request_organize(["/转存/某电影/某电影.mkv"])
        self.assertEqual(len(calls), 0)
        trigger.flush()
        self.assertEqual(len(calls), 1)
        self.assertEqual(
            _wait_phase(service, {"done", "failed", "cancelled"}), "done"
        )


class TestOrganizeOneAndCleanup(unittest.TestCase):
    def test_organize_one_moves_and_generates_strm(self):
        provider = FakeProvider()
        provider.add_file("/转存/某剧", "某剧.S01E01.mkv", size=1000)
        service, strm, _ = _make_service(provider)
        result = service.organize_one(
            "/转存/某剧", "某剧.S01E01.mkv",
            "/媒体库/剧集/某剧/Season 1", "某剧.S01E01.mkv",
        )
        self.assertTrue(result["success"])
        self.assertEqual(
            result["target"], "/媒体库/剧集/某剧/Season 1/某剧.S01E01.mkv"
        )
        self.assertEqual(
            strm.calls,
            [("/媒体库/剧集/某剧/Season 1", "某剧.S01E01.mkv")],
        )

    def test_organize_one_missing_file(self):
        provider = FakeProvider()
        provider.mkdir("/转存/某剧")
        service, _, _ = _make_service(provider)
        result = service.organize_one(
            "/转存/某剧", "不存在.mkv", "/媒体库", "不存在.mkv"
        )
        self.assertFalse(result["success"])
        self.assertEqual(result["message"], "源文件已不存在")

    def test_organize_one_conflict_skip(self):
        provider = FakeProvider()
        provider.add_file("/转存/某剧", "某剧.S01E01.mkv", size=1000)
        provider.add_file(
            "/媒体库/剧集/某剧/Season 1", "某剧.S01E01.mkv", size=1000
        )
        service, strm, _ = _make_service(provider)
        result = service.organize_one(
            "/转存/某剧", "某剧.S01E01.mkv",
            "/媒体库/剧集/某剧/Season 1", "某剧.S01E01.mkv",
        )
        self.assertFalse(result["success"])
        self.assertTrue(result["skipped"])
        self.assertTrue(provider.exists("/转存/某剧/某剧.S01E01.mkv"))
        self.assertEqual(strm.calls, [])

    def test_cleanup_empty_dirs(self):
        provider = FakeProvider()
        provider.mkdir("/转存/空目录A")
        provider.mkdir("/转存/空目录B/空子目录")
        provider.add_file("/转存/有文件", "x.mkv", size=10)
        service, _, _ = _make_service(provider)
        result = service.cleanup_empty_dirs("/转存")
        self.assertTrue(result["success"])
        self.assertEqual(result["data"]["removed"], 3)
        self.assertIsNone(provider.names("/转存/空目录A"))
        self.assertIsNone(provider.names("/转存/空目录B"))
        self.assertIsNotNone(provider.names("/转存/有文件"))

    def test_cleanup_rejects_root(self):
        provider = FakeProvider()
        service, _, _ = _make_service(provider)
        self.assertFalse(service.cleanup_empty_dirs("/")[ "success"])


class TestStatusStopHistoryAndRecognize(unittest.TestCase):
    def test_status_settings_defaults(self):
        provider = FakeProvider()
        service, _, _ = _make_service(provider)
        settings = service.status()["data"]["settings"]
        self.assertEqual(settings["max_files"], 500)
        self.assertEqual(settings["max_depth"], 8)
        self.assertEqual(settings["max_groups"], 500)
        self.assertEqual(settings["max_dirs"], 1000)
        self.assertEqual(settings["batch_size"], 100)
        self.assertEqual(settings["conflict_policy"], "skip")
        self.assertTrue(settings["incremental_enabled"])
        self.assertTrue(settings["generate_strm"])
        self.assertEqual(service.status()["data"]["phase"], "idle")

    def test_stop_cancels_scan(self):
        provider = FakeProvider()
        _seed_basic_tree(provider)
        provider.sleep_on_list = 0.3
        service, _, _ = _make_service(provider)
        service.start_scan(source_path="/转存", trigger="手动")
        result = service.stop()
        self.assertTrue(result["success"])
        self.assertEqual(
            _wait_phase(service, {"cancelled", "failed", "ready", "done"}),
            "cancelled",
        )

    def test_execute_requires_ready(self):
        provider = FakeProvider()
        service, _, _ = _make_service(provider)
        result = service.execute()
        self.assertFalse(result["success"])
        self.assertEqual(result["message"], "请先完成扫描预览")

    def test_strm_switch_off_skips_generation(self):
        provider = FakeProvider()
        _seed_basic_tree(provider)
        service, strm, _ = _make_service(
            provider, config={"organize_generate_strm": False}
        )
        service.start_scan(source_path="/转存", auto_execute=True)
        self.assertEqual(
            _wait_phase(service, {"done", "failed", "cancelled"}), "done"
        )
        self.assertEqual(strm.calls, [])
        self.assertEqual(service.status()["data"]["stats"]["done"], 4)

    def test_recognize_package_uses_media_resolve(self):
        plan_mod = MODS["plan"]
        recognize_mod = MODS["recognize"]
        entry = plan_mod.OrganizeEntry(
            file_id="1", name="某剧.S01E01.mkv", size=1000,
            parent_path="/转存/某剧", is_video=True,
        )
        package = plan_mod.PackagePlan(
            key="某剧", pack_name="某剧", source_dirs=["/转存/某剧"],
            videos=[plan_mod.VideoCandidate(entry=entry, season=1, episode=1)],
            duplicates=[], ignored=[], is_tv=True,
        )
        recognizer = FakeRecognizer()
        media = recognize_mod.recognize_package(
            package, recognizer=recognizer, chain=object()
        )
        self.assertEqual(media.title, "某剧")
        self.assertEqual(media.tmdb_id, 123456)
        key, title, season, episode, mtype = recognizer.calls[0]
        self.assertEqual(title, "某剧")
        self.assertEqual(season, 1)
        self.assertEqual(episode, 1)
        self.assertEqual(key[0], "organize")

    def test_recognize_package_unmatched_returns_none(self):
        plan_mod = MODS["plan"]
        recognize_mod = MODS["recognize"]
        entry = plan_mod.OrganizeEntry(
            file_id="1", name="无法识别的剧.S01E01.mkv", size=1000,
            parent_path="/转存/无法识别的剧", is_video=True,
        )
        package = plan_mod.PackagePlan(
            key="无法识别的剧", pack_name="无法识别的剧",
            source_dirs=["/转存/无法识别的剧"],
            videos=[plan_mod.VideoCandidate(entry=entry, season=1, episode=1)],
            duplicates=[], ignored=[], is_tv=True,
        )
        self.assertIsNone(
            recognize_mod.recognize_package(
                package, recognizer=FakeRecognizer(), chain=object()
            )
        )

    def test_plain_class_no_classmethod(self):
        self.assertEqual(OrganizeService.__bases__, (object,))
        for name in vars(OrganizeService):
            self.assertFalse(
                isinstance(vars(OrganizeService)[name], classmethod), name
            )
        # 包入口导出的是同一个类。
        self.assertIs(MODS["__init__"].OrganizeService, OrganizeService)
        self.assertIs(MODS["__init__"].TargetFile, TargetFile)


if __name__ == "__main__":
    unittest.main()
