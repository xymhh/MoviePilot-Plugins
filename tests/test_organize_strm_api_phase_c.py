"""阶段 C：API 注册表与壳接线验证（organize/strm 新端点）。

验证层级（按强弱）：

1. **AST 注册表检查**（不加载插件）：解析 v3 ``core/api/registration.py``
   的 ``get_api()``，每条 endpoint 的 handler 名在 v3 代码里有对应的实例方
   法定义（首参 ``self``、无 ``@classmethod``/``@staticmethod``）；7 条新端
   点存在（POST + ``auth: bear``）；无重复 ``(path, method)``；总数 83 条
   （99 + 7 + 1 − 3.1.5 删 36 + 3.1.6 恢复 6 + #46 strm 6）。
2. **动态 ``get_api()``**：真实 ``MoviePilotRegistration`` + 选择性假宿主
   （7 个新 handler 名解析到真实 ``RuntimeApi`` 的 bound method，其余返回替
   身）→ 断言 7 条新端点的 endpoint 就是真实 ``RuntimeApi`` 方法。
3. **动态 handler 调用**：真实 ``RuntimeApi`` + 裸插件实例（挂真实
   ``OrganizeService``/``StrmService``，``_FakeProvider``）→ 逐个调用 7 个
   新 handler + 现有一键整理/全量 handler，断言透传与返回值；全量与增量还
   会真的在临时目录里生成 ``.strm``。
4. **壳 ``_init_*``**：裸插件实例上真实调用 ``_init_strm_service`` /
   ``_init_organize_service``（假 sync_handler / 假 driver / 假 data
   store）→ 断言挂上真实服务实例且 ``bind_trigger`` 被调用。
5. **配置**：真实 ``core/config.py`` 的 ``UIConfig`` 默认值 + 白名单；壳
   ``_apply_sync_config`` 的 strm 默认值与之统一（AST）。
6. **``_maintenance_services``**：整理定时只读整理定时开关 + cron 合法性
   （漏斗不再是门禁），strm 全量/增量按开关登记。

加载方式：沿用 ``tests/test_downloader_plugin_1_9_86.py`` 的 mock 环境加载
真实 ``plugins.v3/cloudsubscribex/__init__.py``（见 ``_load_v3_plugin_module``）；
``RuntimeApi``/``MoviePilotRegistration`` 再用 ``plugin_env.load_module`` 真
实加载，其重依赖（page、services.runtime、task_center、agent、emby_proxy）
预先打桩。

``sys.modules`` 隔离：``setUpModule`` 快照 ``cloudsubscribex``/``app``/
``fastapi``/``apscheduler`` 名字空间（含各模块 ``__dict__``），
``tearDownModule`` 完整恢复，避免污染后续测试。
"""

import ast
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

REPO_ROOT = Path(__file__).resolve().parents[1]
V3_DIR = REPO_ROOT / "plugins.v3" / "cloudsubscribex"
sys.path.insert(0, str(REPO_ROOT / "tests"))

from plugin_env import (  # noqa: E402
    ensure_package,
    install_app_mocks,
    install_core_delegation,
    load_module,
    register_module,
    register_package,
    set_media_type,
)
import plugin_env  # noqa: E402  （改 _bind_real_path 用）


class _FakeMetaInfo:
    """app.core.metainfo.MetaInfo 最小桩（media_resolve/naming 加载时绑定）。"""

    def __init__(self, title=""):
        self.title = str(title or "")
        self.type = None
        self.year = None
        self.begin_season = None
        self.begin_episode = None

# 阶段 C 新增的 7 个端点（方法，路径，handler 名）。
NEW_ENDPOINTS = [
    ("POST", "/organize/scan", "api_vue_organize_scan"),
    ("POST", "/organize/execute", "api_vue_organize_execute"),
    ("POST", "/organize/status", "api_vue_organize_status"),
    ("POST", "/organize/stop", "api_vue_organize_stop"),
    ("POST", "/organize/history", "api_vue_organize_history"),
    ("POST", "/organize/cleanup", "api_vue_organize_cleanup"),
    ("POST", "/strm/increment", "api_vue_strm_increment"),
]
# 阶段 E 新增的 1 个端点（方法，路径，handler 名）：只读可观测状态，
# 前端暂不接，供设置页/日志查看熔断开/关与上次触发时间。
PHASE_E_ENDPOINTS = [
    ("GET", "/telemetry/status", "api_telemetry_status"),
]
EXPECTED_TOTAL_ENTRIES = 96  # 旧 99 条 + 阶段 C 7 条 + 阶段 E 1 条 − 3.1.5 删 36 条 + 3.1.6 恢复 6 条 /history/* + #46 TG 移植 11 条 /tg/* + #46 strm 6 条分享清理端点 − 3.7.5 删 7 条失败记录接口（6 条 /history/* + /history/summary）+ 3.8.0 新增 1 条 POST /transfer/share + 3.9.7 新增 1 条 GET /diagnostic/export − P5-6 移 2 条 /emby_proxy/* 到 emby 侧 EmbyProxyApi（插件根 get_api() 拼起来总数仍 91）+ Gopeed 多分享下载新增 1 条 POST /transfer/quark-shares + 3.9.15-dev.17 真暂停新增 1 条 POST /sync/task/resume。

# 阶段 C 新增配置键及 UI 默认值（产品文档 §4.5/§4.6）。
NEW_CONFIG_DEFAULTS = {
    "organize_max_groups": 500,
    "organize_max_dirs": 1000,
    "organize_batch_size": 100,
    "organize_increment_enabled": True,
    "organize_generate_strm": True,
    "strm_full_scan_budget": 900,
}
STRM_DEFAULTS = {
    "strm_generate_enabled": True,
    "strm_increment_enabled": True,
    "strm_full_scan_enabled": False,
}

BASE_URL = "http://127.0.0.1:9527"
CLOUD_ROOT = "/媒体库"
STAGING_ROOT = "/115/转存"


# ---------------------------------------------------------------------------
# AST 辅助
# ---------------------------------------------------------------------------

def _parse_api_entries():
    """解析 registration.py 的 get_api()，返回 [(methods, path, auth, handler)]。

    一个 dict 就是一条注册（总数按 dict 计：v2=99，v3=106）；``methods``
    是列表（如 ``["POST"]``），其中一条是 GET+POST 双方法（allow_anonymous
    的那条），去重时按 (method, path) 展开。
    """
    tree = ast.parse((V3_DIR / "core" / "api" / "registration.py").read_text(encoding="utf-8"))
    entries = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.FunctionDef) or node.name != "get_api":
            continue
        for sub in ast.walk(node):
            if not isinstance(sub, ast.Dict):
                continue
            fields = {}
            for key, value in zip(sub.keys, sub.values):
                if isinstance(key, ast.Constant) and isinstance(key.value, str):
                    if isinstance(value, ast.Constant):
                        fields[key.value] = value.value
                    elif isinstance(value, ast.Attribute):
                        fields[key.value] = value.attr
                    elif isinstance(value, ast.List):
                        fields[key.value] = tuple(
                            elt.value for elt in value.elts
                            if isinstance(elt, ast.Constant)
                        )
            if "path" in fields and "endpoint" in fields:
                entries.append((
                    fields.get("methods") or ("GET",),
                    fields.get("path"),
                    fields.get("auth"),
                    fields.get("endpoint"),
                ))
    return entries


def _collect_instance_methods():
    """扫 v3 全树：{方法名: (相对路径, 是否 classmethod/staticmethod)}。"""
    methods = {}
    for path in sorted(V3_DIR.rglob("*.py")):
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except (SyntaxError, UnicodeDecodeError):
            continue
        for node in ast.walk(tree):
            if not isinstance(node, ast.ClassDef):
                continue
            for item in node.body:
                if not isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                decorators = {
                    d.attr if isinstance(d, ast.Attribute) else getattr(d, "id", "")
                    for d in item.decorator_list
                }
                kind = (
                    "classmethod" if "classmethod" in decorators
                    else "staticmethod" if "staticmethod" in decorators
                    else "instance"
                )
                first_arg = item.args.args[0].arg if item.args.args else None
                methods.setdefault(item.name, []).append(
                    (str(path.relative_to(V3_DIR)), kind, first_arg)
                )
    return methods



# ---------------------------------------------------------------------------
# mock 环境 + 真实模块加载
# ---------------------------------------------------------------------------

_SNAPSHOT_NAMESPACES = ("cloudsubscribex", "app", "fastapi", "apscheduler")
_STATE = {"snapshot": None, "plugin": None, "runtime": None, "registration": None}


def _snapshot_modules():
    snapshot = {}
    for name, module in list(sys.modules.items()):
        if name.split(".")[0] in _SNAPSHOT_NAMESPACES:
            snapshot[name] = (module, dict(vars(module)))
    return snapshot


def _restore_modules(snapshot):
    for name in [
        n for n in list(sys.modules)
        if n.split(".")[0] in _SNAPSHOT_NAMESPACES and n not in snapshot
    ]:
        del sys.modules[name]
    for name, (module, attrs) in snapshot.items():
        if sys.modules.get(name) is not module:
            sys.modules[name] = module
        vars(module).clear()
        vars(module).update(attrs)


def _load_v3_plugin_module():
    """沿用 test_downloader_plugin_1_9_86 的 mock 环境，加载真实 v3 壳。

    注意顺序：``install_app_mocks`` 本身依赖 ``_bind_real_path`` 把占位包
    绑到 ``plugins.v3``（它内部真实加载 ``core/failure.py`` 等 v2 模块）；
    所以置空只能放在 ``install_app_mocks`` 之后、v3 路径注册之前。置空后
    ``load_module`` 里的 ``_ensure_parents`` 不会再把刚注册好的 v3 路径
    绑回 v2（否则 ``from .core.config import ...`` 会载入 v2 配置：新键
    缺失、strm 默认值是旧的）。恢复由 ``_ensure_loaded`` 的 finally 做。
    """
    app_schemas = ensure_package("app.schemas")
    app_schemas.DownloaderTorrent = object
    app_schemas.DownloaderFile = object
    app_schemas.Notification = object

    types_mod = ensure_package("app.schemas.types")

    class _SystemConfigKey:
        Downloaders = "Downloaders"

    types_mod.SystemConfigKey = _SystemConfigKey

    class _TorrentQueryStatus:
        ALL = "all"

    types_mod.TorrentQueryStatus = _TorrentQueryStatus

    class _EventManager:
        def register(self, *args, **kwargs):
            def deco(fn):
                return fn
            return deco

    app_core_event = ensure_package("app.core.event")
    app_core_event.eventmanager = _EventManager()
    app_core_event.Event = object

    class _PluginBase:
        def __init__(self, *args, **kwargs):
            pass

    ensure_package("app.plugins")._PluginBase = _PluginBase

    install_app_mocks(
        "app.core", "app.core.config", "app.api", "app.api.endpoints",
        "app.api.endpoints.plugin",
        "app.db", "app.db.subscribe_oper", "app.helper.mediaserver",
        "app.core.plugin", "app.core.security",
        "app.utils", "app.utils.timer",
        "apscheduler", "apscheduler.schedulers",
        "apscheduler.schedulers.background",
        "apscheduler.triggers", "apscheduler.triggers.cron",
        "apscheduler.triggers.interval", "apscheduler.triggers.date",
        "apscheduler.triggers.combining", "pytz",
        "fastapi",
        "cloudsubscribex", "cloudsubscribex.core", "cloudsubscribex.utils",
        # 阶段 E：通知模板搬进 notify/（旧 utils.notify_template 已删）；
        # 真实模块要 jinja2（oss2-venv 里没有），webhook 还要
        # app.utils.http——与旧桩同款，用桩顶替：DEFAULT_TEMPLATES 取到
        # 的是 MagicMock，** 解包按空映射处理。
        "cloudsubscribex.notify",
        "cloudsubscribex.notify.templates",
        "cloudsubscribex.notify.webhook",
        "cloudsubscribex.downloader.aria2", "cloudsubscribex.core.api",
        "cloudsubscribex.core.hook", "cloudsubscribex.core.legacy_migration",
        "cloudsubscribex.core.media_scope", "cloudsubscribex.core.services",
        "cloudsubscribex.core.storage", "cloudsubscribex.core.retry_policy",
        "cloudsubscribex.core.task_center", "cloudsubscribex.core.subscribe",
        "cloudsubscribex.drive", "cloudsubscribex.drive.scanner",
        "cloudsubscribex.handlers", "cloudsubscribex.search",
        "cloudsubscribex.search_core.scanner", "cloudsubscribex.subscribe",
        "cloudsubscribex.utils.file_parser", "cloudsubscribex.utils.http_client",
        "cloudsubscribex.core.services.upload_quota",
        # v3 壳新增的顶层 import（v2 加载器里没有）：
        "cloudsubscribex.search_core.types",
        "cloudsubscribex.core.downloader_view",
        "cloudsubscribex.core.scheduler",
        "cloudsubscribex.core.config_normalize",
        "cloudsubscribex.core.channels",
    )
    install_core_delegation()
    # runtime.py 用 ``from fastapi.responses import StreamingResponse``：
    # 子模块 import 不走 AutoMockModule 的 __getattr__，必须先注册包。
    ensure_package("fastapi.responses")
    sys.modules["app.core.config"].settings = SimpleNamespace(
        API_TOKEN="test",
        TZ="Asia/Shanghai",
    )
    # 从这里起置空 _bind_real_path（见函数 docstring），再注册 v3 路径。
    plugin_env._bind_real_path = lambda module, parts: None
    # v3 包路径必须在加载 __init__ 之前注册：否则 `from .core.config import ...`
    # 会沿占位包的 v2 __path__ 载入 v2 配置（新键缺失、strm 默认值是旧的）。
    for name, rel in _V3_PACKAGE_PATHS:
        register_package(name, paths=[str(V3_DIR / rel)])
    set_media_type()
    # 无条件注册（不要用 "if absent"）：全量进程里先跑的测试可能已注册
    # 自己的 app.core.metainfo；media_resolve 在加载时绑定这个名字。
    register_module("app.core.metainfo", MetaInfo=_FakeMetaInfo)
    # cloudsubscribex.core.media 有真实 v3 模块，必须加载真实文件——
    # 打裸桩会遮住 media_identity，让后加载的 naming.py 导入失败。
    load_module(
        "cloudsubscribex.core.media",
        "plugins.v3/cloudsubscribex/core/media.py",
    )
    # 全量进程里先跑的旧测试可能把 handlers.sync.naming 留成桩模块；
    # v3 naming 加载时 `from ...library.naming import _TMDB_TAG_RE` 会取到
    # MagicMock。这里先把非 v3 的 naming 驱逐，让真实 v3 模块加载。
    _naming = sys.modules.get("cloudsubscribex.library.naming")
    if _naming is not None and "plugins.v3" not in str(
            getattr(_naming, "__file__", "")):
        sys.modules.pop("cloudsubscribex.library.naming", None)
    # 同理：先跑的测试（如 test_config_whitelist_1_12_20）可能已把 v2 的
    # core/config.py 留在 sys.modules；壳顶层 `from .core.config import ...`
    # 会直接复用它（新键缺失、strm 默认值是旧的），必须先驱逐 v2 配置。
    _config = sys.modules.get("cloudsubscribex.core.config")
    if _config is not None and "plugins.v3" not in str(
            getattr(_config, "__file__", "")):
        sys.modules.pop("cloudsubscribex.core.config", None)
    return load_module(
        "cloudsubscribex", "plugins.v3/cloudsubscribex/__init__.py"
    )


_V3_PACKAGE_PATHS = [
    ("cloudsubscribex.utils", "utils"),
    ("cloudsubscribex.core", "core"),
    ("cloudsubscribex.core.api", "core/api"),
    ("cloudsubscribex.core.services", "core/services"),
    ("cloudsubscribex.transfer_engine", "transfer"),
    ("cloudsubscribex.drive", "drive"),
    ("cloudsubscribex.drive.p115", "drive/p115"),
    ("cloudsubscribex.handlers", "handlers"),
    ("cloudsubscribex.subscribe.engine", "handlers/sync"),
    ("cloudsubscribex.search", "search"),
    # 注意：library / strm 不在这里注册——register_package 会建
    # AutoMockModule 占位包，`from .library import ...` 会取到
    # MagicMock 而不是真实包；只靠父包 __path__=v3 让它正常导入。
]


_AGENT_TOOL_NAMES = [
    "CloudSubscribeStatusTool",
    "CloudSubscribeSyncTool",
    "CloudSubscribeCheckinTool",
    "CloudSubscribeCheckinHistoryTool",
    "CloudSubscribeLinksTool",
    "CloudSubscribeResourceSearchTool",
    "CloudSubscribeResourceSelectTool",
    "CloudSubscribeCacheClearTool",
    "CloudSubscribeConfigUpdateTool",
    "CloudSubscribePerformanceTool",
]


def _ensure_loaded():
    """加载真实壳 + 真实 RuntimeApi / MoviePilotRegistration（只做一次）。"""
    if _STATE["plugin"] is not None:
        return _STATE
    _STATE["snapshot"] = _snapshot_modules()
    # _load_v3_plugin_module 会把 plugin_env._bind_real_path 置空（见该函数
    # 的说明）；这里先存原件，finally 里恢复。
    _orig_bind_real_path = plugin_env._bind_real_path
    try:
        plugin_module = _load_v3_plugin_module()
        # 注意：不要对 "cloudsubscribex" 调 register_package——它会用
        # AutoMockModule 替换掉刚加载的真实壳；直接改 __path__。
        plugin_module.__path__ = [str(V3_DIR)]
        _load_runtime_and_registration()
    finally:
        plugin_env._bind_real_path = _orig_bind_real_path
    _STATE["plugin"] = plugin_module
    return _STATE


def _load_runtime_and_registration():
    """RuntimeApi / MoviePilotRegistration 真实加载（重依赖预先打桩）。"""
    # RuntimeApi 的重依赖预先打桩（只留轻量模块走真实加载）。
    register_module(
        "cloudsubscribex.core.api.page",
        clear_ui_options_cache=lambda: None,
    )
    register_module(
        "cloudsubscribex.core.services.runtime",
        sync_lock=threading.Lock(),
    )
    register_module(
        "cloudsubscribex.core.task_center",
        collect_tasks=lambda *args, **kwargs: [],
    )
    load_module("cloudsubscribex.core.cloud", "plugins.v3/cloudsubscribex/core/cloud.py")
    load_module(
        "cloudsubscribex.core.delegation",
        "plugins.v3/cloudsubscribex/core/delegation.py",
    )
    load_module(
        "cloudsubscribex.core.sync_pause",
        "plugins.v3/cloudsubscribex/core/sync_pause.py",
    )
    _STATE["runtime"] = load_module(
        "cloudsubscribex.core.api.runtime",
        "plugins.v3/cloudsubscribex/core/api/runtime.py",
    )
    # MoviePilotRegistration 的 agent 工具预先打桩。
    register_module(
        "cloudsubscribex.core.agent",
        **{name: type(name, (), {}) for name in _AGENT_TOOL_NAMES},
    )
    # 阶段 E：emby_proxy 已搬进 emby/proxy.py、telemetry 在 telemetry/，
    # 两者顶层都只有标准库 + app.log（uvicorn 是函数内 import），
    # registration.py 直接走真实加载，不再打桩（旧 core.api.emby_proxy 桩已删）。
    _STATE["registration"] = load_module(
        "cloudsubscribex.core.api.registration",
        "plugins.v3/cloudsubscribex/core/api/registration.py",
    )


def setUpModule():
    _ensure_loaded()


def tearDownModule():
    if _STATE["snapshot"] is not None:
        _restore_modules(_STATE["snapshot"])
        _STATE["snapshot"] = None
        _STATE["plugin"] = None
        _STATE["runtime"] = None
        _STATE["registration"] = None


# ---------------------------------------------------------------------------
# 替身
# ---------------------------------------------------------------------------

class _FakeProvider:
    """新驱动 provider 替身：dict 形态的 resolve/list/find（沿用 strm 测试）。"""

    def __init__(self, tree=None):
        # tree: {dir_path: ([subdir names], [(file name, pickcode)])}
        self.tree = tree or {}
        self.dir_ids = {}
        self.calls = []
        cid = 1
        for path in sorted(self.tree):
            self.dir_ids[path] = cid
            cid += 1

    def resolve_directory(self, path, create=False):
        self.calls.append(("resolve", path))
        path = "/" + str(path or "/").strip("/")
        dir_id = self.dir_ids.get(path)
        if dir_id is None:
            if create:
                dir_id = max(self.dir_ids.values(), default=0) + 1
                self.dir_ids[path] = dir_id
                self.tree.setdefault(path, ([], []))
                return {"dir_id": dir_id, "path": path, "created": True, "error": None}
            return {"dir_id": None, "path": path, "created": False,
                    "error": f"目录不存在：{path}"}
        return {"dir_id": dir_id, "path": path, "created": False, "error": None}

    def list_directory(self, dir_id):
        self.calls.append(("list", dir_id))
        path = next((p for p, c in self.dir_ids.items() if c == int(dir_id)), None)
        if path is None:
            return []
        subdirs, files = self.tree.get(path, ([], []))
        items = []
        for name in subdirs:
            child = f"{path.rstrip('/')}/{name}" if path != "/" else f"/{name}"
            items.append({
                "id": self.dir_ids.get(child), "name": name,
                "is_dir": True, "size": 0, "pickcode": "",
            })
        for name, pickcode in files:
            items.append({
                "id": hash((path, name)) % 10 ** 9, "name": name,
                "is_dir": False, "size": 1024,
                "pickcode": pickcode,
                "path": f"{path.rstrip('/')}/{name}",
            })
        return items

    def find_file(self, path, name):
        self.calls.append(("find", path, name))
        _subdirs, files = self.tree.get(path, ([], []))
        for file_name, pickcode in files:
            if file_name == name:
                return {"id": 1, "name": file_name, "is_dir": False,
                        "size": 1024, "pickcode": pickcode,
                        "path": f"{path.rstrip('/')}/{name}"}
        return None

    def delete_files(self, ids):
        self.calls.append(("delete", list(ids)))
        return {"success": True}

    def rename_files(self, source_dir, items):
        self.calls.append(("rename", source_dir, items))
        return {"success": True}

    def move_files(self, items):
        self.calls.append(("move", items))
        return {"success": True}


class _FakeDataStore:
    """私有库替身：断点续扫接口 + runtime_store(dict)。"""

    def __init__(self):
        self.payload = None
        self.stores = {}

    def load_scan_state(self):
        return self.payload

    def save_scan_state(self, payload):
        self.payload = dict(payload)
        return True

    def clear_scan_state(self):
        self.payload = None
        return True

    def runtime_store(self, namespace):
        return self.stores.setdefault(namespace, {})


class _FakeMediaRefresh:
    def __init__(self):
        self.calls = []

    def refresh_media_servers(self, paths, update_type):
        self.calls.append((list(paths), update_type))
        return {"refreshed": len(paths)}


class _FakeTransferService:
    def __init__(self):
        self.bound = []

    def bind_trigger(self, service):
        self.bound.append(service)


def _make_bare_plugin(plugin_module, tmpdir):
    """裸插件实例 + 真实 _init_strm_service/_init_organize_service。"""
    plugin = plugin_module.CloudSubscribeX.__new__(plugin_module.CloudSubscribeX)
    provider = _FakeProvider({
        CLOUD_ROOT: (["电影"], []),
        f"{CLOUD_ROOT}/电影": ([], [("片名.mkv", "pc001")]),
        # 待整理目录放 1 个剧集文件：扫描应分组 1 个（无识别器 → unmatched），
        # phase 走到 ready；空目录会直接 phase=failed（"没有可整理的视频文件"）。
        STAGING_ROOT: ([], [("某某剧.S01E01.mkv", "pc100")]),
    })
    plugin._driver_p115 = provider
    plugin._drive_manager = SimpleNamespace(get_client=lambda name: None)
    plugin._local_resource_path = tmpdir
    plugin._p115_media_path = CLOUD_ROOT
    plugin._video_extensions = (".mkv", ".mp4", ".avi", ".iso")
    plugin._strm_base_url = BASE_URL
    plugin._strm_url_template = None
    plugin._strm_generate_enabled = True
    plugin._strm_increment_enabled = True
    plugin._strm_full_scan_enabled = False
    plugin._strm_full_scan_overwrite = False
    plugin._strm_full_scan_budget = 900
    plugin._strm_increment_budget = 180
    plugin._organize_staging_path = STAGING_ROOT
    plugin._p115_transfer_path = STAGING_ROOT
    plugin._organize_schedule_auto_execute = False
    plugin._organize_schedule_notify = False
    plugin._funnel_phase1_enabled = False
    plugin._funnel_enabled = False
    plugin._sync_handler = SimpleNamespace(
        naming=SimpleNamespace(),
        _recognize_media_once=None,
        _chain=None,
        _CLOUD_MEDIA_ROOT=CLOUD_ROOT,
        media_refresh=_FakeMediaRefresh(),
        suppress_strm_deletion=lambda *args, **kwargs: None,
        _share_transfer=None,
    )
    store = _FakeDataStore()
    plugin._get_data_store = lambda: store
    plugin._init_strm_service()
    if plugin._strm_service is None:
        raise AssertionError("真实 _init_strm_service 未挂上 STRM 服务")
    plugin._init_organize_service()
    if plugin._organize_service is None:
        raise AssertionError("真实 _init_organize_service 未挂上整理服务")
    plugin._transfer_service = _FakeTransferService()
    plugin._bind_organize_trigger()
    return plugin


def _wait_until(predicate, timeout=5.0, interval=0.05):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(interval)
    return predicate()


# ---------------------------------------------------------------------------
# 1. AST 注册表检查（不加载插件）
# ---------------------------------------------------------------------------

class RegistrationAstTests(unittest.TestCase):
    def test_new_endpoints_present_with_bear_auth(self):
        entries = _parse_api_entries()
        by_path = {}
        for methods, path, auth, handler in entries:
            for method in methods:
                by_path[(method, path)] = (auth, handler)
        for method, path, handler in NEW_ENDPOINTS:
            self.assertIn((method, path), by_path, f"缺失新端点 {method} {path}")
            auth, found_handler = by_path[(method, path)]
            self.assertEqual(auth, "bear", f"{method} {path} 应为 bear 鉴权")
            self.assertEqual(found_handler, handler, f"{method} {path} handler 应为 {handler}")

    def test_phase_e_telemetry_endpoint_present_with_bear_auth(self):
        entries = _parse_api_entries()
        by_path = {}
        for methods, path, auth, handler in entries:
            for method in methods:
                by_path[(method, path)] = (auth, handler)
        for method, path, handler in PHASE_E_ENDPOINTS:
            self.assertIn((method, path), by_path, f"缺失阶段 E 端点 {method} {path}")
            auth, found_handler = by_path[(method, path)]
            self.assertEqual(auth, "bear", f"{method} {path} 应为 bear 鉴权")
            self.assertEqual(found_handler, handler, f"{method} {path} handler 应为 {handler}")

    def test_no_duplicate_path_method(self):
        entries = _parse_api_entries()
        seen = {}
        for methods, path, _auth, handler in entries:
            for method in methods:
                key = (method, path)
                self.assertNotIn(key, seen, f"重复端点 {key}：{seen.get(key)} vs {handler}")
                seen[key] = handler

    def test_total_entry_count(self):
        entries = _parse_api_entries()
        self.assertEqual(
            len(entries), EXPECTED_TOTAL_ENTRIES,
            f"注册表应为 {EXPECTED_TOTAL_ENTRIES} 条（99 + 7 + 1 − 36 + 6 + 11 + 6 − 7 + 1 + 1 − 2 + 1 + 1），实得 {len(entries)}",
        )

    def test_every_handler_is_defined(self):
        """注册表里每个 handler 名在 v3 代码里都有定义。"""
        entries = _parse_api_entries()
        methods = _collect_instance_methods()
        missing = []
        for _methods, path, _auth, handler in entries:
            if handler not in methods:
                missing.append((path, handler))
        self.assertEqual(missing, [], f"handler 在 v3 代码里无定义：{missing}")

    def test_new_handlers_are_instance_methods(self):
        """7 个新 handler 全部是实例方法（首参 self，无 @classmethod/@staticmethod）。

        注：全注册表里另有一个既存 @classmethod——``api_vue_start_sync``
       （core/api/sync.py），v2 里同样是 classmethod（v2 sync.py:207），
        是阶段 C 之前就有的形态，不属于本次新增，不在此断言。
        """
        entries = _parse_api_entries()
        methods = _collect_instance_methods()
        by_path = {}
        for methods_tuple, path, _auth, handler in entries:
            for method in methods_tuple:
                by_path[(method, path)] = handler
        for method, path, handler in NEW_ENDPOINTS:
            self.assertEqual(by_path.get((method, path)), handler)
            candidates = methods.get(handler, [])
            self.assertTrue(candidates, f"{handler} 在 v3 代码里无定义")
            self.assertTrue(
                any(kind == "instance" and first_arg == "self"
                    for _f, kind, first_arg in candidates),
                f"{handler} 应为实例方法，实得 {candidates}",
            )
            self.assertFalse(
                all(kind in ("classmethod", "staticmethod")
                    for _f, kind, _a in candidates),
                f"{handler} 不应只有类/静态方法定义",
            )

    def test_new_handlers_are_instance_methods_in_runtime(self):
        """7 个新 handler 全部定义在 RuntimeApi（runtime.py），0 个 @classmethod。"""
        tree = ast.parse((V3_DIR / "core" / "api" / "runtime.py").read_text(encoding="utf-8"))
        found = {}
        for node in ast.walk(tree):
            if not isinstance(node, ast.ClassDef) or node.name != "RuntimeApi":
                continue
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    decorators = {
                        d.attr if isinstance(d, ast.Attribute) else getattr(d, "id", "")
                        for d in item.decorator_list
                    }
                    found[item.name] = decorators
        for _method, _path, handler in NEW_ENDPOINTS:
            self.assertIn(handler, found, f"{handler} 未在 RuntimeApi 中定义")
            self.assertNotIn("classmethod", found[handler], f"{handler} 不应是 @classmethod")
            self.assertNotIn("staticmethod", found[handler], f"{handler} 不应是 @staticmethod")

    def test_shell_organize_strm_methods_are_instance_methods(self):
        """壳上阶段 C 的 organize/strm 方法（__init__.py）同样是实例方法。"""
        shell_methods = [
            "_init_strm_service", "_init_organize_service",
            "_notify_organize_finished", "_bind_organize_trigger",
            "organize_scan", "organize_execute", "organize_status",
            "organize_stop", "organize_history", "organize_cleanup",
            "run_strm_full_scan", "run_strm_increment",
        ]
        found = {}
        for class_name, path in (
            ("CloudSubscribeX", V3_DIR / "__init__.py"),
            ("ServiceInitMixin", V3_DIR / "bootstrap" / "service_init.py"),
        ):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if not isinstance(node, ast.ClassDef) or node.name != class_name:
                    continue
                for item in node.body:
                    if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        decorators = {
                            d.attr if isinstance(d, ast.Attribute) else getattr(d, "id", "")
                            for d in item.decorator_list
                        }
                        found[item.name] = (
                            decorators,
                            item.args.args[0].arg if item.args.args else None,
                        )
        for name in shell_methods:
            self.assertIn(name, found, f"壳方法 {name} 未定义")
            decorators, first_arg = found[name]
            self.assertNotIn("classmethod", decorators, f"{name} 不应是 @classmethod")
            self.assertNotIn("staticmethod", decorators, f"{name} 不应是 @staticmethod")
            self.assertEqual(first_arg, "self", f"{name} 首参应为 self")


# ---------------------------------------------------------------------------
# 5. 配置（真实 core/config.py + AST）
# ---------------------------------------------------------------------------

class ConfigTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config_module = sys.modules["cloudsubscribex.core.config"]

    def test_new_keys_in_ui_defaults_and_whitelist(self):
        defaults = self.config_module.UIConfig.get_default_config()
        for key, expected in NEW_CONFIG_DEFAULTS.items():
            self.assertIn(key, defaults, f"新配置键 {key} 缺失于 UI 默认值")
            self.assertEqual(defaults[key], expected, f"{key} 默认值应为 {expected!r}")
        for key in NEW_CONFIG_DEFAULTS:
            self.assertTrue(
                self.config_module.is_plugin_config_key(key),
                f"新配置键 {key} 应在白名单内",
            )

    def test_strm_defaults_follow_product_doc(self):
        """产品文档 §4.6：增量开、全量关（手动）、生成开。"""
        defaults = self.config_module.UIConfig.get_default_config()
        for key, expected in STRM_DEFAULTS.items():
            self.assertEqual(
                defaults.get(key), expected,
                f"{key} UI 默认值应为 {expected!r}，实得 {defaults.get(key)!r}",
            )

    def test_apply_sync_config_defaults_match_ui(self):
        """P4：_apply_sync_config 经 PluginSettings 读配置，其默认值
        （from_config({})）与 UI 默认值一致（旧坑）。"""
        from cloudsubscribex.bootstrap.settings import PluginSettings

        settings = PluginSettings.from_config({})
        for key, expected in {**NEW_CONFIG_DEFAULTS, **STRM_DEFAULTS}.items():
            self.assertEqual(
                getattr(settings, key), expected,
                f"PluginSettings 里 {key} 默认值应为 {expected!r}，"
                f"实得 {getattr(settings, key)!r}",
            )


# ---------------------------------------------------------------------------
# 4. 壳 _init_*（真实调用）
# ---------------------------------------------------------------------------

class ShellInitTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.plugin = _make_bare_plugin(_STATE["plugin"], self._tmp.name)

    def test_strm_service_is_real_instance(self):
        service = self.plugin._strm_service
        self.assertEqual(type(service).__name__, "StrmService")
        self.assertEqual(type(service).__module__, "cloudsubscribex.strm.service")
        self.assertTrue(service._is_enabled())
        self.assertIsNotNone(service._generator)

    def test_organize_service_is_real_instance_and_strm_first(self):
        service = self.plugin._organize_service
        self.assertEqual(type(service).__name__, "OrganizeService")
        self.assertEqual(type(service).__module__, "cloudsubscribex.library.service")
        # 构造顺序：strm 先、organize 后——organize 拿到的是同一个 STRM 服务。
        self.assertIs(service._strm_service, self.plugin._strm_service)

    def test_bind_trigger_called(self):
        self.assertEqual(len(self.plugin._transfer_service.bound), 1)
        self.assertIs(self.plugin._transfer_service.bound[0], self.plugin._organize_service)

    def test_organize_service_unavailable_when_missing(self):
        plugin = _STATE["plugin"].CloudSubscribeX.__new__(_STATE["plugin"].CloudSubscribeX)
        self.assertEqual(
            plugin.organize_status(),
            {"success": False, "message": "整理服务未就绪"},
        )
        self.assertEqual(
            plugin.run_strm_full_scan(),
            {"success": False, "message": "STRM 服务未就绪"},
        )


# ---------------------------------------------------------------------------
# 2+3. 动态 get_api() 与 handler 调用
# ---------------------------------------------------------------------------

class _SelectiveOwner:
    """假宿主：7 个新 handler 名解析到真实 RuntimeApi，其余返回替身。"""

    def __init__(self, runtime_api):
        self._runtime_api = runtime_api

    def __getattr__(self, name):
        if name in {handler for _m, _p, handler in NEW_ENDPOINTS}:
            return getattr(self._runtime_api, name)
        return lambda *args, **kwargs: {"success": True}


class DynamicApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.runtime_module = _STATE["runtime"]
        cls.registration_module = _STATE["registration"]

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.plugin = _make_bare_plugin(_STATE["plugin"], self._tmp.name)
        self.api = self.runtime_module.RuntimeApi(self.plugin)

    def test_get_api_new_endpoints_are_real_runtime_methods(self):
        owner = _SelectiveOwner(self.api)
        registration = self.registration_module.MoviePilotRegistration(owner)
        entries = registration.get_api()
        self.assertEqual(len(entries), EXPECTED_TOTAL_ENTRIES)
        by_path = {}
        for entry in entries:
            self.assertTrue(callable(entry["endpoint"]), f"{entry['path']} endpoint 不可调用")
            for method in entry["methods"]:
                self.assertNotIn((method, entry["path"]), by_path, f"重复端点 {entry['path']}")
                by_path[(method, entry["path"])] = entry["endpoint"]
        for method, path, handler in NEW_ENDPOINTS:
            endpoint = by_path[(method, path)]
            self.assertIs(
                getattr(endpoint, "__self__", None), self.api,
                f"{method} {path} 应绑定到真实 RuntimeApi 实例",
            )
            self.assertEqual(
                getattr(endpoint, "__name__", None), handler,
                f"{method} {path} 应为 {handler}",
            )

    def test_emby_proxy_routes_moved_to_emby_side(self):
        """P5-6：/emby_proxy/status|restart 改由 emby 侧 EmbyProxyApi 注册，
        不再经 MoviePilotRegistration（断 core→emby 边）；插件根 get_api()
        把两段路由拼起来，注册表总数仍为 90 条。"""
        emby_proxy_module = sys.modules.get("cloudsubscribex.emby.proxy")
        if emby_proxy_module is None:
            # 插件壳真实加载时已从根 import 进 emby.proxy，一般走不到这里。
            emby_proxy_module = load_module(
                "cloudsubscribex.emby.proxy",
                "plugins.v3/cloudsubscribex/emby/proxy.py",
            )
        owner = _SelectiveOwner(self.api)
        emby_api = emby_proxy_module.EmbyProxyApi(owner)
        entries = emby_api.get_api()
        by_key = {
            (method, entry["path"]): entry
            for entry in entries
            for method in entry["methods"]
        }
        self.assertEqual(
            sorted(by_key),
            [("GET", "/emby_proxy/status"), ("POST", "/emby_proxy/restart")],
        )
        for entry in entries:
            self.assertEqual(entry["auth"], "bear")
            self.assertTrue(callable(entry["endpoint"]), f"{entry['path']} endpoint 不可调用")
            self.assertIs(
                getattr(entry["endpoint"], "__self__", None), emby_api,
                f"{entry['path']} 的 endpoint 应是 EmbyProxyApi 的 bound method",
            )
        # 拼起来仍是 91 条：registration 89 条 + emby 侧 2 条。
        registration = self.registration_module.MoviePilotRegistration(owner)
        self.assertEqual(len(registration.get_api()) + len(entries), 98)

    def test_organize_scan_status_stop_history(self):
        result = self.api.api_vue_organize_scan({"source_path": STAGING_ROOT})
        self.assertTrue(result.get("success"), f"扫描应启动：{result}")
        self.assertTrue(result.get("scan_id"))
        self.assertTrue(
            _wait_until(lambda: self.plugin._organize_service.status()["data"]["phase"] in ("ready", "done")),
            "整理扫描应在 5 秒内完成（1 个文件）",
        )
        status = self.api.api_vue_organize_status()
        self.assertTrue(status.get("success"))
        self.assertEqual(status["data"]["phase"], "ready")
        # 1 个剧集文件成组；无识别器 → unmatched，ready 为 0。
        self.assertEqual(status["data"]["stats"]["groups"], 1)
        self.assertEqual(status["data"]["stats"]["ready"], 0)
        self.assertEqual(status["data"]["stats"]["unmatched"], 1)
        history = self.api.api_vue_organize_history()
        self.assertTrue(history.get("success"))
        self.assertIsInstance(history.get("data"), list)
        stopped = self.api.api_vue_organize_stop()
        self.assertTrue(stopped.get("success"))

    def test_organize_execute_without_ready_groups(self):
        result = self.api.api_vue_organize_scan({"source_path": STAGING_ROOT})
        self.assertTrue(result.get("success"))
        self.assertTrue(
            _wait_until(lambda: self.plugin._organize_service.status()["data"]["phase"] in ("ready", "done")),
            "整理扫描应在 5 秒内完成（1 个文件）",
        )
        # 扫出 1 个 unmatched 分组、0 个 ready 分组：执行应返回业务失败而非抛错。
        result = self.api.api_vue_organize_execute({})
        self.assertFalse(result.get("success"))
        self.assertEqual(result.get("message"), "没有可执行的 ready 分组")

    def test_organize_cleanup_empty_dirs(self):
        result = self.api.api_vue_organize_cleanup({"source_path": STAGING_ROOT})
        self.assertTrue(result.get("success"), f"清理应成功：{result}")
        self.assertIn("清理空目录 0 个", result.get("message", ""))

    def test_organize_staging_and_status(self):
        result = self.api.api_vue_organize_staging({"execute": False})
        self.assertTrue(result.get("success"), f"一键整理应启动：{result}")
        self.assertTrue(
            _wait_until(lambda: self.plugin._organize_service.status()["data"]["phase"] in ("ready", "done")),
            "一键整理扫描应在 5 秒内完成（1 个文件）",
        )
        status = self.api.api_vue_organize_staging_status()
        self.assertTrue(status.get("success"))
        self.assertEqual(status["data"]["phase"], "ready")

    def test_strm_full_scan_creates_strm(self):
        result = self.api.api_vue_strm_full_scan({})
        self.assertTrue(result.get("success"), f"全量校准应启动：{result}")
        expected = Path(self._tmp.name) / "电影" / "片名.strm"
        self.assertTrue(
            _wait_until(lambda: expected.is_file()),
            "全量校准应在 5 秒内生成 .strm",
        )
        self.assertIn("pc001", expected.read_text(encoding="utf-8"))

    def test_strm_increment_creates_strm(self):
        expected = Path(self._tmp.name) / "电影" / "片名.strm"
        self.assertFalse(expected.exists())
        result = self.api.api_vue_strm_increment({})
        self.assertTrue(result.get("success"), f"增量补齐应启动：{result}")
        self.assertTrue(
            _wait_until(lambda: expected.is_file()),
            "增量补齐应在 5 秒内生成 .strm（导出失败降级逐目录遍历）",
        )
        self.assertIn("pc001", expected.read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# 6. _maintenance_services（整理定时门禁）
# ---------------------------------------------------------------------------

class MaintenanceServicesTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.plugin = _make_bare_plugin(_STATE["plugin"], self._tmp.name)
        self.registration = _STATE["registration"].MoviePilotRegistration(self.plugin)

    def _ids(self):
        return {
            service["id"]: service
            for service in self.registration._maintenance_services()
        }

    def test_organize_registered_when_enabled(self):
        self.plugin._organize_schedule_enabled = True
        self.plugin._organize_schedule_cron = "0 4 * * *"
        services = self._ids()
        self.assertIn("CloudSubscribe_Organize", services)
        self.assertEqual(
            services["CloudSubscribe_Organize"]["func_kwargs"],
            {"task": "organize"},
        )

    def test_organize_registered_without_funnel(self):
        """阶段 C：整理定时不再以漏斗总闸/阶段 1 为门禁（漏斗关时只跑整理）。"""
        self.plugin._organize_schedule_enabled = True
        self.plugin._organize_schedule_cron = "0 4 * * *"
        self.plugin._funnel_enabled = False
        self.plugin._funnel_phase1_enabled = False
        self.assertIn("CloudSubscribe_Organize", self._ids())

    def test_organize_not_registered_when_disabled(self):
        self.plugin._organize_schedule_enabled = False
        self.plugin._organize_schedule_cron = "0 4 * * *"
        self.assertNotIn("CloudSubscribe_Organize", self._ids())

    def test_organize_registered_with_invalid_cron(self):
        """3.8.0：整理定时由 cron 改间隔，cron 不再参与调度——非法 cron
        也不影响注册（间隔取默认值 24 小时，钳制逻辑见
        test_csx_organize_interval_3_8_0）。"""
        self.plugin._organize_schedule_enabled = True
        self.plugin._organize_schedule_cron = "not-a-cron"
        services = self._ids()
        self.assertIn("CloudSubscribe_Organize", services)

    def test_strm_services_follow_switches(self):
        self.plugin._strm_generate_enabled = True
        self.plugin._strm_full_scan_enabled = True
        self.plugin._strm_increment_enabled = True
        self.plugin._strm_increment_minutes = 10
        services = self._ids()
        self.assertIn("CloudSubscribe_StrmFullScan", services)
        self.assertEqual(
            services["CloudSubscribe_StrmFullScan"]["func_kwargs"],
            {"task": "strm_full_scan"},
        )
        self.assertIn("CloudSubscribe_StrmIncrement", services)
        self.plugin._strm_full_scan_enabled = False
        self.assertNotIn("CloudSubscribe_StrmFullScan", self._ids())


if __name__ == "__main__":
    unittest.main()
