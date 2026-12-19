"""跨盘转移服务：订阅命中后的转存 / 下载编排（重构阶段 B）。

``TransferService`` 是旧 ``core/transfer.py`` 的
``CrossTransferTaskManager``（+ ``CrossDriveTransfer`` /
``LocalRapidUploadAdapter``）的收敛替代：只做编排，不再实现任何
下载/上传引擎，也不走 ``CloudDriveRegistry``。

链路（Howard 2026-12-01 12:17 纠正：只有 115 是驱动）：

- **115 来源**：文件已在 115 内，直接经驱动移进转存目录（115 内
  操作，不传数据；分享链接走 ``drive/p115/share.py`` 的分享转存能力，
  不重写）。上传/转存前先用驱动 ``find_file`` 查转存目录，同名且
  大小一致即视为已存在、跳过（记 ``reused``，不重复下载）。
- **夸克来源**：``downloader``（``QuarkDownloader``）只下载到本地
  ``download_dir``（默认 ``/downloads``），不再经驱动上传到 115——
  3.8.0 起 CSX 主链路不自己上传到 115 媒体库（Howard 2026-12-03
  11:14 定架构）：本地文件归 MP 下载器监控 + 整理链，由 MP 搬到
  115 媒体库。夸克必须走本地下载，不许直传。
- **download_only**：3.8.0 起跨盘来源恒为仅下载到本地（上传分支
  已删）；参数保留作签名兼容，传 False 也只下载到本地。成功后本地
  文件归 MP 整理所有（任务结束不删）；115 来源的文件已在 115 内时
  直接记 ``reuse``，不下载。

任务模型与旧 manager 对齐（``runtime.py`` 渲染 / ``transfer_ops.py``
读取的字段都在）：每任务一线程 + 任务 dict + 信号量
``max_concurrent``（默认 2）；进度单调；阶段 pending →
downloading → done/failed；``list()`` / ``wait(task_id)`` /
``cancel(task_id)`` / ``cancel_parent(parent_task_id)``；失败即
failed，重试靠历史重试重建任务，本层不重试；本层不发用户通知
（只调 ``on_change`` 刷新运行状态）。
3.8.0 起本层不再上传：每日上传额度预检与累加已随上传分支删除
（额度对象本身保留，p115 驱动上传仍用它，见 ``upload/service.py``；
``cross_transfer_daily_upload_limit_gb`` 配置键保留）。

转存后整理：结果落在 115 转存目录时经 ``transfer.hooks`` 的防抖
钩子触发（默认空操作，阶段 C 绑定真正整理服务）；本地下载后交
MP 整理的路径不触发。

依赖全部由构造注入（plain 类，不挂插件实例，不用 OwnerDelegator）；
驱动以鸭子类型传入（``upload_file`` / ``provider``），便于单测替换。
"""

from __future__ import annotations

import logging
import re
import time
import uuid
from pathlib import Path
from threading import Event, Lock, Semaphore, Thread
from typing import Any, Callable, Dict, List, Mapping, Optional

from ..downloader.base import normalize_file_info
from ..downloader.download import _SpeedSampler
from ..downloader.gopeed.client import GopeedPaused
from .backpressure import BackpressureGate
from .hooks import DebouncedOrganizeTrigger

logger = logging.getLogger(__name__)

__all__ = ["TransferService"]

#: 默认转存目录（产品文档 §4.4）与默认本地下载目录。
DEFAULT_TRANSFER_DIR = "/Alist/影视/moviepilot/转存"
DEFAULT_DOWNLOAD_DIR = "/downloads"

#: 每日上传额度不计入的方法（3.8.0 起本层不再上传，额度累加已删；
#: 保留常量供历史兼容，p115 驱动上传仍用额度对象本身）。
QUOTA_FREE_METHODS = frozenset({"rapid", "reuse"})

#: 本地落盘文件名清洗：去非法字符、空白折叠、截断到 200 字符（保留扩展名）。
_LOCAL_NAME_MAX_CHARS = 200


def _sanitize_local_name(name: str) -> str:
    """清洗本地落盘文件名（沿用旧缓存命名的清洗规则，简化版）。"""
    text = re.sub(r'[\\/:*?"<>|\x00-\x1f\x7f]', "_", str(name or ""))
    text = re.sub(r"\s+", " ", text).strip(" .")
    if not text:
        return ""
    suffix = Path(text).suffix
    if suffix and len(text) > _LOCAL_NAME_MAX_CHARS:
        stem = text[: -len(suffix)]
        text = stem[: max(0, _LOCAL_NAME_MAX_CHARS - len(suffix))] + suffix
    return text


def _normalize_task_media(media: Any) -> Dict[str, Any]:
    """规范化跨盘任务的媒体身份，只保留下载页投影认得的字段。

    独立跨盘任务（无归属订阅）此前不带任何媒体信息，下载页拿不到
    tmdb_id/媒体类型，投影不出海报与季集。调用方把已知的媒体身份
    传进来，任务字典就带上，下载页直接按 tmdb_id 取海报。
    （原 ``core/transfer.py`` 的 ``_normalize_task_media``，原样搬运。）
    """
    if not isinstance(media, dict):
        return {}
    normalized: Dict[str, Any] = {}
    try:
        tmdb_id = int(media.get("tmdb_id") or 0)
    except (TypeError, ValueError):
        tmdb_id = 0
    if tmdb_id > 0:
        normalized["tmdb_id"] = tmdb_id
    raw_type = getattr(media.get("media_type"), "name", media.get("media_type"))
    media_type = {
        "tv": "电视剧", "电视剧": "电视剧",
        "movie": "电影", "电影": "电影",
        # str(MediaType.TV) == "MediaType.TV" 时的形态。
        "mediatype.tv": "电视剧", "mediatype.movie": "电影",
    }.get(str(raw_type or "").strip().lower())
    if media_type:
        normalized["media_type"] = media_type
    try:
        season = int(media.get("season") or 0)
    except (TypeError, ValueError):
        season = 0
    if season > 0:
        normalized["season"] = season
    try:
        year = int(str(media.get("year") or "").strip() or 0)
    except (TypeError, ValueError):
        year = 0
    if year > 0:
        normalized["year"] = str(year)
    title = str(media.get("media_title") or media.get("title") or "").strip()
    if title:
        normalized["media_title"] = title
    episodes = media.get("target_episodes")
    if isinstance(episodes, (list, tuple, set)):
        parsed = sorted({
            int(episode)
            for episode in episodes
            if str(episode).isdigit() and int(episode) > 0
        })
        if parsed:
            normalized["target_episodes"] = parsed
    # 存量海报地址（历史记录的 image / mediainfo 的 get_poster_image）：
    # 下载页实时查 TMDB 取不到海报时（MP 自身都识别不到该媒体，如
    # LOST10 tmdb:329490 详情页 500），就用这张存量图兜底；只认
    # http(s) 绝对地址，相对路径与空串一律丢掉。
    poster = str(
        media.get("poster") or media.get("image") or ""
    ).strip()
    if poster.startswith(("http://", "https://")):
        normalized["poster"] = poster
    return normalized


class TransferService:
    """跨盘转移服务：115 内移动 / 来源下载 + 上传到 115 转存目录。

    构造参数：

    - ``driver``：已建好的 ``P115Driver``（可空，未绑定时任务直接失败）。
    - ``driver_getter``：零参 callable，懒取驱动；``bind_driver`` 绑定的
      驱动优先于它（与 ``upload.UploadService`` 同款）。
    - ``downloaders``：``{source_key: Downloader}``，现只有 ``quark``。
    - ``transfer_dir``：115 转存目录（默认 ``/Alist/影视/moviepilot/转存``）。
    - ``download_dir``：本地下载目录（配置 ``cross_transfer_download_path``，
      为空则默认 ``/downloads``；不存在则建出来）。
    - ``max_concurrent``：转移任务并发上限（默认 2，取
      ``cross_transfer_max_concurrent``，钳制 1-10）。
    - ``download_threads``：下载分片并发（默认 5，透传给下载器）。
    - ``on_change``：任务变化回调（刷新运行状态，如插件的
      ``_mark_runtime_changed``）。
    - ``organize_trigger``：整理触发（``OrganizeTrigger`` / callable /
      ``DebouncedOrganizeTrigger``；为空时默认防抖 + 空操作，阶段 C 绑定）。
    - ``organize_enabled`` / ``organize_enabled_getter``：转存后整理开关
      （读 ``organize_after_transfer``，默认开）。
    - ``backpressure_gate`` / ``backpressure_threshold_getter`` /
      ``backpressure_organize_enabled_getter``：上传背压门（Q4，3.2.0；
      见 ``transfer/backpressure.py``）。直接传 gate 实例优先；只传
      getter 时现建一个。getter 都不传时门按开关未知处理、恒关闭
      （老行为），协调员在插件壳 ``_init_transfer_service`` 里传入
      读 ``_cross_transfer_backpressure_threshold`` /
      ``_organize_after_upload`` 的 getter 后才生效。
    - ``share_transfer_115`` / ``share_transfer_115_getter``：115 分享转存
      服务（``drive/p115/share.py`` 的 ``ShareService``，鸭子类型；
      115 来源分享链接用它，不重写）。

    全部方法都是实例方法；任务字典经 ``_public`` 去掉内部字段后返回。
    """

    ACTIVE = frozenset({"pending", "running", "stopping"})

    def __init__(
        self,
        driver: Any = None,
        *,
        driver_getter: Optional[Callable[[], Any]] = None,
        downloaders: Optional[Mapping[str, Any]] = None,
        transfer_dir: str = DEFAULT_TRANSFER_DIR,
        download_dir: str = "",
        max_concurrent: int = 2,
        download_threads: int = 5,
        on_change: Optional[Callable[[], None]] = None,
        organize_trigger: Any = None,
        organize_enabled: bool = True,
        organize_enabled_getter: Optional[Callable[[], bool]] = None,
        share_transfer_115: Any = None,
        share_transfer_115_getter: Optional[Callable[[], Any]] = None,
        backpressure_gate: Optional[Any] = None,
        backpressure_threshold_getter: Optional[Callable[[], object]] = None,
        backpressure_organize_enabled_getter: Optional[Callable[[], bool]] = None,
    ) -> None:
        self._driver = driver
        self._driver_getter = driver_getter
        self._downloaders: Dict[str, Any] = {
            str(key or "").strip().lower(): value
            for key, value in dict(downloaders or {}).items()
            if str(key or "").strip()
        }
        self._transfer_dir = (
            str(transfer_dir or "").strip().rstrip("/") or DEFAULT_TRANSFER_DIR
        )
        self._download_dir = str(download_dir or "").strip() or DEFAULT_DOWNLOAD_DIR
        try:
            Path(self._download_dir).mkdir(parents=True, exist_ok=True)
        except Exception as error:  # noqa: BLE001 - 建目录失败不阻塞构造，下载时再报错
            logger.warning("创建本地下载目录失败 %s：%s", self._download_dir, error)
        self._max_concurrent = max(1, min(int(max_concurrent or 2), 10))
        self._download_threads = max(1, min(int(download_threads or 5), 64))
        self._on_change = on_change
        if isinstance(organize_trigger, DebouncedOrganizeTrigger):
            self._organize_trigger = organize_trigger
        else:
            self._organize_trigger = DebouncedOrganizeTrigger(organize_trigger)
        self._organize_enabled = bool(organize_enabled)
        self._organize_enabled_getter = organize_enabled_getter
        self._share_transfer_115 = share_transfer_115
        self._share_transfer_115_getter = share_transfer_115_getter
        self._transfer_slots = Semaphore(self._max_concurrent)
        self._backpressure_gate = (
            backpressure_gate
            if backpressure_gate is not None
            else BackpressureGate(
                threshold_getter=backpressure_threshold_getter,
                organize_enabled_getter=backpressure_organize_enabled_getter,
            )
        )
        self._tasks: Dict[str, dict] = {}
        self._lock = Lock()

    # -- 驱动 / 下载器 / 钩子绑定 --

    def bind_driver(self, driver: Any) -> None:
        """绑定 / 解绑驱动（传 None 即解绑；驱动重建时壳重新调一次）。"""
        self._driver = driver

    def bind_trigger(self, target: Any) -> None:
        """绑定 / 更换转存后整理触发（callable 或 OrganizeTrigger，阶段 C 用）。"""
        self._organize_trigger.bind_trigger(target)

    def register_downloader(self, source_key: str, downloader: Any) -> None:
        """注册 / 更换一个来源下载器（``source_key`` 如 ``quark``）。"""
        key = str(source_key or "").strip().lower()
        if key:
            self._downloaders[key] = downloader

    def get_downloader(self, source_key: str) -> Any:
        """取一个来源下载器（未注册返回 None；Gopeed 端点用它判断开关）。"""
        return self._downloaders.get(str(source_key or "").strip().lower())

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

    def _resolve_share_transfer_115(self) -> Any:
        """取 115 分享转存服务（已绑定的优先，否则调 getter 现取）。"""
        if self._share_transfer_115 is not None:
            return self._share_transfer_115
        getter = self._share_transfer_115_getter
        if getter is None:
            return None
        try:
            return getter()
        except Exception as error:  # noqa: BLE001 - 取服务失败按未就绪处理
            logger.debug("取 115 分享转存服务失败：%s", error)
            return None

    def backpressure_snapshot(self) -> Dict[str, object]:
        """上传背压快照（首页显示；``runtime._runtime_snapshot`` 读它）。

        形状 ``{paused, pending_nonrapid, threshold}``，见
        ``transfer/backpressure.py`` 的 ``BackpressureGate.snapshot``。
        """
        gate = self._backpressure_gate
        if gate is None:
            return {"paused": True, "pending_nonrapid": 0, "threshold": 0}
        try:
            return gate.snapshot()
        except Exception as error:  # noqa: BLE001 - 快照失败不影响首页
            logger.debug("读背压快照失败：%s", error)
            return {"paused": True, "pending_nonrapid": 0, "threshold": 0}

    @property
    def backpressure_gate(self) -> Any:
        """上传背压门（Q4，3.2.0）：供下载前探针调用点在 ``create`` 之前占位。

        门实例由构造时建好（未传时按配置现读）；调用方用
        ``gate.probe_hit(key)`` / ``gate.probe_miss(key)`` 登记探针结果，
        释放由 ``_run`` 的 ``finally`` 统一做。
        """
        return self._backpressure_gate

    def probe_rapid_upload(self, sha1: str, size: int, target: str) -> bool:
        """下载前秒传探针（Q4，3.2.0）：纯 API 探针，不传数据。

        调驱动的 ``rapid_upload(sha1, size, target)``；驱动未就绪、
        驱动无探针方法或探针异常一律按未命中（False）处理，不阻塞下载。
        """
        driver = self._resolve_driver()
        if driver is None:
            return False
        probe = getattr(driver, "rapid_upload", None)
        if probe is None:
            return False
        try:
            result = probe(str(sha1), int(size), str(target))
        except Exception as error:  # noqa: BLE001 - 探针异常按未命中处理
            logger.debug("秒传探针失败，按未命中处理：%s", error)
            return False
        return bool(isinstance(result, dict) and result.get("reused"))

    def _organize_enabled_now(self) -> bool:
        """本次是否触发转存后整理（getter 现读，失败时用构造值）。"""
        if self._organize_enabled_getter is not None:
            try:
                return bool(self._organize_enabled_getter())
            except Exception:  # noqa: BLE001 - 读开关失败用构造值
                logger.debug("整理开关读取失败，使用构造值", exc_info=True)
        return bool(self._organize_enabled)

    # -- 任务创建 --

    def create(
        self,
        source_key: str,
        file_info: Any = None,
        share_url: str = "",
        target_key: str = "115",
        save_path: Optional[str] = None,
        target_name: str = "",
        parent_task_id: str = "",
        media: Optional[Dict[str, Any]] = None,
        download_only: bool = False,
    ) -> str:
        """建一个转移任务并起线程跑，返回任务 id。

        ``file_info`` 为 dict 或 ``CloudFile``（``id`` / ``name`` /
        ``size`` / ``sha1`` / ``md5``）；只给 ``share_url`` 时由来源
        下载器先解析出文件信息（115 来源分享链接则直接走分享转存）。
        ``save_path`` 为空时用转存目录；``target_name`` 为空时用源文件名。
        ``download_only`` 保留作签名兼容：3.8.0 起跨盘来源恒为仅下载到
        本地（上传分支已删），传 False 也只下载到本地；115 来源传 True
        仍报错（文件已在 115 内，无需下载）。
        """
        info = normalize_file_info(file_info) if file_info is not None else {}
        name = str(target_name or "").strip() or str(info.get("name") or "").strip()
        total = int(info.get("size") or 0)
        task_id = f"cross:{uuid.uuid4().hex}"
        now = time.time()
        task = {
            "id": task_id, "task_kind": "cross_transfer",
            "parent_task_id": str(parent_task_id or ""),
            "title": name,
            "source_provider": str(source_key or "").strip().lower(),
            "source_file": file_info,
            "share_url": str(share_url or "").strip(),
            "target_provider": str(target_key or "115").strip().lower(),
            "target_path": (
                str(save_path or "").strip().rstrip("/") or self._transfer_dir
            ),
            "status": "pending", "phase": "pending", "progress": 0,
            "transferred": 0, "total": total,
            "stage_transferred": 0, "stage_total": 0,
            "downloaded_bytes": 0, "uploaded_bytes": 0,
            "download_speed_bytes_per_second": 0.0,
            "upload_speed_bytes_per_second": 0.0,
            "speed_bytes_per_second": 0.0, "message": "等待跨盘传输",
            "error": "", "method": "",
            "download_only": bool(download_only),
            "queued_at": now, "started_at": None, "finished_at": None,
            "updated_at": now, "stop_event": Event(),
            "local_path": "",
            "result_file_id": "", "result_file_name": "",
            "result_file_size": 0, "result_sha1": "", "result_md5": "",
            "result_local_path": "", "abort_reason": "",
        }
        task.update(_normalize_task_media(media))
        with self._lock:
            terminal = [key for key, value in self._tasks.items()
                        if value["status"] not in self.ACTIVE]
            for stale_id in terminal[:-49]:
                self._tasks.pop(stale_id, None)
            self._tasks[task["id"]] = task
        self._notify_change()
        Thread(target=self._run, args=(task["id"],), daemon=True,
               name="cloudsubscribe-transfer").start()
        return task["id"]

    def create_from_cloud_file(
        self,
        source_key: str,
        source_file: Any,
        target_key: str,
        save_path: str,
        target_name: str = "",
        algorithm: str = "",
        fallback: bool = True,
        parent_task_id: str = "",
        media: Optional[Dict[str, Any]] = None,
        download_only: bool = False,
        share_url: str = "",
    ) -> dict:
        """旧 manager 同名接口：建任务并返回公开任务字典。

        ``algorithm`` / ``fallback`` 只保留签名兼容（新链路里秒传由
        驱动内部探针、失败不重试，两个参数不再影响行为）。
        ``share_url`` 是来源分享链接：订阅流传进来后任务才带它，
        ``_run_downloader_source`` 会把它注入 ``file_info["url"]``，
        需要分享链接的下载器（如 Gopeed）才能按文件反查分享；
        内置下载器不读该键，不受影响。
        """
        task_id = self.create(
            source_key, source_file, target_key=target_key,
            save_path=save_path, target_name=target_name,
            parent_task_id=parent_task_id, media=media,
            download_only=download_only,
            share_url=share_url,
        )
        with self._lock:
            task = self._tasks.get(task_id) or {}
            task["algorithm"] = str(algorithm or "").strip().lower()
            task["fallback"] = bool(fallback)
        return self._public(task)

    # -- 任务查询 / 等待 / 取消 --

    @staticmethod
    def _public(task: dict) -> dict:
        return {key: value for key, value in task.items()
                if key not in {"stop_event", "source_file", "share_url", "local_path"}}

    def get(self, task_id: str) -> Optional[dict]:
        """取单个任务的公开字典（不存在返回 None）。"""
        with self._lock:
            task = self._tasks.get(str(task_id or ""))
            return self._public(task) if task else None

    def list(self, active_only: bool = False) -> List[dict]:
        """列任务（默认全部；``active_only`` 只列进行中），按入队时间倒序。"""
        with self._lock:
            tasks = [self._public(task) for task in self._tasks.values()
                     if not active_only or task["status"] in self.ACTIVE]
        return sorted(tasks, key=lambda item: item["queued_at"], reverse=True)

    def wait(self, task_id: str, poll_seconds: float = 0.2,
             cancel_check: Optional[Callable[[], bool]] = None,
             timeout: Optional[float] = None) -> bool:
        """等任务终态：成功返回 True，其余（失败/取消/跳过/不存在）返回 False。

        timeout（秒）给出看门狗上限；到点仍未终态时记 failed 并请求取消，
        避免一个卡死任务拖住整批整理。None 保留旧行为（无限等）。
        """
        deadline = None
        if timeout is not None:
            deadline = time.monotonic() + max(0.0, float(timeout))
        while True:
            with self._lock:
                task = self._tasks.get(str(task_id or ""))
                if not task:
                    return False
                status = task["status"]
            if status not in self.ACTIVE:
                return status == "success"
            if deadline is not None and time.monotonic() >= deadline:
                self._update(
                    task_id, status="failed", phase="failed",
                    message="等待任务终态超时",
                    error="等待任务终态超时：下载/上传未在限定时间内完成",
                    finished_at=time.time(), speed_bytes_per_second=0.0,
                )
                self.cancel(task_id)
                return False
            if cancel_check and cancel_check():
                self.cancel(task_id)
            time.sleep(max(0.05, poll_seconds))

    def cancel(self, task_id: str) -> bool:
        """请求取消一个进行中任务（当前网络操作安全停止后记 canceled）。"""
        with self._lock:
            task = self._tasks.get(str(task_id or ""))
            if not task or task["status"] not in self.ACTIVE:
                return False
            task["status"], task["phase"] = "stopping", "stopping"
            task["message"] = "等待当前网络操作安全停止"
            task["stop_event"].set()
        self._notify_change()
        return True

    def cancel_parent(self, parent_task_id: str) -> int:
        """取消属于同一订阅任务的全部跨盘子任务，返回取消数。"""
        parent_task_id = str(parent_task_id or "")
        if not parent_task_id:
            return 0
        canceled = 0
        with self._lock:
            for task in self._tasks.values():
                if (
                        task.get("parent_task_id") == parent_task_id
                        and task.get("status") in self.ACTIVE
                ):
                    task["status"], task["phase"] = "stopping", "stopping"
                    task["message"] = "等待当前网络操作安全停止"
                    task["stop_event"].set()
                    canceled += 1
        if canceled:
            self._notify_change()
        return canceled

    def pause_parent(self, parent_task_id: str) -> int:
        """真暂停属于同一订阅任务的全部进行中 Gopeed 下载，返回暂停数。

        只对 Gopeed 下载器子任务调 pause（Gopeed 任务与半成品都保留，
        恢复时断点续传）；非 Gopeed 子任务不动（调用方走原有停止逻辑）。
        本方法不置任何 stop_event、不删文件——Gopeed 任务先暂停，
        调用方再置父任务停止事件，避免等待循环先看到停止信号把暂停
        当取消清理掉。暂停成功的子任务记下 ``gopeed_task_id``（恢复
        与仪表盘展示用）。
        """
        parent_task_id = str(parent_task_id or "")
        if not parent_task_id:
            return 0
        with self._lock:
            children = [
                task for task in self._tasks.values()
                if task.get("parent_task_id") == parent_task_id
                and task.get("status") in self.ACTIVE
            ]
        paused = 0
        for task in children:
            downloader = self._downloaders.get(
                str(task.get("source_provider") or "")
            )
            find_task_id = getattr(downloader, "find_task_id_by_path", None)
            pause_task = getattr(downloader, "pause_task", None)
            if not callable(find_task_id) or not callable(pause_task):
                continue
            local_path = str(task.get("local_path") or "").strip()
            if not local_path:
                continue
            try:
                gopeed_task_id = str(find_task_id(local_path) or "").strip()
            except Exception:  # noqa: BLE001 - 查不到就当没在下
                continue
            if not gopeed_task_id:
                continue
            try:
                pause_task(gopeed_task_id)
            except Exception as error:  # noqa: BLE001 - 单任务暂停失败不影响其它
                logger.debug(
                    f"暂停 Gopeed 任务失败：{gopeed_task_id}，{error}",
                    exc_info=True,
                )
                continue
            with self._lock:
                live = self._tasks.get(str(task.get("id") or ""))
                if live is not None:
                    live["gopeed_task_id"] = gopeed_task_id
            paused += 1
        if paused:
            self._notify_change()
        return paused

    def resume_task(self, task_id: str) -> bool:
        """恢复一个已暂停的跨盘子任务：清停止事件、重新起线程跑。

        只有记了 ``gopeed_task_id`` 的 Gopeed 暂停任务可恢复——重跑时
        ``_run_downloader_source`` 沿用原落盘路径，Gopeed 服务按路径
        找到已暂停的任务断点续传；其余返回 False。
        """
        task_id = str(task_id or "")
        if not task_id:
            return False
        with self._lock:
            task = self._tasks.get(task_id)
            if not task or str(task.get("status") or "") != "paused":
                return False
            if not str(task.get("gopeed_task_id") or "").strip():
                return False
            task["stop_event"].clear()
            task["status"] = "running"
            task["phase"] = "downloading"
            task["message"] = "正在恢复下载"
            task["finished_at"] = None
        self._notify_change()
        Thread(target=self._run, args=(task_id,), daemon=True,
               name="cloudsubscribe-transfer").start()
        return True

    # -- 旧 manager 只读接口的最小等价物（无本地缓存，返回空结果） --

    def cache_info(
        self,
        source_key: str,
        source: Any,
        verify_checksum: bool = True,
        target_name: Optional[str] = None,
    ) -> dict:
        """本地中继缓存信息：新链路不保留本地缓存，一律返回 missing。

        调用方（历史重试 / 转存详情）只把返回值合并进记录，不读具体
        缓存文件；``cache_key`` 为空时清理侧直接跳过（见 ``delete_cache``）。
        """
        return {"cache_key": "", "cache_status": "missing", "cache_size": 0}

    def delete_cache(self, cache_key: str) -> int:
        """删本地中继缓存：新链路不保留缓存，恒返回 0。

        download_only 成功留下的本地文件归 MP 整理所有，绝不在这里删。
        """
        return 0

    def active_cache_keys(self) -> set:
        """进行中任务的本地在途文件路径（供残留清理精确保护，不删在途文件）。"""
        with self._lock:
            return {
                str(task.get("local_path") or "")
                for task in self._tasks.values()
                if task.get("status") in self.ACTIVE and task.get("local_path")
            }

    def active_cache_names(self) -> set:
        """进行中任务的本地在途文件名（断点续传文件没有登记表，靠名字保护）。"""
        return {
            Path(path).name for path in self.active_cache_keys() if path
        }

    # -- 内部：状态更新 --

    def _notify_change(self) -> None:
        if self._on_change:
            try:
                self._on_change()
            except Exception as error:  # noqa: BLE001 - 回调失败不影响任务
                logger.debug("转存状态回调失败：%s", error)

    def _update(self, task_id: str, **values) -> None:
        """更新任务字段。

        progress 只增不减：一个任务就是一份文件，中途回退（边下边传失败回退
        本地缓存、分片重下从 0 记数）只会让界面进度条来回蹦。需要真正归零
        的阶段用新建任务表达，不要复用同一个 task_id。
        """
        changed = False
        with self._lock:
            task = self._tasks.get(task_id)
            if task and "progress" in values:
                try:
                    requested = int(values["progress"])
                except (TypeError, ValueError):
                    requested = int(task.get("progress") or 0)
                values["progress"] = max(int(task.get("progress") or 0), requested)
            if task and any(task.get(key) != value for key, value in values.items()):
                task.update(values)
                task["updated_at"] = time.time()
                changed = True
        if changed:
            self._notify_change()

    # -- 内部：执行 --

    def _run(self, task_id: str) -> None:
        # 上传背压门（Q4，3.2.0）：必须在拿 _transfer_slots 信号量之前。
        # 门在前、信号量在后——反过来会占着转移槽位等上传，白白堵住
        # 信号量后面的任务。门超时返回 None 时任务记 failed，不进信号量。
        gate_key = self._backpressure_enter(task_id)
        if gate_key is None:
            self._update(
                task_id, status="failed", phase="failed",
                message="等待上传超时",
                error="等待上传超时：非秒传在途文件已达背压阈值，30 分钟内未释放",
                speed_bytes_per_second=0.0, finished_at=time.time(),
            )
            return
        try:
            self._transfer_slots.acquire()
            try:
                self._run_locked(task_id)
            finally:
                self._transfer_slots.release()
        finally:
            # 上传终态（成功 / 失败 / 取消 / 跳过）后释放背压占位；
            # 门未启用或 115 来源时 gate_key 为 ""，release 是空操作。
            if gate_key:
                self._backpressure_gate.release(gate_key)

    def _backpressure_enter(self, task_id: str) -> Optional[str]:
        """背压门准入：返回占位 key，通过；返回 None，等待超时。

        返回 "" 表示门未启用（开关关 / 阈值 0 / 115 来源不下载到本地），
        本次不占位、``finally`` 里也不用释放。key 口径与探针调用点一致：
        有源 sha1 用 ``f"sha1:{sha1}"``，没有用 ``f"task:{task_id}"``，
        探针未命中时已占位的 key 在这里幂等通过，不重复计数。
        """
        gate = self._backpressure_gate
        if gate is None:
            return ""
        with self._lock:
            task = self._tasks.get(task_id)
            if task is None:
                return ""
            source_key = str(task.get("source_provider") or "").strip().lower()
            source_file = task.get("source_file")
        if source_key == "115":
            # 115 内移动不下载到本地，不堆本地文件，不占背压。
            return ""
        sha1 = ""
        if source_file is not None:
            try:
                sha1 = str(
                    normalize_file_info(source_file).get("sha1") or ""
                ).strip().upper()
            except Exception as error:  # noqa: BLE001 - sha1 读失败回落 task key
                logger.debug("背压门读源 sha1 失败：%s", error)
        key = f"sha1:{sha1}" if sha1 else f"task:{task_id}"
        if not gate.acquire(key):
            return None
        return key

    def _run_locked(self, task_id: str) -> None:
        with self._lock:
            task = self._tasks.get(task_id)
            if not task:
                return
            stop_event = task["stop_event"]
            source_key = str(task["source_provider"] or "")
            target_path = str(task["target_path"] or self._transfer_dir)
            target_name = str(task["title"] or "")
            download_only = bool(task.get("download_only"))
        local_path = ""
        try:
            self._update(
                task_id, status="running", phase="downloading",
                started_at=time.time(), message="准备转存", progress=0,
            )
            if stop_event.is_set():
                raise InterruptedError
            driver = self._resolve_driver()
            if driver is None:
                raise RuntimeError("115 驱动未就绪")
            provider = getattr(driver, "provider", None)
            if provider is None:
                raise RuntimeError("115 驱动未就绪：缺少 provider")
            if source_key == "115":
                self._run_115_source(
                    task_id, task, driver, provider, target_path, target_name,
                    download_only,
                )
            else:
                local_path = self._run_downloader_source(
                    task_id, task, provider, target_path, target_name,
                    source_key,
                )
        except GopeedPaused:
            # 真暂停：子任务记 paused，本地半成品与落盘路径都保留，
            # 恢复时按 gopeed_task_id 断点续传；不记 canceled、不删文件。
            self._update(
                task_id, status="paused", phase="paused",
                message="已暂停，恢复后断点续传", speed_bytes_per_second=0.0,
                finished_at=time.time(),
            )
        except InterruptedError:
            self._update(
                task_id, status="canceled", phase="canceled",
                message="任务已取消", speed_bytes_per_second=0.0,
                finished_at=time.time(),
            )
        except Exception as error:  # noqa: BLE001 - 失败即 failed，本层不重试
            self._update(
                task_id, status="failed", phase="failed",
                message="跨盘传输失败",
                error=str(error)[:300] or "跨盘传输失败",
                speed_bytes_per_second=0.0, finished_at=time.time(),
            )
        finally:
            # 下载成功时本地文件归 MP 整理所有：MP 整理会把它移出下载
            # 目录，任务结束不能删（否则 MP 整理读不到文件）；失败 / 取消
            # 也保留已完成文件，半成品随任务清理。暂停时半成品保留，
            # 落盘路径也保留（恢复时按原路径反查已暂停的 Gopeed 任务）。
            # 115 来源任务没有本地文件（task_local 为空），这条对它无影响。
            with self._lock:
                task = self._tasks.get(task_id) or {}
                status = str(task.get("status") or "")
                keep_local = status in {"success", "paused"} or bool(task.get("local_download_complete"))
                task_local = str(task.get("local_path") or local_path or "")
                if status != "paused":
                    task["local_path"] = ""
            if task_local and not keep_local:
                try:
                    Path(task_local).unlink(missing_ok=True)
                except Exception as error:  # noqa: BLE001 - 删中继失败只记日志
                    logger.debug("清理本地中继文件失败 %s：%s", task_local, error)

    def _find_target(
        self, provider: Any, target_path: str, name: str, size: int
    ) -> Optional[Dict[str, Any]]:
        """去重：在转存目录里按名找文件，同名且大小一致即视为已存在。"""
        if not name:
            return None
        try:
            found = provider.find_file(target_path, name)
        except Exception as error:  # noqa: BLE001 - 查找失败按不存在处理
            logger.debug("转存目录去重查找失败：%s", error)
            return None
        if not isinstance(found, dict):
            return None
        if size > 0:
            try:
                found_size = int(found.get("size") or 0)
            except (TypeError, ValueError):
                found_size = 0
            if found_size != size:
                return None
        return found

    def _success_result(
        self, task_id: str, method: str, message: str,
        result_file: Optional[Dict[str, Any]], target_name: str, total: int,
        target_path: str, result_local_path: str = "",
        downloaded_bytes: int = 0, uploaded_bytes: int = 0,
    ) -> None:
        """记任务成功（含结果字段与整理钩子触发点）。"""
        file_id = ""
        file_size = total
        file_sha1 = ""
        file_md5 = ""
        if isinstance(result_file, dict):
            file_id = str(result_file.get("id") or "")
            # 注意：不能写 int(result_file.get("size") or total)——明确
            # 的 0 会被 or 吞成 total，0 字节的假成功就这么漏过去了。
            raw_size = result_file.get("size")
            if raw_size is None or raw_size == "":
                file_size = total
            else:
                try:
                    file_size = int(raw_size)
                except (TypeError, ValueError):
                    file_size = total
            if file_size <= 0:
                # 0 字节的目标文件不是一次成功的转存：旧代码把 0 回落成
                # 预期大小 total 后照常记成功，界面上就会出现“成功 +
                # 0.00 B”而 115 上根本没文件的假成功。这里直接失败，让
                # 任务重试而不是记一条假成功。
                raise RuntimeError(
                    f"目标文件大小为 0，疑似转存失败：{target_name}"
                )
            file_sha1 = str(result_file.get("sha1") or "")
            file_md5 = str(result_file.get("md5") or "")
        result_name = str(
            ((result_file or {}).get("name") or target_name)
            if isinstance(result_file, dict) else target_name
        )
        self._update(
            task_id, status="success", phase="done", progress=100,
            transferred=total, speed_bytes_per_second=0.0,
            downloaded_bytes=downloaded_bytes, uploaded_bytes=uploaded_bytes,
            stage_transferred=0, stage_total=0,
            message=message, method=method,
            result_file_id=file_id, result_file_name=result_name,
            result_file_size=file_size, result_sha1=file_sha1,
            result_md5=file_md5, result_local_path=result_local_path,
            finished_at=time.time(),
        )
        # 转存后整理钩子：仅当结果落在 115 转存目录时触发；本地下载后
        # 交 MP 整理的路径（download_only）不触发。
        if not result_local_path and self._organize_enabled_now():
            self._organize_trigger.request_organize(
                [f"{target_path.rstrip('/')}/{result_name}"]
            )

    # -- 115 来源：115 内移动 / 分享转存，不传数据 --

    @staticmethod
    def _share_transfer_failure_message(share: Any) -> str:
        """115 转存失败时的用户提示：分享已失效时明说，否则通用文案。"""
        error = getattr(share, "last_transfer_error", None) or {}
        if isinstance(error, dict) and error.get("expired"):
            return "分享链接已失效，请重新搜索"
        return "115 分享转存失败"

    def _run_115_source(
        self, task_id: str, task: dict, driver: Any, provider: Any,
        target_path: str, target_name: str, download_only: bool,
    ) -> None:
        if download_only:
            raise RuntimeError("115 来源不支持仅下载到本地（文件已在 115 内）")
        stop_event = task["stop_event"]
        info = normalize_file_info(task.get("source_file"))
        share_url = str(task.get("share_url") or "").strip()
        file_id = str(info.get("id") or "").strip()
        name = target_name or str(info.get("name") or "").strip()
        size = int(info.get("size") or task.get("total") or 0)
        if not file_id and not share_url:
            raise RuntimeError("115 来源缺少文件 ID 与分享链接")
        # 去重：目标已存在同名同大小文件即跳过，不重复移动/转存。
        found = self._find_target(provider, target_path, name, size)
        if found is not None:
            self._success_result(
                task_id, "reuse", f"目标已存在相同文件，跳过转存：{name}",
                found, name, size, target_path,
            )
            return
        if stop_event.is_set():
            raise InterruptedError
        if file_id:
            if share_url:
                # 分享链接 + 文件 ID：走 115 分享转存能力（不重写）。
                share = self._resolve_share_transfer_115()
                if share is None:
                    raise RuntimeError("115 分享转存服务未就绪")
                self._update(task_id, phase="transferring",
                             message="正在从 115 分享转存", progress=5)
                ok = share.transfer_file(share_url, file_id, target_path, name)
                if not ok:
                    raise RuntimeError(
                        self._share_transfer_failure_message(share)
                    )
                method = "share"
            else:
                # 文件已在 115 内：直接移动进转存目录（115 内操作，不传数据）。
                self._update(task_id, phase="transferring",
                             message="正在移动到 115 转存目录", progress=5)
                result = provider.move_files([{
                    "file_id": file_id, "target_dir": target_path,
                    "new_name": name,
                }])
                if isinstance(result, dict) and result.get("errors"):
                    raise RuntimeError(
                        f"115 内移动失败：{'; '.join(map(str, result['errors']))[:200]}"
                    )
                method = "move"
        else:
            # 只有分享链接：整分享转存，再按目标名确认。
            share = self._resolve_share_transfer_115()
            if share is None:
                raise RuntimeError("115 分享转存服务未就绪")
            self._update(task_id, phase="transferring",
                         message="正在从 115 分享转存", progress=5)
            ok = share.transfer_share(share_url, target_path)
            if not ok:
                raise RuntimeError(
                    self._share_transfer_failure_message(share)
                )
            method = "share"
        if stop_event.is_set():
            raise InterruptedError
        result_file = provider.find_file(target_path, name)
        if not isinstance(result_file, dict):
            raise RuntimeError("转存完成后未找到目标文件")
        self._success_result(
            task_id, method, f"已转存到 115 转存目录：{name}",
            result_file, name, size, target_path,
        )

    # -- 下载器来源：只下载到本地（3.8.0 起不再上传到 115） --

    def _run_downloader_source(
        self, task_id: str, task: dict, provider: Any,
        target_path: str, target_name: str,
        source_key: str,
    ) -> str:
        stop_event = task["stop_event"]
        downloader = self._downloaders.get(source_key)
        if downloader is None:
            raise RuntimeError(f"未配置 {source_key} 下载器")
        info = normalize_file_info(task.get("source_file"))
        share_url = str(task.get("share_url") or "").strip()
        if not info.get("id") and share_url:
            # 只给了分享链接：先由下载器解析出文件信息。
            self._update(task_id, phase="downloading",
                         message="正在解析分享链接", progress=0)
            info = normalize_file_info(downloader.resolve(share_url))
            with self._lock:
                live = self._tasks.get(task_id)
                if live is not None:
                    live["source_file"] = dict(info)
                    live["total"] = int(info.get("size") or 0)
        name = target_name or str(info.get("name") or "").strip()
        size = int(info.get("size") or task.get("total") or 0)
        if not name:
            raise RuntimeError("来源文件缺少文件名")
        if not info.get("id"):
            raise RuntimeError("来源文件缺少文件 ID")
        # 去重：目标已存在同名同大小文件即跳过，不重复下载。
        found = self._find_target(provider, target_path, name, size)
        if found is not None:
            self._success_result(
                task_id, "reuse", f"目标已存在相同文件，跳过转存：{name}",
                found, name, size, target_path,
            )
            return ""
        if stop_event.is_set():
            raise InterruptedError
        # 仅本地下载需要完整恢复服务；导入失败仍使下载明确失败，不绕过凭据。
        from ..downloader.gopeed.service import _LocalDownloadState, _local_source_key

        # 稳定来源身份选路径；只有本版本记录过的已完成文件可被复用。
        info = dict(info)
        info["orig_name"] = str(info.get("orig_name") or info.get("name") or "").strip()
        if share_url and not str(info.get("url") or "").strip():
            info["url"] = share_url
        local_name = _sanitize_local_name(name) or _sanitize_local_name(info["orig_name"])
        if not local_name:
            raise RuntimeError("来源文件缺少可用文件名")
        info["name"] = local_name
        state = _LocalDownloadState(
            self._download_dir,
            _local_source_key(
                f"transfer:{source_key}",
                str(info.get("gopeed_share_url") or info.get("url") or share_url),
                info["orig_name"], size,
                str(info.get("file_id") or info.get("id") or ""),
                str(info.get("sha1") or ""), str(info.get("md5") or ""),
            ), size,
        )
        prepare = getattr(downloader, "prepare_local_path", None)
        managed = getattr(downloader, "manages_local_files", False) is True and callable(prepare)
        download_speed = _SpeedSampler()
        def download_progress(done: int, total_bytes: int) -> None:
            if stop_event.is_set():
                raise InterruptedError
            percent = min(99, int(done * 100 / total_bytes)) if total_bytes else 0
            display_total = int(task.get("total") or total_bytes or 0)
            speed = download_speed.update(done)
            self._update(
                task_id, progress=percent,
                transferred=int(display_total * percent / 100),
                stage_transferred=done, stage_total=total_bytes,
                downloaded_bytes=done,
                download_speed_bytes_per_second=speed,
                speed_bytes_per_second=speed,
                message="正在下载到本地",
            )

        with state.lock:
            recorded_local = str(task.get("local_path") or "").strip()
            if task.get("gopeed_task_id") and recorded_local:
                local_path = Path(recorded_local)
            else:
                local_path = Path(prepare(info, self._download_dir) if managed else state.select(local_name))
            with self._lock:
                live = self._tasks.get(task_id)
                if live is not None:
                    live["local_path"] = str(local_path)
            info["name"] = local_path.name
            self._update(task_id, phase="downloading",
                         message="正在下载到本地", progress=0,
                         downloaded_bytes=0, uploaded_bytes=0)
            downloaded = "" if managed else state.ready()
            if not downloaded:
                downloaded = downloader.download(info, self._download_dir, download_progress)
            downloaded = str(downloaded or "").strip()
            if not downloaded or not Path(downloaded).is_file():
                raise RuntimeError("下载完成但本地文件不存在")
            local_path = Path(downloaded)
            actual_size = local_path.stat().st_size
            if actual_size <= 0 or (size > 0 and actual_size != size):
                raise RuntimeError("下载完成但本地文件大小不符")
            with self._lock:
                live = self._tasks.get(task_id)
                if live is not None:
                    live["local_path"] = str(local_path)
                    # 下载已完成后取消或后续回调失败，也保留可核验的落盘文件。
                    live["local_download_complete"] = True
            if not managed:
                state.complete(str(local_path))
        if stop_event.is_set():
            raise InterruptedError
        # 3.8.0 起只下载到本地：本地文件已就绪，不再走秒传/上传；调用方
        # 触发 MP 整理，由 MP 把它上传进媒体库。本地文件归 MP 整理所有：
        # finally 的清理对此任务跳过（见 _run_locked）。
        self._update(
            task_id, status="success", phase="done", progress=100,
            transferred=size, speed_bytes_per_second=0.0,
            downloaded_bytes=size, uploaded_bytes=0,
            stage_transferred=0, stage_total=0,
            message="已下载到本地，待 MP 整理上传到 115",
            method="download_only",
            result_local_path=str(local_path),
            result_file_name=name,
            result_file_size=size,
            result_sha1=str(info.get("sha1") or ""),
            result_md5=str(info.get("md5") or ""),
            finished_at=time.time(),
        )
        return str(local_path)
