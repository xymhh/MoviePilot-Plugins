"""兼容转接：实现已搬到 domain/config_normalize.py，本模块只留重导出。

老 import 路径照常用；新代码请直接从 domain.config_normalize import。
"""

from ..domain.config_normalize import (
    DEPRECATED_KEY_MIGRATIONS,
    ORGANIZE_SCHEDULE_CRON_DEFAULT,
    ORGANIZE_SCHEDULE_INTERVAL_DEFAULT,
    ORGANIZE_SCHEDULE_INTERVAL_MAX,
    ORGANIZE_SCHEDULE_INTERVAL_MIN,
    clamp_auto_subscribe_dates,
    clamp_organize_schedule_interval_hours,
    cron_to_organize_interval_hours,
    normalize_plugin_config,
)

__all__ = [
    "DEPRECATED_KEY_MIGRATIONS",
    "ORGANIZE_SCHEDULE_CRON_DEFAULT",
    "ORGANIZE_SCHEDULE_INTERVAL_DEFAULT",
    "ORGANIZE_SCHEDULE_INTERVAL_MAX",
    "ORGANIZE_SCHEDULE_INTERVAL_MIN",
    "clamp_auto_subscribe_dates",
    "clamp_organize_schedule_interval_hours",
    "cron_to_organize_interval_hours",
    "normalize_plugin_config",
]
