"""极简落盘模块（CloudSubscribeLite 瘦身重构第 1 批）。

只做一件事：把一个已匹配的订阅资源落盘到 115 的转存目录
``/Alist/影视/moviepilot/转存``，再尽力通知 115STRM 即时整理。

两路分叉（决策 1C，见 docs/plan/2026-11-30-cslite重构-调研与架构.md §4）：
- 115 分享 → 同盘：``SHARE_TRANSFER`` 服务端直存（``drive/p115/share.py``），
  不经过本地磁盘。
- 目标盘内已有文件（``cloud://`` 直连）→ 服务端移动到转存目录
  （``FILE_MUTATION.move_file``），再由 115STRM 整理进媒体库；旧链的
  ``direct_cloud_resource`` 分支是“已在目标盘，直接整理”，新链无 MP
  整理可接，改走“先移到转存目录、再由 115STRM 整理”，终态一致。
- 夸克分享 → 跨盘：``CrossTransferTaskManager.create(..., download_only=True)``
  （``core/transfer.py``）。秒传命中时文件已在 115 /转存；未命中时先下载到
  本地 ``/downloads``，再经 ``LOCAL_UPLOAD`` 实传到 115 /转存目录，传完删
  本地中继（``handlers/sync/transfer_ops.py:1153 _upload_to_transfer_dir``
  的最小复刻）。

配置口径（当前线上值，不改语义）：
- ``upload_to_transfer_only`` 开：跨盘下载完上传到转存目录即完成，交 115STRM
  整理；``organize_after_upload`` 关：不走本插件整理。
- 两个开关都从**插件实例**上读（``_apply_plugin_config`` 把配置写到插件
  实例属性上）。注意：旧 ``transfer_ops`` 经 ``SyncHandler`` 委托链读
  ``_upload_to_transfer_only`` 时恒为 False（SyncHandler 没有该属性也没有
  ``__getattr__``，委托在 SyncHandler 处断掉）——旧链的跨盘分支实际上从未
  走过上传到转存目录那条路，而是回落 MP 整理；新模块修了这个读法。

支撑组件（第 2 批：``landing_support.py``）：
- 搜索开场 / 分享解析 / 目标命名 / 文件匹配 / 媒体识别由
  ``LandingComponents`` 提供（从已删的 ``handlers/sync/`` 里抽出的
  最小子集：``subscribe_flow`` / ``resource_transfer`` /
  ``file_matching`` / ``naming`` / 媒体识别）。落盘本身（本模块的
  ``land_item`` / ``land_items``）不经过旧 ``SyncHandler``。
- 本模块不做：集数判重、洗版比较、磁力/离线排队、STRM 生成、MP 整理触发、
  订阅 note 对账。缺集只按“网盘季目录实际存在的集”算（媒体服务器扫描跳过，
  网盘扫描本身就是旧流程判定缺集的权威口径）。

115STRM 通知：落盘成功后按目录批量调一次
``POST {mp_base_url}/api/v1/plugin/P115StrmHelperX/manual_transfer``，
payload ``{"path": "<115 网盘目录>"}``。失败只记日志，不影响落盘结果。
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any, Dict, List, Optional, Set

try:  # 单测环境可能不注入宿主日志
    from app.log import logger
except Exception:  # noqa: BLE001
    import logging

    logger = logging.getLogger(__name__)

from app.schemas.types import MediaType

from ..delegation import OwnerDelegator
from .landing_support import build_landing_components
from ..cloud import CloudDriveCapability, CloudFile
from ..share_link import canonicalize_share_url

#: 默认转存目录（配置读不到时兜底，与线上配置值一致）。
DEFAULT_TRANSFER_DIR = "/Alist/影视/moviepilot/转存"
#: 115STRM 手动整理接口（插件内相对路径）。
STRM_MANUAL_TRANSFER_PATH = "/api/v1/plugin/P115StrmHelperX/manual_transfer"
#: MP 本地地址默认值（配置项 mp_base_url 的默认值）。
DEFAULT_MP_BASE_URL = "http://127.0.0.1:3000"


@dataclass
class LandingItem:
    """一个已匹配、待落盘的订阅资源（最小链的输入）。"""

    share_url: str = ""
    file_id: str = ""
    file_name: str = ""
    size: int = 0
    sha1: str = ""
    #: 落盘后的目标文件名（规范名；空则用源文件名）。
    target_name: str = ""
    #: 目标保存目录；空则用转存目录。
    save_path: str = ""
    season: Optional[int] = None
    episode: Optional[int] = None
    media_type: str = ""
    #: 展示用媒体身份（tmdb_id / media_type / season / year / media_title）。
    media: Dict[str, Any] = field(default_factory=dict)
    #: 原始文件 dict（带 url / cloud_path / _cloud_file 等时优先用它）。
    file: Dict[str, Any] = field(default_factory=dict)
    #: 手动资源标记：True 时跨盘不受 cross_transfer_enabled 开关限制
    #:（与旧 transfer_ops 的 is_manual_override 口径一致）。
    is_manual: bool = False

    @property
    def effective_target_name(self) -> str:
        return str(self.target_name or self.file_name or "").strip()


@dataclass
class LandingResult:
    """单条落盘结果。"""

    success: bool
    file_id: str = ""
    target_path: str = ""
    #: share_transfer | cross_rapid | cross_download_upload |
    #: cross_download_only | already_exists | direct_cloud_move
    method: str = ""
    message: str = ""
    episode: Optional[int] = None
    #: 最小 history 用字段（land_items 统一补齐，供 runtime 追加记录）。
    share_url: str = ""
    target_name: str = ""
    source_file_name: str = ""
    size: int = 0
    cloud_dir: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "success": bool(self.success),
            "file_id": self.file_id,
            "target_path": self.target_path,
            "method": self.method,
            "message": self.message,
            "episode": self.episode,
            "share_url": self.share_url,
            "target_name": self.target_name,
            "source_file_name": self.source_file_name,
            "size": self.size,
            "cloud_dir": self.cloud_dir,
        }


class LandingService(OwnerDelegator):
    """极简落盘服务：同盘直存 / 跨盘下载 + 上传转存目录 + 通知 115STRM。"""

    # ------------------------------------------------------------------
    # 宿主句柄（只读插件实例与落盘支撑组件）
    # ------------------------------------------------------------------
    def _landing_components(self) -> Any:
        """落盘支撑组件（第 2 批：landing_support，替代已删的 SyncHandler）。"""
        components = self.__dict__.get("_landing_components")
        if components is None:
            components = build_landing_components(self._owner)
            object.__setattr__(self, "_landing_components", components)
        return components

    # -- 供其它模块复用的媒体识别入口（原 SyncHandler 同名方法瘦版）--
    # 插件的 __getattr__ 经 _COMPONENT_TYPES 解析到本服务，hook /
    # platform_agent 等模块直接调 self._recognize_media_once 等即可。
    def _recognize_media_once(self, key, **kwargs):
        return self._landing_components()._support.recognize_media_once(key, **kwargs)

    def _subscribe_mediainfo(self, subscribe, media_type, *, cache=True):
        return self._landing_components()._support.subscribe_mediainfo(
            subscribe, media_type, cache=cache
        )

    def repair_subscribe_tmdb_id(self, subscribe) -> bool:
        return self._landing_components()._support.repair_subscribe_tmdb_id(subscribe)

    def build_transient_media_target(self, media, target_id=-1, **kwargs):
        return self._landing_components()._support.build_transient_media_target(
            media, target_id=target_id, **kwargs
        )

    def preview_resource_files(self, share_url: str):
        return self._landing_components().resource_transfer.preview_resource_files(
            share_url
        )

    def _config_flag(self, name: str, default: bool = False) -> bool:
        """配置开关：只读插件实例（配置真正落点，类属性带默认值）。"""
        try:
            value = getattr(self._owner, f"_{name}", None)
        except Exception:  # noqa: BLE001 - 读不到按缺省
            value = None
        if value is not None:
            return bool(value)
        return bool(default)

    @property
    def transfer_dir(self) -> str:
        """转存目录：支撑组件的当前盘路径优先，插件配置次之。"""
        components = self._landing_components()
        if components is not None:
            value = str(getattr(components, "_cloud_transfer_path", "") or "").strip()
            if value:
                return value.rstrip("/") or "/"
        value = str(
            getattr(self._owner, "_p115_transfer_path", "") or ""
        ).strip()
        if value:
            return value.rstrip("/") or "/"
        return DEFAULT_TRANSFER_DIR

    @property
    def _target_drive(self) -> Any:
        return getattr(self._owner, "_cloud_drive", None)

    @property
    def _cross_manager(self) -> Any:
        return getattr(self._owner, "_cross_transfer_manager", None)

    def _stop_requested(self) -> bool:
        checker = getattr(self._owner, "_stop_requested", None)
        if callable(checker):
            try:
                return bool(checker())
            except Exception:  # noqa: BLE001 - 读不到按未停止
                return False
        return False

    # ------------------------------------------------------------------
    # 单条落盘：按来源分两路
    # ------------------------------------------------------------------
    def land_item(self, item: LandingItem) -> LandingResult:
        """落盘一条已匹配资源。失败返回 success=False，不抛错。"""
        share_url = canonicalize_share_url(str(item.share_url or "").strip())
        if not share_url or not str(item.file_id or "").strip():
            return LandingResult(
                success=False, file_id=str(item.file_id or ""),
                message="缺少分享链接或文件 ID", episode=item.episode,
            )
        target_name = item.effective_target_name
        if not target_name:
            return LandingResult(
                success=False, file_id=str(item.file_id or ""),
                message="缺少目标文件名", episode=item.episode,
            )
        save_path = str(item.save_path or "").strip().rstrip("/") or self.transfer_dir
        drive = self._target_drive
        if drive is None:
            return LandingResult(
                success=False, file_id=str(item.file_id or ""),
                message="目标网盘未就绪", episode=item.episode,
            )
        try:
            source = self._source_provider(share_url)
            cross = bool(
                source is not None
                and getattr(source, "key", "") != getattr(drive, "key", "")
            )
            if not cross and self._is_direct_cloud_resource(share_url):
                return self._land_direct_cloud(
                    item, share_url, drive, save_path, target_name,
                )
            if cross:
                return self._land_cross(
                    item, share_url, source, drive, save_path, target_name,
                )
            return self._land_same_drive(
                item, share_url, source, drive, save_path, target_name,
            )
        except Exception as error:  # noqa: BLE001 - 单条失败不中断整批
            logger.warning(f"落盘失败：{target_name}，{error}")
            return LandingResult(
                success=False, file_id=str(item.file_id or ""),
                message=str(error), episode=item.episode,
            )

    def land_items(self, items: List[LandingItem]) -> List[LandingResult]:
        """批量落盘；成功后按目录批量通知 115STRM 一次（失败不影响结果）。"""
        results: List[LandingResult] = []
        landed_dirs: Set[str] = set()
        for item in items or []:
            if self._stop_requested():
                break
            result = self.land_item(item)
            # 最小 history 用字段：单条落盘结果本身不带这些上下文，
            # 在唯一的批量入口这里统一补齐。
            result.share_url = str(item.share_url or "").strip()
            result.target_name = item.effective_target_name
            result.source_file_name = str(item.file_name or "").strip()
            result.size = int(item.size or 0)
            result.cloud_dir = (
                str(item.save_path or "").strip().rstrip("/")
                or self.transfer_dir
            )
            results.append(result)
            if result.success and result.target_path:
                landed_dirs.add(str(PurePosixPath(result.target_path).parent))
        if landed_dirs:
            self.notify_strm_transfer(sorted(landed_dirs))
        return results

    def _is_direct_cloud_resource(self, share_url: str) -> bool:
        """目标盘内直连资源（cloud:// + 同盘）：文件已在目标盘，无需转存。"""
        components = self._landing_components()
        rt = getattr(components, "resource_transfer", None) if components else None
        if rt is None:
            return False
        try:
            return bool(
                rt._is_cloud_resource_url(share_url)
                and rt._is_direct_cloud_resource_url(share_url)
            )
        except Exception:  # noqa: BLE001 - 判不出来按非直连走分享转存
            return False

    def _land_direct_cloud(
            self, item: LandingItem, share_url: str, drive: Any,
            save_path: str, target_name: str,
    ) -> LandingResult:
        """目标盘内已有文件：服务端移动到转存目录，交 115STRM 整理。

        旧链 direct_cloud_resource 分支是“已在目标盘，不转存、直接整理”；
        新链无 MP 整理可接，改走“移到转存目录、115STRM 再整理”，终态一致。
        """
        target_path = f"{save_path}/{target_name}"
        if self._target_file_exists(drive, save_path, target_name):
            return LandingResult(
                success=True, file_id=str(item.file_id),
                target_path=target_path, method="already_exists",
                message="目标目录已存在该文件", episode=item.episode,
            )
        try:
            mutation = drive.require(CloudDriveCapability.FILE_MUTATION)
        except Exception as error:  # noqa: BLE001
            return LandingResult(
                success=False, file_id=str(item.file_id),
                message=f"当前网盘不支持文件移动：{error}", episode=item.episode,
            )
        components = self._landing_components()
        rt = getattr(components, "resource_transfer", None) if components else None
        if rt is None:
            return LandingResult(
                success=False, file_id=str(item.file_id),
                message="资源解析组件未就绪", episode=item.episode,
            )
        cloud_file = rt._cloud_file_from_dict(item.file or {
            "id": item.file_id, "name": item.file_name,
            "size": item.size, "sha1": item.sha1,
        })
        if not cloud_file.id:
            return LandingResult(
                success=False, file_id=str(item.file_id),
                message="无法定位网盘源文件", episode=item.episode,
            )
        try:
            moved = mutation.move_file(cloud_file, save_path, target_name)
        except Exception as error:  # noqa: BLE001
            logger.debug(f"移动网盘文件到转存目录异常：{error}", exc_info=True)
            moved = None
        if moved is None:
            # 移动未返回结果但目标目录已能找到文件：按已存在自愈。
            if self._target_file_exists(drive, save_path, target_name):
                return LandingResult(
                    success=True, file_id=str(item.file_id),
                    target_path=target_path, method="already_exists",
                    message="目标目录已存在该文件", episode=item.episode,
                )
            return LandingResult(
                success=False, file_id=str(item.file_id),
                message="移动网盘文件到转存目录失败", episode=item.episode,
            )
        return LandingResult(
            success=True, file_id=str(item.file_id),
            target_path=target_path, method="direct_cloud_move",
            episode=item.episode,
        )

    # -- 同盘直存 ------------------------------------------------------
    def _land_same_drive(
            self, item: LandingItem, share_url: str, source: Any, drive: Any,
            save_path: str, target_name: str,
    ) -> LandingResult:
        service = None
        if source is not None:
            try:
                service = source.require(CloudDriveCapability.SHARE_TRANSFER)
            except Exception as error:  # noqa: BLE001 - 能力缺失按不可用
                logger.debug(f"取分享转存服务失败：{error}", exc_info=True)
        if service is None:
            components = self._landing_components()
            service = getattr(components, "_share_transfer", None) if components else None
        if service is None:
            return LandingResult(
                success=False, file_id=str(item.file_id),
                message="当前网盘不支持分享转存", episode=item.episode,
            )
        success = bool(service.transfer_file(
            share_url=share_url, file_id=str(item.file_id),
            save_path=save_path, target_name=target_name,
            source_sha1=str(item.sha1 or "") or None,
        ))
        target_path = f"{save_path}/{target_name}"
        if not success:
            # 转存返回失败但目标目录已能找到文件：按已存在自愈（旧
            # transfer_ops._transfer_file_impl 尾巴的同款复核）。
            if self._target_file_exists(drive, save_path, target_name):
                logger.debug(f"单文件转存返回失败但目标已存在，自愈复用：{target_path}")
                return LandingResult(
                    success=True, file_id=str(item.file_id),
                    target_path=target_path, method="already_exists",
                    message="目标目录已存在该文件", episode=item.episode,
                )
            return LandingResult(
                success=False, file_id=str(item.file_id),
                message="分享转存失败", episode=item.episode,
            )
        return LandingResult(
            success=True, file_id=str(item.file_id),
            target_path=target_path, method="share_transfer",
            episode=item.episode,
        )

    # -- 跨盘下载 ------------------------------------------------------
    def _land_cross(
            self, item: LandingItem, share_url: str, source: Any, drive: Any,
            save_path: str, target_name: str,
    ) -> LandingResult:
        components = self._landing_components()
        rt = getattr(components, "resource_transfer", None) if components else None
        cross_enabled = self._config_flag("cross_transfer_enabled", False)
        if not (cross_enabled or item.is_manual):
            return LandingResult(
                success=False, file_id=str(item.file_id),
                message="跨盘转存未启用", episode=item.episode,
            )
        manager = self._cross_manager
        if manager is None:
            return LandingResult(
                success=False, file_id=str(item.file_id),
                message="跨盘任务管理器未就绪", episode=item.episode,
            )
        if not self._cross_capable(source, drive):
            return LandingResult(
                success=False, file_id=str(item.file_id),
                message=f"无法跨盘转存：{getattr(source, 'name', '')} -> "
                        f"{getattr(drive, 'name', '')} 能力不足",
                episode=item.episode,
            )
        media_type = ""
        if rt is not None:
            try:
                media_type = rt._normalize_cross_transfer_media_type(
                    (item.file or {}).get("media_type") or item.media_type
                )
            except Exception:  # noqa: BLE001
                media_type = ""
        allowed_types = set()
        if components is not None:
            allowed_types = {
                str(value).strip().lower()
                for value in (getattr(components, "_cross_transfer_media_types", None) or set())
            }
        if media_type and allowed_types and media_type not in allowed_types:
            return LandingResult(
                success=False, file_id=str(item.file_id),
                message=f"媒体类型 {media_type} 未启用跨盘转存",
                episode=item.episode,
            )
        # cloud:// 资源：源文件就是目标盘外的云文件，直接用它建任务；
        # 分享链接：先在源盘暂存区转存一份（旧跨盘分支同款），
        # 再对暂存文件建跨盘任务，末尾清理暂存文件。
        staged_path = ""
        staged_item = None
        try:
            if rt is not None and rt._is_cloud_resource_url(share_url):
                cloud_file = rt._cloud_file_from_dict(item.file or {
                    "id": item.file_id, "name": item.file_name,
                    "size": item.size, "sha1": item.sha1,
                })
                if not cloud_file.id:
                    return LandingResult(
                        success=False, file_id=str(item.file_id),
                        message="无法跨盘整理文件：源文件 ID 为空",
                        episode=item.episode,
                    )
                staged_item = cloud_file
            else:
                staged_path = self._cross_staging_path(source)
                staged_item = self._stage_source_share(
                    item, share_url, source, staged_path,
                )
                if staged_item is None:
                    return LandingResult(
                        success=False, file_id=str(item.file_id),
                        message=f"{getattr(source, 'name', '')}分享转存失败："
                                "未返回暂存文件",
                        episode=item.episode,
                    )
            if item.sha1 and not getattr(staged_item, "sha1", ""):
                staged_item = CloudFile(
                    staged_item.id, staged_item.name, False, staged_item.size,
                    str(item.sha1), getattr(staged_item, "md5", ""),
                    playback_values=getattr(staged_item, "playback_values", None),
                    native=getattr(staged_item, "native", None),
                )
            effective_media = dict(item.media or {})
            if not effective_media.get("media_type") and item.media_type:
                effective_media["media_type"] = item.media_type
            parent_task_id = ""
            current = getattr(self._owner, "_current_task_context", None)
            if callable(current):
                try:
                    parent_task_id = str((current() or ("", None))[0] or "")
                except Exception:  # noqa: BLE001
                    parent_task_id = ""
            task = manager.create_from_cloud_file(
                source.key, staged_item, drive.key, save_path, target_name,
                fallback=True, parent_task_id=parent_task_id,
                media=effective_media or None,
                download_only=True,
            )
            success = manager.wait(task["id"], cancel_check=self._stop_requested)
            completed = next(
                (value for value in manager.list()
                 if value.get("id") == task["id"]),
                {},
            )
            if not success:
                reason = str(
                    completed.get("error") or completed.get("message") or ""
                ).strip()
                if str(completed.get("abort_reason") or "") == "rapid_miss":
                    reason = reason or "未命中秒传"
                if not reason:
                    reason = f"跨盘转存失败（阶段：{completed.get('phase') or 'unknown'}）"
                logger.warning(
                    f"跨盘转存失败：{getattr(source, 'name', '')} -> "
                    f"{getattr(drive, 'name', '')}，{reason}"
                )
                return LandingResult(
                    success=False, file_id=str(item.file_id),
                    message=reason, episode=item.episode,
                )
            result_name = str(
                completed.get("result_file_name") or target_name
            ).strip() or target_name
            method = str(completed.get("method") or "")
            local_path = str(completed.get("result_local_path") or "").strip()
            target_path = f"{save_path}/{result_name}"
            if method == "download_only" and local_path:
                # 未命中秒传：文件在本地 /downloads。当前线上行为
                # （upload_to_transfer_only 开、organize_after_upload 关）：
                # 上传到转存目录即完成，交 115STRM 整理，传完删本地中继。
                if self._config_flag("upload_to_transfer_only", False):
                    ok, info = self._upload_to_transfer_dir(local_path, result_name)
                    if not ok:
                        return LandingResult(
                            success=False, file_id=str(item.file_id),
                            message=str(info.get("message") or "上传转存目录失败"),
                            episode=item.episode,
                        )
                    try:
                        Path(local_path).unlink(missing_ok=True)
                    except Exception as error:  # noqa: BLE001 - 删不掉不影响结论
                        logger.debug(f"清理本地中继文件失败：{error}", exc_info=True)
                    logger.info(
                        f"已上传到转存目录，交由 115STRM 整理："
                        f"{info.get('target') or target_path}"
                    )
                    return LandingResult(
                        success=True, file_id=str(item.file_id),
                        target_path=str(info.get("target") or target_path),
                        method="cross_download_upload", episode=item.episode,
                    )
                # 两开关都关时的回落：文件留在本地，归 MP 整理所有（旧
                # download_only 语义）；本模块不触发 MP 整理。
                logger.info(f"MP 整理已关闭，跨盘文件留在本地待手动整理：{result_name}")
                return LandingResult(
                    success=True, file_id=str(item.file_id),
                    target_path=local_path, method="cross_download_only",
                    message="文件已下载到本地，待 MP 整理",
                    episode=item.episode,
                )
            # 秒传命中 / 已存在：文件已在 115 /转存，无本地中继。
            return LandingResult(
                success=True, file_id=str(item.file_id),
                target_path=target_path, method="cross_rapid",
                episode=item.episode,
            )
        finally:
            if staged_path and staged_item is not None:
                self._cleanup_cross_staging(source, staged_path, staged_item)

    def _cross_capable(self, source: Any, drive: Any) -> bool:
        """跨盘必需能力（旧 _transfer_file_impl 的 required 口径，去重后）。"""
        try:
            if not source.supports(CloudDriveCapability.FILE_QUERY):
                return False
            if not source.supports(CloudDriveCapability.FILE_DOWNLOAD):
                return False
            if not drive.supports(CloudDriveCapability.LOCAL_UPLOAD):
                return False
            if not drive.supports(CloudDriveCapability.FILE_QUERY):
                return False
        except Exception:  # noqa: BLE001 - 能力查询异常按不可用
            return False
        return True

    def _cross_staging_path(self, source: Any) -> str:
        components = self._landing_components()
        paths = getattr(components, "_cloud_transfer_paths", None) if components else None
        if isinstance(paths, dict):
            value = str(paths.get(str(getattr(source, "key", "") or "").strip().lower(), "") or "").strip()
            if value:
                return str(PurePosixPath(value))
        return self.transfer_dir

    def _stage_source_share(
            self, item: LandingItem, share_url: str, source: Any,
            staged_path: str,
    ) -> Optional[CloudFile]:
        """把分享里的源文件先转存到源盘暂存区，轮询等它可见。"""
        try:
            source_share = source.require(CloudDriveCapability.SHARE_TRANSFER)
        except Exception as error:  # noqa: BLE001
            logger.warning(f"取源盘分享转存服务失败：{error}")
            return None
        staged = source_share.transfer_file(
            share_url=share_url, file_id=str(item.file_id),
            save_path=staged_path,
            target_name=item.file_name or item.effective_target_name,
        )
        if not staged:
            return None
        try:
            source_files = source.require(CloudDriveCapability.FILE_QUERY)
        except Exception as error:  # noqa: BLE001
            logger.warning(f"取源盘文件查询服务失败：{error}")
            return None
        staged_name = item.file_name or item.effective_target_name
        found = None
        for attempt in range(10):
            found = source_files.find_file(staged_path, staged_name)
            if found or self._stop_requested():
                break
            time.sleep(min(0.5 + attempt * 0.25, 2.0))
        if not found:
            logger.warning(
                f"跨盘临时文件尚未可见：{getattr(source, 'name', '')} "
                f"{staged_path}/{staged_name}"
            )
        return found

    def _cleanup_cross_staging(
            self, source: Any, staged_path: str, item: CloudFile,
    ) -> None:
        """清理源盘跨盘暂存文件（复用 landing_support 的引用计数清理）。"""
        components = self._landing_components()
        cleaner = getattr(components, "transfer_ops", None) if components else None
        func = getattr(cleaner, "_cleanup_cross_transfer_staging", None)
        if not callable(func):
            return
        try:
            func(source, staged_path, item)
        except Exception as error:  # noqa: BLE001 - 清理失败不影响落盘结论
            logger.debug(f"清理源盘跨盘临时文件失败：{error}", exc_info=True)

    def _upload_to_transfer_dir(
            self, local_path: str, target_name: str,
    ) -> tuple[bool, Dict[str, Any]]:
        """下载后上传到 115 转存目录并止步（transfer_ops:1153 最小复刻）。"""
        transfer_dir = self.transfer_dir
        if not transfer_dir:
            return False, {"reason": "no_transfer_dir", "message": "转存目录未配置"}
        local = PurePosixPath(str(local_path or "").strip())
        if not local.name:
            return False, {"reason": "no_source", "message": "本地文件路径为空"}
        target_name = str(target_name or "").strip() or local.name
        drive = self._target_drive
        if drive is None:
            return False, {"reason": "unavailable", "message": "网盘未就绪"}
        try:
            upload = drive.require(CloudDriveCapability.LOCAL_UPLOAD)
        except Exception as error:  # noqa: BLE001
            return False, {
                "reason": "unavailable",
                "message": f"目标网盘不支持本地上传：{error}",
            }
        try:
            uploaded = bool(upload.upload_file(local_path, transfer_dir, target_name))
        except Exception as error:  # noqa: BLE001
            logger.debug(f"上传转存目录异常：{error}", exc_info=True)
            uploaded = False
        if not uploaded:
            detail = str(getattr(upload, "last_error", "") or "").strip()
            return False, {
                "reason": "upload_failed",
                "message": f"上传转存目录失败：{detail or '目标盘未返回原因'}",
            }
        logger.info(f"已上传到转存目录：{transfer_dir}/{target_name}")
        return True, {
            "reason": "uploaded_to_transfer",
            "target": f"{transfer_dir}/{target_name}",
        }

    # ------------------------------------------------------------------
    # 辅助：来源驱动 / 目标复核 / 115STRM 通知
    # ------------------------------------------------------------------
    def _source_provider(self, share_url: str) -> Any:
        components = self._landing_components()
        rt = getattr(components, "resource_transfer", None) if components else None
        if rt is not None:
            try:
                return rt._resource_provider_for_url(share_url)
            except Exception as error:  # noqa: BLE001
                logger.debug(f"解析资源来源驱动失败：{error}", exc_info=True)
        return self._target_drive

    def _target_file_exists(self, drive: Any, save_path: str, name: str) -> bool:
        try:
            query = drive.require(CloudDriveCapability.FILE_QUERY)
            return bool(query.find_file(save_path, name))
        except Exception:  # noqa: BLE001 - 查不到按不存在
            return False

    def notify_strm_transfer(self, paths: List[str]) -> None:
        """尽力通知 115STRM 即时整理：按目录批量调一次，失败只记日志。"""
        dirs = sorted({str(path or "").strip().rstrip("/") or "/" for path in paths or [] if str(path or "").strip()})
        if not dirs:
            return
        base_url = str(
            getattr(self._owner, "_mp_base_url", "") or DEFAULT_MP_BASE_URL
        ).strip().rstrip("/")
        for directory in dirs:
            try:
                request = urllib.request.Request(
                    f"{base_url}{STRM_MANUAL_TRANSFER_PATH}",
                    data=json.dumps({"path": directory}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(request, timeout=10) as response:
                    response.read()
                logger.info(f"已通知 115STRM 即时整理：{directory}")
            except Exception as error:  # noqa: BLE001 - 通知失败不影响落盘结果
                logger.warning(f"通知 115STRM 整理失败（{directory}）：{error}")

    # ------------------------------------------------------------------
    # 订阅入口：搜索 → 匹配 → 落盘（替换 SyncHandler.process_*_subscribe）
    # ------------------------------------------------------------------
    def land_subscribe(
            self,
            subscribe: Any,
            *,
            manual_resources: Optional[List[Dict[str, Any]]] = None,
            target_episodes: Optional[Any] = None,
            transient_target: bool = False,
    ) -> Dict[str, Any]:
        """处理一个订阅：只补缺集/缺失电影，落盘走本模块。

        返回 {"transferred": int, "skip_reason": str, "results": [...]}。
        刻意不做的事（第 2 批再定去留）：集数判重、洗版比较、磁力/离线排队、
        STRM 生成、订阅 note 对账、媒体服务器扫描。
        """
        components = self._landing_components()
        if components is None:
            return {"transferred": 0, "skip_reason": "同步服务未就绪", "results": []}
        subscribe_flow = getattr(components, "subscribe_flow", None)
        resource_transfer = getattr(components, "resource_transfer", None)
        if subscribe_flow is None or resource_transfer is None:
            return {"transferred": 0, "skip_reason": "订阅流程组件未就绪", "results": []}
        try:
            if subscribe_flow.check_subscribe_stopped():
                return {"transferred": 0, "skip_reason": "已手动停止", "results": []}
        except Exception as error:  # noqa: BLE001
            logger.debug(f"停止检查失败（继续）：{error}", exc_info=True)
        media_type = (
            MediaType.TV
            if str(getattr(subscribe, "type", "") or "") == MediaType.TV.value
            else MediaType.MOVIE
        )
        try:
            prepared = subscribe_flow.prepare_subscribe_entry(
                subscribe, media_type, manual_resources,
                mediainfo_kwargs={"cache": False} if media_type == MediaType.TV else None,
            )
        except Exception as error:  # noqa: BLE001
            logger.warning(f"订阅开场准备失败：{getattr(subscribe, 'name', '')}，{error}")
            return {"transferred": 0, "skip_reason": f"无法识别媒体信息：{error}", "results": []}
        if prepared is None:
            return {"transferred": 0, "skip_reason": "无法识别媒体信息", "results": []}
        _track_points, _sub_key, mediainfo = prepared
        try:
            if media_type == MediaType.TV:
                return self._land_tv_subscribe(
                    subscribe, mediainfo, subscribe_flow, resource_transfer,
                    manual_resources=manual_resources,
                    target_episodes=target_episodes,
                    transient_target=transient_target,
                )
            return self._land_movie_subscribe(
                subscribe, mediainfo, subscribe_flow, resource_transfer,
                manual_resources=manual_resources,
                transient_target=transient_target,
            )
        except Exception as error:  # noqa: BLE001 - 单订阅失败不中断整组
            logger.error(f"订阅 {getattr(subscribe, 'name', '')} 落盘异常：{error}", exc_info=True)
            return {"transferred": 0, "skip_reason": str(error), "results": []}

    def _land_tv_subscribe(
            self, subscribe: Any, mediainfo: Any, subscribe_flow: Any,
            resource_transfer: Any, *, manual_resources=None,
            target_episodes=None, transient_target: bool = False,
    ) -> Dict[str, Any]:
        components = self._landing_components()
        naming = getattr(components, "naming", None)
        file_matching = getattr(components, "file_matching", None)
        if naming is None or file_matching is None:
            return {"transferred": 0, "skip_reason": "匹配组件未就绪", "results": []}
        try:
            season = int(getattr(subscribe, "season", 1) or 1)
        except (TypeError, ValueError):
            season = 1
        if season <= 0:
            season = 1
        start_ep = int(getattr(subscribe, "start_episode", 1) or 1)
        total_ep = int(getattr(subscribe, "total_episode", 0) or 0)
        expected = set(range(start_ep, total_ep + 1)) if total_ep >= start_ep else set()
        # 缺集 = 目标季应有集 − 网盘季目录实际已有的集（旧流程的权威口径）。
        try:
            cloud_valid, cloud_episodes, _label = naming._scan_cloud_resource_episodes(
                subscribe=subscribe, mediainfo=mediainfo, season=season,
                start_episode=start_ep, total_episode=total_ep,
            )
        except Exception as error:  # noqa: BLE001
            logger.warning(f"读取网盘数据失败：{error}")
            return {"transferred": 0, "skip_reason": "无法读取网盘数据", "results": []}
        if not cloud_valid:
            return {"transferred": 0, "skip_reason": "无法读取网盘数据", "results": []}
        missing = sorted(set(expected) - set(cloud_episodes or set()))
        scoped = self._positive_ints(target_episodes)
        if scoped:
            missing = [ep for ep in missing if ep in scoped]
        if not missing:
            if expected and not transient_target:
                self._finish_subscribe(subscribe, mediainfo, sorted(set(expected)))
            return {"transferred": 0, "skip_reason": "库中已完整存在，无需转存", "results": []}
        source_order, source_results = subscribe_flow.collect_subscribe_resources(
            subscribe, mediainfo, MediaType.TV,
            manual_resources=manual_resources, season=season,
            target_episodes=list(missing),
            phase_label="搜索缺失剧集", phase_progress=55,
        )
        if not source_order:
            return {"transferred": 0, "skip_reason": "未启用可用的搜索源", "results": []}
        batches = resource_transfer._build_transfer_resource_batches(
            source_order, source_results,
        )
        return self._land_tv_batches(
            subscribe, mediainfo, naming, file_matching, resource_transfer,
            batches, missing, season, transient_target,
        )

    def _land_tv_batches(
            self, subscribe: Any, mediainfo: Any, naming: Any,
            file_matching: Any, resource_transfer: Any,
            batches: List[Any], missing: List[int], season: int,
            transient_target: bool,
    ) -> Dict[str, Any]:
        components = self._landing_components()
        missing_set = set(missing)
        landed_episodes: Set[int] = set()
        results: List[Dict[str, Any]] = []
        skip_reason = "未找到可用资源"
        for _source, candidate_resources, is_cross_batch in batches or []:
            if self._stop_requested() or not missing_set:
                break
            for resource_index, resource in enumerate(candidate_resources or []):
                if self._stop_requested() or not missing_set:
                    break
                share_url = resource_transfer._resolve_candidate_resource_url(
                    candidate_resources, resource_index, resource,
                    search_label=str(getattr(mediainfo, "title", "") or ""),
                )
                if not share_url:
                    continue
                share_url = str(share_url).strip()
                if self._is_offline_resource(share_url):
                    skip_reason = "离线/磁力资源不在第 1 批极简落盘范围内"
                    continue
                if not resource_transfer._is_supported_resource(resource, share_url):
                    continue
                resource_title = str(resource.get("title") or "")
                try:
                    share_files = resource_transfer._validated_resource_files(
                        share_url, resource_title=resource_title,
                        target_season=season,
                    )
                except Exception as error:  # noqa: BLE001
                    logger.debug(f"读取分享文件列表失败：{share_url}，{error}", exc_info=True)
                    continue
                if not share_files:
                    continue
                _video_count, share_episodes = naming._summarize_share_episodes(
                    share_files, season,
                    mediainfo if is_cross_batch else None,
                )
                episodes_to_match = sorted(missing_set & set(share_episodes or set()))
                if not episodes_to_match:
                    continue
                matched_files = file_matching._match_episode_files(
                    share_files, mediainfo, subscribe, season,
                    episodes_to_match, require_media_match=is_cross_batch,
                )
                items: List[LandingItem] = []
                for episode in episodes_to_match:
                    matched_file, _score = matched_files.get(episode, (None, 0))
                    if not matched_file:
                        continue
                    file_name = str(matched_file.get("name") or "")
                    try:
                        _target_dir, target_name = naming._platform_target(
                            getattr(components, "_CLOUD_MEDIA_ROOT", "/"),
                            subscribe, mediainfo, file_name, season, episode,
                        )
                    except Exception as error:  # noqa: BLE001
                        logger.debug(f"计算目标文件名失败（用源文件名）：{error}", exc_info=True)
                        target_name = file_name
                    items.append(LandingItem(
                        share_url=share_url,
                        file_id=str(matched_file.get("id") or ""),
                        file_name=file_name,
                        size=int(matched_file.get("size") or 0),
                        sha1=str(matched_file.get("sha1") or ""),
                        target_name=target_name or file_name,
                        season=season, episode=episode,
                        media_type="tv",
                        media={
                            "tmdb_id": getattr(mediainfo, "tmdb_id", None),
                            "media_type": "tv",
                            "season": season,
                            "year": getattr(mediainfo, "year", None),
                            "media_title": getattr(mediainfo, "title", ""),
                        },
                        file=dict(matched_file),
                        is_manual=bool(manual_resource_flag(resource)),
                    ))
                if not items:
                    continue
                landed = self.land_items(items)
                for result in landed:
                    results.append(result.to_dict())
                    if result.success and result.episode:
                        landed_episodes.add(int(result.episode))
                        missing_set.discard(int(result.episode))
        transferred = len(landed_episodes)
        if transferred and not missing_set and not transient_target:
            # 已落盘的集 + 本轮开始前网盘里已有的集 = 本季现已齐的集。
            start_ep = int(getattr(subscribe, "start_episode", 1) or 1)
            total_ep = int(getattr(subscribe, "total_episode", 0) or 0)
            expected_now = (
                set(range(start_ep, total_ep + 1))
                if total_ep >= start_ep else set()
            )
            self._finish_subscribe(
                subscribe, mediainfo,
                sorted((expected_now - set(missing)) | set(landed_episodes)),
            )
        if transferred:
            skip_reason = ""
        return {
            "transferred": transferred,
            "skip_reason": skip_reason if not transferred else "",
            "results": results,
        }

    def _land_movie_subscribe(
            self, subscribe: Any, mediainfo: Any, subscribe_flow: Any,
            resource_transfer: Any, *, manual_resources=None,
            transient_target: bool = False,
    ) -> Dict[str, Any]:
        components = self._landing_components()
        naming = getattr(components, "naming", None)
        file_matching = getattr(components, "file_matching", None)
        if naming is None or file_matching is None:
            return {"transferred": 0, "skip_reason": "匹配组件未就绪", "results": []}
        try:
            existing = naming._find_cloud_movie_file(subscribe, mediainfo)
        except Exception as error:  # noqa: BLE001
            logger.debug(f"检查电影是否已在库失败：{error}", exc_info=True)
            existing = None
        if existing:
            if not transient_target:
                self._finish_subscribe(subscribe, mediainfo, [1])
            return {"transferred": 0, "skip_reason": "库中已存在该电影，无需转存", "results": []}
        source_order, source_results = subscribe_flow.collect_subscribe_resources(
            subscribe, mediainfo, MediaType.MOVIE,
            manual_resources=manual_resources,
            phase_label="搜索候选资源", phase_progress=45,
        )
        if not source_order:
            return {"transferred": 0, "skip_reason": "未启用可用的搜索源", "results": []}
        batches = resource_transfer._build_transfer_resource_batches(
            source_order, source_results,
        )
        candidate_resources = [
            resource for _src, resources, _cross in batches or []
            for resource in resources or []
        ]
        if not candidate_resources:
            return {"transferred": 0, "skip_reason": "未找到可用资源", "results": []}
        results: List[Dict[str, Any]] = []
        for resource_index, resource in enumerate(candidate_resources):
            if self._stop_requested():
                break
            share_url = resource_transfer._resolve_candidate_resource_url(
                candidate_resources, resource_index, resource,
                search_label=str(getattr(mediainfo, "title", "") or ""),
            )
            if not share_url:
                continue
            share_url = str(share_url).strip()
            if self._is_offline_resource(share_url):
                continue
            if not resource_transfer._is_supported_resource(resource, share_url):
                continue
            resource_title = str(resource.get("title") or "")
            try:
                share_files = resource_transfer._validated_resource_files(
                    share_url, resource_title=resource_title,
                )
            except Exception as error:  # noqa: BLE001
                logger.debug(f"读取分享文件列表失败：{share_url}，{error}", exc_info=True)
                continue
            if not share_files:
                continue
            matched_file, _score = file_matching._match_movie_file(
                share_files, mediainfo, subscribe,
                resource_title=resource_title,
            )
            if not matched_file:
                continue
            file_name = str(matched_file.get("name") or "")
            try:
                _target_dir, target_name = naming._platform_target(
                    getattr(components, "_CLOUD_MEDIA_ROOT", "/"),
                    subscribe, mediainfo, file_name,
                )
            except Exception as error:  # noqa: BLE001
                logger.debug(f"计算目标文件名失败（用源文件名）：{error}", exc_info=True)
                target_name = file_name
            landed = self.land_items([LandingItem(
                share_url=share_url,
                file_id=str(matched_file.get("id") or ""),
                file_name=file_name,
                size=int(matched_file.get("size") or 0),
                sha1=str(matched_file.get("sha1") or ""),
                target_name=target_name or file_name,
                media_type="movie",
                media={
                    "tmdb_id": getattr(mediainfo, "tmdb_id", None),
                    "media_type": "movie",
                    "year": getattr(mediainfo, "year", None),
                    "media_title": getattr(mediainfo, "title", ""),
                },
                file=dict(matched_file),
                is_manual=bool(manual_resource_flag(resource)),
            )])
            for result in landed:
                results.append(result.to_dict())
                if result.success:
                    if not transient_target:
                        self._finish_subscribe(subscribe, mediainfo, [1])
                    return {"transferred": 1, "skip_reason": "", "results": results}
        return {"transferred": 0, "skip_reason": "未找到可用资源", "results": results}

    # -- TG / 手动候选入口 ----------------------------------------------
    def land_candidate(
            self, *, links: List[str], title: str = "",
            subscribe_id: int = 0, target_episodes: Optional[Any] = None,
            resource_titles: Optional[Dict[str, str]] = None,
    ) -> Dict[str, Any]:
        """TG 频道候选直落盘：按订阅 ID 取订阅对象，走手动资源流程。"""
        try:
            subscribe_id = int(subscribe_id or 0)
        except (TypeError, ValueError):
            subscribe_id = 0
        if subscribe_id <= 0:
            return {"success": False, "message": "请选择订阅", "transferred": 0}
        clean_links = []
        for link in links or []:
            text = str(link or "").strip()
            if text and text not in clean_links:
                clean_links.append(text)
        if not clean_links:
            return {"success": False, "message": "没有可转存的网盘链接", "transferred": 0}
        try:
            from app.db import SessionFactory
            from app.db.subscribe_oper import SubscribeOper

            with SessionFactory() as db:
                subscribe = SubscribeOper(db=db).get(subscribe_id)
        except Exception as error:  # noqa: BLE001
            logger.warning(f"读取订阅失败：{subscribe_id}，{error}")
            return {"success": False, "message": f"读取订阅失败：{error}", "transferred": 0}
        if not subscribe:
            return {"success": False, "message": "指定订阅不存在", "transferred": 0}
        if str(getattr(subscribe, "type", "") or "") not in {
                MediaType.TV.value, MediaType.MOVIE.value}:
            return {"success": False, "message": "仅支持电影或电视剧订阅", "transferred": 0}
        manual_resources: List[Dict[str, Any]] = []
        for link in clean_links:
            link_title = ""
            if isinstance(resource_titles, dict):
                link_title = str(resource_titles.get(link) or "").strip()
            manual_resources.append({
                "url": link,
                "title": link_title or str(title or "").strip(),
                "resource_type": self._resource_type_of(link),
                "source": "manual",
                "is_cross": False,
            })
        outcome = self.land_subscribe(
            subscribe, manual_resources=manual_resources,
            target_episodes=target_episodes,
        )
        transferred = int(outcome.get("transferred") or 0)
        if transferred > 0:
            return {
                "success": True,
                "message": f"已转存 {transferred} 个文件",
                "transferred": transferred,
                "data": outcome,
            }
        return {
            "success": False,
            "message": str(outcome.get("skip_reason") or "未转存到新文件"),
            "transferred": 0,
            "data": outcome,
        }

    @staticmethod
    def _resource_type_of(link: str) -> str:
        try:
            from ...search.types import resource_type_from_url

            return str(resource_type_from_url(link) or "")
        except Exception:  # noqa: BLE001
            return ""

    @staticmethod
    def _positive_ints(values: Any) -> Set[int]:
        result: Set[int] = set()
        for value in values or []:
            try:
                number = int(value)
            except (TypeError, ValueError):
                continue
            if number > 0:
                result.add(number)
        return result

    def _is_offline_resource(self, share_url: str) -> bool:
        components = self._landing_components()
        if components is None:
            return False
        for name in ("_is_offline_url", "_is_magnet_url"):
            checker = getattr(components, name, None)
            if callable(checker):
                try:
                    if bool(checker(share_url)):
                        return True
                except Exception:  # noqa: BLE001
                    continue
        return False

    def _finish_subscribe(
            self, subscribe: Any, mediainfo: Any, success_episodes: List[int],
    ) -> None:
        """尽力结算订阅（MP 核心判定完成）；失败只记日志，不影响落盘结果。"""
        subscribe_handler = getattr(self._owner, "_subscribe_handler", None)
        finisher = getattr(subscribe_handler, "check_and_finish_subscribe", None)
        if not callable(finisher):
            return
        try:
            finisher(
                subscribe=subscribe, mediainfo=mediainfo,
                success_episodes=sorted({int(ep) for ep in success_episodes or []}),
            )
        except Exception as error:  # noqa: BLE001 - 结算失败不影响已落盘结果
            logger.debug(f"订阅结算失败（不影响落盘）：{error}", exc_info=True)


def manual_resource_flag(resource: Dict[str, Any]) -> bool:
    """手动资源标记：与旧 transfer_ops 的 is_manual_cross 口径一致。"""
    if not isinstance(resource, dict):
        return False
    return bool(
        (resource.get("source") or "") == "manual"
        or resource.get("is_cross")
        or resource.get("_manual")
    )
