"""3.7.5：失败记录删除——全站零残留断言。

界定（与任务一致）：
- 删的是失败记录表 / 列表：四个页签的失败记录表、首页“最近转存”、
  旧版侧栏 Dashboard.vue 的最近转存列表，以及前端数据层与后端接口。
- 留的是汇总统计数（仪表盘总转存 / 成功 / 失败计数）与智能体检的
  失败计数——它们不是记录表；retry_index 与 history_overview 这套
  仪表盘依赖的机制也留着，数据文件本身不动。

断言分四组（源码级 grep + 功能级）：
1. 前端：四个被删文件不存在；src 里无失败记录表组件 / 数据层引用、
   无对已删接口的调用、无最近转存数据流残留；
2. 后端 v3：7 条失败记录路由与 7 个处理器不存在，留下的 /page_data
   （cli.py 的 history / progress 命令仍调）与 /history/upgrade
   （媒体服务器洗版入口）仍在；
3. 后端 v2 冻结不动：v2 注册表与处理器原样保留（test_get_api 的
   ALLOWLIST 兜底，见该文件注释），本文件只断言 v3；
4. 功能级：history_overview 仍能工作（失败行进重试索引后统计与
   recent 均能读到），/overview 不会因此 500。
"""

from __future__ import annotations

import os
import re
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import types
from types import SimpleNamespace
from unittest.mock import MagicMock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from plugin_env import (
    OwnerDelegator,
    install_app_mocks,
    load_module,
    register_package,
    set_media_type,
)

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

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
V2_BASE = os.path.join(REPO_ROOT, "plugins.v2", "cloudsubscribex")
V3_BASE = os.path.join(REPO_ROOT, "plugins.v3", "cloudsubscribex")
ISO = "csx375"
SRC_DIR = os.path.join(REPO_ROOT, "frontend", "cloudsubscribex", "src")
V3_API = os.path.join(REPO_ROOT, "plugins.v3", "cloudsubscribex", "core", "api")
V2_API = os.path.join(REPO_ROOT, "plugins.v2", "cloudsubscribex", "core", "api")

# 被删的前端文件（相对仓库根目录）。
DELETED_FRONTEND_FILES = (
    "frontend/cloudsubscribex/src/components/tabs/TabFailureTable.vue",
    "frontend/cloudsubscribex/src/components/dashboard/HistoryTable.vue",
    "frontend/cloudsubscribex/src/composables/usePageData.js",
    "frontend/cloudsubscribex/src/utils/historyStage.js",
)

# src 里不得再出现的失败记录表组件 / 数据层标识与已删接口调用。
# 注意：裸词 "failure" 不列入——TG 监控的 failure_stage 与运行期流的
# 重试计数器是别的 feature，不是失败记录表。
FORBIDDEN_SRC_STRINGS = (
    "TabFailureTable",
    "HistoryTable",
    "usePageData",
    "useHistoryPageData",
    "historyStage",
    "filterFailuresByTab",
    "failureTabOf",
    "tabFailureCount",
    "recent_history",
    "recentHistory",
    "failuresOpen",
    "failure-toggle",
    ":failures=",
    "history/retry",
    "history/delete",
    "history/clear",
    "history/mark_success",
    "history/summary",
    "/page_data",
)

# v3 被删的 7 条路由与 7 个处理器。
DELETED_ROUTES = (
    "/history/summary",
    "/history/clear",
    "/history/delete",
    "/history/delete_batch",
    "/history/retry",
    "/history/retry_batch",
    "/history/mark_success",
)
DELETED_HANDLERS = (
    "api_vue_history_summary",
    "api_vue_clear_history",
    "api_vue_delete_history",
    "api_vue_delete_history_batch",
    "api_vue_retry_history",
    "api_vue_retry_history_batch",
    "api_vue_mark_history_success",
)


def _read(rel_path: str) -> str:
    with open(os.path.join(REPO_ROOT, rel_path), encoding="utf-8") as handle:
        return handle.read()


def _iter_src_files():
    for root, dirs, files in os.walk(SRC_DIR):
        # 3.9.8：已叫停的原型直用移植目录 src/prototype/ 已删，无需跳过。
        for name in sorted(files):
            if name.endswith((".vue", ".js")):
                yield os.path.join(root, name)


class TestFailureTableFilesGone(unittest.TestCase):
    def test_deleted_frontend_files_do_not_exist(self):
        for rel_path in DELETED_FRONTEND_FILES:
            self.assertFalse(
                os.path.exists(os.path.join(REPO_ROOT, rel_path)),
                f"失败记录文件应已删除：{rel_path}",
            )

    def test_no_forbidden_strings_in_frontend_src(self):
        offenders = []
        for path in _iter_src_files():
            with open(path, encoding="utf-8") as handle:
                text = handle.read()
            for marker in FORBIDDEN_SRC_STRINGS:
                if marker in text:
                    offenders.append(f"{os.path.relpath(path, REPO_ROOT)}: {marker}")
        self.assertEqual(
            offenders, [], f"前端仍有失败记录表 / 已删接口残留：{offenders}"
        )

    def test_tabs_have_no_failure_records_section(self):
        # 3.9.8：已叫停的原型直用移植（PrototypeShell/bridge.js）已从仓库
        # 删掉，本方法只保留四个页签的失败记录分区检查。
        # 四个页签只留配置（+ 搜索 / 订阅各自的入口与运行卡），不得再有
        # “失败记录”分区；“失败记录”只允许出现在 3.7.5 删除注释里。
        for name in ("SearchTab", "SubscribeTab", "DownloadTab", "OrganizeTab"):
            source = _read(
                f"frontend/cloudsubscribex/src/components/tabs/{name}.vue"
            )
            for line in source.splitlines():
                if "失败记录" in line:
                    self.assertIn(
                        "3.7.5", line, f"{name} 的失败记录提及不在删除注释里：{line}"
                    )
            for label in (
                'aria-label="搜索失败记录"',
                'aria-label="订阅失败记录"',
                'aria-label="下载失败记录"',
                'aria-label="整理失败记录"',
            ):
                self.assertNotIn(label, source, f"{name} 仍有失败记录分区")

    def test_dashboard_has_no_recent_history(self):
        # 首页仪表盘与旧版侧栏都不再拉最近转存列表；统计卡片本身留着。
        # “最近转存”只允许出现在文件头的历史注释 / 3.7.5 删除注释里，
        # 卡片标题与“查看全部”入口必须消失。
        page = _read(
            "frontend/cloudsubscribex/src/components/dashboard/DashboardPage.vue"
        )
        self.assertNotIn(">最近转存<", page, "首页不应再有最近转存卡标题")
        self.assertNotIn("查看全部", page)
        sidebar = _read("frontend/cloudsubscribex/src/components/Dashboard.vue")
        self.assertNotIn("recent-list", sidebar, "侧栏不应再有最近转存列表")
        self.assertIn("StatsGrid", page, "仪表盘转存统计应保留")


class TestFailureBackendRemovedV3(unittest.TestCase):
    def test_deleted_routes_have_no_registration(self):
        registration = _read(
            "plugins.v3/cloudsubscribex/core/api/registration.py"
        )
        for route in DELETED_ROUTES:
            self.assertNotIn(
                f'"path": "{route}"', registration, f"路由应已删除：{route}"
            )

    def test_deleted_handlers_are_gone(self):
        runtime = _read("plugins.v3/cloudsubscribex/core/api/runtime.py")
        page = _read("plugins.v3/cloudsubscribex/core/api/page.py")
        for handler in DELETED_HANDLERS:
            self.assertNotIn(
                f"def {handler}(", runtime + page, f"处理器应已删除：{handler}"
            )
        self.assertNotIn(
            "def _retry_index_record_ids(",
            runtime,
            "失败记录身份换算辅助应随处理器一并删除",
        )

    def test_kept_endpoints_still_registered(self):
        # /page_data 留：cli.py 的 history / progress 命令仍调它；
        # /history/upgrade 留：媒体服务器洗版入口，不是失败记录表接口。
        registration = _read(
            "plugins.v3/cloudsubscribex/core/api/registration.py"
        )
        page = _read("plugins.v3/cloudsubscribex/core/api/page.py")
        runtime = _read("plugins.v3/cloudsubscribex/core/api/runtime.py")
        self.assertIn('"path": "/page_data"', registration)
        self.assertIn("def api_vue_page_data(", page)
        self.assertIn('"path": "/history/upgrade"', registration)
        self.assertIn("def api_vue_upgrade_history(", runtime)

    def test_v2_frozen_tree_untouched(self):
        # v2 是 1.36.1 遗留副本，冻结不动；它的路由与处理器原样保留，
        # 由 test_get_api 的 ALLOWLIST 兜底前端零调用。
        registration = _read(
            "plugins.v2/cloudsubscribex/core/api/registration.py"
        )
        runtime = _read("plugins.v2/cloudsubscribex/core/api/runtime.py")
        page = _read("plugins.v2/cloudsubscribex/core/api/page.py")
        for route in DELETED_ROUTES:
            self.assertIn(
                f'"path": "{route}"', registration, f"v2 路由不应动：{route}"
            )
        for handler in DELETED_HANDLERS:
            self.assertIn(
                f"def {handler}(", runtime + page, f"v2 处理器不应动：{handler}"
            )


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


class TestHistoryOverviewStillWorks(unittest.TestCase):
    """history_overview 是仪表盘统计的唯一事实来源（retry_index），
    失败记录表删除后它必须仍能工作。

    加载方式：全部进隔离包 csx375（包括 DB 链 manager /
    repositories，不复用 3.5.1 的共享 cloudsubscribex 命名空间——
    全量跑时共享名下已残留别的测试文件加载失败的半成品模块，
    3.5.1 的同款测试在基线里正是因此 ERROR）。csx375.core.database
    是真包（__path__ 指 v2 database 目录），两个类直接挂在包属性上，
    供 v3 storage.py 的 `from .database import ...` 取用。

    本环境（oss2-venv）未装 alembic，而 manager.py 在模块顶层 import
    它——只装一个最小桩（Config 空实现 + upgrade/downgrade 空操作）：
    新库由 init_db 的 create_all 建表，update_db 的迁移在新库上是空
    操作。桩在加载成功后立即从 sys.modules 弹出（manager 已在导入时
    绑定了引用，不受影响），这样后续文件 `find_spec("alembic")` 仍得
    None，与基线一致（test_slim_history_page_retry_e2e_1_13_3 靠它
    SkipTest）；即使桩泄漏也带真 __spec__，find_spec 不会 ValueError。
    """

    _ALEMBIC_STUBS = ("alembic", "alembic.config", "alembic.command")

    @classmethod
    def _install_alembic_stub(cls):
        import importlib.machinery

        if "alembic" in sys.modules:
            return
        pkg = types.ModuleType("alembic")
        pkg.__path__ = []
        pkg.__spec__ = importlib.machinery.ModuleSpec("alembic", None)
        config_mod = types.ModuleType("alembic.config")
        config_mod.__spec__ = importlib.machinery.ModuleSpec(
            "alembic.config", None
        )

        class _StubConfig:
            def __init__(self, *args, **kwargs):
                self.file_config = None
                self.attributes = {}

            def set_main_option(self, *args, **kwargs):
                return None

            def get_main_option(self, *args, **kwargs):
                return None

        config_mod.Config = _StubConfig
        command_mod = types.ModuleType("alembic.command")
        command_mod.__spec__ = importlib.machinery.ModuleSpec(
            "alembic.command", None
        )
        command_mod.upgrade = lambda *args, **kwargs: None
        command_mod.downgrade = lambda *args, **kwargs: None
        pkg.config = config_mod
        pkg.command = command_mod
        sys.modules["alembic"] = pkg
        sys.modules["alembic.config"] = config_mod
        sys.modules["alembic.command"] = command_mod

    @classmethod
    def _pop_alembic_stub(cls):
        for name in cls._ALEMBIC_STUBS:
            sys.modules.pop(name, None)

    @classmethod
    def _load_csx375_modules(cls):
        _restore_real_sqlalchemy()
        register_package(ISO, paths=[V3_BASE])
        core_pkg = register_package(
            ISO + ".core", paths=[os.path.join(V3_BASE, "core")]
        )
        core_pkg.OwnerDelegator = OwnerDelegator
        core_pkg.CloudDriveCapability = MagicMock()
        core_pkg.CloudFile = MagicMock()
        register_package(
            ISO + ".core.services",
            paths=[os.path.join(V3_BASE, "core", "services")],
        )
        # DB 链（v2 文件）也进隔离包：database 是真包，两个类挂包属性。
        db_pkg = register_package(
            ISO + ".core.database",
            paths=[os.path.join(V2_BASE, "core", "database")],
        )
        register_package(ISO + ".drive", paths=[os.path.join(V2_BASE, "drive")])
        register_package(ISO + ".utils", paths=[os.path.join(V2_BASE, "utils")])
        manager_module = load_module(
            ISO + ".core.database.manager",
            os.path.join(V2_BASE, "core", "database", "manager.py"),
        )
        db_pkg.CloudSubscribeDatabaseManager = (
            manager_module.CloudSubscribeDatabaseManager
        )
        repositories_module = load_module(
            ISO + ".core.database.repositories",
            os.path.join(V2_BASE, "core", "database", "repositories.py"),
        )
        db_pkg.CloudSubscribeRepositories = (
            repositories_module.CloudSubscribeRepositories
        )
        # v3 模块按依赖顺序加载到 csx375 名下。
        load_module(
            ISO + ".core.error_text",
            os.path.join(V3_BASE, "core", "error_text.py"),
        )
        load_module(
            ISO + ".core.failure",
            os.path.join(V3_BASE, "core", "failure.py"),
        )
        cls.retry_index_module = load_module(
            ISO + ".core.retry_index",
            os.path.join(V3_BASE, "core", "retry_index.py"),
        )
        storage_module = load_module(
            ISO + ".core.storage", os.path.join(V3_BASE, "core", "storage.py")
        )
        cls.CloudSubscribeDataStore = storage_module.CloudSubscribeDataStore

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # 全量跑时别的测试文件在收集期会覆盖 app.core.config.settings：
        # manager.open() 读 settings.DB_TIMEOUT，这里在加载前重新断言。
        sys.modules["app.core.config"].settings = SimpleNamespace(
            DB_TIMEOUT=30, TZ="Asia/Shanghai", CONFIG_PATH=Path("/tmp")
        )
        cls._install_alembic_stub()
        try:
            cls._load_csx375_modules()
        finally:
            # setUpClass 抛错时 tearDownClass 不执行：这里必须弹桩，
            # 否则 find_spec("alembic") 在后续文件里 ValueError。
            cls._pop_alembic_stub()

    @classmethod
    def tearDownClass(cls):
        cls._pop_alembic_stub()
        super().tearDownClass()

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = self.CloudSubscribeDataStore(_Owner(Path(tmp.name)))
        self.addCleanup(self.store.close)
        self.store.initialize()
        self.repo = self.store.repositories.retry_index

    def test_failed_row_still_counted_by_history_overview(self):
        row = self.retry_index_module.record_to_index_row(
            _failed_record(), "失败"
        )
        self.assertTrue(self.repo.upsert_row(row))
        result = self.store.history_overview("2026-12-02", recent_limit=20)
        self.assertEqual(result["failed"], 1)
        self.assertEqual(result["total"], 1)
        self.assertEqual(len(result["recent"]), 1)

    def test_empty_store_overview_still_works(self):
        result = self.store.history_overview("2026-12-02", recent_limit=20)
        self.assertEqual(
            result,
            {"total": 0, "today": 0, "success": 0, "failed": 0, "recent": []},
        )


if __name__ == "__main__":
    unittest.main()
