"""TMDB 媒体候选查询的类型兜底测试。

前端「一键转存」在**没有选中媒体上下文**时，会默认按电视剧反查 TMDB
（``media_type=tv``）。此前 ``api_vue_search_tmdb_candidates`` 会严格按类型过滤
候选，电影因此被全部挡掉 → 前端拿不到 tmdb_id → 提交后后端返回
「请选择订阅或有效的 TMDB 媒体」。

本测试固定新行为：按类型查不到时不直接返回空，而是放宽类型返回候选
（若用户所需类型有命中，仍只返回该类型，保持原语义）。
"""

import sys
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock

from plugin_env import (
    OwnerDelegator,
    install_app_mocks,
    load_module,
    register_mock,
    register_module,
    set_media_type,
)

# 这里注册的是 placeholders；加载完 search.py 必须把 cloudsubscribex.core.config
# 还原，否则同进程内后续用例拿到缺属性的假 config，`from .core.config import ...`
# 会 ImportError（1.12.20 白名单/参数表顶层 import 触发）。只还原 config 这
# 一个模块——其它占位模块保持原样：宽幅还原会改写别的用例依赖的全局状态，
# 全量曾因此坏过 manual_subscribe/tmdb_tag（core.media 的 media_identity
# 被换成无返回值的 MagicMock）。
_CONFIG_BEFORE_STUBS = sys.modules.get("cloudsubscribex.core.config")

# ---- app.* 占位依赖 ----
register_module("app", package=True)
install_app_mocks(
    "app.core.config", "app.core.cache", "app.core.context", "app.core.metainfo",
    "app.helper", "app.helper.mediaserver", "app.helper.browser", "app.application", "app.adapters",
    "app.modules", "app.modules.filemanager",
    "app.modules.filemanager.transhandler", "app.db", "app.db.models",
    "app.db.models.subscribe",
    "app.db.subscribe_oper", "app.utils", "app.utils.http", "app.utils.string",
)
register_module("app.core", package=True)
register_mock("app.core.config", global_vars=MagicMock(), settings=MagicMock())
register_mock("app.core.context")
register_mock("app.core.metainfo")
register_module("app.db", package=True, SessionFactory=MagicMock())
register_mock("app.db.subscribe_oper")
register_module("app.log", logger=MagicMock())
register_module("app.schemas", package=True, MediaInfo=MagicMock(), TorrentInfo=MagicMock())
register_module("app.utils", package=True)
register_mock("app.utils.string")

MEDIA_TYPE = set_media_type()

# ---- cloudsubscribex.* 占位依赖 ----
register_module("cloudsubscribex", package=True)
register_module(
    "cloudsubscribex.core",
    package=True,
    OwnerDelegator=OwnerDelegator,
    SearchCapability=MagicMock(),
    CloudDriveCapability=MagicMock(),
    SEARCH_CIRCUIT_BREAKER=MagicMock(),
    SearchCandidate=dict,
    SearchCapabilityError=type("SearchCapabilityError", (RuntimeError,), {}),
    SearchQuery=dict,
    SearchProvider=object,
    SearchRegistry=MagicMock(),
    format_search_label=lambda value: str(value),
    format_search_log_prefix=lambda value: str(value),
    normalize_search_candidate=lambda value: value,
    resolve_component=lambda *a, **k: MagicMock(),
    get_component=lambda *a, **k: MagicMock(),
)
register_module("cloudsubscribex.core.cloud", CloudDriveCapability=MagicMock())
# 1.9.85：core/api/*.py 改为直连子模块（消除 core.api <-> core 的导入环），
# 测试桩要跟着注册子模块属性，否则 from ..delegation / ..search 取不到符号。
register_module(
    "cloudsubscribex.core.delegation",
    OwnerDelegator=OwnerDelegator,
    resolve_component=lambda *a, **k: MagicMock(),
    get_component=lambda *a, **k: MagicMock(),
)
register_module(
    "cloudsubscribex.core.search",
    SearchCapability=MagicMock(),
    SearchCapabilityError=type("SearchCapabilityError", (RuntimeError,), {}),
    SEARCH_CIRCUIT_BREAKER=MagicMock(),
    SearchCandidate=dict,
    SearchQuery=dict,
    format_search_label=lambda value: str(value),
    format_search_log_prefix=lambda value: str(value),
    normalize_search_candidate=lambda value: value,
)
register_module(
    "cloudsubscribex.core.api.page",
    _platform_image_url=MagicMock(return_value=""),
)
register_module(
    "cloudsubscribex.core.media",
    apply_media_identity=MagicMock(),
    get_subscribe_by_media=MagicMock(),
    legacy_media_ids=MagicMock(),
    media_identity=MagicMock(),
    recognize_media=MagicMock(),
    search_medias=MagicMock(),
    tmdb_id_of=MagicMock(),
    tmdb_identity_update=MagicMock(),
)
register_module("cloudsubscribex.core.config", UIConfig=MagicMock())
register_module("cloudsubscribex.handlers.search", SearchHandler=MagicMock())
register_module("cloudsubscribex.search_core.hdhive", HDHIVE_DETAIL_RESOURCE_TYPES=set())
register_module("cloudsubscribex.search_core.magnet", parse_size_str=MagicMock())
register_module(
    "cloudsubscribex.search_core.matching",
    extract_resource_tags=MagicMock(),
    positive_ints=lambda values: sorted({int(v) for v in (values or []) if str(v).isdigit() and int(v) > 0}),
    unique_texts=lambda values: list(dict.fromkeys(values or [])),
    is_anime_media=MagicMock(return_value=False),
)
register_module(
    "cloudsubscribex.search_core.scanner",
    SearchSourceRegistry=MagicMock(),
    # checkin/registry.py 模块级 import 该名字（_collect_checkin_definitions
    # 迭代其返回值）；占位须补齐，否则单独跑本文件在 core/api/search.py
    # 的导入链上报 ImportError。
    get_search_source_definitions=lambda: [],
)
register_module(
    "cloudsubscribex.search_core.types",
    PREVIEW_PROVIDER_KEYS=set(),
    PREVIEW_RESOURCE_TYPES=set(),
    RESOURCE_TYPE_ORDER=[],
    RESOURCE_TYPE_PRIORITY={},
    SUPPORTED_RESOURCE_TYPES=set(),
    SUPPORTED_CLOUD_TYPES=(),
    TYPE_HOSTS={},
    configured_resource_types=lambda configured=(): list(configured or ()),
    normalize_resource_type=MagicMock(),
    resource_type_from_url=MagicMock(),
    resource_type_name=MagicMock(),
)
register_module("cloudsubscribex.utils", parse_magnet_metadata=MagicMock(), MediaFileParser=MagicMock())
register_module(
    "cloudsubscribex.utils.http_client",
    build_proxy_url=MagicMock(),
    normalize_proxy_address=MagicMock(return_value=""),
    proxy_server=MagicMock(return_value=""),
    normalize_proxies=MagicMock(),
    request_error_summary=MagicMock(),
    requests=MagicMock(),
    validate_proxy_address=MagicMock(),
)


# v3：search/service.py 会导入多个 provider 服务；测试只关心类型兜底，统一补桩。
for _mod_name, _attrs in {
    "cloudsubscribex.search_core.dian115": ("Dian115SearchService",),
    "cloudsubscribex.search_core.hdhaven": ("HDHavenSearchService",),
    "cloudsubscribex.search_core.hdhive": ("HDHiveSearchService",),
    "cloudsubscribex.search_core.pansou": ("PanSouSearchService",),
    "cloudsubscribex.search_core.registry": ("create_search_registry",),
    "cloudsubscribex.search_core.scanner": ("SearchSourceRegistry",),
    "cloudsubscribex.search_core.http_client": ("RequestGateCooldown",),
    "cloudsubscribex.search_core.mikan.service": ("filter_fansubs",),
}.items():
    _module = sys.modules.get(_mod_name)
    if _module is None:
        import types as _types
        _module = _types.ModuleType(_mod_name)
        sys.modules[_mod_name] = _module
    for _attr in _attrs:
        if not hasattr(_module, _attr):
            setattr(_module, _attr, MagicMock())

search_api_module = load_module(
    "cloudsubscribex.core.api.search",
    "plugins.v3/cloudsubscribex/core/api/search.py",
)

# 只还原 cloudsubscribex.core.config（见文件头注释）。
if _CONFIG_BEFORE_STUBS is None:
    sys.modules.pop("cloudsubscribex.core.config", None)
else:
    sys.modules["cloudsubscribex.core.config"] = _CONFIG_BEFORE_STUBS
    _core_parent = sys.modules.get("cloudsubscribex.core")
    if _core_parent is not None:
        setattr(_core_parent, "config", _CONFIG_BEFORE_STUBS)


def _candidate(media_type, tmdb_id, title, year=2026):
    return SimpleNamespace(
        type=media_type,
        tmdb_id=tmdb_id,
        imdb_id=None,
        tvdb_id=None,
        douban_id=None,
        bangumi_id=None,
        anilist_id=None,
        anidb_id=None,
        title=title,
        original_title=title,
        year=year,
        poster_path="",
        vote_average=7.0,
    )


class TestTmdbCandidateTypeFallback(unittest.TestCase):
    def setUp(self):
        self.api = search_api_module.SearchApi(None)
        self.movie = _candidate(MEDIA_TYPE.MOVIE, 900001, "某电影")
        self.tv = _candidate(MEDIA_TYPE.TV, 900002, "某剧集")

    def test_movie_returned_when_frontend_asks_tv(self):
        """前端默认按电视剧反查、实际是电影时，应放宽类型返回电影候选。"""
        search_api_module.search_medias = lambda *args, **kwargs: [self.movie]
        result = self.api.api_vue_search_tmdb_candidates(
            {"title": "某电影", "media_type": "tv"}
        )
        self.assertTrue(result["success"])
        items = result["data"]["items"]
        self.assertEqual(len(items), 1, "电影候选不应被类型过滤挡掉")
        self.assertEqual(items[0]["tmdb_id"], 900001)
        self.assertEqual(items[0]["media_type"], "movie")

    def test_tv_only_when_tv_candidates_exist(self):
        """按类型有命中时保持原语义：只返回该类型，不放宽。"""
        search_api_module.search_medias = lambda *args, **kwargs: [self.tv, self.movie]
        result = self.api.api_vue_search_tmdb_candidates(
            {"title": "某剧集", "media_type": "tv"}
        )
        items = result["data"]["items"]
        self.assertEqual([item["media_type"] for item in items], ["tv"])
        self.assertEqual(items[0]["tmdb_id"], 900002)

    def test_movie_type_request_keeps_movie(self):
        """明确要求电影时不触发兜底逻辑，行为与之前一致。"""
        search_api_module.search_medias = lambda *args, **kwargs: [self.tv, self.movie]
        result = self.api.api_vue_search_tmdb_candidates(
            {"title": "某电影", "media_type": "movie"}
        )
        items = result["data"]["items"]
        self.assertEqual([item["media_type"] for item in items], ["movie"])
        self.assertEqual(items[0]["tmdb_id"], 900001)

    def test_tmdb_id_filter_still_applies(self):
        """指定 tmdb_id 时仍需精确命中，不能因放宽类型而返回别的媒体。"""
        search_api_module.search_medias = lambda *args, **kwargs: [
            self.tv,
            _candidate(MEDIA_TYPE.MOVIE, 900003, "另一部电影"),
        ]
        result = self.api.api_vue_search_tmdb_candidates(
            {"title": "某电影", "media_type": "tv", "tmdb_id": 111111}
        )
        self.assertEqual(result["data"]["items"], [])


if __name__ == "__main__":
    unittest.main()
