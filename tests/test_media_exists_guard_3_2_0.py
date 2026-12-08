"""3.2.0 media_exists 守卫：转存入口拦截已在媒体库的集（宝珠 E21 重复下载）。

守卫挂在 ``_filter_entry_dedup_items``（入口判重门）里，与现有判重同口径：
跳过结果 success=True、skip_history=True，调用方按已处理计入（不记失败、
不重试、不进落盘自检、不发转存通知）。只拦「在媒体服务器库里、但不在
当前季目录」的集——经 MP 核心整理链进另一目录的文件（E21 进「电视剧」）
正是这个盲点；已在当前季目录的集不受守卫影响（洗版 replace 照旧）。
开关 media_exists_guard_enabled 默认开；查询异常、返回结构不符预期、
无 chain 时一律 fail-open 全部放行。
"""
import os
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock

from plugin_env import (
    ensure_package,
    install_app_mocks,
    install_core_delegation,
    load_module,
    register_package,
)
import plugin_env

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
    "cloudsubscribex.drive", "cloudsubscribex.drive.scanner",
    "cloudsubscribex.library", "cloudsubscribex.library.plan",
    "cloudsubscribex.library.recognize",
    "cloudsubscribex.core.services", "cloudsubscribex.library.media_resolve",
    "cloudsubscribex.core.services.media_resolve",
)
install_core_delegation()

# install_app_mocks 会把 cloudsubscribex 包路径绑回 plugins.v3；
# 按 test_download_rename_mp_template_3_2_0 的做法置空绑定，再把 v3
# 包路径显式注册上去，否则 engine 的相对导入找不到 v3 模块。
_ORIG_BIND_REAL_PATH = plugin_env._bind_real_path
plugin_env._bind_real_path = lambda module, parts: None
try:
    for _name, _path in [
        ("cloudsubscribex", "plugins.v3/cloudsubscribex"),
        ("cloudsubscribex.subscribe", "plugins.v3/cloudsubscribex/subscribe"),
        ("cloudsubscribex.subscribe.engine",
         "plugins.v3/cloudsubscribex/subscribe/engine"),
        ("cloudsubscribex.library", "plugins.v3/cloudsubscribex/library"),
        ("cloudsubscribex.utils", "plugins.v3/cloudsubscribex/utils"),
        ("cloudsubscribex.core", "plugins.v3/cloudsubscribex/core"),
        ("cloudsubscribex.core.services",
         "plugins.v3/cloudsubscribex/core/services"),
        ("cloudsubscribex.drive", "plugins.v3/cloudsubscribex/drive"),
    ]:
        register_package(_name, paths=[_path])
finally:
    plugin_env._bind_real_path = _ORIG_BIND_REAL_PATH

ensure_package("cloudsubscribex.core").OwnerDelegator = plugin_env.OwnerDelegator
ensure_package("cloudsubscribex.core").CloudFile = MagicMock()
ensure_package(
    "cloudsubscribex.subscribe.engine.baseline"
).normalize_platform_cache_key = lambda key: key

# 不要无条件 load_module transfer_ops——重复加载会 fork 出第二个模块对象。
transfer_ops = sys.modules.get("cloudsubscribex.transfer_engine.transfer_ops")
if transfer_ops is None:
    transfer_ops = load_module(
        "cloudsubscribex.transfer_engine.transfer_ops",
        "plugins.v3/cloudsubscribex/transfer_engine/transfer_ops.py",
    )
TransferOpsMixin = transfer_ops.TransferOpsMixin

# 顶层加载完成即撤掉 baseline 桩：把它留在 sys.modules 里会让
# test_subscribe_phase_d 的导入断言把 MagicMock 当成真模块（3.2.0 教训）。
sys.modules.pop("cloudsubscribex.subscribe.engine.baseline", None)

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _item(file_id, episode, name, score=50, size=1000):
    return {
        "file": {"id": file_id, "name": name, "size": size},
        "episode": episode,
        "score": score,
        "target_name": name,
        "target_dir": "/Alist/影视/moviepilot/媒体库/剧集",
    }


def _mediainfo():
    return SimpleNamespace(title="宝珠", tmdb_id=318349)


def _subscribe():
    return SimpleNamespace(name="宝珠", id=1)


class _FakeChain:
    """MP 核心 chain 的替身：media_exists 按预设返回或抛错，并计数。"""

    def __init__(self, exist_info=None, error=None):
        self._exist_info = exist_info
        self._error = error
        self.calls = []

    def media_exists(self, mediainfo=None, **kwargs):
        self.calls.append(mediainfo)
        if self._error is not None:
            raise self._error
        return self._exist_info


def _attach_fake_owner(service, mapping):
    owner = service.__dict__.get("_owner")
    if owner is None or not hasattr(owner, "__dict__"):
        owner = SimpleNamespace()
    for field_name, method_names in mapping.items():
        namespace = SimpleNamespace()
        for method_name in method_names:
            setattr(namespace, method_name, getattr(service, method_name))
        setattr(owner, field_name, namespace)
    object.__setattr__(service, "_owner", owner)
    return owner


class _Service(TransferOpsMixin):
    """只测入口预检与结果拼回，不跑真实转存（沿用 test_entry_dedup_gate 的替身）。"""

    def __init__(self, versions=None, decisions=None, dedup_active=True,
                 chain=None, guard_enabled=True):
        self._transfer_task_batch_size = 50
        self._batch_interval = 0
        self._versions = versions or {}
        self._decisions = decisions or {}
        self._dedup_active = dedup_active
        self._collect_calls = []
        self._batch_calls = []
        self._verify_calls = []
        self._collect_error = None
        # 守卫读 self._chain 与 self._media_exists_guard_enabled（经委托到
        # owner；这里在挂 owner 之前写，落在实例自己身上，与 _dedup_active 同理）。
        self._chain = chain
        self._media_exists_guard_enabled = guard_enabled
        _attach_fake_owner(self, {
            "episode_dedup": [
                "_episode_dedup_active",
                "_collect_episode_versions",
                "_episode_dedup_decision",
            ],
            "metadata": ["_set_task_phase"],
            "landed_verify": ["verify_landed_items"],
        })

    def _episode_dedup_active(self):
        return self._dedup_active

    def _collect_episode_versions(self, subscribe, mediainfo, season, *, force_refresh=False):
        self._collect_calls.append((subscribe, mediainfo, season, force_refresh))
        if self._collect_error is not None:
            raise self._collect_error
        return dict(self._versions)

    def _episode_dedup_decision(
            self, subscribe, mediainfo, season, episode, new_score,
            new_size, existing_versions=None, new_file_name="",
    ):
        return self._decisions.get(
            int(episode), ("proceed", [], "该集无现有版本")
        )

    def _stop_requested(self):
        return False

    def _set_task_phase(self, *args, **kwargs):
        return None

    def _wait_transfer_batch_interval(self):
        return True

    def _transfer_episode_batch(
            self, matched_items, share_url, mediainfo, subscribe,
            season, sub_key, track_subscription=True,
            transient_target=False, media_type="tv",
    ):
        self._batch_calls.append(list(matched_items))
        return [
            {
                "item": item,
                "file_id": str(item["file"]["id"]),
                "success": True,
                "pending_key": "",
                "failure_reason": "",
            }
            for item in matched_items
        ]

    def verify_landed_items(self, subscribe, mediainfo, season, checks):
        self._verify_calls.append(checks)
        return {}


class MediaExistsGuardTests(unittest.TestCase):
    def test_e21_skipped_when_in_library_but_not_in_season_dir(self):
        """宝珠 E21 案：季目录里没有、Emby 库里有 → 跳过，不下载不转存。"""
        chain = _FakeChain(
            exist_info=SimpleNamespace(seasons={1: [21]}, server="Emby")
        )
        service = _Service(versions={}, chain=chain)
        items = [
            _item("f21", 21, "宝珠 - S01E21.mkv"),
            _item("f22", 22, "宝珠 - S01E22.mkv"),
        ]
        results = service._transfer_episode_items(
            items, "https://115.com/s/test", _mediainfo(), _subscribe(), 1, "k",
        )
        self.assertEqual(len(results), 2)
        skipped, transferred = results
        self.assertEqual(skipped["file_id"], "f21")
        self.assertTrue(skipped["success"])
        self.assertTrue(skipped["skip_history"])
        self.assertEqual(skipped["media_exists_reason"], "媒体库已存在该集")
        self.assertIsNone(skipped["landed"])
        self.assertEqual(transferred["file_id"], "f22")
        self.assertTrue(transferred["success"])
        self.assertNotIn("skip_history", transferred)
        # 只 E22 进了批次，E21 没下载没转存。
        self.assertEqual(len(service._batch_calls), 1)
        self.assertEqual(
            [i["file"]["id"] for i in service._batch_calls[0]], ["f22"]
        )
        # 一轮只查一次媒体库，不按项重复查。
        self.assertEqual(len(chain.calls), 1)

    def test_partial_library_only_missing_processed(self):
        """部分在库 → 只处理不在库的集。"""
        chain = _FakeChain(exist_info=SimpleNamespace(seasons={1: [21, 23]}))
        service = _Service(versions={}, chain=chain)
        items = [
            _item("f21", 21, "宝珠 - S01E21.mkv"),
            _item("f22", 22, "宝珠 - S01E22.mkv"),
            _item("f23", 23, "宝珠 - S01E23.mkv"),
        ]
        results = service._transfer_episode_items(
            items, "https://115.com/s/test", _mediainfo(), _subscribe(), 1, "k",
        )
        self.assertEqual(
            [r["file_id"] for r in results], ["f21", "f22", "f23"]
        )
        self.assertTrue(results[0]["skip_history"])
        self.assertNotIn("skip_history", results[1])
        self.assertTrue(results[2]["skip_history"])
        self.assertEqual(
            [i["file"]["id"] for i in service._batch_calls[0]], ["f22"]
        )

    def test_guard_does_not_block_wash_replace(self):
        """已在当前季目录的集不受守卫影响：洗版 replace 照旧放行。"""
        chain = _FakeChain(exist_info=SimpleNamespace(seasons={1: [21]}))
        service = _Service(
            versions={21: [{"file_id": "old-1", "file_name": "旧版.mp4"}]},
            decisions={21: ("replace", [{"file_id": "old-1"}], "新版更优")},
            chain=chain,
        )
        results = service._transfer_episode_items(
            [_item("f21", 21, "宝珠 - S01E21.mkv")],
            "https://115.com/s/test", _mediainfo(), _subscribe(), 1, "k",
        )
        self.assertEqual(len(results), 1)
        self.assertNotIn("skip_history", results[0])
        self.assertEqual(len(service._batch_calls), 1)

    def test_guard_off_restores_old_behavior(self):
        """开关关时恢复老行为：在库的集也照常转存。"""
        chain = _FakeChain(exist_info=SimpleNamespace(seasons={1: [21]}))
        service = _Service(versions={}, chain=chain, guard_enabled=False)
        results = service._transfer_episode_items(
            [_item("f21", 21, "宝珠 - S01E21.mkv")],
            "https://115.com/s/test", _mediainfo(), _subscribe(), 1, "k",
        )
        self.assertEqual(len(results), 1)
        self.assertNotIn("skip_history", results[0])
        self.assertEqual(len(service._batch_calls), 1)
        self.assertEqual(chain.calls, [])

    def test_query_exception_fails_open_with_warning(self):
        """media_exists 查询异常 → 全部放行，并记 warning。"""
        chain = _FakeChain(error=RuntimeError("Emby 连接超时"))
        service = _Service(versions={}, chain=chain)
        # 注意：不要用 sys.modules["app.log"].logger 断言——transfer_ops
        # 在别的测试文件里先加载时，绑的是当时那个 app.log 替身；
        # 用模块实际持有的 logger 对象才断言得到。也不 reset_mock
        # （共享替身，破坏性重置会抹掉别的测试的记录），只看新增调用。
        guard_logger = transfer_ops.logger
        before = len(guard_logger.warning.call_args_list)
        results = service._transfer_episode_items(
            [_item("f21", 21, "宝珠 - S01E21.mkv")],
            "https://115.com/s/test", _mediainfo(), _subscribe(), 1, "k",
        )
        self.assertEqual(len(results), 1)
        self.assertNotIn("skip_history", results[0])
        self.assertEqual(len(service._batch_calls), 1)
        self.assertTrue(any(
            "媒体库守卫" in str(call)
            for call in guard_logger.warning.call_args_list[before:]
        ))

    def test_bad_shape_fails_open(self):
        """返回结构不符合预期（seasons 不是 dict / 集号不是列表）→ 全部放行。"""
        for exist_info in (
            SimpleNamespace(seasons=[1, 21]),
            SimpleNamespace(seasons={1: "21"}),
            SimpleNamespace(seasons=None),
            None,
        ):
            chain = _FakeChain(exist_info=exist_info)
            service = _Service(versions={}, chain=chain)
            results = service._transfer_episode_items(
                [_item("f21", 21, "宝珠 - S01E21.mkv")],
                "https://115.com/s/test", _mediainfo(), _subscribe(), 1, "k",
            )
            self.assertNotIn("skip_history", results[0], exist_info)
            self.assertEqual(len(service._batch_calls), 1)

    def test_no_chain_fails_open(self):
        """无 chain（如测试替身/未初始化）→ 守卫不生效，全部放行。"""
        service = _Service(versions={}, chain=None)
        results = service._transfer_episode_items(
            [_item("f21", 21, "宝珠 - S01E21.mkv")],
            "https://115.com/s/test", _mediainfo(), _subscribe(), 1, "k",
        )
        self.assertNotIn("skip_history", results[0])
        self.assertEqual(len(service._batch_calls), 1)

    def test_dedup_skip_still_wins(self):
        """版本判重已 skip 的项仍走判重原因，守卫不覆盖。"""
        chain = _FakeChain(exist_info=SimpleNamespace(seasons={1: [24]}))
        service = _Service(
            versions={24: [{"file_id": "old-1", "file_name": "旧版.mp4"}]},
            decisions={24: ("skip", [{"file_id": "old-1"}], "同集已有更优版本")},
            chain=chain,
        )
        results = service._transfer_episode_items(
            [_item("f24", 24, "宝珠 - S01E24.mkv")],
            "https://115.com/s/test", _mediainfo(), _subscribe(), 1, "k",
        )
        self.assertTrue(results[0]["skip_history"])
        self.assertEqual(results[0]["dedup_reason"], "同集已有更优版本")
        self.assertNotIn("media_exists_reason", results[0])

    def test_other_season_not_matched(self):
        """只认当前季：S2 的集在库不影响 S1 的同集号。"""
        chain = _FakeChain(exist_info=SimpleNamespace(seasons={2: [21]}))
        service = _Service(versions={}, chain=chain)
        results = service._transfer_episode_items(
            [_item("f21", 21, "宝珠 - S01E21.mkv")],
            "https://115.com/s/test", _mediainfo(), _subscribe(), 1, "k",
        )
        self.assertNotIn("skip_history", results[0])
        self.assertEqual(len(service._batch_calls), 1)


class MediaExistsGuardConfigTests(unittest.TestCase):
    """开关进默认配置/白名单/设置页（AST 静态检查，不拉起插件）。"""

    def test_switch_in_defaults_and_frontend(self):
        import ast

        plugin_dir = os.path.join(REPO_ROOT, "plugins.v3", "cloudsubscribex")

        def _read(path):
            with open(path, encoding="utf-8") as handle:
                return handle.read()

        config_text = _read(os.path.join(plugin_dir, "core", "config.py"))
        tree = ast.parse(config_text)
        defaults = {}
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name == "get_default_config":
                for stmt in node.body:
                    target = getattr(stmt, "target", None)
                    if isinstance(target, ast.Name) and target.id == "config":
                        if isinstance(stmt.value, ast.Dict):
                            for key_node, val_node in zip(
                                stmt.value.keys, stmt.value.values
                            ):
                                if isinstance(key_node, ast.Constant):
                                    defaults[key_node.value] = val_node
        self.assertIn("media_exists_guard_enabled", defaults)
        self.assertIsInstance(defaults["media_exists_guard_enabled"], ast.Constant)
        self.assertIs(defaults["media_exists_guard_enabled"].value, True)
        init_text = _read(os.path.join(plugin_dir, "__init__.py")) + _read(os.path.join(plugin_dir, "bootstrap", "config_apply.py"))
        # P4：配置经 PluginSettings 解析一次，改读 Settings；行为不变（默认 True、显式配置优先），只换实现形态。
        self.assertIn(
            "settings.media_exists_guard_enabled", init_text
        )
        service_text = _read(
            os.path.join(plugin_dir, "subscribe", "engine", "service.py")
        ) + _read(
            os.path.join(plugin_dir, "bootstrap", "config_apply.py")
        ) + _read(
            os.path.join(plugin_dir, "subscribe", "engine", "init_mixin.py")
        )
        self.assertIn(
            'get_val("media_exists_guard_enabled", True)', service_text
        )
        transfer_js = _read(
            os.path.join(
                REPO_ROOT,
                "frontend/cloudsubscribex/src/config/fields/transfer.js",
            )
        )
        self.assertIn('key: "media_exists_guard_enabled"', transfer_js)


if __name__ == "__main__":
    unittest.main()
