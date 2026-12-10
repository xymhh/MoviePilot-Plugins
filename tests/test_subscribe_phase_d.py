"""阶段 D（订阅引擎）单测：搬迁后引擎导入 / 订阅搜索→转存链路 /
洗版判定 / 失败重试 / 终态 STRM 队列。

用仓库 tests/ 的 mock 环境 + unittest 跑（pytest 跑不起来）。
不发任何真实网络请求：搜索与转存一律用替身（FakeSearchHandler /
FakeTransferService），115 客户端不实例化。

环境说明：本文件只测搬迁后的新位置（``cloudsubscribex.subscribe.
engine`` + ``cloudsubscribex.subscribe.terminal``）；``search.service``
的真实现归 search 代理所有，这里只用一个最小替身验导入路径（真
``SearchHandler`` 在 ``search/service.py:1333`` 是 ``SearchService``
的别名，见文件内注释）。
"""

from __future__ import annotations

import importlib.util
import os
import sys
import threading
import unittest
from types import SimpleNamespace

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__))))

import plugin_env  # noqa: E402
from plugin_env import (  # noqa: E402
    ensure_package,
    install_app_mocks,
    install_core_delegation,
    install_real_ttl_cache,
    load_module,
    register_package,
    set_media_type,
    REPO_ROOT,
)

install_app_mocks(
    "app.core", "app.core.cache", "app.core.context", "app.core.metainfo",
    "app.core.config", "app.db", "app.db.models", "app.db.models.subscribe",
    "app.db.models.transferhistory", "app.db.models.downloadhistory",
    "app.db.models.user", "app.db.models.mediaserver",
    "app.db.subscribe_oper", "app.db.transferhistory_oper",
    "app.db.downloadhistory_oper", "app.modules", "app.modules.filemanager",
    "app.modules.filemanager.transhandler", "app.modules.themoviedb",
    "app.modules.themoviedb.category", "app.modules.themoviedb.scraper", "app.modules.bangumi",
    "app.utils", "app.utils.string", "app.utils.zhconv", "app.utils.http",
    "app.helper", "app.helper.directory", "app.helper.mediaserver",
    "app.application", "app.application.directory",
    "app.application.messaging", "app.application.messaging.message",
    "app.application.mediaserver", "app.adapters", "app.adapters.network",
    "app.adapters.network.http", "app.chain", "app.chain.transfer",
    "app.chain.tmdb", "app.chain.storage", "app.chain.mediaserver",
    "app.chain.download", "app.sdk", "app.sdk.classification",
    "app.foundation", "app.foundation.text", "app.domain",
    "app.domain.episode", "app.schemas.message", "app.schemas.file",
    "sqlalchemy", "apscheduler", "apscheduler.triggers",
    "apscheduler.triggers.interval",
)

install_core_delegation()
install_real_ttl_cache()
MediaType = set_media_type()


class _FakeStringUtils:
    """app.utils.string.StringUtils 的最小替身：只给 format_size 真实现。

    utils/format_helpers.format_size 优先调它；MagicMock 会返回 Mock 对象，
    导致 decide_upgrade 的原因文案断言失真。
    """

    @staticmethod
    def format_size(size):
        size = int(size or 0)
        amount = float(size)
        for unit in ("B", "KB", "MB", "GB", "TB"):
            if amount < 1024 or unit == "TB":
                digits = 0 if amount >= 100 else 1
                return f"{amount:.{digits}f} {unit}"
            amount /= 1024
        return "0 B"


ensure_package("app.utils.string").StringUtils = _FakeStringUtils


class _StubSearchHandler:
    """search.service 的测试替身：只验导入路径，不实现搜索。

    真实现是 search 代理的 ``SearchService``（``SearchHandler`` 为其
    别名，见 search/service.py:1333）；订阅搜索链路的用例用下面
    的 FakeSearchHandler（按调用记录行为），不依赖此类。
    """


# install_app_mocks 先跑（它依赖 plugin_env 把包路径绑到 plugins.v3）；
# 之后把 _bind_real_path 置空，再把 v3 包路径显式注册上去，否则
# _ensure_parents 会把 subscribe.engine 等包的 __path__ 绑回 v2。
# 集成收尾：search.service 在此被换成桩（engine/service.py 的首选导入
# 命中它）；先快照，tearDownModule 时恢复，避免污染同进程里后跑的
# 测试（搜索路的别名断言就曾被它顶掉）。
_SAVED_SEARCH_SERVICE = sys.modules.get("cloudsubscribex.search_core.service")


def tearDownModule():
    if _SAVED_SEARCH_SERVICE is None:
        sys.modules.pop("cloudsubscribex.search_core.service", None)
    else:
        sys.modules["cloudsubscribex.search_core.service"] = _SAVED_SEARCH_SERVICE


_ORIG_BIND_REAL_PATH = plugin_env._bind_real_path
plugin_env._bind_real_path = lambda module, parts: None
try:
    for _name, _path in [
        ("cloudsubscribex", "plugins.v3/cloudsubscribex"),
        ("cloudsubscribex.subscribe", "plugins.v3/cloudsubscribex/subscribe"),
        ("cloudsubscribex.subscribe.engine",
         "plugins.v3/cloudsubscribex/subscribe/engine"),
        ("cloudsubscribex.handlers", "plugins.v3/cloudsubscribex/handlers"),
        ("cloudsubscribex.core", "plugins.v3/cloudsubscribex/core"),
        ("cloudsubscribex.utils", "plugins.v3/cloudsubscribex/utils"),
        ("cloudsubscribex.search", "plugins.v3/cloudsubscribex/search"),
        ("cloudsubscribex.drive", "plugins.v3/cloudsubscribex/drive"),
    ]:
        register_package(_name, paths=[_path])

    # 引擎依赖的子模块：一律先注册占位（AutoMockModule），只把下面
    # 显式点名的几个加载真实实现。占位模块的属性访问返回 MagicMock，
    # 模块级 import 不会炸；运行期用到的再在用例里打桩。
    for _stub_name in [
        "cloudsubscribex.core.media",
        "cloudsubscribex.core.episode_parse",
        "cloudsubscribex.core.state",
        "cloudsubscribex.core.cloud",
        "cloudsubscribex.core.services",
        "cloudsubscribex.core.services.skip_stats",
        "cloudsubscribex.core.services.subscription",
        "cloudsubscribex.core.services.mp_organize_tracker",
        "cloudsubscribex.core.retry_index",
        "cloudsubscribex.tg.monitor",
        "cloudsubscribex.telemetry.meter",
        "cloudsubscribex.core.exceptions",
        "cloudsubscribex.core.bypass_guard",
        "cloudsubscribex.core.media_scope",
        "cloudsubscribex.core.share_link",
        "cloudsubscribex.utils.cache",
        "cloudsubscribex.utils.file_parser",
        "cloudsubscribex.utils.strm",
        "cloudsubscribex.utils.strm_deletion_suppression",
        "cloudsubscribex.utils.organize_plan",
        "cloudsubscribex.utils.share_recognize",
        "cloudsubscribex.utils.share_identity",
        "cloudsubscribex.utils.share_scan",
        "cloudsubscribex.utils.path_map",
        "cloudsubscribex.search_core.magnet",
        "cloudsubscribex.search_core.matching",
        "cloudsubscribex.search_core.subs_filter",
        "cloudsubscribex.search_core.types",
        "cloudsubscribex.drive.scanner",
        "cloudsubscribex.handlers.notification",
        "cloudsubscribex.handlers.subscription",
        "cloudsubscribex.handlers.search",
    ]:
        ensure_package(_stub_name)

    # handlers.notification 强制复位：全量进程里 test_notification_config
    # 会把该模块注册成 MediaServerResolver=object 的桩；ensure_package
    # 会把旧桩属性原样拷贝过来，SyncHandler.__init__ 调
    # MediaServerResolver.configure 就会炸。这里给两个名字写死最小替身。
    class _StubMediaServerNotifier:
        def __init__(self, *args, **kwargs):
            pass

    class _StubMediaServerResolver:
        def __init__(self, *args, **kwargs):
            pass

        @classmethod
        def configure(cls, media_servers):
            return None

    _notification_stub = ensure_package("cloudsubscribex.handlers.notification")
    _notification_stub.MediaServerNotifier = _StubMediaServerNotifier
    _notification_stub.MediaServerResolver = _StubMediaServerResolver

    # search.service 替身：engine/service.py 的首选导入
    # ``from ...search.service import SearchHandler`` 命中它。
    _search_service_stub = ensure_package("cloudsubscribex.search_core.service")
    _search_service_stub.SearchHandler = _StubSearchHandler
    _search_service_stub.SearchService = _StubSearchHandler

    # 真实加载：失败分类（terminal 事件失败路要走 apply_failure）。
    load_module(
        "cloudsubscribex.core.error_text",
        "plugins.v3/cloudsubscribex/core/error_text.py")
    load_module(
        "cloudsubscribex.core.failure",
        "plugins.v3/cloudsubscribex/core/failure.py")
    # 真实加载：decide_upgrade 的 format_size / compare_quality。
    load_module(
        "cloudsubscribex.drive.common",
        "plugins.v3/cloudsubscribex/drive/common.py")
    load_module(
        "cloudsubscribex.utils.quality_compare",
        "plugins.v3/cloudsubscribex/utils/quality_compare.py")
    # 真实加载：终态队列本体（只依赖标准库）。
    _terminal = load_module(
        "cloudsubscribex.subscribe.terminal",
        "plugins.v3/cloudsubscribex/subscribe/terminal.py")
    # 真实加载：订阅引擎 service（相对导入会把 33 个兄弟模块一并拉起）。
    _service_module = load_module(
        "cloudsubscribex.subscribe.engine.service",
        "plugins.v3/cloudsubscribex/subscribe/engine/service.py")
finally:
    plugin_env._bind_real_path = _ORIG_BIND_REAL_PATH


def _load_package_init(module_name: str, relative_path: str):
    """真实加载一个包的 __init__.py（复用阶段 C 的做法）。

    plugin_env.load_module 不给包设 __path__，相对导入会失败；这里
    显式传 submodule_search_locations。
    """
    path = os.path.join(REPO_ROOT, relative_path)
    spec = importlib.util.spec_from_file_location(
        module_name, path,
        submodule_search_locations=[os.path.dirname(path)],
    )
    pkg = importlib.util.module_from_spec(spec)
    pkg.__package__ = module_name
    sys.modules[module_name] = pkg
    spec.loader.exec_module(pkg)
    return pkg


# 真实加载：engine 包 __init__（from .service import SyncHandler）
# 与 handlers 包 __init__（from ..subscribe.engine import SyncHandler）。
_engine_pkg = _load_package_init(
    "cloudsubscribex.subscribe.engine",
    "plugins.v3/cloudsubscribex/subscribe/engine/__init__.py")
_handlers_pkg = _load_package_init(
    "cloudsubscribex.handlers",
    "plugins.v3/cloudsubscribex/handlers/__init__.py")

SyncHandler = _service_module.SyncHandler
TerminalQueue = _terminal.TerminalQueue
_upgrade_decision = load_module(
    "cloudsubscribex.subscribe.engine.upgrade_decision",
    "plugins.v3/cloudsubscribex/subscribe/engine/upgrade_decision.py")
decide_upgrade = _upgrade_decision.decide_upgrade
UpgradeDecisionPolicy = _upgrade_decision.UpgradeDecisionPolicy
SubscribeFlowService = load_module(
    "cloudsubscribex.subscribe.engine.subscribe_flow",
    "plugins.v3/cloudsubscribex/subscribe/engine/subscribe_flow.py",
).SubscribeFlowService
TransferOpsMixin = load_module(
    "cloudsubscribex.transfer_engine.transfer_ops",
    "plugins.v3/cloudsubscribex/transfer_engine/transfer_ops.py",
).TransferOpsMixin
PostprocessService = load_module(
    "cloudsubscribex.subscribe.engine.postprocess",
    "plugins.v3/cloudsubscribex/subscribe/engine/postprocess.py",
).PostprocessService
UpgradeRuleScoringService = load_module(
    "cloudsubscribex.subscribe.engine.rule_scoring",
    "plugins.v3/cloudsubscribex/subscribe/engine/rule_scoring.py",
).UpgradeRuleScoringService


def _set(obj, name, value):
    """绕过 OwnerDelegator 的属性委托，直接写实例 __dict__。"""
    object.__setattr__(obj, name, value)
    return obj


def _fake_mediainfo(**overrides):
    """_serialize_mediainfo 能用的最小 mediainfo（带 to_dict）。"""
    data = {
        "tmdb_id": 123,
        "title": "测试剧",
        "year": 2024,
    }
    data.update(overrides)
    mediainfo = SimpleNamespace(type=MediaType.TV, **data)
    mediainfo.to_dict = lambda: {"type": "电视剧", **dict(data)}
    return mediainfo


def _dict_store():
    """插件数据存储替身：get_data/save_data 背后的 dict。"""
    store: dict = {}

    def get_data(key, default=None):
        return store.get(key, default)

    def save_data(key, value):
        store[key] = value

    return store, get_data, save_data


class _FakeSearchHandler:
    """订阅搜索替身：记录 search_sources 调用，返回预设候选。"""

    def __init__(self, enabled_sources, results=None):
        self.enabled_sources = list(enabled_sources)
        self.results = results or {}
        self.calls = []

    def get_enabled_sources(self, media_type=None):
        return list(self.enabled_sources)

    def reset_subscription_budgets(self, sub_key):
        return None

    def search_sources(self, sources, mediainfo, media_type,
                       subscribe=None, progress_callback=None, **kwargs):
        self.calls.append({
            "sources": list(sources),
            "media_type": media_type,
            "season": kwargs.get("season"),
            "target_episodes": kwargs.get("target_episodes"),
        })
        if progress_callback is not None:
            progress_callback({
                "completed": len(sources), "total": len(sources),
                "summary": "搜索完成", "active": False,
                "channels": list(sources), "total_results": 1,
            })
        return dict(self.results)


class _FakeTransferService:
    """阶段 B TransferService 的替身：记录跨盘任务调用。"""

    def __init__(self):
        self.created = []
        self.waited = []

    def create_from_cloud_file(self, source_key, item, target_key,
                               save_path, target_name, fallback=True,
                               parent_task_id="", media=None,
                               download_only=False, share_url=""):
        self.created.append({
            "source_key": source_key,
            "item": item,
            "target_key": target_key,
            "save_path": save_path,
            "target_name": target_name,
            "download_only": download_only,
            "parent_task_id": parent_task_id,
            "share_url": share_url,
        })
        return {"id": "task-1"}

    def wait(self, task_id, cancel_check=None, timeout=None):
        self.waited.append(task_id)
        return True

    def list(self):
        return [{
            "id": "task-1",
            "result_file_name": "ep01.mkv",
            "method": "download_only",
            "result_local_path": "/downloads/ep01.mkv",
        }]


def _new_handler_with_store():
    """__new__ 构造的 SyncHandler：只装 _queue_file_finalize_batch
    要用的真实方法与字段（绕过完整 __init__，测入队委托本身）。"""
    store, get_data, save_data = _dict_store()
    handler = SyncHandler.__new__(SyncHandler)
    _set(handler, "_get_data", get_data)
    _set(handler, "_save_data", save_data)
    _set(handler, "_offline_pending_lock", threading.RLock())
    _set(handler, "_organize_after_transfer", True)
    _set(handler, "_upgrade_mode", "largest")
    _set(handler, "_cloud_drive", None)
    _set(handler, "_funnel_phase1_enabled", False)
    _set(handler, "_offline_pending_changed", None)
    _set(handler, "_terminal_queue", TerminalQueue(
        get_data=get_data, save_data=save_data,
        pending_key=SyncHandler._OFFLINE_PENDING_KEY))
    _set(handler, "_scrape_metadata", lambda *a, **k: None)
    # _pending_identity 要读 resource_transfer 的纯函数（cloud:// 前缀
    # 判断）：补一个真实组件（owner=handler，只存 _owner、无副作用）。
    _resources = sys.modules["cloudsubscribex.subscribe.engine.resources"]
    _set(handler, "resource_transfer",
         _resources.ResourceTransferService(handler))
    return handler, store


class EngineImportTests(unittest.TestCase):
    """搬迁后引擎可导入、SyncHandler 可实例化。"""

    def test_engine_service_imports_and_fields(self):
        self.assertTrue(isinstance(SyncHandler, type))
        self.assertEqual(len(_service_module.COMPONENT_FIELDS), 27)  # 3.8.0 漏斗组件已删
        for field_name, cls in _service_module.COMPONENT_FIELDS:
            with self.subTest(field=field_name):
                self.assertTrue(isinstance(cls, type), field_name)

    def test_engine_package_reexports_sync_handler(self):
        self.assertIs(_engine_pkg.SyncHandler, SyncHandler)

    def test_handlers_package_reexports_sync_handler(self):
        self.assertIs(_handlers_pkg.SyncHandler, SyncHandler)

    def test_search_handler_import_points_at_search_service(self):
        # engine/service.py 首选从 search.service 导入 SearchHandler。
        self.assertIs(_service_module.SearchHandler, _StubSearchHandler)

    def test_sync_handler_instantiates_with_no_plugin(self):
        handler = SyncHandler(plugin=None)
        self.assertIsInstance(handler, SyncHandler)
        self.assertIsInstance(handler._terminal_queue, TerminalQueue)
        for field_name, _cls in _service_module.COMPONENT_FIELDS:
            with self.subTest(field=field_name):
                self.assertTrue(hasattr(handler, field_name), field_name)
        # 薄转发入口都在（订阅/洗版/终态消费的对外 API）。
        for name in ("process_tv_subscribe", "process_movie_subscribe",
                     "monitor_offline_strm_tasks", "auto_upgrade_scan",
                     "process_pt_upgrade", "get_pending_finalize_tasks"):
            self.assertTrue(callable(getattr(handler, name)), name)

    def test_sync_handler_instantiates_with_fake_plugin_store(self):
        store, get_data, save_data = _dict_store()
        plugin = SimpleNamespace(get_data=get_data, save_data=save_data)
        handler = SyncHandler(plugin=plugin)
        self.assertIs(handler._get_data, get_data)
        self.assertIs(handler._save_data, save_data)
        self.assertIsInstance(handler._terminal_queue, TerminalQueue)
        self.assertEqual(handler._terminal_queue.load_pending(), {})


class SubscribeSearchChainTests(unittest.TestCase):
    """订阅缺集搜索 → 转存链路（mock transfer）。"""

    def _flow_service(self, search_handler):
        owner = SimpleNamespace(
            _search_handler=search_handler,
            _last_skip_reason="",
            metadata=SimpleNamespace(
                _set_task_phase=lambda *a, **k: None),
        )
        return SubscribeFlowService(owner)

    def test_collect_calls_search_sources_with_tv_missing_args(self):
        candidate = {"title": "测试剧 S01E01", "url": "https://pan.quark.cn/s/abc"}
        search = _FakeSearchHandler(
            ["pansou"], {"pansou": [candidate]})
        flow = self._flow_service(search)
        subscribe = SimpleNamespace(id=7, name="测试剧")
        mediainfo = _fake_mediainfo()
        sources, results = flow.collect_subscribe_resources(
            subscribe, mediainfo, MediaType.TV,
            season=1, target_episodes={1, 2})
        self.assertEqual(sources, ["pansou"])
        self.assertEqual(results, {"pansou": [candidate]})
        self.assertEqual(len(search.calls), 1)
        call = search.calls[0]
        self.assertEqual(call["sources"], ["pansou"])
        self.assertEqual(call["season"], 1)
        self.assertEqual(call["target_episodes"], {1, 2})
        self.assertIs(call["media_type"], MediaType.TV)

    def test_collect_returns_empty_without_enabled_sources(self):
        search = _FakeSearchHandler([])
        flow = self._flow_service(search)
        sources, results = flow.collect_subscribe_resources(
            SimpleNamespace(id=7, name="测试剧"),
            _fake_mediainfo(), MediaType.TV, season=1)
        self.assertEqual((sources, results), ([], {}))
        self.assertEqual(search.calls, [])

    def test_collect_manual_resources_skip_search(self):
        search = _FakeSearchHandler(["pansou"])
        flow = self._flow_service(search)
        manual = [{"title": "手动资源", "url": "https://pan.quark.cn/s/manual"}]
        sources, results = flow.collect_subscribe_resources(
            SimpleNamespace(id=7, name="测试剧"),
            _fake_mediainfo(), MediaType.TV,
            manual_resources=manual)
        self.assertEqual(sources, ["manual"])
        self.assertEqual(results["manual"], manual)
        self.assertEqual(search.calls, [])

    def test_cross_drive_transfer_goes_through_transfer_service(self):
        """跨盘转存走阶段 B TransferService，且恒 download_only。"""
        transfer = _FakeTransferService()
        source = SimpleNamespace(
            key="quark", name="夸克", supports=lambda cap: True)
        drive = SimpleNamespace(
            key="115", name="115", supports=lambda cap: True)
        cloud_file = SimpleNamespace(
            id="f1", name="ep01.mkv", size=100, sha1="abc",
            md5="", playback_values=None, native=None)
        owner = SimpleNamespace(
            resource_transfer=SimpleNamespace(
                _is_cloud_resource_url=lambda url: True,
                _resource_provider_for_url=lambda url: source,
                _cloud_file_from_dict=lambda d: cloud_file,
                _normalize_cross_transfer_media_type=lambda v: "tv"),
            mp_organize=SimpleNamespace(
                _mp_organize_enabled=lambda: False),
        )
        mixin = TransferOpsMixin.__new__(TransferOpsMixin)
        _set(mixin, "_owner", owner)
        _set(mixin, "_cloud_drive", drive)
        _set(mixin, "_cross_transfer_enabled", True)
        _set(mixin, "_cross_transfer_media_types", {"tv"})
        _set(mixin, "_transfer_service", transfer)
        _set(mixin, "_stop_requested", lambda: False)
        _set(mixin, "_organize_after_upload_enabled", lambda: False)
        file_item = {"id": "f1", "name": "ep01.mkv",
                     "media_type": "tv", "sha1": "abc"}
        ok = mixin._transfer_file(
            "https://pan.quark.cn/s/abc", file_item,
            "/115/转存", "ep01.mkv", parent_task_id="p1")
        self.assertTrue(ok)
        self.assertEqual(len(transfer.created), 1)
        created = transfer.created[0]
        self.assertEqual(created["source_key"], "quark")
        self.assertEqual(created["target_key"], "115")
        self.assertTrue(created["download_only"])
        self.assertEqual(created["parent_task_id"], "p1")
        # 任务带上分享链接：Gopeed 下载器靠它反查分享里的文件。
        self.assertEqual(
            created["share_url"], "https://pan.quark.cn/s/abc",
        )
        self.assertEqual(transfer.waited, ["task-1"])
        self.assertEqual(file_item.get("staging_name"), "ep01.mkv")


class DecideUpgradeTests(unittest.TestCase):
    """洗版判定：decide_upgrade 纯函数 + 规则评分包装。"""

    def test_no_existing_replaces(self):
        action, reason = decide_upgrade(has_existing=False)
        self.assertEqual(action, "replace")
        self.assertIn("无现有版本", reason)

    def test_score_up_replaces_score_down_skips(self):
        action, _ = decide_upgrade(
            has_existing=True, old_score=10, new_score=20)
        self.assertEqual(action, "replace")
        action, reason = decide_upgrade(
            has_existing=True, old_score=20, new_score=10)
        self.assertEqual(action, "skip")
        self.assertIn("评分降低", reason)

    def test_equal_score_bigger_file_replaces_small_gain_skips(self):
        action, _ = decide_upgrade(
            has_existing=True, old_score=10, new_score=10,
            old_size=1_000_000_000, new_size=1_500_000_000,
            old_file_name="old.1080p.mkv",
            new_file_name="new.2160p.mkv")
        self.assertEqual(action, "replace")
        action, reason = decide_upgrade(
            has_existing=True, old_score=10, new_score=10,
            old_size=1_000_000_000, new_size=1_050_000_000,
            old_file_name="old.1080p.mkv",
            new_file_name="new.1080p.mkv")
        self.assertEqual(action, "skip")
        self.assertIn("现有版本更优", reason)

    def test_template_conformant_kept_when_no_gain(self):
        action, reason = decide_upgrade(
            has_existing=True, old_score=10, new_score=10,
            old_size=1_000_000_000, new_size=1_010_000_000,
            old_file_name="old.1080p.mkv",
            new_file_name="new.1080p.mkv",
            template_conformant_name="old.1080p.mkv")
        self.assertEqual(action, "skip")
        self.assertIn("已符合当前重命名模板", reason)

    def test_smallest_mode_replaces_only_when_smaller_enough(self):
        policy = UpgradeDecisionPolicy(mode="smallest")
        action, _ = decide_upgrade(
            has_existing=True, old_score=10, new_score=10,
            old_size=1_000_000_000, new_size=500_000_000,
            policy=policy)
        self.assertEqual(action, "replace")
        action, _ = decide_upgrade(
            has_existing=True, old_score=10, new_score=10,
            old_size=1_000_000_000, new_size=950_000_000,
            policy=policy)
        self.assertEqual(action, "skip")

    def test_rule_scoring_wrapper_delegates_to_decide_upgrade(self):
        scoring = UpgradeRuleScoringService.__new__(UpgradeRuleScoringService)
        _set(scoring, "_owner", SimpleNamespace())
        _set(scoring, "_upgrade_mode", "largest")
        _set(scoring, "_quality_min_gain_percent", 10)
        _set(scoring, "_quality_min_gain_mb", 200)
        _set(scoring, "_prefer_template_named_version", True)
        ok, _ = scoring._should_upgrade_candidate(
            old_score=10, new_score=20, has_existing=True)
        self.assertTrue(ok)
        ok, reason = scoring._should_upgrade_candidate(
            old_score=20, new_score=10, has_existing=True)
        self.assertFalse(ok)
        self.assertIn("评分降低", reason)
        ok, _ = scoring._should_upgrade_candidate(
            old_score=0, new_score=0, has_existing=False)
        self.assertTrue(ok)


class FinalizeFailureTests(unittest.TestCase):
    """失败重试记 failed：_finalize_failure 的计数与判死。"""

    def _service(self):
        svc = PostprocessService.__new__(PostprocessService)
        _set(svc, "_owner", None)
        _set(svc, "_FINALIZE_MAX_FAILURES", 5)
        _set(svc, "_FINALIZE_MAX_FAILURES_LOCAL", 2)
        return svc

    def test_local_task_dies_after_two_failures(self):
        svc = self._service()
        item = {"task_type": "share", "file_name": "a.mkv",
                "fail_count": 0}
        self.assertFalse(svc._finalize_failure(item, "k1"))
        self.assertEqual(item["fail_count"], 1)
        self.assertNotIn("finalize_dead", item)
        self.assertTrue(svc._finalize_failure(item, "k1"))
        self.assertTrue(item["finalize_dead"])
        self.assertEqual(item["next_check_at"], 0.0)

    def test_offline_task_dies_after_five_failures(self):
        svc = self._service()
        item = {"task_type": "magnet", "file_name": "b.mkv",
                "fail_count": 0}
        for _ in range(4):
            self.assertFalse(svc._finalize_failure(item, "k2"))
        self.assertEqual(item["fail_count"], 4)
        self.assertTrue(svc._finalize_failure(item, "k2"))
        self.assertTrue(item["finalize_dead"])

    def test_locate_timeout_dies_even_below_threshold(self):
        svc = self._service()
        item = {"task_type": "share", "file_name": "c.mkv",
                "fail_count": 0}
        dead = svc._finalize_failure(
            item, "k3", now=1000.0, ready_at=0.0, timeout_seconds=120.0)
        self.assertTrue(dead)
        self.assertNotIn("finalize_dead", item)


class TerminalQueueTests(unittest.TestCase):
    """终态 STRM 队列：入队 → 状态流转 → 终态事件。"""

    def setUp(self):
        self.events = []
        self.unsubscribe = _terminal.subscribe_terminal_event(
            self.events.append)

    def tearDown(self):
        self.unsubscribe()

    def test_state_machine_transitions(self):
        self.assertTrue(_terminal.can_transition("pending", "running"))
        self.assertTrue(_terminal.can_transition("running", "done"))
        self.assertTrue(_terminal.can_transition("running", "failed"))
        self.assertTrue(_terminal.can_transition("failed", "pending"))
        self.assertFalse(_terminal.can_transition("done", "failed"))
        self.assertFalse(_terminal.can_transition("done", "pending"))
        self.assertTrue(_terminal.can_transition("running", "running"))

    def test_state_of_legacy_records(self):
        self.assertEqual(_terminal.state_of({}), "pending")
        self.assertEqual(_terminal.state_of({"state": "running"}), "running")
        self.assertEqual(
            _terminal.state_of({"finalize_dead": True}), "failed")
        self.assertEqual(_terminal.state_of(None), "pending")

    def test_enqueue_marks_pending_and_complete_emits_done(self):
        store, get_data, save_data = _dict_store()
        queue = TerminalQueue(get_data=get_data, save_data=save_data)
        record = {"file_name": "a.mkv", "cloud_dir": "/115/剧集"}
        queue.stamp_pending(record)
        queue.save_pending({"k1": record})
        self.assertEqual(queue.get_pending("k1")["state"], "pending")
        event = queue.complete("k1", "done")
        self.assertIsNotNone(event)
        self.assertEqual(event.outcome, "done")
        self.assertEqual(event.status, "成功")
        self.assertEqual(event.pending_key, "k1")
        self.assertEqual(queue.get_pending("k1"), None)
        terminal = queue.get_terminal("k1")
        self.assertIsNotNone(terminal)
        self.assertEqual(terminal["state"], "done")
        self.assertEqual(terminal["file_name"], "a.mkv")
        self.assertEqual(len(self.events), 1)
        self.assertIs(self.events[0], event)

    def test_complete_failed_and_illegal_retransition(self):
        store, get_data, save_data = _dict_store()
        queue = TerminalQueue(get_data=get_data, save_data=save_data)
        queue.save_pending({"k2": {"file_name": "b.mkv"}})
        event = queue.complete("k2", "failed", reason="定位失败")
        self.assertEqual(event.outcome, "failed")
        self.assertEqual(event.status, "失败")
        self.assertEqual(event.reason, "定位失败")
        self.assertEqual(queue.get_terminal("k2")["state"], "failed")
        # 已终态的记录不在待处理表，再终态返回 None、不发事件。
        self.assertIsNone(queue.complete("k2", "done"))
        self.assertEqual(len(self.events), 1)

    def test_terminal_history_is_bounded(self):
        store, get_data, save_data = _dict_store()
        queue = TerminalQueue(
            get_data=get_data, save_data=save_data, history_limit=3)
        for index in range(5):
            queue.save_pending({f"k{index}": {"file_name": f"{index}.mkv"}})
            queue.complete(f"k{index}", "done")
        history = queue.load_terminal_history()
        self.assertEqual(sorted(history), ["k2", "k3", "k4"])

    def test_subscriber_exception_does_not_block_emit(self):
        def _boom(event):
            raise RuntimeError("订阅方炸了")

        unsubscribe = _terminal.subscribe_terminal_event(_boom)
        try:
            store, get_data, save_data = _dict_store()
            queue = TerminalQueue(get_data=get_data, save_data=save_data)
            queue.save_pending({"k9": {"file_name": "x.mkv"}})
            event = queue.complete("k9", "done")
            self.assertIsNotNone(event)
            self.assertEqual(len(self.events), 1)
        finally:
            unsubscribe()

    def test_enqueue_batch_through_sync_handler_marks_pending(self):
        handler, store = _new_handler_with_store()
        mediainfo = _fake_mediainfo()
        items = [{
            "result_key": "r1",
            "share_url": "https://pan.quark.cn/s/abc",
            "cloud_dir": "/115/媒体库/剧集",
            "file_name": "S01E01.mkv",
            "source_sha1": "",
            "file_size": 100,
            "staging_dir": "",
            "staging_name": "",
            "success_episodes": [1],
            "notification_episodes": [1],
        }]
        result = handler._queue_file_finalize_batch(
            items, mediainfo, subscribe_id=7, season=1, sub_key="test")
        self.assertEqual(set(result), {"r1"})
        pending_key = result["r1"]
        self.assertTrue(pending_key)
        pending = store[SyncHandler._OFFLINE_PENDING_KEY]
        self.assertEqual(pending[pending_key]["state"], "pending")
        self.assertEqual(pending[pending_key]["subscribe_id"], 7)
        self.assertEqual(pending[pending_key]["fail_count"], 0)

    def test_generate_or_queue_delegates_to_terminal_queue(self):
        handler, store = _new_handler_with_store()
        _set(handler, "_generate_strm", lambda *a, **k: None)
        mediainfo = _fake_mediainfo()
        strm_path, pending_key = handler._generate_or_queue_strm(
            "https://pan.quark.cn/s/abc", "/115/媒体库/剧集",
            "S01E01.mkv", mediainfo, staging_dir="/115/转存",
            staging_name="S01E01.mkv", subscribe_id=7, season=1)
        self.assertIsNone(strm_path)
        self.assertTrue(pending_key)
        pending = store[SyncHandler._OFFLINE_PENDING_KEY]
        self.assertEqual(pending[pending_key]["state"], "pending")

    def test_write_terminal_state_emits_event_and_stamps_record(self):
        handler, store = _new_handler_with_store()
        mediainfo = _fake_mediainfo()
        result = handler._queue_file_finalize_batch(
            [{
                "result_key": "r1",
                "share_url": "https://pan.quark.cn/s/abc",
                "cloud_dir": "/115/媒体库/剧集",
                "file_name": "S01E01.mkv",
                "source_sha1": "",
                "file_size": 100,
                "staging_dir": "",
                "staging_name": "",
                "success_episodes": [1],
                "notification_episodes": [1],
            }],
            mediainfo, subscribe_id=7, season=1, sub_key="test")
        pending_key = result["r1"]
        item = store[SyncHandler._OFFLINE_PENDING_KEY][pending_key]
        svc = PostprocessService.__new__(PostprocessService)
        _set(svc, "_owner", None)
        _set(svc, "_terminal_queue", handler._terminal_queue)
        ok = svc._write_terminal_state(item, pending_key, "成功")
        self.assertTrue(ok)
        self.assertEqual(item["state"], "done")
        self.assertEqual(len(self.events), 1)
        self.assertEqual(self.events[0].pending_key, pending_key)
        self.assertEqual(self.events[0].outcome, "done")
        terminal = handler._terminal_queue.get_terminal(pending_key)
        self.assertIsNotNone(terminal)
        self.assertEqual(terminal["state"], "done")

    def test_write_terminal_state_skips_event_for_user_cancel(self):
        svc = PostprocessService.__new__(PostprocessService)
        _set(svc, "_owner", None)
        store, get_data, save_data = _dict_store()
        _set(svc, "_terminal_queue", TerminalQueue(
            get_data=get_data, save_data=save_data))
        item = {"share_url": "https://pan.quark.cn/s/abc",
                "file_name": "S01E01.mkv", "cloud_dir": "/115/剧集",
                "staging_name": "S01E01.mkv", "file_size": 100,
                "source_sha1": "", "task_type": "share"}
        ok = svc._write_terminal_state(
            item, "k-cancel", "失败", "后处理任务已由用户删除",
            sync_monitor=False)
        self.assertTrue(ok)
        self.assertEqual(self.events, [])

    def test_prepare_context_stamps_running_on_due_items(self):
        store, get_data, save_data = _dict_store()
        queue = TerminalQueue(get_data=get_data, save_data=save_data)
        record = {"file_name": "S01E01.mkv", "task_type": "share",
                  "next_check_at": 0, "subscribe_id": 0,
                  "share_url": "https://pan.quark.cn/s/abc",
                  "cloud_dir": "/115/剧集", "staging_dir": "/115/剧集",
                  "staging_name": "S01E01.mkv"}
        queue.stamp_pending(record)
        queue.save_pending({"k-run": record})
        svc = PostprocessService.__new__(PostprocessService)
        _set(svc, "_owner", None)
        _set(svc, "_get_data", get_data)
        _set(svc, "_save_data", save_data)
        _set(svc, "_save_offline_pending",
              lambda pending: save_data(
                  SyncHandler._OFFLINE_PENDING_KEY, pending))
        _set(svc, "_cloud_directories", SimpleNamespace())
        _set(svc, "_cloud_query", SimpleNamespace())
        _set(svc, "_cloud_mutations", SimpleNamespace())
        _set(svc, "_offline_pending_lock", threading.RLock())
        _set(svc, "_terminal_queue", queue)
        _set(svc, "_OFFLINE_PENDING_KEY", SyncHandler._OFFLINE_PENDING_KEY)
        _set(svc, "_OFFLINE_MONITOR_LEASE_SECONDS", 900)
        ctx = svc._prepare_postprocess_context()
        self.assertIsNotNone(ctx)
        self.assertEqual(ctx.due_keys, ["k-run"])
        self.assertEqual(ctx.pending["k-run"]["state"], "running")
        self.assertTrue(ctx.pending["k-run"].get("_monitor_token"))


if __name__ == "__main__":
    unittest.main()
