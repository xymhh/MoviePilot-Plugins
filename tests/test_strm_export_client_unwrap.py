"""修复 A（dev.22）：增量 STRM 导出把 P115ClientManager 当 client 传。

根因：壳注入的 ``client_getter``（``bootstrap/service_init.py``）返回的是
``_drive_manager.get_client("115")``，即旧驱动的 ``P115ClientManager``
（``drive/p115/definition.py:create_client`` 建的那个），不是原始
``P115Client``。``strm/service.py::_client()`` 原样返回它，
``strm/export_tree.py::create_exporter`` 又优先取 getter 的值包进
``_ExportManager``，于是 ``P115StrmExport.export_directory_tree`` 拿到的
``manager.client`` 是 manager 本身；``p115client`` 的
``export_dir_start`` 里 ``P115Client(client)`` 迭代它就报
``'P115ClientManager' object is not iterable``（2026-12-09 16:39:16 真机
WARNING），增量每次都降级逐目录遍历。

本文件用 manager 形态的替身走真实导出路径：旧代码上复现该 TypeError；
修复后导出拿到的是原始 client，增量不再报这个 WARNING。
"""

import importlib.util
import logging
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from plugin_env import ensure_package, install_app_mocks, load_module

current_dir = os.path.dirname(os.path.abspath(__file__))
project_root = os.path.dirname(current_dir)
plugins_v2_path = os.path.join(project_root, "plugins.v3")

install_app_mocks("app.core", "app.core.config", "app.core.cache", "app.core.metainfo", "app.utils", "app.utils.http")
ensure_package("app")
ensure_package("app.log").logger = MagicMock()

package = ensure_package("cloudsubscribex")
package.__path__ = [os.path.join(plugins_v2_path, "cloudsubscribex")]
utils_package = ensure_package("cloudsubscribex.utils")
utils_package.__path__ = [os.path.join(plugins_v2_path, "cloudsubscribex", "utils")]
strm_package = ensure_package("cloudsubscribex.strm")
strm_package.__path__ = [os.path.join(plugins_v2_path, "cloudsubscribex", "strm")]

# 真实的新驱动限流器（只依赖标准库，直接按文件加载；复用 dev.21 用例做法）。
_ratelimit_name = "cloudsubscribex.driver.p115.ratelimit"
if _ratelimit_name not in sys.modules:
    _spec = importlib.util.spec_from_file_location(
        _ratelimit_name,
        os.path.join(
            plugins_v2_path, "cloudsubscribex", "driver", "p115", "ratelimit.py"
        ),
    )
    ratelimit_module = importlib.util.module_from_spec(_spec)
    sys.modules[_ratelimit_name] = ratelimit_module
    _spec.loader.exec_module(ratelimit_module)
else:
    ratelimit_module = sys.modules[_ratelimit_name]

DriveRateLimiter = ratelimit_module.DriveRateLimiter

export_module = load_module(
    "cloudsubscribex.strm.export_tree",
    "plugins.v3/cloudsubscribex/strm/export_tree.py",
)
service_module = load_module(
    "cloudsubscribex.strm.service",
    "plugins.v3/cloudsubscribex/strm/service.py",
)


class _FakeP115Client:
    """模拟真实 P115Client：只能用 cookie（str）构造；拿 manager 构造时
    像真包一样因不可迭代而报 TypeError。"""

    def __init__(self, cookies=None, **kwargs):
        if cookies is not None and not isinstance(cookies, (str, bytes)):
            raise TypeError(f"'{type(cookies).__name__}' object is not iterable")
        self.cookies = cookies

    def fs_files(self, payload):
        return {"state": True, "data": []}


class P115ClientManager:
    """模拟 drive/p115/client.py 的 P115ClientManager：``.client`` 是原始
    client，无 Cookie / 构造失败时为 None；本身不可迭代。"""

    def __init__(self, raw=None):
        self.client = raw
        self.rate_limiter = DriveRateLimiter(min_interval=0.001)


def _stub_export_dir(paths, seen):
    """桩 ``p115client.tool.export_dir``：按真实 ``export_dir_start`` 的
    形态行事——不是 P115Client 就 ``P115Client(client)`` 再跑。"""
    fake_export = types.ModuleType("p115client.tool.export_dir")

    def _start(client, file_ids=None, **kwargs):
        if not isinstance(client, _FakeP115Client):
            client = _FakeP115Client(client)  # manager → TypeError
        seen.append(client)
        return 42

    fake_export.export_dir_start = MagicMock(side_effect=_start)
    fake_export.export_dir_status = MagicMock(return_value={"file_id": 999})
    fake_export.export_dir_parse_iter = MagicMock(return_value=iter(paths))
    p115_client = types.ModuleType("p115client")
    p115_tool = types.ModuleType("p115client.tool")
    p115_client.__path__ = []
    p115_tool.__path__ = []
    p115_tool.export_dir = fake_export
    p115_client.tool = p115_tool
    return {
        "p115client": p115_client,
        "p115client.tool": p115_tool,
        "p115client.tool.export_dir": fake_export,
    }, fake_export


class _Generator:
    """按 cloud_dir + file_name 映射到本地 .strm 路径（复用 test_strm_export）。"""

    def __init__(self, local_root: Path):
        self.local_root = local_root
        self.written = []

    def local_path(self, local_root, cloud_root, cloud_dir, file_name):
        relative = cloud_dir[len(cloud_root):].strip("/")
        name = Path(file_name).stem + ".strm"
        return self.local_root / relative / name if relative else self.local_root / name

    def write(self, *, local_root, cloud_root, cloud_dir, file_name, template_values):
        path = self.local_path(local_root, cloud_root, cloud_dir, file_name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(template_values.get("pickcode", ""), encoding="utf-8")
        self.written.append((cloud_dir, file_name))
        return path, "content"

    def render(self, *, file_name, file_path, template_values):
        # 全量遍历（fallback）路径用 render 算内容再写盘。
        return template_values.get("pickcode", "")


class _Provider:
    """新驱动形态的 provider 替身：只给 resolve/list，目录项为 dict。"""

    def __init__(self, dirs=None, listings=None):
        self.dirs = dirs or {}
        self.listings = listings or {}

    def resolve_directory(self, path, create=False):
        cid = self.dirs.get(path)
        return SimpleNamespace(checked=cid is not None, directory_id=cid)

    def list_directory(self, cid):
        # listings 的值就是新驱动形态的原始 dict 列表（_entry_from_dict 消费）。
        return list(self.listings.get(cid) or [])


class UnwrapHelperTest(unittest.TestCase):
    def test_raw_client_passes_through(self):
        raw = _FakeP115Client("cookie")
        self.assertIs(export_module.unwrap_p115_client(raw), raw)

    def test_manager_unwraps_to_raw_client(self):
        raw = _FakeP115Client("cookie")
        self.assertIs(
            export_module.unwrap_p115_client(P115ClientManager(raw)), raw
        )

    def test_manager_without_raw_client_gives_none(self):
        self.assertIsNone(
            export_module.unwrap_p115_client(P115ClientManager(None))
        )

    def test_none_gives_none(self):
        self.assertIsNone(export_module.unwrap_p115_client(None))

    def test_plain_object_without_client_attr_passes_through(self):
        plain = SimpleNamespace(name="not-a-manager")
        self.assertIs(export_module.unwrap_p115_client(plain), plain)


class CreateExporterUnwrapTest(unittest.TestCase):
    def test_getter_returning_manager_exports_with_raw_client(self):
        raw = _FakeP115Client("cookie")
        manager = P115ClientManager(raw)
        seen = []
        stubs, _fake = _stub_export_dir(["/某剧/E01.mkv"], seen)
        with patch.dict(sys.modules, stubs):
            exporter = export_module.create_exporter(
                client_getter=lambda: manager,
                rate_limiter=DriveRateLimiter(min_interval=0.001),
            )
            self.assertIsNotNone(exporter)
            paths = list(exporter.export_directory_tree("123", timeout_seconds=5))
        self.assertEqual(paths, ["/某剧/E01.mkv"])
        self.assertEqual(seen, [raw])

    def test_client_arg_manager_exports_with_raw_client(self):
        raw = _FakeP115Client("cookie")
        seen = []
        stubs, _fake = _stub_export_dir(["/某剧/E01.mkv"], seen)
        with patch.dict(sys.modules, stubs):
            exporter = export_module.create_exporter(
                client=P115ClientManager(raw),
                rate_limiter=DriveRateLimiter(min_interval=0.001),
            )
            self.assertIsNotNone(exporter)
            paths = list(exporter.export_directory_tree("123", timeout_seconds=5))
        self.assertEqual(paths, ["/某剧/E01.mkv"])
        self.assertEqual(seen, [raw])

    def test_manager_without_raw_client_means_no_exporter(self):
        exporter = export_module.create_exporter(
            client_getter=lambda: P115ClientManager(None),
            rate_limiter=DriveRateLimiter(min_interval=0.001),
        )
        self.assertIsNone(exporter)

    def test_raw_client_still_works(self):
        raw = _FakeP115Client("cookie")
        seen = []
        stubs, _fake = _stub_export_dir(["/某剧/E01.mkv"], seen)
        with patch.dict(sys.modules, stubs):
            exporter = export_module.create_exporter(
                client=raw,
                rate_limiter=DriveRateLimiter(min_interval=0.001),
            )
            paths = list(exporter.export_directory_tree("123", timeout_seconds=5))
        self.assertEqual(paths, ["/某剧/E01.mkv"])
        self.assertEqual(seen, [raw])


class StrmServiceClientTest(unittest.TestCase):
    def _service(self, **attrs):
        service = object.__new__(service_module.StrmService)
        service._client_getter = attrs.get("client_getter")
        service._driver_getter = attrs.get("driver_getter")
        service._driver = attrs.get("driver")
        return service

    def test_client_getter_manager_unwraps_to_raw(self):
        raw = _FakeP115Client("cookie")
        service = self._service(
            client_getter=lambda: P115ClientManager(raw),
        )
        self.assertIs(service._client(), raw)

    def test_client_getter_manager_without_raw_falls_back_to_driver(self):
        raw = _FakeP115Client("cookie")
        driver = SimpleNamespace(client=raw, provider=None)
        service = self._service(
            client_getter=lambda: P115ClientManager(None),
            driver=driver,
        )
        self.assertIs(service._client(), raw)

    def test_client_getter_manager_without_raw_and_no_driver_gives_none(self):
        service = self._service(
            client_getter=lambda: P115ClientManager(None),
        )
        self.assertIsNone(service._client())


class IncrementalTreeWithManagerTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.local_root = Path(self._tmp.name)
        self.cloud_root = "/媒体库"
        self.dirs = {
            "/媒体库": "100",
            "/媒体库/剧集/某剧/Season 1": "300",
        }
        self.listings = {
            "300": [
                {
                    "id": "301",
                    "name": "某剧.S01E01.mkv",
                    "is_directory": False,
                    "playback_values": {"pickcode": "pc000000000001"},
                },
                {
                    "id": "302",
                    "name": "某剧.S01E02.mkv",
                    "is_directory": False,
                    "playback_values": {"pickcode": "pc000000000002"},
                },
            ],
        }

    def tearDown(self):
        self._tmp.cleanup()

    def test_incremental_with_manager_getter_no_not_iterable_warning(self):
        """线上形态：service 传 client=manager + client_getter→manager；
        增量跑完 errors=0、不降级、不报“导出目录树失败”。"""
        raw = _FakeP115Client("cookie")
        manager = P115ClientManager(raw)
        seen = []
        stubs, _fake = _stub_export_dir(
            [
                "/剧集/某剧/Season 1/",
                "/剧集/某剧/Season 1/某剧.S01E01.mkv",
                "/剧集/某剧/Season 1/某剧.S01E02.mkv",
            ],
            seen,
        )
        records = []

        class _Capture(logging.Handler):
            def emit(self, record):
                records.append(record.getMessage())

        handler = _Capture(level=logging.WARNING)
        root_logger = logging.getLogger()
        root_logger.addHandler(handler)
        try:
            with patch.dict(sys.modules, stubs):
                generator = _Generator(self.local_root)
                provider = _Provider(self.dirs, self.listings)
                stats = export_module.rebuild_incremental_tree(
                    provider=provider,
                    generator=generator,
                    local_root=str(self.local_root),
                    cloud_root=self.cloud_root,
                    video_extensions={".mkv", ".mp4"},
                    reference_values=lambda item: dict(item.playback_values),
                    timeout_seconds=5,
                    client=manager,
                    rate_limiter=DriveRateLimiter(min_interval=0.001),
                    client_getter=lambda: manager,
                )
        finally:
            root_logger.removeHandler(handler)
        self.assertEqual(stats["errors"], 0)
        self.assertEqual(stats["created"], 2)
        self.assertEqual(stats["files"], 2)
        self.assertNotIn("fallback_to_scan", stats)
        self.assertEqual(seen, [raw])
        self.assertEqual(
            [msg for msg in records if "导出目录树失败" in msg], [],
        )
        created = sorted(p.name for p in self.local_root.rglob("*.strm"))
        self.assertEqual(
            created, ["某剧.S01E01.strm", "某剧.S01E02.strm"],
        )

    def test_incremental_with_manager_without_raw_falls_back_quietly(self):
        """manager.client 为 None（未登录）：无导出器 → 降级逐目录遍历，
        不把 None 当 client 传下去、不报 not iterable。"""
        manager = P115ClientManager(None)
        records = []

        class _Capture(logging.Handler):
            def emit(self, record):
                records.append(record.getMessage())

        handler = _Capture(level=logging.WARNING)
        root_logger = logging.getLogger()
        root_logger.addHandler(handler)
        # 降级走全量递归：根目录要能下钻到 Season 1，补齐中间目录链。
        dirs = {
            "/媒体库": "100",
            "/媒体库/剧集": "200",
            "/媒体库/剧集/某剧": "250",
            "/媒体库/剧集/某剧/Season 1": "300",
        }
        listings = {
            "100": [{"id": "200", "name": "剧集", "is_directory": True}],
            "200": [{"id": "250", "name": "某剧", "is_directory": True}],
            "250": [{"id": "300", "name": "Season 1", "is_directory": True}],
            "300": self.listings["300"],
        }
        try:
            generator = _Generator(self.local_root)
            provider = _Provider(dirs, listings)
            stats = export_module.rebuild_incremental_tree(
                provider=provider,
                generator=generator,
                local_root=str(self.local_root),
                cloud_root=self.cloud_root,
                video_extensions={".mkv", ".mp4"},
                reference_values=lambda item: dict(item.playback_values),
                timeout_seconds=5,
                client=manager,
                rate_limiter=DriveRateLimiter(min_interval=0.001),
                client_getter=lambda: manager,
            )
        finally:
            root_logger.removeHandler(handler)
        self.assertEqual(stats.get("fallback_to_scan"), 1)
        self.assertEqual(stats["created"], 2)
        self.assertEqual(
            [msg for msg in records if "not iterable" in msg], [],
        )


if __name__ == "__main__":
    unittest.main()
