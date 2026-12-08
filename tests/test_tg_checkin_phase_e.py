"""阶段 E（tg-monitor + checkin）单测：新 ``tg/`` 与 ``checkin/`` 包。

用仓库 tests/ 的 mock 环境 + unittest 跑（pytest 跑不起来）。
不发任何真实网络请求：TG 用内存 FakeOwner/假订阅列表，签到用假
驱动客户端与假 definition 契约；Telethon 未安装时监控照常加载。

覆盖：
- TG：ChannelStore CRUD/落盘、规则归一化、开关关了不轮询、抓取匹配
  订阅（命中入队缺集优先、未命中忽略）、转存入队后走注入的转存处理
  器（阶段 B transfer 链路，监控本身不写转存逻辑）、单例接管；
  3.1.5 起 /tg/* 页面接口已删（TgMonitorApi 随前端频道监控页删除），
  监控服务本身（tg/monitor）与自动转存链路保留；
- 签到：8 渠道契约聚合（key/order/开关名，115 的 key 是 p115 不是
  115）、默认开的渠道集合（p115/quark/hdhive）、启用+凭据就绪才进
  定时、run_checkin 走驱动客户端并落历史、定时入口无就绪渠道时
  不执行、start_manual_checkin 是普通实例方法；
- 新模块 0 个 @classmethod；旧文件已删、旧 import 路径零残留。
"""

from __future__ import annotations

import copy
import importlib.util
import inspect
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__))))

from plugin_env import (  # noqa: E402
    REPO_ROOT,
    OwnerDelegator,
    install_app_mocks,
    load_module,
    register_module,
    register_mock,
    register_package,
)

TG_BASE = "plugins.v3/cloudsubscribex/tg"
CHECKIN_BASE = "plugins.v3/cloudsubscribex/checkin"
CORE_BASE = "plugins.v3/cloudsubscribex/core"

install_app_mocks()
register_mock("app.core.config", settings=MagicMock(TZ="Asia/Shanghai"))

# ----------------------------------------------------------------------
# 包骨架：cloudsubscribex.core 只给桩属性（不执行重依赖的 core/__init__）
# ----------------------------------------------------------------------


def _render_template(template, fallback, **kwargs):
    return fallback or template or ""


def _resolve_template(templates, key):
    return (templates or {}).get(key) or ""


register_package("cloudsubscribex", paths=["plugins.v3/cloudsubscribex"])
_core = register_module(
    "cloudsubscribex.core",
    package=True,
    OwnerDelegator=OwnerDelegator,
    render_template=_render_template,
    resolve_template=_resolve_template,
)
_core.__path__ = [os.path.join(REPO_ROOT, CORE_BASE)]
register_package("cloudsubscribex.search", paths=["plugins.v3/cloudsubscribex/search"])
register_package("cloudsubscribex.tg", paths=[TG_BASE])
register_package("cloudsubscribex.checkin", paths=[CHECKIN_BASE])

load_module(
    "cloudsubscribex.search_core.types",
    "plugins.v3/cloudsubscribex/search_core/types.py",
)
definitions_mod = load_module(
    "cloudsubscribex.core.definitions",
    "plugins.v3/cloudsubscribex/core/definitions.py",
)
build_checkin_definition = definitions_mod.build_checkin_definition
CheckinDefinition = definitions_mod.CheckinDefinition


def _load_package_init(pkg_name, base):
    path = os.path.join(REPO_ROOT, base, "__init__.py")
    spec = importlib.util.spec_from_file_location(
        pkg_name, path, submodule_search_locations=[os.path.dirname(path)],
    )
    pkg = importlib.util.module_from_spec(spec)
    pkg.__package__ = pkg_name
    sys.modules[pkg_name] = pkg
    spec.loader.exec_module(pkg)
    return pkg


# ----------------------------------------------------------------------
# 签到契约桩：8 个渠道的 definition 类（只复用真实契约工厂）
# ----------------------------------------------------------------------


def _fake_definition_cls(cls_id, name, order, get_checkin):
    namespace = {
        "id": cls_id,
        "name": name,
        "order": order,
        "get_checkin_definition": classmethod(lambda cls: get_checkin(cls)),
    }
    return type(f"_Fake{cls_id.title()}Definition", (), namespace)


def _drive_checkin(cls, *, key=None, order=None, drive_key=None,
                   credential_attrs=(), credential_keys=(), **extra):
    return build_checkin_definition(
        cls,
        group_title=f"{getattr(cls, 'name', cls.id)}签到",
        key=key or "",
        order=order,
        drive_key=drive_key or "",
        credential_attrs=credential_attrs,
        credential_keys=credential_keys,
        **extra,
    )


def _search_checkin(cls, *, modes=("normal",), credential_attrs=(),
                    credential_keys=(), **extra):
    return build_checkin_definition(
        cls,
        group_title=f"{getattr(cls, 'name', cls.id)}签到",
        modes=modes,
        credential_attrs=credential_attrs,
        credential_keys=credential_keys,
        **extra,
    )


_FAKE_DRIVER_DEFS = [
    _fake_definition_cls(
        "115", "115网盘", 10,
        lambda cls: _drive_checkin(
            cls, key="p115", order=50, drive_key="115",
            credential_attrs=("_cookies",), credential_keys=("cookies",),
            points_label="枫叶",
        ),
    ),
    _fake_definition_cls(
        "quark", "夸克网盘", 60,
        lambda cls: _drive_checkin(
            cls, drive_key="quark",
            credential_attrs=("_quark_checkin_url",),
            credential_keys=("quark_checkin_url",),
        ),
    ),
]
_FAKE_SEARCH_DEFS = [
    _fake_definition_cls(
        "hdhive", "HDHive", 10,
        lambda cls: _search_checkin(
            cls, modes=("normal", "gambler"),
            credential_attrs=("_hdhive_username", "_hdhive_password"),
            credential_keys=("hdhive_username", "hdhive_password"),
        ),
    ),
    _fake_definition_cls(
        "hdhaven", "HDHaven", 20,
        lambda cls: _search_checkin(
            cls, modes=("normal", "gambler"),
            credential_attrs=("_hdhaven_username", "_hdhaven_password"),
            credential_keys=("hdhaven_username", "hdhaven_password"),
        ),
    ),
    _fake_definition_cls(
        "dian115", "Dian115", 30,
        lambda cls: _search_checkin(
            cls, modes=("normal", "lucky"),
            credential_attrs=("_dian115_email", "_dian115_password"),
            credential_keys=("dian115_email", "dian115_password"),
        ),
    ),
    _fake_definition_cls(
        "juying", "聚影", 40,
        lambda cls: _search_checkin(
            cls,
            credential_attrs=("_juying_username", "_juying_password"),
            credential_keys=("juying_username", "juying_password"),
        ),
    ),
    _fake_definition_cls(
        "woniu", "蜗牛", 45,
        lambda cls: _search_checkin(
            cls,
            credential_attrs=("_woniu_username", "_woniu_password"),
            credential_keys=("woniu_username", "woniu_password"),
        ),
    ),
    _fake_definition_cls(
        "pinglian", "盘链", 50,
        lambda cls: _search_checkin(
            cls,
            credential_attrs=("_pinglian_username", "_pinglian_password"),
            credential_keys=("pinglian_username", "pinglian_password"),
        ),
    ),
]

register_module(
    # P5-4：checkin/registry.py 已从 domain.driver_registry 取驱动定义，
    # 假定义改挂新模块（drive.scanner 只剩兼容转接，不再被调用方 import）。
    "cloudsubscribex.domain.driver_registry",
    get_driver_definitions=lambda: list(_FAKE_DRIVER_DEFS),
)
register_module(
    "cloudsubscribex.search_core.scanner",
    get_search_source_definitions=lambda: list(_FAKE_SEARCH_DEFS),
)

# ----------------------------------------------------------------------
# 加载新模块（v3 真实文件）
# ----------------------------------------------------------------------
tg_monitor_mod = load_module("cloudsubscribex.tg.monitor", f"{TG_BASE}/monitor.py")
tg_channels_mod = load_module(
    "cloudsubscribex.tg.channels", f"{TG_BASE}/channels.py"
)
registry_mod = load_module(
    "cloudsubscribex.checkin.registry", f"{CHECKIN_BASE}/registry.py"
)
service_mod = load_module(
    "cloudsubscribex.checkin.service", f"{CHECKIN_BASE}/service.py"
)
tg_pkg = _load_package_init("cloudsubscribex.tg", TG_BASE)
checkin_pkg = _load_package_init("cloudsubscribex.checkin", CHECKIN_BASE)

TgChannelMonitor = tg_monitor_mod.TgChannelMonitor
get_channel_monitor = tg_monitor_mod.get_channel_monitor
normalize_channel_rules = tg_monitor_mod.normalize_channel_rules
migrate_legacy_channel_rules = tg_monitor_mod.migrate_legacy_channel_rules
ChannelStore = tg_channels_mod.ChannelStore
CheckinService = service_mod.CheckinService
get_checkin_definitions = registry_mod.get_checkin_definitions
get_checkin_schemas = registry_mod.get_checkin_schemas

#: 产品文档 §4.10：默认开的签到渠道（key 名，以 p115 为准不是 115）。
DEFAULT_ENABLED_CHECKIN_KEYS = {"p115", "quark", "hdhive"}
ALL_CHECKIN_KEYS = {
    "p115", "quark", "hdhive", "hdhaven",
    "dian115", "juying", "woniu", "pinglian",
}


# ----------------------------------------------------------------------
# TG 替身
# ----------------------------------------------------------------------
class _DictRuntimeStore:
    def __init__(self):
        self._rows = {}

    def load(self, key, default=None):
        return copy.deepcopy(self._rows.get(key, default))

    def save(self, key, value):
        self._rows[key] = copy.deepcopy(value)

    def delete(self, key):
        self._rows.pop(key, None)


class _FakeDataStore:
    def __init__(self):
        self._stores = {}

    def runtime_store(self, namespace):
        return self._stores.setdefault(namespace, _DictRuntimeStore())


class FakeOwner:
    """TG 监控的假插件宿主：内存数据存储 + 配置写回记录。"""

    def __init__(self, root):
        self.root = Path(root)
        self.persisted = {}
        self._data_store = _FakeDataStore()

    def get_data_path(self):
        return self.root

    def _persist_config_values(self, **updates):
        self.persisted.update(updates)

    def _get_data_store(self):
        return self._data_store


# ----------------------------------------------------------------------
# 签到替身
# ----------------------------------------------------------------------
class _FakeDriveClient:
    """渠道客户端替身：只实现 checkin(mode)，记调用、不发请求。"""

    def __init__(self, result=None):
        self.calls = []
        self.result = dict(result or {
            "success": True,
            "status": "签到成功",
            "points_change": 5,
            "points_after": 105,
            "signin_days": 3,
        })

    def checkin(self, mode):
        self.calls.append(mode)
        return dict(self.result)


class _FakeDriveManager:
    def __init__(self, clients):
        self._clients = dict(clients)

    def get_client(self, key):
        return self._clients.get(key)


def _make_checkin_owner(**attrs):
    """签到服务的假宿主：开关/凭据/历史全部放 SimpleNamespace 上。"""
    data = {}
    owner = SimpleNamespace()
    owner._notify = False
    owner._notification_type = "Plugin"
    owner._notify_templates = {}
    owner.post_message = MagicMock()
    owner.get_data = lambda key, default=None: copy.deepcopy(
        data.get(key, default)
    )
    owner.save_data = lambda key, value: data.__setitem__(
        key, copy.deepcopy(value)
    )
    owner._data = data

    def _snapshot():
        # 定时入口经 _get_data_store().load_checkin_snapshot() 读今日记录；
        # 与 get_data/save_data 共用同一份内存历史，否则“今日已签”判不出来。
        histories = {}
        for key, value in data.items():
            if key.endswith("_checkin_history"):
                histories[key[: -len("_checkin_history")]] = value
        return {"histories": histories}

    owner._get_data_store = lambda: SimpleNamespace(
        load_checkin_snapshot=_snapshot
    )
    for key, value in attrs.items():
        setattr(owner, key, value)
    return owner


def _default_on_owner(**extra):
    """按产品文档 §4.10 默认开的三个渠道配好开关与凭据的宿主。"""
    attrs = {
        "_p115_checkin_enabled": True,
        "_quark_checkin_enabled": True,
        "_hdhive_checkin_enabled": True,
        "_hdhaven_checkin_enabled": False,
        "_dian115_checkin_enabled": False,
        "_juying_checkin_enabled": False,
        "_woniu_checkin_enabled": False,
        "_pinglian_checkin_enabled": False,
        "_cookies": "cookie-115",
        "_quark_checkin_url": "https://quark.cn/s/checkin",
        "_hdhive_username": "user",
        "_hdhive_password": "pass",
        "_checkin_auto_retry": True,
        "_checkin_retry_count": 2,
    }
    attrs.update(extra)
    return _make_checkin_owner(**attrs)


class TestTgChannelStore(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tempdir.cleanup)
        self.directory = Path(self.tempdir.name)

    def test_crud_and_reload(self):
        store = ChannelStore(self.directory, definitions={})
        row = store.create({
            "name": "@yunpanx", "type": "tg_channel", "enabled": True,
            "priority": 50,
            "config": {
                "channel": "@yunpanx", "keywords": ["4k"],
                "exclude_keywords": [], "scan_limit": 20,
            },
        })
        self.assertTrue(row["id"])
        self.assertEqual(row["type"], "tg_channel")
        # 落盘后重新加载，数据一致（channels.json 是运行态唯一来源）。
        reloaded = ChannelStore(self.directory, definitions={})
        rows = reloaded.list()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["config"]["channel"], "@yunpanx")
        store.update(row["id"], {"enabled": False})
        self.assertFalse(ChannelStore(self.directory, definitions={}).list()[0]["enabled"])
        self.assertTrue(store.delete(row["id"]))
        self.assertEqual(ChannelStore(self.directory, definitions={}).list(), [])

    def test_corrupt_file_rebuilds_empty(self):
        (self.directory / "channels.json").write_text(
            "{not json", encoding="utf-8"
        )
        store = ChannelStore(self.directory, definitions={})
        self.assertTrue(store.needs_migration)
        self.assertEqual(store.list(), [])


class TestTgRules(unittest.TestCase):
    def test_normalize_forces_subscriptions_mode(self):
        rules = normalize_channel_rules([
            {"channel": "@a", "monitor_mode": "messages"},
            {"channel": "@b", "monitor_mode": "subscriptions"},
            {"channel": "@c", "auto_transfer": False},
        ])
        self.assertEqual(
            [rule["monitor_mode"] for rule in rules], ["subscriptions"] * 3
        )
        self.assertTrue(all(rule["auto_transfer"] for rule in rules))

    def test_migrate_legacy_rules(self):
        # 已有规则时不覆盖用户当前配置，返回空列表。
        self.assertEqual(
            migrate_legacy_channel_rules(
                [{"channel": "@x"}], channels=["@a"]
            ),
            [],
        )
        # 没有现成规则时，把旧全局频道一次性展开成逐频道规则。
        migrated = migrate_legacy_channel_rules([], channels=["@a"])
        self.assertEqual(len(migrated), 1)
        self.assertEqual(migrated[0]["channel"], "@a")
        self.assertTrue(migrated[0]["enabled"])
        self.assertEqual(migrated[0]["scan_limit"], 20)


class TestTgMonitorSwitchAndMatch(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tempdir.cleanup)
        self.owner = FakeOwner(Path(self.tempdir.name))
        self.monitor = TgChannelMonitor(self.owner)
        self.addCleanup(self.monitor.stop)

    def test_disabled_does_not_poll(self):
        self.monitor.configure(
            enabled=False, api_id=1, api_hash="hash", session="session",
            channel_rules=[{"channel": "@a"}],
        )
        status = self.monitor.status()
        self.assertFalse(status["enabled"])
        self.assertFalse(status["running"])
        self.assertIsNone(self.monitor._thread)

    def test_start_stop_smoke(self):
        # 开关开即起扫描线程 + 转存线程；stop 后两者都停（_loop 先等 20 秒，
        # stop 事件会立刻打断等待，不会真等 20 秒）。
        self.monitor.configure(
            enabled=True, api_id=0, api_hash="", session="",
            channel_rules=[{"channel": "@a"}],
        )
        self.assertTrue(self.monitor.status()["running"])
        self.monitor.stop()
        self.assertFalse(self.monitor.status()["running"])
        self.assertIsNone(self.monitor._thread)

    def test_matched_item_is_queued_missing_first(self):
        rules = normalize_channel_rules([{"channel": "@a"}])
        self.monitor.configure(
            enabled=False, api_id=1, api_hash="hash", session="session",
            channel_rules=rules,
            auto_transfer_handler=lambda item, subscribe_id: {},
            subscribe_provider=lambda: [
                {"id": 201, "name": "现在就出发", "season": 4,
                 "type": "电视剧", "lack_episode": 3},
            ],
        )
        item = {
            "id": "item-1",
            "links": ["https://pan.quark.cn/s/a"],
            "title": "现在就出发 第四季(2026) 第4集 [旅行/综艺]",
            "status": "new",
        }
        stats, to_queue = self.monitor._match_and_enqueue([(item, rules[0])])
        self.assertEqual(stats["queued"], 1)
        self.assertEqual(stats["ignored"], 0)
        self.assertEqual(item["status"], "queued")
        self.assertEqual(item["matched_subscribe_id"], 201)
        # 缺集优先：缺 3 集 → 补集优先级（0），不是洗版优先级（1）。
        self.assertEqual(item["queue_priority"], 0)
        self.assertEqual([row["id"] for row in to_queue], ["item-1"])

    def test_unmatched_item_is_ignored(self):
        rules = normalize_channel_rules([{"channel": "@a"}])
        self.monitor.configure(
            enabled=False, api_id=1, api_hash="hash", session="session",
            channel_rules=rules,
            auto_transfer_handler=lambda item, subscribe_id: {},
            subscribe_provider=lambda: [
                {"id": 7, "name": "现在就出发", "season": 4,
                 "type": "电视剧", "lack_episode": 0},
            ],
        )
        item = {
            "id": "nope",
            "links": ["https://pan.quark.cn/s/nope"],
            "title": "完全不相干的剧 S01E01",
            "status": "new",
        }
        stats, to_queue = self.monitor._match_and_enqueue([(item, rules[0])])
        self.assertEqual(stats["ignored"], 1)
        self.assertEqual(stats["queued"], 0)
        self.assertEqual(to_queue, [])
        self.assertEqual(item["status"], "ignored")

    def test_no_subscribe_provider_fails_closed(self):
        rules = normalize_channel_rules([{"channel": "@a"}])
        self.monitor.configure(
            enabled=False, api_id=1, api_hash="hash", session="session",
            channel_rules=rules,
        )
        item = {
            "id": "item-9",
            "links": ["https://pan.quark.cn/s/a"],
            "title": "现在就出发 第四季 第4集",
            "status": "new",
        }
        stats, to_queue = self.monitor._match_and_enqueue([(item, rules[0])])
        self.assertEqual(stats["failed"], 1)
        self.assertEqual(to_queue, [])
        # 订阅列表读不到时不转存、不入队，只标 pending。
        self.assertEqual(item["match_status"], "pending")


class TestTgMonitorTransferDelegation(unittest.TestCase):
    """转存入队：监控只负责匹配+入队，转存走注入的处理器（阶段 B 链路）。"""

    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tempdir.cleanup)
        self.owner = FakeOwner(Path(self.tempdir.name))
        self.monitor = TgChannelMonitor(self.owner)
        self.addCleanup(self.monitor.stop)

    def _seed_queued(self, rows):
        self.monitor._store.save(tg_monitor_mod.ITEMS_KEY, rows)

    def _load(self):
        return self.monitor._load_items()

    def test_batch_handler_receives_group_and_marks_transferred(self):
        calls = []

        def batch_handler(rows, subscribe_id):
            calls.append((list(rows), subscribe_id))
            return {"success": True, "data": {"transferred": len(rows)}}

        self.monitor.configure(
            enabled=False, api_id=1, api_hash="hash", session="session",
            channel_rules=[{"channel": "@a"}],
            auto_transfer_batch_handler=batch_handler,
        )
        self._seed_queued([
            {"id": "a", "title": "某剧 S01E01", "status": "queued",
             "matched_subscribe_id": 201, "links": ["https://pan.quark.cn/s/a"]},
            {"id": "b", "title": "某剧 S01E02", "status": "queued",
             "matched_subscribe_id": 201, "links": ["https://pan.quark.cn/s/b"]},
        ])
        self.monitor._process_transfer_items(["a", "b"], threading.Event())
        # 同一订阅多条合并成一次批量转存（阶段 B 的 transfer 链路入口）。
        self.assertEqual(len(calls), 1)
        rows, subscribe_id = calls[0]
        self.assertEqual(subscribe_id, 201)
        self.assertEqual([row["id"] for row in rows], ["a", "b"])
        statuses = {row["id"]: row["status"] for row in self._load()}
        self.assertEqual(statuses, {"a": "transferred", "b": "transferred"})

    def test_single_handler_path(self):
        calls = []

        def single_handler(row, subscribe_id):
            calls.append((dict(row), subscribe_id))
            return {"success": True, "data": {"transferred": 1}}

        self.monitor.configure(
            enabled=False, api_id=1, api_hash="hash", session="session",
            channel_rules=[{"channel": "@a"}],
            auto_transfer_handler=single_handler,
        )
        self._seed_queued([
            {"id": "only", "title": "某剧 S01E01", "status": "queued",
             "matched_subscribe_id": 201, "links": ["https://pan.quark.cn/s/a"]},
        ])
        self.monitor._process_transfer_items(["only"], threading.Event())
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][1], 201)
        self.assertEqual(self._load()[0]["status"], "transferred")

    def test_no_handler_fails_with_clear_reason(self):
        self.monitor.configure(
            enabled=False, api_id=1, api_hash="hash", session="session",
            channel_rules=[{"channel": "@a"}],
        )
        self._seed_queued([
            {"id": "x", "title": "某剧 S01E01", "status": "queued",
             "matched_subscribe_id": 201, "links": ["https://pan.quark.cn/s/a"]},
        ])
        self.monitor._process_transfer_items(["x"], threading.Event())
        row = self._load()[0]
        self.assertEqual(row["status"], "failed")
        self.assertIn("自动转存未启用", row["auto_transfer_error"])

    def test_manual_transfer_requeues_failed_item(self):
        calls = []

        def batch_handler(rows, subscribe_id):
            calls.append((list(rows), subscribe_id))
            return {"success": True, "data": {"transferred": len(rows)}}

        def single_handler(row, subscribe_id):
            calls.append(([dict(row)], subscribe_id))
            return {"success": True, "data": {"transferred": 1}}

        self.monitor.configure(
            enabled=False, api_id=1, api_hash="hash", session="session",
            channel_rules=[{"channel": "@a"}],
            auto_transfer_batch_handler=batch_handler,
            auto_transfer_handler=single_handler,
        )
        self._seed_queued([
            {"id": "m", "title": "某剧 S01E01", "status": "failed",
             "matched_subscribe_id": 201, "links": ["https://pan.quark.cn/s/a"],
             "created_at": 1, "retry_count": 1},
        ])
        outcome = self.monitor.retry_failed_items()
        self.assertEqual(outcome["submitted"], 1)
        # 重试先入队，再由转存 worker 消费；这里直接跑一轮消费验证终态。
        self.monitor._process_transfer_items(["m"], threading.Event())
        self.assertEqual(self._load()[0]["status"], "transferred")

    def test_status_and_list_items(self):
        self.monitor.configure(
            enabled=False, api_id=1, api_hash="hash", session="session",
            channel_rules=[{"channel": "@a"}],
        )
        self._seed_queued([
            {"id": "s1", "title": "某剧 S01E01", "status": "new",
             "links": ["https://pan.quark.cn/s/a"]},
        ])
        status = self.monitor.status()
        for key in ("available", "enabled", "has_api", "configured",
                    "running", "channels", "item_count"):
            self.assertIn(key, status)
        self.assertEqual(status["item_count"], 1)
        self.assertEqual(
            [row["id"] for row in self.monitor.list_items()], ["s1"]
        )


class TestTgMonitorSingleton(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tempdir.cleanup)
        self.owner = FakeOwner(Path(self.tempdir.name))

    def tearDown(self):
        try:
            get_channel_monitor(self.owner).stop()
        except Exception:  # noqa: BLE001 - 清理不阻塞
            pass

    def test_same_owner_returns_same_monitor(self):
        first = get_channel_monitor(self.owner)
        second = get_channel_monitor(self.owner)
        self.assertIs(first, second)
        self.assertIsInstance(first, TgChannelMonitor)

    def test_new_owner_takes_over_and_stops_old(self):
        first = get_channel_monitor(self.owner)
        first.configure(
            enabled=True, api_id=0, api_hash="", session="",
            channel_rules=[{"channel": "@a"}],
        )
        self.assertTrue(first.status()["running"])
        other_owner = FakeOwner(Path(self.tempdir.name))
        second = get_channel_monitor(other_owner)
        # 单例 key 是 "default"：新宿主不建新实例，而是停掉旧线程、
        # 断开旧客户端、把 _owner 与 _store 换成新实例。
        self.assertIs(second, first)
        self.assertFalse(first.status()["running"])
        self.assertIs(first._owner, other_owner)
        second.stop()


class TestCheckinRegistry(unittest.TestCase):
    def setUp(self):
        registry_mod._DEFINITION_CACHE = None
        registry_mod._SCHEMA_CACHE = None
        self.addCleanup(self._reset_cache)

    def _reset_cache(self):
        registry_mod._DEFINITION_CACHE = None
        registry_mod._SCHEMA_CACHE = None

    def test_aggregates_eight_channels(self):
        definitions = get_checkin_definitions()
        self.assertEqual(set(definitions), ALL_CHECKIN_KEYS)
        self.assertEqual(len(definitions), 8)

    def test_p115_key_is_not_115(self):
        definitions = get_checkin_definitions()
        self.assertIn("p115", definitions)
        self.assertNotIn("115", definitions)
        definition = definitions["p115"]
        # 渠道 key 是 p115，驱动 id 是 115，两者错位是既定契约，不要“纠正”。
        self.assertEqual(definition.key, "p115")
        self.assertEqual(definition.drive_key, "115")
        self.assertEqual(definition.enabled_key, "p115_checkin_enabled")
        self.assertEqual(definition.mode_key, "p115_checkin_mode")
        self.assertEqual(definition.enabled_attr, "_p115_checkin_enabled")
        self.assertEqual(definition.history_key, "p115_checkin_history")

    def test_definitions_sorted_by_order(self):
        definitions = get_checkin_definitions()
        orders = [definition.order for definition in definitions.values()]
        self.assertEqual(orders, sorted(orders))
        self.assertEqual(definitions["hdhive"].order, 10)
        self.assertEqual(definitions["quark"].order, 60)

    def test_schemas_expose_provider_specs(self):
        schemas = get_checkin_schemas()
        providers = {item["key"]: item for item in schemas["providers"]}
        self.assertEqual(set(providers), ALL_CHECKIN_KEYS)
        self.assertEqual(
            providers["p115"]["enabledKey"], "p115_checkin_enabled"
        )
        self.assertEqual(providers["quark"]["modeKey"], "quark_checkin_mode")
        # 每次返回深拷贝：调用方改了也不污染缓存。
        schemas["providers"][0]["key"] = "tampered"
        self.assertIn("p115", {
            item["key"] for item in get_checkin_schemas()["providers"]
        })

    def test_definitions_cached(self):
        first = get_checkin_definitions()
        second = get_checkin_definitions()
        self.assertIs(first, second)


class TestCheckinServiceProviders(unittest.TestCase):
    def setUp(self):
        registry_mod._DEFINITION_CACHE = None
        registry_mod._SCHEMA_CACHE = None
        self.addCleanup(self._reset_cache)

    def _reset_cache(self):
        registry_mod._DEFINITION_CACHE = None
        registry_mod._SCHEMA_CACHE = None

    def test_default_on_set_is_p115_quark_hdhive(self):
        owner = _default_on_owner()
        service = CheckinService(owner)
        enabled = {item.key for item in service._enabled_providers()}
        self.assertEqual(enabled, DEFAULT_ENABLED_CHECKIN_KEYS)
        ready = {item.key for item in service._ready_providers()}
        self.assertEqual(ready, DEFAULT_ENABLED_CHECKIN_KEYS)

    def test_enabled_but_no_credential_is_not_ready(self):
        owner = _default_on_owner(_cookies="")
        service = CheckinService(owner)
        ready = {item.key for item in service._ready_providers()}
        self.assertNotIn("p115", ready)
        self.assertIn("quark", ready)
        self.assertIn("hdhive", ready)

    def test_disabled_provider_never_ready(self):
        owner = _default_on_owner(_hdhive_checkin_enabled=False)
        service = CheckinService(owner)
        self.assertNotIn(
            "hdhive", {item.key for item in service._enabled_providers()}
        )
        self.assertNotIn(
            "hdhive", {item.key for item in service._ready_providers()}
        )

    def test_get_checkin_providers_exposes_all(self):
        service = CheckinService(_default_on_owner())
        self.assertEqual(
            {item.key for item in service.get_checkin_providers()},
            ALL_CHECKIN_KEYS,
        )

    def test_resolve_client_uses_drive_manager(self):
        client = _FakeDriveClient()
        owner = _default_on_owner(
            _drive_manager=_FakeDriveManager({"115": client})
        )
        service = CheckinService(owner)
        provider = get_checkin_definitions()["p115"]
        self.assertIs(service._resolve_client(provider), client)

    def test_resolve_client_without_manager_raises(self):
        service = CheckinService(_default_on_owner())
        provider = get_checkin_definitions()["p115"]
        with self.assertRaises(Exception):
            service._resolve_client(provider)


class TestCheckinServiceRun(unittest.TestCase):
    def setUp(self):
        registry_mod._DEFINITION_CACHE = None
        registry_mod._SCHEMA_CACHE = None
        self.addCleanup(self._reset_cache)

    def _reset_cache(self):
        registry_mod._DEFINITION_CACHE = None
        registry_mod._SCHEMA_CACHE = None

    def _service_with_client(self, result=None):
        client = _FakeDriveClient(result)
        owner = _default_on_owner(
            _drive_manager=_FakeDriveManager({"115": client})
        )
        return CheckinService(owner), owner, client

    def test_run_checkin_success_and_history(self):
        service, owner, client = self._service_with_client()
        outcome = service.run_checkin(
            provider="p115", trigger="manual", notify=False
        )
        self.assertTrue(outcome["success"])
        self.assertEqual(client.calls, ["normal"])
        record = outcome["data"]
        self.assertEqual(record["provider"], "p115")
        self.assertTrue(record["success"])
        self.assertEqual(record["points_change"], 5)
        history = owner.get_data("p115_checkin_history")
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["provider"], "p115")

    def test_run_checkin_unknown_provider(self):
        service, _, _ = self._service_with_client()
        outcome = service.run_checkin(provider="nope", trigger="manual")
        self.assertFalse(outcome["success"])
        self.assertIn("不支持", outcome["message"])

    def test_run_checkin_disabled_provider(self):
        service, _, _ = self._service_with_client()
        outcome = service.run_checkin(provider="hdhaven", trigger="manual")
        self.assertFalse(outcome["success"])
        self.assertIn("未启用", outcome["message"])

    def test_start_manual_checkin_is_plain_instance_method(self):
        # 阶段 D 的 @classmethod 教训：handler 一律实例方法；这里断言
        # start_manual_checkin 经实例调用时 self 能正常绑定（未知渠道
        # 走校验分支返回失败，而不是 TypeError 缺 self）。
        service, _, _ = self._service_with_client()
        self.assertFalse(
            isinstance(
                inspect.getattr_static(CheckinService, "start_manual_checkin"),
                (classmethod, staticmethod),
            )
        )
        outcome = service.start_manual_checkin(provider="nope")
        self.assertFalse(outcome["success"])
        self.assertIn("不支持", outcome["message"])

    def test_scheduled_no_ready_providers_executes_nothing(self):
        owner = _make_checkin_owner(
            _p115_checkin_enabled=False,
            _quark_checkin_enabled=False,
            _hdhive_checkin_enabled=False,
        )
        service = CheckinService(owner)
        result = service.run_scheduled_checkins()
        self.assertFalse(result["success"])
        self.assertEqual(result["message"], "没有需要执行的签到渠道")
        self.assertEqual(result["data"]["items"], [])
        self.assertEqual(result["data"]["trigger"], "scheduled")

    def test_scheduled_runs_ready_provider_once(self):
        # 只有一个就绪渠道（p115）时定时跑一次成功；当天已成功后不再重复。
        client = _FakeDriveClient()
        owner = _default_on_owner(
            _quark_checkin_enabled=False,
            _hdhive_checkin_enabled=False,
            _drive_manager=_FakeDriveManager({"115": client}),
        )
        service = CheckinService(owner)
        result = service.run_scheduled_checkins()
        self.assertTrue(result["success"])
        self.assertIn("首次签到已执行 1 个渠道", result["message"])
        self.assertEqual(len(client.calls), 1)
        self.assertEqual(
            len(owner.get_data("p115_checkin_history")), 1
        )
        # 当天已成功：第二轮定时不再重复执行。
        again = service.run_scheduled_checkins()
        self.assertTrue(again["data"].get("skipped"))
        self.assertEqual(len(client.calls), 1)

    def test_scheduled_partial_failure_queues_retry(self):
        # 三个默认开的渠道都就绪、但只有 p115 有客户端：定时跑完报
        # “存在失败渠道”，失败的两个进重试待办（pending_providers）。
        service, owner, client = self._service_with_client()
        result = service.run_scheduled_checkins()
        self.assertFalse(result["success"])
        self.assertIn("首次签到存在失败渠道", result["message"])
        self.assertEqual(len(client.calls), 1)
        state = owner.get_data("checkin_schedule_state")
        self.assertEqual(
            set(state["pending_providers"]), {"hdhive", "quark"}
        )

    def test_quick_checkin_single_provider(self):
        service, _, client = self._service_with_client()
        result = service.run_quick_checkin(provider="p115")
        self.assertTrue(result["success"])
        self.assertEqual(len(client.calls), 1)

    def test_quick_checkin_no_ready_providers(self):
        owner = _make_checkin_owner(
            _p115_checkin_enabled=False,
            _quark_checkin_enabled=False,
        )
        service = CheckinService(owner)
        result = service.run_quick_checkin()
        self.assertFalse(result["success"])
        self.assertIn("没有已启用且配置完整", result["message"])


class TestCheckinHelpers(unittest.TestCase):
    def test_public_record_strips_internal_fields(self):
        record = {
            "id": "1", "provider": "p115", "success": True,
            "message": "ok", "http_status": 200, "error_code": "x",
        }
        public = CheckinService._public_record(record)
        self.assertIn("provider", public)
        self.assertNotIn("http_status", public)
        self.assertNotIn("error_code", public)

    def test_normalize_history_trims_and_drops_invalid(self):
        stored = ["bad", {"id": "a"}, {"id": "b"}] + [
            {"id": str(i)} for i in range(100)
        ]
        normalized = CheckinService._normalize_history(stored)
        self.assertEqual(len(normalized), CheckinService._HISTORY_LIMIT)
        self.assertTrue(all(isinstance(item, dict) for item in normalized))
        self.assertEqual(CheckinService._normalize_history("nope"), [])

    def test_calculate_signin_days_counts_distinct_dates(self):
        history = [
            {"executed_at": "2026-12-01T08:00:00+08:00", "success": True},
            {"executed_at": "2026-12-01T09:00:00+08:00", "success": True},
            {"executed_at": "2026-11-30T08:00:00+08:00", "success": True},
            {"executed_at": "2026-11-29T08:00:00+08:00", "success": False},
        ]
        self.assertEqual(
            CheckinService._calculate_signin_days(history), 2
        )


class TestNoClassmethodAndRegistration(unittest.TestCase):
    def test_no_classmethod_in_new_modules(self):
        for module in (tg_monitor_mod, tg_channels_mod, registry_mod, service_mod):
            for name, member in vars(module).items():
                # 只查本模块定义的类（排除 import 进来的 pathlib.Path 等）。
                if not inspect.isclass(member):
                    continue
                if getattr(member, "__module__", None) != module.__name__:
                    continue
                for attr_name, attr in vars(member).items():
                    self.assertNotIsInstance(
                        attr, classmethod,
                        f"{module.__name__}.{name}.{attr_name} 仍是 @classmethod",
                    )

    def test_package_exports_are_same_objects(self):
        self.assertIs(tg_pkg.TgChannelMonitor, TgChannelMonitor)
        self.assertIs(tg_pkg.ChannelStore, ChannelStore)
        self.assertIs(tg_pkg.get_channel_monitor, get_channel_monitor)
        self.assertIs(checkin_pkg.CheckinService, CheckinService)
        self.assertIs(
            checkin_pkg.get_checkin_definitions, get_checkin_definitions
        )

    def test_old_files_deleted(self):
        for rel in (
            "plugins.v3/cloudsubscribex/core/tg_monitor.py",
            "plugins.v3/cloudsubscribex/core/channels.py",
            "plugins.v3/cloudsubscribex/core/checkin_manager.py",
        ):
            self.assertFalse(
                os.path.exists(os.path.join(REPO_ROOT, rel)), rel
            )

    def test_checkin_service_registration_condition(self):
        # 定时服务注册条件在壳（registration.py，禁动文件）：仅当有已启用
        # 且凭据就绪的渠道时才注册 CloudSubscribe_Checkin；这里只读校验
        # 声明仍在，不改它。
        path = os.path.join(
            REPO_ROOT,
            "plugins.v3/cloudsubscribex/core/api/registration.py",
        )
        text = Path(path).read_text(encoding="utf-8")
        self.assertIn("CloudSubscribe_Checkin", text)
        self.assertIn("is_checkin_ready", text)
        self.assertIn("get_checkin_providers", text)
        self.assertIn("checkin_providers", text)
        shell = Path(
            os.path.join(REPO_ROOT, "plugins.v3/cloudsubscribex/__init__.py")
        ).read_text(encoding="utf-8")
        self.assertIn('"0 8 * * *"', shell)

    def test_real_definition_files_declare_checkin(self):
        # 8 个渠道的 definition.py 不动：只校验它们仍声明签到契约，
        # 且 115 的 key 仍是 p115（不是驱动 id 的 115）。
        base = os.path.join(REPO_ROOT, "plugins.v3/cloudsubscribex")
        cases = [
            ("drive/p115/definition.py", 'key="p115"'),
            ("drive/quark/definition.py", 'id = "quark"'),
            ("search_core/hdhive/definition.py", 'id = "hdhive"'),
            ("search_core/hdhaven/definition.py", 'id = "hdhaven"'),
            ("search_core/dian115/definition.py", 'id = "dian115"'),
            ("search_core/juying/definition.py", 'id = "juying"'),
            ("search_core/woniu/definition.py", 'id = "woniu"'),
            ("search_core/pinglian/definition.py", 'id = "pinglian"'),
        ]
        for rel, marker in cases:
            text = Path(os.path.join(base, rel)).read_text(encoding="utf-8")
            self.assertIn("get_checkin_definition", text, rel)
            self.assertIn(marker, text, rel)


if __name__ == "__main__":
    unittest.main()
