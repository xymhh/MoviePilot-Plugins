# upload.py —— 上传流程：预检 → 熔断 → 秒传探针 → 分片上传 → 校验 → 记账。
"""上传流程（架构 §5.4）。

``UploadService.upload_file(local, save_path)`` 的六步：

1. 预检：客户端在位、文件存在、目录解析（带 ``IdPathCache`` 缓存）。
2. 熔断检查：熔断开则直接跳过真实上传，只放行秒传探针。
3. 秒传探针：先算 SHA1（走 ``Sha1Cache.calc``），
   ``upload_file_init(sha1, size)`` → ``reuse`` 为真即完成（零数据传输）。
4. 未命中 → ``engine.upload_with_fallback`` 分片上传（引擎三档：
   ``auto``=p115oss 首选、失败回落 oss2；``p115oss``/``oss2``=只走
   该引擎，失败不回落）。
5. 上传后校验：按大小（+ 有 sha1 时按 SHA1）对目标文件，失败按分片
   失败处理重传，不静默成功。校验开关关时只传一次、不校验
   （3.2.0；默认开，是 3.1.9 堵 0 字节假成功的防线）。
6. 完成：清目标文件缓存，熔断器记成功 / 失败。

init 阶段按 ``retry.py`` 的表重试（3 次 / 2 秒起，429 用 5 秒起步）。
本层不直接碰 p115client / oss2 的数据面，只调 ``engine`` 与
``client.upload_file_init``；目标文件查询经注入的 ``verify_fn``
（由 ``__init__.py`` 接 ``storage.get_file_item``），便于单测替换。
"""

from __future__ import annotations

import hashlib
import logging
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, Optional

from .cache import IdPathCache, Sha1Cache
from .engine import _check_response, _read_range_hash, upload_with_fallback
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

#: 校验失败后的整文件重传次数（含首次，共 2 次；避免大文件无上限重传）。
VERIFY_RETRY_ATTEMPTS = 2

__all__ = ["UploadService"]


def _split_save_path(save_path: Any) -> tuple:
    """拆目标路径为 (父目录, 文件名)。"""
    path = str(save_path or "").strip().replace("\\", "/")
    path = "/" + path.strip("/")
    parent, _, name = path.rpartition("/")
    return parent or "/", name


class UploadService:
    """115 上传流程服务：秒传优先、分片上传、上传后校验、熔断记账。

    依赖全部由构造注入（``P115Driver`` 负责组装；单测可传替身）：

    - ``client``：p115client 客户端（由 ``client.create_client`` 建）。
    - ``id_cache`` / ``item_cache`` / ``sha1_cache``：基础层缓存。
    - ``breaker``：``ratelimit.CircuitBreaker``，无则不熔断。
    - ``rate_limiter``：``ratelimit.DriveRateLimiter``，无则不 pacing。
    - ``rate_bucket``：``ratelimit.TokenBucket``（#46 上传限速），
      无则不限速；有则透传给 ``engine.upload_with_fallback``，在 oss2
      数据面 PUT pacing 处按分片字节数取令牌。
    - ``verify_fn``：``(save_path) -> dict | FileItem | None``，查目标文件
      做上传后校验；不传则只认引擎返回（``verified`` 记为 None）。
    - ``resume_store``：断点续传状态（透传给 engine 的 oss2 路径）。
  3.7.8 起只记同次 abort 后的状态，不跨次恢复（见 resume.py）。
    - ``upload_engine``：引擎三档（``auto``/``p115oss``/``oss2``，
      默认 ``auto``），透传给 ``engine.upload_with_fallback``。
    - ``verify_enabled``：上传后校验开关（默认 True）；关时只传一次、
      不校验，``verified`` 记为 None。
    - ``verify_retries``：校验失败后整文件重传总次数（含首次，
      默认 ``VERIFY_RETRY_ATTEMPTS``=2，钳制 1–5）。
    """

    def __init__(
        self,
        client: Any = None,
        *,
        id_cache: Optional[IdPathCache] = None,
        item_cache: Any = None,
        sha1_cache: Optional[Sha1Cache] = None,
        breaker: Any = None,
        rate_limiter: Any = None,
        rate_bucket: Any = None,
        partsize_mb: int = 64,
        upload_concurrency: int = 2,
        http_pool: Any = None,
        proxies: Any = None,
        resume_store: Any = None,
        verify_fn: Optional[Callable[[str], Any]] = None,
        progress_callback: Optional[Callable[[int, int], None]] = None,
        stop_event: Any = None,
        upload_engine: str = "auto",
        verify_enabled: bool = True,
        verify_retries: int = VERIFY_RETRY_ATTEMPTS,
    ) -> None:
        self.client = client
        self.id_cache = id_cache or IdPathCache()
        self.item_cache = item_cache
        self.sha1_cache = sha1_cache or Sha1Cache()
        self.breaker = breaker
        self.rate_limiter = rate_limiter
        self.rate_bucket = rate_bucket
        self.partsize_mb = max(5, min(int(partsize_mb or 64), 512))
        self.upload_concurrency = max(1, min(int(upload_concurrency or 1), 16))
        self.http_pool = http_pool
        self.proxies = proxies
        self.resume_store = resume_store
        self.verify_fn = verify_fn
        self.progress_callback = progress_callback
        self.stop_event = stop_event
        engine = str(upload_engine or "auto").strip().lower()
        self.upload_engine = engine if engine in {"auto", "p115oss", "oss2"} else "auto"
        self.verify_enabled = bool(verify_enabled)
        try:
            retries = int(verify_retries)
        except (TypeError, ValueError):
            retries = VERIFY_RETRY_ATTEMPTS
        self.verify_retries = max(1, min(retries, 5))
        self.last_error: Optional[str] = None
        self._progress_lock = threading.Lock()
        self._last_progress = 0

    # -- 内部工具 --

    def _paced_call(self, func: Callable, *args: Any, **kwargs: Any) -> Any:
        """控制面 API 调用前过共享串行门控（有 limiter 时）。

        调用前记一次 ``control:<op>``（含失败的尝试——风控看的是
        发出去的量；与旧驱动 ``drive/p115/client.py`` 的口径一致）。
        """
        _record_meter(f"control:{getattr(func, '__name__', '') or 'unknown'}")
        limiter = self.rate_limiter
        if limiter is not None:
            acquire = getattr(limiter, "acquire", None)
            if callable(acquire):
                acquire()
        return func(*args, **kwargs)

    def _check_stopped(self) -> None:
        if self.stop_event is not None and self.stop_event.is_set():
            raise InterruptedError("上传已取消")

    def _sha1(self, local_path: Path) -> str:
        """取整文件 SHA1：走 Sha1Cache.calc（命中直接返回，未命中算并缓存）。"""
        calc = getattr(self.sha1_cache, "calc", None)
        if callable(calc):
            return str(calc(local_path))
        cached = self.sha1_cache.get(local_path)
        if cached:
            return str(cached)
        digest = hashlib.sha1()
        with open(local_path, "rb") as handle:
            while True:
                chunk = handle.read(8 * 1024 * 1024)
                if not chunk:
                    break
                digest.update(chunk)
                self._check_stopped()
        return digest.hexdigest().upper()

    def _resolve_pid(self, parent_dir: str, create: bool = True) -> int:
        """解析目标父目录 ID（带缓存；缺失且 create 时建目录）。

        ``fs_dir_getid`` 带 iOS UA（web 接口，app=False）。
        """
        cached = self.id_cache.get_id_by_dir(parent_dir)
        if cached:
            return int(cached)
        resp = self._paced_call(
            self.client.fs_dir_getid, parent_dir, **get_ios_ua_app(app=False)
        )
        _check_response(resp)
        data = resp.get("data") if isinstance(resp, dict) else None
        pid = None
        if isinstance(data, dict):
            pid = data.get("cid") or data.get("id") or data.get("file_id")
        if pid is None and isinstance(resp, dict):
            pid = resp.get("cid") or resp.get("id")
        if pid is None and create:
            resp = self._paced_call(
                self.client.fs_makedirs, parent_dir, pid=0
            )
            _check_response(resp)
            return self._resolve_pid(parent_dir, create=False)
        if pid is None:
            raise RuntimeError(f"解析目录 ID 失败：{parent_dir}，响应：{resp}")
        pid = int(pid)
        self.id_cache.add_cache(id=pid, directory=parent_dir)
        return pid

    def _clear_target_cache(self, save_path: str) -> None:
        """清目标文件缓存（目录 ID + 文件详情）。"""
        try:
            self.id_cache.remove(directory=save_path)
        except Exception:  # noqa: BLE001 - 缓存清理失败不影响主流程
            pass
        if self.item_cache is not None:
            try:
                cached_id = None
                try:
                    cached_id = self.id_cache.get_id_by_dir(save_path)
                except Exception:  # noqa: BLE001
                    cached_id = None
                if cached_id:
                    self.item_cache.remove(id=int(cached_id))
            except Exception:  # noqa: BLE001
                pass

    def _monotonic_progress(self, uploaded: int, total: int) -> None:
        """进度回调单调保护：并发分片交错上报、重传回落时只放行递增值。"""
        callback = self.progress_callback
        if callback is None:
            return
        with self._progress_lock:
            if uploaded < self._last_progress:
                return
            self._last_progress = uploaded
        try:
            callback(uploaded, total)
        except Exception:  # noqa: BLE001 - 进度回调异常不影响上传
            pass

    # -- 秒传探针 --

    def _probe_init(
        self, filename: str, file_size: int, sha1: str, pid: int,
        local_path: Optional[Path] = None,
        range_hash_fn: Optional[Callable[[str], str]] = None,
    ) -> Dict[str, Any]:
        """``upload_file_init`` 按 init 策略表重试（3 次 / 2 秒起）。

        含 ``sig invalid`` 特判：响应 ``statusmsg`` 为该值时删掉
        p115client 缓存的 ``userkey_stable_points.json`` 后再试一次。
        ``range_hash_fn`` 为空时按 ``local_path`` 生成范围哈希回调；
        两者都为空（如纯探针无本地文件）时传一个如实抛错的回调——
        服务端不抽查范围时探针正常成功，抽查时探针失败而非静默造假。
        返回原始 init 响应 dict。
        """
        attempts = int(UPLOAD_RETRY_POLICY["init"]["attempts"])
        sig_invalid_handled = False
        last_error: Optional[Exception] = None
        last_resp: Optional[Any] = None
        if range_hash_fn is None:
            if local_path is not None:
                range_hash_fn = _read_range_hash(local_path)
            else:
                def range_hash_fn(range_str: str) -> str:  # noqa: F811
                    raise RuntimeError(
                        "服务端要求范围哈希，但本次探针无本地文件可读"
                    )
        for attempt in range(1, attempts + 1):
            self._check_stopped()
            try:
                resp = self._paced_call(
                    self.client.upload_file_init,
                    filename=filename,
                    filesize=file_size,
                    filesha1=sha1,
                    pid=int(pid),
                    read_range_bytes_or_hash=range_hash_fn,
                )
                last_resp = resp
                _check_response(resp)
                if not resp.get("state", True):
                    raise RuntimeError(f"上传初始化失败：{resp.get('error') or resp}")
                return resp
            except Exception as error:  # noqa: BLE001 - 按表重试
                last_error = error
                if is_rate_limit_error(error):
                    _record_meter("upload:429")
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
                    except Exception:  # noqa: BLE001
                        pass
                if attempt < attempts:
                    delay = retry_delay(
                        "init", attempt, rate_limited=is_rate_limit_error(error)
                    )
                    logger.warning(
                        "上传初始化失败，第 %d/%d 次重试（%.1fs 后）：%s",
                        attempt, attempts, delay, error,
                    )
                    if self.stop_event is not None:
                        if self.stop_event.wait(timeout=delay):
                            raise InterruptedError("上传已取消")
                    else:
                        time.sleep(delay)
        raise RuntimeError(f"上传初始化重试用尽：{last_error}")

    def rapid_upload(self, sha1: str, size: int, target: str) -> Dict[str, Any]:
        """秒传探针（纯 API，不传数据、不走代理）。

        ``target`` 为目标完整路径；返回 ``{reused, file_id, init_resp,
        error}``。``reused`` 为真即服务端已有该文件。熔断开时也放行
        （探针不受熔断影响）。
        """
        if self.client is None:
            return {"reused": False, "file_id": None, "init_resp": None,
                    "error": "115 客户端未初始化"}
        parent_dir, filename = _split_save_path(target)
        try:
            pid = self._resolve_pid(parent_dir)
            init_resp = self._probe_init(
                filename, int(size), str(sha1).upper(), pid,
                local_path=None,
            )
        except Exception as error:  # noqa: BLE001 - 探针失败即未命中
            _record_meter("rapid:miss")
            return {"reused": False, "file_id": None, "init_resp": None,
                    "error": str(error)}
        reused = bool(init_resp.get("reuse"))
        _record_meter("rapid:hit" if reused else "rapid:miss")
        return {"reused": reused, "file_id": None, "init_resp": init_resp,
                "error": None}

    # -- 上传后校验 --

    def _verify(self, save_path: str, file_size: int, sha1: Optional[str]) -> Dict[str, Any]:
        """上传后校验：目标文件存在且大小一致（有 sha1 时再对 SHA1）。

        返回 ``{ok, verified, file_id, error}``；``verified`` 为 None 表示
        无 verify_fn、无法校验（调用方不得把这种情况当成功校验）。
        """
        if self.verify_fn is None:
            return {"ok": True, "verified": None, "file_id": None, "error": None}
        try:
            item = self.verify_fn(save_path)
        except Exception as error:  # noqa: BLE001 - 查询失败即校验失败
            return {"ok": False, "verified": False, "file_id": None,
                    "error": f"校验查询失败：{error}"}
        if item is None:
            return {"ok": False, "verified": False, "file_id": None,
                    "error": "上传后目标文件不存在"}
        if isinstance(item, dict):
            size = item.get("size")
            file_id = item.get("fileid") or item.get("file_id") or item.get("id")
            remote_sha1 = item.get("sha1") or item.get("file_sha1")
        else:
            size = getattr(item, "size", None)
            file_id = getattr(item, "fileid", None) or getattr(item, "id", None)
            remote_sha1 = getattr(item, "sha1", None)
        if size is not None and int(size) != int(file_size):
            return {"ok": False, "verified": False, "file_id": file_id,
                    "error": f"校验失败：大小不一致（本地 {file_size}，远端 {size}）"}
        if sha1 and remote_sha1 and str(remote_sha1).upper() != str(sha1).upper():
            return {"ok": False, "verified": False, "file_id": file_id,
                    "error": "校验失败：SHA1 不一致"}
        return {"ok": True, "verified": True, "file_id": file_id, "error": None}

    # -- 主入口 --

    def upload_file(
        self, local_path: Any, save_path: Any,
        sha1: Optional[str] = None, size: Optional[int] = None,
    ) -> Dict[str, Any]:
        """上传本地文件到 115（秒传优先，分片上传，上传后校验）。

        返回 ``{success, file_id, reused, bytes_uploaded, error,
        engine, verified}``；失败时 ``success`` 为 False 且 ``error``
        写明原因，绝不静默成功。
        """
        local_path = Path(local_path)
        save_path = str(save_path or "").strip().replace("\\", "/")
        save_path = "/" + save_path.strip("/")
        self.last_error = None
        self._last_progress = 0
        result: Dict[str, Any] = {
            "success": False, "file_id": None, "reused": False,
            "bytes_uploaded": 0, "error": None, "engine": None,
            "verified": None,
        }

        # ① 预检。
        if self.client is None:
            result["error"] = "115 客户端未初始化"
            self.last_error = result["error"]
            return result
        if not local_path.exists() or not local_path.is_file():
            result["error"] = f"本地文件不存在：{local_path}"
            self.last_error = result["error"]
            return result
        file_size = int(size) if size is not None else local_path.stat().st_size
        parent_dir, filename = _split_save_path(save_path)
        try:
            self._check_stopped()
            pid = self._resolve_pid(parent_dir)
            file_sha1 = str(sha1).upper() if sha1 else self._sha1(local_path)
        except InterruptedError:
            result["error"] = "上传已取消"
            self.last_error = result["error"]
            return result
        except Exception as error:  # noqa: BLE001 - 预检失败即整任务失败
            result["error"] = f"预检失败：{error}"
            self.last_error = result["error"]
            if self.breaker is not None:
                self.breaker.record_failure()
            return result

        # ② 熔断检查：开则只放行秒传探针。
        breaker_open = False
        if self.breaker is not None:
            try:
                breaker_open = not self.breaker.can_upload()
            except Exception:  # noqa: BLE001 - 熔断器异常不阻塞上传
                breaker_open = False

        # ③ 秒传探针。
        try:
            init_resp = self._probe_init(
                filename, file_size, file_sha1, pid, local_path
            )
        except InterruptedError:
            result["error"] = "上传已取消"
            self.last_error = result["error"]
            return result
        except Exception as error:  # noqa: BLE001 - 探针失败不直接判任务失败
            logger.warning("秒传探针失败，改走分片上传：%s", error)
            init_resp = None
        if init_resp is not None and init_resp.get("reuse"):
            logger.info("秒传成功：%s（零数据传输）", filename)
            _record_meter("rapid:hit")
            _record_meter("upload:success", bytes_=0)
            self._clear_target_cache(save_path)
            if self.breaker is not None:
                self.breaker.record_success()
            result.update({
                "success": True, "reused": True, "bytes_uploaded": 0,
                "engine": "rapid", "verified": True,
            })
            return result
        _record_meter("rapid:miss")
        if breaker_open:
            remaining = 0.0
            if self.breaker is not None:
                try:
                    remaining = self.breaker.cooldown_remaining()
                except Exception:  # noqa: BLE001
                    remaining = 0.0
            result["error"] = f"熔断器开启中（剩余冷却 {remaining:.0f}s），跳过真实上传"
            result["breaker_open"] = True
            self.last_error = result["error"]
            return result

        # ④ 未命中 → 分片上传；⑤ 上传后校验（失败按分片失败处理重传）。
        # 校验开关关时只传一次、不校验（3.2.0；默认开，关是用户显式选择）。
        verify_attempts = int(self.verify_retries) if self.verify_enabled else 1
        last_error: Optional[str] = None
        for attempt in range(1, verify_attempts + 1):
            try:
                self._check_stopped()
                engine_result = upload_with_fallback(
                    self.client, local_path, save_path,
                    partsize_mb=self.partsize_mb,
                    http_pool=self.http_pool,
                    progress_callback=self._monotonic_progress,
                    stop_event=self.stop_event,
                    engine=self.upload_engine,
                    pid=pid, sha1=file_sha1, init_resp=init_resp,
                    concurrency=self.upload_concurrency,
                    proxies=self.proxies,
                    resume_store=self.resume_store,
                    resume_key=f"{save_path}:{file_size}:{file_sha1}",
                    rate_bucket=self.rate_bucket,
                )
            except InterruptedError:
                result["error"] = "上传已取消"
                self.last_error = result["error"]
                return result
            except Exception as error:  # noqa: BLE001 - 引擎失败即整任务失败
                last_error = str(error)
                logger.error("分片上传失败：%s - %s", local_path, error)
                break
            result["engine"] = engine_result.get("engine")
            if engine_result.get("reused"):
                self._clear_target_cache(save_path)
                if self.breaker is not None:
                    self.breaker.record_success()
                _record_meter("upload:success", bytes_=0)
                result.update({
                    "success": True, "reused": True, "bytes_uploaded": 0,
                    "verified": True,
                })
                return result
            if not self.verify_enabled:
                # 校验已关闭：引擎成功即成功，verified 记 None（未校验）。
                self._clear_target_cache(save_path)
                if self.breaker is not None:
                    self.breaker.record_success()
                _record_meter("upload:success", bytes_=file_size)
                result.update({
                    "success": True,
                    "file_id": None,
                    "bytes_uploaded": file_size,
                })
                logger.info("上传成功（未校验）：%s -> %s", local_path, save_path)
                return result
            verify = self._verify(save_path, file_size, file_sha1)
            result["verified"] = verify.get("verified")
            if verify.get("ok"):
                self._clear_target_cache(save_path)
                if self.breaker is not None:
                    self.breaker.record_success()
                _record_meter("upload:success", bytes_=file_size)
                result.update({
                    "success": True,
                    "file_id": verify.get("file_id"),
                    "bytes_uploaded": file_size,
                })
                logger.info("上传成功：%s -> %s", local_path, save_path)
                return result
            last_error = str(verify.get("error") or "上传后校验失败")
            logger.warning(
                "上传后校验失败（第 %d/%d 次）：%s",
                attempt, verify_attempts, last_error,
            )
            if attempt < verify_attempts:
                init_resp = None  # 重传时重新探针（可能已秒传命中）

        # ⑥ 记账：终态失败。
        result["error"] = last_error or "上传失败（未知原因）"
        self.last_error = result["error"]
        _record_meter("upload:failure")
        if self.breaker is not None:
            self.breaker.record_failure()
        return result
