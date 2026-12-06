"""Q1（3.2.0）：电视剧目录防重犯的回归测试。

背景：MP 核心把 ``MediaType.TV`` 硬编码为“电视剧”，CSX 链内 naming 的
fallback 无条目匹配时也直接产出“电视剧”，导致媒体库多出电视剧目录。
本文件把两条防线固定住：

1. ``_with_type_folder`` 归一化：解析出的首段已是任一已知电视目录名
   （电视剧/剧集）时先剥掉再插入配置名，不再叠出“剧集/电视剧”；
2. ``_platform_classified_root`` 的宿主目录不可用兜底分支，在回退产出
   “电视剧”时打 warning 日志（便于线上发现配置未启用类型目录）。

只测 v3 位置（``plugins.v3/cloudsubscribex/subscribe/engine/naming.py``），
不碰真机、不碰线上目录。
"""

import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__))))

import plugin_env  # noqa: E402
from plugin_env import (  # noqa: E402
    OwnerDelegator,
    ensure_package,
    install_app_mocks,
    load_module,
    register_package,
    set_media_type,
)

install_app_mocks(
    "app.core", "app.core.config", "app.core.context", "app.core.metainfo",
    "app.db", "app.db.subscribe_oper", "app.modules",
    "app.modules.filemanager", "app.modules.filemanager.transhandler",
    "app.helper", "app.helper.directory", "app.sdk", "app.sdk.classification",
    "app.modules.themoviedb", "app.modules.themoviedb.category",
    "cloudsubscribex", "cloudsubscribex.core", "cloudsubscribex.core.media",
    "cloudsubscribex.core.episode_parse",
    "cloudsubscribex.utils", "cloudsubscribex.utils.share_recognize",
    "cloudsubscribex.subscribe", "cloudsubscribex.subscribe.engine",
    "cloudsubscribex.subscribe.engine.baseline",
    "cloudsubscribex.subscribe.engine.utils",
)

# install_app_mocks 会把 cloudsubscribex 包路径绑回 plugins.v3；
# 这里按 test_subscribe_phase_d 的做法置空绑定，再把 v3 包路径显式注册上去，
# 否则 engine 的相对导入（.baseline / .utils / ...core）找不到 v3 模块。
_ORIG_BIND_REAL_PATH = plugin_env._bind_real_path
plugin_env._bind_real_path = lambda module, parts: None
try:
    for _name, _path in [
        ("cloudsubscribex", "plugins.v3/cloudsubscribex"),
        ("cloudsubscribex.subscribe", "plugins.v3/cloudsubscribex/subscribe"),
        ("cloudsubscribex.subscribe.engine",
         "plugins.v3/cloudsubscribex/subscribe/engine"),
    ]:
        register_package(_name, paths=[_path])
finally:
    plugin_env._bind_real_path = _ORIG_BIND_REAL_PATH

ensure_package("cloudsubscribex.core").OwnerDelegator = OwnerDelegator
ensure_package("cloudsubscribex.core").CloudFile = MagicMock()
ensure_package("cloudsubscribex.core.media").media_identity = lambda value: (
    getattr(value, "media_source", None),
    getattr(value, "media_id", None),
)
ensure_package(
    "cloudsubscribex.subscribe.engine.baseline"
).normalize_platform_cache_key = lambda key: key

MediaType = set_media_type(movie="电影", tv="电视剧")
naming = load_module(
    "cloudsubscribex.subscribe.engine.naming",
    "plugins.v3/cloudsubscribex/subscribe/engine/naming.py",
)
SyncNamingService = naming.SyncNamingService

# 顶层加载完成即撤掉 baseline 桩：本文件加载 naming 时需要它提供
# normalize_platform_cache_key，但把它留在 sys.modules 里会让后导入的
# engine/service.py 从桩上取 UpgradeBaselineService（MagicMock），顶掉
# test_subscribe_phase_d 的导入断言。tearDownModule 来不及（各文件在
# 跑用例前就已全部导入完），只能在导入时就撤。撤桩后 naming 手里已绑
# 好桩上的函数，不受影响；后跑的文件重新导入真 baseline。
sys.modules.pop("cloudsubscribex.subscribe.engine.baseline", None)


class _FakeService(SyncNamingService):
    """只暴露分类根目录计算所需的最小状态（同 test_type_folder_layout）。"""

    def __init__(self, category="国产剧", **config):
        # 与插件配置解析保持一致：目录名缺省时回落 电影 / 剧集
        config.setdefault("_type_folder_enabled", False)
        config.setdefault("_type_folder_movie", "电影")
        config.setdefault("_type_folder_tv", "剧集")
        super().__init__(SimpleNamespace(**config))
        self._category = category

    def _resolve_classification_category(self, subscribe, mediainfo):
        return self._category

    def _effective_mediainfo(self, subscribe, mediainfo):
        return mediainfo


class TestNamingTypeFolder320(unittest.TestCase):
    def setUp(self):
        self._original_directory_helper = naming.DirectoryHelper
        self._original_logger = naming.logger
        naming.logger = MagicMock()

    def tearDown(self):
        naming.DirectoryHelper = self._original_directory_helper
        naming.logger = self._original_logger

    def test_loads_v3_naming_module(self):
        """本文件测的是 v3 位置，不是 v2 的 subscribe/engine/naming.py。"""
        self.assertTrue(
            str(getattr(naming, "__file__", "")).replace(os.sep, "/").endswith(
                "plugins.v3/cloudsubscribex/subscribe/engine/naming.py"
            ),
            getattr(naming, "__file__", ""),
        )

    # ---- _with_type_folder 归一化 ----

    def test_first_segment_tv_is_stripped_before_inserting_config_name(self):
        """首段是“电视剧”时剥掉再插配置名“剧集”，不叠成 剧集/电视剧。"""
        resolved = SyncNamingService._with_type_folder(
            Path("/媒体库/电视剧/国产剧/宝珠 (2026)"), "/媒体库", "剧集"
        )
        self.assertEqual(Path("/媒体库/剧集/国产剧/宝珠 (2026)"), resolved)

    def test_first_segment_config_name_is_idempotent(self):
        """首段已是配置名“剧集”时保持不变，不重复插入。"""
        resolved = SyncNamingService._with_type_folder(
            Path("/媒体库/剧集/国产剧/宝珠 (2026)"), "/媒体库", "剧集"
        )
        self.assertEqual(Path("/媒体库/剧集/国产剧/宝珠 (2026)"), resolved)

    def test_bare_tv_segment_is_replaced_by_config_name(self):
        """路径只剩“电视剧”一段时，归一化后只剩配置名“剧集”。"""
        resolved = SyncNamingService._with_type_folder(
            Path("/媒体库/电视剧"), "/媒体库", "剧集"
        )
        self.assertEqual(Path("/媒体库/剧集"), resolved)

    def test_config_name_tv_itself_keeps_single_segment(self):
        """配置名本身就是“电视剧”时，剥掉再插回，结果仍是单层。"""
        resolved = SyncNamingService._with_type_folder(
            Path("/媒体库/电视剧/国产剧"), "/媒体库", "电视剧"
        )
        self.assertEqual(Path("/媒体库/电视剧/国产剧"), resolved)

    def test_movie_folder_is_unaffected(self):
        """电影目录不受电视归一化影响，仍按原有幂等逻辑处理。"""
        self.assertEqual(
            Path("/媒体库/电影/外语电影"),
            SyncNamingService._with_type_folder(
                Path("/媒体库/电影/外语电影"), "/媒体库", "电影"
            ),
        )
        self.assertEqual(
            Path("/媒体库/电影/外语电影"),
            SyncNamingService._with_type_folder(
                Path("/媒体库/外语电影"), "/媒体库", "电影"
            ),
        )

    def test_root_only_path_gets_type_folder(self):
        """只有根目录时仍能插入类型目录（空余段不报错）。"""
        resolved = SyncNamingService._with_type_folder(
            Path("/媒体库"), "/媒体库", "剧集"
        )
        self.assertEqual(Path("/媒体库/剧集"), resolved)

    def test_outside_root_path_is_left_untouched(self):
        """不在媒体库根目录下的路径原样返回，不做归一化。"""
        resolved = SyncNamingService._with_type_folder(
            Path("/其他/电视剧/国产剧"), "/媒体库", "剧集"
        )
        self.assertEqual(Path("/其他/电视剧/国产剧"), resolved)

    # ---- 兜底分支 fallback 产“电视剧”时打 warning ----

    @staticmethod
    def _mediainfo(media_type):
        return SimpleNamespace(
            type=media_type,
            category=None,
            library_category=None,
            media_source="tmdb",
            media_id="1",
            tmdb_id=1,
            title="宝珠",
            year="2026",
        )

    def _root(self, media_type, root_path="/媒体库", **config):
        service = _FakeService(**config)
        return service._platform_classified_root(root_path, None, self._mediainfo(media_type))

    def test_fallback_tv_without_type_folder_warns(self):
        """宿主目录不可用 + 未启用类型目录：兜底产“电视剧”时打 warning。"""
        naming.DirectoryHelper = None
        resolved = self._root(MediaType.TV, "/媒体库")
        self.assertEqual(Path("/媒体库/电视剧/国产剧"), resolved)
        naming.logger.warning.assert_called_once()
        message = str(naming.logger.warning.call_args[0][0])
        self.assertIn("电视剧", message)

    def test_fallback_movie_without_type_folder_does_not_warn(self):
        """同样兜底，电影产“电影”时不打 warning。"""
        naming.DirectoryHelper = None
        service = _FakeService(category="外语电影")
        resolved = service._platform_classified_root(
            "/媒体库", None, self._mediainfo(MediaType.MOVIE)
        )
        self.assertEqual(Path("/媒体库/电影/外语电影"), resolved)
        naming.logger.warning.assert_not_called()

    def test_fallback_tv_with_type_folder_does_not_warn(self):
        """启用类型目录时兜底不再产“电视剧”，不打 warning。"""
        naming.DirectoryHelper = None
        resolved = self._root(MediaType.TV, "/媒体库", _type_folder_enabled=True)
        self.assertEqual(Path("/媒体库/剧集/国产剧"), resolved)
        naming.logger.warning.assert_not_called()


if __name__ == "__main__":
    unittest.main()
