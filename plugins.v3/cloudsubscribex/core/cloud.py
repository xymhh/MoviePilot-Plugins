"""兼容转接：实现已搬到 domain/cloud.py，本模块只留重导出。

P5-3：``core/cloud.py``（596 行，只 import 标准库）整文件搬到
``domain/cloud.py``，17 个 ``@runtime_checkable`` Protocol 与
``CloudDriveProvider.__post_init__`` 的契约校验（``_implements_contract`` /
``CAPABILITY_CONTRACTS``）一起搬走，搬漏一个名字 provider 构造即崩。

重导出的是同一份对象（非复制类）：``isinstance`` / 委托身份 / 测试里
用文件路径加载本模块（``load_module("cloudsubscribex.core.cloud", ...)``）
拿到的名字，与 ``domain.cloud`` 里的对象同一。新代码请直接从
``domain.cloud`` import；本 shim 只供老调用方过渡。
"""

from ..domain.cloud import (
    AccountOperations,
    AuthenticationOperations,
    BatchFileMutationOperations,
    CacheMaintenanceOperations,
    ChecksumRenameOperations,
    CloudDriveCapability,
    CloudDriveCapabilityError,
    CloudDrivePolicy,
    CloudDriveProvider,
    CloudDriveRegistry,
    CloudFile,
    DirectoryListing,
    DirectoryLookup,
    DirectoryReadOperations,
    FileDownloadOperations,
    FileMutationOperations,
    FileQueryOperations,
    LocalUploadOperations,
    OfflineDownloadOperations,
    OfflineTaskOperations,
    PlaybackReferenceOperations,
    QrCodeAuthOperations,
    RapidUploadOperations,
    RapidUploadResult,
    ShareLinkStatus,
    ShareTransferOperations,
    StrmExportOperations,
    native_dict,
    CAPABILITY_CONTRACTS,
)

__all__ = [
    "AccountOperations",
    "AuthenticationOperations",
    "BatchFileMutationOperations",
    "CacheMaintenanceOperations",
    "ChecksumRenameOperations",
    "CloudDriveCapability",
    "CloudDriveCapabilityError",
    "CloudDrivePolicy",
    "CloudDriveProvider",
    "CloudDriveRegistry",
    "CloudFile",
    "DirectoryListing",
    "DirectoryLookup",
    "DirectoryReadOperations",
    "FileDownloadOperations",
    "FileMutationOperations",
    "FileQueryOperations",
    "LocalUploadOperations",
    "OfflineDownloadOperations",
    "OfflineTaskOperations",
    "PlaybackReferenceOperations",
    "QrCodeAuthOperations",
    "RapidUploadOperations",
    "RapidUploadResult",
    "ShareLinkStatus",
    "ShareTransferOperations",
    "StrmExportOperations",
    "native_dict",
    "CAPABILITY_CONTRACTS",
]
