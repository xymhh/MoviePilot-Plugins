"""115 网盘能力适配。"""

from dataclasses import dataclass
from typing import Any, Dict, FrozenSet, Optional

from .files import (
    P115BatchFileMutation,
    P115DirectoryReader,
    P115FileService,
    P115FileMutation,
    P115FileQuery,
)
from .offline import OfflineDownloadService
from .share import ShareService
from ...upload import UploadService
from ...domain.cloud import (
    CloudDriveCapability,
    CloudDrivePolicy,
    CloudDriveProvider,
    CloudFile,
)


@dataclass(frozen=True)
class P115PlaybackReference:
    """将 115 文件的 pickcode 映射为通用 STRM 模板变量。"""

    template_variables: FrozenSet[str] = frozenset({"pickcode"})

    @staticmethod
    def reference_values(file_item: CloudFile) -> Dict[str, str]:
        return dict(file_item.playback_values)


@dataclass(frozen=True)
class P115CacheMaintenance:
    manager: Any

    def get_cache_stats(self) -> Dict[str, Any]:
        return self.manager.get_cache_stats()

    def clear_cache(self) -> Dict[str, int]:
        return self.manager.clear_cache()


def create_p115_provider(manager: Any, config: Optional[Any] = None) -> CloudDriveProvider:
    """把 P115ClientManager 暴露为其真实具备的分能力服务。

    LOCAL_UPLOAD 挂新 ``upload.UploadService``（阶段 B）：构造时驱动
    可能还没建好，``driver_getter`` 懒读插件配置里的 ``_driver_p115``
    （``config`` 是插件实例 ``__dict__``，壳建好驱动后现读即得），
    壳 ``_init_driver_p115`` 还会显式 ``bind_driver`` 一次。
    并发上限懒读 manager 上由壳注入的 ``_cross_transfer_upload_concurrency``。
    #46：每日上传额度与背压门也一样懒读（``quota_getter`` 读
    ``_upload_quota``，``backpressure_gate_getter`` 读
    ``_transfer_service.backpressure_gate``）——直接调 LOCAL_UPLOAD
    的上传不再绕过 quota 与背压。
    RAPID_UPLOAD 注册已随阶段 B 拆除（``LocalRapidUploadAdapter`` 已删，
    秒传由驱动内部 ``upload_file`` 流程自己探针；仅剩的读取方
    ``postprocess._supported_hash_algorithms`` 在能力缺失时回落
    ``{"sha1", "md5"}``）。

    阶段 C：P115StrmExport 已从 drive/p115/strm_export.py 搬入
    strm/export_tree.py；这里函数内延迟 import（strm 包不 import
    drive 层，无循环；模块级 import 会拖慢驱动加载）。

    #46：这里还给 manager 挂新驱动 provider 的懒取器
    （``_driver_provider_getter``，读插件实例 ``__dict__`` 里现成的
    ``_driver_p115.provider``）——旧栈 share / offline / files 的写
    操作经 ``manager.get_driver_provider()`` 改走新驱动；扫码重注册
    建出新 manager 时也能拿到当前驱动（壳 ``_init_driver_p115``
    还会在每次应用配置时注入一份具体的 ``_driver_provider``）。
    """
    from ...strm.export_tree import P115StrmExport

    files = manager._get_component(P115FileService)
    share = manager._get_component(ShareService)
    offline = manager._get_component(OfflineDownloadService)
    try:
        if isinstance(config, dict):
            manager._driver_provider_getter = (
                lambda cfg=config: (
                    getattr(cfg.get("_driver_p115"), "provider", None)
                    if isinstance(cfg, dict) else None
                )
            )
    except Exception:  # noqa: BLE001 - 懒取器挂不上不影响本次注册
        pass
    upload = UploadService(
        driver_getter=(
            (lambda cfg=config: cfg.get("_driver_p115")
             if isinstance(cfg, dict) else None)
            if isinstance(config, dict) else None
        ),
        concurrency_getter=(
            lambda: getattr(manager, "_cross_transfer_upload_concurrency", 2)
        ),
        quota_getter=(
            (lambda cfg=config: cfg.get("_upload_quota")
             if isinstance(cfg, dict) else None)
            if isinstance(config, dict) else None
        ),
        backpressure_gate_getter=(
            (lambda cfg=config: getattr(
                cfg.get("_transfer_service"), "backpressure_gate", None
             ) if isinstance(cfg, dict) else None)
            if isinstance(config, dict) else None
        ),
    )
    directory_reader = P115DirectoryReader(files)
    file_query = P115FileQuery(files)
    file_mutation = P115FileMutation(files)
    batch_mutation = P115BatchFileMutation(files)
    cache_maintenance = P115CacheMaintenance(manager)

    return CloudDriveProvider(
        key="115",
        name="115网盘",
        config_prefix="p115",
        resource_types=frozenset({"115", "ed2k", "magnet"}),
        services={
            CloudDriveCapability.AUTHENTICATION: manager,
            CloudDriveCapability.ACCOUNT: manager,
            CloudDriveCapability.SHARE_TRANSFER: share,
            CloudDriveCapability.OFFLINE_DOWNLOAD: offline,
            CloudDriveCapability.DIRECTORY_READ: directory_reader,
            CloudDriveCapability.FILE_QUERY: file_query,
            CloudDriveCapability.FILE_MUTATION: file_mutation,
            CloudDriveCapability.CHECKSUM_RENAME: file_mutation,
            CloudDriveCapability.BATCH_FILE_MUTATION: batch_mutation,
            CloudDriveCapability.PLAYBACK_REFERENCE: P115PlaybackReference(),
            CloudDriveCapability.OFFLINE_TASKS: offline,
            CloudDriveCapability.LOCAL_UPLOAD: upload,
            CloudDriveCapability.FILE_DOWNLOAD: file_query,
            CloudDriveCapability.QRCODE_AUTH: manager.__class__,
            CloudDriveCapability.CACHE_MAINTENANCE: cache_maintenance,
            CloudDriveCapability.STRM_EXPORT: P115StrmExport(manager),
        },
        policy=CloudDrivePolicy(
            pagination_mode="offset",
            max_page_size=1000,
            supports_batch=True,
            max_batch_size=115,
            supports_cancel=True,
            max_concurrency=3,
            cache_ttl_seconds={
                "path": int(getattr(manager, "DEFAULT_PATH_CACHE_TTL", 3600)),
                "share_status": int(getattr(manager, "_share_cache_ttl", 1800)),
                "offline_tasks": int(getattr(manager, "OFFLINE_TASK_CACHE_TTL", 600)),
            },
        ),
    )
