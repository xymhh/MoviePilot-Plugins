import os
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from threading import Lock, RLock
from time import monotonic, sleep, time
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from cryptography.hazmat.primitives import hashes
from httpx import stream, RequestError
from oss2 import SizedFileAdapter, determine_part_size, StsAuth, Bucket
from oss2 import Session as Oss2Session

try:  # 可选上传引擎：p115oss 走 urllib3 连接池，能复用长连接
    from p115oss import (
        oss_multipart_upload_cancel as _p115oss_cancel,
        oss_multipart_upload_complete as _p115oss_complete,
        oss_multipart_upload_init as _p115oss_init,
        oss_multipart_upload_part as _p115oss_part,
    )

    P115OSS_AVAILABLE = True
except Exception:  # noqa: BLE001 - 缺依赖时只禁用该引擎
    P115OSS_AVAILABLE = False

    def _p115oss_cancel(*args, **kwargs):
        raise RuntimeError("p115oss 不可用")

    def _p115oss_init(*args, **kwargs):
        raise RuntimeError("p115oss 不可用")

    def _p115oss_part(*args, **kwargs):
        raise RuntimeError("p115oss 不可用")

    def _p115oss_complete(*args, **kwargs):
        raise RuntimeError("p115oss 不可用")
from oss2.models import PartInfo
from oss2.utils import b64encode_as_string
from oss2.exceptions import RequestError as OssRequestError, ServerError
from p115client import P115Client, check_response
from p115client.const import _CACHE_DIR
from p115client.exception import P115NotADirectoryError
from p115client.tool.attr import normalize_attr, get_id_to_path, get_attr
from p115client.tool.fs_files import fs_files_iter
from p115client.tool.iterdir import iter_files_skim

from app.chain.storage import StorageChain
from app.modules.filemanager.storages import transfer_process
from app.schemas import FileItem, StorageUsage
from app.schemas.exception import StorageQueryError
from app.sdk.config import global_vars, settings
from app.sdk.logging import logger

from .cache import IdPathCache, ItemIdCache
from .tools import RateLimiter, get_ios_ua_app


# 本平台的 st_ctime 是否随内容修改而变化。
# POSIX 上 ctime 是 inode 状态变更时间，原地覆盖必然推进，可作为内容变更信号；
# Windows 上 st_ctime 是创建时间，覆盖文件不会改变它，据其判断会得出「未变化」
# 的错误结论，因此在那里不纳入 SHA1 缓存键。
CTIME_TRACKS_CONTENT_CHANGE = os.name != "nt"
SHA1_CACHE_ENABLED = os.name != "nt"


def _build_download_path(fileitem: FileItem, base_path: Path) -> Optional[Path]:
    """
    构造限制在目标目录内的下载路径
    """
    safe_name = PurePosixPath(str(fileitem.name or "").replace("\\", "/")).name
    if safe_name in ("", ".", ".."):
        return None
    local_path = base_path / safe_name
    try:
        local_path.resolve().relative_to(base_path.resolve())
    except ValueError:
        return None
    return local_path


class P115Api:
    """
    115 网盘基础操作类
    """

    def __init__(
        self,
        client: P115Client,
        disk_name: str,
        oss_timeout: Optional[int] = 300,
        oss_proxies: Optional[Dict[str, str]] = None,
        upload_concurrency: int = 2,
        upload_part_size_mb: int = 64,
        upload_engine: str = "p115oss",
    ):
        """
        初始化 115 网盘 API

        :param client: 115 网盘客户端实例
        :param disk_name: 网盘名称
        :param oss_timeout: OSS 数据面（分片上传）超时秒数。oss2 的 Bucket
            只接受 connect_timeout 一个超时参数，requests 会同时用它作为连接
            与读取超时；不传时 oss2 默认 60 秒，分片稍有停顿即超时。默认 300，
            与插件“慢操作读取超时”设置保持一致。
        :param oss_proxies: OSS 数据面代理字典，如 {"http": url, "https": url}；
            为空时直连。只作用于 oss2 Bucket（OSS 分片上传），115 API 请求
            保持直连（与 CloudSubscribeX / Lite 同款做法）。
        :param upload_concurrency: 分片并发数。默认 2（与 CD2/Lite/CSX 的
            默认一致；115 风控相关，勿拉太高）；0 或 1 时退回逐个上传。
            只并行 OSS 分片 PUT，115 API 调用次数不因此增加。
        :param upload_engine: 上传引擎。``p115oss``（默认）走 urllib3 连接池，
            整条上传复用同一条 TCP 连接，吞吐高，且分片返回 ETag 便于续传；
            ``oss2`` 是旧引擎，兼容保留。两者都由插件设置页手动选择，
            不做自动回落。
        :param upload_part_size_mb: 分片大小（MB）。默认 64。跨境链路上
            10MB 分片意味着每片一条新连接、每次都要重新慢启动，单连接只有
            0.7MB/s；放大分片让单连接跑得更久，吞吐显著提升。oss2 会按
            文件大小自动放大以保证分片数 <= 10000。
        """
        self.client = client
        self._disk_name = disk_name
        self._oss_timeout = oss_timeout
        self._oss_proxies = oss_proxies
        try:
            self._upload_concurrency = max(0, min(int(upload_concurrency), 16))
        except (TypeError, ValueError):
            self._upload_concurrency = 2
        try:
            part_mb = max(5, min(int(upload_part_size_mb), 512))
        except (TypeError, ValueError):
            part_mb = 64
        self._upload_part_size = part_mb * 1024 * 1024
        engine = str(upload_engine or "").strip().lower()
        self._upload_engine = engine if engine in ("p115oss", "oss2") else "p115oss"
        if self._upload_engine == "p115oss" and not P115OSS_AVAILABLE:
            logger.warning("【P115DiskX】上传引擎=p115oss 但 p115oss 未安装，上传将失败；请在插件设置里切回 oss2")
        # 共享一个连接池：所有分片复用同一条 TCP 连接（keep-alive），
        # 避免每片新建连接、每次重新慢启动。pool 至少容纳并发数的 4 倍。
        self._oss_session = Oss2Session(
            pool_size=max(8, (self._upload_concurrency or 1) * 4)
        )
        self._id_cache: IdPathCache = IdPathCache(maxsize=4096)
        self._id_item_cache: ItemIdCache = ItemIdCache(maxsize=4096)
        self._folder_lock = RLock()
        self.transtype = {"move": "移动", "copy": "复制"}

        self._rename_call_counter = 0
        self._copy_call_counter = 0
        self._move_call_counter = 0
        self._delete_call_counter = 0

        self._get_item_rate_limiter = RateLimiter(
            max_calls=2, time_window=2.0, name="get_item"
        )
        self._delete_rate_limiter = RateLimiter(
            max_calls=1, time_window=2.0, name="delete"
        )
        self._get_pid_by_path_rate_limiter = RateLimiter(
            max_calls=1, time_window=1.0, name="get_pid_by_path"
        )
        self._rename_rate_limiter = RateLimiter(
            max_calls=1, time_window=2.0, name="rename"
        )
        self._move_rate_limiter = RateLimiter(max_calls=1, time_window=2.0, name="move")
        self._copy_rate_limiter = RateLimiter(max_calls=1, time_window=2.0, name="copy")
        self._list_rate_limiter = RateLimiter(max_calls=1, time_window=2.0, name="list")

        self._get_item_fail_records: Dict[str, Dict[str, float]] = {}
        self._get_item_blacklist: Dict[str, float] = {}

        # 整文件 SHA1 缓存：POSIX 使用文件状态键，Windows 为保证正确性关闭缓存
        self._sha1_cache: Dict[str, str] = {}
        self._sha1_cache_max = 64
        self._sha1_lock = RLock()

    def _make_bucket(self, auth, endpoint: str, bucket_name: str):
        """
        创建 OSS Bucket，统一带上数据面超时与上传代理。

        三处创建点（初次上传、Token 刷新）都走这里，避免漏传超时导致
        某一路又回到 oss2 默认 60 秒；代理只走 OSS 数据面，115 API 直连。
        """
        kwargs: Dict[str, Any] = {"connect_timeout": self._oss_timeout}
        proxies = getattr(self, "_oss_proxies", None)
        if proxies:
            kwargs["proxies"] = proxies
        # 复用同一个 oss2.Session（内部是带连接池的 requests.Session）：
        # 不传时每个 Bucket 各自新建会话，配合未读完的响应会导致每片新建连接。
        session = getattr(self, "_oss_session", None)
        if session is not None:
            kwargs["session"] = session
        return Bucket(auth, endpoint, bucket_name, **kwargs)  # noqa

    @staticmethod
    def _release_part_connection(result: Any) -> None:
        """
        把一次 upload_part 的响应读完，让底层连接回到连接池复用。

        oss2 的 _do 只在响应明确带 Content-Length: 0 时才读响应放回连接；
        OSS 分片响应没带这个头时，连接放不回池里，每片都新建连接（一个
        连接只传 10.5 MB 就关，上传被连接建立拖慢）。这里显式读掉响应，
        不管响应头什么样都把连接放回池里，下一个分片复用同一连接。
        读失败不影响上传结果（ETag 已从响应头拿到），忽略即可。
        """
        resp = getattr(result, "resp", None)
        if resp is None:
            return
        try:
            # oss2.http.Response.read() 会把 body 读完 → requests 把连接放回池
            resp.read()
        except Exception:
            # 读失败时退一步显式关闭底层响应，至少不把半读连接留在池里
            try:
                resp.response.close()
            except Exception:
                pass

    @staticmethod
    def _run_parts_concurrently(
        jobs: List[Any],
        worker_fn: Callable[[Any], Any],
        *,
        workers: int,
    ) -> List[Any]:
        """并发分片执行器：ThreadPoolExecutor + 首错取消剩余任务。

        与 Lite 的 _run_parts_concurrently 同款：jobs 是任务标识，
        worker_fn(job) 执行一片并返回结果；返回按完成顺序排列的结果
        列表（调用方按分片号自行排序）。任一任务失败即取消其余任务
        并抛出首个异常。
        """
        job_list = list(jobs)
        pool_size = max(1, min(int(workers or 1), 16, len(job_list) or 1))
        results: List[Any] = []
        with ThreadPoolExecutor(
            max_workers=pool_size, thread_name_prefix="p115diskx-upload-part"
        ) as executor:
            futures = [executor.submit(worker_fn, job) for job in job_list]
            try:
                for future in as_completed(futures):
                    results.append(future.result())
            except Exception:
                for future in futures:
                    future.cancel()
                raise
        return results

    def _upload_parts_concurrently(
        self,
        upload_state: Dict[str, Any],
        bucket_name: str,
        object_name: str,
        upload_id: str,
        local_path: Path,
        file_size: int,
        part_size: int,
        progress_callback: Callable[[float], None],
        concurrency: int,
    ) -> List[PartInfo]:
        """
        多路并发上传分片（默认 2 路，与 CD2/Lite/CSX 的默认一致）。

        每片独立打开文件句柄、独立重试；任一片永久失败即取消其余分片
        并抛出首个异常（调用方中止整个上传）。115 API 调用次数不因
        并发增加：init/token/complete 仍各一次，只有 OSS 分片 PUT 并行。
        Token 过期由各片重试时在锁内刷新并重建 Bucket；进度在锁内汇总。
        """
        jobs: List[Tuple[int, int, int]] = []
        part_number = 1
        offset = 0
        while offset < file_size:
            size = min(part_size, file_size - offset)
            jobs.append((part_number, offset, size))
            offset += size
            part_number += 1

        refresh_lock = Lock()
        progress_lock = Lock()
        uploaded = {"bytes": 0}

        def _refresh_token_locked() -> None:
            """在锁内刷新 Token 并重建 Bucket（调用方须已持有 refresh_lock）。"""
            (
                endpoint,
                access_key_id,
                access_key_secret,
                security_token,
                token_expiration,
            ) = self._get_oss_token()
            auth = StsAuth(
                access_key_id=access_key_id,
                access_key_secret=access_key_secret,
                security_token=security_token,
            )
            upload_state.update(
                {
                    "endpoint": endpoint,
                    "access_key_id": access_key_id,
                    "access_key_secret": access_key_secret,
                    "security_token": security_token,
                    "token_expiration": token_expiration,
                    "bucket": self._make_bucket(auth, endpoint, bucket_name),
                }
            )
            logger.info("【P115DiskX】Token 已刷新")

        def _upload_one(job: Tuple[int, int, int]) -> PartInfo:
            part_number, offset, size = job
            max_retries = 3
            retry_delay = 2
            for retry in range(max_retries):
                if global_vars.is_transfer_stopped(local_path.as_posix()):
                    raise InterruptedError("上传已取消")
                bucket = upload_state["bucket"]
                try:
                    with open(local_path, "rb") as fileobj:
                        fileobj.seek(offset)
                        result = bucket.upload_part(
                            object_name,
                            upload_id,
                            part_number,
                            data=SizedFileAdapter(fileobj, size),
                        )
                        # 读掉响应，把连接放回池里复用（否则每片新建连接）
                        self._release_part_connection(result)
                    with progress_lock:
                        uploaded["bytes"] += size
                        progress_callback((uploaded["bytes"] * 100) / file_size)
                    return PartInfo(part_number, result.etag)
                except ServerError as e:
                    error_code = getattr(e, "code", "")
                    if (
                        error_code in ("InvalidAccessKeyId", "SecurityTokenExpired")
                        and retry < max_retries - 1
                    ):
                        logger.warn(
                            f"【P115DiskX】检测到 Token 过期错误 ({error_code})，"
                            f"正在刷新并重试分片 {part_number}..."
                        )
                        with refresh_lock:
                            _refresh_token_locked()
                        continue
                    raise
                except OssRequestError as e:
                    if retry < max_retries - 1:
                        logger.warn(
                            f"【P115DiskX】上传分片 {part_number} 网络错误，"
                            f"第 {retry + 1}/{max_retries} 次重试: {e}"
                        )
                        sleep(retry_delay)
                        retry_delay *= 2
                        continue
                    raise
            raise RuntimeError(f"分片 {part_number} 重试用尽")

        parts = self._run_parts_concurrently(jobs, _upload_one, workers=concurrency)
        parts.sort(key=lambda p: p.part_number)
        return parts

    def get_pid_by_path(self, path: Path) -> int:
        """
        通过文件夹路径获取文件夹 ID

        :param path (Path): 文件夹路径

        :return int: 目录 ID
        """
        path_str = path.as_posix()
        try:
            if path_str == "/":
                return 0
            pid = self._id_cache.get_id_by_dir(directory=path_str)
            if pid:
                return pid
            self._get_pid_by_path_rate_limiter.acquire()
            resp: Optional[Dict] = None
            pid: Optional[int] = None
            api_errors: List[str] = []
            # app 接口优先，web 接口偶发 405，仅作为回退
            for label, getter in (
                (
                    "app",
                    lambda: self.client.fs_dir_getid_app(path_str, **get_ios_ua_app()),
                ),
                (
                    "web",
                    lambda: self.client.fs_dir_getid(
                        path_str, **get_ios_ua_app(app=False)
                    ),
                ),
            ):
                try:
                    current = getter()
                    check_response(current)
                    try:
                        current_pid = int(current.get("id", -1))
                    except (TypeError, ValueError):
                        current_pid = -1
                    if current_pid < 0:
                        raise OSError("响应缺少有效目录ID")
                    resp = current
                    pid = current_pid
                    break
                except Exception as api_error:
                    api_errors.append(f"{label}: {api_error}")
            if resp is None:
                raise OSError("; ".join(api_errors) or "获取文件夹ID失败")
            if pid is None:
                raise OSError("获取文件夹ID失败：响应缺少目录ID")
            if pid == 0:
                resp = self.client.fs_makedirs_app(path_str, pid=0, **get_ios_ua_app())
                check_response(resp)
                pid = int(resp["cid"])
                self._id_cache.add_cache(id=pid, directory=path_str)
                return pid
            if pid > 0:
                # 命中后写入路径缓存，避免后续 list 重复请求 115 接口
                self._id_cache.add_cache(id=pid, directory=path_str)
                return pid
            return -1
        except Exception as e:
            logger.warn(f"【P115DiskX】获取文件夹ID失败: {str(e)}")
            file_item = self.get_item(path)
            if file_item:
                return int(file_item.fileid)
            return -1

    def iter_files(self, fileitem: FileItem) -> Optional[List[FileItem]]:
        """
        递归遍历文件夹

        :param fileitem (FileItem): 文件项，可以是文件或目录

        :return List: 文件项列表
        """
        if fileitem.type == "file":
            item = self.detail(fileitem)
            if item:
                return [item]
            return []
        if fileitem.path == "/":
            file_id = "0"
        else:
            file_id = fileitem.fileid
            if not file_id:
                file_id = self.get_pid_by_path(Path(fileitem.path))
            if file_id == -1:
                return None

        items = []
        try:
            for item in iter_files_skim(
                client=self.client,
                cid=file_id,
                with_path=True,
                with_ancestors=False,
                **get_ios_ua_app(),
            ):
                file_path = item["path"] + ("/" if item["is_dir"] else "")
                self._id_cache.add_cache(id=item["id"], directory=item["path"])
                self._id_item_cache.add_cache(
                    id=item["id"],
                    item={
                        "path": file_path,
                        "id": item["id"],
                        "size": item["size"],
                        "modify_time": None,
                        "pickcode": item["pickcode"],
                        "is_dir": item["is_dir"],
                    },
                )
                items.append(
                    FileItem(
                        storage=self._disk_name,
                        fileid=str(item["id"]),
                        parent_fileid=str(item["parent_id"]),
                        name=item["name"],
                        basename=Path(item["name"]).stem,
                        extension=Path(item["name"]).suffix[1:]
                        if not item["is_dir"]
                        else None,
                        type="dir" if item["is_dir"] else "file",
                        path=file_path,
                        size=item["size"] if not item["is_dir"] else None,
                        modify_time=None,
                        pickcode=item["pickcode"],
                    )
                )
        except Exception as e:
            logger.warn(f"【P115DiskX】递归遍历文件夹失败: {str(e)}")
            return None
        return items

    def list(self, fileitem: FileItem) -> Optional[List[FileItem]]:
        """
        浏览文件或目录

        :param fileitem (FileItem): 文件项，可以是文件或目录

        :return List: 文件项列表，如果是文件则返回包含该文件的列表，如果是目录则返回目录下的所有文件和子目录
        """
        self._list_rate_limiter.acquire()
        if fileitem.type == "file":
            item = self.detail(fileitem)
            if item:
                return [item]
            return []
        if fileitem.path == "/":
            file_id = "0"
        else:
            file_id = fileitem.fileid
            if not file_id:
                file_id = self.get_pid_by_path(Path(fileitem.path))
            if file_id == -1:
                return None

        items = []
        try:
            for data in fs_files_iter(
                self.client, file_id, cooldown=1.5, **get_ios_ua_app(app=False)
            ):
                logger.debug(f"【P115DiskX】浏览目录 {data}")
                for item in data.get("data", []):
                    item = normalize_attr(item)
                    path = f"{fileitem.path}{item['name']}"
                    file_path = path + ("/" if item["is_dir"] else "")
                    self._id_cache.add_cache(id=item["id"], directory=path)
                    self._id_item_cache.add_cache(
                        id=item["id"],
                        item={
                            "path": file_path,
                            "id": item["id"],
                            "size": item["size"],
                            "modify_time": item["ctime"],
                            "pickcode": item["pickcode"],
                            "is_dir": item["is_dir"],
                        },
                    )
                    items.append(
                        FileItem(
                            storage=self._disk_name,
                            fileid=str(item["id"]),
                            parent_fileid=str(item["parent_id"]),
                            name=item["name"],
                            basename=Path(item["name"]).stem,
                            extension=Path(item["name"]).suffix[1:]
                            if not item["is_dir"]
                            else None,
                            type="dir" if item["is_dir"] else "file",
                            path=file_path,
                            size=item["size"] if not item["is_dir"] else None,
                            modify_time=item["ctime"],
                            pickcode=item["pickcode"],
                        )
                    )
        except Exception as e:
            logger.warn(f"【P115DiskX】获取信息失败: {str(e)}")
            if isinstance(e, P115NotADirectoryError) and file_id and file_id != "0":
                try:
                    self._id_cache.remove(id=int(file_id))
                    self._id_item_cache.remove(id=int(file_id))
                except Exception:
                    pass
            try:
                storage_chain = StorageChain()
                fallback_dict = fileitem.model_dump(exclude={"storage"})
                if isinstance(e, P115NotADirectoryError):
                    fallback_dict["fileid"] = None
                fileitem = FileItem(
                    storage="u115",
                    **fallback_dict,
                )
                fallback_items = storage_chain.list_files(
                    fileitem=fileitem, recursion=False
                )
                if fallback_items:
                    result_items = []
                    for item in fallback_items:
                        if item.fileid:
                            self._id_cache.add_cache(
                                id=int(item.fileid), directory=item.path.rstrip("/")
                            )
                            self._id_item_cache.add_cache(
                                id=int(item.fileid),
                                item={
                                    "path": item.path,
                                    "id": int(item.fileid),
                                    "size": item.size,
                                    "modify_time": item.modify_time,
                                    "pickcode": item.pickcode,
                                    "is_dir": bool(item.type == "dir"),
                                },
                            )
                        result_item = FileItem(
                            storage=self._disk_name,
                            **item.model_dump(exclude={"storage"}),
                        )
                        result_items.append(result_item)
                    return result_items
            except Exception as e:
                logger.error(f"【P115DiskX】获取信息失败（原版）: {str(e)}")
            return None
        return items

    def create_folder(self, fileitem: FileItem, name: str) -> Optional[FileItem]:
        """
        创建目录

        :param fileitem (FileItem): 父目录文件项
        :param name (str): 要创建的目录名称

        :return FileItem: 创建成功返回目录文件项，失败返回 None
        """
        try:
            new_path = Path(fileitem.path) / name
            parent_id = self.get_pid_by_path(Path(fileitem.path))
            if parent_id == -1:
                logger.error(
                    "【P115DiskX】创建目录失败：父目录不存在，目标=%r", str(new_path)
                )
                return None
            payload = {
                "cname": name,
                "pid": parent_id,
            }
            logger.info(
                "【P115DiskX】开始创建目录：存储=%s，路径=%r，父目录ID=%s",
                self._disk_name,
                str(new_path),
                parent_id,
            )
            resp = self.client.fs_mkdir(payload, **get_ios_ua_app(app=False))
            check_response(resp)
            data = resp.get("cid", resp.get("file_id", None))
            if not data:
                logger.error(
                    "【P115DiskX】创建目录失败：响应缺少目录ID，路径=%r", str(new_path)
                )
                return None
            logger.info(
                "【P115DiskX】创建目录成功：路径=%r，目录ID=%s", str(new_path), data
            )
            self._id_cache.add_cache(id=data, directory=new_path.as_posix())
            modify_time = int(time())
            self._id_item_cache.add_cache(
                id=data,
                item={
                    "path": new_path.as_posix(),
                    "id": data,
                    "size": None,
                    "modify_time": modify_time,
                    "pickcode": self.client.to_pickcode(data),
                    "is_dir": True,
                },
            )
            return FileItem(
                storage=self._disk_name,
                fileid=str(data),
                path=new_path.as_posix() + "/",
                name=name,
                basename=name,
                type="dir",
                modify_time=modify_time,
                pickcode=self.client.to_pickcode(data),
            )
        except Exception as e:
            logger.error(
                "【P115DiskX】创建目录失败：父目录=%r，名称=%r，错误类型=%s",
                fileitem.path,
                name,
                type(e).__name__,
            )
            return None

    def get_folder(self, path: Path) -> Optional[FileItem]:
        """
        获取目录，如目录不存在则创建

        :param path (Path): 目录路径

        :return FileItem: 目录文件项，如果创建失败则返回 None
        """
        with self._folder_lock:
            return self._get_folder_unlocked(path)

    def _get_folder_unlocked(self, path: Path) -> Optional[FileItem]:
        path = path if path.is_absolute() else Path("/") / path
        try:
            folder = self.get_item_strict(path)
        except StorageQueryError as e:
            logger.error(f"【P115DiskX】查询目录失败: {path} - {e}")
            return None
        if folder:
            if folder.type == "dir":
                logger.debug(
                    "【P115DiskX】复用已有目录：路径=%r，目录ID=%s",
                    str(path),
                    folder.fileid,
                )
                return folder
            logger.error(f"【P115DiskX】目标路径不是目录: {path}")
            return None
        if path.as_posix() == "/":
            return FileItem(
                storage=self._disk_name,
                fileid="0",
                path="/",
                name="",
                basename="",
                type="dir",
            )

        try:
            logger.info(
                "【P115DiskX】开始创建目录：存储=%s，路径=%r（含缺失的父目录）",
                self._disk_name,
                str(path),
            )
            resp = self.client.fs_makedirs_app(
                path.as_posix(), pid=0, **get_ios_ua_app()
            )
            check_response(resp)
            logger.info(
                "【P115DiskX】创建目录成功：路径=%r，目录ID=%s",
                str(path),
                resp["cid"],
            )
            self._id_cache.add_cache(id=int(resp["cid"]), directory=path.as_posix())
            modify_time = int(time())
            self._id_item_cache.add_cache(
                id=resp["cid"],
                item={
                    "path": path.as_posix(),
                    "id": resp["cid"],
                    "size": None,
                    "modify_time": modify_time,
                    "pickcode": self.client.to_pickcode(resp["cid"]),
                    "is_dir": True,
                },
            )
            return FileItem(
                storage=self._disk_name,
                fileid=str(resp["cid"]),
                path=path.as_posix() + "/",
                name=path.name,
                basename=path.name,
                type="dir",
                modify_time=modify_time,
                pickcode=self.client.to_pickcode(resp["cid"]),
            )
        except Exception as e:
            logger.error(
                "【P115DiskX】创建目录失败：路径=%r，错误类型=%s",
                str(path),
                type(e).__name__,
            )
            return None

    def get_item(self, path: Path) -> Optional[FileItem]:
        """
        获取文件或目录，不存在返回 None
        如果连续三次调用都是同一个目录且 API 都返回不存在，则接下来的 15 秒内直接返回 None

        :param path (Path): 文件或目录路径

        :return FileItem: 文件项，如果不存在则返回 None
        """
        path_str = path.as_posix()
        now = monotonic()

        if path_str in self._get_item_blacklist:
            if now < self._get_item_blacklist[path_str]:
                return None
            else:
                del self._get_item_blacklist[path_str]

        cached_item = self._get_cached_item(path)
        if cached_item:
            return cached_item

        self._get_item_rate_limiter.acquire()

        try:
            return self._query_item(path)
        except FileNotFoundError:
            self._record_get_item_failure(path_str, now)
            return None
        except Exception:
            file_item = self._get_u115_item(path)
            if not file_item:
                self._record_get_item_failure(path_str, now)
                return None
            return file_item

    def get_item_strict(self, path: Path) -> Optional[FileItem]:
        """
        严格获取文件或目录，无法确认状态时抛出存储查询异常

        :param path (Path): 文件或目录路径

        :return FileItem: 文件项，确认不存在时返回 None

        :raises StorageQueryError: 网络、限流或接口异常导致无法确认文件状态
        """
        try:
            cached_item = self._get_cached_item(path)
            if cached_item:
                return cached_item

            self._get_item_rate_limiter.acquire()
            return self._query_item(path)
        except (FileNotFoundError, NotADirectoryError):
            return None
        except Exception as e:
            try:
                file_item = self._get_u115_item(path)
            except Exception as fallback_error:
                raise StorageQueryError(
                    f"【P115DiskX】查询文件信息失败: {path} - {e}; "
                    f"u115 降级查询失败: {fallback_error}"
                ) from fallback_error
            if file_item:
                logger.warning(
                    f"【P115DiskX】Web API 查询失败，已通过 u115 获取: {path}"
                )
                return file_item
            raise StorageQueryError(
                f"【P115DiskX】查询文件信息失败: {path} - {e}"
            ) from e

    def _get_u115_item(self, path: Path) -> Optional[FileItem]:
        """
        通过 u115 存储降级查询文件项并更新正缓存

        :param path (Path): 文件或目录路径

        :return FileItem: 文件项，未查询到时返回 None
        """
        file_item = StorageChain().get_file_item(storage="u115", path=path)
        if not file_item:
            return None

        path_str = path.as_posix()
        self._get_item_fail_records.pop(path_str, None)
        self._id_cache.add_cache(id=int(file_item.fileid), directory=path_str)
        self._id_item_cache.add_cache(
            id=int(file_item.fileid),
            item={
                "path": path_str,
                "id": int(file_item.fileid),
                "size": file_item.size,
                "modify_time": file_item.modify_time,
                "pickcode": file_item.pickcode,
                "is_dir": bool(file_item.type == "dir"),
            },
        )
        return FileItem(
            storage=self._disk_name,
            **file_item.model_dump(exclude={"storage"}),
        )

    def _get_cached_item(self, path: Path) -> Optional[FileItem]:
        """
        从正缓存获取文件项

        :param path (Path): 文件或目录路径

        :return FileItem: 缓存文件项，缓存未命中时返回 None
        """
        path_str = path.as_posix()
        file_id = self._id_cache.get_id_by_dir(path_str)
        if not file_id:
            return None

        item = self._id_item_cache.get_item(file_id)
        if not item:
            return None

        self._get_item_fail_records.pop(path_str, None)
        logger.debug(f"【P115DiskX】缓存获取: {item}")
        item_path = Path(item["path"])
        if item["is_dir"]:
            return FileItem(
                storage=self._disk_name,
                fileid=str(item["id"]),
                path=item_path.as_posix() + "/",
                name=item_path.name,
                basename=item_path.name,
                type="dir",
                modify_time=item["modify_time"],
                pickcode=item["pickcode"],
            )
        return FileItem(
            storage=self._disk_name,
            fileid=str(item["id"]),
            parent_fileid=None,
            name=item_path.name,
            basename=item_path.stem,
            extension=item_path.suffix[1:],
            type="file",
            path=item_path.as_posix(),
            size=item["size"],
            modify_time=item["modify_time"],
            pickcode=item["pickcode"],
        )

    def _query_item(self, path: Path) -> FileItem:
        """
        查询远端文件项并更新正缓存

        :param path (Path): 文件或目录路径

        :return FileItem: 查询到的文件项

        :raises FileNotFoundError: 文件或目录确认不存在
        """
        path_str = path.as_posix()
        try:
            file_id = get_id_to_path(
                client=self.client, path=path_str, **get_ios_ua_app(app=False)
            )
        except KeyError:
            file_id = get_id_to_path(
                client=self.client,
                path=path_str,
                refresh=True,
                **get_ios_ua_app(app=False),
            )
        file_item = get_attr(
            client=self.client, id=file_id, **get_ios_ua_app(app=False)
        )

        logger.debug(f"【P115DiskX】文件信息: {file_item}")
        self._get_item_fail_records.pop(path_str, None)
        self._id_cache.add_cache(id=file_item["id"], directory=path_str)
        self._id_item_cache.add_cache(
            id=file_item["id"],
            item={
                "path": path_str,
                "id": file_item["id"],
                "size": file_item["size"],
                "modify_time": file_item["mtime"],
                "pickcode": file_item["pickcode"],
                "is_dir": file_item["is_dir"],
            },
        )
        if file_item["is_dir"]:
            return FileItem(
                storage=self._disk_name,
                fileid=str(file_item["id"]),
                parent_fileid=str(file_item["parent_id"]),
                path=path_str + "/",
                name=file_item["name"],
                basename=file_item["name"],
                type="dir",
                modify_time=file_item["mtime"],
                pickcode=file_item["pickcode"],
            )
        return FileItem(
            storage=self._disk_name,
            fileid=str(file_item["id"]),
            parent_fileid=str(file_item["parent_id"]),
            name=file_item["name"],
            basename=path.stem,
            extension=path.suffix[1:],
            type="file",
            path=path_str,
            size=file_item["size"],
            modify_time=file_item["mtime"],
            pickcode=file_item["pickcode"],
        )

    def _record_get_item_failure(self, path_str: str, now: float):
        """
        记录 get_item 失败，如果连续失败3次则加入黑名单15秒

        :param path_str (str): 目录路径
        :param now (float): 当前时间戳
        """
        if path_str not in self._get_item_fail_records:
            self._get_item_fail_records[path_str] = {"count": 0, "first_fail_time": now}

        record = self._get_item_fail_records[path_str]
        if now - record["first_fail_time"] > 10:
            record["count"] = 0
            record["first_fail_time"] = now

        record["count"] += 1

        if record["count"] >= 3:
            self._get_item_blacklist[path_str] = now + 15.0
            del self._get_item_fail_records[path_str]

    def get_parent(self, fileitem: FileItem) -> Optional[FileItem]:
        """
        获取父目录

        :param fileitem (FileItem): 文件项

        :return FileItem: 父目录文件项，如果不存在则返回 None
        """
        return self.get_item(Path(fileitem.path).parent)

    def delete(self, fileitem: FileItem) -> bool:
        """
        删除文件或目录
        此操作将文件移动到回收站，不会永久删除

        :param fileitem (FileItem): 要删除的文件项

        :return bool: 删除成功返回 True，失败返回 False
        """
        self._delete_rate_limiter.acquire()

        try:
            self._delete_call_counter = (self._delete_call_counter + 1) % 2
            if self._delete_call_counter == 0:
                resp = self.client.fs_delete(
                    fileitem.fileid, **get_ios_ua_app(app=False)
                )
            else:
                resp = self.client.fs_delete_app(fileitem.fileid, **get_ios_ua_app())
            check_response(resp)
            logger.info(f"【P115DiskX】删除文件: {resp}")
            if fileitem.type == "dir":
                self._id_cache.clear()
                self._id_item_cache.clear()
            else:
                self._id_cache.remove(id=int(fileitem.fileid))
                self._id_item_cache.remove(int(fileitem.fileid))
            return True
        except Exception as e:
            logger.warn(f"【P115DiskX】删除文件错误: {e}")
            storage_chain = StorageChain()
            fileitem = FileItem(
                storage="u115",
                **fileitem.model_dump(exclude={"storage"}),
            )
            resp = storage_chain.delete_file(fileitem=fileitem)
            if resp:
                if fileitem.type == "dir":
                    self._id_cache.clear()
                    self._id_item_cache.clear()
                else:
                    self._id_cache.remove(id=int(fileitem.fileid))
                    self._id_item_cache.remove(int(fileitem.fileid))
            return resp

    def rename(self, fileitem: FileItem, name: str) -> bool:
        """
        重命名文件或目录

        :param fileitem (FileItem): 要重命名的文件项
        :param name (str): 新名称

        :return bool: 重命名成功返回 True，失败返回 False
        """
        self._rename_rate_limiter.acquire()
        try:
            self._rename_call_counter = (self._rename_call_counter + 1) % 2
            if self._rename_call_counter == 0:
                resp = self.client.fs_rename(
                    (int(fileitem.fileid), name), **get_ios_ua_app(app=False)
                )
            else:
                resp = self.client.fs_rename_app(
                    (int(fileitem.fileid), name), **get_ios_ua_app()
                )
            check_response(resp)

            if fileitem.type == "dir":
                self._id_cache.clear()
                self._id_item_cache.clear()
                return True

            old_cache_path = self._id_cache.get_dir_by_id(int(fileitem.fileid))
            if old_cache_path:
                self._id_cache.remove(id=int(fileitem.fileid))
                new_path = Path(old_cache_path).parent / name
                self._id_cache.add_cache(
                    id=int(fileitem.fileid),
                    directory=new_path.as_posix(),
                )
            old_cache_item = self._id_item_cache.get_item(int(fileitem.fileid))
            if old_cache_item:
                new_path = Path(old_cache_item["path"]).parent / name
                self._id_item_cache.add_cache(
                    id=int(fileitem.fileid),
                    item={
                        "path": new_path.as_posix(),
                        "id": old_cache_item["id"],
                        "size": old_cache_item["size"],
                        "modify_time": old_cache_item["modify_time"],
                        "pickcode": old_cache_item["pickcode"],
                        "is_dir": old_cache_item["is_dir"],
                    },
                )
            return True
        except Exception as e:
            logger.error(f"【P115DiskX】重命名文件错误: {e}")
            return False

    def download(self, fileitem: FileItem, path: Path = None) -> Optional[Path]:
        """
        下载文件，保存到本地，返回本地临时文件地址

        :param fileitem (FileItem): 要下载的文件项
        :param path (Path): 文件保存路径，如果为 None 则保存到临时目录

        :return Path: 下载成功返回本地文件路径，失败返回 None
        """
        try:
            detail = self.get_item(Path(fileitem.path))
            if not detail:
                logger.error(f"【P115DiskX】获取文件详情失败: {fileitem.name}")
                return None
            download_info = self.client.download_url(
                detail.pickcode, user_agent=settings.USER_AGENT
            )
            download_url = download_info.geturl() if download_info else None
            if not download_url:
                logger.error(f"【P115DiskX】下载链接为空: {fileitem.name}")
                return None
            local_path = _build_download_path(fileitem, path or settings.TEMP_PATH)
            if not local_path:
                logger.error(f"【P115DiskX】下载文件名无效: {fileitem.name}")
                return None
        except Exception as e:
            logger.error(f"【P115DiskX】获取下载链接失败: {fileitem.name} - {e}")
            return None

        # 获取文件大小
        file_size = detail.size

        # 初始化进度条
        logger.info(f"【P115DiskX】开始下载: {fileitem.name} -> {local_path}")
        progress_callback = transfer_process(Path(fileitem.path).as_posix())

        try:
            headers = {"user-agent": settings.USER_AGENT}
            headers.update(
                {
                    key.lower(): value
                    for key, value in (download_info.get("headers") or {}).items()
                }
            )
            with stream("GET", download_url, headers=headers) as r:
                r.raise_for_status()
                downloaded_size = 0

                with open(local_path, "wb") as f:
                    for chunk in r.iter_bytes(chunk_size=10 * 1024 * 1024):
                        if global_vars.is_transfer_stopped(fileitem.path):
                            logger.info(f"【P115DiskX】{fileitem.path} 下载已取消！")
                            r.close()
                            raise InterruptedError
                        f.write(chunk)
                        downloaded_size += len(chunk)
                        if file_size:
                            progress = (downloaded_size * 100) / file_size
                            progress_callback(progress)

                # 完成下载
                progress_callback(100)
                logger.info(f"【P115DiskX】下载完成: {fileitem.name}")
        except InterruptedError:
            if local_path.exists():
                local_path.unlink()
            return None
        except RequestError as e:
            logger.error(f"【P115DiskX】下载网络错误: {fileitem.name} - {str(e)}")
            if local_path.exists():
                local_path.unlink()
            return None
        except Exception as e:
            logger.error(f"【P115DiskX】下载失败: {fileitem.name} - {str(e)}")
            if local_path.exists():
                local_path.unlink()
            return None

        return local_path

    @staticmethod
    def _calc_sha1(filepath: Path, size: Optional[int] = None) -> str:
        """
        计算文件 SHA1

        :param filepath (Path): 文件路径
        :param size (int): 前多少字节，为 None 则计算整个文件

        :raises InterruptedError: 传输被取消
        """
        sha1 = hashes.Hash(hashes.SHA1())
        if size:
            with open(filepath, "rb") as f:
                if global_vars.is_transfer_stopped(filepath.as_posix()):
                    raise InterruptedError
                chunk = f.read(size)
            sha1.update(chunk)
            return sha1.finalize().hex()

        # 大分块读取：8KB → 8MB，并降低取消检查频率（每块查一次约 200k 次函数调用）
        chunk_size = 8 * 1024 * 1024
        path_str = filepath.as_posix()
        with open(filepath, "rb") as f:
            P115Api._hint_sequential_read(f)
            while chunk := f.read(chunk_size):
                if global_vars.is_transfer_stopped(path_str):
                    raise InterruptedError
                sha1.update(chunk)
        return sha1.finalize().hex()

    @staticmethod
    def _hint_sequential_read(fileobj) -> None:
        """
        向内核声明顺序读，触发预读以减少大文件哈希的随机停顿

        :param fileobj: 已打开的文件对象
        """
        fadvise = getattr(os, "posix_fadvise", None)
        if fadvise is None:
            return
        try:
            fadvise(fileobj.fileno(), 0, 0, os.POSIX_FADV_SEQUENTIAL)
        except (OSError, ValueError):
            pass

    @staticmethod
    def _sha1_cache_key(filepath: Path, file_stat: os.stat_result) -> str:
        """
        构造文件 SHA1 缓存键

        必须能唯一标识「当前文件内容」。仅用秒级 mtime 时，同路径、同字节数、
        且 mtime 落在同一秒内的替换文件会命中旧哈希，进而把旧文件身份用于
        115 秒传校验。因此改用：

        - 纳秒级 mtime：常规写入必然变化；
        - 纳秒级 ctime：原地覆盖并强制保留 mtime（cp -p、utime 还原）时仍会变化。
          仅在本平台 ctime 随内容变化时纳入（见 CTIME_TRACKS_CONTENT_CHANGE）；
          Windows 上 st_ctime 是创建时间，覆盖文件不改变它，拿它做失效依据会给出
          「未变化」的错误结论，因此不纳入；
        - inode：同秒同大小但被替换成新文件时变化。

        :param filepath (Path): 文件路径
        :param file_stat (os.stat_result): 文件的 os.stat 结果

        :return str: 缓存键
        """
        mtime_ns = getattr(file_stat, "st_mtime_ns", None)
        if mtime_ns is None:
            mtime_ns = int(file_stat.st_mtime * 1_000_000_000)
        inode = getattr(file_stat, "st_ino", 0)
        if not CTIME_TRACKS_CONTENT_CHANGE:
            return f"{filepath.as_posix()}:{file_stat.st_size}:{mtime_ns}:{inode}"
        ctime_ns = getattr(file_stat, "st_ctime_ns", None)
        if ctime_ns is None:
            ctime_ns = int(file_stat.st_ctime * 1_000_000_000)
        return (
            f"{filepath.as_posix()}:{file_stat.st_size}:{mtime_ns}:{ctime_ns}:{inode}"
        )

    def _get_cached_sha1(self, filepath: Path) -> Optional[str]:
        """
        读取文件 SHA1 缓存（键为路径 + 大小 + 纳秒 mtime + inode）

        读取路径只做查询，不做容量清理：写入路径已保证条目数不超过上限，
        若在查询前清空会让下一次查询必然 miss，反而使刚写入的哈希失效。

        :param filepath (Path): 文件路径

        :return str: 命中返回 SHA1，未命中返回 None
        """
        if not SHA1_CACHE_ENABLED:
            return None
        try:
            file_stat = filepath.stat()
        except OSError:
            return None
        key = self._sha1_cache_key(filepath, file_stat)
        with self._sha1_lock:
            return self._sha1_cache.get(key)

    def _store_cached_sha1(
        self, filepath: Path, value: str, expected_key: Optional[str] = None
    ) -> None:
        """
        写入文件 SHA1 缓存

        :param filepath (Path): 文件路径
        :param value (str): 计算得到的 SHA1
        :param expected_key (str): 读取开始前的缓存键。给出时只有当前文件状态
            仍与该键一致才写入，避免把旧内容的哈希挂到新状态的键上
        """
        if not SHA1_CACHE_ENABLED:
            return
        try:
            file_stat = filepath.stat()
        except OSError:
            return
        key = self._sha1_cache_key(filepath, file_stat)
        if expected_key is not None and key != expected_key:
            logger.debug(
                f"【P115DiskX】SHA1 读取期间文件状态变化，跳过缓存: {filepath.name}"
            )
            return
        with self._sha1_lock:
            if len(self._sha1_cache) >= self._sha1_cache_max:
                self._sha1_cache.clear()
            self._sha1_cache[key] = value

    def _sha1_with_cache(self, filepath: Path) -> str:
        """
        计算文件 SHA1，命中缓存时直接返回

        上传重试、重复上传同一文件（常见于秒传场景）可省去整文件哈希。

        :param filepath (Path): 文件路径

        :return str: 文件 SHA1
        """
        cached = self._get_cached_sha1(filepath)
        if cached:
            logger.debug(f"【P115DiskX】SHA1 命中缓存: {filepath}")
            return cached
        # 读取前记录文件状态，读完再比对：读取期间文件被写入或替换时，
        # 这段内容对应的哈希不能挂到新状态的键上，否则重试会拿到不匹配的值
        begin_key = None
        try:
            begin_key = self._sha1_cache_key(filepath, filepath.stat())
        except OSError:
            pass
        started = monotonic()
        value = self._calc_sha1(filepath)
        self._store_cached_sha1(filepath, value, expected_key=begin_key)
        logger.info(
            f"【P115DiskX】SHA1 计算完成: {filepath.name} "
            f"耗时 {monotonic() - started:.1f}s"
        )
        return value

    def _get_oss_token(self) -> Tuple[str, str, str, str, datetime]:
        """
        获取 OSS 上传凭证

        :return Tuple: (endpoint, access_key_id, access_key_secret, security_token, expiration_time)
        """
        token_resp = self.client.upload_gettoken(**get_ios_ua_app(app=False))
        check_response(token_resp)

        endpoint = "http://oss-cn-shenzhen.aliyuncs.com"
        access_key_id = token_resp.get("AccessKeyId")
        access_key_secret = token_resp.get("AccessKeySecret")
        security_token = token_resp.get("SecurityToken")
        expiration_str = token_resp.get("Expiration")

        # 解析过期时间
        expiration_time = datetime.fromisoformat(expiration_str.replace("Z", "+00:00"))

        return (
            endpoint,
            access_key_id,
            access_key_secret,
            security_token,
            expiration_time,
        )

    @staticmethod
    def _is_token_expiring(
        expiration_time: datetime, threshold_minutes: int = 5
    ) -> bool:
        """
        检查 token 是否即将过期

        :param expiration_time (datetime): token 过期时间
        :param threshold_minutes (int): 提前多少分钟判定为即将过期（默认 5 分钟）

        :return bool: True 表示即将过期或已过期
        """
        now = datetime.now(timezone.utc)
        remaining = (expiration_time - now).total_seconds()
        return remaining < threshold_minutes * 60

    class _LimitedReader:
        """把文件对象包装成「只读一段」的流，供 p115oss 分片上传使用。"""

        def __init__(self, fp: Any, length: int):
            self._fp = fp
            self._left = max(0, int(length))

        def read(self, size: int = -1) -> bytes:
            if self._left <= 0:
                return b""
            if size is None or size < 0 or size > self._left:
                size = self._left
            data = self._fp.read(size)
            if not data:
                self._left = 0
                return b""
            self._left -= len(data)
            return data

    def _oss_http_pool(self) -> Any:
        """
        按代理配置创建/复用 urllib3 连接池。

        p115oss 直接走 urllib3，只有给它同一个 PoolManager / ProxyManager，
        分片之间才会复用同一条 TCP 连接（否则每片重新建连、TCP 慢启动）。
        """
        cache = getattr(self, "_oss_pool_cache", None)
        if cache is None:
            cache = {}
            self._oss_pool_cache = cache
        proxies = getattr(self, "_oss_proxies", None) or {}
        url = str(proxies.get("https") or proxies.get("http") or "").strip()
        key = url or "__direct__"
        if key in cache:
            return cache[key]
        try:
            from urllib3_future import PoolManager, ProxyManager
        except Exception as e:  # noqa: BLE001 - 拿不到连接池就退回库默认
            logger.warning(f"【P115DiskX】urllib3_future 不可用，p115oss 使用默认连接：{e}")
            return None
        try:
            if url:
                pool = ProxyManager(url, num_pools=16, maxsize=64)
                logger.info("【P115DiskX】p115oss 数据面使用代理连接池")
            else:
                pool = PoolManager(num_pools=16, maxsize=64)
        except Exception as e:  # noqa: BLE001
            logger.warning(f"【P115DiskX】创建 OSS 连接池失败，改用默认连接：{e}")
            return None
        cache[key] = pool
        return pool

    def _p115oss_part_size(self, file_size: int) -> int:
        """p115oss 分片大小：按配置值，并保证分片数不超过 10000。"""
        size = max(0, int(file_size or 0))
        part = max(
            5 * 1024 * 1024,
            int(getattr(self, "_upload_part_size", 64 * 1024 * 1024)),
        )
        if size > part * 10000:
            part = -(-size // 10000)
        return part

    def _upload_via_p115oss(
        self,
        *,
        local_path: Path,
        file_size: int,
        target_name: str,
        target_path: Path,
        bucket_name: str,
        object_name: str,
        callback_info: Dict[str, Any],
        endpoint: str,
        access_key_id: str,
        access_key_secret: str,
        security_token: str,
        token_expiration: datetime,
        progress_callback: Callable[[float], None],
    ) -> Optional[FileItem]:
        """
        用 p115oss 完成 OSS 分片上传（连接复用，不做 oss2 回落）。

        与 oss2 路径的差别：所有分片共享同一个 urllib3 连接池，因此一条
        TCP 连接可以连续传多个分片；分片返回 ETag，为后续续传留出接口。
        """
        if not P115OSS_AVAILABLE:
            logger.error(
                "【P115DiskX】上传引擎=p115oss，但 p115oss 未安装；请在插件设置里切回 oss2"
            )
            return None

        session = self._oss_http_pool()
        state: Dict[str, Any] = {
            "token": {
                "AccessKeyId": access_key_id,
                "AccessKeySecret": access_key_secret,
                "SecurityToken": security_token,
                "Expiration": token_expiration.isoformat(),
            },
            "expiration": token_expiration,
        }
        token_lock = Lock()
        progress_lock = Lock()
        uploaded = {"bytes": 0}
        part_size = self._p115oss_part_size(file_size)
        concurrency = max(1, int(getattr(self, "_upload_concurrency", 2) or 1))

        logger.info(
            f"【P115DiskX】开始分片上传（p115oss 连接复用），分片大小: "
            f"{part_size // 1024 // 1024}MB"
        )
        upload_id = _p115oss_init(
            object_name,
            token=state["token"],
            bucket=bucket_name,
            endpoint=endpoint,
            params={"uploads": "1"},
            session=session,
        )

        jobs: List[Tuple[int, int, int]] = []
        offset = 0
        part_number = 1
        while offset < file_size:
            size = min(part_size, file_size - offset)
            jobs.append((part_number, offset, size))
            offset += size
            part_number += 1

        def _refresh_token() -> None:
            with token_lock:
                if not self._is_token_expiring(state["expiration"], threshold_minutes=10):
                    return
                try:
                    _ep, ak, sk, st, exp = self._get_oss_token()
                except Exception as e:  # noqa: BLE001
                    logger.warning(f"【P115DiskX】刷新 OSS Token 失败：{e}")
                    return
                state["token"] = {
                    "AccessKeyId": ak,
                    "AccessKeySecret": sk,
                    "SecurityToken": st,
                    "Expiration": exp.isoformat(),
                }
                state["expiration"] = exp
                logger.info("【P115DiskX】p115oss OSS Token 已刷新")

        def _one(job: Tuple[int, int, int]) -> Dict[str, Any]:
            part_no, part_offset, part_len = job
            if global_vars.is_transfer_stopped(local_path.as_posix()):
                raise InterruptedError("上传已取消")
            last_error: Optional[BaseException] = None
            for attempt in range(3):
                _refresh_token()
                try:
                    with open(local_path, "rb") as fp:
                        fp.seek(part_offset)
                        info = _p115oss_part(
                            object_name,
                            upload_id,
                            self._LimitedReader(fp, part_len),
                            part_number=part_no,
                            token=state["token"],
                            bucket=bucket_name,
                            endpoint=endpoint,
                            session=session,
                            timeout=self._oss_timeout,
                            # 显式给 Content-Length：不给的话 urllib3 对迭代器
                            # 用 chunked 编码，经代理时会被缓冲成「卡 20 秒、
                            # 突进 2MB」的锯齿，实测只有 0.08MB/s。
                            headers={"Content-Length": str(part_len)},
                        )
                    with progress_lock:
                        uploaded["bytes"] += part_len
                        progress_callback(
                            min(100.0, uploaded["bytes"] * 100 / max(1, file_size))
                        )
                    return info
                except InterruptedError:
                    raise
                except Exception as e:  # noqa: BLE001
                    last_error = e
                    if attempt < 2:
                        sleep(2 * (attempt + 1))
            raise RuntimeError(f"分片 {part_no} 重试用尽: {last_error}")

        def _cancel() -> None:
            try:
                _p115oss_cancel(
                    object_name,
                    upload_id,
                    token=state["token"],
                    bucket=bucket_name,
                    endpoint=endpoint,
                    session=session,
                )
            except Exception:  # noqa: BLE001 - 取消失败不影响主流程
                pass

        try:
            parts = self._run_parts_concurrently(jobs, _one, workers=concurrency)
        except InterruptedError:
            logger.info(f"【P115DiskX】{local_path} 上传已取消！")
            _cancel()
            return None
        except Exception:
            _cancel()
            raise

        parts.sort(key=lambda item: item.get("PartNumber", 0))
        result = _p115oss_complete(
            object_name,
            upload_id,
            parts,
            callback_info,
            token=state["token"],
            bucket=bucket_name,
            endpoint=endpoint,
            session=session,
        )
        if isinstance(result, dict) and result.get("error"):
            logger.error(f"【P115DiskX】{target_name} 上传失败：{result.get('error')}")
            return None
        progress_callback(100)
        logger.info(f"【P115DiskX】{target_name} 上传成功（p115oss）")
        return self.get_item(target_path)

    def upload(
        self,
        target_dir: FileItem,
        local_path: Path,
        new_name: Optional[str] = None,
    ) -> Optional[FileItem]:
        """
        上传文件到云盘

        :param target_dir (FileItem): 上传目标目录项
        :param local_path (Path): 本地文件路径
        :param new_name (str): 上传后的文件名，如果为 None 则使用本地文件名

        :return FileItem: 上传成功返回文件项，失败返回 None
        """
        if not local_path.exists() or not local_path.is_file():
            logger.error(f"【P115DiskX】本地文件不存在: {local_path}")
            return None

        if global_vars.is_transfer_stopped(local_path.as_posix()):
            logger.info(f"【P115DiskX】{local_path} 上传已取消！")
            return None

        target_name = new_name or local_path.name
        target_path = Path(target_dir.path) / target_name

        # 获取目标目录ID
        target_dir_item = self.get_folder(path=Path(target_dir.path))
        if not target_dir_item:
            logger.error(f"【P115DiskX】获取网盘目标目录 ID 失败: {target_dir.path}")
            return None
        target_pid = target_dir_item.fileid

        # 计算文件特征值（命中 SHA1 缓存时跳过整文件哈希）
        file_size = local_path.stat().st_size
        try:
            file_sha1 = self._sha1_with_cache(local_path)
        except InterruptedError:
            logger.info(f"【P115DiskX】{local_path} 上传已取消！")
            return None

        # 清理缓存
        cache_id = self._id_cache.get_id_by_dir(target_path.as_posix())
        if cache_id:
            self._id_cache.remove(id=cache_id)
            self._id_item_cache.remove(id=cache_id)

        # 初始化进度条
        logger.info(f"【P115DiskX】开始上传: {local_path} -> {target_path}")
        progress_callback = transfer_process(local_path.as_posix())

        try:
            # Step 1: 初始化上传
            def read_range_hash(range_str: str) -> str:
                """
                读取本地文件指定范围并计算 SHA1 哈希

                :param range_str: 字节范围字符串，格式为 "start-end"
                :return: 大写的 SHA1 十六进制哈希值
                """
                start, end = map(int, range_str.split("-"))
                with open(local_path, "rb") as f:
                    f.seek(start)
                    chunk = f.read(end - start + 1)
                    sha1 = hashes.Hash(hashes.SHA1())
                    sha1.update(chunk)
                    return sha1.finalize().hex().upper()

            init_resp = None
            init_max_retries = 3
            init_retry_delay = 2
            sig_invalid_handled = False
            for init_attempt in range(init_max_retries):
                init_resp = None
                try:
                    init_resp = self.client.upload_file_init(
                        filename=target_name,
                        filesize=file_size,
                        filesha1=file_sha1,
                        pid=target_pid,
                        read_range_bytes_or_hash=read_range_hash,
                    )
                    check_response(init_resp)
                    break
                except Exception as e:
                    if (
                        not sig_invalid_handled
                        and init_resp
                        and isinstance(init_resp, dict)
                        and init_resp.get("statusmsg") == "sig invalid"
                    ):
                        userkey_points_json = _CACHE_DIR / "userkey_stable_points.json"
                        if userkey_points_json.exists():
                            userkey_points_json.unlink(missing_ok=True)
                        sig_invalid_handled = True
                        continue
                    if init_attempt < init_max_retries - 1:
                        logger.warn(
                            f"【P115DiskX】初始化上传失败，"
                            f"第 {init_attempt + 1}/{init_max_retries} 次重试: {e}"
                        )
                        sleep(init_retry_delay)
                        init_retry_delay *= 2
                    else:
                        logger.error(f"【P115DiskX】初始化上传重试用尽: {e}")
                        return None
            if init_resp is None:
                return None

            if not init_resp.get("state"):
                logger.error(f"【P115DiskX】初始化上传失败: {init_resp.get('error')}")
                return None

            # 检查是否秒传成功
            if init_resp.get("reuse"):
                logger.info(f"【P115DiskX】{target_name} 秒传成功")
                progress_callback(100)
                return self.get_item(target_path)

            logger.debug(f"【P115DiskX】上传初始化结果: {init_resp}")

            # 获取上传信息
            bucket_name = init_resp.get("bucket")
            object_name = init_resp.get("object")
            callback_info = init_resp.get("callback")

            if not all([bucket_name, object_name, callback_info]):
                logger.error(f"【P115DiskX】上传信息不完整: {init_resp}")
                return None

            # Step 2: 获取OSS上传凭证
            (
                endpoint,
                access_key_id,
                access_key_secret,
                security_token,
                token_expiration,
            ) = self._get_oss_token()
            logger.info(
                f"【P115DiskX】OSS Token 过期时间: {token_expiration.strftime('%Y-%m-%d %H:%M:%S UTC')}"
            )

            # 上传引擎由插件设置选择（p115oss / oss2），不做自动回落：
            # 选了什么就用什么，失败照实报错，避免"静默换引擎"掩盖问题。
            if str(getattr(self, "_upload_engine", "oss2")).lower() == "p115oss":
                return self._upload_via_p115oss(
                    local_path=local_path,
                    file_size=file_size,
                    target_name=target_name,
                    target_path=target_path,
                    bucket_name=bucket_name,
                    object_name=object_name,
                    callback_info=callback_info,
                    endpoint=endpoint,
                    access_key_id=access_key_id,
                    access_key_secret=access_key_secret,
                    security_token=security_token,
                    token_expiration=token_expiration,
                    progress_callback=progress_callback,
                )

            # Step 3: OSS分片上传
            auth = StsAuth(
                access_key_id=access_key_id,
                access_key_secret=access_key_secret,
                security_token=security_token,
            )
            bucket = self._make_bucket(auth, endpoint, bucket_name)  # noqa
            part_size = determine_part_size(
                file_size, preferred_size=getattr(self, "_upload_part_size", 64 * 1024 * 1024)
            )

            logger.info(
                f"【P115DiskX】开始分片上传，分片大小: {part_size // 1024 // 1024}MB"
            )

            # 初始化分片上传。注意：不要传 "sequential": ""——顺序模式
            # 要求分片号严格递增，与并发分片冲突（OSS 会报 400
            # PartNotSequential，3.0.7 刚踩过这个坑）。不传时 OSS 用
            # 普通分片模式，分片可乱序上传，complete 时按分片号排序即可。
            upload_id = bucket.init_multipart_upload(
                object_name, params={"encoding-type": "url"}
            ).upload_id
            parts = []

            # 上传分片：并发度 >1 时多路并行（默认 2 路，与 CD2/Lite/CSX 的
            # 默认一致；115 风控相关，勿拉太高），否则沿用逐个上传的老路径。
            # 只并行 OSS 分片 PUT，115 API 调用次数不因此增加。
            concurrency = int(getattr(self, "_upload_concurrency", 1) or 1)
            if concurrency > 1:
                upload_state: Dict[str, Any] = {
                    "bucket": bucket,
                    "endpoint": endpoint,
                    "access_key_id": access_key_id,
                    "access_key_secret": access_key_secret,
                    "security_token": security_token,
                    "token_expiration": token_expiration,
                }
                try:
                    parts = self._upload_parts_concurrently(
                        upload_state,
                        bucket_name,
                        object_name,
                        upload_id,
                        local_path,
                        file_size,
                        part_size,
                        progress_callback,
                        concurrency,
                    )
                except InterruptedError:
                    logger.info(f"【P115DiskX】{local_path} 上传已取消！")
                    try:
                        upload_state["bucket"].abort_multipart_upload(object_name, upload_id)
                    except Exception:
                        pass
                    return None
                except Exception:
                    try:
                        upload_state["bucket"].abort_multipart_upload(object_name, upload_id)
                    except Exception:
                        pass
                    raise
                bucket = upload_state["bucket"]
            else:
                # 逐个上传分片并更新进度（老路径，保持不变）
                with open(local_path, "rb") as fileobj:
                    part_number = 1
                    offset = 0
                    while offset < file_size:
                        # 检查是否取消上传
                        if global_vars.is_transfer_stopped(local_path.as_posix()):
                            logger.info(f"【P115DiskX】{local_path} 上传已取消！")
                            bucket.abort_multipart_upload(object_name, upload_id)
                            return None

                        # 检查 token 是否即将过期（提前 5 分钟刷新）
                        if self._is_token_expiring(token_expiration, threshold_minutes=5):
                            logger.info("【P115DiskX】Token 即将过期，正在刷新...")
                            try:
                                (
                                    endpoint,
                                    access_key_id,
                                    access_key_secret,
                                    security_token,
                                    token_expiration,
                                ) = self._get_oss_token()
                                # 重新创建认证和 bucket 对象
                                auth = StsAuth(
                                    access_key_id=access_key_id,
                                    access_key_secret=access_key_secret,
                                    security_token=security_token,
                                )
                                bucket = self._make_bucket(auth, endpoint, bucket_name)  # noqa
                                logger.info(
                                    f"【P115DiskX】Token 刷新成功，新的过期时间: "
                                    f"{token_expiration.strftime('%Y-%m-%d %H:%M:%S UTC')}"
                                )
                            except Exception as e:
                                logger.error(f"【P115DiskX】刷新 Token 失败: {str(e)}")
                                bucket.abort_multipart_upload(object_name, upload_id)
                                return None

                        num_to_upload = min(part_size, file_size - offset)

                        # 上传分片：token 过期刷新后重试，网络超时/断连退避后重试
                        # （oss2 把超时、断连、DNS 等底层 requests 异常包成 RequestError，
                        # 旧代码只处理 ServerError 的 token 过期，网络错误直接放弃整个上传）
                        max_retries = 3
                        retry_delay = 2
                        for retry in range(max_retries):
                            try:
                                result = bucket.upload_part(
                                    object_name,
                                    upload_id,
                                    part_number,
                                    data=SizedFileAdapter(fileobj, num_to_upload),
                                )
                                # 读掉响应，把连接放回池里复用（否则每片新建连接）
                                self._release_part_connection(result)
                                parts.append(PartInfo(part_number, result.etag))
                                break  # 上传成功，跳出重试循环
                            except ServerError as e:
                                # 检查是否是 token 过期错误
                                error_code = getattr(e, "code", "")
                                if (
                                    error_code
                                    in ("InvalidAccessKeyId", "SecurityTokenExpired")
                                    and retry < max_retries - 1
                                ):
                                    logger.warn(
                                        f"【P115DiskX】检测到 Token 过期错误 ({error_code})，"
                                        f"正在刷新并重试..."
                                    )
                                    # 刷新 token
                                    (
                                        endpoint,
                                        access_key_id,
                                        access_key_secret,
                                        security_token,
                                        token_expiration,
                                    ) = self._get_oss_token()
                                    auth = StsAuth(
                                        access_key_id=access_key_id,
                                        access_key_secret=access_key_secret,
                                        security_token=security_token,
                                    )
                                    bucket = self._make_bucket(auth, endpoint, bucket_name)  # noqa
                                    # 需要重新定位文件指针
                                    fileobj.seek(offset)
                                    continue
                                else:
                                    # 其他错误或重试次数用尽，放弃上传
                                    logger.error(f"【P115DiskX】上传分片失败: {str(e)}")
                                    bucket.abort_multipart_upload(object_name, upload_id)
                                    raise
                            except OssRequestError as e:
                                # 网络错误（超时、断连等）：退避后重试同一分片
                                if retry < max_retries - 1:
                                    logger.warn(
                                        f"【P115DiskX】上传分片网络错误，"
                                        f"第 {retry + 1}/{max_retries} 次重试: {e}"
                                    )
                                    sleep(retry_delay)
                                    retry_delay *= 2
                                    # 分片流已部分消费，重新定位文件指针
                                    fileobj.seek(offset)
                                    continue
                                logger.error(f"【P115DiskX】上传分片失败: {str(e)}")
                                bucket.abort_multipart_upload(object_name, upload_id)
                                raise

                        # 更新偏移和分片号
                        offset += num_to_upload
                        part_number += 1

                        # 实时更新进度
                        progress = (offset * 100) / file_size
                        progress_callback(progress)
                        logger.debug(f"【P115DiskX】上传进度: {progress:.1f}%")

            # 完成上传
            progress_callback(100)

            # Step 4: 完成OSS上传并回调115服务器
            def encode_callback(cb: str) -> str:
                """
                将回调信息编码为 Base64 字符串

                :param cb: 原始回调字符串
                :return: Base64 编码后的回调字符串
                """
                return b64encode_as_string(cb)

            headers = {
                "X-oss-callback": encode_callback(callback_info["callback"]),
                "x-oss-callback-var": encode_callback(callback_info["callback_var"]),
                "x-oss-forbid-overwrite": "false",
            }

            result = bucket.complete_multipart_upload(
                object_name, upload_id, parts, headers=headers
            )

            if result.status == 200:
                logger.info(f"【P115DiskX】{target_name} 上传成功")
                return self.get_item(target_path)
            else:
                logger.error(
                    f"【P115DiskX】{target_name} 上传失败，状态码: {result.status}"
                )
                return None

        except Exception as e:
            logger.error(f"【P115DiskX】上传失败: {local_path} - {str(e)}")
            return None

    def detail(self, fileitem: FileItem) -> Optional[FileItem]:
        """
        获取文件详情

        :param fileitem (FileItem): 文件项

        :return FileItem: 包含详细信息的文件项，如果获取失败则返回 None
        """
        return self.get_item(Path(fileitem.path))

    def _find_copied_item(
        self,
        target_dir: FileItem,
        known_ids: Set[str],
        source_item: FileItem,
        max_attempts: int = 8,
    ) -> Optional[FileItem]:
        for attempt in range(max_attempts):
            children = self.list(target_dir)
            if children is not None:
                candidates = [
                    child
                    for child in children
                    if child.fileid
                    and child.fileid not in known_ids
                    and child.type == source_item.type
                ]
                same_name = [
                    child for child in candidates if child.name == source_item.name
                ]
                if len(same_name) == 1:
                    return same_name[0]
                if source_item.type == "file":
                    same_size = [
                        child for child in candidates if child.size == source_item.size
                    ]
                    if len(same_size) == 1:
                        return same_size[0]
                if len(candidates) == 1:
                    return candidates[0]
            if attempt < max_attempts - 1:
                sleep(0.5)
        return None

    def copy(self, fileitem: FileItem, path: Path, new_name: str) -> bool:
        """
        复制文件或目录到目标位置

        :param fileitem (FileItem): 要复制的文件项
        :param path (Path): 目标目录路径
        :param new_name (str): 复制后的新文件名

        :return bool: 复制成功返回 True，失败返回 False
        """
        self._copy_rate_limiter.acquire()
        try:
            parent_id = self.get_pid_by_path(path)
            if parent_id == -1:
                return False
            target_path = path.as_posix().rstrip("/") or "/"
            if target_path != "/":
                target_path = target_path + "/"
            target_dir = FileItem(
                storage=self._disk_name,
                fileid=str(parent_id),
                path=target_path,
                name=path.name if target_path != "/" else "",
                basename=path.name if target_path != "/" else "",
                type="dir",
            )
            existing_items = self.list(target_dir)
            if existing_items is None:
                return False
            known_ids = {item.fileid for item in existing_items if item.fileid}
            self._copy_call_counter = (self._copy_call_counter + 1) % 2
            if self._copy_call_counter == 0:
                resp = self.client.fs_copy(
                    fileitem.fileid, pid=parent_id, **get_ios_ua_app(app=False)
                )
            else:
                resp = self.client.fs_copy_app(
                    fileitem.fileid, pid=parent_id, **get_ios_ua_app()
                )
            check_response(resp)
            logger.debug(f"【P115DiskX】复制文件: {resp}")
            new_item = self._find_copied_item(
                target_dir=target_dir,
                known_ids=known_ids,
                source_item=fileitem,
            )
            if not new_item:
                logger.error(f"【P115DiskX】复制后未找到新增对象: {fileitem.path}")
                return False
            if new_item.name != new_name and not self.rename(new_item, new_name):
                return False
            return True
        except Exception as e:
            logger.error(f"【P115DiskX】复制文件出错: {e}")
            return False

    def move(self, fileitem: FileItem, path: Path, new_name: str) -> bool:
        """
        移动文件或目录到目标位置

        :param fileitem (FileItem): 要移动的文件项
        :param path (Path): 目标目录路径
        :param new_name (str): 移动后的新文件名

        :return bool: 移动成功返回 True，失败返回 False
        """
        self._move_rate_limiter.acquire()
        try:
            parent_id = self.get_pid_by_path(path)
            if parent_id == -1:
                return False
            self._move_call_counter = (self._move_call_counter + 1) % 2
            if self._move_call_counter == 0:
                resp = self.client.fs_move(
                    fileitem.fileid, pid=parent_id, **get_ios_ua_app(app=False)
                )
            else:
                resp = self.client.fs_move_app(
                    fileitem.fileid, pid=parent_id, **get_ios_ua_app()
                )
            check_response(resp)
            logger.debug(f"【P115DiskX】移动文件: {resp}")
            source_name = fileitem.name or Path(fileitem.path).name
            new_path = Path(path) / source_name

            if fileitem.type == "dir":
                self._id_cache.clear()
                self._id_item_cache.clear()
            else:
                old_cache_path = self._id_cache.get_dir_by_id(int(fileitem.fileid))
                if old_cache_path:
                    self._id_cache.remove(id=int(fileitem.fileid))
                    self._id_cache.add_cache(
                        id=int(fileitem.fileid),
                        directory=new_path.as_posix(),
                    )
                old_cache_item = self._id_item_cache.get_item(int(fileitem.fileid))
                if old_cache_item:
                    self._id_item_cache.add_cache(
                        id=int(fileitem.fileid),
                        item={
                            "path": new_path.as_posix(),
                            "id": old_cache_item["id"],
                            "size": old_cache_item["size"],
                            "modify_time": old_cache_item["modify_time"],
                            "pickcode": old_cache_item["pickcode"],
                            "is_dir": old_cache_item["is_dir"],
                        },
                    )

            new_item = self.get_item(new_path)
            if not new_item:
                return False
            if new_item.name != new_name and not self.rename(new_item, new_name):
                return False
            return True
        except Exception as e:
            logger.error(f"移动文件出错: {e}")
            return False

    def link(self, fileitem: FileItem, target_file: Path) -> bool:
        """
        硬链接文件
        云盘存储不支持硬链接操作

        :param fileitem (FileItem): 文件项
        :param target_file (Path): 目标文件路径

        :return bool: 始终返回 False，表示不支持此操作
        """
        return False

    def softlink(self, fileitem: FileItem, target_file: Path) -> bool:
        """
        软链接文件
        云盘存储不支持软链接操作

        :param fileitem (FileItem): 文件项
        :param target_file (Path): 目标文件路径

        :return bool: 始终返回 False，表示不支持此操作
        """
        return False

    def usage(self) -> Optional[StorageUsage]:
        """
        获取存储使用情况

        :return StorageUsage: 存储使用情况对象，包含总容量和可用容量，获取失败返回 None
        """
        try:
            resp = self.client.fs_index_info(0, **get_ios_ua_app(app=False))
            check_response(resp)
            return StorageUsage(
                total=resp["data"]["space_info"]["all_total"]["size"],
                available=int(resp["data"]["space_info"]["all_total"]["size"])
                - int(resp["data"]["space_info"]["all_use"]["size"]),
            )
        except Exception as e:
            logger.warning("【P115DiskX】获取存储使用情况失败：%s", e, exc_info=True)
            return None

    def support_transtype(self) -> dict:
        """
        支持的整理方式

        :return Dict: 支持的整理方式字典
        """
        return self.transtype

    def is_support_transtype(self, transtype: str) -> bool:
        """
        是否支持整理方式

        :param transtype (str): 整理方式 (move/copy)

        :return bool: 是否支持
        """
        return transtype in self.transtype
