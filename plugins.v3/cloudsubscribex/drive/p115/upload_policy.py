# -*- coding: utf-8 -*-
"""旧栈上传策略表（已瘦身，#46）。

历史上的熔断器默认值（``UPLOAD_BREAKER_DEFAULT_*``）、重试表
（``UPLOAD_RETRY_POLICY`` / ``UPLOAD_429_BACKOFF`` / ``retry_delay``
/ ``UploadCircuitBreaker``）已全部迁入新驱动
``driver/p115/retry.py``（熔断 + 429 退避表）与
``driver/p115/ratelimit.py``（限速 TokenBucket）；旧栈写操作改走
新驱动 provider（见 ``drive/p115/provider.py`` 的懒取器与
``P115ClientManager.get_driver_provider``），不再用这份表。

只留 ``UPLOAD_DATA_PUT_MIN_INTERVAL``：``drive/p115/client.py``
的数据面 PUT pacing 仍引用它（``data_rate_limiter``）。
"""
from __future__ import annotations

#: 数据面 PUT 起步 pacing 间隔（秒），与新驱动 ``driver/p115/retry.py``
#: 的同名常量保持一致；改值时两边一起改。
UPLOAD_DATA_PUT_MIN_INTERVAL = 0.1

__all__ = ["UPLOAD_DATA_PUT_MIN_INTERVAL"]
