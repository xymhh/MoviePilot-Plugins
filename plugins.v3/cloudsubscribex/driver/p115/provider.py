# provider.py —— CSX 内部接口：业务模块调驱动的门面。
"""CSX 内部接口（对业务模块：transfer / organize / strm 等）。

``P115Provider`` 是业务层调 115 的唯一入口：方法内部只调
``storage`` / ``upload_service`` / ``client`` / 基础层缓存，绝不直接
碰 ``p115client`` 的数据面（oss2 / p115oss）与业务模块
（core/handlers/drive）。

- ``rapid_upload``：秒传探针（纯 API）。
- ``resolve_directory``：目录解析（带缓存，``create=True`` 时建目录）。
- ``list_directory`` / ``list_files_recursive`` / ``find_file``：列目录。
- ``rename_files`` / ``move_files`` / ``delete_files``：批量改名 / 移动 /
  删除（``BATCH_FILE_MUTATION``，每批 100；移动后轮询确认最多 8 次、
  间隔 0.5 秒，按同名 / 同大小 / 唯一候选匹配）。
- ``share_receive`` / ``add_offline_tasks`` / ``delete_offline_tasks`` /
  ``restart_offline_task``：分享接收与离线添加/删除/重启（#46：旧栈
  ``drive/p115/share.py`` / ``offline.py`` 改走这里）。
- ``create_directory`` / ``revert_recyclebin``：建目录与回收站还原
  （#46：旧栈 ``drive/p115/files.py`` 的 ``makedir`` /
  ``recyclebin_revert`` 改走这里）。

写操作统一走 ``_guarded_call``（pacing + 熔断门 + 429 按表退避重试
+ 熔断记账，见 ``retry.guarded_call``）；读操作（秒传探针、解析、
列举、取链、账号）只走 ``_paced_call``（pacing，不碰熔断器）。
"""

from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .retry import guarded_call
from .tools import get_ios_ua_app

logger = logging.getLogger(__name__)

#: 分享接收沿用旧栈的 iOS UA（115 分享接口认 UA，见
#: ``drive/p115/client.py:IOS_USER_AGENT``，值保持一致）。
IOS_USER_AGENT = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5_1 like Mac OS X) "
    "AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148 "
    "115wangpan_ios/36.2.20"
)


def _record_meter(key: str, bytes_: int = 0) -> None:
    """记一笔 telemetry（阶段 E 接线：新驱动接 ``api_meter``）。

    计量是观测手段：telemetry 不可用（测试替身环境）或记录失败时
    静默跳过，绝不能影响调用本身。
    """
    try:
        from ...telemetry import api_meter
    except Exception:  # noqa: BLE001 - 计量缺失不影响调用
        return
    try:
        api_meter.record(key, bytes_=bytes_)
    except Exception:  # noqa: BLE001
        pass

#: 批量变更（BATCH_FILE_MUTATION）每批上限。
BATCH_SIZE = 100
#: 移动后轮询确认：最多次数与间隔（秒）。
FIND_NEW_ATTEMPTS = 8
FIND_NEW_INTERVAL = 0.5
#: 递归列文件默认最大深度。
RECURSIVE_MAX_DEPTH = 8

__all__ = ["P115Provider", "BATCH_SIZE"]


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


class P115Provider:
    """115 驱动的 CSX 内部接口。

    依赖由构造注入（``P115Driver`` 组装）：``client``、``storage``
    （``P115Storage``）、``upload_service``（``UploadService``）、
    基础层缓存与限流器。全部方法都是实例方法。
    """

    def __init__(
        self,
        client: Any = None,
        storage: Any = None,
        upload_service: Any = None,
        id_cache: Any = None,
        item_cache: Any = None,
        sha1_cache: Any = None,
        rate_limiter: Any = None,
        breaker: Any = None,
    ) -> None:
        self.client = client
        self.storage = storage
        self.upload_service = upload_service
        self.id_cache = id_cache
        self.item_cache = item_cache
        self.sha1_cache = sha1_cache
        self.rate_limiter = rate_limiter
        #: 上传熔断器（与上传共用一个；无则写操作只 pacing + 429 重试）。
        self.breaker = breaker

    # -- 内部工具 --

    def _paced_call(self, func: Any, *args: Any, **kwargs: Any) -> Any:
        """控制面 API 调用前过共享串行门控（有 limiter 时）。

        调用前记一次 ``control:<op>``（与旧驱动口径一致）。
        """
        _record_meter(f"control:{getattr(func, '__name__', '') or 'unknown'}")
        limiter = self.rate_limiter
        if limiter is not None:
            acquire = getattr(limiter, "acquire", None)
            if callable(acquire):
                acquire()
        return func(*args, **kwargs)

    def _guarded_call(self, func: Any, *args: Any, **kwargs: Any) -> Any:
        """写操作统一调用门：熔断检查 → ``_paced_call`` → 429 按表退避
        重试 → 熔断记账（见 ``retry.guarded_call``）。

        熔断开时直接抛 ``RuntimeError``（不发请求）；429 重试用尽后抛
        最后一次异常；收到响应即记成功。
        """
        return guarded_call(self.breaker, self._paced_call, func, *args, **kwargs)

    def _check_response(self, resp: Any) -> None:
        if isinstance(resp, dict) and not resp.get("state", True):
            raise RuntimeError(f"115 接口返回失败：{resp.get('error') or resp}")

    def _item_to_dict(self, item: Any, parent_path: str = "") -> Dict[str, Any]:
        """FileItem / dict → 统一 dict（供业务层消费）。"""
        if isinstance(item, dict):
            return dict(item)
        path = str(getattr(item, "path", "") or "")
        return {
            "id": getattr(item, "fileid", None),
            "fileid": getattr(item, "fileid", None),
            "name": getattr(item, "name", None),
            "path": path,
            "parent_path": parent_path or str(Path(path).parent),
            "is_dir": getattr(item, "type", None) == "dir",
            "type": getattr(item, "type", None),
            "size": getattr(item, "size", None),
            "modify_time": getattr(item, "modify_time", None),
            "pickcode": getattr(item, "pickcode", None),
        }

    def _resolve_pid(self, dir_path: str) -> int:
        """解析目录 ID（优先 storage 的缓存解析）。"""
        if self.storage is not None:
            get_pid = getattr(self.storage, "get_pid_by_path", None)
            if callable(get_pid):
                return int(get_pid(Path(dir_path)))
        if self.id_cache is not None:
            cached = self.id_cache.get_id_by_dir(dir_path)
            if cached:
                return int(cached)
        resp = self._paced_call(self.client.fs_dir_getid, dir_path)
        self._check_response(resp)
        data = resp.get("data") if isinstance(resp, dict) else None
        pid = None
        if isinstance(data, dict):
            pid = data.get("cid") or data.get("id") or data.get("file_id")
        if pid is None and isinstance(resp, dict):
            pid = resp.get("cid") or resp.get("id")
        if pid is None:
            raise RuntimeError(f"解析目录 ID 失败：{dir_path}")
        return int(pid)

    def _find_new_item(
        self, target_dir_id: int, target_path: str, known_ids: set,
        source: Dict[str, Any],
        max_attempts: int = FIND_NEW_ATTEMPTS,
    ) -> Optional[Dict[str, Any]]:
        """移动后轮询确认：最多 8 次、间隔 0.5 秒，按同名 / 同大小 /
        唯一候选匹配。列目录失败即无法确认，直接返回 None（调用方按
        “移动后未确认”记错；dev.23：``list_directory`` 失败改抛错，
        这里是 best-effort 轮询，不把异常往上捅）。"""
        for attempt in range(max_attempts):
            try:
                children = self.list_directory(target_dir_id)
            except Exception as error:  # noqa: BLE001 - 列不出就无法确认
                logger.debug(f"移动后确认列目录失败：{target_path}：{error}")
                return None
            candidates = [
                child for child in children
                if str(child.get("id")) not in {str(i) for i in known_ids}
                and bool(child.get("is_dir")) == bool(source.get("is_dir"))
            ]
            same_name = [c for c in candidates if c.get("name") == source.get("name")]
            if len(same_name) == 1:
                return same_name[0]
            if not source.get("is_dir"):
                same_size = [
                    c for c in candidates
                    if c.get("size") is not None
                    and source.get("size") is not None
                    and int(c["size"]) == int(source["size"])
                ]
                if len(same_size) == 1:
                    return same_size[0]
            if len(candidates) == 1:
                return candidates[0]
            if attempt < max_attempts - 1:
                time.sleep(FIND_NEW_INTERVAL)
        return None

    # -- 秒传 / 目录 / 列举 --

    def rapid_upload(self, sha1: str, size: int, target: str) -> Dict[str, Any]:
        """秒传探针（纯 API，不传数据、不走代理）。

        优先走 ``UploadService.rapid_upload``；未注入时直接调
        ``client.upload_file_init`` 探针。返回 ``{reused, file_id,
        init_resp, error}``。
        """
        if self.upload_service is not None:
            probe = getattr(self.upload_service, "rapid_upload", None)
            if callable(probe):
                return probe(str(sha1).upper(), int(size), target)
        if self.client is None:
            return {"reused": False, "file_id": None, "init_resp": None,
                    "error": "115 客户端未初始化"}
        parent_dir, filename = _split_parent(target)
        try:
            pid = self._resolve_pid(parent_dir)

            def _no_range(range_str: str) -> str:
                raise RuntimeError("服务端要求范围哈希，但本次探针无本地文件可读")

            resp = self._paced_call(
                self.client.upload_file_init,
                filename=filename, filesize=int(size),
                filesha1=str(sha1).upper(), pid=pid,
                read_range_bytes_or_hash=_no_range,
            )
            self._check_response(resp)
        except Exception as error:  # noqa: BLE001 - 探针失败即未命中
            _record_meter("rapid:miss")
            return {"reused": False, "file_id": None, "init_resp": None,
                    "error": str(error)}
        _record_meter("rapid:hit" if resp.get("reuse") else "rapid:miss")
        return {"reused": bool(resp.get("reuse")), "file_id": None,
                "init_resp": resp, "error": None}

    def resolve_directory(self, path: str, create: bool = False) -> Dict[str, Any]:
        """解析目录路径 → ``{dir_id, path, created, error}``（带缓存）。

        ``create=True`` 时不存在即建目录（经 storage.get_folder，
        递归创建）。
        """
        path = _normalize_path(path)
        if path == "/":
            return {"dir_id": 0, "path": "/", "created": False, "error": None}
        try:
            pid = self._resolve_pid(path)
            if pid != -1:
                return {"dir_id": pid, "path": path, "created": False, "error": None}
        except Exception as error:  # noqa: BLE001 - 解析失败且可建时继续建目录
            if not create:
                return {"dir_id": None, "path": path, "created": False,
                        "error": str(error)}
        if not create:
            return {"dir_id": None, "path": path, "created": False,
                    "error": f"目录不存在：{path}"}
        if self.storage is not None:
            get_folder = getattr(self.storage, "get_folder", None)
            if callable(get_folder):
                item = get_folder(self.storage.disk_name, Path(path))
                if item is not None:
                    return {"dir_id": int(getattr(item, "fileid", 0) or 0),
                            "path": path, "created": True, "error": None}
        try:
            resp = self._guarded_call(self.client.fs_makedirs, path, pid=0)
            self._check_response(resp)
            pid = self._resolve_pid(path)
            return {"dir_id": pid, "path": path, "created": True, "error": None}
        except Exception as error:  # noqa: BLE001
            return {"dir_id": None, "path": path, "created": False,
                    "error": str(error)}

    def list_directory(self, dir_id: Any) -> List[Dict[str, Any]]:
        """列一个目录（dir_id 为 0 即根目录）→ dict 列表。

        dev.23 修复 D(d)：回退路径原来单页 limit 1150、失败返回 []——
        超大目录后一半悄悄丢了，失败与空目录无法区分，适配器只能包成
        checked=True。现在分页拉全，失败抛错（上层
        ``DirectoryOpsAdapter`` → checked=False → 全量计 errors）。
        只有真正空的目录才返回 []。
        """
        if self.client is None:
            raise RuntimeError("115 客户端未就绪，无法列目录")
        dir_id = int(dir_id or 0)
        if self.storage is not None:
            list_dir = getattr(self.storage, "_list_dir", None)
            if callable(list_dir):
                parent_path = ""
                if self.id_cache is not None:
                    try:
                        parent_path = self.id_cache.get_dir_by_id(dir_id) or ""
                    except Exception:  # noqa: BLE001
                        parent_path = ""
                parent_item = type("obj", (), {})()
                parent_item.storage = self.storage.disk_name
                parent_item.fileid = str(dir_id)
                parent_item.path = parent_path or "/"
                parent_item.type = "dir"
                children = list_dir(parent_item)
                if children is not None:
                    return [self._item_to_dict(c, parent_path) for c in children]
        # 回退：直接调 fs_files（分页拉全）。
        return self._list_dir_paged(dir_id)

    @staticmethod
    def _fs_files_page_to_dicts(page: Any) -> List[Dict[str, Any]]:
        """一页 fs_files 响应 → 统一 dict 条目（非 dict 行跳过）。"""
        data = page.get("data") if isinstance(page, dict) else None
        if not isinstance(data, list):
            return []
        result = []
        for raw in data:
            if not isinstance(raw, dict):
                continue
            result.append({
                "id": raw.get("fid") or raw.get("cid") or raw.get("id"),
                "fileid": raw.get("fid") or raw.get("cid") or raw.get("id"),
                "name": raw.get("n") or raw.get("name"),
                "is_dir": "cid" in raw and "fid" not in raw,
                "size": raw.get("s") or raw.get("size"),
                "modify_time": raw.get("pt") or raw.get("te"),
                "pickcode": raw.get("pc") or raw.get("pickcode"),
            })
        return result

    def _list_dir_paged(self, dir_id: int) -> List[Dict[str, Any]]:
        """回退列目录（分页拉全；失败抛错，不返回 []）。

        优先用 ``p115client.tool.fs_files.fs_files_iter``（storage 的
        ``_list_dir_raw`` 同款，自带分页与冷却，带 iOS UA）；拿不到时
        按 offset 手动翻页（单页 limit 1150，与旧值一致）。
        """
        try:
            from p115client.tool.fs_files import fs_files_iter
        except ImportError:
            fs_files_iter = None
        try:
            if fs_files_iter is not None:
                result: List[Dict[str, Any]] = []
                for page in fs_files_iter(
                    self.client, dir_id, cooldown=1.5,
                    **get_ios_ua_app(app=False),
                ):
                    result.extend(self._fs_files_page_to_dicts(page))
                return result
            result = []
            offset = 0
            while True:
                resp = self._paced_call(
                    self.client.fs_files,
                    {"cid": dir_id, "limit": 1150, "offset": offset, "show_dir": 1},
                    **get_ios_ua_app(app=False),
                )
                self._check_response(resp)
                data = resp.get("data") if isinstance(resp, dict) else None
                if not isinstance(data, list):
                    raise RuntimeError(
                        f"列目录返回异常：cid={dir_id}（data 非列表）"
                    )
                result.extend(self._fs_files_page_to_dicts(resp))
                if len(data) < 1150:
                    return result
                offset += len(data)
        except Exception as error:  # noqa: BLE001 - 记日志后原样抛给上层
            logger.warning("列目录失败：cid=%s - %s", dir_id, error)
            raise

    def list_files_recursive(
        self, path: str, max_depth: int = RECURSIVE_MAX_DEPTH
    ) -> List[Dict[str, Any]]:
        """递归列一个目录下的全部文件（目录本身不计入，只返回文件）。"""
        path = _normalize_path(path)
        resolved = self.resolve_directory(path)
        if resolved.get("dir_id") is None:
            return []
        result: List[Dict[str, Any]] = []
        stack: List[Tuple[int, str, int]] = [
            (int(resolved["dir_id"]), path, 0)
        ]
        while stack:
            dir_id, dir_path, depth = stack.pop()
            if depth > max_depth:
                continue
            for child in self.list_directory(dir_id):
                child_path = f"{dir_path.rstrip('/')}/{child.get('name')}"
                child = dict(child)
                child["path"] = child_path
                if child.get("is_dir"):
                    stack.append((int(child["id"]), child_path, depth + 1))
                else:
                    result.append(child)
        return result

    def find_file(self, path: str, name: str) -> Optional[Dict[str, Any]]:
        """按路径 + 文件名查找（列父目录，按名匹配）。

        dev.23：``list_directory`` 失败改抛错后这里接住按“没找到”
        处理（本方法契约就是找不到返回 None，不改调用方）。
        """
        path = _normalize_path(path)
        resolved = self.resolve_directory(path)
        if resolved.get("dir_id") is None:
            return None
        try:
            children = self.list_directory(resolved["dir_id"])
        except Exception as error:  # noqa: BLE001 - 列目录失败按没找到走
            logger.debug(f"查找文件失败：{path}/{name}：{error}")
            return None
        for child in children:
            if child.get("name") == name:
                child = dict(child)
                child["path"] = f"{path.rstrip('/')}/{name}"
                return child
        return None

    # -- 批量改名 / 移动 / 删除 --

    def rename_files(self, path: str, items: List[Any]) -> Dict[str, Any]:
        """批量改名：``items`` 为 ``{file_id, new_name}`` dict 或
        ``(file_id, new_name)`` 元组；每批 100，逐个调 ``fs_rename``。

        返回 ``{success, renamed, failed, errors}``。
        """
        path = _normalize_path(path)
        renamed: List[Any] = []
        errors: List[str] = []
        batch: List[Tuple[Any, str]] = []
        for item in items or []:
            if isinstance(item, dict):
                file_id = item.get("file_id") or item.get("id") or item.get("fileid")
                new_name = item.get("new_name") or item.get("name")
            else:
                file_id, new_name = item[0], item[1]
            batch.append((file_id, str(new_name)))
        for start in range(0, len(batch), BATCH_SIZE):
            for file_id, new_name in batch[start:start + BATCH_SIZE]:
                try:
                    resp = self._guarded_call(
                        self.client.fs_rename, (int(file_id), new_name)
                    )
                    self._check_response(resp)
                    renamed.append(file_id)
                    if self.id_cache is not None:
                        try:
                            old_path = self.id_cache.get_dir_by_id(int(file_id))
                            if old_path:
                                self.id_cache.remove(id=int(file_id))
                                self.id_cache.add_cache(
                                    id=int(file_id),
                                    directory=str(Path(old_path).parent / new_name),
                                )
                        except Exception:  # noqa: BLE001
                            pass
                except Exception as error:  # noqa: BLE001
                    errors.append(f"{file_id} -> {new_name}：{error}")
        return {"success": not errors, "renamed": renamed,
                "failed": len(batch) - len(renamed), "errors": errors}

    def move_files(
        self, items: List[Any], confirm: bool = True
    ) -> Dict[str, Any]:
        """批量移动（115 内，不传数据）：``items`` 为 ``{file_id,
        target_dir, new_name?}`` dict（或 ``(file_id, target_dir[,
        new_name])`` 元组）；按目标目录分组，每批 100 调一次
        ``fs_move``，移动后轮询确认（最多 8 次、间隔 0.5 秒）。

        ``target_dir_id``：entry 带目标目录 ID 时直接用，不再按路径
        解析（旧栈 ``_move_items`` 只拿得到 pid 的那一路）。
        ``confirm=False`` 时不做移动后轮询确认（旧栈 fire-and-forget
        语义：接口成功即算移动成功；整理链默认 ``True``）。

        返回 ``{success, moved, failed, errors}``。
        """
        moved: List[Any] = []
        errors: List[str] = []
        groups: Dict[Tuple[str, Any], List[Dict[str, Any]]] = {}
        for item in items or []:
            if isinstance(item, dict):
                target_dir_id = item.get("target_dir_id")
                try:
                    target_dir_id = (
                        int(target_dir_id)
                        if target_dir_id not in (None, "")
                        else None
                    )
                except (TypeError, ValueError):
                    target_dir_id = None
                entry = {
                    "file_id": item.get("file_id") or item.get("id") or item.get("fileid"),
                    "target_dir": _normalize_path(item.get("target_dir") or item.get("target") or "/"),
                    "target_dir_id": target_dir_id,
                    "new_name": item.get("new_name"),
                    "name": item.get("name"),
                    "size": item.get("size"),
                    "is_dir": item.get("is_dir", False),
                }
            else:  # (file_id, target_dir[, new_name])
                entry = {
                    "file_id": item[0],
                    "target_dir": _normalize_path(item[1]),
                    "target_dir_id": None,
                    "new_name": item[2] if len(item) > 2 else None,
                    "name": None, "size": None, "is_dir": False,
                }
            if entry["target_dir_id"] is not None:
                group_key: Tuple[str, Any] = ("id", entry["target_dir_id"])
            else:
                group_key = ("path", entry["target_dir"])
            groups.setdefault(group_key, []).append(entry)
        for group_key, entries in groups.items():
            kind, target = group_key
            target_dir = (
                entries[0].get("target_dir") if kind == "id"
                else str(target)
            )
            try:
                if kind == "id":
                    target_pid = int(target)
                else:
                    resolved = self.resolve_directory(str(target), create=True)
                    target_pid = resolved.get("dir_id")
                    if target_pid is None:
                        raise RuntimeError(
                            f"目标目录解析失败：{target}，{resolved.get('error')}"
                        )
                known_ids: set = set()
                if confirm:
                    try:
                        before = self.list_directory(target_pid)
                    except Exception as error:  # noqa: BLE001
                        # dev.23：确认前快照列不出时按空快照走（旧行为是
                        # 返回 []），移动本身继续，后面轮询确认会兜底。
                        logger.debug(
                            f"移动前快照列目录失败：{target}：{error}")
                        before = []
                    known_ids = {str(c.get("id")) for c in before}
                for start in range(0, len(entries), BATCH_SIZE):
                    chunk = entries[start:start + BATCH_SIZE]
                    ids = [int(e["file_id"]) for e in chunk]
                    try:
                        resp = self._guarded_call(
                            self.client.fs_move, ids, pid=int(target_pid)
                        )
                        self._check_response(resp)
                    except TypeError:
                        # 部分 p115client 版本 fs_move 只接受单个 id：逐个回退。
                        for file_id in ids:
                            resp = self._guarded_call(
                                self.client.fs_move, file_id, pid=int(target_pid)
                            )
                            self._check_response(resp)
                    if not confirm:
                        moved.extend(e["file_id"] for e in chunk)
                        if self.id_cache is not None:
                            for entry in chunk:
                                try:
                                    self.id_cache.remove(id=int(entry["file_id"]))
                                except Exception:  # noqa: BLE001
                                    pass
                        continue
                    for entry in chunk:
                        source = {
                            "name": entry.get("name"),
                            "size": entry.get("size"),
                            "is_dir": entry.get("is_dir"),
                        }
                        if source["name"] is None:
                            found = self.find_file(
                                target_dir, entry.get("new_name") or ""
                            )
                            if found is not None:
                                moved.append(entry["file_id"])
                                continue
                            errors.append(f"{entry['file_id']}：移动后未确认")
                            continue
                        found = self._find_new_item(
                            int(target_pid), target_dir, known_ids, source
                        )
                        if found is None:
                            errors.append(f"{entry['file_id']}：移动后未确认")
                            continue
                        moved.append(entry["file_id"])
                        if entry.get("new_name") and found.get("name") != entry["new_name"]:
                            renamed = self.rename_files(target_dir, [
                                {"file_id": found.get("id"), "new_name": entry["new_name"]}
                            ])
                            if renamed.get("errors"):
                                errors.extend(renamed["errors"])
                        if self.id_cache is not None:
                            try:
                                self.id_cache.remove(id=int(entry["file_id"]))
                            except Exception:  # noqa: BLE001
                                pass
            except Exception as error:  # noqa: BLE001
                errors.append(f"{target_dir}：{error}")
        return {"success": not errors, "moved": moved,
                "failed": len(items or []) - len(moved), "errors": errors}

    def delete_files(self, ids: List[Any]) -> Dict[str, Any]:
        """批量删除：每批 100 调一次 ``fs_delete``。

        返回 ``{success, deleted, failed, errors}``。
        """
        deleted: List[Any] = []
        errors: List[str] = []
        id_list = [int(i) for i in (ids or [])]
        for start in range(0, len(id_list), BATCH_SIZE):
            chunk = id_list[start:start + BATCH_SIZE]
            try:
                resp = self._guarded_call(self.client.fs_delete, chunk)
                self._check_response(resp)
                deleted.extend(chunk)
                if self.id_cache is not None:
                    for file_id in chunk:
                        try:
                            self.id_cache.remove(id=file_id)
                        except Exception:  # noqa: BLE001
                            pass
                if self.item_cache is not None:
                    for file_id in chunk:
                        try:
                            self.item_cache.remove(id=file_id)
                        except Exception:  # noqa: BLE001
                            pass
            except Exception as error:  # noqa: BLE001 - 整批失败时逐个重试一次
                for file_id in chunk:
                    try:
                        resp = self._guarded_call(self.client.fs_delete, file_id)
                        self._check_response(resp)
                        deleted.append(file_id)
                    except Exception as error2:  # noqa: BLE001
                        errors.append(f"{file_id}：{error2}")
                if not errors:
                    logger.debug("批量删除回退逐个成功：%s", error)
        return {"success": not errors, "deleted": deleted,
                "failed": len(id_list) - len(deleted), "errors": errors}

    # -- 分享接收 / 离线任务（#46：旧栈 drive/p115/share.py、offline.py
    #    改走这里；写操作统一进 _guarded_call） --

    def share_receive(
        self, share_code: str, receive_code: str, file_id: Any, parent_id: Any
    ) -> Dict[str, Any]:
        """转存分享到指定目录（``file_id="0"`` 表示转存全部）。

        返回 115 原始响应 dict（``state`` / ``error`` / ``errno`` 由
        调用方解读：重复接收时服务端报“已存在”，调用方据此复核目标
        目录）。熔断开 / 429 重试用尽时抛 ``RuntimeError``。
        """
        payload = {
            "share_code": str(share_code or ""),
            "receive_code": str(receive_code or ""),
            "file_id": str(file_id),
            "cid": int(parent_id),
            "is_check": 0,
        }
        return self._guarded_call(
            self.client.share_receive,
            payload,
            headers={"user-agent": IOS_USER_AGENT},
        )

    def add_offline_tasks(
        self, urls: List[str], parent_id: Any
    ) -> Dict[str, Any]:
        """批量提交 ED2K/Magnet 离线任务（一次接口，最多 20 个）。

        返回 115 原始响应 dict（``data.result`` 按 info_hash 给出每项
        结果）。熔断开 / 429 重试用尽时抛 ``RuntimeError``。
        """
        payload: Dict[str, Any] = {
            f"url[{index}]": url
            for index, url in enumerate(urls or [])
        }
        payload["wp_path_id"] = int(parent_id)
        return self._guarded_call(
            self.client.clouddownload_task_add_urls,
            payload,
            headers={"user-agent": IOS_USER_AGENT},
        )

    def delete_offline_tasks(
        self, info_hashes: List[str], delete_source_file: bool = False
    ) -> Dict[str, Any]:
        """批量删除离线任务（默认保留已下载的源文件）。

        返回 115 原始响应 dict；调用方用 ``check_response`` 校验。
        """
        hashes = list(dict.fromkeys(
            str(value or "").strip().lower()
            for value in (info_hashes or [])
            if str(value or "").strip()
        ))
        payload: Dict[str, Any] = {
            f"hash[{index}]": value for index, value in enumerate(hashes)
        }
        payload["flag"] = 1 if delete_source_file else 0
        return self._guarded_call(
            self.client.clouddownload_task_del,
            payload,
            headers={"user-agent": IOS_USER_AGENT},
        )

    def restart_offline_task(self, info_hash: str) -> Dict[str, Any]:
        """手动重启一个失败的离线任务。返回 115 原始响应 dict。"""
        return self._guarded_call(
            self.client.clouddownload_task_restart,
            str(info_hash or "").strip().lower(),
            headers={"user-agent": IOS_USER_AGENT},
        )

    # -- 建目录 / 回收站还原（#46：旧栈 drive/p115/files.py 改走这里） --

    def create_directory(self, parent_id: Any, name: str) -> int:
        """在指定父目录下建一个子目录，返回新目录 ID。

        与 ``driver/p115/storage.py:create_folder`` 同款 ``fs_mkdir``
        调用（``{"cname", "pid"}``）。熔断开 / 429 重试用尽时抛
        ``RuntimeError``。
        """
        resp = self._guarded_call(
            self.client.fs_mkdir,
            {"cname": str(name or "").strip(), "pid": int(parent_id)},
        )
        self._check_response(resp)
        data = resp.get("cid", resp.get("file_id")) if isinstance(resp, dict) else None
        if not data:
            raise RuntimeError(f"创建目录失败：响应缺少目录 ID：{name}")
        return int(data)

    def revert_recyclebin(self, rids: Any) -> bool:
        """还原回收站记录回原位置（115 要求一次提交全部 rid，不并发）。

        只还原调用方确认过的 rid；成功后清路径缓存。返回是否成功；
        熔断开时抛 ``RuntimeError``（调用方按失败处理）。
        """
        normalized = list(dict.fromkeys(
            str(rid).strip() for rid in (rids or [])
            if rid not in (None, "") and str(rid).strip()
        ))
        if not normalized:
            return False
        resp = self._guarded_call(self.client.recyclebin_revert, normalized)
        if isinstance(resp, dict):
            if resp.get("state") is False:
                logger.error(f"还原115回收站被服务端拒绝：{resp.get('error')}")
                return False
            errno = resp.get("errno")
            if errno not in (None, 0, "0"):
                logger.error(f"还原115回收站失败：errno={errno}")
                return False
        if self.id_cache is not None:
            try:
                self.id_cache.clear()
            except Exception:  # noqa: BLE001
                pass
        if self.item_cache is not None:
            try:
                self.item_cache.clear()
            except Exception:  # noqa: BLE001
                pass
        return True

    # -- STRM 导出 / 账号 --

    def export_strm(self, path: str) -> Dict[str, Any]:
        """生成 ``.strm`` 内容：取文件的 ``download_url`` 直链，内容即
        该 URL（一行文本）。返回 ``{success, content, name, error}``。
        """
        path = _normalize_path(path)
        parent, name = _split_parent(path)
        found = self.find_file(parent, name)
        if found is None:
            return {"success": False, "content": None, "name": name,
                    "error": f"文件不存在：{path}"}
        pickcode = found.get("pickcode")
        if not pickcode:
            return {"success": False, "content": None, "name": name,
                    "error": f"文件无 pickcode，无法取直链：{path}"}
        try:
            info = self._paced_call(self.client.download_url, pickcode)
            if info is None:
                raise RuntimeError("下载链接为空")
            if isinstance(info, dict):
                url = info.get("url") or info.get("download_url")
            else:
                geturl = getattr(info, "geturl", None)
                url = geturl() if callable(geturl) else getattr(info, "url", None)
            if not url:
                raise RuntimeError("下载链接为空")
            return {"success": True, "content": str(url).strip() + "\n",
                    "name": name, "error": None}
        except Exception as error:  # noqa: BLE001
            return {"success": False, "content": None, "name": name,
                    "error": str(error)}

    def get_account(self) -> Dict[str, Any]:
        """账号状态：是否连接、VIP、用量（``fs_index_info`` 解析）。

        全部字段防御式解析：任一调用失败只影响对应字段，不抛错。
        """
        result: Dict[str, Any] = {
            "connected": False, "vip": None, "total": None, "used": None,
            "available": None, "user_id": None, "error": None,
        }
        if self.client is None:
            result["error"] = "115 客户端未初始化"
            return result
        try:
            resp = self._paced_call(self.client.fs_index_info, 0)
            self._check_response(resp)
            data = resp.get("data") if isinstance(resp, dict) else {}
            space = (data or {}).get("space_info") or {}
            total = (space.get("all_total") or {}).get("size")
            used = (space.get("all_use") or {}).get("size")
            result["connected"] = True
            result["total"] = int(total) if total is not None else None
            result["used"] = int(used) if used is not None else None
            if result["total"] is not None and result["used"] is not None:
                result["available"] = result["total"] - result["used"]
            vip_info = (data or {}).get("vip") or (data or {}).get("user_vip") or {}
            if isinstance(vip_info, dict):
                result["vip"] = vip_info.get("is_vip") or vip_info.get("vip_type")
            user_info = (data or {}).get("user_info") or {}
            if isinstance(user_info, dict):
                result["user_id"] = user_info.get("user_id") or user_info.get("uid")
        except Exception as error:  # noqa: BLE001
            result["connected"] = False
            result["error"] = str(error)
        return result
