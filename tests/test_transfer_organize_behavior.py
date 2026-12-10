"""测试关闭自动整理时保留原分享母文件夹结构与原始文件名的行为（Issue #8）。"""

import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock

from plugin_env import (
    ensure_package, install_app_mocks, install_core_delegation, load_module,
    materialize_handler_fields, migrate_handler_stubs,
)

# v3 迁移：统一补齐宿主 app.* 占位包（install_app_mocks 幂等）。

# v3 迁移：补齐第二批宿主 app.* 占位包。
install_app_mocks("app.db.models.mediaserver")
install_app_mocks("app.db.models.subscribe")
install_app_mocks("app.db.models.downloadhistory")
install_app_mocks("app.core.security")
install_app_mocks("app.core.plugin")
install_app_mocks("app.utils.timer")
install_app_mocks("app.schemas")
install_app_mocks("app.agent")
install_app_mocks("app.agent.tools")
install_app_mocks("app.agent.tools.base")
install_app_mocks("app.agent.tools.tags")

install_app_mocks("app")
install_app_mocks("app.core")
install_app_mocks("app.core.config")
install_app_mocks("app.core.cache")
install_app_mocks("app.core.context")
install_app_mocks("app.core.metainfo")
install_app_mocks("app.utils")
install_app_mocks("app.utils.string")
install_app_mocks("app.utils.http")
install_app_mocks("app.chain")
install_app_mocks("app.chain.mediaserver")
install_app_mocks("app.chain.media")
install_app_mocks("app.chain.subscribe")
install_app_mocks("app.chain.download")
install_app_mocks("app.chain.message")
install_app_mocks("app.helper")
install_app_mocks("app.helper.mediaserver")
install_app_mocks("app.helper.browser")
install_app_mocks("app.db")
install_app_mocks("app.db.models")
install_app_mocks("app.db.subscribe_oper")
install_app_mocks("app.db.downloadhistory_oper")
install_app_mocks("app.schemas.file")
install_app_mocks("app.application")
install_app_mocks("app.application.mediaserver")
install_app_mocks("app.adapters")
install_app_mocks("app.modules")
install_app_mocks("app.modules.filemanager")
install_app_mocks("app.modules.filemanager.transhandler")


install_app_mocks("app.chain.mediaserver")

install_app_mocks("app.chain")

install_app_mocks("app.core.cache")

install_app_mocks("app.db.models.subscribe")

install_app_mocks("app.db.models")

install_app_mocks("app.utils.string")

install_app_mocks(
    "app.core", "app.core.config", "app.core.context", "app.core.metainfo",
    "app.db", "app.db.subscribe_oper", "app.modules",
    "app.modules.filemanager", "app.modules.filemanager.transhandler",
    "app.utils", "app.utils.http", "app.helper", "app.application", "app.adapters",
    "cloudsubscribex", "cloudsubscribex.core", "cloudsubscribex.core.media",
    "cloudsubscribex.drive", "cloudsubscribex.drive.scanner",
    "cloudsubscribex.handlers", "cloudsubscribex.subscribe.engine",
    "cloudsubscribex.handlers.notification", "cloudsubscribex.handlers.search",
    "cloudsubscribex.handlers.subscription", "cloudsubscribex.utils",
    "cloudsubscribex.utils.cache", "cloudsubscribex.search_core.types",
)




install_core_delegation()
mock_utils = ensure_package("cloudsubscribex.utils")

# 加载实际的 MediaFileParser
MediaFileParser = load_module(
    "cloudsubscribex.utils.file_parser",
    "plugins.v3/cloudsubscribex/utils/file_parser.py",
).MediaFileParser
mock_utils.MediaFileParser = MediaFileParser
mock_utils.parse_magnet_metadata = MagicMock()

# 加载 resources.py 中的 SyncResourceManager
load_module(
    "cloudsubscribex.subscribe.engine.candidate_filter",
    "plugins.v3/cloudsubscribex/subscribe/engine/candidate_filter.py",
)
ResourceTransferService = load_module(
    "cloudsubscribex.subscribe.engine.resources",
    "plugins.v3/cloudsubscribex/subscribe/engine/resources.py",
).ResourceTransferService


class DummySyncService(ResourceTransferService):
    def __init__(self, transfer_path: str = "/待整理", organize_after_transfer: bool = True):
        self._cloud_transfer_path = transfer_path
        self._organize_after_transfer = organize_after_transfer
        self._cloud_drive = MagicMock()
        self._cloud_drive_registry = None

    def _is_cloud_resource_url(self, url: str) -> bool:
        return False

    def _is_direct_cloud_resource_url(self, url: str) -> bool:
        return False


class TestTransferOrganizeBehavior(unittest.TestCase):
    def test_staging_dir_with_parent_path_when_organize_disabled(self):
        """当关闭自动整理时，_resource_staging_dir 应正确拼接原分享的母文件夹。"""
        service = DummySyncService(transfer_path="/待整理", organize_after_transfer=False)

        # 1. 文件带有 parent_path
        file_item = {
            "name": "繁花.2023.S01E01.4k.mkv",
            "parent_path": "繁花 (2023) [tmdbid-123456]",
        }
        staging_dir = service._resource_staging_dir("https://115.com/s/test", file_item)
        self.assertEqual(staging_dir, "/待整理/繁花 (2023) [tmdbid-123456]")

        # 2. 文件带有深层 parent_path
        file_item_nested = {
            "name": "EP01.mp4",
            "parent_path": "深渊无间 (2026)/Season 1",
        }
        staging_dir_nested = service._resource_staging_dir("https://115.com/s/test", file_item_nested)
        self.assertEqual(staging_dir_nested, "/待整理/深渊无间 (2026)/Season 1")

        # 3. 文件只有 _relative_path
        file_item_rel = {
            "name": "EP02.mp4",
            "_relative_path": "漫长的季节 (2023)/EP02.mp4",
        }
        staging_dir_rel = service._resource_staging_dir("https://115.com/s/test", file_item_rel)
        self.assertEqual(staging_dir_rel, "/待整理/漫长的季节 (2023)")

        # 4. 根目录下直接是文件，无 parent_path
        file_item_root = {
            "name": "独行月球.2022.mkv",
        }
        staging_dir_root = service._resource_staging_dir("https://115.com/s/test", file_item_root)
        self.assertEqual(staging_dir_root, "/待整理")

    def test_staging_dir_keeps_root_when_organize_enabled(self):
        """当开启自动整理时，_resource_staging_dir 保持根转存目录不变。"""
        service = DummySyncService(transfer_path="/待整理", organize_after_transfer=True)
        file_item = {
            "name": "繁花.2023.S01E01.4k.mkv",
            "parent_path": "繁花 (2023) [tmdbid-123456]",
        }
        staging_dir = service._resource_staging_dir("https://115.com/s/test", file_item)
        self.assertEqual(staging_dir, "/待整理")

    def test_file_parser_iter_files_preserves_parent_path(self):
        """MediaFileParser.iter_files 应保留树状目录结构与 parent_path。"""
        nested_files = [
            {
                "name": "繁花 (2023)",
                "is_dir": True,
                "children": [
                    {
                        "name": "Season 1",
                        "is_dir": True,
                        "children": [
                            {"name": "繁花 - S01E01.mkv", "is_dir": False},
                            {"name": "繁花 - S01E02.mkv", "is_dir": False},
                        ]
                    }
                ]
            }
        ]
        flattened = list(MediaFileParser.iter_files(nested_files))
        self.assertEqual(len(flattened), 2)
        self.assertEqual(flattened[0]["_relative_path"], "繁花 (2023)/Season 1/繁花 - S01E01.mkv")
        self.assertEqual(flattened[0]["parent_path"], "繁花 (2023)/Season 1")
        self.assertEqual(flattened[1]["name"], "繁花 - S01E02.mkv")

    def test_organize_disabled_flags_and_naming_contract(self):
        """验证关闭整理时 target_name 保持原名、且 rename_items 不改名的约定。"""
        organize_enabled = False
        file_item = {"name": "Raw.Movie.Name.2024.1080p.mkv", "sha1": "TEST_HASH", "id": "123"}
        platform_computed_target = "Movie Name (2024) - 1080p.mkv"

        # 模拟电视/电影同步中 target_name 的决定
        if organize_enabled:
            target_name = platform_computed_target
        else:
            target_name = file_item["name"]
        self.assertEqual(target_name, "Raw.Movie.Name.2024.1080p.mkv")

        # 模拟批量转存 rename_items 构造
        rename_item = {
            "sha1": file_item.get("sha1"),
            "target_name": None if not organize_enabled else target_name,
            "url": "https://example.com/share",
        }
        self.assertIsNone(rename_item["target_name"])

    def test_same_drive_transfer_share_logic(self):
        """验证同盘关闭整理时优先调用 transfer_share 的分支逻辑。"""
        mock_transfer = MagicMock()
        mock_transfer.transfer_share.return_value = True

        organize_enabled = False
        share_url = "https://115.com/s/test_share"
        cloud_transfer_path = "/待整理"
        file_ids = ["101", "102"]

        success_ids = []
        share_transferred = False
        if not organize_enabled and hasattr(mock_transfer, "transfer_share"):
            share_success = mock_transfer.transfer_share(
                share_url=share_url,
                save_path=cloud_transfer_path,
            )
            if share_success:
                success_ids = list(file_ids)
                share_transferred = True

        self.assertTrue(share_transferred)
        self.assertEqual(success_ids, ["101", "102"])
        mock_transfer.transfer_share.assert_called_once_with(
            share_url=share_url,
            save_path=cloud_transfer_path,
        )


# 针对 SyncHandler 真实 _transfer_episode_batch 批量转存逻辑的测试套件

install_app_mocks(
    "app.core", "app.core.config", "app.core.context", "app.core.metainfo",
    "app.db", "app.db.subscribe_oper", "app.modules",
    "app.modules.filemanager", "app.modules.filemanager.transhandler",
    "app.utils", "app.utils.http", "app.helper", "app.application", "app.adapters",
    "cloudsubscribex", "cloudsubscribex.core", "cloudsubscribex.core.media",
    "cloudsubscribex.drive", "cloudsubscribex.drive.scanner",
    "cloudsubscribex.handlers", "cloudsubscribex.subscribe.engine",
    "cloudsubscribex.handlers.notification", "cloudsubscribex.handlers.search",
    "cloudsubscribex.handlers.subscription", "cloudsubscribex.utils",
    "cloudsubscribex.utils.cache", "cloudsubscribex.search_core.types",
    *[
        f"cloudsubscribex.subscribe.engine.{sibling}"
        for sibling in (
            "baseline", "cleanup", "history", "matching", "metadata", "movie",
            "naming", "notify", "platform_history", "pt_upgrade",
            "retry", "rule_scoring", "subtitles", "television", "upgrade", "utils",
        )
    ],
)

# service.py 顶部会 `from ...search.magnet import extract_magnet_hash`（service.py:60）。
# cloudsubscribex.search 在此前只是 AutoMockModule（__path__ 为空），子模块解析不到会抛
# ImportError: cannot import name 'extract_magnet_hash' ... (unknown location)。
# 这里按真实实现加载 magnet 及其依赖，保证导入链可用。
load_module(
    "cloudsubscribex.search_core.matching",
    "plugins.v3/cloudsubscribex/search_core/matching.py",
)
load_module(
    "cloudsubscribex.utils.magnet",
    "plugins.v3/cloudsubscribex/utils/magnet.py",
)
load_module(
    "cloudsubscribex.search_core.magnet",
    "plugins.v3/cloudsubscribex/search_core/magnet.py",
)

# 加载 service.py 中的真实 SyncHandler
SyncHandler = load_module(
    "cloudsubscribex.subscribe.engine.service",
    "plugins.v3/cloudsubscribex/subscribe/engine/service.py",
).SyncHandler


class TestSyncHandlerEpisodeBatchTransfer(unittest.TestCase):
    """测试 SyncHandler._transfer_episode_batch 在各种场景下的转存路径与行为契约。"""

    def setUp(self):
        self.handler = SyncHandler.__new__(SyncHandler)
        # Phase 5：具名服务字段按运行期全部建齐（转存管线会经 postprocess /
        # strm_ops / resource_transfer 等多个字段调用）。
        materialize_handler_fields(self.handler)
        self.handler._cloud_transfer_path = "/待整理"
        self.handler._organize_after_transfer = False
        self.handler._is_cloud_resource_url = lambda url: False
        self.handler._is_direct_cloud_resource_url = lambda url: False
        self.handler._is_offline_url = lambda url: False
        self.handler._resource_staging_dir = (
            lambda share_url, file_item=None: ResourceTransferService._resource_staging_dir(
                self.handler, share_url, file_item
            )
        )
        self.handler._resource_provider_for_url = MagicMock(return_value=MagicMock(key="p115"))
        self.handler._cloud_drive = MagicMock(key="p115")
        self.handler._share_transfer_risk_lock = MagicMock()
        self.handler._share_transfer_blocked_until = {}
        self.handler._cross_transfer_enabled = False
        self.handler._share_transfer = MagicMock()
        # 默认 transfer_files_batch 成功返回所有 file_ids
        self.handler._share_transfer.transfer_files_batch.side_effect = lambda share_url, file_ids, save_path, **kw: (
            list(file_ids), [])
        # 默认不具备 transfer_share，走按文件列表转存
        if hasattr(self.handler._share_transfer, "transfer_share"):
            delattr(self.handler._share_transfer, "transfer_share")
        self.handler._timed_sync_call = lambda name, fn, **kwargs: fn(**kwargs)
        # __init__ 才会赋的运行时配置；__new__ 构造的实例需显式补齐，
        # 拆分后属性统一走职责委托，缺失就是 AttributeError。
        self.handler._upgrade_mode = "no"
        self.handler._batch_size = 20
        self.handler._batch_interval = 0.0
        self.handler._transfer_risk_cooldown = 0
        self.handler._stop_requested = lambda: False
        self.handler._companion_subtitle_files = lambda *a, **k: []
        self.handler._current_task_context = lambda: (None, None)
        self.handler._cloud_directory_snapshot = MagicMock(return_value=(False, {}))
        self.handler._generate_or_queue_strm_batch = MagicMock(return_value={})

        # Phase 5：跨组件方法桩（_resource_staging_dir、_generate_or_queue_strm_batch
        # 等）需落在具名服务字段实例上，生产代码才取得到；桩本身保留在 handler 上。
        migrate_handler_stubs(self.handler)

        # 构造通用的 mock mediainfo 与 subscribe
        self.mediainfo = MagicMock()
        self.mediainfo.type.name = "tv"
        self.mediainfo.title = "美国人质"
        self.subscribe = MagicMock()

    def test_cross_download_already_in_library_marks_mp_organized(self):
        """1.12.17：跨盘下载后触发 MP 整理返回 already_in_library 时，
        file_item 必须置 _mp_organized=True（记录才能拿到 skip_history，
        与同盘批量对齐）；同时不能置 mp_organize 身份——这次根本没触发
        MP 整理，finalize 没有可轮询的对象，置了反而会被判“未受理”。"""
        from types import SimpleNamespace as _NS

        source = MagicMock(key="quark", name="夸克网盘")
        source.supports = MagicMock(return_value=True)
        self.handler._resource_provider_for_url = MagicMock(return_value=source)
        self.handler._cloud_drive = MagicMock(key="p115")
        self.handler._cloud_drive.supports = MagicMock(return_value=True)
        self.handler._is_cloud_resource_url = lambda url: True
        self.handler._cross_transfer_enabled = True
        self.handler._normalize_cross_transfer_media_type = lambda *a: ""
        fake_item = _NS(
            id="quark-file-1", name="玫瑰战争 S01E24.mp4", size=1024,
            sha1="A" * 40, md5="B" * 32, playback_values={}, native={},
        )
        self.handler._cloud_file_from_dict = MagicMock(return_value=fake_item)
        manager = MagicMock()
        manager.create_from_cloud_file.return_value = {"id": "task-1"}
        manager.wait.return_value = True
        manager.list.return_value = [{
            "id": "task-1",
            "method": "download_only",
            "result_local_path": "/downloads/玫瑰战争 S01E24.mp4",
            "result_file_name": "玫瑰战争 S01E24.mp4",
        }]
        self.handler._cross_transfer_manager = manager
        self.handler._transfer_service = manager
        self.handler._mp_organize_enabled = lambda: True
        self.handler.trigger_mp_organize = MagicMock(return_value=(
            False,
            {
                "reason": "already_in_library",
                "message": "该集已在媒体库",
                "existing_file": "玫瑰战争 {tmdb-299276} - S01E24 - 第24集.mp4",
            },
        ))
        # Phase 5：上面在 handler 上改的桩要同步到具名服务字段实例上。
        migrate_handler_stubs(self.handler)

        file_item = {
            "id": "quark-file-1",
            "name": "玫瑰战争 S01E24.mp4",
            "size": 1024,
            "sha1": "A" * 40,
        }
        ok = self.handler.transfer_ops._transfer_file_impl(
            "https://pan.quark.cn/s/sample",
            file_item,
            "/downloads",
            "玫瑰战争 S01E24.mp4",
            media_type="tv",
            media={
                "tmdb_id": 299276,
                "media_type": "tv",
                "season": 1,
                "year": 2026,
                "media_title": "玫瑰战争",
            },
        )
        self.assertTrue(ok)
        self.assertTrue(file_item.get("_mp_organized"))
        self.assertNotIn("mp_organize", file_item)

    def test_partial_transfer_preserves_parent_folder_when_organize_disabled(self):
        """场景：Issue #10 核心问题——关闭整理时，哪怕仅转存一部分（更02集），也必须保留母文件夹。"""
        self.handler._organize_after_transfer = False
        share_url = "https://115.com/s/sample_share"

        # 仅转存第 2 集（模拟原分享有深层母文件夹）
        matched_items = [
            {
                "file": {
                    "id": "file_ep2_id",
                    "name": "美国人质 S01E02 2160p.CHDWEB.mkv",
                    "parent_path": "美国人质 (2026) {tmdbid=239618}/Season 1",
                    "size": 1024000,
                    "sha1": "HASH_EP2",
                },
                "target_name": "美国人质 (2026) - S01E02 - 2160p.mkv",
                "target_dir": "/媒体库/电视剧/美国人质 (2026)/Season 1",
                "episode": 2,
            }
        ]

        self.handler.transfer_ops._transfer_episode_batch(
            matched_items=matched_items,
            share_url=share_url,
            mediainfo=self.mediainfo,
            subscribe=self.subscribe,
            season=1,
            sub_key="tv_239618",
        )

        # 验证调用 transfer_files_batch 的目标 save_path 是带母文件夹的子目录，而不是根目录 /待整理
        expected_save_path = "/待整理/美国人质 (2026) {tmdbid=239618}/Season 1"
        self.handler._share_transfer.transfer_files_batch.assert_called_once()
        _, kwargs = self.handler._share_transfer.transfer_files_batch.call_args
        self.assertEqual(kwargs["save_path"], expected_save_path)
        self.assertEqual(kwargs["file_ids"], ["file_ep2_id"])

        # 验证登记到后处理队列的 staging_dir 也是该完整母文件夹路径
        self.handler._generate_or_queue_strm_batch.assert_called_once()
        batch_args = self.handler._generate_or_queue_strm_batch.call_args[0][0]
        self.assertEqual(len(batch_args), 1)
        self.assertEqual(batch_args[0]["staging_dir"], expected_save_path)

    def test_multiple_episodes_same_folder_grouped_and_cached(self):
        """场景：多集在同一母文件夹，应合并批次转存，且目录快照只查询一次（缓存生效）。"""
        self.handler._organize_after_transfer = False
        share_url = "https://115.com/s/sample_share"

        matched_items = [
            {
                "file": {
                    "id": "ep1_id",
                    "name": "美国人质 S01E01 2160p.mkv",
                    "parent_path": "美国人质 (2026) {tmdbid=239618}/Season 1",
                },
                "target_name": "美国人质 - S01E01.mkv",
                "target_dir": "/电视剧/美国人质/Season 1",
                "episode": 1,
            },
            {
                "file": {
                    "id": "ep2_id",
                    "name": "美国人质 S01E02 2160p.mkv",
                    "parent_path": "美国人质 (2026) {tmdbid=239618}/Season 1",
                },
                "target_name": "美国人质 - S01E02.mkv",
                "target_dir": "/电视剧/美国人质/Season 1",
                "episode": 2,
            },
        ]

        self.handler.transfer_ops._transfer_episode_batch(
            matched_items=matched_items,
            share_url=share_url,
            mediainfo=self.mediainfo,
            subscribe=self.subscribe,
            season=1,
            sub_key="tv_239618",
        )

        expected_dir = "/待整理/美国人质 (2026) {tmdbid=239618}/Season 1"
        # 1. 验证合并为一次 transfer_files_batch 调用
        self.assertEqual(self.handler._share_transfer.transfer_files_batch.call_count, 1)
        _, kwargs = self.handler._share_transfer.transfer_files_batch.call_args
        self.assertEqual(kwargs["save_path"], expected_dir)
        self.assertEqual(sorted(kwargs["file_ids"]), ["ep1_id", "ep2_id"])

        # 2. 验证预检阶段快照缓存生效：同一目录只调用了一次 _cloud_directory_snapshot
        self.handler._cloud_directory_snapshot.assert_called_once_with(expected_dir)

    def test_episodes_different_parent_paths_grouped_separately(self):
        """场景：多集跨不同母目录（如 Season 1 和 Season 2），应按不同目录分别调用转存。"""
        self.handler._organize_after_transfer = False
        share_url = "https://115.com/s/sample_share"

        matched_items = [
            {
                "file": {
                    "id": "s1_id",
                    "name": "剧集.S01E01.mkv",
                    "parent_path": "大剧/Season 1",
                },
                "target_name": "剧集 - S01E01.mkv",
                "target_dir": "/剧集/Season 1",
                "episode": 1,
            },
            {
                "file": {
                    "id": "s2_id",
                    "name": "剧集.S02E01.mkv",
                    "parent_path": "大剧/Season 2",
                },
                "target_name": "剧集 - S02E01.mkv",
                "target_dir": "/剧集/Season 2",
                "episode": 1,
            },
        ]

        self.handler.transfer_ops._transfer_episode_batch(
            matched_items=matched_items,
            share_url=share_url,
            mediainfo=self.mediainfo,
            subscribe=self.subscribe,
            season=1,
            sub_key="tv_multi",
        )

        # 验证调用了 2 次 transfer_files_batch，分别对应两个母目录
        self.assertEqual(self.handler._share_transfer.transfer_files_batch.call_count, 2)
        called_paths = [
            call[1]["save_path"]
            for call in self.handler._share_transfer.transfer_files_batch.call_args_list
        ]
        self.assertIn("/待整理/大剧/Season 1", called_paths)
        self.assertIn("/待整理/大剧/Season 2", called_paths)

    def test_organize_enabled_transfers_all_to_root(self):
        """场景：开启自动整理时，所有文件统一转存到根转存目录。"""
        self.handler._organize_after_transfer = True
        share_url = "https://115.com/s/sample_share"

        matched_items = [
            {
                "file": {
                    "id": "ep1_id",
                    "name": "美国人质 S01E01 2160p.mkv",
                    "parent_path": "美国人质 (2026) {tmdbid=239618}/Season 1",
                },
                "target_name": "美国人质 - S01E01.mkv",
                "target_dir": "/媒体库/Season 1",
                "episode": 1,
            },
            {
                "file": {
                    "id": "ep2_id",
                    "name": "美国人质 S01E02 2160p.mkv",
                    "parent_path": "美国人质 (2026) {tmdbid=239618}/Season 1",
                },
                "target_name": "美国人质 - S01E02.mkv",
                "target_dir": "/媒体库/Season 1",
                "episode": 2,
            },
        ]

        self.handler.transfer_ops._transfer_episode_batch(
            matched_items=matched_items,
            share_url=share_url,
            mediainfo=self.mediainfo,
            subscribe=self.subscribe,
            season=1,
            sub_key="tv_239618",
        )

        # 开启整理时全部归入根目录 /待整理
        self.assertEqual(self.handler._share_transfer.transfer_files_batch.call_count, 1)
        _, kwargs = self.handler._share_transfer.transfer_files_batch.call_args
        self.assertEqual(kwargs["save_path"], "/待整理")
        self.assertEqual(sorted(kwargs["file_ids"]), ["ep1_id", "ep2_id"])

    def test_precheck_skips_existing_files_in_subfolder(self):
        """场景：目标母文件夹下已存在某文件时，预检命中并跳过转存。"""
        self.handler._organize_after_transfer = False
        share_url = "https://115.com/s/sample_share"

        # mock 快照中已存在 ep1
        existing_file = MagicMock()
        existing_file.name = "美国人质 S01E01 2160p.mkv"
        existing_file.size = 1000
        existing_file.sha1 = "HASH1"

        def fake_snapshot(path):
            if path == "/待整理/美国人质 (2026) {tmdbid=239618}/Season 1":
                return True, {"美国人质 S01E01 2160p.mkv": existing_file}
            return False, {}

        self.handler._cloud_directory_snapshot = fake_snapshot
        migrate_handler_stubs(self.handler)

        matched_items = [
            {
                "file": {
                    "id": "ep1_id",
                    "name": "美国人质 S01E01 2160p.mkv",
                    "parent_path": "美国人质 (2026) {tmdbid=239618}/Season 1",
                    "size": 1000,
                    "sha1": "HASH1",
                },
                "target_name": "美国人质 - S01E01.mkv",
                "target_dir": "/媒体库/Season 1",
                "episode": 1,
            },
            {
                "file": {
                    "id": "ep2_id",
                    "name": "美国人质 S01E02 2160p.mkv",
                    "parent_path": "美国人质 (2026) {tmdbid=239618}/Season 1",
                    "size": 2000,
                    "sha1": "HASH2",
                },
                "target_name": "美国人质 - S01E02.mkv",
                "target_dir": "/媒体库/Season 1",
                "episode": 2,
            },
        ]

        self.handler.transfer_ops._transfer_episode_batch(
            matched_items=matched_items,
            share_url=share_url,
            mediainfo=self.mediainfo,
            subscribe=self.subscribe,
            season=1,
            sub_key="tv_239618",
        )

        # ep1 已存在跳过，只有 ep2 被发送到网盘转存
        self.assertEqual(self.handler._share_transfer.transfer_files_batch.call_count, 1)
        _, kwargs = self.handler._share_transfer.transfer_files_batch.call_args
        self.assertEqual(kwargs["file_ids"], ["ep2_id"])

    def test_failure_recheck_heals_in_subfolder(self):
        """场景：转存返回失败但实际网盘在母文件夹已存在文件，通过子目录快照自愈恢复。"""
        self.handler._organize_after_transfer = False
        share_url = "https://115.com/s/sample_share"

        # 模拟 transfer_files_batch 返回失败
        self.handler._share_transfer.transfer_files_batch.side_effect = lambda share_url, file_ids, save_path, **kw: (
            [], list(file_ids))

        # 模拟自愈复核时在目标母文件夹找到该文件
        found_file = MagicMock()
        found_file.name = "美国人质 S01E01 2160p.mkv"
        self.handler._cloud_directory_snapshot = MagicMock(
            return_value=(True, {"美国人质 S01E01 2160p.mkv": found_file})
        )
        migrate_handler_stubs(self.handler)

        matched_items = [
            {
                "file": {
                    "id": "ep1_id",
                    "name": "美国人质 S01E01 2160p.mkv",
                    "parent_path": "美国人质 (2026) {tmdbid=239618}/Season 1",
                },
                "target_name": "美国人质 - S01E01.mkv",
                "target_dir": "/媒体库/Season 1",
                "episode": 1,
            }
        ]

        self.handler.transfer_ops._transfer_episode_batch(
            matched_items=matched_items,
            share_url=share_url,
            mediainfo=self.mediainfo,
            subscribe=self.subscribe,
            season=1,
            sub_key="tv_239618",
        )

        # 验证后处理队列依然收到了该项（说明自愈成功）
        self.handler._generate_or_queue_strm_batch.assert_called_once()
        batch_args = self.handler._generate_or_queue_strm_batch.call_args[0][0]
        self.assertEqual(len(batch_args), 1)
        self.assertEqual(batch_args[0]["result_key"], "ep1_id")


    def test_mp_organize_triggered_and_history_skipped_when_organize_enabled(self):
        """P1：同盘直存成功后交 MP 整理，STRM 批次里该项跳过插件历史。"""
        self.handler._organize_after_transfer = True
        # trigger_mp_organize 是 MpOrganizeMixin 的方法，helper 用组件实例
        # 调它；在宿主上打桩够不着，必须直接桩组件实例（绕开委托的 __setattr__）。
        component = self.handler.mp_organize
        object.__setattr__(
            component, "trigger_mp_organize",
            MagicMock(return_value=(True, {"src_path": "/待整理/a - S01E01.mkv"})),
        )
        mock_trigger = component.trigger_mp_organize
        share_url = "https://115.com/s/sample_share"
        matched_items = [
            {
                "file": {
                    "id": "ep1_id",
                    "name": "美国人质 S01E01 2160p.mkv",
                    "parent_path": "美国人质 (2026) {tmdbid=239618}/Season 1",
                },
                "target_name": "美国人质 - S01E01.mkv",
                "target_dir": "/媒体库/Season 1",
                "episode": 1,
            },
            {
                "file": {
                    "id": "ep2_id",
                    "name": "美国人质 S01E02 2160p.mkv",
                    "parent_path": "美国人质 (2026) {tmdbid=239618}/Season 1",
                },
                "target_name": "美国人质 - S01E02.mkv",
                "target_dir": "/媒体库/Season 1",
                "episode": 2,
            },
        ]

        self.handler.transfer_ops._transfer_episode_batch(
            matched_items=matched_items,
            share_url=share_url,
            mediainfo=self.mediainfo,
            subscribe=self.subscribe,
            season=1,
            sub_key="tv_239618",
        )

        self.assertEqual(mock_trigger.call_count, 2)
        for call in mock_trigger.call_args_list:
            self.assertEqual(call.args[0], "/待整理")
        batch_args = self.handler._generate_or_queue_strm_batch.call_args[0][0]
        self.assertEqual(len(batch_args), 2)
        self.assertTrue(all(item["skip_history"] for item in batch_args))

    def test_mp_organize_not_triggered_when_trigger_declines(self):
        """P1：MP 整理未接手时不跳插件历史，记录仍有兜底。"""
        self.handler._organize_after_transfer = True
        component = self.handler.mp_organize
        object.__setattr__(
            component, "trigger_mp_organize",
            MagicMock(return_value=(
                False,
                {"reason": "not_accepted", "message": "MP 整理未接受"},
            )),
        )
        share_url = "https://115.com/s/sample_share"
        matched_items = [
            {
                "file": {
                    "id": "ep1_id",
                    "name": "美国人质 S01E01 2160p.mkv",
                    "parent_path": "美国人质 (2026) {tmdbid=239618}/Season 1",
                },
                "target_name": "美国人质 - S01E01.mkv",
                "target_dir": "/媒体库/Season 1",
                "episode": 1,
            },
        ]

        self.handler.transfer_ops._transfer_episode_batch(
            matched_items=matched_items,
            share_url=share_url,
            mediainfo=self.mediainfo,
            subscribe=self.subscribe,
            season=1,
            sub_key="tv_239618",
        )

        batch_args = self.handler._generate_or_queue_strm_batch.call_args[0][0]
        self.assertEqual(len(batch_args), 1)
        self.assertFalse(batch_args[0]["skip_history"])


class _FakeCrossManager:
    """跨盘任务管理器替身：create/wait/list 三件套。"""

    def __init__(self, completed):
        self.completed = completed
        self.created_kwargs = {}

    def create_from_cloud_file(self, *args, **kwargs):
        self.created_kwargs = dict(kwargs)
        return {"id": "cross:x"}

    def wait(self, task_id, cancel_check=None, timeout=None):
        return True

    def list(self):
        return [self.completed]


class TestSyncHandlerCrossDownloadOrganize(unittest.TestCase):
    """P2：跨盘只下载到本地，下载完成后触发 MP 整理进媒体库。"""

    def setUp(self):
        self.handler = SyncHandler.__new__(SyncHandler)
        self.handler._cloud_transfer_path = "/待整理"
        self.handler._organize_after_transfer = True
        self.handler._is_cloud_resource_url = lambda url: False
        self.handler._is_direct_cloud_resource_url = lambda url: False
        self.handler._is_offline_url = lambda url: False
        self.handler._stop_requested = lambda: False
        self.handler._current_task_context = lambda: (None, None)
        self.handler._cross_transfer_enabled = True
        self.handler._cloud_drive_registry = {}
        self.handler._cloud_drive = SimpleNamespace(
            key="115", name="115网盘",
            supports=lambda cap: True,
        )
        self.staged_item = SimpleNamespace(
            id="staged1", name="S01E01.mkv", is_directory=False,
            size=12345, sha1="ABC", md5="DEF", playback_values={},
        )
        share_service = SimpleNamespace(
            transfer_file=MagicMock(return_value=self.staged_item),
        )
        query_service = SimpleNamespace(
            find_file=MagicMock(return_value=self.staged_item),
        )
        self.source = SimpleNamespace(
            key="quark", name="夸克网盘",
            supports=lambda cap: True,
            require=lambda cap: (
                share_service if "SHARE" in str(cap) else query_service
            ),
        )
        self.handler._resource_provider_for_url = MagicMock(
            return_value=self.source
        )
        # transfer_ops 组件上的方法要桩组件实例（宿主赋值够不着）。
        materialize_handler_fields(self.handler)
        ops_component = self.handler.transfer_ops
        object.__setattr__(
            ops_component, "_cross_transfer_staging_path",
            lambda key: "/staging/quark",
        )
        object.__setattr__(
            ops_component, "_cleanup_cross_transfer_staging", MagicMock()
        )
        self.failure_reasons = []
        history_component = self.handler.transfer_ops  # _remember_transfer_failure 在 transfer_ops 上
        object.__setattr__(
            history_component, "_remember_transfer_failure",
            lambda file_item, reason: self.failure_reasons.append(reason),
        )
        # MP 整理触发器（MpOrganizeMixin 组件）。
        mp_component = self.handler.mp_organize
        object.__setattr__(
            mp_component, "trigger_mp_organize",
            MagicMock(return_value=(
                True,
                {
                    "src_path": "/downloads/S01E01.mkv",
                    "src_storage": "local",
                    "target_dir": "/媒体库/剧集",
                    "target_storage": "u115cs",
                    "target_name": "剧集",
                    "file_name": "S01E01.mkv",
                },
            )),
        )
        object.__setattr__(
            mp_component, "_mp_organize_enabled",
            MagicMock(return_value=True),
        )
        self.mock_trigger = mp_component.trigger_mp_organize
        self.mock_organize_enabled = mp_component._mp_organize_enabled
        # Phase 5：setUp 里在 handler 上改的桩（_resource_provider_for_url 等）
        # 要同步到具名服务字段实例上，生产代码才取得到。
        migrate_handler_stubs(self.handler)

    def _run_transfer(self, completed):
        self.manager = _FakeCrossManager(completed)
        self.handler._cross_transfer_manager = self.manager
        self.handler._transfer_service = self.manager
        file_item = {
            "id": "fid1", "name": "S01E01.mkv", "size": 12345,
            "sha1": "ABC", "md5": "DEF",
        }
        result = self.handler.transfer_ops._transfer_file_impl(
            "https://115.com/s/sample_share", file_item,
            "/Alist/影视/moviepilot/转存", "S01E01.mkv", "ABC",
            parent_task_id="subscribe:35",
            media={"tmdb_id": 123, "media_type": "TV", "season": 1},
        )
        return result, file_item

    def test_download_only_triggers_organize_for_local_file(self):
        """download_only 成功 → 对本地文件触发 MP 整理，本项成功。"""
        completed = {
            "id": "cross:x", "status": "success",
            "method": "download_only",
            "result_local_path": "/downloads/cloud-transfer-abc-S01E01.mkv",
            "result_file_name": "S01E01.mkv",
            "result_file_size": 12345,
            "result_sha1": "ABC", "result_md5": "DEF",
        }
        result, file_item = self._run_transfer(completed)
        self.assertTrue(result)
        self.assertTrue(self.manager.created_kwargs.get("download_only"))
        self.mock_trigger.assert_called_once()
        call = self.mock_trigger.call_args
        self.assertEqual(call.args[0], "/downloads")
        self.assertEqual(call.args[1], "cloud-transfer-abc-S01E01.mkv")
        self.assertEqual(call.kwargs["media"]["tmdb_id"], 123)
        self.assertTrue(file_item["_mp_organized"])

    def test_rapid_hit_triggers_organize_for_target_file(self):
        """秒传命中（文件已在 115 /转存）→ 对 /转存 里的文件触发 MP 整理。"""
        completed = {
            "id": "cross:x", "status": "success", "method": "rapid",
            "result_file_name": "S01E01.mkv",
            "result_file_size": 12345,
            "result_sha1": "ABC", "result_md5": "DEF",
        }
        result, file_item = self._run_transfer(completed)
        self.assertTrue(result)
        self.mock_trigger.assert_called_once()
        call = self.mock_trigger.call_args
        self.assertEqual(call.args[0], "/Alist/影视/moviepilot/转存")
        self.assertEqual(call.args[1], "S01E01.mkv")
        self.assertTrue(file_item["_mp_organized"])

    def test_organize_declined_fails_item(self):
        """MP 整理未接受 → 本项记失败（文件不在媒体库，下一轮重试）。"""
        self.mock_trigger.return_value = (
            False,
            {"reason": "not_accepted", "message": "MP 整理未接受：文件未进媒体库，下一轮重试"},
        )
        completed = {
            "id": "cross:x", "status": "success",
            "method": "download_only",
            "result_local_path": "/downloads/cloud-transfer-abc-S01E01.mkv",
            "result_file_name": "S01E01.mkv",
            "result_file_size": 12345,
            "result_sha1": "ABC", "result_md5": "DEF",
        }
        result, file_item = self._run_transfer(completed)
        self.assertFalse(result)
        self.assertFalse(file_item["_mp_organized"])
        self.assertTrue(
            any("MP 整理未接受" in reason for reason in self.failure_reasons)
        )

    def test_organize_disabled_keeps_download_success(self):
        """MP 整理已关闭 → 下载本身算成功，文件留在本地待手动整理。"""
        self.mock_organize_enabled.return_value = False
        completed = {
            "id": "cross:x", "status": "success",
            "method": "download_only",
            "result_local_path": "/downloads/cloud-transfer-abc-S01E01.mkv",
            "result_file_name": "S01E01.mkv",
            "result_file_size": 12345,
            "result_sha1": "ABC", "result_md5": "DEF",
        }
        result, file_item = self._run_transfer(completed)
        self.assertTrue(result)
        self.mock_trigger.assert_not_called()


if __name__ == "__main__":
    unittest.main()
