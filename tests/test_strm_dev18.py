"""dev.18：STRM 生成链路自愈 + 生成后通知 + 刷新默认开。

覆盖：
- ``utils/strm.py``：默认播放地址改为 ``http://moviepilot-v3:3000``；
  ``resolve_strm_base_url`` / ``resolve_local_resource_path`` 空值自愈。
- ``subscribe/engine/init_mixin.py``：``strm_base_url`` / ``local_resource_path``
  存量空值时生成器仍创建、地址为自愈值（不再关停）。
- ``strm/service.py``：``generate_strm`` 写盘成功后立刻通知媒体服务器。
- 默认值：``media_server_refresh_enabled`` 新默认 True（settings + core/config）。

harness 复用：默认值走 ``test_downloader_plugin_1_9_86._load_plugin_module``
（真实插件本体）；StrmService 走 ``test_strm_phase_c`` 的加载块；
init_mixin 直接加载模块，媒体服务器/刮削器用桩（只断言接线，不发真实请求）。
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__))))

import plugin_env  # noqa: E402
from plugin_env import (  # noqa: E402
    install_app_mocks,
    load_module,
    register_module,
    register_package,
)

# --- 默认值：真实插件本体（settings / core/config）---
from test_downloader_plugin_1_9_86 import _load_plugin_module  # noqa: E402

_load_plugin_module()

from cloudsubscribex.bootstrap.settings import PluginSettings  # noqa: E402
from cloudsubscribex.core.config import UIConfig  # noqa: E402

# --- StrmService：复用 test_strm_phase_c 的加载块 ---
install_app_mocks(
    "app.core", "app.core.cache", "app.core.context", "app.core.metainfo",
    "app.modules", "app.modules.filemanager",
    "app.modules.filemanager.transhandler",
    "app.utils", "app.utils.string", "app.db", "app.db.models",
    "app.helper", "app.core.config",
)
_ORIG_BIND_REAL_PATH = plugin_env._bind_real_path
plugin_env._bind_real_path = lambda module, parts: None
try:
    for _name, _path in [
        ("cloudsubscribex", "plugins.v3/cloudsubscribex"),
        ("cloudsubscribex.utils", "plugins.v3/cloudsubscribex/utils"),
        ("cloudsubscribex.core", "plugins.v3/cloudsubscribex/core"),
        ("cloudsubscribex.drive", "plugins.v3/cloudsubscribex/drive"),
        ("cloudsubscribex.drive.p115", "plugins.v3/cloudsubscribex/drive/p115"),
        ("cloudsubscribex.handlers", "plugins.v3/cloudsubscribex/handlers"),
        ("cloudsubscribex.subscribe.engine",
        "plugins.v3/cloudsubscribex/subscribe/engine"),
        ("cloudsubscribex.strm", "plugins.v3/cloudsubscribex/strm"),
    ]:
        register_package(_name, paths=[_path])

    import importlib.util

    from plugin_env import REPO_ROOT

    def _load_strm_package():
        path = os.path.join(REPO_ROOT, "plugins.v3/cloudsubscribex/strm/__init__.py")
        spec = importlib.util.spec_from_file_location(
            "cloudsubscribex.strm", path,
            submodule_search_locations=[os.path.dirname(path)],
        )
        pkg = importlib.util.module_from_spec(spec)
        pkg.__package__ = "cloudsubscribex.strm"
        sys.modules["cloudsubscribex.strm"] = pkg
        spec.loader.exec_module(pkg)
        return pkg

    _naming = sys.modules.get("cloudsubscribex.library.naming")
    if _naming is not None and "plugins.v3" not in str(
            getattr(_naming, "__file__", "")):
        sys.modules.pop("cloudsubscribex.library.naming", None)

    _UTILS_STRM = load_module(
        "cloudsubscribex.utils.strm", "plugins.v3/cloudsubscribex/utils/strm.py")
    load_module(
        "cloudsubscribex.utils.strm_scan", "plugins.v3/cloudsubscribex/utils/strm_scan.py")
    load_module(
        "cloudsubscribex.utils.strm_export", "plugins.v3/cloudsubscribex/utils/strm_export.py")
    load_module(
        "cloudsubscribex.utils.strm_deletion_suppression",
        "plugins.v3/cloudsubscribex/utils/strm_deletion_suppression.py")
    load_module(
        "cloudsubscribex.utils.legacy_strm",
        "plugins.v3/cloudsubscribex/utils/legacy_strm.py")
    _GENERATOR = load_module(
        "cloudsubscribex.strm.generator",
        "plugins.v3/cloudsubscribex/strm/generator.py")
    load_module(
        "cloudsubscribex.strm.scan", "plugins.v3/cloudsubscribex/strm/scan.py")
    load_module(
        "cloudsubscribex.strm.export_tree",
        "plugins.v3/cloudsubscribex/strm/export_tree.py")
    _DUPLICATES = load_module(
        "cloudsubscribex.strm.duplicates",
        "plugins.v3/cloudsubscribex/strm/duplicates.py")
    _STRM_DUP_ENGINE = load_module(
        "cloudsubscribex.subscribe.engine.strm_duplicates",
        "plugins.v3/cloudsubscribex/subscribe/engine/strm_duplicates.py")
    _SERVICE = load_module(
        "cloudsubscribex.strm.service",
        "plugins.v3/cloudsubscribex/strm/service.py")
    assert _DUPLICATES._cleanup_fn is _STRM_DUP_ENGINE.cleanup_sibling_strms, (
        "P5-10 自注册未生效：strm/duplicates 未持有引擎清理本体")
    _STRM_PKG = _load_strm_package()
finally:
    plugin_env._bind_real_path = _ORIG_BIND_REAL_PATH

StrmService = _SERVICE.StrmService
create_generator = _GENERATOR.create_generator

# init_mixin 里 `from ...utils import StrmGenerator` 必须拿到真实类
#（utils 包是占位包时默认给 MagicMock），这里显式钉死。
_UTILS_PKG = sys.modules["cloudsubscribex.utils"]
_UTILS_PKG.StrmGenerator = _UTILS_STRM.StrmGenerator
_UTILS_PKG.StrmTemplateError = _UTILS_STRM.StrmTemplateError

# --- init_mixin：直接加载模块，媒体服务器/刮削器用桩 ---
_INIT_MIXIN = load_module(
    "cloudsubscribex.subscribe.engine.init_mixin",
    "plugins.v3/cloudsubscribex/subscribe/engine/init_mixin.py")


class _StubMediaScraper:
    """刮削器桩：init_mixin 只 import 不实例化（NFO/图片默认关）。"""

    def __init__(self, *args, **kwargs):
        raise AssertionError("测试里不应实例化刮削器")


class _StubMediaServerNotifier:
    """媒体服务器通知器桩：只记构造参数。"""

    instances = []

    def __init__(self, enabled=None, mediaservers=None, path_mappings="",
                delay_seconds=0, emby_mediainfo_enabled=False):
        self.enabled = enabled
        self.mediaservers = mediaservers
        self.path_mappings = path_mappings
        self.delay_seconds = delay_seconds
        self.emby_mediainfo_enabled = emby_mediainfo_enabled
        _StubMediaServerNotifier.instances.append(self)


class _StubMediaServerResolver:
    """媒体服务器解析器桩：只记 configure 入参。"""

    configured = []

    @classmethod
    def configure(cls, name_filters):
        cls.configured.append(name_filters)


register_module(
    "cloudsubscribex.core.scraper", MediaScraper=_StubMediaScraper)
register_module(
    "cloudsubscribex.subscribe.engine.media_server",
    MediaServerNotifier=_StubMediaServerNotifier,
    MediaServerResolver=_StubMediaServerResolver)

BASE_URL = "http://moviepilot-v3:3000"
CLOUD_ROOT = "/媒体库"


class FakeProvider:
    """generate_strm 用的最小 provider 替身：只实现 find_file。"""

    def find_file(self, path, name):
        if name == "片名.mkv":
            return {"id": 1, "name": name, "is_dir": False,
                    "size": 1024, "pickcode": "pc001",
                    "path": f"{path.rstrip('/')}/{name}"}
        return None


class FakeMediaRefresh:
    """媒体服务器刷新替身：只记调用。"""

    def __init__(self):
        self.calls = []

    def refresh_media_servers(self, paths, update_type):
        self.calls.append((list(paths), update_type))
        return {"emby": "ok"}


class RaisingMediaRefresh:
    """刷新即抛错的替身：生成结论不受影响才是对的。"""

    def refresh_media_servers(self, paths, update_type):
        raise RuntimeError("Emby 挂了")


def _make_service(provider, local_root, **kwargs):
    kwargs.setdefault("generator", create_generator(BASE_URL))
    kwargs.setdefault("local_root", str(local_root))
    kwargs.setdefault("cloud_root", CLOUD_ROOT)
    kwargs.setdefault("full_scan_interval_seconds", 0.0)
    return StrmService(driver=provider, **kwargs)


def _make_get_val(values):
    def get_val(name, default=None):
        return values.get(name, default)
    return get_val


def _make_handler(values):
    """裸 handler + init_mixin 两组初始化（升级规则 + STRM/媒体服务器）。"""
    handler = _INIT_MIXIN.SyncHandlerInitMixin()
    handler._plugin = None
    handler._cloud_upload = None
    handler._playback_reference = SimpleNamespace(
        template_variables=("pickcode",))
    handler.resource_transfer = SimpleNamespace(
        _normalize_cross_transfer_media_type=lambda value: value)
    get_val = _make_get_val(values)
    handler._init_upgrade_rules(get_val)
    handler._init_strm_media_server(get_val)
    return handler


class ResolveTests(unittest.TestCase):
    def test_default_base_url_is_moviepilot_v3(self):
        self.assertEqual(
            _UTILS_STRM.StrmGenerator.DEFAULT_BASE_URL,
            "http://moviepilot-v3:3000")

    def test_default_local_resource_path(self):
        self.assertEqual(_UTILS_STRM.DEFAULT_LOCAL_RESOURCE_PATH, "/strm")

    def test_resolve_strm_base_url_empty_heals(self):
        resolve = _UTILS_STRM.resolve_strm_base_url
        self.assertEqual(resolve(""), "http://moviepilot-v3:3000")
        self.assertEqual(resolve("   "), "http://moviepilot-v3:3000")
        self.assertEqual(resolve(None), "http://moviepilot-v3:3000")

    def test_resolve_strm_base_url_explicit_kept(self):
        resolve = _UTILS_STRM.resolve_strm_base_url
        self.assertEqual(
            resolve("http://example:3000"), "http://example:3000")
        self.assertEqual(
            resolve("http://example:3000/"), "http://example:3000")
        self.assertEqual(
            resolve("  http://example:3000/  "), "http://example:3000")

    def test_resolve_local_resource_path(self):
        resolve = _UTILS_STRM.resolve_local_resource_path
        self.assertEqual(resolve(""), "/strm")
        self.assertEqual(resolve("   "), "/strm")
        self.assertEqual(resolve(None), "/strm")
        self.assertEqual(resolve("/strm"), "/strm")
        self.assertEqual(resolve("  /data  "), "/data")


class InitMixinSelfHealTests(unittest.TestCase):
    def test_empty_strm_base_url_still_generates(self):
        # 真机断点：存量 strm_base_url 是 ''，旧代码直接关停生成。
        handler = _make_handler({
            "strm_base_url": "",
            "local_resource_path": "",
        })
        self.assertTrue(handler._strm_generate_enabled)
        self.assertIsNotNone(handler._strm_generator)
        self.assertEqual(
            handler._strm_generator.base_url, "http://moviepilot-v3:3000")
        self.assertEqual(handler._local_resource_path, "/strm")

    def test_explicit_values_kept(self):
        handler = _make_handler({
            "strm_base_url": "http://example:3000/",
            "local_resource_path": "  /data  ",
        })
        self.assertTrue(handler._strm_generate_enabled)
        self.assertEqual(handler._strm_generator.base_url, "http://example:3000")
        self.assertEqual(handler._local_resource_path, "/data")

    def test_media_server_refresh_enabled_defaults_true(self):
        # get_val 缺键时走新默认值 True：通知器应为启用。
        _StubMediaServerNotifier.instances.clear()
        handler = _make_handler({
            "strm_base_url": "",
            "local_resource_path": "",
        })
        self.assertTrue(handler._media_server_notifier.enabled)

    def test_media_server_refresh_enabled_explicit_false_kept(self):
        _StubMediaServerNotifier.instances.clear()
        handler = _make_handler({
            "strm_base_url": "",
            "local_resource_path": "",
            "media_server_refresh_enabled": False,
        })
        self.assertFalse(handler._media_server_notifier.enabled)


class GenerateStrmNotifyTests(unittest.TestCase):
    def test_generate_notifies_media_server_created(self):
        provider = FakeProvider()
        refresh = FakeMediaRefresh()
        with tempfile.TemporaryDirectory() as tmp:
            service = _make_service(provider, tmp, media_refresh=refresh)
            result = service.generate_strm(CLOUD_ROOT, "片名.mkv")
            self.assertIsNotNone(result)
            self.assertTrue(Path(result).is_file())
            self.assertEqual(len(refresh.calls), 1)
            paths, update_type = refresh.calls[0]
            self.assertEqual(update_type, "Created")
            self.assertEqual(paths, [Path(result)])

    def test_generate_without_media_refresh_does_not_raise(self):
        provider = FakeProvider()
        with tempfile.TemporaryDirectory() as tmp:
            service = _make_service(provider, tmp)
            result = service.generate_strm(CLOUD_ROOT, "片名.mkv")
            self.assertIsNotNone(result)
            self.assertTrue(Path(result).is_file())

    def test_generate_with_failing_refresh_still_returns_path(self):
        # 通知 best-effort：Emby 挂了也不影响本次生成结论。
        provider = FakeProvider()
        with tempfile.TemporaryDirectory() as tmp:
            service = _make_service(
                provider, tmp, media_refresh=RaisingMediaRefresh())
            result = service.generate_strm(CLOUD_ROOT, "片名.mkv")
            self.assertIsNotNone(result)
            self.assertTrue(Path(result).is_file())


class RefreshEnabledDefaultTests(unittest.TestCase):
    def test_settings_default_true(self):
        self.assertIs(PluginSettings().media_server_refresh_enabled, True)

    def test_core_default_config_true(self):
        self.assertIs(
            UIConfig.get_default_config()["media_server_refresh_enabled"],
            True)


if __name__ == "__main__":
    unittest.main()
