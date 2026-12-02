# -*- coding: utf-8 -*-
"""P115DiskX 配置 → CSX 配置的一次性键级迁移（#46 §3）。

P115DiskX 是 CSX 之前独立跑的 115 驱动插件；三插件整合后它的
配置由本模块在 CSX 首次启动（init_plugin）时搬过来，只做键级合并：

* 独立留痕键 ``p115diskx_config_migration``（与
  ``CloudSubscribeDataStore.P115DISKX_MIGRATION_KEY`` 一致且已在
  ``core/storage.py`` 声明，否则真实 ``save_data`` 抛 ValueError、
  ``get_data`` 永远返回 None）；先查留痕，有则跳过；旧配置存在时
  执行完无论迁了几项都写留痕（含 from_plugin_id、时间、迁了哪些键）。
* 旧配置只读不删（P115DiskX 仍可独立运行，用户自行决定是否卸载）。
* ``enabled`` 不碰（与 legacy_id_migration 的强制停用不同：这里是
  同一插件链内的配置合并，不是两个插件并存）。
* 判定一律以 CSX **原始存储配置 dict 里该键是否缺失**为准，不能拿
  运行期默认值判定（默认值在 ``get_default_config()`` 里，不在存储里）。

逐键规则（旧键 → 新键）：

* ``cookie → cookies``：只在 CSX ``cookies`` 与 ``_cookies`` 均为空时填。
* ``upload_proxy → cross_transfer_upload_proxy``：只在旧值非空且
  不等于 ``http://mihomo:7890`` 时填——存量代理极可能是从未改过的
  P115DiskX 默认值，照搬会把 CSX“跟 MP 全局走”改成写死 mihomo。
* ``upload_proxy_username/password → cross_transfer_upload_proxy_username/password``：
  只在 CSX 对应键为空时填。
* ``upload_concurrency → cross_transfer_upload_concurrency``、
  ``upload_part_size_mb → cross_transfer_upload_partsize_mb``、
  ``upload_engine``（旧值只可能是 ``p115oss`` / ``oss2``，其他值跳过）、
  8 个超时键（``timeout_default_*`` / ``timeout_slow_*``，与 CSX 同名）：
  都只在键缺失时填。
* 不迁：校验 / 熔断 / 断点续传 / 每日上限 / 限速 / 429 / 背压
  （CSX 自有值或 #46 新键，旧插件没有对应语义）。

写回：一次 ``update_config(合并后全量 dict)``；返回 False 时记错、
返回原配置、不写留痕（下次重载重试）。失败只记日志，绝不阻塞启动；
日志只记“已迁移 / 未迁移”与键名，绝不打印 Cookie 值。
"""

from __future__ import annotations

import datetime
from typing import Any, Dict, List, Optional

from app.log import logger

#: P115DiskX 存量代理默认值：从未改过的值，迁移时跳过（见模块 docstring）。
P115DISKX_DEFAULT_UPLOAD_PROXY = "http://mihomo:7890"

#: 改名迁移的键（旧键名 → CSX 键名）：只在 CSX 原始存储配置里缺失时填。
RENAMED_KEYS = {
    "upload_concurrency": "cross_transfer_upload_concurrency",
    "upload_part_size_mb": "cross_transfer_upload_partsize_mb",
}

#: 恒等迁移的键（旧键名 == CSX 键名）：只在 CSX 原始存储配置里缺失时填。
IDENTITY_KEYS: List[str] = [
    "timeout_default_connect",
    "timeout_default_pool",
    "timeout_default_read",
    "timeout_default_write",
    "timeout_slow_connect",
    "timeout_slow_pool",
    "timeout_slow_read",
    "timeout_slow_write",
]

#: 旧 ``upload_engine`` 允许的值；其他值跳过（不覆盖 CSX 的 ``auto``）。
UPLOAD_ENGINE_VALUES = ("p115oss", "oss2")


def _is_empty(value: Any) -> bool:
    """空值判定：None / 空串 / 全空白串都算空。"""
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip()
    return False


class P115DiskXMigrator:
    """把 P115DiskX 宿主库配置按映射键级合并进 CSX 配置。"""

    # 迁移留痕键：既是「已迁移过」的判据，也是事后排查用得到的事实记录。
    # 必须与 CloudSubscribeDataStore.P115DISKX_MIGRATION_KEY 一致且已在
    # core/storage.py 声明，否则真实 save_data 抛 ValueError、get_data
    # 永远返回 None；数据键治理测试负责盯住这一点。
    MARKER_KEY = "p115diskx_config_migration"

    def __init__(self, owner, legacy_plugin_id: str = "P115DiskX"):
        self._owner = owner
        self.legacy_plugin_id = legacy_plugin_id

    def migrate(self, config: Optional[dict]) -> Optional[dict]:
        """执行迁移。

        :param config: CSX 原始存储配置 dict（init_plugin 传入的宿主配置）
        :return: 迁移后的配置；没有可迁移内容时原样返回入参
        """
        if config is None:
            config = {}
        if self._owner.get_data(self.MARKER_KEY):
            return config
        legacy_id = self.legacy_plugin_id
        try:
            legacy_config = self._owner.get_config(plugin_id=legacy_id)
        except Exception as error:  # noqa: BLE001 - 旧插件不存在或宿主接口异常都不该拦住启动
            logger.warning(f"读取旧插件 {legacy_id} 配置失败，跳过迁移：{error}")
            return config
        if not legacy_config:
            # 旧配置不存在：静默跳过，不写留痕（以后装了 P115DiskX 还能再迁）。
            return config
        merged, migrated_keys = self._merge(dict(config), dict(legacy_config))
        if self._owner.update_config(merged) is False:
            logger.error(
                f"旧插件 {legacy_id} 配置迁移写入失败，本次仍以原配置启动"
                f"（旧插件未受影响，稍后重载本插件可重试）"
            )
            return config
        try:
            self._owner.save_data(self.MARKER_KEY, {
                "from_plugin_id": legacy_id,
                "migrated_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "migrated_keys": migrated_keys,
            })
        except Exception as error:  # noqa: BLE001 - 留痕写不进不该拦住已完成的迁移
            logger.warning(f"迁移留痕写入失败（迁移本身已完成）：{error}")
        if migrated_keys:
            logger.info(
                f"已从旧插件 {legacy_id} 迁移配置到 CSX："
                f"{', '.join(migrated_keys)}"
            )
        else:
            logger.info(
                f"旧插件 {legacy_id} 配置已检查，无需迁移的配置项"
            )
        return merged

    def _merge(
        self, config: Dict[str, Any], legacy_config: Dict[str, Any]
    ) -> tuple:
        """按逐键规则合并，返回 ``(合并后配置, 迁了哪些键)``。

        只填 CSX 原始存储配置里缺失（或规则要求为空）的键；绝不打印
        Cookie 值（日志只记键名）。
        """
        migrated_keys: List[str] = []

        # cookie -> cookies：CSX cookies 与 _cookies 均为空时才填。
        cookie = legacy_config.get("cookie")
        if (
            not _is_empty(cookie)
            and _is_empty(config.get("cookies"))
            and _is_empty(config.get("_cookies"))
        ):
            config["cookies"] = cookie
            migrated_keys.append("cookies")

        # upload_proxy：非空且不是 P115DiskX 默认值时才填。
        proxy = legacy_config.get("upload_proxy")
        if (
            not _is_empty(proxy)
            and str(proxy).strip() != P115DISKX_DEFAULT_UPLOAD_PROXY
            and "cross_transfer_upload_proxy" not in config
        ):
            config["cross_transfer_upload_proxy"] = proxy
            migrated_keys.append("cross_transfer_upload_proxy")

        # 代理凭据：CSX 对应键为空时才填。
        for legacy_key, csx_key in (
            ("upload_proxy_username", "cross_transfer_upload_proxy_username"),
            ("upload_proxy_password", "cross_transfer_upload_proxy_password"),
        ):
            value = legacy_config.get(legacy_key)
            if not _is_empty(value) and _is_empty(config.get(csx_key)):
                config[csx_key] = value
                migrated_keys.append(csx_key)

        # 改名键：只在 CSX 原始存储配置里缺失时填。
        for legacy_key, csx_key in RENAMED_KEYS.items():
            if csx_key not in config and legacy_config.get(legacy_key) is not None:
                config[csx_key] = legacy_config[legacy_key]
                migrated_keys.append(csx_key)

        # 恒等键：只在 CSX 原始存储配置里缺失时填。
        for key in IDENTITY_KEYS:
            if key not in config and legacy_config.get(key) is not None:
                config[key] = legacy_config[key]
                migrated_keys.append(key)

        # upload_engine：旧值只可能是 p115oss / oss2，其他值跳过；
        # 只在 CSX 原始存储配置里缺失时填（不覆盖 CSX 的 auto）。
        engine = legacy_config.get("upload_engine")
        if (
            isinstance(engine, str)
            and engine.strip() in UPLOAD_ENGINE_VALUES
            and "upload_engine" not in config
        ):
            config["upload_engine"] = engine.strip()
            migrated_keys.append("upload_engine")

        return config, migrated_keys
