# service.py —— 115 本地上传业务服务：协议适配 + 全局上传队列。
"""115 本地上传业务服务（重构阶段 B，``upload`` 顶层包）。

``UploadService`` 是旧 ``drive/p115/upload.py``（``P115UploadService``，
已删）的收敛替代：只做协议适配与排队，不再实现任何上传引擎。

- 上传引擎以阶段 A 的 ``driver-p115`` 为准（p115oss 首选 → oss2 备选，
  分片默认 64MB，上传后校验 + 校验失败整文件重传）：本层只调
  ``driver.upload_file``，把它的 dict 结果折成协议要的 bool。
- 实现 ``core/cloud.py`` 的 ``LocalUploadOperations`` 协议：
  ``upload_file(local_path, save_path, target_name="", file_sha1="",
  progress_callback=None) -> bool``，失败时 ``last_error`` 写明原因
  （调用方只判 bool 并读 ``last_error``）。
- 另有 dict 形态 ``upload(local_path, save_path, sha1=None)``，
  直接返回驱动的 dict（供新调用方用）。
- 全局上传队列（架构 §6.1）：模块级文件信号量，默认 2（取
  ``cross_transfer_upload_concurrency`` 配置，钳制 1-16），所有
  ``upload_file`` / ``upload`` 调用共用；驱动内部的分片并发是另一层，
  不管。并发上限改了就重建信号量（重建瞬间在途的槽位可能短暂超限，
  只影响排队精度，不影响正确性）。
- 驱动懒解析：构造时驱动可能还没建好（``CloudDriveManager`` 建
  provider 在先，壳 ``_init_driver_p115`` 建驱动在后），支持
  ``bind_driver(driver)`` + 可选构造参数 ``driver_getter``（零参
  callable）；未绑定时所有方法返回失败值不抛错。
- 刻意不实现秒传探针（``try_rapid_upload`` /
  ``try_rapid_upload_by_hash`` / ``rapid_requires_local_file``）：
  那三个只服务于将被删掉的 ``LocalRapidUploadAdapter``，115 秒传由
  驱动内部的 ``upload_file`` 流程自己先探针（命中即零传输返回），
  本层不需要也不应该再探一次。过渡期内适配器包着本服务时缺方法会
  优雅降级（返回未命中，不抛错）。

依赖全部由构造注入（plain 类，不挂插件实例，不用 OwnerDelegator）；
本模块只依赖标准库，驱动以鸭子类型传入，便于单测替换。
"""

from __future__ import annotations

import contextlib
import logging
import threading
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, Optional

logger = logging.getLogger(__name__)

#: 驱动未就绪时 ``upload_file`` / ``upload`` 返回的失败原因。
DRIVER_NOT_READY = "驱动未就绪"

__all__ = ["UploadService", "DRIVER_NOT_READY"]


def _clamp_concurrency(value: Any, default: int = 2) -> int:
    """并发上限钳制到 1-16；解析失败时用默认值。"""
    try:
        number = int(value)
    except (TypeError, ValueError):
        number = int(default)
    return max(1, min(number, 16))


#: 全局上传队列：模块级信号量 + 重建锁（所有实例共用）。
_QUEUE_LOCK = threading.Lock()
_QUEUE_SEMAPHORE: Optional[threading.BoundedSemaphore] = None
_QUEUE_LIMIT: Optional[int] = None


@contextlib.contextmanager
def _queue_slot(limit: int) -> Iterator[None]:
    """占一个全局文件级上传槽位；上限变了就重建信号量。"""
    global _QUEUE_SEMAPHORE, _QUEUE_LIMIT
    with _QUEUE_LOCK:
        if _QUEUE_SEMAPHORE is None or _QUEUE_LIMIT != limit:
            _QUEUE_SEMAPHORE = threading.BoundedSemaphore(limit)
            _QUEUE_LIMIT = limit
        semaphore = _QUEUE_SEMAPHORE
    semaphore.acquire()
    try:
        yield
    finally:
        semaphore.release()


def _join_target(save_path: Any, target_name: str) -> str:
    """保存目录 + 目标文件名 → 归一化的完整目标路径。"""
    directory = str(save_path or "").strip().replace("\\", "/")
    return "/" + f"{directory.strip('/')}/{target_name}".strip("/")


class UploadService:
    """115 本地上传服务：协议适配（bool）+ dict API + 全局队列。

    构造参数：

    - ``driver``：已建好的 ``P115Driver``（可空，未绑定时方法返回失败值）。
    - ``driver_getter``：零参 callable，懒取驱动（provider 注册时驱动
      尚未建好就用它兜底）；``bind_driver`` 绑定的驱动优先于它。
    - ``concurrency``：文件级并发上限（默认 2，钳制 1-16）。
    - ``concurrency_getter``：零参 callable，懒取并发上限（provider 用
      它读 manager 上由壳注入的 ``_cross_transfer_upload_concurrency``，
      改配置即生效，不用重建服务）。

    全部方法都是实例方法；``last_error`` 是普通属性（旧实现是同名
    property，调用方只读，行为一致）。
    """

    def __init__(
        self,
        driver: Any = None,
        *,
        driver_getter: Optional[Callable[[], Any]] = None,
        concurrency: int = 2,
        concurrency_getter: Optional[Callable[[], Any]] = None,
    ) -> None:
        self._driver = driver
        self._driver_getter = driver_getter
        self._concurrency = _clamp_concurrency(concurrency)
        self._concurrency_getter = concurrency_getter
        #: 最近一次 ``upload_file`` / ``upload`` 失败的原因（成功时为空串）。
        self.last_error: str = ""

    # -- 驱动绑定 --

    def bind_driver(self, driver: Any) -> None:
        """绑定 / 解绑驱动（传 None 即解绑；驱动重建时壳重新调一次）。"""
        self._driver = driver

    def _resolve_driver(self) -> Any:
        """取当前驱动：已绑定的优先，否则调 ``driver_getter`` 现取。"""
        if self._driver is not None:
            return self._driver
        getter = self._driver_getter
        if getter is None:
            return None
        try:
            return getter()
        except Exception as error:  # noqa: BLE001 - 取驱动失败按未就绪处理
            logger.debug("取 115 驱动失败：%s", error)
            return None

    def _effective_concurrency(self) -> int:
        """本次上传的文件级并发上限（getter 现读，失败时用构造值）。"""
        value: Any = self._concurrency
        if self._concurrency_getter is not None:
            try:
                value = self._concurrency_getter()
            except Exception:  # noqa: BLE001 - 读配置失败用构造值
                pass
        return _clamp_concurrency(value, default=self._concurrency)

    # -- 主入口：协议 bool 形态 --

    def upload_file(
        self,
        local_path: str,
        save_path: str,
        target_name: str = "",
        file_sha1: str = "",
        progress_callback: Optional[Callable[[int, int], None]] = None,
    ) -> bool:
        """上传本地文件到 115（秒传优先，分片上传，上传后校验——都在驱动内）。

        ``save_path`` 是目标目录，``target_name`` 为空时用本地文件名。
        返回 bool；失败时 ``last_error`` 写明原因。驱动未就绪、本地文件
        不存在时不占队列槽位，直接失败。
        """
        self.last_error = ""
        driver = self._resolve_driver()
        if driver is None:
            self.last_error = DRIVER_NOT_READY
            return False
        source = Path(str(local_path or ""))
        if not source.is_file():
            self.last_error = f"本地文件不存在：{source}"
            return False
        name = str(target_name or source.name).strip() or source.name
        full_path = _join_target(save_path, name)
        upload_fn = getattr(driver, "upload_file", None)
        if not callable(upload_fn):
            self.last_error = DRIVER_NOT_READY
            return False
        sha1 = str(file_sha1 or "").strip().upper() or None
        with _queue_slot(self._effective_concurrency()):
            # 驱动的进度回调是实例属性（构造期注入），调用前临时挂上、
            # 调用后恢复；队列把并发压到个位数，串位只影响进度显示。
            upload_service = getattr(driver, "upload_service", None)
            previous_callback = None
            if upload_service is not None and progress_callback is not None:
                previous_callback = getattr(
                    upload_service, "progress_callback", None
                )
                upload_service.progress_callback = progress_callback
            try:
                result = upload_fn(source, full_path, sha1=sha1)
            except Exception as error:  # noqa: BLE001 - 驱动抛错即本次失败
                self.last_error = f"上传异常：{error}"
                return False
            finally:
                if upload_service is not None and progress_callback is not None:
                    upload_service.progress_callback = previous_callback
        if not isinstance(result, dict):
            self.last_error = "驱动返回异常结果"
            return False
        if result.get("success"):
            self.last_error = ""
            return True
        self.last_error = str(result.get("error") or "上传失败（未知原因）")
        return False

    # -- 主入口：dict 形态（供新调用方） --

    def upload(
        self, local_path: Any, save_path: Any, sha1: Optional[str] = None
    ) -> Dict[str, Any]:
        """上传本地文件并原样返回驱动的 dict。

        ``save_path`` 在此是完整目标路径（含文件名，与驱动的
        ``upload_file(local, save_path)`` 签名一致）。未绑定驱动时返回
        同形失败 dict，不抛错。
        """
        failure: Dict[str, Any] = {
            "success": False, "file_id": None, "reused": False,
            "bytes_uploaded": 0, "error": DRIVER_NOT_READY, "engine": None,
            "verified": None,
        }
        driver = self._resolve_driver()
        if driver is None:
            self.last_error = DRIVER_NOT_READY
            return dict(failure)
        upload_fn = getattr(driver, "upload_file", None)
        if not callable(upload_fn):
            self.last_error = DRIVER_NOT_READY
            return dict(failure)
        with _queue_slot(self._effective_concurrency()):
            try:
                result = upload_fn(
                    local_path, save_path,
                    sha1=(str(sha1).strip().upper() if sha1 else None),
                )
            except Exception as error:  # noqa: BLE001 - 驱动抛错即本次失败
                self.last_error = f"上传异常：{error}"
                failure["error"] = self.last_error
                return failure
        if not isinstance(result, dict):
            self.last_error = "驱动返回异常结果"
            failure["error"] = self.last_error
            return failure
        if result.get("success"):
            self.last_error = ""
        else:
            self.last_error = str(result.get("error") or "上传失败（未知原因）")
        return dict(result)
