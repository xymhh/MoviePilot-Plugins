"""阶段 E（emby-proxy / mediainfo / notify / telemetry）单测。

用仓库 tests/ 的 mock 环境 + unittest 跑（pytest 跑不起来）。
不发任何真实网络请求：115 客户端、Emby、Webhook 一律用替身；
``fastapi`` / ``jinja2`` 在 oss2-venv 里没有，这里用最小桩模块代替
（只覆盖被测代码用到的构造与属性）。

覆盖：
- Emby 302 反代（``emby/redirect.py``）：pickcode 换链 + 45 分钟缓存、
  HEAD 探测、非法 pickcode、分享换链、无客户端 503、缓存上限 512。
- Emby 反代规则与服务（``emby/rules.py`` / ``emby/proxy.py``）：
  请求分类、PlaybackInfo 改写（仅 STRM 源）、服务 status / 上游回落 /
  STRM 换链命中与未命中透传。
- 媒体信息（``subscribe/engine/mediainfo.py``）：任务名 / 冷却 300 秒 /
  最多 4 次尝试 / Timer 首次 10 秒重试 15 秒、找不到文件重试、任务
  在跑不重复触发；``MediaServerNotifier`` 只委托、不再自带触发实现。
- 通知（``notify/``）：模板只剩 upgrade / checkin / delete 三键，
  organize / transfer / cross_transfer 三键无默认写回；Webhook 发送
  与禁用、URL 脱敏。
- telemetry（``telemetry/`` + 新驱动接线）：计数器 / 快照 / 熔断状态
  查询（开/关与上次触发时间）；新驱动 upload / 秒传 / 分片 / 429
  四处记 ``api_meter``；熔断器打开后 ``last_opened_at`` 可查。
- 全部 handler 一律实例方法：新模块的 API 方法无 ``@classmethod``。
"""

from __future__ import annotations

import asyncio
import importlib.util
import inspect
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace, ModuleType
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__))))

from plugin_env import (  # noqa: E402
    REPO_ROOT,
    install_app_mocks,
    load_module,
    register_package,
    set_media_type,
)

V3_BASE = "plugins.v3/cloudsubscribex"
V3_PKG = "cloudsubscribex"

PICKCODE = "AbcDef12345678901"  # 17 位字母数字
assert len(PICKCODE) == 17


# ---------------------------------------------------------------------- 桩
def _stub_fastapi() -> None:
    """oss2-venv 里没有 fastapi：只桩被测代码用到的名字。"""
    if "fastapi" in sys.modules:
        return
    fastapi = ModuleType("fastapi")

    class Request:  # noqa: D101 - 仅供类型注解与测试构造
        def __init__(self, method="GET", headers=None):
            self.method = method
            self.headers = headers or {}

    class _BaseResponse:
        def __init__(self, status_code=200, content=None, headers=None, **kwargs):
            self.status_code = status_code
            self.content = content
            self.headers = headers or {}
            for key, value in kwargs.items():
                setattr(self, key, value)

        @property
        def body(self) -> bytes:
            # 真实 Starlette Response.body 是渲染后的字节串；
            # api_torrent 测试读 response.body.startswith(b"d")。
            if isinstance(self.content, bytes):
                return self.content
            if self.content is None:
                return b""
            return str(self.content).encode("utf-8")

    class JSONResponse(_BaseResponse):
        def __init__(self, status_code=200, content=None, **kwargs):
            super().__init__(status_code=status_code, content=content, **kwargs)

    class RedirectResponse(_BaseResponse):
        def __init__(self, url="", status_code=302, headers=None, **kwargs):
            super().__init__(status_code=status_code, headers=headers or {}, **kwargs)
            self.url = url

    class Response(_BaseResponse):
        pass

    fastapi.Request = Request
    sys.modules["fastapi"] = fastapi
    responses = ModuleType("fastapi.responses")
    responses.JSONResponse = JSONResponse
    responses.RedirectResponse = RedirectResponse
    responses.Response = Response
    sys.modules["fastapi.responses"] = responses


def _stub_jinja2() -> None:
    """oss2-venv 里没有 jinja2：只桩模板渲染用到的最小子集。

    支持 ``{{ expr }}``（含三元表达式与 ``| join('x')``）、
    ``{% if cond %}...{% endif %}``、``{% for v in seq %}...{% endfor %}``、
    ``jinja2.Template(value)``。
    与真实 jinja2 对齐的两处语义（旧测试覆盖，全量进程里本桩会遮住
    真实 jinja2，必须守住）：
    - 解析期语法错（如 ``{% for x in %}``、未闭合标记）在 from_string
      即报 TemplateError，让 render_template 走兜底分支；
    - 未定义变量渲染为空串（``{{ missing }}`` → ``""``），不抛错。
    """
    if "jinja2" in sys.modules:
        return
    import re

    class TemplateError(Exception):
        pass

    def _validate(source):
        # 解析期校验：真 jinja2 在 from_string 就报语法错。
        pos = 0
        fors = ifs = 0
        while True:
            m = re.search(r"\{\{|\{%", source[pos:])
            if not m:
                break
            start = pos + m.start()
            opener = m.group(0)
            closer = "}}" if opener == "{{" else "%}"
            end = source.find(closer, start + 2)
            if end < 0:
                raise TemplateError(f"未闭合的模板标记：{source[start:start + 20]!r}")
            inner = source[start + 2:end].strip()
            if opener == "{{":
                if not inner:
                    raise TemplateError("空变量标记 {{}}")
            elif inner == "for" or inner.startswith("for "):
                if not re.match(r"\w+\s+in\s+\S", inner[3:].strip()):
                    raise TemplateError(f"for 语法错：{inner!r}")
                fors += 1
            elif inner == "if" or inner.startswith("if "):
                if not inner[2:].strip():
                    raise TemplateError(f"if 语法错：{inner!r}")
                ifs += 1
            elif inner == "endfor":
                fors -= 1
            elif inner == "endif":
                ifs -= 1
            pos = end + 2
        if fors != 0 or ifs != 0:
            raise TemplateError("未闭合的 for/if 块")

    def _join_filter(value, sep=""):
        try:
            return sep.join(str(item) for item in value)
        except TypeError:
            return str(value or "")

    def _eval(expr, context):
        expr = expr.strip()
        expr = re.sub(
            r"(\S+)\s*\|\s*join\(([^)]*)\)",
            lambda m: f"_join({m.group(1)}, {m.group(2) or chr(39) + chr(39)})",
            expr,
        )
        namespace = dict(context)
        namespace["_join"] = _join_filter
        return eval(expr, {"__builtins__": {}}, namespace)  # noqa: S307 - 测试桩

    def _render(source, context):
        # {% for %}（先处理，内层可再含 {{ }} / {% if %}）
        def _for_repl(match):
            var, seq_expr, body = match.groups()
            try:
                seq = _eval(seq_expr, context)
            except Exception:
                return ""
            out = []
            for item in seq or []:
                out.append(_render(body, {**context, var.strip(): item}))
            return "".join(out)

        source = re.sub(
            r"\{%\s*for\s+(\w+)\s+in\s+(.+?)\s*%\}(.*?)\{%\s*endfor\s*%\}",
            _for_repl, source, flags=re.S,
        )

        def _if_repl(match):
            cond, body = match.groups()
            try:
                ok = bool(_eval(cond, context))
            except Exception:
                ok = False
            return _render(body, context) if ok else ""

        source = re.sub(
            r"\{%\s*if\s+(.+?)\s*%\}(.*?)\{%\s*endif\s*%\}",
            _if_repl, source, flags=re.S,
        )

        def _var_repl(match):
            try:
                return str(_eval(match.group(1), context))
            except (NameError, AttributeError, KeyError):
                # 未定义变量按真实 jinja2 渲染为空串，不抛错。
                return ""
            except Exception as error:
                raise TemplateError(str(error))

        return re.sub(r"\{\{\s*(.+?)\s*\}\}", _var_repl, source, flags=re.S)

    class _Template:
        def __init__(self, source):
            _validate(source)
            self._source = source

        def render(self, *args, **kwargs):
            # 真实 jinja2：render(context) 位置字典与 render(**context) 都支持。
            context = {}
            for arg in args:
                if isinstance(arg, dict):
                    context.update(arg)
            context.update(kwargs)
            return _render(self._source, context)

    # jinja2.Template(value) 与 Environment.from_string 同款解析。
    Template = _Template

    class Environment:
        def __init__(self, **kwargs):
            pass

        def from_string(self, source):
            return _Template(source)

    jinja2 = ModuleType("jinja2")
    jinja2.Environment = Environment
    jinja2.Template = Template
    jinja2.TemplateError = TemplateError
    sys.modules["jinja2"] = jinja2


class _FakeResponse:
    """Emby HTTP 响应替身：status_code + json()。"""

    def __init__(self, status_code=200, payload=None):
        self.status_code = status_code
        self._payload = payload if payload is not None else {}

    def json(self):
        return self._payload


def _load_package_init(pkg: str, base: str):
    """按包加载 ``__init__.py``（load_module 会把 __package__ 置错）。"""
    path = os.path.join(REPO_ROOT, base, "__init__.py")
    spec = importlib.util.spec_from_file_location(
        pkg, path, submodule_search_locations=[os.path.dirname(path)],
    )
    module = importlib.util.module_from_spec(spec)
    module.__package__ = pkg
    sys.modules[pkg] = module
    spec.loader.exec_module(module)
    return module


def _load_all():
    """加载阶段 E 涉及的全部新模块（只加载一次，供全部用例共用）。"""
    if "cloudsubscribex.telemetry.meter" in sys.modules:
        return
    install_app_mocks(
        "app.utils", "app.utils.http",
        "app.chain", "app.chain.mediaserver",
        "app.helper", "app.helper.mediaserver",
        "app.application", "app.application.mediaserver",
    )
    set_media_type()
    _stub_fastapi()
    _stub_jinja2()

    register_package(V3_PKG, paths=[V3_BASE])
    for sub, base in (
        ("cloudsubscribex.utils", f"{V3_BASE}/utils"),
        ("cloudsubscribex.core", f"{V3_BASE}/core"),
        ("cloudsubscribex.subscribe", f"{V3_BASE}/subscribe"),
        ("cloudsubscribex.subscribe.engine", f"{V3_BASE}/subscribe/engine"),
        ("cloudsubscribex.emby", f"{V3_BASE}/emby"),
        ("cloudsubscribex.notify", f"{V3_BASE}/notify"),
        ("cloudsubscribex.telemetry", f"{V3_BASE}/telemetry"),
        ("cloudsubscribex.driver", f"{V3_BASE}/driver"),
        ("cloudsubscribex.driver.p115", f"{V3_BASE}/driver/p115"),
    ):
        register_package(sub, paths=[base])

    # core.cloud / core.delegation 用真实文件（纯标准库 / 无重依赖）：
    # 绝不能在 sys.modules 里留一个只有两三个属性的桩——后加载的测试
    # （如 strm）会从它取 STRM_EXPORT 等能力名而 AttributeError。
    load_module("cloudsubscribex.core.cloud", f"{V3_BASE}/core/cloud.py")
    load_module("cloudsubscribex.core.delegation",
                f"{V3_BASE}/core/delegation.py")

    # telemetry：先 meter 再包 __init__（__init__ 从 .meter 重导出）。
    load_module("cloudsubscribex.telemetry.meter", f"{V3_BASE}/telemetry/meter.py")
    _load_package_init("cloudsubscribex.telemetry", f"{V3_BASE}/telemetry")

    # driver-p115（阶段 A 的加载顺序）。
    for name in ("retry", "ratelimit", "cache", "transport", "client",
                 "resume", "engine", "upload", "storage", "provider"):
        load_module(f"cloudsubscribex.driver.p115.{name}",
                    f"{V3_BASE}/driver/p115/{name}.py")
    _load_package_init("cloudsubscribex.driver.p115", f"{V3_BASE}/driver/p115")

    # emby。
    load_module("cloudsubscribex.emby.rules", f"{V3_BASE}/emby/rules.py")
    load_module("cloudsubscribex.emby.redirect", f"{V3_BASE}/emby/redirect.py")
    load_module("cloudsubscribex.emby.proxy", f"{V3_BASE}/emby/proxy.py")
    _load_package_init("cloudsubscribex.emby", f"{V3_BASE}/emby")

    # 通知模板 + Webhook。
    load_module("cloudsubscribex.notify.templates", f"{V3_BASE}/notify/templates.py")
    load_module("cloudsubscribex.notify.webhook", f"{V3_BASE}/notify/webhook.py")
    _load_package_init("cloudsubscribex.notify", f"{V3_BASE}/notify")

    # mediainfo + media_server（media_server 依赖的纯模块一并加载）。
    load_module("cloudsubscribex.utils.path_map", f"{V3_BASE}/utils/path_map.py")
    load_module("cloudsubscribex.core.media_scope", f"{V3_BASE}/core/media_scope.py")
    load_module("cloudsubscribex.subscribe.engine.emby_path_update",
                f"{V3_BASE}/subscribe/engine/emby_path_update.py")
    load_module("cloudsubscribex.subscribe.engine.mediainfo",
                f"{V3_BASE}/subscribe/engine/mediainfo.py")
    load_module("cloudsubscribex.subscribe.engine.media_server",
                f"{V3_BASE}/subscribe/engine/media_server.py")


_LOAD = _load_all()

METER = sys.modules["cloudsubscribex.telemetry.meter"]
TELEMETRY_PKG = sys.modules["cloudsubscribex.telemetry"]
RULES = sys.modules["cloudsubscribex.emby.rules"]
REDIRECT = sys.modules["cloudsubscribex.emby.redirect"]
PROXY = sys.modules["cloudsubscribex.emby.proxy"]
EMBY_PKG = sys.modules["cloudsubscribex.emby"]
TEMPLATES = sys.modules["cloudsubscribex.notify.templates"]
WEBHOOK = sys.modules["cloudsubscribex.notify.webhook"]
MEDIAINFO = sys.modules["cloudsubscribex.subscribe.engine.mediainfo"]
MEDIA_SERVER = sys.modules["cloudsubscribex.subscribe.engine.media_server"]
DRIVER = sys.modules["cloudsubscribex.driver.p115"]
UPLOAD_MOD = sys.modules["cloudsubscribex.driver.p115.upload"]
ENGINE_MOD = sys.modules["cloudsubscribex.driver.p115.engine"]
PROVIDER_MOD = sys.modules["cloudsubscribex.driver.p115.provider"]
RATELIMIT_MOD = sys.modules["cloudsubscribex.driver.p115.ratelimit"]


# ------------------------------------------------------------------ 302 反代
class _FakeDownloader:
    def __init__(self, url="https://cdn.example.com/f.mkv"):
        self.url = url
        self.calls = []

    def resolve_download_link(self, item, user_agent=""):
        self.calls.append((getattr(item, "id", None), user_agent))
        return self.url, {}


class _FakeShareService:
    def __init__(self):
        self.calls = []

    def resolve_share_download_link(self, share_code, receive_code, file_id,
                                    user_agent=""):
        self.calls.append((share_code, receive_code, file_id, user_agent))
        return "https://cdn.example.com/share.mkv"


class _FakeProvider:
    def __init__(self, downloader=None, share=None):
        self._downloader = downloader
        self._share = share

    def require(self, capability):
        if capability == "share_transfer":
            if self._share is None:
                raise RuntimeError("no share capability")
            return self._share
        if self._downloader is None:
            raise RuntimeError("no download capability")
        return self._downloader


class _FakeRequest:
    def __init__(self, method="GET", user_agent="Emby/4.9"):
        self.method = method
        self.headers = {"user-agent": user_agent}


class TestRedirectApi(unittest.TestCase):
    def setUp(self):
        self.downloader = _FakeDownloader()
        self.owner = SimpleNamespace(_cloud_drive=_FakeProvider(self.downloader))
        self.api = REDIRECT.RedirectApi(self.owner)
        # 类级缓存跨用例共享：每个用例先清。
        type(self.api)._link_cache.clear()

    def test_cache_ttl_is_45_minutes_not_6_hours(self):
        # 架构文档写的 6 小时是错的；代码以 45 分钟为准（直链寿命 ≤70 分钟）。
        self.assertEqual(REDIRECT._CACHE_TTL_SECONDS, 45 * 60)
        self.assertEqual(REDIRECT._CACHE_MAX_ENTRIES, 512)

    def test_pickcode_302_and_cached(self):
        resp = asyncio.run(self.api.api_strm_redirect(
            _FakeRequest(), pickcode=PICKCODE, file_name="a.mkv"))
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(resp.url, "https://cdn.example.com/f.mkv")
        self.assertEqual(len(self.downloader.calls), 1)
        # 第二次命中缓存，不再换链。
        resp2 = asyncio.run(self.api.api_strm_redirect(
            _FakeRequest(), pickcode=PICKCODE, file_name="a.mkv"))
        self.assertEqual(resp2.status_code, 302)
        self.assertEqual(len(self.downloader.calls), 1)

    def test_head_returns_200_without_redirect(self):
        resp = asyncio.run(self.api.api_strm_redirect(
            _FakeRequest(method="HEAD"), pickcode=PICKCODE))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(self.downloader.calls), 1)

    def test_missing_and_illegal_pickcode_400(self):
        for kwargs in ({}, {"pickcode": "short"}, {"pickcode": "A" * 16 + "!"}):
            resp = asyncio.run(self.api.api_strm_redirect(
                _FakeRequest(), **kwargs))
            self.assertEqual(resp.status_code, 400, kwargs)

    def test_no_provider_503(self):
        api = REDIRECT.RedirectApi(SimpleNamespace(_cloud_drive=None))
        resp = asyncio.run(api.api_strm_redirect(
            _FakeRequest(), pickcode=PICKCODE))
        self.assertEqual(resp.status_code, 503)

    def test_share_link_302(self):
        share = _FakeShareService()
        api = REDIRECT.RedirectApi(
            SimpleNamespace(_cloud_drive=_FakeProvider(None, share)))
        resp = asyncio.run(api.api_strm_redirect(
            _FakeRequest(), share_code="abc123", receive_code="rc",
            id="file-1"))
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(resp.url, "https://cdn.example.com/share.mkv")
        self.assertEqual(share.calls[0][:3], ("abc123", "rc", "file-1"))

    def test_expired_cache_entry_is_missed(self):
        self.api._cache_put("k", "https://cdn.example.com/old")
        cache = type(self.api)._link_cache
        key = next(iter(cache))
        cache[key] = (cache[key][0], time.time() - 1)  # 已过期
        self.assertIsNone(self.api._cache_get(key))
        self.assertNotIn(key, cache)

    def test_cache_max_entries_evicts_oldest(self):
        for i in range(REDIRECT._CACHE_MAX_ENTRIES + 1):
            self.api._cache_put(f"k{i}", f"u{i}")
        cache = type(self.api)._link_cache
        self.assertEqual(len(cache), REDIRECT._CACHE_MAX_ENTRIES)
        self.assertIsNone(self.api._cache_get("k0"))
        self.assertEqual(
            self.api._cache_get(f"k{REDIRECT._CACHE_MAX_ENTRIES}"),
            f"u{REDIRECT._CACHE_MAX_ENTRIES}")

    def test_cache_helpers_are_instance_methods(self):
        for name in ("_cache_get", "_cache_put"):
            params = list(inspect.signature(
                getattr(REDIRECT.RedirectApi, name)).parameters)
            self.assertEqual(params[0], "self", name)
        params = list(inspect.signature(
            REDIRECT.RedirectApi.api_strm_redirect).parameters)
        self.assertEqual(params[0], "self")


class TestEmbyRules(unittest.TestCase):
    def test_classify_request(self):
        self.assertEqual(RULES.classify_request("/"), RULES.INDEX_REDIRECT)
        self.assertEqual(
            RULES.classify_request(
                "/emby/Items/1/PlaybackInfo", "UserId=x"),
            RULES.PLAYBACK_INFO)
        self.assertEqual(
            RULES.classify_request("/emby/Videos/1/stream.mkv"),
            RULES.STREAM_REDIRECT)
        self.assertEqual(
            RULES.classify_request("/emby/System/Info"), RULES.PASSTHROUGH)

    def test_rewrite_playback_info_only_strm_source(self):
        payload = {
            "ItemId": "item-1",
            "MediaSources": [
                {"Id": "ms-1", "ItemId": "item-1", "Path": "/media/a.strm",
                 "Container": "strm"},
                {"Id": "ms-2", "ItemId": "item-1", "Path": "/media/b.mkv",
                 "Container": "mkv"},
            ],
        }
        out = RULES.rewrite_playback_info(payload, path_prefix="")
        strm, real = out["MediaSources"]
        self.assertIn("/Videos/item-1/stream", strm["DirectStreamUrl"])
        self.assertIn("FakeDirectStream=true", strm["DirectStreamUrl"])
        self.assertTrue(strm["SupportsDirectPlay"])
        self.assertNotIn("DirectStreamUrl", real)

    def test_is_strm_source_and_rewritable(self):
        self.assertTrue(RULES.is_strm_source({"Container": "strm"}))
        self.assertTrue(RULES.is_strm_source({"Path": "/x/y.strm"}))
        self.assertTrue(RULES.is_strm_source(
            {"Path": "https://host/redirect?pickcode=" + PICKCODE}))
        self.assertFalse(RULES.is_strm_source({"Path": "/x/y.mkv"}))
        self.assertTrue(RULES.is_rewritable_playback_response(
            200, b'{"MediaSources": []}'))
        self.assertFalse(RULES.is_rewritable_playback_response(200, b"not json"))
        self.assertFalse(RULES.is_rewritable_playback_response(500, b"{}"))

    def test_parse_strm_content_pickcode(self):
        link = RULES.parse_strm_content(
            "https://host/redirect?pickcode=" + PICKCODE)
        self.assertIsNotNone(link)
        self.assertEqual(link.kind, "pickcode")
        self.assertEqual(link.value, PICKCODE)
        self.assertIsNone(RULES.parse_strm_content("not a link"))


class TestEmbyProxyService(unittest.TestCase):
    def _owner(self, **overrides):
        base = {
            "_emby_proxy_enabled": True,
            "_emby_proxy_port": 3010,
            "_emby_proxy_upstream": "http://emby:8096",
            "_emby_proxy_allowed_clients": "",
            "_media_server_host": "",
            "_cloud_drive": None,
        }
        base.update(overrides)
        return SimpleNamespace(**base)

    def test_status_defaults(self):
        service = PROXY.EmbyProxyService(self._owner())
        status = service.status()
        self.assertTrue(status["enabled"])
        self.assertFalse(status["running"])
        self.assertEqual(status["port"], 3010)
        self.assertEqual(status["upstream"], "http://emby:8096")
        self.assertEqual(
            status["stats"], {"hit": 0, "miss": 0, "fallback": 0, "error": 0})

    def test_status_disabled_and_custom_port(self):
        service = PROXY.EmbyProxyService(self._owner(
            _emby_proxy_enabled=False, _emby_proxy_port=3020))
        status = service.status()
        self.assertFalse(status["enabled"])
        self.assertEqual(status["port"], 3020)

    def test_link_unavailable_without_drive(self):
        service = PROXY.EmbyProxyService(self._owner())
        self.assertFalse(service._link_available())
        service2 = PROXY.EmbyProxyService(self._owner(
            _cloud_drive=_FakeProvider(_FakeDownloader())))
        self.assertTrue(service2._link_available())

    def test_resolve_strm_url_hit(self):
        service = PROXY.EmbyProxyService(self._owner(
            _cloud_drive=_FakeProvider(_FakeDownloader())))
        with tempfile.TemporaryDirectory() as tmp:
            strm_path = os.path.join(tmp, "a.strm")
            with open(strm_path, "w", encoding="utf-8") as handle:
                handle.write("https://host/redirect?pickcode=" + PICKCODE)
            url = asyncio.run(service._resolve_strm_url(strm_path))
        self.assertEqual(url, "https://cdn.example.com/f.mkv")
        self.assertEqual(service.stats.snapshot()["hit"], 0)  # 命中记在 _try_redirect

    def test_resolve_strm_url_miss_on_plain_file(self):
        service = PROXY.EmbyProxyService(self._owner(
            _cloud_drive=_FakeProvider(_FakeDownloader())))
        with tempfile.TemporaryDirectory() as tmp:
            mkv_path = os.path.join(tmp, "a.mkv")
            Path(mkv_path).write_bytes(b"")
            url = asyncio.run(service._resolve_strm_url(mkv_path))
        self.assertEqual(url, "")

    def test_try_redirect_miss_counts(self):
        service = PROXY.EmbyProxyService(self._owner())
        url = asyncio.run(service._try_redirect(
            "/emby/Videos/1/stream", "MediaSourceId=ms-1", "Emby/4.9"))
        self.assertEqual(url, "")
        self.assertEqual(service.stats.snapshot()["miss"], 1)

    def test_package_exports(self):
        self.assertIs(EMBY_PKG.EmbyProxyService, PROXY.EmbyProxyService)
        self.assertIs(EMBY_PKG.RedirectApi, REDIRECT.RedirectApi)
        self.assertEqual(EMBY_PKG.DEFAULT_PORT, 3010)
        for name in ("start_emby_proxy", "stop_emby_proxy",
                     "emby_proxy_status", "restart_emby_proxy",
                     "get_emby_proxy"):
            self.assertTrue(callable(getattr(EMBY_PKG, name)), name)


# ------------------------------------------------------------------ 媒体信息
class _FakeEmby:
    """Emby 替身：按 URL 分发 canned 响应，记 POST 次数。"""

    def __init__(self, task_state="Idle", items=None, task_present=True):
        self.task_state = task_state
        self.items = items if items is not None else [
            {"Id": "item-9", "Path": "/media/strm/x.mkv"}]
        self.task_present = task_present
        self.posts = []
        self.gets = []

    def __call__(self, url, params, method="get", timeout=15):
        if url.endswith("/emby/ScheduledTasks") and method == "get":
            self.gets.append(url)
            tasks = ([{"Name": "Extract MediaInfo", "Id": "task-1",
                       "State": self.task_state}] if self.task_present else [])
            return _FakeResponse(200, tasks), None
        if "/emby/ScheduledTasks/Running/" in url and method == "post":
            self.posts.append(url)
            return _FakeResponse(204, {}), None
        if url.endswith("/emby/Items"):
            self.gets.append(url)
            return _FakeResponse(200, {"Items": self.items}), None
        return _FakeResponse(404, {}), None


def _mediainfo_trigger(fake, path_mappings=""):
    return MEDIAINFO.EmbyMediainfoTrigger(
        path_mappings=path_mappings,
        connection_fn=lambda name: ("http://emby:8096", "key123", "user1"),
        request_fn=fake,
    )


class TestMediainfoTrigger(unittest.TestCase):
    def test_constants(self):
        self.assertEqual(MEDIAINFO.MEDIAINFO_TASK_NAME, "Extract MediaInfo")
        self.assertEqual(MEDIAINFO.MEDIAINFO_TASK_COOLDOWN_SECONDS, 300.0)
        self.assertEqual(MEDIAINFO.MEDIAINFO_MAX_ATTEMPTS, 4)
        self.assertEqual(MEDIAINFO.MEDIAINFO_FIRST_DELAY_SECONDS, 10)
        self.assertEqual(MEDIAINFO.MEDIAINFO_RETRY_DELAY_SECONDS, 15)
        self.assertEqual(MEDIAINFO.MEDIAINFO_TIMER_LIMIT, 256)

    def test_trigger_success_and_cooldown(self):
        fake = _FakeEmby()
        trigger = _mediainfo_trigger(fake)
        self.assertTrue(trigger.trigger_extract_task(
            "emby", "http://emby:8096", "key123"))
        self.assertEqual(len(fake.posts), 1)
        self.assertIn("/emby/ScheduledTasks/Running/task-1", fake.posts[0])
        # 300 秒冷却内第二次不触发、不发 POST。
        self.assertFalse(trigger.trigger_extract_task(
            "emby", "http://emby:8096", "key123"))
        self.assertEqual(len(fake.posts), 1)
        self.assertIsNotNone(trigger.last_triggered_at("emby"))

    def test_trigger_running_task_no_post(self):
        fake = _FakeEmby(task_state="Running")
        trigger = _mediainfo_trigger(fake)
        self.assertTrue(trigger.trigger_extract_task(
            "emby", "http://emby:8096", "key123"))
        self.assertEqual(fake.posts, [])
        self.assertIsNotNone(trigger.last_triggered_at("emby"))

    def test_trigger_missing_task(self):
        fake = _FakeEmby(task_present=False)
        trigger = _mediainfo_trigger(fake)
        self.assertFalse(trigger.trigger_extract_task(
            "emby", "http://emby:8096", "key123"))
        self.assertEqual(fake.posts, [])

    def test_trigger_for_path_found_triggers(self):
        fake = _FakeEmby()
        trigger = _mediainfo_trigger(fake)
        trigger.trigger_for_path("emby", Path("/media/strm/x.mkv"), attempt=1)
        self.assertEqual(len(fake.posts), 1)
        trigger.close()

    def test_trigger_for_path_missing_retries_then_gives_up(self):
        fake = _FakeEmby(items=[])
        trigger = _mediainfo_trigger(fake)
        try:
            trigger.trigger_for_path("emby", Path("/media/strm/x.mkv"), attempt=1)
            self.assertEqual(len(trigger._timers), 1)  # 15 秒后重试
            # 第 4 次（最后一次）仍找不到文件：不再新增调度。
            trigger.trigger_for_path("emby", Path("/media/strm/x.mkv"), attempt=4)
            self.assertEqual(len(trigger._timers), 1)
            self.assertEqual(fake.posts, [])
        finally:
            trigger.close()

    def test_schedule_dedupes_and_close_cancels(self):
        fake = _FakeEmby()
        trigger = _mediainfo_trigger(fake)
        try:
            trigger.schedule("emby", Path("/media/a.mkv"), attempt=1)
            trigger.schedule("emby", Path("/media/a.mkv"), attempt=1)
            self.assertEqual(len(trigger._timers), 1)
            trigger.schedule("emby", Path("/media/b.mkv"), attempt=2)
            self.assertEqual(len(trigger._timers), 2)
        finally:
            trigger.close()
        self.assertEqual(trigger._timers, {})

    def test_no_center_service_path(self):
        # CSX 只有 Emby 任务触发一路：除模块 docstring 的说明外，
        # 代码里没有任何中心服务查询 / 推送（SyncMediaInfo / P115Center）。
        import pathlib
        source = pathlib.Path(MEDIAINFO.__file__).read_text(encoding="utf-8")
        body = source.split('"""', 2)[2]  # 去掉模块 docstring
        self.assertNotIn("SyncMediaInfo", body)
        self.assertNotIn("P115Center", body)


class TestMediaServerNotifierDelegation(unittest.TestCase):
    def test_notifier_delegates_mediainfo(self):
        notifier = MEDIA_SERVER.MediaServerNotifier(
            enabled=True, mediaservers=["emby"],
            emby_mediainfo_enabled=True)
        try:
            self.assertIsInstance(
                notifier._mediainfo, MEDIAINFO.EmbyMediainfoTrigger)
            # 触发实现已搬走：notifier 上不再有旧方法。
            self.assertFalse(hasattr(notifier, "_trigger_mediainfo_task"))
            self.assertFalse(hasattr(notifier, "_schedule_emby_mediainfo"))
            self.assertFalse(hasattr(notifier, "_trigger_emby_mediainfo"))
            self.assertFalse(hasattr(notifier, "_emby_connection"))
            # 5 个调用点依赖的入口仍在，且是实例方法。
            for name in ("notify", "notify_deleted_path", "begin_task_batch",
                         "finish_task_batch", "close", "map_to_server_path"):
                self.assertTrue(callable(getattr(notifier, name)), name)
                params = list(inspect.signature(
                    getattr(type(notifier), name)).parameters)
                self.assertEqual(params[0], "self", name)
            self.assertEqual(
                notifier.map_to_server_path(Path("/media/a.mkv")),
                "/media/a.mkv")
            mediainfo = SimpleNamespace(
                title="剧名", year=2024, type=None, category=None, tmdb_id=1)
            self.assertTrue(notifier.notify(
                Path("/strm/a.mkv"), mediainfo, file_name="a.mkv"))
        finally:
            notifier.close(flush=False)

    def test_resolver_still_available(self):
        self.assertTrue(callable(MEDIA_SERVER.MediaServerResolver.episode_media))
        self.assertTrue(callable(MEDIA_SERVER.MediaServerResolver.movie_paths))


# ------------------------------------------------------------------ 通知
class TestNotifyTemplates(unittest.TestCase):
    def test_only_consumed_template_keys(self):
        # 有后端消费的只剩三键；organize 无消费、transfer/cross_transfer
        # 只有前端字段——默认写回范围里不再有它们。
        self.assertEqual(
            set(TEMPLATES.DEFAULT_TEMPLATES),
            {"notify_template_upgrade", "notify_template_checkin",
             "notify_template_delete"})
        self.assertEqual(
            set(TEMPLATES.LEGACY_DEFAULT_TEMPLATES),
            set(TEMPLATES.DEFAULT_TEMPLATES))
        self.assertEqual(
            set(TEMPLATES.TEMPLATE_VARIABLES),
            set(TEMPLATES.DEFAULT_TEMPLATES))
        for key in ("notify_template_organize", "notify_template_transfer",
                    "notify_template_cross_transfer"):
            self.assertNotIn(key, TEMPLATES.DEFAULT_TEMPLATES)
            self.assertNotIn(key, TEMPLATES.LEGACY_DEFAULT_TEMPLATES)
            self.assertNotIn(key, TEMPLATES.TEMPLATE_VARIABLES)

    def test_resolve_template_falls_back_to_default(self):
        text = TEMPLATES.resolve_template({}, "notify_template_checkin")
        self.assertIn("签到", text)
        self.assertEqual(
            TEMPLATES.resolve_template(
                {"notify_template_checkin": "自定义"}, "notify_template_checkin"),
            "自定义")
        self.assertEqual(
            TEMPLATES.resolve_template({}, "notify_template_nope", "兜底"), "兜底")

    def test_render_template(self):
        out = TEMPLATES.render_template(
            TEMPLATES.DEFAULT_TEMPLATES["notify_template_checkin"],
            "兜底", provider="115", success=True, lines=["签到成功"])
        self.assertIn("115 签到成功", out)
        self.assertIn("签到成功", out)
        # 模板为空或渲染失败时回退调用方文案。
        self.assertEqual(
            TEMPLATES.render_template("", "兜底文案"), "兜底文案")
        self.assertEqual(
            TEMPLATES.render_template("{{ broken + }}", "兜底文案"), "兜底文案")

    def test_upgrade_legacy_templates_never_returns_organize(self):
        legacy_checkin = TEMPLATES.LEGACY_DEFAULT_TEMPLATES[
            "notify_template_checkin"][0]
        updated = TEMPLATES.upgrade_legacy_templates(
            {"notify_template_checkin": legacy_checkin,
             "notify_template_organize": "旧文案"})
        self.assertIn("notify_template_checkin", updated)
        self.assertNotIn("notify_template_organize", updated)
        # 用户自己改过的模板不动。
        self.assertEqual(
            TEMPLATES.upgrade_legacy_templates(
                {"notify_template_checkin": "我自己写的"}), {})


class TestWebhookHandler(unittest.TestCase):
    def test_disabled_or_empty(self):
        self.assertFalse(WEBHOOK.WebhookHandler(
            False, "https://example.com/hook").send_transfer_complete([{}], 1))
        self.assertFalse(WEBHOOK.WebhookHandler(
            True, "").send_transfer_complete([{}], 1))
        self.assertFalse(WEBHOOK.WebhookHandler(
            True, "https://example.com/hook").send_transfer_complete([{}], 0))

    def test_send_success_and_safe_endpoint(self):
        handler = WEBHOOK.WebhookHandler(
            True, "https://example.com/hook?token=secret")
        self.assertEqual(
            handler._safe_endpoint("https://example.com/hook?token=secret"),
            "https://example.com")
        self.assertTrue(handler.send_transfer_complete(
            [{"name": "a.mkv"}], 1))

    def test_event_type(self):
        self.assertEqual(
            WEBHOOK.WebhookHandler.EVENT_TYPE, "CloudSubscribe.TransferComplete")


# ------------------------------------------------------------------ telemetry
class TestApiCallMeter(unittest.TestCase):
    def setUp(self):
        METER.api_meter.reset()

    def test_record_snapshot_reset(self):
        METER.api_meter.record("control:fs_file")
        METER.api_meter.record("upload:success", bytes_=1024)
        METER.api_meter.record("upload:success", bytes_=2048)
        snap = METER.api_meter.snapshot()
        self.assertEqual(snap["control:fs_file"], {"calls": 1, "bytes": 0})
        self.assertEqual(snap["upload:success"], {"calls": 2, "bytes": 3072})
        METER.api_meter.reset()
        self.assertEqual(METER.api_meter.snapshot(), {})

    def test_format_snapshot(self):
        METER.api_meter.record("oss2:part", bytes_=1048576)
        text = METER.format_snapshot(METER.api_meter.snapshot())
        self.assertIn("oss2:part=1次/1.0MB", text)
        self.assertEqual(METER.format_snapshot({}), "无")

    def test_breaker_status_unknown_without_breaker(self):
        status = METER.breaker_status(None)
        self.assertEqual(status["state"], "unknown")
        self.assertFalse(status["open"])
        self.assertIsNone(status["last_opened_at"])

    def test_breaker_status_closed_then_open(self):
        breaker = RATELIMIT_MOD.CircuitBreaker(
            failure_threshold=2, cooldown_seconds=300)
        status = METER.breaker_status(breaker)
        self.assertEqual(status["state"], "closed")
        self.assertIsNone(status["last_opened_at"])
        breaker.record_failure()
        breaker.record_failure()
        status = METER.breaker_status(breaker)
        self.assertEqual(status["state"], "open")
        self.assertTrue(status["open"])
        self.assertGreater(status["cooldown_remaining"], 0)
        self.assertIsNotNone(status["last_opened_at"])
        self.assertLessEqual(status["last_opened_at"], time.time())
        # 成功后关闭，但上次触发时间保留可查。
        breaker.record_success()
        status = METER.breaker_status(breaker)
        self.assertEqual(status["state"], "closed")
        self.assertIsNotNone(status["last_opened_at"])

    def test_get_telemetry_status(self):
        METER.api_meter.record("rapid:hit")
        breaker = RATELIMIT_MOD.CircuitBreaker()
        status = METER.get_telemetry_status(breaker)
        self.assertEqual(status["meter"]["rapid:hit"]["calls"], 1)
        self.assertIn("rapid:hit=1次", status["meter_text"])
        self.assertEqual(status["breaker"]["state"], "closed")


class TestCircuitBreakerLastOpened(unittest.TestCase):
    def test_last_opened_at_set_once_on_transition(self):
        breaker = RATELIMIT_MOD.CircuitBreaker(
            failure_threshold=2, cooldown_seconds=300)
        self.assertIsNone(breaker.last_opened_at())
        breaker.record_failure()
        breaker.record_failure()
        first = breaker.last_opened_at()
        self.assertIsNotNone(first)
        breaker.record_failure()  # 已打开时重复失败不刷新首次触发时间
        self.assertEqual(breaker.last_opened_at(), first)
        self.assertFalse(breaker.can_upload())

    def test_driver_breaker_state_includes_last_opened(self):
        driver = DRIVER.create_driver({})
        state = driver.breaker_state()
        self.assertEqual(state["state"], "closed")
        self.assertFalse(state["open"])
        self.assertIsNone(state["last_opened_at"])
        for _ in range(5):
            driver.breaker.record_failure()
        state = driver.breaker_state()
        self.assertEqual(state["state"], "open")
        self.assertTrue(state["open"])
        self.assertIsNotNone(state["last_opened_at"])


# ------------------------------------------------------------------ 驱动计量接线
class _FakeP115Client:
    """115 客户端替身（阶段 A 同款的精简版）。"""

    def __init__(self, init_reuse=False, raise_on=None):
        self.calls = []
        self.init_reuse = init_reuse
        self.raise_on = raise_on or {}

    def _record(self, method, *args, **kwargs):
        self.calls.append((method, args, kwargs))
        if method in self.raise_on:
            raise self.raise_on[method]
        return None

    def fs_dir_getid(self, path, **kwargs):
        self._record("fs_dir_getid", path)
        return {"state": True, "data": {"cid": 123}}

    def fs_makedirs(self, path, **kwargs):
        self._record("fs_makedirs", path)
        return {"state": True, "data": {"cid": 124}}

    def upload_file_init(self, **kwargs):
        self._record("upload_file_init")
        return {"state": True, "reuse": self.init_reuse,
                "data": {}, "bucket": "b", "object": "o",
                "callback": {"callback": "c", "callback_var": "v"}}

    def upload_file(self, *args, **kwargs):
        self._record("upload_file")
        return {"state": True, "reuse": False}


def _upload_service(client):
    return UPLOAD_MOD.UploadService(
        client, breaker=RATELIMIT_MOD.CircuitBreaker(),
        rate_limiter=None, verify_fn=None)


class TestDriverMeterWiring(unittest.TestCase):
    def setUp(self):
        METER.api_meter.reset()

    def test_rapid_upload_hit_and_miss(self):
        service = _upload_service(_FakeP115Client(init_reuse=True))
        result = service.rapid_upload("A" * 40, 100, "/dir/a.mkv")
        self.assertTrue(result["reused"])
        snap = METER.api_meter.snapshot()
        self.assertEqual(snap["rapid:hit"]["calls"], 1)
        self.assertEqual(snap["control:upload_file_init"]["calls"], 1)
        self.assertEqual(snap["control:fs_dir_getid"]["calls"], 1)

        METER.api_meter.reset()
        service2 = _upload_service(_FakeP115Client(init_reuse=False))
        result2 = service2.rapid_upload("B" * 40, 100, "/dir/b.mkv")
        self.assertFalse(result2["reused"])
        self.assertEqual(
            METER.api_meter.snapshot()["rapid:miss"]["calls"], 1)

    def test_upload_file_rapid_hit_records_success(self):
        with tempfile.TemporaryDirectory() as tmp:
            local = os.path.join(tmp, "a.mkv")
            Path(local).write_bytes(b"x" * 100)
            service = _upload_service(_FakeP115Client(init_reuse=True))
            result = service.upload_file(local, "/dir/a.mkv", sha1="A" * 40)
        self.assertTrue(result["success"])
        self.assertTrue(result["reused"])
        snap = METER.api_meter.snapshot()
        self.assertEqual(snap["rapid:hit"]["calls"], 1)
        self.assertEqual(snap["upload:success"]["calls"], 1)
        self.assertEqual(snap["upload:success"]["bytes"], 0)

    def test_upload_file_p115oss_success_records_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            local = os.path.join(tmp, "b.mkv")
            Path(local).write_bytes(b"y" * 2048)
            service = _upload_service(_FakeP115Client(init_reuse=False))
            result = service.upload_file(local, "/dir/b.mkv", sha1="B" * 40)
        self.assertTrue(result["success"], result)
        self.assertEqual(result["engine"], "p115oss")
        snap = METER.api_meter.snapshot()
        self.assertEqual(snap["rapid:miss"]["calls"], 1)
        self.assertEqual(snap["p115oss:file"]["calls"], 1)
        self.assertEqual(snap["p115oss:file"]["bytes"], 2048)
        self.assertEqual(snap["upload:success"]["calls"], 1)
        self.assertEqual(snap["upload:success"]["bytes"], 2048)

    def test_upload_429_records_and_failure(self):
        err = RuntimeError("HTTP 429 Too Many Requests")
        client = _FakeP115Client(
            init_reuse=False,
            raise_on={"upload_file_init": err, "upload_file": err})
        service = _upload_service(client)
        with tempfile.TemporaryDirectory() as tmp:
            local = os.path.join(tmp, "c.mkv")
            Path(local).write_bytes(b"z" * 10)
            with patch("time.sleep", return_value=None):
                result = service.upload_file(local, "/dir/c.mkv", sha1="C" * 40)
        self.assertFalse(result["success"])
        snap = METER.api_meter.snapshot()
        self.assertGreaterEqual(snap.get("upload:429", {}).get("calls", 0), 1)
        self.assertEqual(snap["upload:failure"]["calls"], 1)

    def test_engine_p115oss_429(self):
        err = RuntimeError("429 rate limited")
        client = _FakeP115Client(raise_on={"upload_file": err})
        with tempfile.TemporaryDirectory() as tmp:
            local = os.path.join(tmp, "d.mkv")
            Path(local).write_bytes(b"w" * 10)
            with self.assertRaises(RuntimeError):
                ENGINE_MOD.upload_via_p115oss(
                    client, local, "/dir/d.mkv", pid=123, sha1="D" * 40)
        self.assertGreaterEqual(
            METER.api_meter.snapshot().get("upload:429", {}).get("calls", 0), 1)

    def test_provider_rapid_upload_fallback_records(self):
        provider = PROVIDER_MOD.P115Provider(
            _FakeP115Client(init_reuse=True), upload_service=None,
            rate_limiter=None)
        result = provider.rapid_upload("A" * 40, 100, "/dir/a.mkv")
        self.assertTrue(result["reused"])
        self.assertEqual(
            METER.api_meter.snapshot()["rapid:hit"]["calls"], 1)


# ------------------------------------------------------------------ 实例方法校验
class TestNoClassmethodHandlers(unittest.TestCase):
    def test_new_modules_handlers_are_instance_methods(self):
        checks = [
            (REDIRECT.RedirectApi, "api_strm_redirect"),
            (PROXY.EmbyProxyService, "start"),
            (PROXY.EmbyProxyService, "stop"),
            (PROXY.EmbyProxyService, "status"),
            (PROXY.EmbyProxyService, "restart"),
            (PROXY.EmbyProxyService, "handle_http"),
            (MEDIAINFO.EmbyMediainfoTrigger, "schedule"),
            (MEDIAINFO.EmbyMediainfoTrigger, "trigger_extract_task"),
            (MEDIAINFO.EmbyMediainfoTrigger, "trigger_for_path"),
            (MEDIAINFO.EmbyMediainfoTrigger, "close"),
            (WEBHOOK.WebhookHandler, "send_transfer_complete"),
        ]
        for cls, name in checks:
            with self.subTest(cls=cls.__name__, method=name):
                raw = inspect.getattr_static(cls, name)
                self.assertIsInstance(raw, type(lambda: None), (cls, name))
                params = list(inspect.signature(raw).parameters)
                self.assertEqual(params[0], "self", (cls, name))


if __name__ == "__main__":
    unittest.main()
