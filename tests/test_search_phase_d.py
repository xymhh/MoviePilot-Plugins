"""阶段 D（搜索）单测：新 search 模块（SearchService，旧名 SearchHandler）。

用仓库 tests/ 的 mock 环境 + unittest 跑（pytest 跑不起来）。
不发任何真实网络请求：搜索源一律用 FakeProvider / FakeService 替身。

覆盖：
- 多源搜索合并与评分排序（search_sources + _prefilter_resource_order；
  重复的源名只查一次；不支持的类型 / 未覆盖目标集数的候选被滤掉）
- PanSou 接入（真实 build_search_provider + MAGNET_CAPABILITIES；
  15 个源目录里 14 个可查 + tgchannels 只推不搜）
- 网盘搜索替代的时段门禁（默认 18:00–23:59；block_system_subscribe
  开则全天接管；插件未启用则不接管）
- search_resources 已删、无残留（类上无此方法；新文件源码里无此名字；
  handlers/search/ 目录已删）
- SearchHandler 别名可用（SearchHandler is SearchService）
- 0 个新增 @classmethod（只剩搬家前就有的两个合法 cls 首参方法）
"""

from __future__ import annotations

import ast
import os
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from plugin_env import (  # noqa: E402
    REPO_ROOT,
    OwnerDelegator,
    ensure_package,
    install_app_mocks,
    load_module,
    register_mock,
    register_module,
    register_package,
    resolve_component,
    set_media_type,
)

PLUGIN_DIR = os.path.join(REPO_ROOT, "plugins.v3/cloudsubscribex")
SEARCH_DIR = os.path.join(PLUGIN_DIR, "search_core")
SERVICE_PATH = os.path.join(SEARCH_DIR, "service.py")
PLATFORM_RULES_PATH = os.path.join(SEARCH_DIR, "platform_rules.py")

MEDIA_TYPE = None

_SAVED_MODULES = {}


def _save_module(name):
    if name not in _SAVED_MODULES:
        _SAVED_MODULES[name] = sys.modules.get(name)


def tearDownModule():
    for _name, _mod in _SAVED_MODULES.items():
        if _mod is None:
            sys.modules.pop(_name, None)
        else:
            sys.modules[_name] = _mod


class _FakeTTLCache(dict):
    """create_platform_ttl_cache 的最小 dict 实现（ttl 不生效，只存取）。"""

    def __init__(self, *args, **kwargs):
        super().__init__()

    def set(self, key, value, ttl=None):
        self[key] = value


def _fake_ttl_cache_factory(*args, **kwargs):
    return _FakeTTLCache()


class _FakeBreaker:
    """SEARCH_CIRCUIT_BREAKER 的桩：默认全部放行，并记录调用。"""

    def __init__(self):
        self.calls = []

    def configure(self, enabled=True, failure_threshold=3, cooldown_seconds=60):
        self.calls.append(("configure", enabled, failure_threshold, cooldown_seconds))

    def can_execute(self, source):
        return True

    def record_success(self, source):
        self.calls.append(("success", source))

    def record_failure(self, source, reason=""):
        self.calls.append(("failure", source, reason))

    def get_state(self, source):
        return SimpleNamespace(value="closed")

    def get_cooldown_remaining(self, source):
        return 0.0


class _CooldownError(Exception):
    """search.http_client.RequestGateCooldown 的桩。"""


class _FakeProvider:
    """SearchRegistry 里单个搜索源的替身。"""

    def __init__(self, key, candidates, policy=None):
        self.key = key
        self.name = key.upper()
        self._candidates = list(candidates)
        self.policy = policy
        self.search_calls = 0

    def search(self, query):
        self.search_calls += 1
        return [dict(item) for item in self._candidates]

    def supports(self, capability):
        return False


class _FakeRegistry:
    """SearchService 持有的注册表替身。"""

    def __init__(self, providers):
        self._providers = dict(providers)

    def get(self, key):
        return self._providers[key]

    def available(self):
        return list(self._providers.values())


class _EmptyScanner:
    """SearchSourceRegistry 的桩：SearchService 构造时不扫真实源目录。"""

    @staticmethod
    def get_definitions():
        return []


def _load_modules():
    """加载阶段 D 搜索链用到的真实模块 + 全部外部桩。"""
    global MEDIA_TYPE
    install_app_mocks()
    MEDIA_TYPE = set_media_type()

    # app.schemas.TorrentInfo 的最小替身：按传入字段存属性。
    # 真实 MP 的 TorrentInfo 是 dataclass；MagicMock 调用后不存字段，
    # _filter_by_platform_rules 里 t.page_url 永远对不上 resource_by_url。
    # 单跑时 app.db 不在，_platform_rule_groups 抛 ImportError 走回退才
    # 碰巧通过；全量进程里别的测试一旦装好 app.db.systemconfig_oper 桩，
    # rule_groups 为空就走早返分支把候选全滤掉。
    class _StubTorrentInfo:
        def __init__(self, **kwargs):
            self.__dict__.update(kwargs)

    ensure_package("app.schemas").TorrentInfo = _StubTorrentInfo

    for name in (
        "app.core.config",
        "app.utils",
        "app.utils.string",
        "cloudsubscribex.core",
        "cloudsubscribex.core.search",
        "cloudsubscribex.core.definitions",
        "cloudsubscribex.core.media",
        "cloudsubscribex.core.services.subscription",
        "cloudsubscribex.search",
        "cloudsubscribex.search_core.provider",
        "cloudsubscribex.search_core.scanner",
        "cloudsubscribex.search_core.registry",
        "cloudsubscribex.search_core.types",
        "cloudsubscribex.search_core.matching",
        "cloudsubscribex.search_core.service",
        "cloudsubscribex.search_core.platform_rules",
        "cloudsubscribex.search_core.dian115",
        "cloudsubscribex.search_core.hdhaven",
        "cloudsubscribex.search_core.hdhive",
        "cloudsubscribex.search_core.pansou",
        "cloudsubscribex.search_core.mikan.service",
        "cloudsubscribex.search_core.http_client",
        "cloudsubscribex.utils.cache",
    ):
        _save_module(name)

    # app.core.config.settings：真实 subscription.py 读 settings.TZ。
    register_module(
        "app.core.config", settings=SimpleNamespace(TZ="Asia/Shanghai")
    )
    # app.utils.string：真实 platform_rules.py 在模块期导入它。
    register_module("app.utils", package=True)
    register_module("app.utils.string", StringUtils=MagicMock())

    # cloudsubscribex.core 占位包：装上 SearchService 从 ..core 导入的名字。
    core = ensure_package("cloudsubscribex.core")
    core.OwnerDelegator = OwnerDelegator
    core.get_component = MagicMock()
    core.resolve_component = resolve_component

    core_search = load_module(
        "cloudsubscribex.core.search",
        "plugins.v3/cloudsubscribex/core/search.py",
    )
    definitions = load_module(
        "cloudsubscribex.core.definitions",
        "plugins.v3/cloudsubscribex/core/definitions.py",
    )
    core.SEARCH_CIRCUIT_BREAKER = _FakeBreaker()
    core.SearchCapability = core_search.SearchCapability
    core.SearchQuery = core_search.SearchQuery
    core.format_search_label = core_search.format_search_label
    core.format_search_log_prefix = core_search.format_search_log_prefix

    register_module("cloudsubscribex.core.media", tmdb_id_of=lambda subscribe: None)
    register_module(
        "cloudsubscribex.utils.cache",
        create_platform_ttl_cache=_fake_ttl_cache_factory,
    )
    register_module(
        "cloudsubscribex.search_core.http_client", RequestGateCooldown=_CooldownError
    )
    register_mock("cloudsubscribex.search_core.dian115", Dian115SearchService=MagicMock())
    register_mock("cloudsubscribex.search_core.hdhaven", HDHavenSearchService=MagicMock())
    register_mock("cloudsubscribex.search_core.hdhive", HDHiveSearchService=MagicMock())
    register_mock("cloudsubscribex.search_core.pansou", PanSouSearchService=MagicMock())
    register_mock(
        "cloudsubscribex.search_core.mikan.service",
        filter_fansubs=lambda results, **kwargs: list(results),
    )

    # search 包：只给真实 __path__，不执行 search/__init__.py。
    register_package(
        "cloudsubscribex.search", paths=["plugins.v3/cloudsubscribex/search"]
    )

    mods = {}
    mods["core_search"] = core_search
    mods["definitions"] = definitions
    mods["types"] = load_module(
        "cloudsubscribex.search_core.types",
        "plugins.v3/cloudsubscribex/search_core/types.py",
    )
    mods["matching"] = load_module(
        "cloudsubscribex.search_core.matching",
        "plugins.v3/cloudsubscribex/search_core/matching.py",
    )
    mods["provider"] = load_module(
        "cloudsubscribex.search_core.provider",
        "plugins.v3/cloudsubscribex/search_core/provider.py",
    )
    mods["scanner"] = load_module(
        "cloudsubscribex.search_core.scanner",
        "plugins.v3/cloudsubscribex/search_core/scanner.py",
    )
    mods["registry"] = load_module(
        "cloudsubscribex.search_core.registry",
        "plugins.v3/cloudsubscribex/search_core/registry.py",
    )
    mods["platform_rules"] = load_module(
        "cloudsubscribex.search_core.platform_rules",
        "plugins.v3/cloudsubscribex/search_core/platform_rules.py",
    )
    mods["subscription"] = load_module(
        "cloudsubscribex.core.services.subscription",
        "plugins.v3/cloudsubscribex/core/services/subscription.py",
    )
    service = load_module(
        "cloudsubscribex.search_core.service",
        "plugins.v3/cloudsubscribex/search_core/service.py",
    )
    mods["service"] = service
    # SearchService 构造不扫真实源目录、不组装真实客户端。
    service.SearchSourceRegistry = _EmptyScanner
    service.create_search_registry = lambda owner: _FakeRegistry({})
    return mods


_MODS = _load_modules()
SearchService = _MODS["service"].SearchService
SearchHandler = _MODS["service"].SearchHandler
core_search = _MODS["core_search"]
provider_module = _MODS["provider"]
scanner_module = _MODS["scanner"]
registry_module = _MODS["registry"]
subscription_module = _MODS["subscription"]
SearchCapability = core_search.SearchCapability


def _mediainfo(title="测试剧集"):
    return SimpleNamespace(title=title, tmdb_id=123, year=2024)


def _candidate(**overrides):
    item = {
        "title": "测试剧集 S01E01",
        "resource_type": "115",
        "url": "https://115.com/s/abc",
        "preview_episodes": {"1": [1, 2]},
        "update_time": "2026-01-01",
    }
    item.update(overrides)
    return item


def _make_handler(providers, order, **kwargs):
    """用 FakeRegistry 构造 SearchService（不碰真实搜索源）。"""
    params = {
        "search_source_order": list(order),
        "search_concurrency": 2,
        "search_cache_enabled": False,
    }
    params.update(kwargs)
    handler = SearchService(plugin=None, **params)
    # 构造时 create_search_registry 已被换成桩注册表，这里直接换成可控的。
    handler._search_registry = _FakeRegistry(providers)
    return handler


# ------------------------------------------------------------------ 别名与删除
class AliasAndRemovalTest(unittest.TestCase):
    def test_search_handler_is_alias_of_search_service(self):
        self.assertIs(SearchHandler, SearchService)
        # 注意：不要用 sys.modules 查——同进程里订阅路单测在模块级把
        # cloudsubscribex.search_core.service 换成桩（其 engine/service.py
        # 的首选导入命中桩），unittest 先 import 全部测试模块再跑用例，
        # 到这里 sys.modules 已是桩。_MODS["service"] 就是本文件加载的
        # 真实模块对象，断言它等价。
        self.assertIs(
            _MODS["service"].SearchHandler,
            SearchService,
        )

    def test_search_resources_method_is_gone(self):
        self.assertFalse(hasattr(SearchService, "search_resources"))
        with open(SERVICE_PATH, encoding="utf-8") as handle:
            source = handle.read()
        self.assertNotIn("search_resources", source)

    def test_no_new_classmethod(self):
        # 搬家前就有的两个合法 cls 首参方法；不许新增，更不许出现
        # @classmethod + 首参 self 的错标（core/api/sync.py:206 同款）。
        for path, expected in (
            (SERVICE_PATH, {"_resource_availability_order", "_resource_target_coverage"}),
            (PLATFORM_RULES_PATH, set()),
        ):
            with open(path, encoding="utf-8") as handle:
                tree = ast.parse(handle.read())
            found = {}
            for node in ast.walk(tree):
                if not isinstance(node, ast.ClassDef):
                    continue
                for item in node.body:
                    if not isinstance(item, ast.FunctionDef):
                        continue
                    for deco in item.decorator_list:
                        if isinstance(deco, ast.Name) and deco.id == "classmethod":
                            args = [arg.arg for arg in item.args.args]
                            found[item.name] = args[0] if args else None
            self.assertEqual(set(found), expected, path)
            for name, first_arg in found.items():
                self.assertEqual(first_arg, "cls", f"{path}:{name}")

    def test_callers_rewired_to_search_service(self):
        with open(os.path.join(PLUGIN_DIR, "core", "api", "search.py"), encoding="utf-8") as handle:
            api_source = handle.read()
        self.assertIn("from ...search_core.service import SearchHandler", api_source)
        self.assertNotIn("handlers.search", api_source)
        with open(os.path.join(PLUGIN_DIR, "handlers", "__init__.py"), encoding="utf-8") as handle:
            handlers_source = handle.read()
        self.assertIn("from ..search_core.service import SearchHandler", handlers_source)
        self.assertNotIn("from .search import", handlers_source)


# ------------------------------------------------------------------ 多源搜索
class MultiSourceSearchTest(unittest.TestCase):
    def test_search_sources_merges_and_scores(self):
        pansou = _FakeProvider(
            "pansou",
            [
                _candidate(title="测试剧集 S01E01 115版"),
                _candidate(title="测试剧集 S01E01 ed2k版", resource_type="ed2k"),
                # 不支持的类型：滤掉。
                _candidate(title="测试剧集 S01E01 未知类型", resource_type="quark"),
                # 未覆盖目标集数：滤掉。
                _candidate(
                    title="测试剧集 S01E03",
                    preview_episodes={"1": [3]},
                ),
            ],
            policy=core_search.SearchPolicy(),
        )
        seedhub = _FakeProvider(
            "seedhub",
            [_candidate(title="测试剧集 S01E01 合集", is_pack=True)],
            policy=core_search.SearchPolicy(),
        )
        handler = _make_handler(
            {"pansou": pansou, "seedhub": seedhub},
            ["pansou", "seedhub"],
        )
        results = handler.search_sources(
            ["pansou", "pansou", "seedhub"],
            _mediainfo(),
            MEDIA_TYPE.TV,
            season=1,
            target_episodes=[1, 2],
            apply_platform_rules=True,
        )
        # 重复的源名只查一次；两个源的结果都按源 key 合并返回。
        self.assertEqual(pansou.search_calls, 1)
        self.assertEqual(seedhub.search_calls, 1)
        self.assertEqual(set(results), {"pansou", "seedhub"})
        # pansou：未知类型与未覆盖集数的候选被滤掉，115 排在 ed2k 前面。
        self.assertEqual(
            [item["title"] for item in results["pansou"]],
            ["测试剧集 S01E01 115版", "测试剧集 S01E01 ed2k版"],
        )
        self.assertEqual(
            [item["title"] for item in results["seedhub"]],
            ["测试剧集 S01E01 合集"],
        )

    def test_prefilter_sorts_by_score_key(self):
        handler = _make_handler({}, [])
        ordered = handler._prefilter_resource_order(
            [
                _candidate(title="ed2k版", resource_type="ed2k"),
                _candidate(title="115合集", is_pack=True),
                _candidate(title="115普通版"),
                _candidate(title="115需解锁", url="", need_unlock=True),
            ],
            season=1,
            target_episodes=[1, 2],
        )
        self.assertEqual(
            [item["title"] for item in ordered],
            ["115合集", "115普通版", "115需解锁", "ed2k版"],
        )

    def test_prefilter_drops_unsupported_and_uncovered(self):
        handler = _make_handler({}, [])
        ordered = handler._prefilter_resource_order(
            [
                _candidate(title="115版"),
                # 不在资源类型顺序表里：滤掉。
                _candidate(title="未知类型", resource_type="quark"),
                # 预览集数未覆盖目标集数：滤掉。
                _candidate(title="未覆盖", preview_episodes={"1": [3]}),
                # 无预览信息：保留（覆盖未知，不断言缺失）。
                _candidate(title="无预览", preview_episodes=None),
            ],
            season=1,
            target_episodes=[1, 2],
        )
        self.assertEqual(
            [item["title"] for item in ordered],
            ["115版", "无预览"],
        )

    def test_get_enabled_sources_respects_registry_and_movie_filter(self):
        pansou = _FakeProvider("pansou", [], policy=core_search.SearchPolicy())
        mikan = _FakeProvider("mikan", [], policy=core_search.SearchPolicy())
        handler = _make_handler(
            {"pansou": pansou, "mikan": mikan},
            ["pansou", "mikan", "hdhive"],
        )
        self.assertEqual(
            handler.get_enabled_sources(), ["pansou", "mikan"]
        )
        # 电影排除纯番剧源 mikan。
        self.assertEqual(
            handler.get_enabled_sources(MEDIA_TYPE.MOVIE), ["pansou"]
        )


# ------------------------------------------------------------------ PanSou 与源口径
def _declared_capabilities(definition_path):
    """读 definition.py 里类级 capabilities 的字面量；没声明按基类默认算 query。"""
    with open(definition_path, encoding="utf-8") as handle:
        tree = ast.parse(handle.read())
    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef):
            continue
        for stmt in node.body:
            if not isinstance(stmt, ast.AnnAssign):
                continue
            target = stmt.target
            if not isinstance(target, ast.Name) or target.id != "capabilities":
                continue
            value = stmt.value
            if isinstance(value, ast.Call) and getattr(value.func, "id", "") == "frozenset":
                arg = value.args[0]
                if isinstance(arg, (ast.Set, ast.List, ast.Tuple)):
                    return {elt.value for elt in arg.elts}
    return {"query"}


class SourceCatalogTest(unittest.TestCase):
    def test_fourteen_queryable_sources_plus_pansou(self):
        source_ids = []
        capabilities = {}
        for name in sorted(os.listdir(SEARCH_DIR)):
            definition_path = os.path.join(SEARCH_DIR, name, "definition.py")
            if not os.path.isfile(definition_path):
                continue
            source_ids.append(name)
            capabilities[name] = _declared_capabilities(definition_path)
        self.assertEqual(len(source_ids), 15)
        queryable = {
            source for source, caps in capabilities.items() if "query" in caps
        }
        self.assertEqual(len(queryable), 14)
        self.assertIn("pansou", queryable)
        self.assertEqual(
            {source for source, caps in capabilities.items() if "query" not in caps},
            {"tgchannels"},
        )
        self.assertEqual(capabilities["tgchannels"], {"push", "notify"})

    def test_registry_skips_push_only_source(self):
        scanner_cls = scanner_module.SearchSourceRegistry
        saved = (
            dict(scanner_cls._definitions),
            scanner_cls._scanned,
            scanner_cls._ordered_definitions,
            dict(scanner_cls._last_registry_outcome),
        )
        try:
            definitions_mod = _MODS["definitions"]

            class _FakeService:
                def search(self, query):
                    return []

                def clear_cache(self):
                    return 0

            class _QueryDef(definitions_mod.SearchSourceDefinition):
                id = "fake-query"
                name = "Fake Query"
                capabilities = frozenset({"query"})

                @classmethod
                def create_client(cls, config, context):
                    return object()

                @classmethod
                def create_service(cls, client, config, context):
                    return _FakeService()

                @classmethod
                def create_provider(cls, service, client, config, context):
                    return provider_module.build_search_provider(
                        key=cls.id,
                        name=cls.name,
                        resource_types={"magnet"},
                        service=service,
                        capabilities=provider_module.MAGNET_CAPABILITIES,
                    )

            class _PushDef(definitions_mod.SearchSourceDefinition):
                id = "fake-push"
                name = "Fake Push"
                capabilities = frozenset({"push", "notify"})

            scanner_cls._definitions = {
                "fake-query": _QueryDef,
                "fake-push": _PushDef,
            }
            scanner_cls._scanned = True
            scanner_cls._ordered_definitions = None
            scanner_cls._last_registry_outcome = {}
            registry = registry_module.create_search_registry(SimpleNamespace())
            self.assertEqual(registry.get("fake-query").key, "fake-query")
            self.assertEqual(
                scanner_cls._last_registry_outcome,
                {"fake-query": None, "fake-push": "no-query-capability"},
            )
        finally:
            (
                scanner_cls._definitions,
                scanner_cls._scanned,
                scanner_cls._ordered_definitions,
                scanner_cls._last_registry_outcome,
            ) = saved

    def test_pansou_provider_wired_via_build_search_provider(self):
        class _PanSouService:
            def search(self, query):
                return [_candidate(title="测试剧集 S01E01 PanSou版")]

            def clear_cache(self):
                return 0

        provider = provider_module.build_search_provider(
            key="pansou",
            name="PanSou",
            resource_types={"magnet"},
            service=_PanSouService(),
            capabilities=provider_module.MAGNET_CAPABILITIES,
        )
        self.assertTrue(provider.supports(SearchCapability.RESOURCE_SEARCH))
        self.assertEqual(provider.key, "pansou")
        query = core_search.SearchQuery(
            mediainfo=_mediainfo(),
            media_type=MEDIA_TYPE.TV,
            season=1,
            target_episodes=(1, 2),
            target_episode_air_dates={},
            subscribe=None,
        )
        self.assertEqual(
            [item["title"] for item in provider.search(query)],
            ["测试剧集 S01E01 PanSou版"],
        )
        # 走 SearchService 单源搜索：PanSou 候选能出来。
        handler = _make_handler(
            {"pansou": provider}, ["pansou"]
        )
        results = handler.search_single_source(
            "pansou",
            _mediainfo(),
            MEDIA_TYPE.TV,
            season=1,
            target_episodes=[1, 2],
            apply_platform_rules=False,
        )
        self.assertEqual(
            [item["title"] for item in results],
            ["测试剧集 S01E01 PanSou版"],
        )


# ------------------------------------------------------------------ 时段门禁
class TakeoverTimeGateTest(unittest.TestCase):
    def _control(self, **overrides):
        service = subscription_module.SubscriptionControlService
        control = object.__new__(service)
        object.__setattr__(control, "_enabled", True)
        object.__setattr__(control, "_block_system_subscribe", False)
        object.__setattr__(control, "_block_start_time", "18:00")
        object.__setattr__(control, "_block_end_time", "23:59")
        object.__setattr__(control, "_subscribe_filter_mode", "exclude")
        object.__setattr__(control, "_exclude_subscribes", [])
        object.__setattr__(control, "_include_subscribes", [])
        for key, value in overrides.items():
            object.__setattr__(control, key, value)
        return control

    def test_default_window_18_to_2359(self):
        control = self._control()
        for inside in ("18:00", "20:30", "23:59"):
            self.assertTrue(
                control._is_time_in_block(inside), inside
            )
        for outside in ("00:00", "12:00", "17:59"):
            self.assertFalse(
                control._is_time_in_block(outside), outside
            )

    def test_block_system_subscribe_on_means_all_day(self):
        control = self._control(_block_system_subscribe=True)
        # block 开时 _is_time_in_block 本身不生效（只在 OFF 时判断时段），
        # 但接管全天激活，不走时段判断。
        self.assertFalse(control._is_time_in_block("12:00"))
        self.assertTrue(control._is_takeover_active())

    def test_takeover_inactive_when_plugin_disabled(self):
        control = self._control(_enabled=False, _block_system_subscribe=True)
        self.assertFalse(control._is_takeover_active())

    def test_cross_midnight_window(self):
        control = self._control(
            _block_start_time="22:00", _block_end_time="06:00"
        )
        for inside in ("22:00", "23:30", "03:00", "06:00"):
            self.assertTrue(control._is_time_in_block(inside), inside)
        self.assertFalse(control._is_time_in_block("12:00"))


if __name__ == "__main__":
    unittest.main()
