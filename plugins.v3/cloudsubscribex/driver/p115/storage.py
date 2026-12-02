# storage.py —— MP 存储适配器：把 115 驱动包装成 MP 存储接口。
"""MP 存储适配器（存储名 ``115网盘Plus``，与 P115DiskX 对齐）。

``P115Storage`` 实现 MP ``get_module`` 声明的 17 个存储方法，签名照
P115DiskX 的 ``get_module`` 列表来：

- ``storage_manage`` / ``list_files`` / ``any_files`` /
  ``download_file`` / ``upload_file`` / ``delete_file`` /
  ``rename_file`` / ``get_file_item`` / ``get_file_item_strict`` /
  ``get_parent_item`` / ``snapshot_storage`` / ``storage_usage`` /
  ``support_transtype`` / ``create_folder`` / ``get_folder`` /
  ``exists`` / ``get_item``，再加 ``clear_cache``。
- ``move`` / ``copy`` 不进 ``get_module``：它们挂在驱动 API 对象
  （本类实例）上，由插件壳经 ``storage_oper_selection`` 交 MP 核心，
  与 P115DiskX 的做法一致；``support_transtype`` 声明
  ``{"move": "移动", "copy": "复制"}``。

本文件不 import 业务模块（core/handlers/drive）；MP 的
``FileItem`` / ``StorageUsage`` / ``StorageBase`` 惰性导入，MP 进程外
（如单测）用同名字段的轻量替身，保证模块可独立加载。
``download_file`` 用标准库 ``urllib`` 分块写，失败删残文件。
``snapshot_storage``：``max_depth=5``，用 ``last_snapshot_time`` +
目录 ``modify_time`` 做增量跳过，用 ``previous_snapshot`` 对账已删文件。
"""

from __future__ import annotations

import logging
import threading
import time
import urllib.request
from pathlib import Path, PurePosixPath
from typing import Any, Callable, ClassVar, Dict, List, Optional, Tuple

from .cache import IdPathCache, ItemIdCache, Sha1Cache
from .retry import guarded_call

logger = logging.getLogger(__name__)

#: MP 存储名（沿用 P115DiskX，便于 MP 整理链复用）。
DISK_NAME = "115网盘Plus"
#: 快照最大递归深度。
SNAPSHOT_MAX_DEPTH = 5
#: 移动/复制后轮询确认：最多次数与间隔（秒）。
FIND_NEW_ATTEMPTS = 8
FIND_NEW_INTERVAL = 0.5
#: 下载分块大小（10MB，与 P115DiskX 同款）。
DOWNLOAD_CHUNK_SIZE = 10 * 1024 * 1024

__all__ = ["P115Storage", "DISK_NAME", "StorageQueryError"]


# -- MP 类型：进程内用真实类型，进程外用轻量替身 --

try:
    from app.modules.filemanager.storages import StorageBase as _StorageBase
except Exception:  # noqa: BLE001 - MP 进程外（单测/独立验证）无 app 包
    _StorageBase = object

try:
    from app.schemas.file import FileItem as _FileItem, StorageUsage as _StorageUsage
except Exception:  # noqa: BLE001
    _FileItem = None
    _StorageUsage = None

try:
    from app.schemas.exception import StorageQueryError
except Exception:  # noqa: BLE001 - MP 进程外（单测）无 app 包
    class StorageQueryError(RuntimeError):
        """MP 进程外替身：与 app.schemas.exception.StorageQueryError 同名同义。

        严格查询状态无法确认时抛它（MP 会安全跳过本次整理）；MP 进程内
        用上面导入的真实类。app.schemas.exception 不 import 本模块，
        无循环 import。
        """


def _make_file_item(**fields: Any) -> Any:
    """造 FileItem：MP 进程内用真实模型，否则用同名字段的替身对象。"""
    if _FileItem is not None:
        try:
            return _FileItem(**fields)
        except Exception:  # noqa: BLE001 - 字段差异时退回替身
            pass

    class _FallbackFileItem:
        def __init__(self, **kw: Any):
            self.storage = kw.get("storage")
            self.fileid = kw.get("fileid")
            self.parent_fileid = kw.get("parent_fileid")
            self.name = kw.get("name")
            self.basename = kw.get("basename")
            self.extension = kw.get("extension")
            self.type = kw.get("type")
            self.path = kw.get("path")
            self.size = kw.get("size")
            self.modify_time = kw.get("modify_time")
            self.pickcode = kw.get("pickcode")

        def model_dump(self, exclude: Any = None) -> Dict[str, Any]:
            data = dict(self.__dict__)
            for key in exclude or set():
                data.pop(key, None)
            return data

        def __repr__(self) -> str:  # pragma: no cover - 调试用
            return f"FileItem({self.storage}:{self.path})"

    return _FallbackFileItem(**fields)


def _make_storage_usage(total: int, available: int) -> Any:
    if _StorageUsage is not None:
        try:
            return _StorageUsage(total=total, available=available)
        except Exception:  # noqa: BLE001
            pass

    class _FallbackStorageUsage:
        def __init__(self, total: int, available: int):
            self.total = total
            self.available = available

        def model_dump(self) -> Dict[str, Any]:
            return {"total": self.total, "available": self.available}

    return _FallbackStorageUsage(total, available)


def _check_response(resp: Any) -> None:
    if isinstance(resp, dict) and not resp.get("state", True):
        raise RuntimeError(f"115 接口返回失败：{resp.get('error') or resp}")


def _normalize_raw_item(raw: Dict[str, Any]) -> Dict[str, Any]:
    """把 115 条目归一化为 {id, name, is_dir, size, parent_id,
    ctime, pickcode}。

    两种输入都认：``p115client.tool.attr.normalize_attr`` 后的长键
    （id/name/is_dir/size/parent_id/ctime/pickcode），以及 fs_files
    的原始短键（fid 或 cid / n / s / pc / pt / pid）。短键时目录与
    文件的区分：有 ``fid`` 即文件，有 ``cid`` 即目录，都没有时按
    有无大小启发式判断。
    """
    if not isinstance(raw, dict):
        return {}
    if "id" in raw or "is_dir" in raw:
        return {
            "id": int(raw["id"]) if raw.get("id") is not None else 0,
            "name": str(raw.get("name") or ""),
            "is_dir": bool(raw.get("is_dir")),
            "size": raw.get("size"),
            "parent_id": raw.get("parent_id") or raw.get("pid"),
            "ctime": raw.get("ctime") or raw.get("pt") or raw.get("te"),
            "pickcode": raw.get("pickcode") or raw.get("pc"),
        }
    name = str(raw.get("n") or raw.get("name") or "")
    file_id = raw.get("fid") or raw.get("cid") or raw.get("id")
    if "fid" in raw:
        is_dir = False
    elif "cid" in raw:
        is_dir = True
    else:
        is_dir = raw.get("s") is None and raw.get("size") is None
    return {
        "id": int(file_id) if file_id is not None else 0,
        "name": name,
        "is_dir": is_dir,
        "size": raw.get("s") if raw.get("s") is not None else raw.get("size"),
        "parent_id": raw.get("pid") or raw.get("parent_id"),
        "ctime": raw.get("pt") or raw.get("te") or raw.get("ctime"),
        "pickcode": raw.get("pc") or raw.get("pickcode"),
    }


def _normalize_path(path: Any) -> str:
    text = str(path or "").strip().replace("\\", "/")
    if not text.startswith("/"):
        text = "/" + text
    return text


def _split_parent(path: str) -> Tuple[str, str]:
    path = _normalize_path(path)
    if path == "/":
        return "/", ""
    parent, _, name = path.rstrip("/").rpartition("/")
    return parent or "/", name


class _U115PlusSchema:
    """鸭子类型存储 schema：MP 只读 ``.value`` 做匹配。

    MP 的 ``StorageSchema`` 是固定枚举，没有 ``u115plus`` 成员（已删
    的旧 CS 版适配器同款做法，见 git 历史 drive/p115/storage.py @
    2d82dbc 的 ``_U115CSSchema``）。value 取 ``"u115plus"`` 而不用
    ``StorageSchema.U115``：Plus 与系统 115 网盘是两个 115 账号
    （Plus 用插件自己的 Cookie），``get_config()`` 按 value 查
    StorageHelper，取 U115 会错读系统 115 的配置；取自有 id 则只会
    读到 Plus 自己的记录（没有时返回 None，不串号）。
    """

    value = "u115plus"
    name = "U115Plus"

    def __repr__(self) -> str:  # pragma: no cover - 调试用
        return "U115Plus"


class P115Storage(_StorageBase):  # type: ignore[misc]
    """115 网盘 MP 存储适配器。

    构造即注入依赖（``P115Driver`` 组装；单测可传替身）：``client`` 为
    p115client 客户端；``upload_service`` 为 ``UploadService``（供
    ``upload_file`` 用）；缓存与限流器来自基础层。未注入 ``client`` 时
    所有方法返回失败值（``get_file_item_strict`` 除外：无法确认状态时
    抛错，MP 会安全跳过本次整理，而不是把“查不出来”当成“不存在”）。
    全部方法都是实例方法。同时实现 MP ``StorageBase`` 的 16 个抽象方法
    （MP 核心整理链直接调实例上的方法，不走 ``get_module`` 方法表）。
    """

    # MP StorageBase 的 ClassVar，无默认值：不声明则整理链一碰就报
    # 'P115Storage' object has no attribute 'schema'（3.1.9 真机事故：
    # 宝珠 E21–E26 与吞噬星空 E252 在 __resolve_overwrite 调
    # get_item_strict 时全灭）。枚举里没有 u115plus，见 _U115PlusSchema。
    schema = _U115PlusSchema()  # type: ignore[assignment]
    # MP 整理链同存储内移动/复制前调 is_support_transtype 查它；基类
    # 默认 {} 会让 115→115 的整理报“不支持 move 整理方式”。与
    # get_module 的 support_transtype 返回一致。
    transtype: ClassVar[dict[str, str]] = {"move": "移动", "copy": "复制"}

    @property
    def snapshot_check_folder_modtime(self) -> bool:
        # 115 子项变化不保证更新祖先目录时间，快照必须继续遍历子目录
        #（与 MP 自带 u115 相同）。
        return False

    def __init__(
        self,
        client: Any = None,
        disk_name: str = DISK_NAME,
        id_cache: Optional[IdPathCache] = None,
        item_cache: Optional[ItemIdCache] = None,
        sha1_cache: Optional[Sha1Cache] = None,
        rate_limiter: Any = None,
        breaker: Any = None,
        upload_service: Any = None,
        download_user_agent: str = "Mozilla/5.0",
    ) -> None:
        super().__init__()
        self.client = client
        self.disk_name = disk_name or DISK_NAME
        self.id_cache = id_cache or IdPathCache()
        self.item_cache = item_cache or ItemIdCache()
        self.sha1_cache = sha1_cache or Sha1Cache()
        self.rate_limiter = rate_limiter
        #: 上传熔断器（与上传/写操作共用；无则写操作只 pacing + 429 重试）。
        self.breaker = breaker
        self.upload_service = upload_service
        self.download_user_agent = download_user_agent
        self._folder_lock = threading.RLock()
        self._storage_chain_fallback = True

    # -- 内部工具 --

    def _paced_call(self, func: Callable, *args: Any, **kwargs: Any) -> Any:  # noqa: F821
        limiter = self.rate_limiter
        if limiter is not None:
            acquire = getattr(limiter, "acquire", None)
            if callable(acquire):
                acquire()
        return func(*args, **kwargs)

    def _guarded_call(self, func: Callable, *args: Any, **kwargs: Any) -> Any:
        """写操作统一调用门：熔断检查 → ``_paced_call`` → 429 按表退避
        重试 → 熔断记账（#46，见 ``retry.guarded_call``）。

        MP 核心侧的移动/复制/删除/改名/建目录（``move`` / ``copy`` /
        ``delete_file`` / ``rename_file`` / ``create_folder`` /
        ``get_folder``）全部走这里，不再只有 pacing。
        """
        return guarded_call(self.breaker, self._paced_call, func, *args, **kwargs)

    def _is_mine(self, storage: Any) -> bool:
        return str(storage or "") == self.disk_name

    def _check_storage(self, storage: Any) -> bool:
        if not self._is_mine(storage):
            return False
        return True

    def get_module(self) -> Dict[str, Any]:
        """MP get_module 声明：17 个存储方法（move/copy 不在其中）。"""
        return {
            "storage_manage": self.storage_manage,
            "list_files": self.list_files,
            "any_files": self.any_files,
            "download_file": self.download_file,
            "upload_file": self.upload_file,
            "delete_file": self.delete_file,
            "rename_file": self.rename_file,
            "get_file_item": self.get_file_item,
            "get_file_item_strict": self.get_file_item_strict,
            "get_parent_item": self.get_parent_item,
            "snapshot_storage": self.snapshot_storage,
            "storage_usage": self.storage_usage,
            "support_transtype": self.support_transtype,
            "create_folder": self.create_folder,
            "get_folder": self.get_folder,
            "exists": self.exists,
            "get_item": self.get_item,
        }

    def _to_file_item(self, raw: Dict[str, Any], parent_path: str) -> Any:
        """归一化条目 → FileItem（同时写目录 ID 与文件详情缓存）。"""
        item = _normalize_raw_item(raw)
        if not item.get("id") or not item.get("name"):
            return None
        is_dir = bool(item["is_dir"])
        if is_dir:
            file_path = f"{parent_path.rstrip('/')}/{item['name']}/"
            if parent_path == "/":
                file_path = f"/{item['name']}/"
        else:
            file_path = f"{parent_path.rstrip('/')}/{item['name']}"
            if parent_path == "/":
                file_path = f"/{item['name']}"
        self.id_cache.add_cache(id=int(item["id"]), directory=file_path.rstrip("/") or "/")
        self.item_cache.add_cache(id=int(item["id"]), item={
            "path": file_path,
            "id": int(item["id"]),
            "size": item.get("size"),
            "modify_time": item.get("ctime"),
            "pickcode": item.get("pickcode"),
            "is_dir": is_dir,
        })
        return _make_file_item(
            storage=self.disk_name,
            fileid=str(item["id"]),
            parent_fileid=str(item["parent_id"]) if item.get("parent_id") else None,
            name=item["name"],
            basename=Path(item["name"]).stem,
            extension=Path(item["name"]).suffix[1:] if not is_dir else None,
            type="dir" if is_dir else "file",
            path=file_path,
            size=item.get("size") if not is_dir else None,
            modify_time=item.get("ctime"),
            pickcode=item.get("pickcode"),
        )

    def _list_dir_raw(self, dir_id: int) -> Optional[List[Dict[str, Any]]]:
        """列一个目录的原始条目（分页拉全）。

        优先用 ``p115client.tool.fs_files.fs_files_iter``（P115DiskX 同款，
        自带分页与冷却）；拿不到时退回 ``client.fs_files`` 单页调用。
        每页条目先过 ``p115client.tool.attr.normalize_attr``（P115DiskX
        同款），归一化失败时保留原始条目，由 ``_to_file_item`` 再认短键。
        两路各 pacing 一次：``fs_files_iter`` 自带 ``cooldown=1.5``；
        回退的单页 ``fs_files`` 走 ``_paced_call``（#46）。
        """
        try:
            from p115client.tool.fs_files import fs_files_iter
        except ImportError:
            fs_files_iter = None
        try:
            from p115client.tool.attr import normalize_attr
        except ImportError:
            normalize_attr = None
        items: List[Dict[str, Any]] = []
        if fs_files_iter is not None:
            for page in fs_files_iter(self.client, dir_id, cooldown=1.5):
                for raw in page.get("data", []) or []:
                    if normalize_attr is not None:
                        try:
                            raw = normalize_attr(raw)
                        except Exception:  # noqa: BLE001 - 归一化失败保留原始条目
                            pass
                    items.append(raw)
            return items
        resp = self._paced_call(
            self.client.fs_files, {"cid": int(dir_id), "limit": 1150, "show_dir": 1}
        )
        _check_response(resp)
        data = resp.get("data") if isinstance(resp, dict) else None
        if isinstance(data, list):
            return list(data)
        return []

    def _list_dir(self, fileitem: Any) -> Optional[List[Any]]:
        """列目录 → FileItem 列表（文件项本身是文件时返回 [自身详情]）。"""
        if getattr(fileitem, "type", None) == "file":
            detail = self.detail(fileitem)
            return [detail] if detail else []
        path = _normalize_path(getattr(fileitem, "path", "/"))
        if path == "/":
            dir_id = 0
        else:
            dir_id = getattr(fileitem, "fileid", None)
            if not dir_id:
                dir_id = self.get_pid_by_path(Path(path))
            if dir_id in (None, -1):
                return None
        try:
            raw_items = self._list_dir_raw(int(dir_id))
        except Exception as error:  # noqa: BLE001
            logger.warning("列目录失败：%s - %s", path, error)
            return None
        if raw_items is None:
            return None
        return [
            item for item in
            (self._to_file_item(raw, path) for raw in raw_items)
            if item is not None
        ]

    def get_pid_by_path(self, path: Any) -> int:
        """通过路径取目录 ID：缓存命中直接返回，否则调 fs_dir_getid。

        返回 -1 表示目录不存在（P115DiskX 同款约定）。
        """
        path_str = _normalize_path(path)
        if path_str == "/":
            return 0
        cached = self.id_cache.get_id_by_dir(path_str)
        if cached:
            return int(cached)
        if self.client is None:
            return -1
        try:
            resp = self._paced_call(self.client.fs_dir_getid, path_str)
            _check_response(resp)
            data = resp.get("data") if isinstance(resp, dict) else None
            pid = None
            if isinstance(data, dict):
                pid = data.get("cid") or data.get("id") or data.get("file_id")
            if pid is None and isinstance(resp, dict):
                pid = resp.get("cid") or resp.get("id")
            if pid is None:
                return -1
            pid = int(pid)
            self.id_cache.add_cache(id=pid, directory=path_str)
            return pid
        except Exception as error:  # noqa: BLE001
            logger.debug("解析目录 ID 失败：%s - %s", path_str, error)
            return -1

    def detail(self, fileitem: Any) -> Optional[Any]:
        """取文件详情（先查 ItemIdCache，再列父目录匹配）。"""
        fileid = getattr(fileitem, "fileid", None)
        if fileid:
            try:
                cached = self.item_cache.get_item(int(fileid))
            except Exception:  # noqa: BLE001
                cached = None
            if cached:
                parent, _ = _split_parent(str(cached.get("path") or ""))
                return _make_file_item(
                    storage=self.disk_name,
                    fileid=str(cached.get("id") or fileid),
                    parent_fileid=None,
                    name=Path(str(cached.get("path") or "")).name,
                    basename=Path(str(cached.get("path") or "")).stem,
                    extension=None,
                    type="dir" if cached.get("is_dir") else "file",
                    path=str(cached.get("path") or ""),
                    size=cached.get("size"),
                    modify_time=cached.get("modify_time"),
                    pickcode=cached.get("pickcode"),
                )
        return self.get_item(Path(str(getattr(fileitem, "path", "/"))))

    # -- MP 存储接口（get_module 的 17 个方法）--

    def storage_manage(
        self, storage: str, action: str, **params: Any
    ) -> Optional[Dict[str, Any]]:
        """MP V3 统一存储管理动作；存储不匹配返回 None。"""
        if not self._check_storage(storage):
            return None
        if action in {"save_config", "reset_config"}:
            return {"success": True, "message": "", "data": None}
        if action == "support_transtype":
            return {"success": True, "message": "",
                    "data": {"transtype": {"move": "移动", "copy": "复制"}}}
        if action == "usage":
            if self.client is None:
                return {"success": False, "message": "插件未启用或未初始化",
                        "data": None}
            usage = self.storage_usage(storage)
            if usage is None:
                return {"success": False,
                        "message": "无法获取 115 存储容量，请检查 Cookie 是否有效并重新登录",
                        "data": None}
            data = usage.model_dump() if hasattr(usage, "model_dump") else {
                "total": getattr(usage, "total", None),
                "available": getattr(usage, "available", None),
            }
            return {"success": True, "message": "", "data": data}
        return {"success": False,
                "message": f"{self.disk_name} 不支持 {action}", "data": None}

    def list_files(
        self, fileitem: Any, recursion: bool = False
    ) -> Optional[List[Any]]:
        """列目录；recursion 时迭代递归列出全部子项。"""
        if getattr(fileitem, "storage", None) != self.disk_name or self.client is None:
            return None
        if not recursion:
            return self._list_dir(fileitem)
        result: List[Any] = []
        stack = [fileitem]
        while stack:
            current = stack.pop()
            children = self._list_dir(current)
            if children is None:
                return None
            for child in children:
                result.append(child)
                if getattr(child, "type", None) == "dir":
                    stack.append(child)
        return result

    def any_files(
        self, fileitem: Any, extensions: Optional[List[str]] = None
    ) -> Optional[bool]:
        """目录下是否存在指定扩展名的任意文件（None = 任意文件）。"""
        if getattr(fileitem, "storage", None) != self.disk_name or self.client is None:
            return None

        def _any(item: Any) -> Optional[bool]:
            children = self._list_dir(item)
            if children is None:
                return None
            if not extensions and children:
                return True
            for child in children:
                if (
                    getattr(child, "type", None) == "file"
                    and getattr(child, "extension", None)
                    and f".{str(child.extension).lower()}" in [
                        e.lower() if e.startswith(".") else f".{e.lower()}"
                        for e in (extensions or [])
                    ]
                ):
                    return True
                if getattr(child, "type", None) == "dir":
                    found = _any(child)
                    if found is None:
                        return None
                    if found:
                        return True
            return False

        return _any(fileitem)

    def create_folder(self, fileitem: Any, name: str) -> Optional[Any]:
        """在父目录下建目录（fs_mkdir，payload {"cname", "pid"}）。"""
        if getattr(fileitem, "storage", None) != self.disk_name or self.client is None:
            return None
        try:
            new_path = Path(str(getattr(fileitem, "path", "/"))) / name
            parent_id = self.get_pid_by_path(Path(str(getattr(fileitem, "path", "/"))))
            if parent_id == -1:
                logger.error("创建目录失败：父目录不存在：%s", new_path)
                return None
            resp = self._guarded_call(
                self.client.fs_mkdir, {"cname": name, "pid": parent_id}
            )
            _check_response(resp)
            data = resp.get("cid", resp.get("file_id")) if isinstance(resp, dict) else None
            if not data:
                logger.error("创建目录失败：响应缺少目录 ID：%s", new_path)
                return None
            self.id_cache.add_cache(id=int(data), directory=new_path.as_posix())
            modify_time = int(time.time())
            pickcode = None
            try:
                pickcode = self._paced_call(self.client.to_pickcode, int(data))
            except Exception:  # noqa: BLE001
                pickcode = None
            self.item_cache.add_cache(id=int(data), item={
                "path": new_path.as_posix(), "id": int(data), "size": None,
                "modify_time": modify_time, "pickcode": pickcode, "is_dir": True,
            })
            return _make_file_item(
                storage=self.disk_name, fileid=str(data),
                path=new_path.as_posix() + "/", name=name, basename=name,
                type="dir", modify_time=modify_time, pickcode=pickcode,
            )
        except Exception as error:  # noqa: BLE001
            logger.error("创建目录失败：%s - %s", name, error)
            return None

    def get_folder(self, storage_or_path: Any, path: Any = None) -> Optional[Any]:
        """取目录，不存在时递归创建（fs_makedirs）。

        兼容两种调用：StorageBase 接口 ``get_folder(path)``（MP 整理链
        用，transhandler 直接传一个路径）与 get_module 方法表
        ``get_folder(storage, path)``（P115DiskX 旧约定，首参是存储名）。
        3.1.9 之前这里只认 (storage, path)，整理链调
        get_folder(parent) 会报 TypeError 缺 path 参数——schema 修好
        后下一个就会撞上它。
        """
        if path is None:
            storage, path_arg = self.disk_name, storage_or_path
        else:
            storage, path_arg = storage_or_path, path
        if not self._check_storage(storage) or self.client is None:
            return None
        with self._folder_lock:
            path_str = _normalize_path(path_arg)
            if path_str == "/":
                return _make_file_item(
                    storage=self.disk_name, fileid="0", path="/", name="",
                    basename="", type="dir",
                )
            pid = self.get_pid_by_path(Path(path_str))
            if pid != -1:
                item = self.get_item(Path(path_str))
                if item is not None:
                    return item
            try:
                resp = self._guarded_call(self.client.fs_makedirs, path_str, pid=0)
                _check_response(resp)
            except Exception as error:  # noqa: BLE001
                logger.error("创建目录失败：%s - %s", path_str, error)
                return None
            self.id_cache.remove(directory=path_str)
            return self.get_item(Path(path_str))

    def get_item(self, fileitem: Any) -> Optional[Any]:
        """按 FileItem 查目录或文件（MP 的 get_item 入参是 FileItem）。

        兼容两种调用：入参为 FileItem 时按其 path 查询；入参为路径时
        同 ``get_file_item``。
        """
        if isinstance(fileitem, (str, Path)):
            return self.get_file_item(storage=self.disk_name, path=Path(fileitem))
        if getattr(fileitem, "storage", None) != self.disk_name:
            return None
        return self.get_file_item(
            storage=self.disk_name, path=Path(str(getattr(fileitem, "path", "/")))
        )

    def get_file_item(self, storage: str, path: Any) -> Optional[Any]:
        """根据路径取文件项（存储不匹配或不存在返回 None）。"""
        if not self._check_storage(storage) or self.client is None:
            return None
        path_str = _normalize_path(path)
        if path_str == "/":
            return _make_file_item(
                storage=self.disk_name, fileid="0", path="/", name="",
                basename="", type="dir",
            )
        # 先查文件详情缓存。
        cached_id = self.id_cache.get_id_by_dir(path_str)
        if cached_id:
            try:
                cached = self.item_cache.get_item(int(cached_id))
            except Exception:  # noqa: BLE001
                cached = None
            if cached:
                return _make_file_item(
                    storage=self.disk_name,
                    fileid=str(cached.get("id") or cached_id),
                    name=Path(str(cached.get("path") or path_str)).name,
                    basename=Path(str(cached.get("path") or path_str)).stem,
                    type="dir" if cached.get("is_dir") else "file",
                    path=str(cached.get("path") or path_str),
                    size=cached.get("size"),
                    modify_time=cached.get("modify_time"),
                    pickcode=cached.get("pickcode"),
                )
        # 列父目录，按名匹配。
        parent, name = _split_parent(path_str)
        if parent == path_str:
            return None
        parent_item = _make_file_item(
            storage=self.disk_name, fileid=None, path=parent + "/",
            name=Path(parent).name, basename=Path(parent).stem, type="dir",
        )
        parent_pid = self.get_pid_by_path(Path(parent))
        if parent_pid != -1:
            parent_item = _make_file_item(
                storage=self.disk_name, fileid=str(parent_pid),
                path=parent + "/", name=Path(parent).name,
                basename=Path(parent).stem, type="dir",
            )
        children = self._list_dir(parent_item)
        if children is None:
            return None
        for child in children:
            if getattr(child, "name", None) == name:
                return child
        return None

    def get_file_item_strict(self, storage: str, path: Any) -> Optional[Any]:
        """严格查询回执：确认存在/不存在才返回，无法确认时抛错。

        MP 的覆盖保护要求区分“不存在”和“查不出来”：状态无法确认时必须
        抛错（MP 会安全跳过本次整理），返回 None 会被当成“确认不存在”
        去覆盖。宿主不支持 FileItemQueryResult 时同样抛错。
        """
        if not self._check_storage(storage):
            return None
        if self.client is None:
            raise StorageQueryError("存储尚未初始化，无法确认文件是否存在")
        try:
            from app.schemas.file import FileItemQueryResult
        except Exception as error:  # noqa: BLE001
            raise StorageQueryError("当前宿主不支持严格查询回执") from error
        item = self.get_file_item(storage=storage, path=path)
        return FileItemQueryResult(item=item)

    def get_item_strict(self, path: Any) -> Optional[Any]:
        """严格查询路径（StorageBase 接口）：确认存在/不存在才返回。

        MP 整理链的覆盖判定（transhandler.__resolve_overwrite 等二十余
        处）全靠它区分“不存在”和“查不出来”。3.1.9 之前本类没实现它，
        基类默认实现一抛错就碰 self.schema（本类当时没声明）变成
        AttributeError，宝珠 E21–E26 与吞噬 E252 全部整理失败。

        实现刻意不走 id/item 缓存（30 分钟 TTL 的陈旧项不能当成“存在”
        的证据，否则会出现“成功 + 0.00 B”这类目标根本不存在却报成功
        的假成功）：先用缓存 pid 快查父目录，列举失败或 pid 解析不到
        时落到从根逐级现场列举——某级确认不存在即返回 None（目标不可
        能存在，刚建季目录等首次整理就靠这条）；列举本身失败则抛
        StorageQueryError（MP 安全跳过本次整理）。
        """
        if self.client is None:
            raise StorageQueryError("存储尚未初始化，无法确认文件是否存在")
        path_str = _normalize_path(path)
        if path_str == "/":
            return _make_file_item(
                storage=self.disk_name, fileid="0", path="/", name="",
                basename="", type="dir",
            )
        parent, name = _split_parent(path_str)
        # 快路径：解析父目录 id 后现场列父目录。
        try:
            pid = self.get_pid_by_path(Path(parent))
        except Exception as error:
            raise StorageQueryError(
                f"【115网盘Plus】严格查询父目录解析失败：{path_str} - {error}"
            ) from error
        if pid != -1:
            parent_item = _make_file_item(
                storage=self.disk_name, fileid=str(pid),
                path=parent + "/" if parent != "/" else "/",
                name=Path(parent).name if parent != "/" else "",
                basename=Path(parent).name if parent != "/" else "",
                type="dir",
            )
            items = self._list_dir(parent_item)
            if items is not None:
                for child in items:
                    if getattr(child, "name", None) == name:
                        return child
                return None
            # 列举失败：pid 可能陈旧，落到现场逐级核对，不直接认不存在。
        return self._strict_find_live(parent, name, path_str)

    def _strict_find_live(
        self, parent: str, name: str, path_str: str
    ) -> Any | None:
        """从根逐级现场列举找目标（严格查询的慢路径，不走任何缓存）。"""
        try:
            dir_id = 0
            current = "/"
            for segment in [s for s in parent.strip("/").split("/") if s]:
                raw_items = self._list_dir_raw(dir_id)
                if raw_items is None:
                    raise StorageQueryError(
                        f"【115网盘Plus】严格查询未返回完整结果：{path_str}"
                    )
                found_id = None
                for raw in raw_items:
                    item = self._to_file_item(raw, current)
                    if (
                        item is not None
                        and getattr(item, "name", None) == segment
                        and getattr(item, "type", None) == "dir"
                    ):
                        found_id = getattr(item, "fileid", None)
                        break
                if not found_id:
                    # 某级目录确认不存在 → 目标不可能存在。
                    return None
                dir_id = int(found_id)
                current = current.rstrip("/") + "/" + segment
            raw_items = self._list_dir_raw(dir_id)
            if raw_items is None:
                raise StorageQueryError(
                    f"【115网盘Plus】严格查询未返回完整结果：{path_str}"
                )
            for raw in raw_items:
                item = self._to_file_item(raw, parent)
                if item is not None and getattr(item, "name", None) == name:
                    return item
            return None
        except StorageQueryError:
            raise
        except Exception as error:
            raise StorageQueryError(
                f"【115网盘Plus】严格查询失败：{path_str} - {error}"
            ) from error

    def list_strict(self, fileitem: Any) -> list[Any]:
        """严格列举目录（StorageBase 接口）：列举失败时抛错，不认空结果。

        基类默认实现一抛错就碰 self.schema（与 get_item_strict 同病）；
        快照在 snapshot_strict_query 为真时调它。本类目前
        snapshot_strict_query 仍为 False（快照走 list），这里是防御性
        实现，保证任何调用方拿到要么完整列表、要么明确异常。
        """
        if self.client is None:
            raise StorageQueryError("存储尚未初始化，无法确认目录内容")
        items = self._list_dir(fileitem)
        if items is None:
            raise StorageQueryError(
                "【115网盘Plus】目录查询没有返回完整结果："
                f"{getattr(fileitem, 'path', '')}"
            )
        return items

    def get_parent_item(self, fileitem: Any) -> Optional[Any]:
        """取上级目录项。"""
        if getattr(fileitem, "storage", None) != self.disk_name or self.client is None:
            return None
        path_str = _normalize_path(getattr(fileitem, "path", "/"))
        if path_str == "/":
            return None
        parent, _ = _split_parent(path_str)
        return self.get_file_item(storage=self.disk_name, path=Path(parent))

    def exists(self, fileitem: Any) -> Optional[bool]:
        """判断文件或目录是否存在。"""
        if getattr(fileitem, "storage", None) != self.disk_name:
            return None
        return True if self.get_item(fileitem) else False

    def download_file(self, fileitem: Any, path: Any = None) -> Optional[Path]:
        """115 → 本地：拿 download_url 后分块写，失败删残文件。"""
        if getattr(fileitem, "storage", None) != self.disk_name or self.client is None:
            return None
        try:
            detail = self.get_item(Path(str(getattr(fileitem, "path", "/"))))
            if not detail:
                logger.error("下载失败：获取文件详情失败：%s", getattr(fileitem, "name", ""))
                return None
            download_info = self._paced_call(
                self.client.download_url, detail.pickcode,
                user_agent=self.download_user_agent,
            )
            if download_info is None:
                logger.error("下载失败：下载链接为空：%s", getattr(fileitem, "name", ""))
                return None
            if isinstance(download_info, dict):
                download_url = download_info.get("url") or download_info.get("download_url")
                extra_headers = download_info.get("headers") or {}
            else:
                geturl = getattr(download_info, "geturl", None)
                download_url = geturl() if callable(geturl) else getattr(download_info, "url", None)
                extra_headers = {}
                getter = getattr(download_info, "get", None)
                if callable(getter):
                    try:
                        extra_headers = getter("headers") or {}
                    except Exception:  # noqa: BLE001
                        extra_headers = {}
            if not download_url:
                logger.error("下载失败：下载链接为空：%s", getattr(fileitem, "name", ""))
                return None
            if path is None:
                import tempfile
                local_path = Path(tempfile.gettempdir()) / str(getattr(fileitem, "name", "download"))
            else:
                local_path = Path(path)
                if local_path.is_dir():
                    local_path = local_path / str(getattr(fileitem, "name", "download"))
        except Exception as error:  # noqa: BLE001
            logger.error("下载失败：获取下载链接失败：%s - %s", getattr(fileitem, "name", ""), error)
            return None
        headers = {"user-agent": self.download_user_agent}
        headers.update({str(k).lower(): v for k, v in (extra_headers or {}).items()})
        try:
            request = urllib.request.Request(download_url, headers=headers)
            with urllib.request.urlopen(request) as response, open(local_path, "wb") as handle:
                while True:
                    chunk = response.read(DOWNLOAD_CHUNK_SIZE)
                    if not chunk:
                        break
                    handle.write(chunk)
            logger.info("下载完成：%s -> %s", getattr(fileitem, "name", ""), local_path)
            return local_path
        except Exception as error:  # noqa: BLE001 - 失败删残文件
            logger.error("下载失败：%s - %s", getattr(fileitem, "name", ""), error)
            try:
                if local_path.exists():
                    local_path.unlink()
            except Exception:  # noqa: BLE001
                pass
            return None

    def upload_file(
        self, fileitem: Any, path: Any, new_name: Optional[str] = None
    ) -> Optional[Any]:
        """本地 → 115：经 UploadService（秒传优先），成功返回目标文件项。"""
        if getattr(fileitem, "storage", None) != self.disk_name or self.client is None:
            return None
        if self.upload_service is None:
            logger.error("上传失败：UploadService 未注入")
            return None
        local_path = Path(path)
        target_name = new_name or local_path.name
        save_path = str(Path(str(getattr(fileitem, "path", "/"))) / target_name)
        result = self.upload_service.upload_file(local_path, save_path)
        if not result.get("success"):
            logger.error("上传失败：%s - %s", local_path, result.get("error"))
            return None
        self.id_cache.remove(directory=save_path)
        # 上传后现场核对：目标必须存在且大小与本地一致。引擎的 _verify
        # 走带缓存的 get_file_item，陈旧缓存可能把不存在的目标认成存在；
        # 这里用严格查询（现场列举）再核一次。大小为 0 或对不上时不报
        # 成功——否则 MP 会记“成功 + 0.00 B”而 115 上根本没文件。
        try:
            target = self.get_item_strict(Path(save_path))
        except StorageQueryError as error:
            logger.error("上传后校验失败：%s - %s", save_path, error)
            return None
        if target is None:
            logger.error("上传后目标文件不存在：%s", save_path)
            return None
        try:
            local_size = local_path.stat().st_size
        except OSError:
            local_size = 0
        if local_size > 0:
            target_size = getattr(target, "size", None)
            if target_size is None or int(target_size) != int(local_size):
                logger.error(
                    "上传后大小不一致：%s 本地 %s，远端 %s",
                    save_path, local_size, target_size,
                )
                return None
        return target

    def delete_file(self, fileitem: Any) -> Optional[bool]:
        """删文件或目录（进回收站）；失败时返回 False。"""
        if getattr(fileitem, "storage", None) != self.disk_name or self.client is None:
            return None
        try:
            resp = self._guarded_call(self.client.fs_delete, fileitem.fileid)
            _check_response(resp)
            if getattr(fileitem, "type", None) == "dir":
                self.id_cache.clear()
                self.item_cache.clear()
            else:
                try:
                    self.id_cache.remove(id=int(fileitem.fileid))
                    self.item_cache.remove(id=int(fileitem.fileid))
                except Exception:  # noqa: BLE001
                    pass
            return True
        except Exception as error:  # noqa: BLE001 - fs_delete_app 回退
            try:
                resp = self._guarded_call(self.client.fs_delete_app, fileitem.fileid)
                _check_response(resp)
                return True
            except Exception as error2:  # noqa: BLE001
                logger.warning("删除文件失败：%s - %s", getattr(fileitem, "path", ""), error2)
                return False

    def rename_file(self, fileitem: Any, name: str) -> Optional[bool]:
        """改名（fs_rename 接 (fileid, 新名) 元组）。"""
        if getattr(fileitem, "storage", None) != self.disk_name or self.client is None:
            return None
        try:
            resp = self._guarded_call(
                self.client.fs_rename, (int(fileitem.fileid), name)
            )
            _check_response(resp)
            if getattr(fileitem, "type", None) == "dir":
                self.id_cache.clear()
                self.item_cache.clear()
                return True
            try:
                old_path = self.id_cache.get_dir_by_id(int(fileitem.fileid))
                if old_path:
                    self.id_cache.remove(id=int(fileitem.fileid))
                    new_path = str(Path(old_path).parent / name)
                    self.id_cache.add_cache(id=int(fileitem.fileid), directory=new_path)
                old_item = self.item_cache.get_item(int(fileitem.fileid))
                if old_item:
                    new_path = str(Path(str(old_item.get("path") or "")).parent / name)
                    self.item_cache.add_cache(id=int(fileitem.fileid), item={
                        "path": new_path, "id": old_item.get("id"),
                        "size": old_item.get("size"),
                        "modify_time": old_item.get("modify_time"),
                        "pickcode": old_item.get("pickcode"),
                        "is_dir": old_item.get("is_dir"),
                    })
            except Exception:  # noqa: BLE001 - 缓存失效失败不影响改名结果
                pass
            return True
        except Exception as error:  # noqa: BLE001
            logger.error("重命名失败：%s - %s", getattr(fileitem, "path", ""), error)
            return False

    def snapshot_storage(
        self,
        storage: str,
        path: Any,
        last_snapshot_time: Optional[float] = None,
        max_depth: int = SNAPSHOT_MAX_DEPTH,
        previous_snapshot: Optional[Dict[str, Dict]] = None,
    ) -> Optional[Dict[str, Dict]]:
        """快照存储：返回 {路径: {size, modify_time, fileid, type}}。

        增量：``current_depth > 0`` 且目录 ``modify_time`` 不晚于
        ``last_snapshot_time`` 时跳过该目录；``previous_snapshot`` 用于
        对账已删文件（本次未列出的旧条目删掉）。
        """
        if not self._check_storage(storage) or self.client is None:
            return None
        root_path = PurePosixPath(_normalize_path(path))
        files_info: Dict[str, Dict] = {
            file_path: file_info
            for file_path, file_info in (previous_snapshot or {}).items()
            if PurePosixPath(file_path).is_relative_to(root_path)
        }

        def _remove_deleted_children(_fileitem: Any, sub_files: List[Any]) -> None:
            directory_path = PurePosixPath(str(getattr(_fileitem, "path", "/")))
            child_paths = {PurePosixPath(str(sub.path)) for sub in sub_files}
            for old_file_path in list(files_info):
                try:
                    relative_path = PurePosixPath(old_file_path).relative_to(directory_path)
                except ValueError:
                    continue
                if not relative_path.parts:
                    continue
                direct_child_path = directory_path / relative_path.parts[0]
                if direct_child_path not in child_paths:
                    files_info.pop(old_file_path, None)

        def _snapshot_file(_fileitem: Any, current_depth: int = 0) -> bool:
            try:
                if getattr(_fileitem, "type", None) == "dir":
                    if current_depth >= max_depth:
                        return True
                    if (
                        current_depth > 0
                        and last_snapshot_time
                        and getattr(_fileitem, "modify_time", None)
                        and float(_fileitem.modify_time) <= float(last_snapshot_time)
                    ):
                        return True
                    sub_files = self._list_dir(_fileitem)
                    if sub_files is None:
                        return False
                    _remove_deleted_children(_fileitem, sub_files)
                    for sub_file in sub_files:
                        if not _snapshot_file(sub_file, current_depth + 1):
                            return False
                else:
                    files_info[str(getattr(_fileitem, "path", ""))] = {
                        "size": getattr(_fileitem, "size", 0) or 0,
                        "modify_time": getattr(_fileitem, "modify_time", 0),
                        "fileid": getattr(_fileitem, "fileid", None),
                        "type": getattr(_fileitem, "type", None),
                    }
                return True
            except Exception as error:  # noqa: BLE001
                logger.debug("快照失败：%s - %s", getattr(_fileitem, "path", ""), error)
                return False

        try:
            root_item = self.get_file_item(storage=storage, path=Path(str(path)))
        except Exception as error:  # noqa: BLE001
            logger.warning("快照根目录查询失败：%s - %s", path, error)
            return None
        if not root_item:
            return {}
        if not _snapshot_file(root_item):
            return None
        return files_info

    def storage_usage(self, storage: str) -> Optional[Any]:
        """存储用量（fs_index_info 的 space_info）。"""
        if not self._check_storage(storage) or self.client is None:
            return None
        try:
            resp = self._paced_call(self.client.fs_index_info, 0)
            _check_response(resp)
            space = resp["data"]["space_info"]["all_total"]["size"]
            used = resp["data"]["space_info"]["all_use"]["size"]
            return _make_storage_usage(total=int(space), available=int(space) - int(used))
        except Exception as error:  # noqa: BLE001
            logger.warning("获取存储用量失败：%s", error)
            return None

    def support_transtype(
        self, storage: str | None = None
    ) -> dict[str, str] | None:
        """声明支持的整理方式：移动 / 复制。

        兼容两种调用：StorageBase 接口 ``support_transtype()``（MP 核心
        module.py 的整理方式校验与查询用，无参）与 get_module 方法表
        ``support_transtype(storage)``（P115DiskX 旧约定，首参是存储名）。
        3.1.9 之前这里只认一参，MP 核心无参调会报 TypeError——与
        get_folder 同病，schema 修好后整理链走到 module.py 就会撞上它。
        """
        if storage is None:
            return dict(self.transtype)
        if not self._check_storage(storage) or self.client is None:
            return None
        return {"move": "移动", "copy": "复制"}

    def clear_cache(self) -> Dict[str, int]:
        """清缓存：目录 ID、文件详情、SHA1，以及 p115client 的
        ``ID_TO_DIRNODE_CACHE``（原地清空，保证运行中任务持有的引用同步失效）。

        返回各缓存清理的条目数（-1 表示该缓存不可用）。
        """
        counts: Dict[str, int] = {"id_cache": -1, "item_cache": -1, "sha1_cache": -1,
                                  "p115client_dirnode": -1}
        try:
            counts["id_cache"] = len(self.id_cache.id_to_dir) if hasattr(self.id_cache, "id_to_dir") else 0
            self.id_cache.clear()
        except Exception:  # noqa: BLE001
            pass
        try:
            self.item_cache.clear()
            counts["item_cache"] = 0
        except Exception:  # noqa: BLE001
            pass
        try:
            counts["sha1_cache"] = len(self.sha1_cache) if hasattr(self.sha1_cache, "__len__") else 0
            self.sha1_cache.clear()
        except Exception:  # noqa: BLE001
            pass
        try:
            from p115client import ID_TO_DIRNODE_CACHE
            cleared = 0
            for cache in tuple(ID_TO_DIRNODE_CACHE.values()):
                try:
                    cleared += len(cache)
                    cache.clear()
                except Exception:  # noqa: BLE001
                    pass
            counts["p115client_dirnode"] = cleared
        except Exception:  # noqa: BLE001 - p115client 未装或无该缓存时跳过
            pass
        logger.info("缓存已清理：%s", counts)
        return counts

    # -- StorageBase 抽象方法：MP 核心整理链直接调实例上的方法 --

    def init_storage(self) -> None:
        """初始化存储连接：客户端由驱动注入，这里无事可做。

        MP 核心在构造存储实例后调它（``set_config`` 也会调）；115 的
        client 由 P115Driver 组装时注入，不在这里建。
        """

    def check(self) -> bool:
        """存储是否可用：client 已注入即认为可用。"""
        return self.client is not None

    def list(self, fileitem: Any) -> list[Any]:
        """列目录（StorageBase 签名）：查不到时返回空列表。"""
        result = self._list_dir(fileitem)
        return result if result is not None else []

    def delete(self, fileitem: Any) -> bool:
        """删文件或目录（StorageBase 签名）。"""
        result = self.delete_file(fileitem)
        return bool(result)

    def rename(self, fileitem: Any, name: str) -> bool:
        """改名（StorageBase 签名）。"""
        result = self.rename_file(fileitem, name)
        return bool(result)

    def download(self, fileitem: Any, path: Any = None) -> Path | None:
        """115 → 本地（StorageBase 签名）。"""
        return self.download_file(fileitem, path)

    def upload(
        self, fileitem: Any, path: Any, new_name: str | None = None
    ) -> Any | None:
        """本地 → 115（StorageBase 签名）。"""
        return self.upload_file(fileitem, path, new_name)

    def link(self, fileitem: Any, target_file: Any) -> bool:
        """115 不支持硬链接。"""
        return False

    def softlink(self, fileitem: Any, target_file: Any) -> bool:
        """115 不支持符号链接。"""
        return False

    def usage(self) -> Any | None:
        """存储用量（StorageBase 签名，不带 storage 参数）。"""
        return self.storage_usage(self.disk_name)

    # -- move / copy：驱动 API 对象上的方法，不进 get_module --

    def _find_new_item(
        self, target_dir: Any, known_ids: set, source_item: Any,
        max_attempts: int = FIND_NEW_ATTEMPTS,
    ) -> Optional[Any]:
        """移动/复制后轮询确认：最多 8 次、间隔 0.5 秒，按同名 / 同大小 /
        唯一候选匹配（P115DiskX 的 _find_copied_item 同款）。"""
        for attempt in range(max_attempts):
            children = self._list_dir(target_dir)
            if children is not None:
                candidates = [
                    child for child in children
                    if getattr(child, "fileid", None)
                    and str(child.fileid) not in {str(i) for i in known_ids}
                    and getattr(child, "type", None) == getattr(source_item, "type", None)
                ]
                same_name = [c for c in candidates if getattr(c, "name", None) == getattr(source_item, "name", None)]
                if len(same_name) == 1:
                    return same_name[0]
                if getattr(source_item, "type", None) == "file":
                    same_size = [c for c in candidates if getattr(c, "size", None) == getattr(source_item, "size", None)]
                    if len(same_size) == 1:
                        return same_size[0]
                if len(candidates) == 1:
                    return candidates[0]
            if attempt < max_attempts - 1:
                time.sleep(FIND_NEW_INTERVAL)
        return None

    def move(self, fileitem: Any, path: Any, new_name: str) -> bool:
        """115 内移动文件/目录（不传数据），成功后校验目标存在。"""
        if getattr(fileitem, "storage", None) != self.disk_name or self.client is None:
            return False
        try:
            parent_id = self.get_pid_by_path(Path(_normalize_path(path)))
            if parent_id == -1:
                return False
            resp = self._guarded_call(self.client.fs_move, fileitem.fileid, pid=parent_id)
            _check_response(resp)
            source_name = getattr(fileitem, "name", None) or Path(str(getattr(fileitem, "path", ""))).name
            new_path = str(Path(_normalize_path(path)) / source_name)
            if getattr(fileitem, "type", None) == "dir":
                self.id_cache.clear()
                self.item_cache.clear()
            else:
                try:
                    old_path = self.id_cache.get_dir_by_id(int(fileitem.fileid))
                    if old_path:
                        self.id_cache.remove(id=int(fileitem.fileid))
                        self.id_cache.add_cache(id=int(fileitem.fileid), directory=new_path)
                    old_item = self.item_cache.get_item(int(fileitem.fileid))
                    if old_item:
                        self.item_cache.add_cache(id=int(fileitem.fileid), item={
                            "path": new_path, "id": old_item.get("id"),
                            "size": old_item.get("size"),
                            "modify_time": old_item.get("modify_time"),
                            "pickcode": old_item.get("pickcode"),
                            "is_dir": old_item.get("is_dir"),
                        })
                except Exception:  # noqa: BLE001
                    pass
            # 现场核对（不用 get_file_item：上面刚写过缓存，那条路查缓存
            # 等于自己证明自己）。目标不存在、或大小与源对不上时不报成功。
            try:
                new_item = self.get_item_strict(Path(new_path))
            except StorageQueryError:
                return False
            if not new_item:
                return False
            source_size = getattr(fileitem, "size", None)
            target_size = getattr(new_item, "size", None)
            if (
                source_size is not None and target_size is not None
                and int(source_size) != int(target_size)
            ):
                logger.error(
                    "移动后大小不一致：%s 源 %s，目标 %s",
                    new_path, source_size, target_size,
                )
                return False
            if getattr(new_item, "name", None) != new_name and not self.rename_file(new_item, new_name):
                return False
            return True
        except Exception as error:  # noqa: BLE001
            logger.error("移动文件失败：%s - %s", getattr(fileitem, "path", ""), error)
            return False

    def copy(self, fileitem: Any, path: Any, new_name: str) -> bool:
        """115 内复制文件/目录（不传数据），复制后轮询找新增对象。"""
        if getattr(fileitem, "storage", None) != self.disk_name or self.client is None:
            return False
        try:
            parent_id = self.get_pid_by_path(Path(_normalize_path(path)))
            if parent_id == -1:
                return False
            target_path = _normalize_path(path)
            target_dir = _make_file_item(
                storage=self.disk_name, fileid=str(parent_id),
                path=target_path + "/" if target_path != "/" else "/",
                name=Path(target_path).name if target_path != "/" else "",
                basename=Path(target_path).name if target_path != "/" else "",
                type="dir",
            )
            existing = self._list_dir(target_dir)
            if existing is None:
                return False
            known_ids = {str(item.fileid) for item in existing if getattr(item, "fileid", None)}
            resp = self._guarded_call(self.client.fs_copy, fileitem.fileid, pid=parent_id)
            _check_response(resp)
            new_item = self._find_new_item(target_dir, known_ids, fileitem)
            if not new_item:
                logger.error("复制后未找到新增对象：%s", getattr(fileitem, "path", ""))
                return False
            # _find_new_item 会退到同名/唯一候选匹配，大小不对也可能认成
            # 成功；这里再按大小核一次，对不上不报成功。
            source_size = getattr(fileitem, "size", None)
            target_size = getattr(new_item, "size", None)
            if (
                source_size is not None and target_size is not None
                and int(source_size) != int(target_size)
            ):
                logger.error(
                    "复制后大小不一致：%s 源 %s，目标 %s",
                    getattr(fileitem, "path", ""), source_size, target_size,
                )
                return False
            if getattr(new_item, "name", None) != new_name and not self.rename_file(new_item, new_name):
                return False
            return True
        except Exception as error:  # noqa: BLE001
            logger.error("复制文件失败：%s - %s", getattr(fileitem, "path", ""), error)
            return False
