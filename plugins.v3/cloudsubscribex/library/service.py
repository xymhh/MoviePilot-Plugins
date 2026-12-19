"""网盘整理服务（重构阶段 C，整理部分）。

扫描式整理：扫源目录 → 识别 → 成组 → 批量移动 → 隔离 → 清理空目录。
旧 ``core/services/organize.py`` 的 ``OrganizeService``（1,280 行）
的收敛替代，保留其方法名与语义（``start_scan`` / ``status`` /
``execute`` / ``stop`` / ``history`` / ``organize_one`` /
``cleanup_empty_dirs``），便于调用方平移；改动只在接线层：

- plain 类，依赖全部构造注入，不挂插件实例、不用 OwnerDelegator；
  全部方法实例方法，没有 ``@classmethod``；
- 驱动只认新驱动：``driver.provider``（``P115Provider``）的 dict API
  （``resolve_directory`` / ``list_directory`` / ``find_file`` /
  ``move_files([{file_id, target_dir, new_name, ...}])`` /
  ``delete_files([id])``）；批量移动每批 100，批间 pacing 由驱动的
  限流器保证，本层不另做 sleep；只移动、不改名（3.2.0 Q6：CSX 只在
  下载时重命名，整理不再调 ``rename_files``，未改名文件留给 MP 整理）；
- 识别走 ``recognize.py``（复用 ``core/services/media_resolve.py``），
  目标路径走注入的命名服务 ``naming._platform_target``
  （``library/naming.py`` 的 ``SyncNamingService``），都不复制；
- 增量扫描：``state_store`` 里有上次快照、且触发不是手动时，用目录
  ``modify_time`` 跳过未变目录；首次 / 手动跑全量，全量结果同时刷新
  快照（见 ``plan.py``）；
- 整理完顺手生成 STRM：经注入的 ``strm_service.generate_strm``，
  不二次扫描；开关默认开；
- 转存后触发：``request_organize`` 实现 ``transfer/hooks.py`` 的
  ``OrganizeTrigger`` 协议（防抖后的文件全路径 → 按父目录去重 →
  一次 ``start_scan(auto_execute=True)``；进行中则丢弃并记日志，不排队）；
- 没有 115STRM 的生活事件轮询——整理是扫描式。

本层不发用户通知、不直接碰 MP：定时完成通知由壳在读到
``history()`` / ``status()`` 后发（或注入 ``notify(title, text)``）。
"""

from __future__ import annotations

import copy
import logging
import os
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from types import SimpleNamespace
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from .plan import (
    QUARANTINE_DIR,
    PackagePlan,
    build_packages,
    filter_quarantined,
    load_snapshot,
    safe_join,
    save_snapshot,
    scan_source,
    suffix_name,
)
from .recognize import recognize_package
from ..domain.config_normalize import clamp_organize_schedule_interval_hours

logger = logging.getLogger(__name__)

__all__ = [
    "QUARANTINE_DIR",
    "OrganizeService",
    "TargetFile",
    "GroupPlan",
    "DEFAULT_MAX_GROUPS",
    "DEFAULT_MAX_DIRS",
    "DEFAULT_MAX_DEPTH",
    "DEFAULT_MAX_FILES",
    "DEFAULT_BATCH_SIZE",
]

#: 单次上限默认值（旧硬编码值；全部可由 config_getter 覆盖，见 §4.5）。
DEFAULT_MAX_GROUPS = 500
DEFAULT_MAX_DIRS = 1000
DEFAULT_MAX_DEPTH = 8
DEFAULT_MAX_FILES = 500
DEFAULT_BATCH_SIZE = 100

#: 历史最多保留条数（旧 OrganizeService 同值）。
_MAX_HISTORY = 20
#: 空目录清理的栈内深度护栏（旧 _collect_directories 同值）。
_PRUNE_MAX_DEPTH = 20
#: 手动类触发（跑全量，不带快照）；其余触发（定时 / 转存后自动）跑增量。
_MANUAL_TRIGGERS = {"手动", "转存目录一键整理"}


@dataclass
class TargetFile:
    """一个待整理文件的目标。"""

    file_id: str
    source_name: str
    source_dir: str
    target_dir: str
    target_name: str
    episode: int = 0
    is_subtitle: bool = False


@dataclass
class GroupPlan:
    """一个作品包的完整计划。"""

    key: str
    group: Dict[str, Any]
    package: PackagePlan
    media: Any
    targets: List[TargetFile] = field(default_factory=list)
    subtitles: List[TargetFile] = field(default_factory=list)


class OrganizeService:
    """新整理服务：plain 类，依赖构造注入；状态只保存在当前进程内。

    ``driver`` 是 ``P115Driver``（可空，未就绪时方法返回失败 dict）；
    ``driver_getter`` 懒取驱动（与 transfer/upload 同款，优先于
    ``driver``）；``naming`` 是目标路径命名服务（须提供
    ``_platform_target(media_root, None, media, 文件名, season, episode)``）；
    ``recognizer`` / ``chain`` 是 TMDB 识别的注入；``media_root`` 是
    媒体库根（``_p115_media_path``）；``strm_service`` 是新 strm 模块
    （须提供 ``generate_strm(cloud_dir, file_name)``，可空）；
    ``config_getter(key, default)`` 读整理配置（改配置即生效）；
    ``state_store`` 存增量扫描快照（``runtime_store("organize")`` 或
    dict，可空——为空时每次全量）；``on_change`` 是状态变化回调；
    ``notify(title, text)`` 可选，定时整理完成时调（不传则不发通知）。
    """

    def __init__(
        self,
        driver: Any = None,
        *,
        driver_getter: Optional[Callable[[], Any]] = None,
        naming: Any = None,
        recognizer: Any = None,
        chain: Any = None,
        media_root: str = "/",
        strm_service: Any = None,
        config_getter: Optional[Callable[[str, Any], Any]] = None,
        state_store: Any = None,
        on_change: Optional[Callable[[], None]] = None,
        notify: Optional[Callable[[str, str], None]] = None,
    ) -> None:
        self._driver = driver
        self._driver_getter = driver_getter
        self._naming = naming
        self._recognizer = recognizer
        self._chain = chain
        self._media_root = str(media_root or "/").strip() or "/"
        self._strm_service = strm_service
        self._config_getter = config_getter
        self._state_store = state_store
        self._on_change = on_change
        self._notify = notify
        self._lock = threading.RLock()
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._state: Dict[str, Any] = {}
        self._plans: Dict[str, GroupPlan] = {}
        self._history: List[Dict[str, Any]] = []
        self._target_name_cache: Dict[str, Optional[set]] = {}
        self._scan_id = ""

    # ------------------------------------------------------------------
    # 依赖解析
    # ------------------------------------------------------------------
    def _get_driver(self) -> Any:
        if self._driver_getter is not None:
            try:
                driver = self._driver_getter()
            except Exception as error:  # noqa: BLE001 - 取驱动失败按未就绪
                logger.debug("整理服务取驱动失败：%s", error)
                return None
            if driver is not None:
                return driver
        return self._driver

    def _provider(self) -> Any:
        """新驱动的 provider（P115Provider 的 dict API）。"""
        driver = self._get_driver()
        if driver is None:
            return None
        provider = getattr(driver, "provider", None)
        if provider is not None:
            return provider
        if hasattr(driver, "resolve_directory") and hasattr(
            driver, "list_directory"
        ):
            return driver  # 直接传了裸 provider 也认
        return None

    def _config(self, key: str, default: Any) -> Any:
        getter = self._config_getter
        if getter is None:
            return default
        try:
            value = getter(key, default)
        except Exception as error:  # noqa: BLE001 - 读配置失败用默认值
            logger.debug("整理服务读配置 %s 失败：%s", key, error)
            return default
        return default if value is None else value

    def _quarantine_dir(self) -> str:
        """未识别隔离子目录名（配置键 organize_quarantine_dir）。

        3.9.1：默认 ``_未识别``（organize/plan.py 的 QUARANTINE_DIR），
        与旧写死行为一致；只取纯目录名（去首尾斜杠），空值回落默认。
        """
        value = str(
            self._config("organize_quarantine_dir", QUARANTINE_DIR)
            or QUARANTINE_DIR
        ).strip().strip("/")
        return value or QUARANTINE_DIR

    def _emit_change(self) -> None:
        callback = self._on_change
        if callback is None:
            return
        try:
            callback()
        except Exception as error:  # noqa: BLE001 - 状态回调失败不影响整理
            logger.debug("整理服务状态回调失败：%s", error)

    # ------------------------------------------------------------------
    # 对外入口（与旧 OrganizeService 同名同语义）
    # ------------------------------------------------------------------
    def start_scan(
        self,
        source_path: str = "",
        max_files: int = 0,
        include_subtitles: Optional[bool] = None,
        auto_execute: bool = False,
        trigger: str = "手动",
    ) -> Dict[str, Any]:
        source = (
            str(source_path or "").strip()
            or str(self._config("organize_staging_path", "") or "").strip()
        )
        if not source:
            return {"success": False, "message": "请先选择 115 待整理源目录"}
        if not source.startswith("/"):
            source = f"/{source}"
        with self._lock:
            if self._thread and self._thread.is_alive():
                return {"success": False, "message": "已有整理任务在运行，请先等待完成或停止"}
            scan_id = uuid.uuid4().hex[:12]
            self._scan_id = scan_id
            self._stop_event.clear()
            self._plans = {}
            self._target_name_cache = {}
            settings = self._settings_snapshot()
            settings["source_path"] = source
            settings["max_files"] = self._normalize_max_files(
                max_files or settings["max_files"]
            )
            if include_subtitles is not None:
                settings["include_subtitles"] = bool(include_subtitles)
            settings["incremental"] = bool(
                settings["incremental_enabled"]
                and str(trigger) not in _MANUAL_TRIGGERS
                and self._state_store is not None
            )
            self._state = {
                "scan_id": scan_id,
                "phase": "scanning",
                "message": "正在扫描目录",
                "source_path": source,
                "trigger": trigger,
                "settings": settings,
                "created_at": time.time(),
                "updated_at": time.time(),
                "stats": {
                    "directories": 0, "files": 0, "videos": 0, "subtitles": 0,
                    "groups": 0, "ready": 0, "unmatched": 0, "conflict": 0,
                    "items": 0, "done": 0, "failed": 0, "skipped": 0,
                    "removed_dirs": 0, "scanned_dirs": 0, "skipped_dirs": 0,
                },
                "groups": [],
                "errors": [],
                "execution": {},
                "auto_execute": bool(auto_execute),
            }
            self._thread = threading.Thread(
                target=self._scan_worker,
                args=(source, settings, auto_execute, trigger),
                name="cloudsubscribe-organize-scan",
                daemon=True,
            )
            self._thread.start()
        self._emit_change()
        return {"success": True, "scan_id": scan_id, "message": "已开始扫描"}

    def status(self) -> Dict[str, Any]:
        with self._lock:
            state = copy.deepcopy(self._state) if self._state else {
                "phase": "idle",
                "message": "尚未扫描",
                "settings": self._settings_snapshot(),
                "groups": [],
                "stats": {},
            }
        state["settings"] = self._settings_snapshot()
        state["history"] = copy.deepcopy(self._history[-_MAX_HISTORY:])
        return {"success": True, "data": state}

    def execute(
        self, keys: Optional[Sequence[str]] = None, trigger: str = "手动"
    ) -> Dict[str, Any]:
        with self._lock:
            if not self._state or self._state.get("phase") not in {
                "ready", "done", "cancelled",
            }:
                return {"success": False, "message": "请先完成扫描预览"}
            if self._thread and self._thread.is_alive():
                return {"success": False, "message": "已有任务在运行"}
            selected = [str(key) for key in (keys or []) if str(key).strip()]
            plans = [
                plan for key, plan in self._plans.items()
                if plan.group.get("status") == "ready"
                and (not selected or key in selected)
            ]
            if not plans:
                return {"success": False, "message": "没有可执行的 ready 分组"}
            self._start_execution(plans, trigger)
        self._emit_change()
        return {"success": True, "message": f"已开始整理 {len(plans)} 个分组"}

    def _start_execution(self, plans: Sequence[GroupPlan], trigger: str) -> None:
        """调用方需持有锁；从扫描线程自动执行时复用，不再做线程互斥检查。"""
        self._stop_event.clear()
        self._state["phase"] = "executing"
        self._state["message"] = f"正在整理 {len(plans)} 个分组"
        self._state["execution"] = {
            "trigger": trigger,
            "selected": len(plans),
            "done": 0,
            "failed": 0,
            "skipped": 0,
            "removed_dirs": 0,
            "items": [],
            "started_at": time.time(),
        }
        self._state["stats"]["done"] = 0
        self._state["stats"]["failed"] = 0
        self._state["stats"]["skipped"] = 0
        self._state["stats"]["removed_dirs"] = 0
        self._thread = threading.Thread(
            target=self._execute_worker,
            args=(plans, trigger),
            name="cloudsubscribe-organize-execute",
            daemon=True,
        )
        self._thread.start()

    def stop(self) -> Dict[str, Any]:
        self._stop_event.set()
        with self._lock:
            if self._state:
                self._state["message"] = "正在停止…"
        self._emit_change()
        return {"success": True, "message": "已请求停止"}

    def history(self) -> Dict[str, Any]:
        return {
            "success": True,
            "data": copy.deepcopy(self._history[-_MAX_HISTORY:]),
        }

    # ------------------------------------------------------------------
    # 整理触发协议（transfer/hooks.py 的 OrganizeTrigger）
    # ------------------------------------------------------------------
    def request_organize(self, paths: List[str]) -> None:
        """收防抖后的文件全路径，按父目录去重后触发一次整理。

        整理进行中时本次请求丢弃并记日志（不排队，避免批量转存积压）。
        """
        parents: List[str] = []
        for raw in paths or []:
            text = str(raw or "").strip()
            if not text:
                continue
            if not text.startswith("/"):
                text = f"/{text}"
            parent = PurePosixPath(text).parent.as_posix()
            if parent in ("", ".", "/"):
                continue
            if parent not in parents:
                parents.append(parent)
        if not parents:
            return
        with self._lock:
            busy = bool(self._thread and self._thread.is_alive())
        if busy:
            logger.info(
                "整理进行中，本次转存后整理请求丢弃（不排队）：%s",
                ", ".join(parents),
            )
            return
        if len(parents) == 1:
            source = parents[0]
        else:
            try:
                common = os.path.commonpath(parents)
            except ValueError:
                common = "/"
            if common and common != "/":
                source = common
            else:
                source = parents[0]
                logger.warning(
                    "转存后整理触发的父目录无公共上级，只整理 %s，其余丢弃：%s",
                    source, ", ".join(parents[1:]),
                )
        result = self.start_scan(
            source_path=source, auto_execute=True, trigger="转存后自动"
        )
        if not result.get("success"):
            logger.warning(
                "转存后整理触发失败：%s（源目录 %s）",
                result.get("message"), source,
            )

    # ------------------------------------------------------------------
    # 扫描
    # ------------------------------------------------------------------
    def _scan_worker(
        self, source: str, settings: Dict[str, Any],
        auto_execute: bool, trigger: str,
    ) -> None:
        started = time.time()
        try:
            provider = self._provider()
            if provider is None:
                raise RuntimeError("网盘未登录或未就绪")
            snapshot = None
            if settings.get("incremental"):
                snapshot = load_snapshot(self._state_store, source)
            result, new_snapshot, scan_info = scan_source(
                provider,
                source,
                snapshot=snapshot,
                max_files=settings["max_files"],
                max_depth=settings["max_depth"],
                max_entries=max(settings["max_files"] * 5, 2000),
                stop_requested=self._stop_event.is_set,
                progress=self._update_scan_stats,
            )
            if self._state_store is not None and new_snapshot:
                save_snapshot(self._state_store, source, new_snapshot)
            with self._lock:
                if self._state.get("scan_id") != self._scan_id:
                    return
                self._state["stats"].update({
                    "directories": result.stats.directories,
                    "files": result.stats.files,
                    "videos": result.stats.videos,
                    "subtitles": result.stats.subtitles,
                    "errors": result.stats.errors,
                    "truncated": result.stats.truncated,
                    "scanned_dirs": scan_info["scanned_dirs"],
                    "skipped_dirs": scan_info["skipped_dirs"],
                })
                self._state["errors"] = list(result.errors[:20])
                if result.stats.truncated:
                    self._state["message"] = "扫描达到上限，结果仅包含已扫描部分"
                if self._stop_event.is_set():
                    self._state["phase"] = "cancelled"
                    self._state["message"] = "扫描已停止"
                    self._emit_change()
                    return
            if not result.entries:
                with self._lock:
                    self._state["phase"] = "failed"
                    self._state["message"] = "源目录没有可整理的视频文件"
                self._emit_change()
                return
            packages = build_packages(
                filter_quarantined(result.entries, self._quarantine_dir()),
                source,
                video_extensions=self._config("organize_video_extensions", None),
                subtitle_extensions=self._config("organize_subtitle_extensions", None),
            )
            with self._lock:
                self._state["message"] = f"正在识别 {len(packages)} 个作品包"
                self._state["phase"] = "recognizing"
            max_groups = settings["max_groups"]
            plans: List[GroupPlan] = []
            for index, package in enumerate(packages[:max_groups], start=1):
                if self._stop_event.is_set():
                    break
                plan = self._build_group_plan(package, index)
                plans.append(plan)
                with self._lock:
                    self._state["groups"].append(plan.group)
                    self._state["stats"]["groups"] = len(plans)
                    self._state["message"] = (
                        f"正在识别 {index}/{min(len(packages), max_groups)}"
                    )
            with self._lock:
                self._plans = {plan.key: plan for plan in plans}
                stats = self._state["stats"]
                stats["groups"] = len(plans)
                stats["ready"] = sum(
                    1 for plan in plans if plan.group["status"] == "ready"
                )
                stats["unmatched"] = sum(
                    1 for plan in plans if plan.group["status"] == "unmatched"
                )
                stats["conflict"] = sum(
                    1 for plan in plans if plan.group["status"] == "conflict"
                )
                stats["items"] = sum(
                    len(plan.targets) + len(plan.subtitles) for plan in plans
                )
                if self._stop_event.is_set():
                    self._state["phase"] = "cancelled"
                    self._state["message"] = "扫描已停止"
                else:
                    self._state["phase"] = "ready"
                    self._state["message"] = (
                        f"扫描完成：{len(plans)} 个分组，"
                        f"{stats['ready']} 个可执行，{stats['unmatched']} 个待确认"
                    )
                    if stats.get("skipped_dirs"):
                        self._state["message"] += (
                            f"（增量跳过 {stats['skipped_dirs']} 个未变目录）"
                        )
            logger.info(
                "整理台扫描完成（%s）：源=%s，目录=%s，视频=%s，分组=%s，可执行=%s，"
                "增量跳过目录=%s",
                trigger, source, result.stats.directories,
                result.stats.videos, len(plans), stats["ready"],
                scan_info["skipped_dirs"],
            )
            self._emit_change()
            if auto_execute and not self._stop_event.is_set():
                ready_plans = [
                    plan for plan in plans if plan.group.get("status") == "ready"
                ]
                if ready_plans:
                    with self._lock:
                        self._start_execution(ready_plans, f"{trigger}（自动）")
                else:
                    self._finish_history(trigger, started, note="没有可自动执行的分组")
        except Exception as error:  # noqa: BLE001
            logger.error("整理台扫描失败：%s", error, exc_info=True)
            with self._lock:
                self._state["phase"] = "failed"
                self._state["message"] = f"扫描失败：{error}"
                self._state["errors"] = [str(error)]
            self._emit_change()

    def _update_scan_stats(self, stats) -> None:
        with self._lock:
            if not self._state:
                return
            self._state["stats"].update({
                "directories": stats.directories,
                "files": stats.files,
                "videos": stats.videos,
                "subtitles": stats.subtitles,
            })
            self._state["updated_at"] = time.time()

    def _build_group_plan(self, package: PackagePlan, index: int) -> GroupPlan:
        group: Dict[str, Any] = {
            "key": package.key,
            "title": package.pack_name,
            "media_type": "tv" if package.is_tv else "movie",
            "season": package.videos[0].season if package.videos else 0,
            "year": None,
            "tmdb_id": None,
            "status": "unmatched",
            "reason": "",
            "target_dir": "",
            "episode_count": len(package.videos),
            "subtitle_count": sum(len(video.subtitles) for video in package.videos),
            "ignored_count": len(package.ignored),
            "duplicate_count": len(package.duplicates),
            "items": [],
        }
        if not package.videos:
            group["reason"] = "没有解析到视频"
            return GroupPlan(key=package.key, group=group, package=package, media=None)
        try:
            media = self._recognize_package(package)
        except Exception as error:  # noqa: BLE001
            logger.debug("整理台识别失败：%s：%s", package.pack_name, error)
            media = None
        if not media:
            group["reason"] = "媒体识别失败，请确认目录名或手动改名后重扫"
            return GroupPlan(key=package.key, group=group, package=package, media=None)
        group["title"] = getattr(media, "title", None) or package.pack_name
        group["year"] = getattr(media, "year", None)
        group["tmdb_id"] = getattr(media, "tmdb_id", None)
        group["season"] = int(package.videos[0].season or 0)

        targets: List[TargetFile] = []
        subtitles: List[TargetFile] = []
        for candidate in package.videos:
            episode = int(candidate.episode or 0) if package.is_tv else 0
            try:
                naming = self._naming
                if naming is None:
                    raise RuntimeError("命名服务尚未初始化")
                media_root = str(self._media_root or "").strip() or "/"
                target_dir, target_name = naming._platform_target(  # noqa: SLF001
                    media_root,
                    None,
                    media,
                    candidate.entry.name,
                    season=int(candidate.season or 1) if package.is_tv else None,
                    episode=episode or None,
                )
            except Exception as error:  # noqa: BLE001
                logger.debug(
                    "整理台目标路径失败：%s：%s", candidate.entry.path, error
                )
                group["reason"] = f"目标路径生成失败：{error}"
                break
            if not target_dir or not target_name:
                group["reason"] = "目标路径为空，请检查 MoviePilot 媒体库目录配置"
                break
            if target_name != candidate.entry.name:
                # 3.2.0 Q6（Howard 2026-12-02 定）：CSX 只在下载时重命名，
                # 整理扫描不再改名。源文件名与 MP 标准名不一致，说明该文件
                # 未经过下载改名（直接进 115 / 秒传 / 旧存量），CSX 不得把它
                # 原名移进媒体库，也不得改名后移入——整组留给 MP 整理链，
                # 由 MP 按自己的模板改名入库；已攒的目标一并丢弃，避免半组
                # CSX、半组 MP 的分裂状态。
                group["reason"] = (
                    "文件名未按 MP 标准命名，需走 MP 整理"
                    f"（源文件 {candidate.entry.name}，标准名 {target_name}）"
                )
                targets.clear()
                subtitles.clear()
                break
            target_dir = "/" + str(target_dir).strip("/")
            targets.append(TargetFile(
                file_id=candidate.entry.file_id,
                source_name=candidate.entry.name,
                source_dir=candidate.entry.parent_path,
                target_dir=target_dir,
                target_name=target_name,
                episode=episode,
            ))
            for subtitle in candidate.subtitles:
                label = subtitle.stem
                if label.lower().startswith(candidate.entry.stem.lower()):
                    label = label[len(candidate.entry.stem):]
                label = label.strip(" ._-")
                subtitle_name = (
                    f"{PurePosixPath(target_name).stem}"
                    f"{'.' + label if label else ''}{subtitle.suffix}"
                )
                subtitles.append(TargetFile(
                    file_id=subtitle.file_id,
                    source_name=subtitle.name,
                    source_dir=subtitle.parent_path,
                    target_dir=target_dir,
                    target_name=subtitle_name,
                    episode=episode,
                    is_subtitle=True,
                ))
        if targets:
            group["status"] = "ready"
            group["target_dir"] = targets[0].target_dir
            if group["duplicate_count"]:
                group["reason"] = f"已自动保留 {len(package.duplicates)} 个重复集的较大版本"
            group["items"] = [
                {
                    "name": item.source_name,
                    "target_name": item.target_name,
                    "episode": item.episode,
                    "kind": "subtitle" if item.is_subtitle else "video",
                }
                for item in targets + subtitles
            ]
        else:
            group["status"] = "unmatched"
            group["reason"] = group["reason"] or "没有可执行的目标文件"
        return GroupPlan(
            key=package.key,
            group=group,
            package=package,
            media=media,
            targets=targets,
            subtitles=subtitles,
        )

    def _recognize_package(self, package: PackagePlan) -> Any:
        """识别一个作品包（recognize.py 的薄转发，供漏斗等调用方复用）。"""
        return recognize_package(
            package, recognizer=self._recognizer, chain=self._chain
        )

    def _quarantine_unmatched(self) -> int:
        """把识别不了的分组文件挪到 ``<源>/<隔离目录名>/<原目录名>/``。

        隔离目录名读配置键 organize_quarantine_dir（默认 _未识别）。
        """
        source = str((self._state or {}).get("source_path") or "").strip().rstrip("/")
        if not source:
            return 0
        quarantine_dir = self._quarantine_dir()
        moved = 0
        for plan in list(self._plans.values()):
            if str(plan.group.get("status") or "") != "unmatched":
                continue
            for candidate in plan.package.videos:
                entry = candidate.entry
                parent_name = PurePosixPath(
                    str(entry.parent_path or "")
                ).name or "root"
                target = TargetFile(
                    file_id=entry.file_id,
                    source_name=entry.name,
                    source_dir=entry.parent_path,
                    target_dir=f"{source}/{quarantine_dir}/{parent_name}",
                    target_name=entry.name,
                )
                ok, _actual, reason = self._move_target(target, "suffix")
                if ok:
                    moved += 1
                else:
                    logger.warning(
                        "未识别文件移入隔离目录失败：%s/%s，%s",
                        entry.parent_path, entry.name, reason,
                    )
        if moved:
            logger.info(
                "未识别文件已移入隔离目录 %s 个：%s/%s",
                moved, source, quarantine_dir,
            )
        return moved

    # ------------------------------------------------------------------
    # 执行
    # ------------------------------------------------------------------
    def _execute_worker(self, plans: Sequence[GroupPlan], trigger: str) -> None:
        started = time.time()
        total_done = total_failed = total_skipped = total_removed_dirs = 0
        for plan in plans:
            if self._stop_event.is_set():
                break
            with self._lock:
                self._state["message"] = f"正在整理：{plan.group.get('title')}"
            try:
                result = self._execute_plan(plan)
            except Exception as error:  # noqa: BLE001
                logger.error(
                    "整理台执行分组失败：%s：%s", plan.key, error, exc_info=True
                )
                result = {"done": 0, "failed": 1, "skipped": 0, "items": [{
                    "name": plan.group.get("title"), "success": False,
                    "reason": str(error),
                }]}
            total_done += result["done"]
            total_failed += result["failed"]
            total_skipped += result["skipped"]
            total_removed_dirs += result.get("removed_dirs", 0)
            with self._lock:
                plan.group["status"] = "done" if not result["failed"] else "partial"
                plan.group["result"] = {
                    "done": result["done"],
                    "failed": result["failed"],
                    "skipped": result["skipped"],
                }
                stats = self._state["stats"]
                stats["done"] = total_done
                stats["failed"] = total_failed
                stats["skipped"] = total_skipped
                stats["removed_dirs"] = total_removed_dirs
                execution = self._state.setdefault("execution", {})
                execution["done"] = total_done
                execution["failed"] = total_failed
                execution["skipped"] = total_skipped
                execution["removed_dirs"] = total_removed_dirs
                execution.setdefault("items", []).extend(result["items"][:50])
                execution["items"] = execution["items"][:300]
        quarantined = 0
        if not self._stop_event.is_set():
            try:
                quarantined = self._quarantine_unmatched()
            except Exception as error:  # noqa: BLE001 - 隔离失败不影响整理结论
                logger.warning("未识别文件隔离失败：%s", error)
        with self._lock:
            self._state["stats"]["quarantined"] = quarantined
        cancelled = self._stop_event.is_set()
        with self._lock:
            self._state["phase"] = "cancelled" if cancelled else "done"
            self._state["message"] = (
                "整理已停止" if cancelled else
                f"整理完成：成功 {total_done}，跳过 {total_skipped}，失败 {total_failed}"
                + (f"，清理空目录 {total_removed_dirs} 个" if total_removed_dirs else "")
            )
            self._state["finished_at"] = time.time()
        self._finish_history(
            trigger, started, done=total_done, failed=total_failed,
            skipped=total_skipped, removed_dirs=total_removed_dirs,
            cancelled=cancelled,
        )
        self._emit_change()

    def _execute_plan(self, plan: GroupPlan) -> Dict[str, Any]:
        done = failed = skipped = 0
        items: List[Dict[str, Any]] = []
        policy = str(self._config("organize_conflict_policy", "skip") or "skip")
        # 视频先处理；视频被跳过后其字幕也不再搬。
        moved_episodes = set()
        moved_movie_dirs = set()
        video_results = self._move_targets_batch(plan.targets, policy)
        for target in plan.targets:
            if self._stop_event.is_set():
                break
            success, actual_name, reason = video_results.get(
                target.file_id, (False, target.target_name, "未执行")
            )
            moved = bool(success)
            if success:
                done += 1
                self._generate_strm_for_target(target, actual_name)
                if target.episode:
                    moved_episodes.add(target.episode)
                else:
                    moved_movie_dirs.add(target.target_dir)
            elif reason.startswith("skip:"):
                skipped += 1
                success = False
            else:
                failed += 1
            items.append({
                "name": target.source_name,
                "episode": target.episode,
                "target": safe_join(
                    target.target_dir, actual_name or target.target_name
                ),
                "success": bool(success),
                "skipped": bool(reason.startswith("skip:")),
                "reason": reason.removeprefix("skip:") if reason else "",
            })
            if not moved:
                continue

        subtitle_skips: Dict[str, str] = {}
        subtitle_targets: List[TargetFile] = []
        for target in plan.subtitles:
            if self._stop_event.is_set():
                break
            video_missing = (
                target.episode not in moved_episodes
                if target.episode else target.target_dir not in moved_movie_dirs
            )
            if video_missing:
                subtitle_skips[target.file_id] = "对应视频未搬，字幕跳过"
            else:
                subtitle_targets.append(target)
        subtitle_results = self._move_targets_batch(subtitle_targets, policy)
        for target in plan.subtitles:
            if self._stop_event.is_set():
                break
            if target.file_id in subtitle_skips:
                skipped += 1
                items.append({
                    "name": target.source_name,
                    "target": safe_join(
                        target.target_dir, target.target_name
                    ),
                    "success": False,
                    "skipped": True,
                    "reason": subtitle_skips[target.file_id],
                })
                continue
            success, actual_name, reason = subtitle_results.get(
                target.file_id, (False, target.target_name, "未执行")
            )
            if success:
                done += 1
            elif reason.startswith("skip:"):
                skipped += 1
                success = False
            else:
                failed += 1
            items.append({
                "name": target.source_name,
                "target": safe_join(
                    target.target_dir, actual_name or target.target_name
                ),
                "success": bool(success),
                "skipped": bool(reason.startswith("skip:")),
                "reason": reason.removeprefix("skip:") if reason else "",
            })
        removed_dirs = 0
        if done and not self._stop_event.is_set():
            source_dirs = {
                item.source_dir for item in [*plan.targets, *plan.subtitles]
                if item.source_dir
            }
            removed_dirs = self._prune_empty_dirs(
                source_dirs, str((self._state or {}).get("source_path") or "")
            )
        return {
            "done": done, "failed": failed, "skipped": skipped,
            "removed_dirs": removed_dirs, "items": items,
        }

    def organize_one(
        self,
        source_dir: str,
        source_name: str,
        target_dir: str,
        target_name: str,
        *,
        episode: int = 0,
        policy: str = "",
        generate_strm: bool = True,
    ) -> Dict[str, Any]:
        """单文件整理：把一个文件从待整理目录搬到媒体库目标路径。

        供「上传到待整理目录 → CS 自己整理」这条链使用：调用方已经知道
        源文件与目标路径（由 naming._platform_target 算好），这里只做
        「确保目标目录存在 → 移动 → 生成 STRM」，不扫目录、不建计划、
        不动其它文件。只移动、不改名（3.2.0 Q6）：目标名必须与源文件
        名一致（文件已在下载时改好名），不一致时拒绝整理——调用方应把
        该文件留给 MP 整理链，由 MP 改名入库，而不是由 CSX 原名移入。

        失败一律返回 ``success=False`` 与中文原因，不抛异常——调用方
        （跨盘后处理）按失败处理进漏斗退避，文件留在待整理目录，下一轮
        重试即可。改名拒绝的失败带 ``reason="name_mismatch"``，供调用
        方区分“可回落 MP 整理”与“整理本身失败”。
        """
        source_dir = str(source_dir or "").strip().rstrip("/")
        source_name = str(source_name or "").strip()
        target_dir = str(target_dir or "").strip().rstrip("/")
        target_name = str(target_name or "").strip()
        if not source_dir or not source_name or not target_dir or not target_name:
            return {"success": False, "message": "整理参数不完整"}
        if target_name != source_name:
            # 3.2.0 Q6：CSX 不再改名。目标名与源文件名不一致说明该文件
            # 未经过下载改名，拒绝整理，不原名入库；调用方回落 MP 整理。
            return {
                "success": False,
                "reason": "name_mismatch",
                "message": (
                    "目标名与源文件名不一致，CSX 不再改名："
                    f"{source_name}（目标 {target_name}），请走 MP 整理"
                ),
            }
        provider = self._provider()
        if provider is None:
            return {"success": False, "message": "网盘未就绪"}
        try:
            entry = provider.find_file(source_dir, source_name)
        except Exception as error:  # noqa: BLE001 - 查不到按源文件不存在
            logger.debug("单文件整理查询源文件失败：%s", error, exc_info=True)
            entry = None
        if entry is None:
            return {"success": False, "message": "源文件已不存在"}
        created = self._ensure_target_dir(target_dir)
        if not created:
            return {"success": False, "message": f"目标目录不可用：{target_dir}"}
        # 刚建/刚确认的目录，别用扫描期的旧名单缓存判重。
        self._target_name_cache.pop(target_dir, None)
        target = TargetFile(
            file_id=str(entry.get("file_id") or entry.get("id") or ""),
            source_name=source_name,
            source_dir=source_dir,
            target_dir=target_dir,
            target_name=target_name,
            episode=int(episode or 0),
        )
        effective_policy = str(
            policy or self._config("organize_conflict_policy", "skip") or "skip"
        )
        success, actual_name, reason = self._move_target(target, effective_policy)
        if not success:
            skipped = reason.startswith("skip:")
            return {
                "success": False,
                "skipped": bool(skipped),
                "target": safe_join(
                    target_dir, actual_name or target_name
                ),
                "message": reason.removeprefix("skip:") if reason else "整理失败",
            }
        if generate_strm:
            self._generate_strm_for_target(target, actual_name)
        logger.info(
            "单文件整理完成：%s/%s -> %s",
            source_dir, source_name,
            safe_join(target_dir, actual_name or target_name),
        )
        return {
            "success": True,
            "skipped": False,
            "target": safe_join(
                target_dir, actual_name or target_name
            ),
            "actual_name": actual_name or target_name,
            "message": "",
        }

    def _ensure_target_dir(self, target_dir: str) -> bool:
        """确保目标目录存在（115 移动不会自动建目录）。"""
        provider = self._provider()
        if provider is None:
            return False
        try:
            resolved = provider.resolve_directory(target_dir, create=True)
        except Exception as error:  # noqa: BLE001
            logger.debug("单文件整理创建目标目录失败：%s", error, exc_info=True)
            return False
        if isinstance(resolved, dict):
            return resolved.get("dir_id") is not None
        return getattr(resolved, "dir_id", None) is not None

    def cleanup_empty_dirs(self, source_path: str = "") -> Dict[str, Any]:
        """手动清理源目录下所有空目录（仅空目录，移入回收站）。"""
        source = (
            str(source_path or "").strip()
            or str(self._config("organize_staging_path", "") or "").strip()
        )
        if not source:
            return {"success": False, "message": "请先选择 115 待整理源目录"}
        if not source.startswith("/"):
            source = f"/{source}"
        root = "/" + source.strip("/")
        if root == "/":
            return {"success": False, "message": "源目录不能是网盘根目录"}
        with self._lock:
            if self._thread and self._thread.is_alive():
                return {"success": False, "message": "已有整理任务在运行，请先等待完成"}
        try:
            max_dirs = self._settings_snapshot()["max_dirs"]
            paths, scanned, truncated = self._collect_directories(root, max_dirs)
            removed = self._prune_empty_dirs(paths, root)
        except Exception as error:  # noqa: BLE001
            logger.error("整理台清理空目录失败：%s：%s", root, error, exc_info=True)
            return {"success": False, "message": f"清理失败：{error}"}
        message = f"已扫描 {scanned} 个目录，清理空目录 {removed} 个"
        if truncated:
            message += "（目录过多，仅处理前 1000 个）"
        logger.info("整理台手动清理空目录：%s，扫描=%s，清理=%s", root, scanned, removed)
        return {
            "success": True,
            "message": message,
            "data": {"scanned": scanned, "removed": removed, "truncated": truncated},
        }

    def _collect_directories(
        self, source_root: str, max_dirs: int = DEFAULT_MAX_DIRS
    ) -> Tuple[List[str], int, bool]:
        """列出源根下所有目录路径，供空目录清理使用。"""
        provider = self._provider()
        if provider is None:
            raise RuntimeError("网盘未登录或未就绪")
        root = "/" + str(source_root or "").strip("/")
        resolved = provider.resolve_directory(root)
        dir_id = resolved.get("dir_id") if isinstance(resolved, dict) else None
        if dir_id is None:
            raise RuntimeError(f"无法解析源目录：{root}")
        paths: List[str] = []
        stack: List[Tuple[str, str, int]] = [(str(dir_id), root, 0)]
        visited: set = set()
        truncated = False
        while stack:
            if len(paths) >= max_dirs:
                truncated = True
                break
            cid, path, depth = stack.pop()
            if cid in visited:
                continue
            visited.add(cid)
            # dev.23：底层 list_directory 失败改抛错后这里接住，跳过
            # 该子树（旧行为是返回 []，同样跳过），不中断整轮清理。
            try:
                children = provider.list_directory(cid) or ()
            except Exception as error:  # noqa: BLE001
                logger.debug(f"空目录清理列目录失败：{path}：{error}")
                continue
            for item in children:
                if not isinstance(item, dict) or not item.get("is_dir"):
                    continue
                name = str(item.get("name") or "").strip()
                if not name:
                    continue
                child = f"{path.rstrip('/')}/{name}" if path != "/" else f"/{name}"
                paths.append(child)
                if len(paths) >= max_dirs:
                    truncated = True
                    break
                if depth < _PRUNE_MAX_DEPTH:
                    child_id = str(item.get("id") or item.get("fileid") or "")
                    if child_id:
                        stack.append((child_id, child, depth + 1))
            if truncated:
                break
        return paths, len(paths), truncated

    def _prune_empty_dirs(self, paths: Sequence[str], source_root: str) -> int:
        """删除本次搬空后的源目录，最多清理到源根（不含源根）。"""
        provider = self._provider()
        root = "/" + str(source_root or "").strip("/")
        if provider is None or not root or root == "/":
            return 0
        protected = {
            str(target.target_dir).rstrip("/")
            for plan in (self._plans or {}).values()
            for target in [*plan.targets, *plan.subtitles]
            if target.target_dir
        }
        removed = 0
        candidates = sorted(
            {str(path).rstrip("/") for path in paths if str(path).strip()},
            key=lambda path: path.count("/"), reverse=True,
        )
        for start in candidates:
            current = start
            while current != root and current.startswith(root + "/"):
                if current in protected:
                    break
                try:
                    resolved = provider.resolve_directory(current)
                    dir_id = (
                        resolved.get("dir_id") if isinstance(resolved, dict) else None
                    )
                    if dir_id is None:
                        break
                    listing = provider.list_directory(dir_id) or []
                    if listing:
                        break
                    result = provider.delete_files([dir_id])
                    deleted = result.get("deleted") if isinstance(result, dict) else None
                    if int(dir_id) not in {int(x) for x in (deleted or [])}:
                        break
                    removed += 1
                    logger.info("整理台清理空目录：%s", current)
                except Exception as error:  # noqa: BLE001
                    logger.debug("整理台清理空目录失败：%s：%s", current, error)
                    break
                current = str(PurePosixPath(current).parent)
        return removed

    # ------------------------------------------------------------------
    # 批量移动（新驱动签名）
    # ------------------------------------------------------------------
    def _move_targets_batch(
        self, targets: Sequence[TargetFile], policy: str
    ) -> Dict[str, Tuple[bool, str, str]]:
        """按目标目录批量移动（新驱动签名），只移动、不改名。

        3.2.0 Q6（Howard 2026-12-02 定）：CSX 只在下载时重命名，整理
        不再改名。走到这里的文件名就是最终名（调用方已保证
        ``target.target_name == target.source_name``，见
        ``_build_group_plan`` 的门与 ``organize_one`` 的拒绝逻辑），
        因此不再调 ``rename_files``，也不再拼扩展名——旧的
        ``_target_final_name``（目标名自带 .mkv 时又补源 .mp4，拼出
        “.mkv.mp4”双扩展名，宝珠 S01E25）随改名一步一起删掉，双扩展
        名的根因随之消失：没有任何代码再往文件名后追加扩展名。
        移动走 ``P115Provider``：``move_files([{file_id, target_dir,
        new_name, name, size, is_dir}])``，item 自带 ``target_dir``，
        不再收 ``save_path``；返回 ``{success, moved/renamed, failed,
        errors}``，不返回新 item。每批 ``organize_batch_size``（默认
        100），批间 pacing 靠驱动的限流器。
        """
        results: Dict[str, Tuple[bool, str, str]] = {}
        if not targets:
            return results
        provider = self._provider()
        if provider is None:
            return {
                target.file_id: (False, target.target_name, "网盘未就绪")
                for target in targets
            }
        batch_size = max(
            1, int(self._config("organize_batch_size", DEFAULT_BATCH_SIZE) or DEFAULT_BATCH_SIZE)
        )

        prepared: List[Tuple[TargetFile, SimpleNamespace, str]] = []
        for target in targets:
            if self._stop_event.is_set():
                break
            entry = self._find_entry(target)
            if entry is None:
                results[target.file_id] = (False, target.target_name, "源文件已不存在")
                continue
            # 只移动不改名：最终名就是源文件名。目标名与源文件名不一致
            # 是调用方漏网的未改名文件，这里直接失败，不替它改名也不原
            # 名入库——调用方应把它留给 MP 整理链。
            final_name = target.source_name
            if target.target_name != target.source_name:
                results[target.file_id] = (
                    False, final_name,
                    "目标名与源文件名不一致，CSX 不再改名，需走 MP 整理",
                )
                continue
            existing = self._directory_names(target.target_dir)
            if existing is None:
                results[target.file_id] = (
                    False, final_name, "无法读取目标目录，已跳过（避免覆盖）"
                )
                continue
            if target.source_dir == target.target_dir and target.source_name == final_name:
                results[target.file_id] = (True, final_name, "")
                continue
            if final_name in existing:
                if policy != "suffix":
                    results[target.file_id] = (
                        False, final_name, "skip:目标同名文件已存在"
                    )
                    continue
                for index in range(2, 100):
                    candidate = suffix_name(final_name, index)
                    if candidate not in existing:
                        final_name = candidate
                        break
                else:
                    results[target.file_id] = (
                        False, final_name, "目标同名文件过多，已跳过"
                    )
                    continue
            existing.add(final_name)
            prepared.append((target, entry, final_name))

        move_groups: Dict[str, List[Tuple[TargetFile, SimpleNamespace, str]]] = {}
        for target, entry, final_name in prepared:
            if target.file_id in results:
                continue
            if target.source_dir == target.target_dir:
                results[target.file_id] = (True, final_name, "")
                self._remember_target_name(target.target_dir, final_name)
                continue
            move_groups.setdefault(target.target_dir, []).append(
                (target, entry, final_name)
            )

        for target_dir, group in move_groups.items():
            for start in range(0, len(group), batch_size):
                if self._stop_event.is_set():
                    break
                chunk = group[start:start + batch_size]
                # 文件已是最终名：move 的 name/size 按源文件算，驱动用它
                # 做移动后轮询确认的匹配。
                items = [
                    {
                        "file_id": target.file_id,
                        "target_dir": target_dir,
                        "new_name": final_name,
                        "name": final_name,
                        "size": int(entry.size or 0),
                        "is_dir": False,
                    }
                    for target, entry, final_name in chunk
                ]
                try:
                    resp = provider.move_files(items)
                except Exception as error:  # noqa: BLE001
                    logger.warning("整理台批量移动失败：%s，%s", target_dir, error)
                    for target, _entry, final_name in chunk:
                        results[target.file_id] = (
                            False, final_name, f"移动失败：{error}"
                        )
                    continue
                ok_ids = {
                    str(item) for item in (resp.get("moved") or [])
                } if isinstance(resp, dict) else set()
                for target, _entry, final_name in chunk:
                    if str(target.file_id) in ok_ids:
                        results[target.file_id] = (True, final_name, "")
                        self._remember_target_name(target_dir, final_name)
                    else:
                        results[target.file_id] = (False, final_name, "移动失败")
        return results

    def _remember_target_name(self, path: str, name: str) -> None:
        names = self._target_name_cache.get(path)
        if isinstance(names, set) and name:
            names.add(name)

    def _move_target(self, target: TargetFile, policy: str) -> Tuple[bool, str, str]:
        """单文件版 _move_targets_batch（organize_one 与隔离共用）。

        只移动、不改名（3.2.0 Q6）：最终名就是源文件名；目标名与源文
        件名不一致时直接失败，不替它改名也不原名入库。
        """
        provider = self._provider()
        if provider is None:
            return False, target.target_name, "网盘未就绪"
        entry = self._find_entry(target)
        if entry is None:
            return False, target.target_name, "源文件已不存在"
        final_name = target.source_name
        if target.target_name != target.source_name:
            return (
                False, final_name,
                "目标名与源文件名不一致，CSX 不再改名，需走 MP 整理",
            )
        existing = self._directory_names(target.target_dir)
        if existing is None:
            return False, final_name, "无法读取目标目录，已跳过（避免覆盖）"
        if target.source_dir == target.target_dir and target.source_name == final_name:
            return True, final_name, ""
        if final_name in existing:
            if policy != "suffix":
                return False, final_name, "skip:目标同名文件已存在"
            for index in range(2, 100):
                candidate = suffix_name(final_name, index)
                if candidate not in existing:
                    final_name = candidate
                    break
            else:
                return False, final_name, "目标同名文件过多，已跳过"
            existing.add(final_name)

        if target.source_dir == target.target_dir:
            # 同目录且同名：已经在目标位置，无需移动。
            return True, final_name, ""

        try:
            resp = provider.move_files([{
                "file_id": target.file_id,
                "target_dir": target.target_dir,
                "new_name": final_name,
                "name": final_name,
                "size": int(entry.size or 0),
                "is_dir": False,
            }])
        except Exception as error:  # noqa: BLE001
            return False, final_name, f"移动失败：{error}"
        ok_ids = {
            str(item) for item in (resp.get("moved") or [])
        } if isinstance(resp, dict) else set()
        if str(target.file_id) not in ok_ids:
            return False, final_name, "移动失败"
        if existing is not None:
            existing.add(final_name)
        return True, final_name, ""

    def _find_entry(self, target: TargetFile) -> Optional[SimpleNamespace]:
        """从扫描缓存取条目；没有再经 provider.find_file 精确查一次。"""
        for plan in self._plans.values():
            for candidate in plan.package.videos:
                if candidate.entry.file_id == target.file_id:
                    return SimpleNamespace(
                        file_id=candidate.entry.file_id,
                        name=candidate.entry.name,
                        size=int(candidate.entry.size or 0),
                        parent_path=candidate.entry.parent_path,
                    )
                for subtitle in candidate.subtitles:
                    if subtitle.file_id == target.file_id:
                        return SimpleNamespace(
                            file_id=subtitle.file_id,
                            name=subtitle.name,
                            size=int(subtitle.size or 0),
                            parent_path=subtitle.parent_path,
                        )
        provider = self._provider()
        if provider is None:
            return None
        try:
            found = provider.find_file(target.source_dir, target.source_name)
        except Exception:  # noqa: BLE001
            return None
        if not isinstance(found, dict):
            return None
        return SimpleNamespace(
            file_id=str(found.get("file_id") or found.get("id") or ""),
            name=str(found.get("name") or target.source_name),
            size=int(found.get("size") or 0),
            parent_path=str(found.get("parent_path") or target.source_dir),
        )

    def _directory_names(self, path: str) -> Optional[set]:
        cached = self._target_name_cache.get(path, "__missing__")
        if cached != "__missing__":
            return cached
        provider = self._provider()
        if provider is None:
            return None
        try:
            resolved = provider.resolve_directory(path)
            dir_id = resolved.get("dir_id") if isinstance(resolved, dict) else None
            if dir_id is None:
                # 目标目录尚不存在：视为空（移动时会建目录）。
                names: set = set()
            else:
                listing = provider.list_directory(dir_id) or []
                names = {
                    str(item.get("name") or "")
                    for item in listing
                    if isinstance(item, dict)
                }
            self._target_name_cache[path] = names
            return names
        except Exception as error:  # noqa: BLE001
            logger.debug("整理台读取目标目录失败：%s：%s", path, error)
            self._target_name_cache[path] = None
            return None

    def _generate_strm_for_target(
        self, target: TargetFile, actual_name: str
    ) -> None:
        """整理完顺手生成 STRM（经注入的 strm_service，不二次扫描）。"""
        if target.is_subtitle:
            return
        if not self._config("organize_generate_strm", True):
            return
        strm_service = self._strm_service
        if strm_service is None:
            return
        try:
            strm_service.generate_strm(target.target_dir, actual_name)
        except Exception as error:  # noqa: BLE001
            logger.warning(
                "整理台生成 STRM 失败：%s/%s：%s",
                target.target_dir, actual_name, error,
            )

    # ------------------------------------------------------------------
    # 配置、历史与通知
    # ------------------------------------------------------------------
    def _settings_snapshot(self) -> Dict[str, Any]:
        return {
            "source_path": str(self._config("organize_staging_path", "") or ""),
            "max_files": self._normalize_max_files(
                self._config("organize_max_files", DEFAULT_MAX_FILES)
            ),
            "max_depth": max(
                1, min(int(self._config("organize_max_depth", DEFAULT_MAX_DEPTH) or DEFAULT_MAX_DEPTH), 20)
            ),
            "max_groups": max(
                1, int(self._config("organize_max_groups", DEFAULT_MAX_GROUPS) or DEFAULT_MAX_GROUPS)
            ),
            "max_dirs": max(
                1, int(self._config("organize_max_dirs", DEFAULT_MAX_DIRS) or DEFAULT_MAX_DIRS)
            ),
            "batch_size": max(
                1, int(self._config("organize_batch_size", DEFAULT_BATCH_SIZE) or DEFAULT_BATCH_SIZE)
            ),
            "include_subtitles": bool(
                self._config("organize_include_subtitles", True)
            ),
            "conflict_policy": str(
                self._config("organize_conflict_policy", "skip") or "skip"
            ),
            "incremental_enabled": bool(
                self._config("organize_increment_enabled", True)
            ),
            "generate_strm": bool(
                self._config("organize_generate_strm", True)
            ),
            "schedule_enabled": bool(
                self._config("organize_schedule_enabled", False)
            ),
            # 3.8.0：整理定时改间隔；cron 不再出现在快照里。
            "schedule_interval_hours": clamp_organize_schedule_interval_hours(
                self._config("organize_schedule_interval_hours", 24)
            ),
            "schedule_auto_execute": bool(
                self._config("organize_schedule_auto_execute", True)
            ),
        }

    def _normalize_max_files(self, value: Any) -> int:
        try:
            number = int(value or DEFAULT_MAX_FILES)
        except (TypeError, ValueError):
            number = DEFAULT_MAX_FILES
        return max(1, min(number, 5000))

    def _finish_history(
        self, trigger: str, started: float, done: int = 0, failed: int = 0,
        skipped: int = 0, removed_dirs: int = 0, cancelled: bool = False,
        note: str = "",
    ) -> None:
        with self._lock:
            if not self._state:
                return
            record = {
                "scan_id": self._state.get("scan_id"),
                "trigger": trigger,
                "source_path": self._state.get("source_path"),
                "started_at": started,
                "finished_at": time.time(),
                "groups": self._state.get("stats", {}).get("groups", 0),
                "ready": self._state.get("stats", {}).get("ready", 0),
                "done": done,
                "failed": failed,
                "skipped": skipped,
                "removed_dirs": removed_dirs,
                "cancelled": cancelled,
                "note": note,
            }
            self._history.append(record)
            self._history = self._history[-_MAX_HISTORY:]
        notify = self._notify
        trigger_is_schedule = "定时" in str(trigger)
        if trigger_is_schedule and notify is not None and not cancelled:
            try:
                fallback_text = (
                    f"源目录：{record['source_path']}\n"
                    f"分组：{record['groups']}，可执行：{record['ready']}\n"
                    f"成功 {done}，跳过 {skipped}，失败 {failed}"
                    + (f"\n清理空目录：{removed_dirs} 个" if removed_dirs else "")
                )
                notify("115 网盘整理完成", fallback_text)
            except Exception as error:  # noqa: BLE001
                logger.debug("整理台通知发送失败：%s", error)
