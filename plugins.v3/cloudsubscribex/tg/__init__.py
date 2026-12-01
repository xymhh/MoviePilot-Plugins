"""TG 频道监控包（重构阶段 E，tg-monitor 部分）。

- ``monitor``：``TgChannelMonitor``——自建轮询线程（``_loop``）+ 转存
  消费线程（``_transfer_loop``），抓取频道消息、匹配订阅、命中入队；
  转存本身不由本包实现，走壳注入的 ``auto_transfer_handler`` /
  ``auto_transfer_batch_handler``（阶段 B 的 transfer 链路：115 秒传 /
  夸克下载到本地再上传）。
- ``channels``：``ChannelStore``——``channels.json`` 的线程安全 CRUD
  与原子落盘，渠道库是运行态唯一来源。

开关关了不轮询、不抓取：``configure(enabled=False)`` 即停线程；
没有 MP 定时服务，启停全靠 ``start()`` / ``stop()``。
"""

from __future__ import annotations

from .channels import CHANNELS_FILE, TG_CHANNEL_TYPE, ChannelStore
from .monitor import (
    TgChannelMonitor,
    get_channel_monitor,
    migrate_legacy_channel_rules,
    normalize_channel_rules,
)

__all__ = [
    "TgChannelMonitor",
    "get_channel_monitor",
    "ChannelStore",
    "CHANNELS_FILE",
    "TG_CHANNEL_TYPE",
    "normalize_channel_rules",
    "migrate_legacy_channel_rules",
]
