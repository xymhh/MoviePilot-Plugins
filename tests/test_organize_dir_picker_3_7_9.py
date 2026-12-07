"""3.7.9：整理页签目录选择器（工作流 B）锁定测试。

覆盖清单：

* 后端沿用 ``GET /cloud/directories``（不新增端点）：深路径
  ``/Alist/影视/moviepilot/转存/电视剧`` 能列目录、只返回目录、按名排序。
* 结果缓存：同一路径第二次调用不再调驱动（对齐 115STRM
  browse_dir_api 的 120 秒结果缓存）；``refresh=true`` 绕过缓存并刷新。
* 节流不另做：115 控制面调用已走 DriveRateLimiter（最小间隔 1.5 秒），
  本文件只锁定缓存命中不发请求这一半；限速器本身由 3.7.8 锁定测试覆盖。
* 容错：无驱动 / 提供方不存在 / 驱动抛错时返回 ``success=False``，不抛异常。
* P115DirectoryReader：只返回目录、按名排序、深路径一次解析、缓存命中、
  refresh 清缓存。
* 前端字段定义：整理页签仅有的两个目录字段（organize_staging_path、
  funnel_target_dir）均为 ``cloud-directory``（provider 115、空值默认初始
  路径 ``/Alist/影视/moviepilot/转存/``）；配置键与默认值不动；
  ConfigSection 把字段的 directoryDefaultPath 传给选择器；两处
  openDirectoryPicker 用它作空值初始路径；选完回填字段。网盘整理
  （organize.js）本身没有目录字段，不在改动范围。
"""

from __future__ import annotations

import copy
import os
import re
import sys
import unittest
from types import SimpleNamespace

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__))))

from plugin_env import (  # noqa: E402
    ensure_package,
    install_app_mocks,
    load_module,
    register_module,
    register_package,
)

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
V3_DIR = os.path.join(REPO_ROOT, "plugins.v3", "cloudsubscribex")
FRONTEND_DIR = os.path.join(REPO_ROOT, "frontend", "cloudsubscribex", "src")

ORGANIZE_DEFAULT_PATH = "/Alist/影视/moviepilot/转存/"
DEEP_PATH = "/Alist/影视/moviepilot/转存/电视剧"

_STUB_MODULES = (
    "cloudsubscribex.core.config",
    "cloudsubscribex.drive.scanner",
    "cloudsubscribex.search_core.scanner",
    "cloudsubscribex.search_core.types",
    "cloudsubscribex.downloader.download",
)
_SNAPSHOT = {}
_PREVIOUS_TTL_CACHE = None


class _SimpleTTLCache:
    """最小复刻 MoviePilot TTLCache：``set`` 原样存值。

    不能用 plugin_env 的 ``_DictTTLCache`` 桩：它的 ``set`` 是
    ``self[key] = value``，会绕回 ``_PlatformTTLCache.__setitem__`` 再编
    一次码，``set`` → ``get`` 往返后读到的是单层编码形态。全量套件里
    test_cache_json_codec 会先注册 PicklingTTLCache（语义正确）；单文件
    运行时这里补一个语义相同的最小实现，跑完再恢复。
    """

    def __init__(self, region=None, maxsize=None, ttl=None, **kwargs):
        self.region = region
        self.maxsize = maxsize
        self.ttl = ttl
        self._store = {}

    def set(self, key, value, **kwargs):
        self._store[key] = value

    def get(self, key, default=None, **kwargs):
        return self._store.get(key, default)

    def __getitem__(self, key):
        return self._store[key]

    def __setitem__(self, key, value):
        self.set(key, value)

    def __delitem__(self, key):
        del self._store[key]

    def __contains__(self, key):
        return key in self._store

    def delete(self, key, **kwargs):
        self._store.pop(key, None)

    def exists(self, key, **kwargs):
        return key in self._store

    def pop(self, key, default=None, **kwargs):
        return self._store.pop(key, default)

    def items(self):
        return list(self._store.items())

    def clear(self):
        self._store.clear()


def _read(rel_path: str) -> str:
    with open(os.path.join(REPO_ROOT, rel_path), encoding="utf-8") as handle:
        return handle.read()


def _field_block(source: str, key: str) -> str:
    """取 transfer.js 里 key 字段定义到下一个 key 字段定义之间的文本。"""
    start = source.index(f'key: "{key}"')
    following = source.find('key: "', start + 1)
    return source[start:following if following != -1 else len(source)]


class _UIConfigStub:
    """page.py 只在 api_vue_ui_options 里用 UIConfig，本用例打桩。"""

    @staticmethod
    def get_default_config():
        return {}

    @staticmethod
    def normalize_config(config):
        return dict(config or {})


def setUpModule():
    install_app_mocks(
        "app.core", "app.core.config", "app.core.cache",
        "app.utils", "app.utils.string",
    )
    global _PREVIOUS_TTL_CACHE
    _PREVIOUS_TTL_CACHE = sys.modules.get("app.core.cache")
    register_module("app.core.cache", TTLCache=_SimpleTTLCache)
    ensure_package("app.utils.string")

    for name in (
        "cloudsubscribex",
        "cloudsubscribex.core",
        "cloudsubscribex.core.api",
        "cloudsubscribex.drive",
        "cloudsubscribex.drive.p115",
        "cloudsubscribex.utils",
        "cloudsubscribex.downloader",
        "cloudsubscribex.search",
    ):
        rel = name.split(".", 1)[1].replace(".", "/") if "." in name else ""
        register_package(name, paths=[os.path.join(V3_DIR, rel)] if rel else [V3_DIR])

    for name in _STUB_MODULES:
        _SNAPSHOT[name] = sys.modules.get(name)

    # page.py / files.py 的重依赖打桩（只留轻量模块走真实加载）。
    register_module(
        "cloudsubscribex.core.config", UIConfig=_UIConfigStub,
    )
    register_module(
        "cloudsubscribex.drive.scanner", DriverRegistry=object,
    )
    register_module(
        "cloudsubscribex.search_core.scanner", SearchSourceRegistry=object,
    )
    register_module(
        "cloudsubscribex.search_core.types",
        resource_type_aliases=lambda: {},
        resource_type_catalog=lambda: [],
    )
    register_module(
        "cloudsubscribex.downloader.download",
        HttpFileDownloadService=object,
    )

    # 真实轻量模块：能力枚举、委托基类、平台缓存、目录端点、目录读取。
    load_module(
        "cloudsubscribex.core.cloud",
        "plugins.v3/cloudsubscribex/core/cloud.py",
    )
    delegation = load_module(
        "cloudsubscribex.core.delegation",
        "plugins.v3/cloudsubscribex/core/delegation.py",
    )
    sys.modules["cloudsubscribex.core"].OwnerDelegator = delegation.OwnerDelegator
    load_module(
        "cloudsubscribex.utils.cache",
        "plugins.v3/cloudsubscribex/utils/cache.py",
    )
    global PAGE_MODULE, FILES_MODULE, COMMON_MODULE, _PageApi
    PAGE_MODULE = load_module(
        "cloudsubscribex.core.api.page",
        "plugins.v3/cloudsubscribex/core/api/page.py",
    )
    COMMON_MODULE = load_module(
        "cloudsubscribex.drive.common",
        "plugins.v3/cloudsubscribex/drive/common.py",
    )
    FILES_MODULE = load_module(
        "cloudsubscribex.drive.p115.files",
        "plugins.v3/cloudsubscribex/drive/p115/files.py",
    )

    class _PageApiImpl(PAGE_MODULE.PageApi):
        """真实 PageApi + 桩驱动：owner 为 None，属性直接挂实例上。"""

        def __init__(self, drive, registry=None):
            super().__init__(None)
            object.__setattr__(self, "_cloud_drive", drive)
            object.__setattr__(self, "_cloud_drive_registry", registry)

    _PageApi = _PageApiImpl


def tearDownModule():
    for name, previous in _SNAPSHOT.items():
        if previous is None:
            sys.modules.pop(name, None)
        else:
            sys.modules[name] = previous
    if _PREVIOUS_TTL_CACHE is None:
        sys.modules.pop("app.core.cache", None)
    else:
        sys.modules["app.core.cache"] = _PREVIOUS_TTL_CACHE


class _FakeDirectoryService:
    """DIRECTORY_READ 服务替身：记调用、可预设返回、可抛错。"""

    def __init__(self, directories=None, raise_on=None):
        self.directories = list(directories or [])
        self.raise_on = raise_on
        self.list_calls = []
        self.refresh_calls = 0

    def list_directories(self, path):
        self.list_calls.append(path)
        if self.raise_on is not None:
            raise self.raise_on
        return copy.deepcopy(self.directories)

    def refresh_directories(self):
        self.refresh_calls += 1


class _FakeDrive:
    def __init__(self, service=None, supported=True):
        self._service = service
        self._supported = supported

    def supports(self, capability):
        return self._supported

    def require(self, capability):
        return self._service


class _FakeRegistry:
    def __init__(self, drives=None):
        self._drives = dict(drives or {})

    def get(self, key):
        return self._drives[key]


class CloudDirectoriesEndpointTests(unittest.TestCase):
    def setUp(self):
        PAGE_MODULE._CLOUD_DIRECTORIES_CACHE.clear()
        self.service = _FakeDirectoryService(directories=[
            {"id": "3", "name": "综艺", "path": f"{DEEP_PATH}/综艺"},
            {"id": "1", "name": "国产剧", "path": f"{DEEP_PATH}/国产剧"},
            {"id": "2", "name": "美剧", "path": f"{DEEP_PATH}/美剧"},
        ])
        self.api = _PageApi(_FakeDrive(self.service))

    def test_deep_path_lists_directories(self):
        result = self.api.api_vue_cloud_directories(path=DEEP_PATH, provider="115")
        self.assertTrue(result["success"], result)
        self.assertEqual(result["data"]["path"], DEEP_PATH)
        # 端点原样透传服务结果，不重排；按名排序是服务层的契约，
        # 由 P115DirectoryReaderTests / CommonDirectoryServiceSortTests 锁定。
        self.assertEqual(
            [item["name"] for item in result["data"]["directories"]],
            ["综艺", "国产剧", "美剧"],
        )
        self.assertEqual(
            result["data"]["breadcrumbs"][-1],
            {"name": "电视剧", "path": DEEP_PATH},
        )
        self.assertEqual(self.service.list_calls, [DEEP_PATH])

    def test_path_normalization(self):
        result = self.api.api_vue_cloud_directories(
            path="Alist/影视/moviepilot/转存/电视剧/", provider="115",
        )
        self.assertTrue(result["success"], result)
        self.assertEqual(result["data"]["path"], DEEP_PATH)
        self.assertEqual(self.service.list_calls, [DEEP_PATH])

    def test_second_call_served_from_cache(self):
        first = self.api.api_vue_cloud_directories(path=DEEP_PATH, provider="115")
        second = self.api.api_vue_cloud_directories(path=DEEP_PATH, provider="115")
        self.assertEqual(first, second)
        self.assertEqual(self.service.list_calls, [DEEP_PATH])

    def test_refresh_bypasses_cache(self):
        self.api.api_vue_cloud_directories(path=DEEP_PATH, provider="115")
        self.api.api_vue_cloud_directories(
            path=DEEP_PATH, provider="115", refresh=True,
        )
        self.assertEqual(self.service.list_calls, [DEEP_PATH, DEEP_PATH])
        self.assertEqual(self.service.refresh_calls, 1)

    def test_different_paths_cached_separately(self):
        self.api.api_vue_cloud_directories(path="/Alist", provider="115")
        self.api.api_vue_cloud_directories(path=DEEP_PATH, provider="115")
        self.assertEqual(self.service.list_calls, ["/Alist", DEEP_PATH])

    def test_no_drive_returns_error_without_raise(self):
        api = _PageApi(_FakeDrive(service=None, supported=False))
        result = api.api_vue_cloud_directories(path=DEEP_PATH, provider="115")
        self.assertFalse(result["success"])
        self.assertIn("不支持目录浏览", result["message"])
        self.assertEqual(self.service.list_calls, [])

    def test_unknown_provider_returns_error_without_raise(self):
        api = _PageApi(
            _FakeDrive(self.service), registry=_FakeRegistry({}),
        )
        result = api.api_vue_cloud_directories(path=DEEP_PATH, provider="nope")
        self.assertFalse(result["success"])
        self.assertIn("网盘提供方不存在", result["message"])
        self.assertEqual(self.service.list_calls, [])

    def test_service_error_returns_error_without_raise(self):
        failing = _FakeDirectoryService(raise_on=RuntimeError("115 接口 405"))
        api = _PageApi(_FakeDrive(failing))
        result = api.api_vue_cloud_directories(path=DEEP_PATH, provider="115")
        self.assertFalse(result["success"])
        self.assertIn("读取网盘目录失败", result["message"])
        # 失败结果不进缓存：下一次仍会调驱动。
        api.api_vue_cloud_directories(path=DEEP_PATH, provider="115")
        self.assertEqual(failing.list_calls, [DEEP_PATH, DEEP_PATH])


class _FakeP115Manager:
    """P115DirectoryReader 的 manager 替身：直接查询 + 按 cid 列目录。"""

    def __init__(self, dir_ids=None, listings=None):
        self.dir_ids = dict(dir_ids or {})
        self.listings = {str(k): list(v) for k, v in (listings or {}).items()}
        self.resolve_calls = []
        self.list_calls = []
        self.cleared_path_cache = 0

    def get_pid_by_path_checked(self, path):
        self.resolve_calls.append(path)
        if path not in self.dir_ids:
            return False, -1
        return True, self.dir_ids[path]

    def get_pid_by_path(self, path, mkdir=True):
        checked, cid = self.get_pid_by_path_checked(path)
        return cid if checked else -1

    def list_files_by_cid_checked(self, cid):
        self.list_calls.append(str(cid))
        if str(cid) not in self.listings:
            return False, []
        return True, copy.deepcopy(self.listings[str(cid)])

    def clear_path_cache(self):
        self.cleared_path_cache += 1


def _dir_item(cid, name):
    return {"fid": "0", "cid": str(cid), "id": str(cid), "name": name}


def _file_item(fid, name):
    return {"fid": str(fid), "file_id": str(fid), "name": name}


class P115DirectoryReaderTests(unittest.TestCase):
    def setUp(self):
        self.manager = _FakeP115Manager(
            dir_ids={DEEP_PATH: 777},
            listings={
                "777": [
                    _dir_item(3, "综艺"),
                    _file_item(9, "说明.txt"),
                    _dir_item(1, "国产剧"),
                    _dir_item(2, "美剧"),
                ],
            },
        )
        self.reader = FILES_MODULE.P115DirectoryReader(manager=self.manager)

    def test_deep_path_returns_only_directories_sorted(self):
        result = self.reader.list_directories(DEEP_PATH)
        self.assertEqual(
            [item["name"] for item in result],
            ["国产剧", "综艺", "美剧"],
        )
        self.assertEqual(
            [item["path"] for item in result],
            [f"{DEEP_PATH}/国产剧", f"{DEEP_PATH}/综艺", f"{DEEP_PATH}/美剧"],
        )
        self.assertEqual(self.manager.resolve_calls, [DEEP_PATH])
        self.assertEqual(self.manager.list_calls, ["777"])

    def test_second_call_hits_directory_cache(self):
        self.reader.list_directories(DEEP_PATH)
        self.reader.list_directories(DEEP_PATH)
        self.assertEqual(self.manager.list_calls, ["777"])

    def test_refresh_directories_clears_cache(self):
        self.reader.list_directories(DEEP_PATH)
        self.reader.refresh_directories()
        self.reader.list_directories(DEEP_PATH)
        self.assertEqual(self.manager.list_calls, ["777", "777"])
        self.assertEqual(self.manager.cleared_path_cache, 1)

    def test_unresolvable_path_raises(self):
        with self.assertRaises(RuntimeError):
            self.reader.list_directories("/Alist/不存在的目录")


class CommonDirectoryServiceSortTests(unittest.TestCase):
    """通用基类 list_directories 与 115 保持同一契约：只返回目录、按名排序。"""

    def test_base_list_directories_sorted(self):
        service = COMMON_MODULE.CloudDriveFileServiceBase()
        service._list = lambda directory_id: [
            SimpleNamespace(id="3", name="综艺", is_directory=True),
            SimpleNamespace(id="9", name="说明.txt", is_directory=False),
            SimpleNamespace(id="1", name="国产剧", is_directory=True),
            SimpleNamespace(id="2", name="美剧", is_directory=True),
        ]
        service.resolve_directory = lambda path: SimpleNamespace(
            checked=True, directory_id="777",
        )
        result = service.list_directories(DEEP_PATH)
        self.assertEqual(
            [item["name"] for item in result],
            ["国产剧", "综艺", "美剧"],
        )


class OrganizeFieldDefinitionTests(unittest.TestCase):
    """整理页签目录字段定义：两处都走现有 cloud-directory 机制。"""

    def setUp(self):
        self.transfer = _read(
            "frontend/cloudsubscribex/src/config/fields/transfer.js"
        )

    def test_organize_staging_path_is_cloud_directory(self):
        block = _field_block(self.transfer, "organize_staging_path")
        self.assertIn('type: "cloud-directory"', block)
        self.assertIn('driveProvider: "115"', block)
        self.assertIn(
            f'directoryDefaultPath: "{ORGANIZE_DEFAULT_PATH}"', block,
        )
        self.assertIn('placeholder: "/Alist/影视/moviepilot/转存/"', block)
        # 配置键与默认值不动：仍是空值回退 115 转存目录。
        self.assertIn('default: ""', block)

    def test_funnel_target_dir_is_cloud_directory(self):
        # 3.8.0：漏斗已删，funnel_target_dir 不再存在；待整理目录
        # （organize_staging_path）仍是 cloud-directory 选择器。
        self.assertNotIn('key: "funnel_target_dir"', self.transfer)
        block = _field_block(self.transfer, "organize_staging_path")
        self.assertIn('type: "cloud-directory"', block)
        self.assertIn('driveProvider: "115"', block)
        self.assertIn(
            f'directoryDefaultPath: "{ORGANIZE_DEFAULT_PATH}"', block,
        )
        # 该字段 default 为 ""（留空则用后端默认值，见 hint）。
        self.assertIn('default: ""', block)

    def test_no_other_text_directory_field_in_organize_group(self):
        group = self.transfer[self.transfer.index('title: "待整理目录"'):]
        text_fields = re.findall(
            r'key: "([^"]+)",\s*\n\s*label: "([^"]*目录[^"]*)",\s*\n\s*type: "text"',
            group,
        )
        self.assertEqual(text_fields, [])

    def test_organize_section_has_no_directory_field(self):
        organize = _read("frontend/cloudsubscribex/src/config/fields/organize.js")
        self.assertNotIn('type: "text"', organize)
        self.assertNotIn("cloud-directory", organize)


class DirectoryPickerWiringTests(unittest.TestCase):
    """选择器接线：ConfigSection 传参、两处 picker 初始路径、选完回填。"""

    def test_config_section_passes_default_path(self):
        section = _read(
            "frontend/cloudsubscribex/src/components/config/ConfigSection.vue"
        )
        # 3.9.8：目录字段是原生 input + .btn 按钮（缩进比旧 v-text-field
        # 分支浅 8 格），5 个实参与旧版一致（key / driveProvider /
        # 是否本地目录 / directoryDefaultPath）。
        self.assertIn(
            "@click=\"emit(\n"
            "                    'browse-directory',\n"
            "                    field.key,\n"
            "                    field.driveProvider,\n"
            "                    field.type === 'local-directory',\n"
            "                    field.directoryDefaultPath,\n"
            "                  )\"",
            section,
        )

    def test_workbench_picker_uses_default_path_and_writes_back(self):
        workbench = _read(
            "frontend/cloudsubscribex/src/components/PluginWorkbench.vue"
        )
        self.assertIn(
            "function openDirectoryPicker(fieldKey, provider, isLocal = false, "
            'defaultPath = "/")',
            workbench,
        )
        self.assertIn(
            'directoryInitialPath.value = String(tabConfig[fieldKey] || defaultPath || "/").trim() || "/"',
            workbench,
        )
        self.assertIn(
            "if (directoryField.value) tabConfig[directoryField.value] = path",
            workbench,
        )

    def test_config_picker_uses_default_path_and_writes_back(self):
        config = _read("frontend/cloudsubscribex/src/components/Config.vue")
        self.assertIn(
            "function openDirectoryPicker(fieldKey, provider, isLocal = false, "
            'defaultPath = "/")',
            config,
        )
        self.assertIn(
            'directoryInitialPath.value = String(config[fieldKey] || defaultPath || "/").trim() || "/"',
            config,
        )
        self.assertIn(
            "if (directoryField.value) config[directoryField.value] = path",
            config,
        )

    def test_directory_dialog_stacks_on_narrow_screens(self):
        dialog = _read(
            "frontend/cloudsubscribex/src/components/dialogs/DirectoryDialog.vue"
        )
        self.assertIn("@media (max-width: 600px)", dialog)
        self.assertIn("flex-direction: column", dialog)


if __name__ == "__main__":
    unittest.main()
