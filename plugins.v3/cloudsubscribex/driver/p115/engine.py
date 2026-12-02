# engine.py —— 115 上传引擎：p115oss 首选、oss2 备选的分片上传。
"""115 上传引擎（数据面）。

只负责把本地文件的数据传到 OSS，不做秒传探针、不做目录解析、不碰
业务状态（秒传 / 熔断 / 校验在 ``upload.py`` 的 ``UploadService``）。

- p115oss 首选：``client.upload_file(partsize, max_retries=0,
  session=共享池)``，https endpoint，整次上传复用同一连接池。
- oss2 备选：STS token → ``oss2.Bucket`` → ``init_multipart_upload``
  （明确不传 ``sequential``，避免 400 PartNotSequential）→ 并发
  ``upload_part``（每片后显式 ``resp.read()`` 归还连接）→
  ``complete_multipart_upload`` 带 115 回调。
- oss2 import 失败时该引擎不可用，只走 p115oss。
"""

from __future__ import annotations

import base64
import hashlib
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from .cache import calc_sha1
from .retry import UPLOAD_RETRY_POLICY, retry_delay, is_rate_limit_error
from .tools import get_ios_ua_app

logger = logging.getLogger(__name__)


def _record_meter(key: str, bytes_: int = 0) -> None:
    """记一笔 telemetry（阶段 E 接线：新驱动接 ``api_meter``）。

    计量是观测手段：telemetry 不可用（测试替身环境）或记录失败时
    静默跳过，绝不能影响上传本身。
    """
    try:
        from ...telemetry import api_meter
    except Exception:  # noqa: BLE001 - 计量缺失不影响上传
        return
    try:
        api_meter.record(key, bytes_=bytes_)
    except Exception:  # noqa: BLE001
        pass

#: OSS 分片数上限（115/OSS 限制）。
MAX_PARTS = 10000
#: 单分片下限 5MB。
MIN_PART_SIZE = 5 * 1024 * 1024
#: oss2 Bucket 连接/读取超时取慢读档（秒）。
OSS2_CONNECT_TIMEOUT = 300
#: Token 提前刷新阈值（分钟）。
TOKEN_REFRESH_AHEAD_MINUTES = 5
#: Token 过期错误码（不计普通重试、不触发熔断计数）。
TOKEN_EXPIRED_CODES = ("InvalidAccessKeyId", "SecurityTokenExpired")

try:
    import oss2
    from oss2 import SizedFileAdapter, StsAuth
    from oss2 import determine_part_size as _oss2_determine_part_size
    from oss2.exceptions import OssError as _OssError
    OSS2_AVAILABLE = True
except ImportError:  # oss2 未声明为必需依赖：失败只回落 p115oss
    oss2 = None  # type: ignore[assignment]
    SizedFileAdapter = None  # type: ignore[assignment]
    StsAuth = None  # type: ignore[assignment]
    _oss2_determine_part_size = None
    _OssError = None  # type: ignore[assignment]
    OSS2_AVAILABLE = False

__all__ = [
    "OSS2_AVAILABLE",
    "MAX_PARTS",
    "determine_part_size",
    "is_token_expired_error",
    "upload_via_p115oss",
    "upload_via_oss2",
    "upload_with_fallback",
]


def determine_part_size(file_size: int, preferred_size: int) -> int:
    """定分片大小：不小于 5MB，并保证分片数 <= 10000。

    文件过大时自动放大分片（向上取整），与 P115DiskX 的
    ``_p115oss_part_size`` / oss2 的 ``determine_part_size`` 同款语义。
    """
    size = max(0, int(file_size or 0))
    part = max(MIN_PART_SIZE, int(preferred_size or MIN_PART_SIZE))
    if size > part * MAX_PARTS:
        part = -(-size // MAX_PARTS)
    return part


def is_token_expired_error(error: Any) -> bool:
    """是否为 STS Token 过期错误（oss2 ServerError 的 code 字段）。"""
    code = getattr(error, "code", "")
    if code in TOKEN_EXPIRED_CODES:
        return True
    text = str(error or "")
    return any(name in text for name in TOKEN_EXPIRED_CODES)


def _check_response(resp: Any) -> None:
    """115 API 响应检查：dict 且 state 为假即抛错。"""
    if isinstance(resp, dict) and not resp.get("state", True):
        raise RuntimeError(f"115 接口返回失败：{resp.get('error') or resp}")


def _split_save_path(save_path: Any) -> Tuple[str, str]:
    """拆目标路径为 (父目录, 文件名)。"""
    path = str(save_path or "").strip().replace("\\", "/")
    path = "/" + path.strip("/")
    parent, _, name = path.rpartition("/")
    return parent or "/", name


def _resolve_pid(client: Any, parent_dir: str) -> int:
    """用 ``fs_dir_getid`` 解析父目录 ID（不建目录，建目录归上层）。

    带 iOS UA（web 接口，app=False；P115DiskX 的 get_pid 路同款）。
    """
    resp = client.fs_dir_getid(parent_dir, **get_ios_ua_app(app=False))
    _check_response(resp)
    data = resp.get("data") if isinstance(resp, dict) else None
    pid = None
    if isinstance(data, dict):
        pid = data.get("cid") or data.get("id") or data.get("file_id")
    if pid is None and isinstance(resp, dict):
        pid = resp.get("cid") or resp.get("id")
    if pid is None:
        raise RuntimeError(f"解析目录 ID 失败：{parent_dir}，响应：{resp}")
    return int(pid)


def _read_range_hash(local_path: Path) -> Callable[[str], str]:
    """造 read_range_bytes_or_hash 回调：按服务端给的字节范围算 SHA1（大写）。"""

    def _hash_range(range_str: str) -> str:
        start, end = (int(part) for part in str(range_str).split("-", 1))
        with open(local_path, "rb") as handle:
            handle.seek(start)
            chunk = handle.read(end - start + 1)
        digest = hashlib.sha1()
        digest.update(chunk)
        return digest.hexdigest().upper()

    return _hash_range


def _sleep_or_raise(seconds: float, stop_event: Any) -> None:
    """可中断的 sleep：stop_event 置位即抛 InterruptedError。"""
    if seconds <= 0:
        return
    if stop_event is None:
        time.sleep(seconds)
        return
    if stop_event.wait(timeout=seconds):
        raise InterruptedError("上传已取消")


def _check_stopped(stop_event: Any) -> None:
    if stop_event is not None and stop_event.is_set():
        raise InterruptedError("上传已取消")


class _ProgressReader:
    """按读取量回报进度的文件包装，供 ``client.upload_file`` 使用。

    ``progress_callback`` 的约定是 ``(uploaded_bytes, total_bytes)``；
    这里把字节进度换算后透传（回调异常不影响上传）。
    """

    def __init__(self, fp: Any, total: int, callback: Optional[Callable[[int, int], None]]):
        self._fp = fp
        self._total = max(1, int(total or 0))
        self._read = 0
        self._cb = callback

    def read(self, size: int = -1) -> bytes:
        data = self._fp.read(size)
        if data and self._cb is not None:
            self._read += len(data)
            try:
                self._cb(min(self._read, self._total), self._total)
            except Exception:  # noqa: BLE001 - 进度回调异常不影响上传
                pass
        return data

    def seek(self, *args: Any) -> Any:
        return self._fp.seek(*args)

    def tell(self) -> int:
        return self._fp.tell()


def upload_via_p115oss(
    client: Any,
    local_path: Any,
    save_path: Any,
    partsize_mb: int = 64,
    http_pool: Any = None,
    progress_callback: Optional[Callable[[int, int], None]] = None,
    stop_event: Any = None,
    pid: Optional[int] = None,
    sha1: Optional[str] = None,
    **kwargs: Any,
) -> Dict[str, Any]:
    """用 p115oss（``client.upload_file``）上传一次。

    p115client 内部默认 endpoint 是 https（oss-cn-shenzhen），整次上传
    共用 ``http_pool``（urllib3 PoolManager/ProxyManager），分片之间复用
    同一 TCP 连接。``max_retries=0`` 交给库内，本层不重试——重试由调用方
    （``UploadService``）按整文件策略表做。

    ``pid`` / ``sha1`` 为空时本函数自行解析/计算（上层已算好时传入可省
    一次 API 调用与一次整文件哈希）。返回 dict：``success`` /
    ``engine`` / ``reused`` / ``bytes_uploaded`` / ``response`` /
    ``file_id``（本层不查目标文件，恒为 None，由上层校验步补）/
    ``error``。
    """
    local_path = Path(local_path)
    file_size = local_path.stat().st_size
    parent_dir, filename = _split_save_path(save_path)
    _check_stopped(stop_event)
    if pid is None:
        pid = _resolve_pid(client, parent_dir)
    if sha1 is None:
        sha1 = calc_sha1(local_path)
    part_size = determine_part_size(file_size, int(partsize_mb or 64) * 1024 * 1024)
    call_kwargs: Dict[str, Any] = {"max_retries": 0}
    if http_pool is not None:
        call_kwargs["session"] = http_pool
    logger.info(
        "开始上传（p115oss）：%s -> %s，分片 %dMB",
        local_path, save_path, part_size // 1024 // 1024,
    )
    try:
        with open(local_path, "rb") as fp:
            response = client.upload_file(
                _ProgressReader(fp, file_size, progress_callback),
                pid=int(pid),
                filename=filename,
                filesha1=sha1,
                filesize=file_size,
                partsize=part_size,
                **call_kwargs,
            )
        _check_response(response)
    except InterruptedError:
        raise
    except Exception as error:  # noqa: BLE001 - 原错交给调用方决定回落
        logger.warning("p115oss 上传失败：%s - %s", local_path, error)
        if is_rate_limit_error(error):
            _record_meter("upload:429")
        raise
    if progress_callback is not None:
        try:
            progress_callback(file_size, file_size)
        except Exception:  # noqa: BLE001
            pass
    reused = bool(isinstance(response, dict) and response.get("reuse"))
    logger.info("上传成功（p115oss）：%s（秒传=%s）", filename, reused)
    _record_meter("p115oss:file", bytes_=0 if reused else file_size)
    return {
        "success": True,
        "engine": "p115oss",
        "reused": reused,
        "bytes_uploaded": 0 if reused else file_size,
        "response": response,
        "file_id": None,
        "error": None,
    }


def _get_oss_token(client: Any) -> Tuple[str, str, str, str, datetime]:
    """拿 STS 凭证：``upload_gettoken`` → (endpoint, key_id, secret, token, 过期时间)。

    endpoint 固定用 http（与 P115DiskX 同款；p115oss 路径的 https 是
    ``client.upload_file`` 内部的 OSS endpoint，与这里无关）。
    ``upload_gettoken`` 带 iOS UA（P115DiskX ``_get_oss_token`` 同款）；
    ``upload_file_init`` 不带（P115DiskX 的 init 调用也不带 UA）。
    """
    token_resp = client.upload_gettoken(**get_ios_ua_app(app=False))
    _check_response(token_resp)
    endpoint = "http://oss-cn-shenzhen.aliyuncs.com"
    expiration_raw = str(token_resp.get("Expiration") or "")
    expiration = datetime.fromisoformat(expiration_raw.replace("Z", "+00:00"))
    return (
        endpoint,
        str(token_resp.get("AccessKeyId") or ""),
        str(token_resp.get("AccessKeySecret") or ""),
        str(token_resp.get("SecurityToken") or ""),
        expiration,
    )


def _is_token_expiring(expiration: datetime, threshold_minutes: int = TOKEN_REFRESH_AHEAD_MINUTES) -> bool:
    """Token 是否即将过期（提前 5 分钟预判）。"""
    now = datetime.now(timezone.utc)
    exp = expiration if expiration.tzinfo is not None else expiration.replace(tzinfo=timezone.utc)
    return (exp - now).total_seconds() < threshold_minutes * 60


def _make_bucket(auth: Any, endpoint: str, bucket_name: str, proxies: Any = None) -> Any:
    """建 oss2.Bucket：connect_timeout 取慢读 300 秒，代理只走 OSS 数据面。"""
    kwargs: Dict[str, Any] = {"connect_timeout": OSS2_CONNECT_TIMEOUT}
    if proxies:
        kwargs["proxies"] = proxies
    return oss2.Bucket(auth, endpoint, bucket_name, **kwargs)


def _release_part_connection(result: Any) -> None:
    """把一次 upload_part 的响应读完，让底层连接回到连接池复用。

    oss2 只在响应明确带 Content-Length: 0 时才读响应放回连接；OSS 分片
    响应没带这个头时连接放不回池，每片都新建连接。这里显式读掉响应。
    """
    resp = getattr(result, "resp", None)
    if resp is None:
        return
    try:
        resp.read()
    except Exception:  # noqa: BLE001 - 读失败不影响上传结果（ETag 已拿到）
        try:
            resp.response.close()
        except Exception:  # noqa: BLE001
            pass


def _encode_callback(value: str) -> str:
    return base64.b64encode(str(value or "").encode("utf-8")).decode("ascii")


def upload_via_oss2(
    client: Any,
    local_path: Any,
    save_path: Any,
    partsize_mb: int = 64,
    http_pool: Any = None,
    progress_callback: Optional[Callable[[int, int], None]] = None,
    stop_event: Any = None,
    token_provider: Optional[Callable[[], Tuple[str, str, str, str, datetime]]] = None,
    pid: Optional[int] = None,
    sha1: Optional[str] = None,
    init_resp: Optional[Dict[str, Any]] = None,
    concurrency: int = 2,
    proxies: Any = None,
    resume_store: Any = None,
    resume_key: Optional[str] = None,
    **kwargs: Any,
) -> Dict[str, Any]:
    """用 oss2 自管分片上传一次（备选引擎）。

    流程：``upload_file_init``（init 策略表重试，含 sig invalid 特判；
    ``init_resp`` 已由上层给时跳过）→ 秒传 reuse → STS token → Bucket →
    ``init_multipart_upload``（明确不传 ``sequential``）→ 并发
    ``upload_part``（每片后显式 ``resp.read()``）→
    ``complete_multipart_upload`` 带 115 回调。

    Token 过期（InvalidAccessKeyId/SecurityTokenExpired）直接刷新重建
    Bucket 后重试同片，不计普通重试、不 sleep；并发路径下刷新在
    ``refresh_lock`` 内串行，串行路径每片前提前 5 分钟预判。分片重试用尽
    即 ``abort_multipart_upload`` 后抛错。``http_pool`` 在 oss2 路径上
    不用（oss2 走自己的 requests 会话），代理经 ``proxies`` 传入。
    """
    if not OSS2_AVAILABLE:
        raise RuntimeError("oss2 不可用（import 失败），无法使用 oss2 引擎")
    local_path = Path(local_path)
    file_size = local_path.stat().st_size
    parent_dir, filename = _split_save_path(save_path)
    _check_stopped(stop_event)
    if pid is None:
        pid = _resolve_pid(client, parent_dir)
    if sha1 is None:
        sha1 = calc_sha1(local_path)
    part_size = determine_part_size(file_size, int(partsize_mb or 64) * 1024 * 1024)
    if _oss2_determine_part_size is not None:
        try:
            part_size = _oss2_determine_part_size(
                file_size, preferred_size=part_size
            )
        except Exception:  # noqa: BLE001 - oss2 的算法不可用时用本层结果
            pass

    # -- Step 1: 初始化上传（秒传探针；上层已做过时复用其 init_resp）--
    if init_resp is None:
        init_resp = _init_upload_with_retry(
            client, filename, file_size, sha1, int(pid), local_path, stop_event
        )
    if not init_resp.get("state", True):
        raise RuntimeError(f"115 上传初始化失败：{init_resp.get('error') or init_resp}")
    if init_resp.get("reuse"):
        logger.info("秒传成功（oss2 路径）：%s", filename)
        return {
            "success": True, "engine": "oss2", "reused": True,
            "bytes_uploaded": 0, "response": init_resp,
            "file_id": None, "error": None,
        }
    data = init_resp.get("data") or {}
    bucket_name = init_resp.get("bucket") or data.get("bucket")
    object_name = init_resp.get("object") or data.get("object")
    callback_info = init_resp.get("callback") or data.get("callback") or {}
    if not (bucket_name and object_name and callback_info):
        raise RuntimeError(f"115 上传信息不完整：{init_resp}")

    # -- Step 2: STS token + Bucket --
    provider = token_provider or (lambda: _get_oss_token(client))
    endpoint, key_id, key_secret, token, expiration = provider()
    state: Dict[str, Any] = {
        "endpoint": endpoint, "token_expiration": expiration,
        "bucket": _make_bucket(
            StsAuth(key_id, key_secret, token), endpoint, bucket_name, proxies
        ),
    }
    refresh_lock = threading.Lock()

    def _refresh_token_locked() -> None:
        endpoint2, kid, secret, tok, exp = provider()
        state.update({
            "endpoint": endpoint2, "token_expiration": exp,
            "bucket": _make_bucket(
                StsAuth(kid, secret, tok), endpoint2, bucket_name, proxies
            ),
        })
        logger.info("OSS Token 已刷新")

    # -- Step 3: init_multipart_upload（不传 sequential）--
    upload_id = state["bucket"].init_multipart_upload(
        object_name, params={"encoding-type": "url"}
    ).upload_id
    logger.info(
        "开始分片上传（oss2）：%s -> %s，分片 %dMB，并发 %d",
        local_path, save_path, part_size // 1024 // 1024, max(1, int(concurrency or 1)),
    )

    # 断点续传：恢复已完成分片（part_number -> etag）。
    completed: Dict[int, str] = {}
    if resume_store is not None and resume_key:
        try:
            saved = resume_store.load(resume_key) or {}
            if saved.get("upload_id") == upload_id or saved.get("object_name") == object_name:
                completed = {
                    int(k): str(v) for k, v in (saved.get("parts") or {}).items()
                }
        except Exception:  # noqa: BLE001 - 续传状态损坏即从头传
            completed = {}
    if resume_store is not None and resume_key:
        try:
            resume_store.save(resume_key, {
                "upload_id": upload_id, "object_name": object_name,
                "bucket": bucket_name, "local_path": str(local_path),
                "size": file_size, "part_size": part_size, "parts": completed,
            })
        except Exception:  # noqa: BLE001 - 续传状态写失败不阻塞上传
            pass

    jobs: List[Tuple[int, int, int]] = []
    part_number = 1
    offset = 0
    while offset < file_size:
        size = min(part_size, file_size - offset)
        if part_number not in completed:
            jobs.append((part_number, offset, size))
        offset += size
        part_number += 1
    total_parts = part_number - 1

    progress_lock = threading.Lock()
    uploaded = {"bytes": sum(
        min(part_size, file_size - (n - 1) * part_size)
        for n in completed
    )}
    last_put = {"at": 0.0}
    put_gate = threading.Lock()
    #: #46 上传限速桶（upload_with_fallback 经 kwargs 透传；无则不限速）。
    rate_bucket = kwargs.get("rate_bucket")

    def _report_progress() -> None:
        if progress_callback is None:
            return
        try:
            progress_callback(min(uploaded["bytes"], file_size), file_size)
        except Exception:  # noqa: BLE001
            pass

    def _pace_put(size: int = 0) -> None:
        """数据面 PUT pacing：0.1 秒起步平滑 + 限速桶（#46）。

        ``rate_bucket`` 为 None（限速关，默认 0）时行为与原来完全一致；
        有桶时按分片字节数取令牌（分片大于桶容量时分段取），取不到就等
        ——吞吐被压到配置的 MB/s。取令牌在 put_gate 之外（长等待不占
        门），每 0.5 秒复查一次 stop_event，可取消。
        """
        with put_gate:
            now = time.monotonic()
            wait = 0.1 - (now - last_put["at"])
            if wait > 0:
                time.sleep(wait)
            last_put["at"] = time.monotonic()
        bucket = rate_bucket
        if bucket is None or int(size or 0) <= 0:
            return
        acquire = getattr(bucket, "acquire", None)
        if not callable(acquire):
            return
        if float(getattr(bucket, "rate", 0) or 0) <= 0:
            return
        capacity = max(1.0, float(getattr(bucket, "capacity", 0) or 0))
        remaining = int(size)
        while remaining > 0:
            _check_stopped(stop_event)
            take = min(float(remaining), capacity)
            if acquire(take, timeout=0.5):
                remaining -= int(take)

    def _upload_one(job: Tuple[int, int, int]) -> Tuple[int, str]:
        number, off, size = job
        attempts = int(UPLOAD_RETRY_POLICY["part"]["attempts"])
        for attempt in range(1, attempts + 1):
            _check_stopped(stop_event)
            _pace_put(size)
            # 串行/并发路径统一：每片前预判 Token（提前 5 分钟），过期即刷新。
            with refresh_lock:
                if _is_token_expiring(state["token_expiration"]):
                    _refresh_token_locked()
                bucket = state["bucket"]
            try:
                with open(local_path, "rb") as fileobj:
                    fileobj.seek(off)
                    result = bucket.upload_part(
                        object_name, upload_id, number,
                        data=SizedFileAdapter(fileobj, size),
                    )
                    _release_part_connection(result)
                _record_meter("oss2:part", bytes_=size)
                with progress_lock:
                    uploaded["bytes"] += size
                    _report_progress()
                if resume_store is not None and resume_key:
                    try:
                        resume_store.mark_part(resume_key, number, result.etag)
                    except Exception:  # noqa: BLE001
                        pass
                return (number, result.etag)
            except Exception as error:  # noqa: BLE001 - 按表重试 / Token 刷新
                if is_rate_limit_error(error):
                    _record_meter("upload:429")
                if is_token_expired_error(error) and attempt < attempts:
                    logger.warning(
                        "Token 过期（分片 %d），刷新后重试：%s", number, error
                    )
                    with refresh_lock:
                        _refresh_token_locked()
                    continue
                if attempt < attempts:
                    delay = retry_delay(
                        "part", attempt, rate_limited=is_rate_limit_error(error)
                    )
                    logger.warning(
                        "分片 %d 失败，第 %d/%d 次重试（%.1fs 后）：%s",
                        number, attempt, attempts, delay, error,
                    )
                    _sleep_or_raise(delay, stop_event)
                    continue
                raise
        raise RuntimeError(f"分片 {number} 重试用尽")

    parts: List[Tuple[int, str]] = [
        (n, etag) for n, etag in sorted(completed.items())
    ]
    try:
        workers = max(1, min(int(concurrency or 1), 16))
        if workers > 1 and len(jobs) > 1:
            with ThreadPoolExecutor(
                max_workers=workers, thread_name_prefix="p115-driver-upload-part"
            ) as executor:
                futures = [executor.submit(_upload_one, job) for job in jobs]
                try:
                    for future in as_completed(futures):
                        parts.append(future.result())
                except Exception:
                    for future in futures:
                        future.cancel()
                    raise
        else:
            for job in jobs:
                parts.append(_upload_one(job))
    except Exception:
        try:
            state["bucket"].abort_multipart_upload(object_name, upload_id)
        except Exception:  # noqa: BLE001 - abort 失败不掩盖原错
            pass
        if resume_store is not None and resume_key:
            try:
                resume_store.save(resume_key, {
                    "upload_id": upload_id, "object_name": object_name,
                    "bucket": bucket_name, "local_path": str(local_path),
                    "size": file_size, "part_size": part_size,
                    "parts": {n: e for n, e in parts},
                })
            except Exception:  # noqa: BLE001
                pass
        raise

    parts.sort(key=lambda item: item[0])
    if len(parts) != total_parts:
        try:
            state["bucket"].abort_multipart_upload(object_name, upload_id)
        except Exception:  # noqa: BLE001
            pass
        raise RuntimeError(
            f"分片不完整：已传 {len(parts)}/{total_parts}，已中止上传"
        )

    # -- Step 4: 完成上传并回调 115 --
    headers = {
        "X-oss-callback": _encode_callback(callback_info.get("callback", "")),
        "x-oss-callback-var": _encode_callback(callback_info.get("callback_var", "")),
        "x-oss-forbid-overwrite": "false",
    }
    part_infos = []
    if oss2 is not None:
        part_infos = [
            oss2.models.PartInfo(number, etag) for number, etag in parts
        ]
    else:  # pragma: no cover - OSS2_AVAILABLE 为真时不会走到这里
        part_infos = [{"part_number": n, "etag": e} for n, e in parts]
    result = state["bucket"].complete_multipart_upload(
        object_name, upload_id, part_infos, headers=headers
    )
    status = getattr(result, "status", None)
    if status is not None and status != 200:
        raise RuntimeError(f"115 上传完成失败，状态码：{status}")
    if resume_store is not None and resume_key:
        try:
            resume_store.clear(resume_key)
        except Exception:  # noqa: BLE001
            pass
    if progress_callback is not None:
        try:
            progress_callback(file_size, file_size)
        except Exception:  # noqa: BLE001
            pass
    logger.info("上传成功（oss2）：%s", filename)
    return {
        "success": True, "engine": "oss2", "reused": False,
        "bytes_uploaded": file_size, "response": result,
        "file_id": None, "error": None,
    }


def _init_upload_with_retry(
    client: Any,
    filename: str,
    file_size: int,
    sha1: str,
    pid: int,
    local_path: Path,
    stop_event: Any,
) -> Dict[str, Any]:
    """``upload_file_init`` 按 init 策略表重试（3 次 / 2 秒起，429 用 5 秒起步）。

    含 ``sig invalid`` 特判：删掉 p115client 缓存的
    ``userkey_stable_points.json`` 后不计重试次数再试一次。
    """
    attempts = int(UPLOAD_RETRY_POLICY["init"]["attempts"])
    sig_invalid_handled = False
    last_error: Optional[Exception] = None
    last_resp: Optional[Any] = None
    for attempt in range(1, attempts + 1):
        _check_stopped(stop_event)
        try:
            resp = client.upload_file_init(
                filename=filename,
                filesize=file_size,
                filesha1=sha1,
                pid=int(pid),
                read_range_bytes_or_hash=_read_range_hash(local_path),
            )
            last_resp = resp
            _check_response(resp)
            return resp
        except Exception as error:  # noqa: BLE001 - 按表重试
            last_error = error
            if is_rate_limit_error(error):
                _record_meter("upload:429")
            # sig invalid 藏在响应体里：状态为该值时删 p115client 缓存的
            # userkey_stable_points.json 后再试一次（不计入普通重试语义，
            # 但仍占一次 attempt，避免无上限循环）。
            if (
                not sig_invalid_handled
                and isinstance(last_resp, dict)
                and last_resp.get("statusmsg") == "sig invalid"
            ):
                try:
                    from p115client.const import _CACHE_DIR
                    points = _CACHE_DIR / "userkey_stable_points.json"
                    if points.exists():
                        points.unlink(missing_ok=True)
                    sig_invalid_handled = True
                    logger.info("已清理 userkey 缓存（sig invalid），重试初始化")
                    continue
                except Exception:  # noqa: BLE001 - 拿不到缓存目录就按普通重试
                    pass
            if attempt < attempts:
                delay = retry_delay(
                    "init", attempt, rate_limited=is_rate_limit_error(error)
                )
                logger.warning(
                    "上传初始化失败，第 %d/%d 次重试（%.1fs 后）：%s",
                    attempt, attempts, delay, error,
                )
                _sleep_or_raise(delay, stop_event)
    raise RuntimeError(f"上传初始化重试用尽：{last_error}")


def upload_with_fallback(
    client: Any,
    local_path: Any,
    save_path: Any,
    partsize_mb: int = 64,
    http_pool: Any = None,
    progress_callback: Optional[Callable[[int, int], None]] = None,
    stop_event: Any = None,
    engine: str = "auto",
    **kwargs: Any,
) -> Dict[str, Any]:
    """上传（3.2.0：按 ``engine`` 三档分支）。

    - ``auto``（默认）：p115oss 首选，失败自动回落 oss2。回落失败时
      报主路子（p115oss）的原错，不带偏异常链；回落的错误挂在原错的
      ``fallback_error`` 属性上供日志排查。oss2 不可用时不回落，
      直接报主路子的原错。
    - ``p115oss``：只走 p115oss，失败即报，不回落。
    - ``oss2``：只走 oss2，失败即报，不回落；oss2 不可用（未安装）
      时直接报明确错误，不静默回落 p115oss。
    非法值回落 ``auto``。
    """
    selected = str(engine or "auto").strip().lower()
    if selected not in {"auto", "p115oss", "oss2"}:
        logger.warning("未知上传引擎 %r，回落 auto", engine)
        selected = "auto"
    if selected == "p115oss":
        return upload_via_p115oss(
            client, local_path, save_path,
            partsize_mb=partsize_mb, http_pool=http_pool,
            progress_callback=progress_callback, stop_event=stop_event,
            **kwargs,
        )
    if selected == "oss2":
        if not OSS2_AVAILABLE:
            raise RuntimeError("oss2 引擎不可用（oss2 未安装），且当前引擎选择不回落 p115oss")
        return upload_via_oss2(
            client, local_path, save_path,
            partsize_mb=partsize_mb, http_pool=http_pool,
            progress_callback=progress_callback, stop_event=stop_event,
            **kwargs,
        )
    try:
        return upload_via_p115oss(
            client, local_path, save_path,
            partsize_mb=partsize_mb, http_pool=http_pool,
            progress_callback=progress_callback, stop_event=stop_event,
            **kwargs,
        )
    except InterruptedError:
        raise
    except Exception as primary_error:  # noqa: BLE001 - 回落 oss2
        logger.warning("p115oss 失败，回落 oss2：%s", primary_error)
        if not OSS2_AVAILABLE:
            raise primary_error
        try:
            return upload_via_oss2(
                client, local_path, save_path,
                partsize_mb=partsize_mb, http_pool=http_pool,
                progress_callback=progress_callback, stop_event=stop_event,
                **kwargs,
            )
        except InterruptedError:
            raise
        except Exception as fallback_error:  # noqa: BLE001 - 报主路子的原错
            try:
                setattr(primary_error, "fallback_error", fallback_error)
            except Exception:  # noqa: BLE001
                pass
            logger.error(
                "oss2 回落也失败，报主路子原错：%s（回落错：%s）",
                primary_error, fallback_error,
            )
            raise primary_error
