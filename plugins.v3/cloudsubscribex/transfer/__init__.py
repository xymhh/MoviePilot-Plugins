"""跨盘转移包：订阅命中后的转存 / 下载编排（重构阶段 B）。

- ``service``：``TransferService``——115 内移动 / 来源下载 + 上传
  到 115 转存目录的编排（任务队列 / 进度 / 取消 / 去重 / 每日额度）。
- ``hooks``：转存后整理触发——``OrganizeTrigger`` 协议 +
  ``DebouncedOrganizeTrigger``（防抖 60 秒，默认空操作，阶段 C 绑定
  真正整理服务）。

本包不走 ``CloudDriveRegistry``：驱动与下载器全部由插件壳构造注入。
"""

from .hooks import DebouncedOrganizeTrigger, NoOpOrganizeTrigger, OrganizeTrigger
from .service import TransferService

__all__ = [
    "TransferService",
    "OrganizeTrigger",
    "DebouncedOrganizeTrigger",
    "NoOpOrganizeTrigger",
]
