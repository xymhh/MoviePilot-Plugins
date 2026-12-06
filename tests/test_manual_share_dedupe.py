"""手动提交分享链接的重复转存与洗版基线回归测试。

复现 Issue：无订阅绑定的手动提交（Emby 电影院卡片“转存入库”）在目标网盘已存在
整理好的集数时，旧实现会绕过去重与洗版逻辑，把整包分享再次转存成“xxx(1).mkv”。
公共 mock 与模块加载逻辑见 ``tests/plugin_env.py``。
"""

import sys
import types
import unittest
from unittest.mock import MagicMock

from plugin_env import (
    OwnerDelegator,
    ensure_package,
    install_app_mocks,
    load_module,
    set_media_type,
)

install_app_mocks(
    "app.core", "app.core.context", "app.core.metainfo", "app.core.cache", "app.core.config",
    "app.helper", "app.application", "app.adapters", "app.schemas.file", "app.db",
    "app.db.models",
    "app.chain", "app.chain.subscribe", "app.chain.media", "app.chain.mediaserver",
    "app.helper.mediaserver",
    "app.db.subscribe_oper", "app.utils", "app.utils.string", "app.utils.http", "app.modules",
    "app.modules.filemanager", "app.modules.filemanager.transhandler",
    "cloudsubscribex", "cloudsubscribex.core",
    "cloudsubscribex.handlers", "cloudsubscribex.subscribe.engine",
    "cloudsubscribex.handlers.notification",
)
MediaType = set_media_type(movie="电影", tv="电视剧")

sys.modules["cloudsubscribex.core"].OwnerDelegator = OwnerDelegator

_notification = ensure_package("cloudsubscribex.handlers.notification")
_notification.MediaServerResolver = MagicMock()
_notification.MediaServerResolver.episode_numbers = MagicMock(return_value=(True, set()))
_notification.MediaServerNotifier = MagicMock()

# 真实加载 subscribe/engine/utils.py（normalize_season/format_episode_ranges）
load_module(
    "cloudsubscribex.subscribe.engine.utils",
    "plugins.v3/cloudsubscribex/subscribe/engine/utils.py",
)
# television.py 顶部引用 SkipStatsCollector 常量，先注册真实模块供相对导入
load_module(
    "cloudsubscribex.core.services.skip_stats",
    "plugins.v3/cloudsubscribex/core/services/skip_stats.py",
)
load_module(
    "cloudsubscribex.subscribe.engine.candidate_filter",
    "plugins.v3/cloudsubscribex/subscribe/engine/candidate_filter.py",
)
_television = load_module(
    "cloudsubscribex.subscribe.engine.television",
    "plugins.v3/cloudsubscribex/subscribe/engine/television.py",
)
_upgrade = load_module(
    "cloudsubscribex.subscribe.engine.upgrade",
    "plugins.v3/cloudsubscribex/subscribe/engine/upgrade.py",
)
# Phase 3a 第 3 项：订阅入口开场/搜索收进 SubscribeFlowService；下面
# FakeOwner 把三个方法委托给真实组件（不用 MagicMock：__getattr__ 给
# 未定义方法返回的 MagicMock 恒真，check_subscribe_stopped 会直接返回）。
_subscribe_flow = load_module(
    "cloudsubscribex.subscribe.engine.subscribe_flow",
    "plugins.v3/cloudsubscribex/subscribe/engine/subscribe_flow.py",
)
SubscribeFlowService = _subscribe_flow.SubscribeFlowService
TelevisionSyncProcessor = _television.TelevisionSyncProcessor
UpgradeService = _upgrade.UpgradeService


class DummyMediaInfo:
    def __init__(self):
        self.title = "兰香如故"
        self.year = "2026"
        self.type = MediaType.TV
        self.original_title = "Against the Current"

    @property
    def title_year(self):
        return f"{self.title} ({self.year})"


def _share_files(count=42):
    return [
        {
            "id": str(episode),
            "name": f"兰香如故.S01E{episode:02d}.mkv",
            "size": 5_200_000_000 + episode,
            "url": "https://115cdn.com/s/resource",
            "is_dir": False,
        }
        for episode in range(1, count + 1)
    ]


class FakeOwner:
    """提供 process_tv_subscribe 依赖的最小宿主体。"""

    def __init__(self, enable_cloud_upgrade, cloud_episodes):
        self._enable_cloud_upgrade = enable_cloud_upgrade
        self.upgrade_calls = 0
        self.transfer_items = []
        self.cloud_episodes = set(cloud_episodes)
        self._CLOUD_MEDIA_ROOT = "/"
        self._cloud_transfer_path = "/整理/待整理"
        self._organize_after_transfer = True
        self._skip_other_season_dirs = True
        self._chain = None
        self._subscribe_handler = MagicMock()
        self._search_handler = MagicMock()
        self._search_handler.get_enabled_sources.return_value = ["manual"]
        self._search_handler._search_label.return_value = "label"
        # 1.6.48 判重：默认关闭，避免 MagicMock 脏数据干扰现有转存断言
        self._episode_dedup_enabled = False
        self._upgrade_mode = "largest"
        # Phase 5：process_tv_subscribe 经 owner.<字段>.<方法> 调用；本类
        # 的桩原来是类上的同名方法，而字段名会被下面的 __getattr__ 变成
        # MagicMock 把桩盖住——这里显式建字段命名空间（仍是 MagicMock，
        # 未定义的照旧返回 Mock），只把类上真实定义的桩指过去。
        for _field, _methods in {
            "transfer_ops": ["_transfer_episode_items"],
            "resource_transfer": [
                "_build_transfer_resource_batches",
                "_resource_input_label",
                "_resolve_candidate_resource_url",
                "_is_supported_resource",
                "_explicit_selection_values",
                "_filter_files_by_explicit_selection",
                "_validated_resource_files",
            ],
            "naming": [
                "_summarize_share_episodes",
                "_scan_cloud_resource_episodes",
                "_platform_target",
                "_cloud_drive_name",
            ],
            "file_matching": ["_match_episode_files"],
            "metadata": ["_set_task_phase"],
            "episode_dedup": ["_episode_dedup_active"],
            "upgrade": ["_process_tv_subscribe_upgrade"],
            "upgrade_baseline": [
                "_read_ep_priority", "_build_episode_baseline",
            ],
            # check_subscribe_stopped 等开场流程在 subscribe_flow 组件上，
            # 本类的同名方法就是调 SubscribeFlowService(self) 的薄壳。
            "subscribe_flow": [
                "check_subscribe_stopped",
                "prepare_subscribe_entry",
                "collect_subscribe_resources",
            ],
            "upgrade_rule_scoring": ["_get_mp_rule_score"],
        }.items():
            _namespace = MagicMock()
            for _method in _methods:
                if any(
                    _method in _cls.__dict__
                    for _cls in type(self).__mro__
                ):
                    setattr(_namespace, _method, getattr(self, _method))
            setattr(self, _field, _namespace)

    def _cloud_drive_name(self):
        return "115网盘"

    def _stop_requested(self):
        return False

    def __getattr__(self, name):
        # 未显式定义的宿主能力按空实现处理，避免测试因日志/格式化辅助方法失败。
        value = MagicMock()
        setattr(self, name, value)
        return value

    def _is_cloud_upgrade_subscribe(self, subscribe):
        return False

    # Phase 3a 第 3 项：订阅入口公共流程（真实组件实现，宿主即 owner）。
    def check_subscribe_stopped(self):
        return SubscribeFlowService(self).check_subscribe_stopped()

    def prepare_subscribe_entry(
            self, subscribe, media_type, manual_resources=None,
            mediainfo_kwargs=None,
    ):
        return SubscribeFlowService(self).prepare_subscribe_entry(
            subscribe, media_type, manual_resources, mediainfo_kwargs
        )

    def collect_subscribe_resources(
            self, subscribe, mediainfo, media_type, **kwargs
    ):
        return SubscribeFlowService(self).collect_subscribe_resources(
            subscribe, mediainfo, media_type, **kwargs
        )

    # v1.29.4 第 3 步：洗版入口变薄后经统一流水线回流，UpgradeService
    # 的 self.process_tv_subscribe 经 OwnerDelegator 落到宿主这里（线上
    # 宿主是 SyncHandler，它的同名方法再转发给 TelevisionSyncProcessor）；
    # 这里同样是薄壳。没有它时 __getattr__ 会给一个 MagicMock 把调用吞掉。
    def process_tv_subscribe(self, subscribe, history, transfer_details,
                             transferred_count, manual_resources=None,
                             allow_upgrade=True, manual_upgrade=False,
                             target_episodes=None, transient_target=False,
                             _upgrade_plan=None):
        return TelevisionSyncProcessor(self).process_tv_subscribe(
            subscribe, history, transfer_details, transferred_count,
            manual_resources=manual_resources, allow_upgrade=allow_upgrade,
            manual_upgrade=manual_upgrade, target_episodes=target_episodes,
            transient_target=transient_target, _upgrade_plan=_upgrade_plan,
        )

    def _episode_dedup_active(self):
        # 显式关闭判重门：__getattr__ 的 MagicMock 默认为真，会污染转存路径。
        return False

    def _process_tv_subscribe_upgrade(self, **kwargs):
        self.upgrade_calls += 1
        return kwargs.get("transferred_count", 0)

    def _set_task_phase(self, *args, **kwargs):
        return None

    def _timed_sync_call(self, name, func, *args, **kwargs):
        return func(*args, **kwargs)

    def subscription_budget_key(self, subscribe, media_type=None):
        return "budget-key"

    def _subscribe_mediainfo(self, subscribe, media_type, cache=True):
        return DummyMediaInfo()

    def _format_episode_ranges(self, episodes):
        return ",".join(str(value) for value in sorted(episodes))

    def _scan_cloud_resource_episodes(self, **kwargs):
        return True, set(self.cloud_episodes), "115网盘媒体路径"

    def _reconcile_subscribe_physical_episodes(self, **kwargs):
        return None

    def _build_transfer_resource_batches(self, sources, results):
        return [(source, list(results.get(source) or []), False) for source in sources]

    def _resource_input_label(self, url):
        return "分享"

    def _resource_log_reference(self, url):
        return url

    def _resolve_candidate_resource_url(self, candidates, index, resource, label, log_prefix=""):
        return resource.get("url")

    def _is_supported_resource(self, resource, url):
        return True

    def _is_offline_url(self, url):
        return False

    def _is_magnet_url(self, url):
        return False

    def _is_ed2k_url(self, url):
        return False

    def _explicit_selection_values(self, resource):
        # 真实实现见 plugins.v3/cloudsubscribex/subscribe/engine/resources.py:675：
        # 读取资源上用户显式勾选的文件标识（预览面板单条/批量转存用）；
        # 普通资源没有勾选信息，返回空 → 后续按整包处理。
        # 这里必须显式返回二元组：FakeOwner.__getattr__ 的 MagicMock 默认值
        # 解包会抛 "not enough values to unpack (expected 2, got 0)"，
        # 被 process_tv_subscribe 的 except 吞掉，表现为「一条记录都没转存」。
        return [], []

    def _filter_files_by_explicit_selection(self, files, target_file_ids=None,
                                            target_file_names=None, log_prefix=""):
        # 真实实现见 plugins.v3/cloudsubscribex/subscribe/engine/resources.py:695：
        # 未勾选任何文件时原样返回全部候选。
        if not target_file_ids and not target_file_names:
            return files
        return files

    def _validated_resource_files(self, url, resource_title="", target_season=None, log_prefix="",
                                  target_file_ids=None, target_file_names=None,
                                  recognition_work_id=None, recognition_season=None):
        # 签名对齐真实实现 plugins.v3/cloudsubscribex/subscribe/engine/resources.py:795
        # （target_file_ids/names 用于按勾选收敛文件；recognition_* 供 M2 影子识别）。
        return _share_files()

    def _summarize_share_episodes(self, files, season, mediainfo=None):
        return len(files), {int(item["id"]) for item in files}

    def _match_episode_files(self, files, mediainfo=None, subscribe=None, season=None,
                             episodes=None, require_media_match=False):
        by_episode = {int(item["id"]): item for item in files}
        return {
            int(episode): (by_episode[int(episode)], 10)
            for episode in (episodes or [])
            if int(episode) in by_episode
        }

    def _transfer_episode_items(self, items, *args, **kwargs):
        self.transfer_items.append(list(items))
        return []

    def _platform_target(self, root, subscribe, mediainfo, source_name,
                         season=None, episode=None):
        season_number = int(season or 1)
        directory = f"/电视剧/国剧/{subscribe.name} ({subscribe.year})/Season {season_number:02d}"
        return directory, source_name


def _subscribe(total_episode=0):
    return types.SimpleNamespace(
        id=-1,
        name="兰香如故",
        year="2026",
        type="电视剧",
        season=1,
        start_episode=1,
        total_episode=total_episode,
        lack_episode=0,
        note=[],
        custom_words=None,
        tmdbid=282326,
    )


def _manual_resource():
    return {
        "url": "https://115cdn.com/s/resource",
        "title": "兰香如故 2160p",
        "source": "hdhive",
        "resource_type": "115",
    }


class ManualShareDedupeTest(unittest.TestCase):
    def _run(self, owner, transient_target, total_episode=0):
        processor = TelevisionSyncProcessor(owner)
        return processor.process_tv_subscribe(
            subscribe=_subscribe(total_episode=total_episode),
            history=[],
            transfer_details=[],
            transferred_count=0,

            manual_resources=[_manual_resource()],
            manual_upgrade=False,
            transient_target=transient_target,
        )

    def test_transient_manual_routes_to_upgrade_when_enabled(self):
        """无订阅手动提交且启用网盘洗版时，必须先建立真实网盘基线再决定替换/跳过。"""
        owner = FakeOwner(enable_cloud_upgrade=True, cloud_episodes=range(1, 43))
        self._run(owner, transient_target=True)
        self.assertEqual(owner.upgrade_calls, 1)
        self.assertEqual(owner.transfer_items, [])

    def test_transient_manual_skips_existing_when_upgrade_disabled(self):
        """洗版关闭时，手动提交分享中已存在的集数不得重复转存。"""
        owner = FakeOwner(enable_cloud_upgrade=False, cloud_episodes=range(1, 43))
        self._run(owner, transient_target=True)
        self.assertEqual(owner.upgrade_calls, 0)
        self.assertEqual(owner.transfer_items, [])

    def test_transient_manual_transfers_missing_episodes(self):
        """目标网盘为空的分享仍按原逻辑整包含集转存。"""
        owner = FakeOwner(enable_cloud_upgrade=False, cloud_episodes=set())
        self._run(owner, transient_target=True)
        self.assertEqual(len(owner.transfer_items), 1)
        self.assertEqual(len(owner.transfer_items[0]), 42)

    def test_subscription_manual_not_force_upgraded(self):
        """订阅绑定的手动提交沿用订阅洗版策略，不被强制切换为洗版基线。"""
        owner = FakeOwner(enable_cloud_upgrade=True, cloud_episodes=set())
        self._run(owner, transient_target=False, total_episode=42)
        self.assertEqual(owner.upgrade_calls, 0)
        self.assertEqual(len(owner.transfer_items), 1)
        self.assertEqual(len(owner.transfer_items[0]), 42)


class ManualUpgradeScopeTest(unittest.TestCase):
    """验证手动分享在洗版基线流程中按实际集数匹配（含基线外的新集）。"""

    def test_manual_pending_episodes_include_share_episodes(self):
        captured = {}

        class UpgradeOwner(FakeOwner):
            def __init__(self):
                super().__init__(enable_cloud_upgrade=True, cloud_episodes=set())
                self._upgrade_mode = "largest"

            def _read_ep_priority(self, subscribe):
                return {}

            def _build_episode_baseline(self, subscribe, mediainfo, season, include_saved=True):
                # 1.15.0（Phase 3a 第 4 项）：真实网盘扫描已收进 _build 内部，
                # upgrade 不再另调 _timed_sync_call/_scan_cloud_resource_episode_files；
                # 这里直接返回旧版合并后的基线（E05 已有 5GB 旧文件，评分 20）。
                return {
                    5: {
                        "file_name": "兰香如故.S01E05.mkv",
                        "file_size": 5_000_000_000,
                        "source": "真实网盘文件",
                        "score": 20,
                        "rule_score": 20,
                        "cloud_dir": "/电视剧/国剧/兰香如故 (2026)/Season 01",
                        "target_file_name": "兰香如故.S01E05.mkv",
                        "cloud_file_id": "old-5",
                    },
                }

            def _get_mp_rule_score(self, *args, **kwargs):
                return 20

            def _validated_resource_files(self, url, resource_title="",
                    target_season=None, log_prefix="",
                    target_file_ids=None, target_file_names=None,
                    recognition_work_id=None, recognition_season=None):
                return [
                    {"id": "5", "name": "兰香如故.S01E05.mkv", "size": 5_100_000_000},
                    {"id": "6", "name": "兰香如故.S01E06.mkv", "size": 5_100_000_000},
                ]

            def _summarize_share_episodes(self, files, season, mediainfo=None):
                return len(files), {5, 6}

            def _match_episode_files(self, files, mediainfo=None, subscribe=None,
                                     season=None, episodes=None, require_media_match=False):
                captured["episodes"] = tuple(episodes or ())
                return {}

        owner = UpgradeOwner()
        UpgradeService(owner)._process_tv_subscribe_upgrade(
            subscribe=_subscribe(total_episode=0),
            history=[],
            transfer_details=[],
            transferred_count=0,

            manual_upgrade=False,
            manual_resources=[_manual_resource()],
        )
        self.assertEqual(captured.get("episodes"), (5, 6))


if __name__ == "__main__":
    unittest.main()
