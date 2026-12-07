"""3.9.1 复刻原型还原（后端）：搜索顺序 12 行 / 未识别目录键 / 下载与直存两开关。

断言全部针对真实后端数据（真实模块、真实默认值、真实整理流程），
不用 mock 数据自证行数——3.8.6 的教训：对 mock 数据断言行数能过，
线上却不一样。

覆盖：
1. RESOURCE_TYPE_ORDER 等于复刻原型 12 项且顺序一致；
   configured_resource_types() 默认回落返回 12 项；
   顺序接口 resource_type_catalog() 前 12 项即原型顺序。
2. organize_quarantine_dir 键存在、默认 "_未识别"、整理流程真读它
   （隔离落点与扫描跳过都走配置值）。
3. download_non115_to_local / share_direct_to_staging 两键存在、默认 True。
4. 驱动能力过滤不再重写用户配置的顺序（_cloud_drive_resource_types
   仍正常回写，供订阅搜索判断落盘可行性）。
5. BT 种子：不在原型 12 行里，也不从后端能力里删除（光鸭驱动仍声明
   torrent，见 drive/guangya/provider.py）。
"""

import ast
import importlib.util
import os
import sys
import types
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from plugin_env import ensure_package, set_media_type  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent
PLUGIN_DIR = REPO_ROOT / "plugins.v3" / "cloudsubscribex"

#: 复刻原型搜索顺序 12 行（顺序即优先级）+ 每行默认开关。
#: 来源：~/workspace/your_files/csx-fu-ke-yuan-xing/csx-fu-ke-yuan-xing.html
#: 与 ~/workspace/csx-386-vs-prototype-table.md 第 3 节。
PROTOTYPE_ORDER = (
    "115", "123", "quark", "alipan", "baidu", "uc", "tianyi", "yun139",
    "guangya", "xunlei", "magnet", "ed2k",
)
PROTOTYPE_NAMES = {
    "115": "115网盘", "123": "123网盘", "quark": "夸克网盘",
    "alipan": "阿里云盘", "baidu": "百度网盘", "uc": "UC网盘",
    "tianyi": "天翼云盘", "yun139": "移动云盘", "guangya": "光鸭网盘",
    "xunlei": "迅雷网盘", "magnet": "磁力链接", "ed2k": "电驴链接",
}
#: 原型默认开启的 6 个。
PROTOTYPE_ENABLED = ("115", "123", "quark", "alipan", "baidu", "magnet")

_PKG = "csx391pr"


def _ensure_pkg(name: str, path: Path | None = None) -> types.ModuleType:
    module = sys.modules.get(name)
    if module is None:
        module = types.ModuleType(name)
        module.__path__ = [str(path)] if path else []
        sys.modules[name] = module
    parent_name, _, child = name.rpartition(".")
    if parent_name and child:
        parent = sys.modules.get(parent_name)
        if parent is not None:
            setattr(parent, child, module)
    return module


def _load(name: str, relpath: str) -> types.ModuleType:
    path = REPO_ROOT / relpath
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    module.__package__ = name.rsplit(".", 1)[0]
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _stub_module(name: str, **attrs: object) -> types.ModuleType:
    module = types.ModuleType(name)
    for key, value in attrs.items():
        setattr(module, key, value)
    sys.modules[name] = module
    parent_name, _, child = name.rpartition(".")
    if parent_name and child:
        parent = sys.modules.get(parent_name)
        if parent is not None:
            setattr(parent, child, module)
    return module


_ensure_pkg(_PKG, PLUGIN_DIR)
_ensure_pkg(f"{_PKG}.search", PLUGIN_DIR / "search")
_ensure_pkg(f"{_PKG}.core", PLUGIN_DIR / "core")
_ensure_pkg(f"{_PKG}.organize", PLUGIN_DIR / "organize")
_ensure_pkg(f"{_PKG}.utils", PLUGIN_DIR / "utils")
_ensure_pkg(f"{_PKG}.drive", PLUGIN_DIR / "drive")
_ensure_pkg(f"{_PKG}.notify", PLUGIN_DIR / "notify")

for _app_name in (
    "app", "app.core", "app.core.config", "app.log",
    "app.schemas", "app.schemas.types",
    "app.db", "app.db.subscribe_oper",
    "app.helper", "app.helper.mediaserver",
    "app.application", "app.application.mediaserver",
    "app.utils",
):
    ensure_package(_app_name)
set_media_type()

# 真实 search/types.py：纯标准库，无宿主依赖。
types_module = _load(
    f"{_PKG}.search.types",
    "plugins.v3/cloudsubscribex/search/types.py",
)

# 真实 core/config.py：notify/templates 要 jinja2，测试 venv 里没有，
# 沿用 test_backpressure_3_2_0 的桩做法，加载完立即撤掉（见该文件注释）。
_stub_module(
    f"{_PKG}.core.media",
    media_identity=lambda subscribe: ("", ""),
    tmdb_id_of=lambda subscribe: 0,
)
_jinja2_stub_installed = False
if "jinja2" not in sys.modules:
    try:
        import jinja2  # noqa: F401
    except ImportError:
        class _StubTemplateError(Exception):
            pass

        class _StubTemplate:
            def render(self, **context):
                return ""

        class _StubEnvironment:
            def __init__(self, **kwargs):
                pass

            def from_string(self, source):
                return _StubTemplate()

        _stub_module(
            "jinja2",
            Environment=_StubEnvironment,
            TemplateError=_StubTemplateError,
        )
        _jinja2_stub_installed = True
_config_module = _load(
    f"{_PKG}.core.config",
    "plugins.v3/cloudsubscribex/core/config.py",
)
if _jinja2_stub_installed:
    sys.modules.pop("jinja2", None)
UIConfig = _config_module.UIConfig
is_plugin_config_key = _config_module.is_plugin_config_key

# 真实 organize 模块：service 的 recognize 依赖重（app.schemas.types +
# core.services.media_resolve），只打桩这一个兄弟模块；plan / service /
# utils.organize_plan / core.config_normalize 全部真实加载。
# 注意加载顺序：utils.organize_plan 必须先于 plan（plan 从它 import，
# 后加载会重建模块、类 identity 与 service 持有的不一致）。
_stub_module(
    f"{_PKG}.organize.recognize",
    recognize_package=lambda *args, **kwargs: None,
)
organize_plan_module = _load(
    f"{_PKG}.utils.organize_plan",
    "plugins.v3/cloudsubscribex/utils/organize_plan.py",
)
plan_module = _load(
    f"{_PKG}.organize.plan",
    "plugins.v3/cloudsubscribex/organize/plan.py",
)
service_module = _load(
    f"{_PKG}.organize.service",
    "plugins.v3/cloudsubscribex/organize/service.py",
)
QUARANTINE_DIR = plan_module.QUARANTINE_DIR
filter_quarantined = plan_module.filter_quarantined
OrganizeService = service_module.OrganizeService
GroupPlan = service_module.GroupPlan
OrganizeEntry = organize_plan_module.OrganizeEntry
PackagePlan = organize_plan_module.PackagePlan
VideoCandidate = organize_plan_module.VideoCandidate

# 真实 core/drive_manager.py：.cloud / drive/scanner / core/definitions
# 均只依赖标准库 + app.log，真实加载。
# 注意加载顺序：cloud 必须先于 drive_manager（drive_manager 从它 import
# CloudDriveCapability 枚举，后加载会重建枚举类、== 比较失效）。
cloud_module = _load(
    f"{_PKG}.core.cloud",
    "plugins.v3/cloudsubscribex/core/cloud.py",
)
drive_manager_module = _load(
    f"{_PKG}.core.drive_manager",
    "plugins.v3/cloudsubscribex/core/drive_manager.py",
)
CloudDriveManager = drive_manager_module.CloudDriveManager
CloudDriveCapability = cloud_module.CloudDriveCapability

SHELL_PATH = REPO_ROOT / "plugins.v3" / "cloudsubscribex" / "__init__.py"
APPLY_PATH = REPO_ROOT / "plugins.v3" / "cloudsubscribex" / "bootstrap" / "config_apply.py"


def _apply_config_get_default(func_name: str, key: str):
    """从壳 __init__.py 的 _apply_*_config 里取 config.get(key, default)。

    沿用 test_organize_strm_api_phase_c 的 AST 做法：不断言 mock，
    断言真实源码里的默认值。
    """
    for path in (SHELL_PATH, APPLY_PATH):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.FunctionDef) or node.name != func_name:
                continue
            for sub in ast.walk(node):
                if (
                    isinstance(sub, ast.Call)
                    and isinstance(sub.func, ast.Attribute)
                    and sub.func.attr == "get"
                    and sub.args
                    and isinstance(sub.args[0], ast.Constant)
                    and sub.args[0].value == key
                    and len(sub.args) >= 2
                ):
                    return sub.args[1]
    return None


class TestPrototypeOrder(unittest.TestCase):
    """搜索顺序对齐复刻原型 12 行（真实后端数据）。"""

    def test_order_equals_prototype_12(self):
        self.assertEqual(tuple(types_module.RESOURCE_TYPE_ORDER), PROTOTYPE_ORDER)

    def test_supported_types_match_order(self):
        self.assertEqual(
            set(types_module.SUPPORTED_RESOURCE_TYPES), set(PROTOTYPE_ORDER)
        )
        self.assertEqual(len(types_module.SUPPORTED_RESOURCE_TYPES), 12)

    def test_default_enabled_six(self):
        self.assertEqual(
            tuple(types_module.DEFAULT_ENABLED_RESOURCE_TYPES), PROTOTYPE_ENABLED
        )
        self.assertTrue(
            set(PROTOTYPE_ENABLED) <= set(types_module.RESOURCE_TYPE_ORDER)
        )

    def test_configured_resource_types_fallback_is_12(self):
        for empty in (None, (), [], ["__bogus__", ""]):
            with self.subTest(empty=empty):
                self.assertEqual(
                    list(types_module.configured_resource_types(empty)),
                    list(PROTOTYPE_ORDER),
                )

    def test_configured_resource_types_keeps_subset_and_aliases(self):
        self.assertEqual(
            types_module.configured_resource_types(["139", "aliyun", "115"]),
            ["yun139", "alipan", "115"],
        )
        # 3.9.1 起百度是支持类型，不再被当成无效值丢掉。
        self.assertEqual(
            types_module.configured_resource_types(["115", "baidu", ""]),
            ["115", "baidu"],
        )
        self.assertEqual(
            types_module.configured_resource_types(["115", "bogus", "uc"]),
            ["115", "uc"],
        )

    def test_catalog_serves_12_first(self):
        catalog = types_module.resource_type_catalog()
        self.assertEqual(
            [item["value"] for item in catalog[:12]], list(PROTOTYPE_ORDER)
        )
        names = {item["value"]: item["name"] for item in catalog}
        for key, name in PROTOTYPE_NAMES.items():
            self.assertEqual(names[key], name)

    def test_torrent_not_in_order_but_still_in_catalog(self):
        # 原型 12 行里没有 BT 种子：顺序列表不加它（原型为准）。
        self.assertNotIn("torrent", types_module.RESOURCE_TYPE_ORDER)
        # 但也不删它：光鸭驱动仍声明 torrent（drive/guangya/provider.py），
        # 删 DISPLAY 会断掉一条能用的 .torrent 转存路径。
        values = [item["value"] for item in types_module.resource_type_catalog()]
        self.assertIn("torrent", values)
        self.assertEqual(types_module.TYPE_NAMES["torrent"], "BT种子")

    def test_from_text_recognizes_all_prototype_types(self):
        for key, name in PROTOTYPE_NAMES.items():
            with self.subTest(key=key):
                self.assertEqual(types_module.resource_type_from_text(name), key)

    def test_no_invented_aliases_for_new_types(self):
        # TYPE_ALIASES 里没有现成别名指向 baidu/uc/xunlei，不编新别名；
        # 三类按本名 + 文本标记识别（见 resource_type_from_text）。
        aliased = set(types_module.TYPE_ALIASES.values())
        self.assertFalse(aliased & {"baidu", "uc", "xunlei"})


class TestPrototypeDefaults(unittest.TestCase):
    """新配置键的默认值与白名单（真实 UIConfig 默认值）。"""

    def test_default_config_resource_type_order_is_enabled_six(self):
        defaults = UIConfig.get_default_config()
        self.assertEqual(
            list(defaults["resource_type_order"]), list(PROTOTYPE_ENABLED)
        )

    def test_default_config_quarantine_dir(self):
        defaults = UIConfig.get_default_config()
        self.assertEqual(defaults["organize_quarantine_dir"], "_未识别")
        self.assertEqual(QUARANTINE_DIR, "_未识别")

    def test_default_config_download_switches(self):
        defaults = UIConfig.get_default_config()
        self.assertIs(defaults["download_non115_to_local"], True)
        self.assertIs(defaults["share_direct_to_staging"], True)

    def test_new_keys_whitelisted(self):
        # 白名单 = 默认键 + 额外键：进白名单才会在 _apply_plugin_config
        # 的 setattr 循环里落到实例属性上，否则保存值会被静默丢弃。
        for key in (
            "organize_quarantine_dir",
            "download_non115_to_local",
            "share_direct_to_staging",
            "resource_type_order",
        ):
            with self.subTest(key=key):
                self.assertTrue(is_plugin_config_key(key))

    def test_apply_search_config_default_is_enabled_six(self):
        default = _apply_config_get_default(
            "_apply_search_config", "resource_type_order"
        )
        self.assertIsNotNone(default)
        # 默认值写字面量（不用 import 常量，见 __init__.py 注释：测试脚手架
        # 会把占位包绑到 v2）；值必须与原型默认开 6 个一致。
        self.assertIsInstance(default, ast.List)
        self.assertEqual(
            [item.value for item in default.elts], list(PROTOTYPE_ENABLED)
        )
        self.assertEqual(
            list(types_module.DEFAULT_ENABLED_RESOURCE_TYPES),
            list(PROTOTYPE_ENABLED),
        )

    def test_apply_search_config_filter_set_is_prototype_12(self):
        # _apply_search_config 里过滤用的 12 项字面量集必须与原型顺序一致。
        found = set()
        for path in (SHELL_PATH, APPLY_PATH):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if not isinstance(node, ast.FunctionDef):
                    continue
                if node.name != "_apply_search_config":
                    continue
                for sub in ast.walk(node):
                    if isinstance(sub, ast.Set):
                        values = {
                            item.value for item in sub.elts
                            if isinstance(item, ast.Constant)
                        }
                        if len(values) == 12:
                            found = values
        self.assertEqual(found, set(PROTOTYPE_ORDER))

    def test_apply_sync_config_defaults(self):
        quarantine = _apply_config_get_default(
            "_apply_sync_config", "organize_quarantine_dir"
        )
        self.assertIsInstance(quarantine, ast.Constant)
        self.assertEqual(quarantine.value, "_未识别")
        for key in ("download_non115_to_local", "share_direct_to_staging"):
            with self.subTest(key=key):
                default = _apply_config_get_default("_apply_sync_config", key)
                self.assertIsInstance(default, ast.Constant)
                self.assertIs(default.value, True)


class _FakeCrossProvider:
    """跨盘来源驱动替身：可转存 + 可下载。"""

    def supports(self, capability):
        return capability in {
            CloudDriveCapability.SHARE_TRANSFER,
            CloudDriveCapability.FILE_DOWNLOAD,
        }


class _FakeRegistry:
    """只认 6 个跨盘来源盘；百度/UC/迅雷无驱动，抛 KeyError（与线上一致）。"""

    def get(self, key):
        if key in {"123", "quark", "alipan", "guangya", "tianyi", "yun139"}:
            return _FakeCrossProvider()
        raise KeyError(key)


class _FakeActiveDrive:
    """115 目标盘替身：自身支持 115/ed2k/magnet，可本地上传。"""

    name = "115网盘"

    def supports_resource_type(self, value):
        return value in {"115", "ed2k", "magnet"}

    def supports(self, capability):
        return capability == CloudDriveCapability.LOCAL_UPLOAD


class TestDriveManagerKeepsOrder(unittest.TestCase):
    """驱动能力过滤不再重写用户配置的搜索顺序（真实 v3 drive_manager）。"""

    def _manager(self, order, cross_enabled, policy="cloud"):
        manager = CloudDriveManager.__new__(CloudDriveManager)
        manager._plugin = SimpleNamespace(
            _resource_type_order=list(order),
            _cross_transfer_enabled=cross_enabled,
            _platform_download_policy=policy,
            _cloud_drive_key="115",
            _cloud_drive_resource_types=(),
        )
        manager.registry = _FakeRegistry()
        manager.active_drive = _FakeActiveDrive()
        manager._clients = {}
        return manager

    def test_filter_keeps_full_12_order(self):
        manager = self._manager(PROTOTYPE_ORDER, cross_enabled=True)
        manager._filter_supported_resource_types()
        # 顺序本身一字不动：百度/UC/迅雷仍在顺序里。
        self.assertEqual(
            manager._plugin._resource_type_order, list(PROTOTYPE_ORDER)
        )
        # 驱动能力收窄只写 _cloud_drive_resource_types（供订阅搜索判断落盘）。
        self.assertEqual(
            manager._plugin._cloud_drive_resource_types,
            ("115", "123", "quark", "alipan", "tianyi", "yun139", "guangya",
             "magnet", "ed2k"),
        )

    def test_filter_with_cross_disabled_still_keeps_order(self):
        # 3.9.0 真机只剩 115/磁力/电驴 3 行的场景：跨盘关时驱动只支持
        # 3 类，但搜索顺序仍是完整 12 行，不被裁掉。
        manager = self._manager(PROTOTYPE_ORDER, cross_enabled=False)
        manager._filter_supported_resource_types()
        self.assertEqual(
            manager._plugin._resource_type_order, list(PROTOTYPE_ORDER)
        )
        self.assertEqual(
            manager._plugin._cloud_drive_resource_types,
            ("115", "magnet", "ed2k"),
        )


class _FakeOrganizeProvider:
    """整理假驱动：目标目录视为不存在（空），移动如实记录。"""

    def __init__(self):
        self.moves = []

    def resolve_directory(self, path):
        return {"dir_id": None}

    def list_directory(self, dir_id):
        return []

    def move_files(self, moves):
        self.moves.extend(moves)
        return {"moved": [item["file_id"] for item in moves]}


def _unmatched_service(config):
    """带一例未识别分组的真实 OrganizeService（config 为真实配置 dict）。"""
    provider = _FakeOrganizeProvider()
    service = OrganizeService(
        driver_getter=lambda: provider,
        config_getter=lambda key, default: config.get(key, default),
    )
    entry = OrganizeEntry(
        file_id="f1", name="某剧 S01E01.mkv", size=100,
        parent_path="/转存/某剧", is_video=True,
    )
    package = PackagePlan(
        key="k", pack_name="某剧", source_dirs=["/转存/某剧"],
        videos=[VideoCandidate(entry=entry, season=1, episode=1)],
        duplicates=[], ignored=[], is_tv=True,
    )
    service._plans = {
        "k": GroupPlan(
            key="k", group={"status": "unmatched"}, package=package, media=None
        )
    }
    service._state = {"source_path": "/转存"}
    return service, provider


class TestQuarantineDir(unittest.TestCase):
    """未识别目录后端键：整理流程真读它（真实 OrganizeService + 假驱动）。"""

    def test_quarantine_default_is_unchanged(self):
        service, _ = _unmatched_service({})
        self.assertEqual(service._quarantine_dir(), "_未识别")

    def test_quarantine_reads_configured_value(self):
        service, _ = _unmatched_service({"organize_quarantine_dir": "_待确认"})
        self.assertEqual(service._quarantine_dir(), "_待确认")
        service, _ = _unmatched_service({"organize_quarantine_dir": "/_待确认/"})
        self.assertEqual(service._quarantine_dir(), "_待确认")
        service, _ = _unmatched_service({"organize_quarantine_dir": ""})
        self.assertEqual(service._quarantine_dir(), "_未识别")

    def test_quarantine_unmatched_moves_to_configured_dir(self):
        service, provider = _unmatched_service(
            {"organize_quarantine_dir": "_待确认"}
        )
        self.assertEqual(service._quarantine_unmatched(), 1)
        self.assertEqual(len(provider.moves), 1)
        self.assertEqual(
            provider.moves[0]["target_dir"], "/转存/_待确认/某剧"
        )

    def test_quarantine_unmatched_default_dir(self):
        service, provider = _unmatched_service({})
        self.assertEqual(service._quarantine_unmatched(), 1)
        self.assertEqual(
            provider.moves[0]["target_dir"], "/转存/_未识别/某剧"
        )

    def test_filter_quarantined_honors_configured_dir(self):
        inside = OrganizeEntry(
            file_id="a", name="x.mkv", size=1,
            parent_path="/转存/_待确认/某剧", is_video=True,
        )
        outside = OrganizeEntry(
            file_id="b", name="y.mkv", size=1,
            parent_path="/转存/某剧", is_video=True,
        )
        kept = filter_quarantined([inside, outside], "_待确认")
        self.assertEqual([entry.file_id for entry in kept], ["b"])
        kept_default = filter_quarantined([inside, outside], QUARANTINE_DIR)
        self.assertEqual(
            [entry.file_id for entry in kept_default], ["a", "b"]
        )


if __name__ == "__main__":
    unittest.main()
