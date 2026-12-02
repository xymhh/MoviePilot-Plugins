"""3.5.1 hotfix：/overview 的 AttributeError 回归测试。

根因：v1.13.3（df8b840）删 history 表时把数据层 history_overview
实现一并删了，但 PlatformOverviewMixin.get_platform_overview 仍在调
它；v3 迁移（59a8c71，3.0.0）把调用处原样搬过来，从此 /overview
每次都报 `AttributeError: 'CloudSubscribeDataStore' object has no
attribute 'history_overview'`。3.5.0 真机复现：仪表盘首卡与主页面
“最近转存”显示“未知错误”，实时日志新增该 ERROR。

修复：给 v3 数据层补回 history_overview，唯一事实来源是
retry_index（v1.13.3 起 history 表已删，见 RetryIndex 模型
docstring）。本文件只测 v3（v2 冻结不动）。

隔离说明（全量套件曾被本文件污染过，教训）：v3 模块一律加载到
独立的 ``csx351`` 包名下，绝不碰共享的 ``cloudsubscribex.*``
命名空间——本文件 import 时只装 app 侧 mock，不注册任何
cloudsubscribex 包；setUpClass 里 DB 链（manager / repositories）
复用 v2 测试同款加载方式（v2/v3 的 database 源码一致），v3 的
storage / retry_index / platform_overview 则在 csx351 名下加载。
"""
import datetime
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytz

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from plugin_env import (
    OwnerDelegator,
    install_app_mocks,
    load_module,
    register_package,
    set_media_type,
)

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
V2_BASE = os.path.join(REPO_ROOT, "plugins.v2", "cloudsubscribex")
V3_BASE = os.path.join(REPO_ROOT, "plugins.v3", "cloudsubscribex")
PKG = "cloudsubscribex"
ISO = "csx351"

install_app_mocks(
    "app.core", "app.core.cache", "app.core.config", "app.core.metainfo",
    "app.modules", "app.modules.themoviedb", "app.modules.themoviedb.scraper",
    "app.schemas.types", "app.utils", "app.utils.string",
    "app.chain", "app.chain.mediaserver", "app.core.context",
    "app.db", "app.db.downloadhistory_oper", "app.db.models.downloadhistory",
    "app.db.models.mediaserver", "app.db.subscribe_oper", "app.helper",
    "app.helper.mediaserver", "app.application", "app.application.mediaserver",
    "app.log",
)

sys.modules["app.core.config"].settings = SimpleNamespace(
    DB_TIMEOUT=30, TZ="Asia/Shanghai", CONFIG_PATH=Path("/tmp")
)
set_media_type(movie="电影", tv="电视剧")


def _restore_real_sqlalchemy() -> None:
    """与 test_retry_index_1_13_1.py 同款：挪开 sqlalchemy 替身。"""
    stale = sys.modules.get("sqlalchemy")
    if stale is None or getattr(stale, "__spec__", None):
        return
    sys.modules.pop("sqlalchemy", None)
    import sqlalchemy  # noqa: F401  (真实包；子模块复用已加载的真实模块)
    for name, module in list(sys.modules.items()):
        if not name.startswith("sqlalchemy."):
            continue
        parent_name, _, child = name.rpartition(".")
        parent = sys.modules.get(parent_name)
        if parent is not None and child and not hasattr(parent, child):
            setattr(parent, child, module)


def _load_once(module_name: str, relative_path: str):
    existing = sys.modules.get(module_name)
    if isinstance(existing, types.ModuleType) and getattr(existing, "__spec__", None):
        return existing
    return load_module(module_name, relative_path)


CloudSubscribeDataStore = None
retry_index_module = None
PlatformOverviewMixin = None
_DB_MODULES_LOADED = False


def _load_db_modules() -> None:
    """在 setUpClass 里加载 DB 链与 v3 总览；幂等。

    DB 链（manager / repositories）走 v2 测试同款共享加载（v2/v3
    的 database 源码一致）；v3 的 storage / retry_index /
    platform_overview 加载到隔离的 csx351 包名下，不污染共享的
    cloudsubscribex.* 命名空间，不改任何包的 __path__。
    """
    global _DB_MODULES_LOADED
    global CloudSubscribeDataStore
    global retry_index_module
    global PlatformOverviewMixin
    if _DB_MODULES_LOADED:
        return
    _restore_real_sqlalchemy()
    # 1. DB 链：与 test_retry_index_1_13_1.py 完全同款（共享名，v2 路径）。
    # 注意：只在 setUpClass 里注册，不在 import 时注册——import 时改包
    # __path__ 会影响全量收集期其它测试文件的模块解析。
    register_package(PKG, paths=[V2_BASE])
    register_package(f"{PKG}.core", paths=[os.path.join(V2_BASE, "core")])
    register_package(
        f"{PKG}.core.database",
        paths=[os.path.join(V2_BASE, "core", "database")],
    )
    register_package(f"{PKG}.drive", paths=[os.path.join(V2_BASE, "drive")])
    register_package(f"{PKG}.search", paths=[os.path.join(V2_BASE, "search")])
    register_package(f"{PKG}.utils", paths=[os.path.join(V2_BASE, "utils")])
    manager_module = _load_once(
        f"{PKG}.core.database.manager",
        os.path.join(V2_BASE, "core", "database", "manager.py"),
    )
    _db_pkg = sys.modules[f"{PKG}.core.database"]
    _db_pkg.CloudSubscribeDatabaseManager = (
        manager_module.CloudSubscribeDatabaseManager
    )
    repositories_module = _load_once(
        f"{PKG}.core.database.repositories",
        os.path.join(V2_BASE, "core", "database", "repositories.py"),
    )
    _db_pkg.CloudSubscribeRepositories = (
        repositories_module.CloudSubscribeRepositories
    )
    # 2. 隔离包 csx351：只注册名，不碰共享包的 __path__。
    register_package(ISO, paths=[V3_BASE])
    core_pkg = register_package(ISO + ".core", paths=[os.path.join(V3_BASE, "core")])
    core_pkg.OwnerDelegator = OwnerDelegator
    core_pkg.CloudDriveCapability = MagicMock()
    core_pkg.CloudFile = MagicMock()
    register_package(
        ISO + ".core.services",
        paths=[os.path.join(V3_BASE, "core", "services")],
    )
    # storage.py 的 `from .database import ...` 取这里的两个类。
    db_stub = types.ModuleType(ISO + ".core.database")
    db_stub.CloudSubscribeDatabaseManager = (
        manager_module.CloudSubscribeDatabaseManager
    )
    db_stub.CloudSubscribeRepositories = (
        repositories_module.CloudSubscribeRepositories
    )
    sys.modules[ISO + ".core.database"] = db_stub
    core_pkg.database = db_stub
    # 3. v3 模块按依赖顺序加载到 csx351 名下。
    load_module(
        ISO + ".core.error_text",
        os.path.join(V3_BASE, "core", "error_text.py"),
    )
    load_module(
        ISO + ".core.failure",
        os.path.join(V3_BASE, "core", "failure.py"),
    )
    retry_index_module = load_module(
        ISO + ".core.retry_index",
        os.path.join(V3_BASE, "core", "retry_index.py"),
    )
    storage_module = load_module(
        ISO + ".core.storage", os.path.join(V3_BASE, "core", "storage.py")
    )
    CloudSubscribeDataStore = storage_module.CloudSubscribeDataStore
    overview_module = load_module(
        ISO + ".core.services.platform_overview",
        os.path.join(V3_BASE, "core", "services", "platform_overview.py"),
    )
    PlatformOverviewMixin = overview_module.PlatformOverviewMixin
    _DB_MODULES_LOADED = True


class _Owner:
    """最小插件替身：只有数据目录。"""

    def __init__(self, path):
        self._path = path

    def get_data_path(self):
        return self._path


def _failed_record(**overrides):
    record = {
        "time": "2026-12-02 10:00:00",
        "share_url": "https://pan.quark.cn/s/aaa111",
        "file_name": "Show - S01E01.mkv",
        "source_file_name": "Show - S01E01.mkv",
        "tmdb_id": 123, "title": "Show", "type": "tv",
        "season": 1, "episode": 1, "year": "2024",
        "status": "失败", "stage": "transfer",
        "failure_kind": "network", "failure_reason": "网络超时",
        "failure_retryable": True,
        "transfer_mode": "cross",
        "source_drive_key": "quark", "target_drive_key": "u115cs",
        "cloud_dir": "/媒体/剧集/Show (2024) {tmdb-123}/Season 1",
        "file_size": 1000,
    }
    record.update(overrides)
    return record


def _make_overview_stub(store):
    """只给 get_platform_overview 用的最小桩：无搜索、无网盘、无运行期。

    必须在 _load_db_modules() 之后构造（PlatformOverviewMixin 在
    setUpClass 里才加载，模块级继承会拿到 None）。
    """

    class _OverviewServiceStub(PlatformOverviewMixin):
        def __init__(self, store):
            self._store = store
            self._overview_cache = {}
            self._search_handler = None
            self._cloud_drive = None

        def _get_data_store(self):
            return self._store

    return _OverviewServiceStub(store)


class OverviewHistoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        _load_db_modules()

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data_dir = Path(tmp.name)
        self.store = CloudSubscribeDataStore(_Owner(self.data_dir))
        self.addCleanup(self.store.close)
        self.store.initialize()
        self.repo = self.store.repositories.retry_index

    def _seed(self, day: str = "2026-12-02"):
        """播 4 行：day 当天 3 行（失败/成功/处理中各 1），前一天 1 行。

        day 默认 2026-12-02（显式传日期的 history_overview 用例保持原样）；
        走 wall-clock 的 api_platform_overview 用例传当天日期，否则一过
        午夜（Asia/Shanghai）“今日转存”就对不上——3.7.8 CI 曾因此挂 1 项。
        """
        yesterday = (
            datetime.datetime.strptime(day, "%Y-%m-%d")
            - datetime.timedelta(days=1)
        ).strftime("%Y-%m-%d")
        rows = [
            # 今天失败 1 条
            retry_index_module.record_to_index_row(
                _failed_record(time=f"{day} 10:00:00"), "失败"
            ),
            # 昨天失败 1 条
            retry_index_module.record_to_index_row(
                _failed_record(
                    time=f"{yesterday} 09:00:00",
                    file_name="Show - S01E02.mkv",
                    source_file_name="Show - S01E02.mkv",
                    episode=2,
                ),
                "失败",
            ),
            # 今天待修复（status 成功）1 条
            retry_index_module.record_to_index_row(
                _failed_record(
                    time=f"{day} 11:00:00",
                    file_name="Show - S01E03.mkv",
                    source_file_name="Show - S01E03.mkv",
                    episode=3, status="成功", stage="finalize",
                    failure_kind="", failure_reason="",
                    failure_retryable=True, landed=False,
                ),
                "成功",
            ),
            # 今天处理中 1 条
            retry_index_module.record_to_index_row(
                _failed_record(
                    time=f"{day} 08:00:00",
                    file_name="Show - S01E04.mkv",
                    source_file_name="Show - S01E04.mkv",
                    episode=4, status="处理中", stage="retry",
                    failure_kind="", failure_reason="",
                ),
                "处理中",
            ),
        ]
        for row in rows:
            self.assertTrue(self.repo.upsert_row(row))
        return rows

    def test_store_has_history_overview_method(self):
        """3.5.0 真机回归原点：方法必须存在，不能再报 AttributeError。"""
        self.assertTrue(
            hasattr(self.store, "history_overview"),
            "CloudSubscribeDataStore 缺 history_overview，/overview 会 500",
        )

    def test_history_overview_empty_store(self):
        """空库：全 0 + 空 recent，/overview 不得抛错。"""
        result = self.store.history_overview("2026-12-02", recent_limit=20)
        self.assertEqual(
            result,
            {"total": 0, "today": 0, "success": 0, "failed": 0, "recent": []},
        )

    def test_history_overview_counts_from_retry_index(self):
        """口径与旧版一致：total 全部行、today 按 record_time 前缀、
        success 计 status 成功、failed 计 status 失败；recent 倒序。"""
        self._seed()
        result = self.store.history_overview("2026-12-02", recent_limit=20)
        self.assertEqual(result["total"], 4)
        self.assertEqual(result["today"], 3)
        self.assertEqual(result["success"], 1)
        self.assertEqual(result["failed"], 2)
        recent = result["recent"]
        self.assertEqual(len(recent), 4)
        # 最近一条在最前；每条都是转存记录形状（前端读 time/title/
        # file_name/status）。
        self.assertEqual(recent[0]["file_name"], "Show - S01E03.mkv")
        self.assertEqual(recent[0]["time"], "2026-12-02 11:00:00")
        self.assertEqual(recent[0]["status"], "成功")
        self.assertEqual(recent[-1]["file_name"], "Show - S01E02.mkv")
        for item in recent:
            for key in ("time", "title", "file_name", "status", "share_url"):
                self.assertIn(key, item)

    def test_history_overview_recent_limit(self):
        self._seed()
        result = self.store.history_overview("2026-12-02", recent_limit=2)
        self.assertEqual(len(result["recent"]), 2)
        self.assertEqual(result["total"], 4)

    def test_platform_overview_returns_success(self):
        """仪表盘首卡与“最近转存”走的同一条路：api_platform_overview
        必须返回 success 且含 stats + recent_history；第二调走缓存。

        种子日期取服务同一算法的“今天”（settings.TZ=Asia/Shanghai），
        不能写死 2026-12-02——一过午夜今日转存就对不上。
        """
        today = datetime.datetime.now(
            pytz.timezone("Asia/Shanghai")
        ).strftime("%Y-%m-%d")
        self._seed(day=today)
        service = _make_overview_stub(self.store)
        first = service.api_platform_overview(include_runtime=False)
        self.assertTrue(first["success"])
        data = first["data"]
        stats = {item["title"]: item["value"] for item in data["stats"]}
        self.assertEqual(
            stats, {"总转存": 4, "今日转存": 3, "成功": 1, "失败": 2}
        )
        self.assertEqual(data["history_count"], 4)
        self.assertEqual(len(data["recent_history"]), 4)
        self.assertEqual(
            data["recent_history"][0]["file_name"], "Show - S01E03.mkv"
        )
        # 第二调走 _overview_cache，不再碰数据层。
        second = service.get_platform_overview(5, include_runtime=False)
        self.assertEqual(len(second["recent_history"]), 4)

    def test_platform_overview_empty_store(self):
        service = _make_overview_stub(self.store)
        result = service.api_platform_overview(include_runtime=False)
        self.assertTrue(result["success"])
        stats = {item["title"]: item["value"] for item in result["data"]["stats"]}
        self.assertEqual(
            stats, {"总转存": 0, "今日转存": 0, "成功": 0, "失败": 0}
        )
        self.assertEqual(result["data"]["recent_history"], [])


if __name__ == "__main__":
    unittest.main()
