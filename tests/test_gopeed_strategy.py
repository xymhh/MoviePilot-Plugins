"""Gopeed 第 3 步：GopeedDownloadService 单测（假客户端，不走真实网络）。

覆盖任务书第 3 步与 R1.1/R2.3/R3.1/R3.2/R3.3：
多分享选集（4K 1-8 + 1080P 9-12）、真实分享形态（目录带剧名季号、
文件只有集号）、建任务后 meta 失配 fail fast、扩展失败回落直链、
直链失败直接抛错（不回落内置）、失败清理与幂等、kill switch、
401 不重试、空解析重试、Downloader 协议（resolve/download）。
"""

import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

from plugin_env import ensure_package, load_module, register_mock

current_dir = os.path.dirname(os.path.abspath(__file__))
project_root = os.path.dirname(current_dir)
plugins_v2_path = os.path.join(project_root, "plugins.v3")
if plugins_v2_path not in sys.path:
    sys.path.insert(0, plugins_v2_path)

MOCK_LOGGER = MagicMock()
register_mock("app.log", logger=MOCK_LOGGER)

ensure_package("cloudsubscribex")
ensure_package("cloudsubscribex.domain")
ensure_package("cloudsubscribex.downloader")
ensure_package("cloudsubscribex.downloader.gopeed")

service_module = load_module(
    "cloudsubscribex.downloader.gopeed.service",
    "plugins.v3/cloudsubscribex/downloader/gopeed/service.py",
)
protocol_module = load_module(
    "cloudsubscribex.domain.gopeed",
    "plugins.v3/cloudsubscribex/domain/gopeed.py",
)
base_module = load_module(
    "cloudsubscribex.downloader.base",
    "plugins.v3/cloudsubscribex/downloader/base.py",
)

GopeedDownloadService = service_module.GopeedDownloadService
GopeedKillSwitch = service_module.GopeedKillSwitch
# 异常类必须取 service 模块里的那份（它从 .client 导入），与服务实际
# 抛出的类对象同一份，assertRaises 才能接住；测试文件自己另加载
# client.py 会得到第二个类对象。
GopeedError = service_module.GopeedError
GopeedStopped = service_module.GopeedStopped
GopeedClientProtocol = protocol_module.GopeedClientProtocol
Downloader = base_module.Downloader


def _rfile(name, size, fid="", path=""):
    """按 2.0.0 实测形状造一个 resolve 文件项（已归一化形态）。"""
    return {
        "name": name,
        "size": size,
        "path": path,
        "ctime": 1700000000,
        "req": {
            "url": f"https://direct.example/{fid or name}",
            "extra": {"header": {"Referer": "https://pan.quark.cn/"}},
            "labels": {"fid": fid, "type": "file"},
            "rawUrl": "https://pan.quark.cn/s/abc",
            "skipVerifyCert": False,
        },
        "file_id": fid,
        "id": fid,
    }


def _share_files(names_sizes, path=""):
    return [
        _rfile(name, size, fid=f"fid-{idx}", path=path)
        for idx, (name, size) in enumerate(names_sizes)
    ]


class FakeGopeedClient:
    """假 Gopeed 客户端：按 2.0.0 形状返回数据；落盘写真实文件。"""

    def __init__(
        self, shares, direct_sizes=None, share_names=None, path_map=None
    ):
        # shares: {share_url: [file, ...]}（已归一化形态）
        self.shares = dict(shares or {})
        self.direct_sizes = dict(direct_sizes or {})
        # 直链任务（生产路径）用 resolve 出的 req.url；测试未显式给
        # direct_sizes 时，从分享文件清单补上真实大小。
        for _files in self.shares.values():
            for _item in _files:
                _url = ((_item.get("req") or {}).get("url") or "")
                if _url and _url not in self.direct_sizes:
                    self.direct_sizes[_url] = int(_item.get("size") or 0)
        self.share_names = dict(share_names or {})
        # path_map: {Gopeed 侧根: MP 侧根}——模拟 bind mount：假客户端
        # 收到 Gopeed 路径建任务，落盘时写到对应的 MP 路径。
        self.path_map = dict(path_map or {})
        self.resolve_calls = []
        self.create_share_calls = []
        self.create_direct_calls = []
        self.deleted = []
        self.resolve_empty_first = 0
        self.resolve_raises = None
        self.create_share_raises = None
        self.create_direct_raises = None
        self.wait_raises = None
        self.land = True
        self.meta_override_fn = None
        self._counter = 0
        self._lock = threading.Lock()
        self._tasks = {}

    def _next_task_id(self):
        with self._lock:
            self._counter += 1
            return f"task-{self._counter}"

    def resolve(self, url):
        self.resolve_calls.append(url)
        if self.resolve_raises is not None:
            raise self.resolve_raises
        if self.resolve_empty_first > 0:
            self.resolve_empty_first -= 1
            return {"files": []}
        files = self.shares.get(str(url or ""), [])
        total = sum(int(item.get("size") or 0) for item in files)
        name = self.share_names.get(str(url or ""), "share-root")
        return {"name": name, "size": total, "files": list(files)}

    def create_task_by_share(self, share_url, path="", name="",
                             select_files=None, connections=0):
        task_id = self._next_task_id()
        self.create_share_calls.append({
            "task_id": task_id, "share_url": share_url, "path": path,
            "name": name, "select_files": list(select_files or []),
            "connections": connections,
        })
        if self.create_share_raises is not None:
            raise self.create_share_raises
        self._tasks[task_id] = {
            "kind": "share", "share_url": share_url, "path": path,
            "name": name, "select_files": list(select_files or []),
        }
        return task_id

    def create_task(self, url, headers=None, path="", name="",
                    select_files=None, connections=0, labels=None):
        task_id = self._next_task_id()
        self.create_direct_calls.append({
            "task_id": task_id, "url": url, "headers": dict(headers or {}),
            "path": path, "name": name, "connections": connections,
            "labels": dict(labels or {}),
        })
        if self.create_direct_raises is not None:
            raise self.create_direct_raises
        self._tasks[task_id] = {
            "kind": "direct", "url": url, "path": path, "name": name,
            "labels": dict(labels or {}),
        }
        return task_id

    def get_task(self, task_id):
        record = self._tasks.get(task_id, {})
        if record.get("kind") == "share":
            files = list(self.shares.get(record["share_url"], []))
            if self.meta_override_fn is not None:
                files = self.meta_override_fn(task_id, files)
            total = sum(int(item.get("size") or 0) for item in files)
            return {"status": "done", "progress": {"downloaded": total},
                    "meta": {"res": {"size": total, "files": files}}}
        size = self.direct_sizes.get(record.get("url"), 0)
        return {"status": "done", "progress": {"downloaded": size},
                "meta": {"res": {"name": record.get("name"), "size": size}}}

    def wait_until_done(self, task_id, poll_interval=1.0, timeout=None,
                        progress_callback=None, stop_requested=None):
        if self.wait_raises is not None:
            raise self.wait_raises
        if stop_requested and stop_requested():
            raise GopeedStopped("下载已停止")
        record = self._tasks.get(task_id, {})
        size = 0
        if record.get("kind") == "share":
            files = self.shares.get(record["share_url"], [])
            indices = record.get("select_files") or []
            if indices:
                size = int(files[indices[0]].get("size") or 0)
        else:
            size = int(self.direct_sizes.get(record.get("url"), 0))
        if self.land:
            # bind mount 模拟：Gopeed 侧路径按映射写到 MP 侧路径。
            raw_path = str(record.get("path") or "")
            mapped = raw_path
            for gopeed_root, mp_root in self.path_map.items():
                g = str(gopeed_root).rstrip("/")
                if mapped == g:
                    mapped = str(mp_root)
                    break
                if mapped.startswith(g + "/"):
                    mapped = str(mp_root) + mapped[len(g):]
                    break
            target = Path(mapped) / record["name"]
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(b"\0" * size)
        if progress_callback is not None:
            progress_callback(size, size)
        return {"status": "done", "progress": {"downloaded": size},
                "meta": {"res": {"size": size}}}

    def delete_task(self, task_id, force=False):
        self.deleted.append(task_id)
        self._tasks.pop(task_id, None)

    def pause_task(self, task_id):
        return None

    def list_tasks(self):
        return []

    def info(self):
        return {"code": 0, "data": {"version": "2.0.0"}}


class FakeClock:
    """可手动拨动的假时钟（kill switch 窗口测试用）。"""

    def __init__(self):
        self.now_value = 1000.0

    def now(self):
        return self.now_value

    def advance(self, seconds):
        self.now_value += float(seconds)


class GopeedStrategyTests(unittest.TestCase):
    def _service(self, client, **kwargs):
        kwargs.setdefault("download_dir", "/downloads")
        kwargs.setdefault("sleep_fn", lambda seconds: None)
        return GopeedDownloadService(client, **kwargs)

    def _dest(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        return Path(tmp.name)

    def test_multi_share_4k_first_8_plus_1080p_last_4(self):
        """4K 1-8 + 1080P 9-12：只下选中的 12 个文件，各回各分享取序号。"""
        share_4k = "https://pan.quark.cn/s/aaaa"
        share_1080p = "https://pan.quark.cn/s/bbbb"
        files_4k = _share_files(
            [(f"测试剧 S01E{ep:02d} 2160p WEB-DL.mkv", 800)
             for ep in range(1, 9)]
        )
        files_1080p = _share_files(
            [(f"测试剧 S01E{ep:02d} 1080p WEB-DL.mkv", 400)
             for ep in range(1, 13)]
        )
        client = FakeGopeedClient({
            share_4k: files_4k, share_1080p: files_1080p,
        })
        service = self._service(client)
        dest = self._dest()
        result = service.download_shares(
            [share_4k, share_1080p], dest_dir=str(dest), tmdbid=12345,
        )
        landed_names = sorted(Path(path).name for path in result["landed"])
        self.assertEqual(len(landed_names), 12)
        for ep in range(1, 9):
            self.assertIn(f"测试剧 S01E{ep:02d} 2160p WEB-DL.mkv", landed_names)
        for ep in range(9, 13):
            self.assertIn(f"测试剧 S01E{ep:02d} 1080p WEB-DL.mkv", landed_names)
        self.assertEqual(result["unrecognized"], [])
        self.assertEqual(result["specials"], [])
        # 2026-12-09：扩展任务改为“resolve 直链 + create_task”，
        # selectFiles 不再进 Gopeed；每个选中文件一个直链任务。
        expected_urls = {
            files_4k[idx]["req"]["url"] for idx in range(8)
        } | {
            files_1080p[idx]["req"]["url"] for idx in range(8, 12)
        }
        self.assertEqual(
            {call["url"] for call in client.create_direct_calls},
            expected_urls,
        )
        self.assertEqual(len(client.create_direct_calls), 12)
        self.assertEqual(client.create_share_calls, [])

    def test_real_share_shape_dir_context(self):
        """真实分享形态：目录带剧名季号、文件只有集号 → 7 集全选中。"""
        share = "https://pan.quark.cn/s/5d092c87fddd"
        files = _share_files(
            [(f"{ep}.mp4", 100 + ep) for ep in range(1, 8)],
            path="21806-极恶老大 S2",
        )
        client = FakeGopeedClient({share: files})
        service = self._service(client)
        dest = self._dest()
        result = service.download_shares(
            [share], dest_dir=str(dest), tmdbid=223911,
        )
        self.assertEqual(len(result["landed"]), 7)
        self.assertEqual(
            sorted(Path(path).name for path in result["landed"]),
            [f"{ep}.mp4" for ep in range(1, 8)],
        )
        self.assertEqual(result["unrecognized"], [])
        # 第 3 步落盘用原始文件名，改名是第 4 步的事。
        for path in result["landed"]:
            self.assertTrue(Path(path).is_file())

    def test_r1_1_meta_mismatch_falls_back_to_direct_link(self):
        """建任务后 meta 失配 → 扩展任务删掉，直链（同一文件的 req.url）接手。

        失配的意思是扩展重解析的顺序变了，序号对应的文件已不是选中的
        那个：扩展任务必须删掉、绝不下错文件；直链直接指选中的文件，
        可以接手。直链 meta 也对不上时才抛错（见下一条）。
        """
        share = "https://pan.quark.cn/s/aaaa"
        files = _share_files([("测试剧 S01E01.mkv", 100)])
        client = FakeGopeedClient(
            {share: files},
            direct_sizes={files[0]["req"]["url"]: 100},
        )

        def _tamper(task_id, meta_files):
            tampered = [dict(item) for item in meta_files]
            tampered[0]["name"] = "错的.mkv"
            return tampered

        client.meta_override_fn = _tamper
        service = self._service(client)
        dest = self._dest()
        result = service.download_shares([share], dest_dir=str(dest), tmdbid=1)
        self.assertEqual(len(result["landed"]), 1)
        self.assertTrue(Path(result["landed"][0]).is_file())
        self.assertIn("task-1", client.deleted)
        self.assertEqual(len(client.create_direct_calls), 1)
        self.assertEqual(
            client.create_direct_calls[0]["url"], files[0]["req"]["url"]
        )

    def test_r1_1_meta_mismatch_without_direct_link_fails_fast(self):
        """meta 失配且无直链可用 → fail fast、删任务、不落盘。"""
        share = "https://pan.quark.cn/s/aaaa"
        files = _share_files([("测试剧 S01E01.mkv", 100)])
        files[0]["req"] = {}
        client = FakeGopeedClient({share: files})

        def _tamper(task_id, meta_files):
            tampered = [dict(item) for item in meta_files]
            tampered[0]["name"] = "错的.mkv"
            return tampered

        client.meta_override_fn = _tamper
        service = self._service(client)
        dest = self._dest()
        with self.assertRaises(GopeedError) as context:
            service.download_shares([share], dest_dir=str(dest), tmdbid=1)
        self.assertIn("失配", str(context.exception))
        self.assertEqual(client.deleted, ["task-1"])
        self.assertEqual(client.create_direct_calls, [])
        self.assertFalse((dest / "测试剧 S01E01.mkv").exists())

    def test_extension_failure_falls_back_to_direct_link(self):
        """扩展建任务失败（terminal）→ 直链 Gopeed 一次，不碰内置。"""
        share = "https://pan.quark.cn/s/aaaa"
        files = _share_files([("测试剧 S01E01.mkv", 100)])
        direct_url = files[0]["req"]["url"]
        client = FakeGopeedClient(
            {share: files}, direct_sizes={direct_url: 100},
        )
        client.create_share_raises = GopeedError("Gopeed 返回错误码：20001")
        service = self._service(client)
        dest = self._dest()
        result = service.download_shares([share], dest_dir=str(dest), tmdbid=1)
        self.assertEqual(len(result["landed"]), 1)
        self.assertTrue(Path(result["landed"][0]).is_file())
        self.assertEqual(len(client.create_direct_calls), 1)
        self.assertEqual(client.create_direct_calls[0]["url"], direct_url)

    def test_direct_task_is_primary_and_carries_labels(self):
        """2026-12-09 真机定性：Gopeed 2.0 建分享任务只会下分享页 HTML
        （.ehtml 11861B），扩展的 onResolve 不会作用于任务。改为用
        resolve 出的直链建任务，并把 labels（含 fid）带过去，扩展
        onStart 才能在直链过期时刷新。"""
        share = "https://pan.quark.cn/s/aaaa"
        files = _share_files([("测试剧 S01E01.mkv", 100)])
        direct_url = files[0]["req"]["url"]
        labels = dict(files[0]["req"]["labels"])
        client = FakeGopeedClient(
            {share: files}, direct_sizes={direct_url: 100},
        )
        service = self._service(client)
        dest = self._dest()
        service.download_shares([share], dest_dir=str(dest), tmdbid=1)
        self.assertEqual(client.create_share_calls, [])
        self.assertEqual(len(client.create_direct_calls), 1)
        self.assertEqual(client.create_direct_calls[0]["url"], direct_url)
        self.assertEqual(client.create_direct_calls[0]["labels"], labels)

    def test_direct_failure_raises_without_builtin_fallback(self):
        """直链也失败 → 直接抛错，不再回落、不重试（terminal）。"""
        share = "https://pan.quark.cn/s/aaaa"
        files = _share_files([("测试剧 S01E01.mkv", 100)])
        client = FakeGopeedClient({share: files})
        client.create_share_raises = GopeedError("Gopeed 返回错误码：20001")
        client.create_direct_raises = GopeedError("Gopeed 返回错误码：20002")
        service = self._service(client)
        dest = self._dest()
        with self.assertRaises(GopeedError):
            service.download_shares([share], dest_dir=str(dest), tmdbid=1)
        self.assertEqual(len(client.create_direct_calls), 1)
        self.assertEqual(len(client.create_direct_calls), 1)
        self.assertFalse((dest / "测试剧 S01E01.mkv").exists())

    def test_cleanup_on_task_error_removes_task_and_partial(self):
        """任务 error → 删 Gopeed 任务记录，清半成品与 .bin。

        任务 error 属扩展失败，会走一次直链回落（直链的等候同样失败）；
        两次尝试的任务记录都要删，半成品与 .bin 都要清。
        """
        share = "https://pan.quark.cn/s/aaaa"
        files = _share_files([("测试剧 S01E01.mkv", 100)])
        client = FakeGopeedClient(
            {share: files},
            direct_sizes={files[0]["req"]["url"]: 100},
        )
        client.wait_raises = GopeedError(
            "Gopeed 任务未完成：status=error，task_id=task-1"
        )
        service = self._service(client)
        dest = self._dest()
        (dest / "测试剧 S01E01.mkv").write_bytes(b"\0" * 10)
        (dest / "测试剧 S01E01.mkv.bin").write_bytes(b"\0" * 5)
        with self.assertRaises(GopeedError):
            service.download_shares([share], dest_dir=str(dest), tmdbid=1)
        self.assertIn("task-1", client.deleted)
        self.assertFalse((dest / "测试剧 S01E01.mkv").exists())
        self.assertFalse((dest / "测试剧 S01E01.mkv.bin").exists())

    def test_idempotency_second_call_reuses_landed_files(self):
        """同一批分享跑两次：第二次不建新任务，直接复用已落盘文件。"""
        share = "https://pan.quark.cn/s/aaaa"
        files = _share_files([("测试剧 S01E01.mkv", 100)])
        client = FakeGopeedClient({share: files})
        service = self._service(client)
        dest = self._dest()
        first = service.download_shares([share], dest_dir=str(dest), tmdbid=1)
        created_after_first = len(client.create_direct_calls)
        self.assertEqual(created_after_first, 1)
        second = service.download_shares([share], dest_dir=str(dest), tmdbid=1)
        self.assertEqual(len(client.create_direct_calls), created_after_first)
        self.assertEqual(first["landed"], second["landed"])

    def test_kill_switch_trips_after_transient_failures(self):
        """连续 transient 不可用满 3 次且跨满窗口 → 跳闸，后续直接失败。"""
        share = "https://pan.quark.cn/s/aaaa"
        client = FakeGopeedClient({share: []})
        client.resolve_raises = GopeedError("连接 Gopeed 超时")
        clock = FakeClock()
        notified = []
        service = self._service(
            client,
            time_fn=clock.now,
            kill_switch_trips=3,
            kill_switch_window_seconds=60,
            kill_switch_cooldown_seconds=3600,
            on_kill_switch=notified.append,
        )
        dest = self._dest()
        for _ in range(2):
            with self.assertRaises(GopeedError):
                service.download_shares([share], dest_dir=str(dest), tmdbid=1)
        self.assertEqual(notified, [])
        clock.advance(61)
        with self.assertRaises(GopeedError):
            service.download_shares([share], dest_dir=str(dest), tmdbid=1)
        self.assertEqual(len(notified), 1)
        self.assertIn("跳闸", notified[0])
        resolved_before = len(client.resolve_calls)
        with self.assertRaises(GopeedKillSwitch):
            service.download_shares([share], dest_dir=str(dest), tmdbid=1)
        self.assertEqual(len(client.resolve_calls), resolved_before)
        self.assertEqual(len(notified), 1)

    def test_auth_error_does_not_retry_or_trip(self):
        """401 鉴权失败：不重试、不跳闸，每次都原样报 401。"""
        share = "https://pan.quark.cn/s/aaaa"
        client = FakeGopeedClient({share: []})
        client.resolve_raises = GopeedError(
            "Gopeed 鉴权失败（HTTP 401），请检查接口令牌"
        )
        service = self._service(client)
        dest = self._dest()
        for _ in range(2):
            with self.assertRaises(GopeedError) as context:
                service.download_shares([share], dest_dir=str(dest), tmdbid=1)
            self.assertIn("401", str(context.exception))
        self.assertEqual(len(client.resolve_calls), 2)

    def test_resolve_empty_then_succeeds(self):
        """空解析结果当 transient：重试两次后成功。"""
        share = "https://pan.quark.cn/s/aaaa"
        files = _share_files([("测试剧 S01E01.mkv", 100)])
        client = FakeGopeedClient({share: files})
        client.resolve_empty_first = 2
        service = self._service(client)
        dest = self._dest()
        result = service.download_shares([share], dest_dir=str(dest), tmdbid=1)
        self.assertEqual(len(result["landed"]), 1)
        self.assertEqual(len(client.resolve_calls), 3)

    def test_downloader_protocol_resolve_and_download(self):
        """Downloader 协议：resolve 拿首文件信息，download 按名落盘。"""
        share = "https://pan.quark.cn/s/aaaa"
        files = _share_files([("测试剧 S01E01.mkv", 100)])
        client = FakeGopeedClient({share: files})
        service = self._service(client)
        self.assertIsInstance(service, Downloader)
        self.assertIsInstance(client, GopeedClientProtocol)
        dest = self._dest()
        info = service.resolve(share)
        self.assertEqual(info["name"], "测试剧 S01E01.mkv")
        self.assertEqual(info["id"], "fid-0")
        self.assertEqual(info["gopeed_share_url"], share)
        self.assertEqual(info["gopeed_index"], 0)
        info = dict(info)
        info["name"] = "目标名 S01E01.mkv"
        landed = service.download(info, str(dest))
        self.assertEqual(landed, str(dest / "目标名 S01E01.mkv"))
        self.assertEqual((dest / "目标名 S01E01.mkv").stat().st_size, 100)
        # 交接契约（第 4 步）：返回路径的父目录 + 文件名，就是
        # transfer_engine 记进 result_local_path 再交给
        # trigger_mp_organize 的那一对；落盘名 = 任务的目标名，下载器
        # 不另改名（协议入口的改名在任务侧已算好）。
        self.assertEqual(Path(landed).parent, dest)
        self.assertEqual(Path(landed).name, info["name"])

    def test_download_rejects_info_without_share_context(self):
        """没经本下载器 resolve 的 file_info 无法下载（缺分享上下文）。"""
        client = FakeGopeedClient({})
        service = self._service(client)
        dest = self._dest()
        with self.assertRaises(GopeedError):
            service.download(
                {"name": "x.mkv", "id": "abc", "size": 100}, str(dest)
            )
        self.assertEqual(client.create_direct_calls, [])

    def test_download_accepts_production_file_info(self):
        """生产 file_info（订阅流 CloudFile）：带分享链接时按名 + 大小匹配下载。

        阻断 1 的另一半：_run_downloader_source 直接把订阅流的
        file_info 交给 download()，以前因没有 gopeed_* 字段直接抛错，
        开关打开也下不了；现在用 info["url"] 现解析一次并匹配。
        """
        share = "https://pan.quark.cn/s/aaaa"
        files = _share_files([
            ("测试剧 S01E01.mkv", 100), ("测试剧 S01E02.mkv", 200),
        ])
        client = FakeGopeedClient({share: files})
        service = self._service(client)
        dest = self._dest()
        landed = service.download(
            {
                "id": "fid-1", "name": "测试剧 S01E02.mkv", "size": 200,
                "url": share,
            },
            str(dest),
        )
        self.assertEqual(landed, str(dest / "测试剧 S01E02.mkv"))
        self.assertEqual((dest / "测试剧 S01E02.mkv").stat().st_size, 200)

    def test_download_production_file_info_mismatch_fails_fast(self):
        """生产 file_info 名称 / 大小对不上分享内容时 fail fast，不猜序号。"""
        share = "https://pan.quark.cn/s/aaaa"
        files = _share_files([("测试剧 S01E01.mkv", 100)])
        client = FakeGopeedClient({share: files})
        service = self._service(client)
        dest = self._dest()
        with self.assertRaises(GopeedError) as context:
            service.download(
                {
                    "id": "fid-9", "name": "测试剧 S01E09.mkv", "size": 900,
                    "url": share,
                },
                str(dest),
            )
        self.assertIn("分享里找不到该文件", str(context.exception))
        self.assertEqual(client.create_direct_calls, [])

    def test_download_production_mismatch_says_space_full_when_skipped(self):
        """扩展因空间满跳过大文件时：分享名带“（因空间满已跳过1个大文件）”，
        报错必须直接说空间不足、文件被跳过，而不是“分享里找不到该文件”
        ——否则日志与用户在分享里看到的文件自相矛盾
        （2026-12-09 丢失的圣诞礼物，17G 文件被跳过只剩 .nfo）。"""
        share = "https://pan.quark.cn/s/316ad796423e"
        files = _share_files([
            ("The Man with the Bag (2026) - 2160p WEB-DL HDR10 H265 DDP 5.1 Atmos.nfo", 17098)
        ])
        client = FakeGopeedClient(
            {share: files},
            share_names={share: "丢失的圣诞礼物 (2026) (因空间满已跳过1个大文件)"},
        )
        service = self._service(client)
        dest = self._dest()
        with self.assertRaises(GopeedError) as context:
            service.download(
                {
                    "id": "fid-1",
                    "name": "The Man with the Bag (2026) - 2160p WEB-DL HDR10 H265 DDP 5.1 Atmos.mkv",
                    "size": 17132917038,
                    "url": share,
                },
                str(dest),
            )
        self.assertIn("空间不足", str(context.exception))
        self.assertIn("跳过", str(context.exception))
        self.assertEqual(client.create_direct_calls, [])

    def test_gopeed_path_helper_translates_mp_root_to_gopeed_root(self):
        """_gopeed_path：MP 根 → Gopeed 根，前缀替换一次；根外原样返回。"""
        service = self._service(
            FakeGopeedClient({}),
            download_dir="/downloads",
            gopeed_download_dir="/app/Downloads",
        )
        self.assertEqual(service._gopeed_path("/downloads"), "/app/Downloads")
        self.assertEqual(
            service._gopeed_path("/downloads/sub/dir"),
            "/app/Downloads/sub/dir",
        )
        self.assertEqual(service._gopeed_path("/other/dir"), "/other/dir")

    def test_gopeed_path_helper_no_translation_when_empty_or_same_root(self):
        """gopeed_download_dir 为空或与 MP 根相同 → 不翻译（向后兼容）。"""
        plain = self._service(FakeGopeedClient({}), download_dir="/downloads")
        self.assertEqual(plain._gopeed_path("/downloads"), "/downloads")
        same = self._service(
            FakeGopeedClient({}),
            download_dir="/downloads",
            gopeed_download_dir="/downloads",
        )
        self.assertEqual(same._gopeed_path("/downloads/sub"), "/downloads/sub")

    def test_download_translates_task_path_but_keeps_mp_landed_path(self):
        """download()：建任务 path 用 Gopeed 路径，落盘/返回仍用 MP 路径。
        假客户端的 path_map 模拟 bind mount：Gopeed 写 /app/Downloads，
        文件出现在 MP 的 /downloads 下。"""
        share = "https://pan.quark.cn/s/aaaa"
        files = _share_files([("测试剧 S01E01.mkv", 100)])
        mp_root = self._dest()
        client = FakeGopeedClient(
            {share: files},
            path_map={"/app/Downloads": str(mp_root)},
        )
        service = self._service(
            client,
            download_dir=str(mp_root),
            gopeed_download_dir="/app/Downloads",
        )
        landed = service.download(
            {
                "id": "fid-0", "name": "测试剧 S01E01.mkv", "size": 100,
                "url": share,
            },
            str(mp_root),
        )
        self.assertEqual(len(client.create_direct_calls), 1)
        self.assertEqual(client.create_direct_calls[0]["path"], "/app/Downloads")
        self.assertEqual(landed, str(mp_root / "测试剧 S01E01.mkv"))
        self.assertTrue(Path(landed).is_file())

    def test_download_subdir_translated_by_prefix_once(self):
        """子目录只替换一次前缀：MP 子目录 → Gopeed 子目录，落盘仍在 MP 侧。"""
        share = "https://pan.quark.cn/s/aaaa"
        files = _share_files([("测试剧 S01E01.mkv", 100)])
        mp_root = self._dest()
        mp_sub = mp_root / "sub"
        client = FakeGopeedClient(
            {share: files},
            path_map={"/app/Downloads": str(mp_root)},
        )
        service = self._service(
            client,
            download_dir=str(mp_root),
            gopeed_download_dir="/app/Downloads",
        )
        landed = service.download(
            {
                "id": "fid-0", "name": "测试剧 S01E01.mkv", "size": 100,
                "url": share,
            },
            str(mp_sub),
        )
        self.assertEqual(
            client.create_direct_calls[0]["path"], "/app/Downloads/sub"
        )
        self.assertEqual(landed, str(mp_sub / "测试剧 S01E01.mkv"))
        self.assertTrue(Path(landed).is_file())

    def test_download_shares_translates_task_path_and_keeps_mp_landed(self):
        """download_shares()：扩展分支建任务 path 用 Gopeed 路径，
        landed 仍是 MP 路径。"""
        share = "https://pan.quark.cn/s/aaaa"
        files = _share_files([("测试剧 S01E01.mkv", 100)])
        mp_root = self._dest()
        client = FakeGopeedClient(
            {share: files},
            path_map={"/app/Downloads": str(mp_root)},
        )
        service = self._service(
            client,
            download_dir=str(mp_root),
            gopeed_download_dir="/app/Downloads",
        )
        result = service.download_shares(
            [share], dest_dir=str(mp_root), tmdbid=1
        )
        self.assertEqual(len(client.create_direct_calls), 1)
        self.assertEqual(client.create_direct_calls[0]["path"], "/app/Downloads")
        self.assertEqual(len(result["landed"]), 1)
        self.assertTrue(str(result["landed"][0]).startswith(str(mp_root)))
        self.assertTrue(Path(result["landed"][0]).is_file())

    def test_direct_fallback_translates_task_path(self):
        """直链回落分支：create_task 的 path 同样翻译，landed 仍是 MP 路径。"""
        share = "https://pan.quark.cn/s/aaaa"
        files = _share_files([("测试剧 S01E01.mkv", 100)])
        direct_url = files[0]["req"]["url"]
        mp_root = self._dest()
        client = FakeGopeedClient(
            {share: files},
            direct_sizes={direct_url: 100},
            path_map={"/app/Downloads": str(mp_root)},
        )
        client.create_share_raises = GopeedError("Gopeed 返回错误码：20001")
        service = self._service(
            client,
            download_dir=str(mp_root),
            gopeed_download_dir="/app/Downloads",
        )
        result = service.download_shares(
            [share], dest_dir=str(mp_root), tmdbid=1
        )
        self.assertEqual(len(client.create_direct_calls), 1)
        self.assertEqual(client.create_direct_calls[0]["path"], "/app/Downloads")
        self.assertEqual(len(result["landed"]), 1)
        self.assertTrue(str(result["landed"][0]).startswith(str(mp_root)))

    def test_no_translation_when_gopeed_download_dir_empty(self):
        """兼容分支：gopeed_download_dir 为空 → 任务 path 仍等于 MP 路径。"""
        share = "https://pan.quark.cn/s/aaaa"
        files = _share_files([("测试剧 S01E01.mkv", 100)])
        mp_root = self._dest()
        client = FakeGopeedClient({share: files})
        service = self._service(client, download_dir=str(mp_root))
        landed = service.download(
            {
                "id": "fid-0", "name": "测试剧 S01E01.mkv", "size": 100,
                "url": share,
            },
            str(mp_root),
        )
        self.assertEqual(client.create_direct_calls[0]["path"], str(mp_root))
        self.assertEqual(landed, str(mp_root / "测试剧 S01E01.mkv"))

    def test_download_production_file_info_uses_orig_name(self):
        """本地消歧改名后：匹配用 orig_name，落盘用消歧后的 name。"""
        share = "https://pan.quark.cn/s/aaaa"
        files = _share_files([("测试剧 S01E01.mkv", 100)])
        client = FakeGopeedClient({share: files})
        service = self._service(client)
        dest = self._dest()
        landed = service.download(
            {
                "id": "fid-0",
                "name": "测试剧 S01E01 (abc12345).mkv",
                "orig_name": "测试剧 S01E01.mkv", "size": 100,
                "url": share,
            },
            str(dest),
        )
        self.assertEqual(
            landed, str(dest / "测试剧 S01E01 (abc12345).mkv")
        )

    def test_stop_requested_aborts(self):
        """stop_requested 为真时直接停，不建任务。"""
        share = "https://pan.quark.cn/s/aaaa"
        files = _share_files([("测试剧 S01E01.mkv", 100)])
        client = FakeGopeedClient({share: files})
        service = self._service(client)
        dest = self._dest()
        with self.assertRaises(GopeedStopped):
            service.download_shares(
                [share], dest_dir=str(dest), tmdbid=1,
                stop_requested=lambda: True,
            )
        self.assertEqual(client.create_direct_calls, [])

    def test_progress_callback_reports_aggregate(self):
        """进度回调汇总：最终 (total, total)，done 单调不减。"""
        share = "https://pan.quark.cn/s/aaaa"
        files = _share_files(
            [("测试剧 S01E01.mkv", 100), ("测试剧 S01E02.mkv", 200)]
        )
        client = FakeGopeedClient({share: files})
        service = self._service(client, max_concurrent_tasks=1)
        dest = self._dest()
        seen = []
        service.download_shares(
            [share], dest_dir=str(dest), tmdbid=1,
            progress_callback=lambda done, total: seen.append((done, total)),
        )
        self.assertTrue(seen)
        self.assertEqual(seen[-1], (300, 300))
        done_values = [done for done, _ in seen]
        self.assertEqual(done_values, sorted(done_values))

    def test_unrecognized_and_specials_listed(self):
        """未识别与特别篇进清单，不下载、不静默丢弃。"""
        share = "https://pan.quark.cn/s/aaaa"
        files = _share_files([
            ("测试剧 S01E01.mkv", 300),
            ("花絮.mp4", 50),
            ("测试剧 S00E01.mkv", 200),
        ])
        client = FakeGopeedClient({share: files})
        service = self._service(client)
        dest = self._dest()
        result = service.download_shares([share], dest_dir=str(dest), tmdbid=999)
        self.assertEqual(len(result["landed"]), 1)
        self.assertEqual(len(client.create_direct_calls), 1)
        self.assertEqual(len(result["unrecognized"]), 1)
        self.assertEqual(result["unrecognized"][0]["name"], "花絮.mp4")
        self.assertEqual(result["unrecognized"][0]["reason"], "no-episode")
        self.assertEqual(len(result["specials"]), 1)
        self.assertEqual(result["specials"][0]["name"], "测试剧 S00E01.mkv")
        self.assertEqual(result["specials"][0]["season"], 0)


    # -- 第 4 步：下载后改名 --

    def _renaming_service(self, client, namer=None, resolver=None):
        """带假解析器 / 假命名器的服务：解析器只取一次，命名器按模板拼名。"""
        calls = {"resolver": []}

        def _resolver(tmdbid, hint):
            calls["resolver"].append((tmdbid, hint))
            if resolver is not None:
                return resolver(tmdbid, hint)
            return SimpleNamespace(title="测试剧", year=2026, type="tv")

        def _namer(display_name, season, episode, mediainfo):
            if namer is not None:
                return namer(display_name, season, episode, mediainfo)
            return (
                f"{mediainfo.title} - "
                f"S{season:02d}E{episode:02d}.mkv"
            )

        service = self._service(
            client, mediainfo_resolver=_resolver, namer=_namer
        )
        return service, calls

    def test_rename_after_download_uses_standard_name(self):
        """下载后改名：落盘用标准名，返回路径也是标准名，原名文件不在了。"""
        share = "https://pan.quark.cn/s/aaaa"
        files = _share_files([("测试剧 S01E01.mkv", 100)])
        client = FakeGopeedClient({share: files})
        service, calls = self._renaming_service(client)
        dest = self._dest()
        result = service.download_shares([share], dest_dir=str(dest), tmdbid=1)
        self.assertEqual(result["landed"], [str(dest / "测试剧 - S01E01.mkv")])
        self.assertTrue((dest / "测试剧 - S01E01.mkv").is_file())
        self.assertFalse((dest / "测试剧 S01E01.mkv").exists())
        self.assertEqual(calls["resolver"], [(1, "tv")])

    def test_rename_skipped_when_namer_returns_none(self):
        """命名器算不出标准名 → 原名落盘，不抛错。"""
        share = "https://pan.quark.cn/s/aaaa"
        files = _share_files([("测试剧 S01E01.mkv", 100)])
        client = FakeGopeedClient({share: files})
        service, _ = self._renaming_service(
            client, namer=lambda *args: None
        )
        dest = self._dest()
        result = service.download_shares([share], dest_dir=str(dest), tmdbid=1)
        self.assertEqual(result["landed"], [str(dest / "测试剧 S01E01.mkv")])

    def test_rename_skipped_when_resolver_returns_none(self):
        """取不到 TMDB 信息 → 不改名，命名器一次也不调。"""
        share = "https://pan.quark.cn/s/aaaa"
        files = _share_files([("测试剧 S01E01.mkv", 100)])
        client = FakeGopeedClient({share: files})
        namer_calls = []
        service, _ = self._renaming_service(
            client,
            resolver=lambda *args: None,
            namer=lambda *args: namer_calls.append(args) or "不该算出的名.mkv",
        )
        dest = self._dest()
        result = service.download_shares([share], dest_dir=str(dest), tmdbid=1)
        self.assertEqual(result["landed"], [str(dest / "测试剧 S01E01.mkv")])
        self.assertEqual(namer_calls, [])

    def test_rename_collision_keeps_original(self):
        """标准名目标已存在（大小还对不上）→ 不覆盖，原名落盘。"""
        share = "https://pan.quark.cn/s/aaaa"
        files = _share_files([("测试剧 S01E01.mkv", 100)])
        client = FakeGopeedClient({share: files})
        service, _ = self._renaming_service(client)
        dest = self._dest()
        (dest / "测试剧 - S01E01.mkv").write_bytes(b"\0" * 5)
        result = service.download_shares([share], dest_dir=str(dest), tmdbid=1)
        self.assertEqual(result["landed"], [str(dest / "测试剧 S01E01.mkv")])
        self.assertEqual((dest / "测试剧 - S01E01.mkv").stat().st_size, 5)

    def test_rename_idempotent_second_call_reuses_renamed(self):
        """改名后重试：第二遍不再建任务，直接复用改名后的文件。"""
        share = "https://pan.quark.cn/s/aaaa"
        files = _share_files([("测试剧 S01E01.mkv", 100)])
        client = FakeGopeedClient({share: files})
        service, _ = self._renaming_service(client)
        dest = self._dest()
        first = service.download_shares([share], dest_dir=str(dest), tmdbid=1)
        calls_after_first = len(client.create_direct_calls)
        second = service.download_shares([share], dest_dir=str(dest), tmdbid=1)
        self.assertEqual(first["landed"], second["landed"])
        self.assertEqual(
            second["landed"], [str(dest / "测试剧 - S01E01.mkv")]
        )
        self.assertEqual(len(client.create_direct_calls), calls_after_first)


    def test_direct_task_does_not_send_empty_select_files(self):
        """直链任务不应下发空 selectFiles（Gopeed 真实 API 语义未验证）。"""
        share = "https://pan.quark.cn/s/aaaa"
        files = _share_files([("测试剧 S01E01.mkv", 100)])
        direct_url = files[0]["req"]["url"]
        client = FakeGopeedClient(
            {share: files}, direct_sizes={direct_url: 100},
        )
        service = self._service(client)
        dest = self._dest()
        service.download_shares([share], dest_dir=str(dest), tmdbid=1)
        self.assertEqual(len(client.create_direct_calls), 1)
        self.assertNotIn("select_files", client.create_direct_calls[0])


if __name__ == "__main__":
    unittest.main()
