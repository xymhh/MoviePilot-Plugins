"""插件配置归一化（纯函数）。

从 ``core/config.py``（Vue 配置页，依赖 app.db 等宿主模块）里拆出来：
归一化只做字典转换，不需要任何宿主依赖，放在这里可供插件入口
（``__init__.py``）直接引用，不把重依赖拖进入口的导入链。

分工（v1.24.0 收敛后）：
* ``normalize_plugin_config``：插件配置整体迁移——丢弃已移除渠道的历史
  字段、旧下载开关迁移为 platform_download_policy、未知策略回退；
* ``clamp_auto_subscribe_dates``：自动追更各榜单的起算年月钳制——唯一实现，
  ``UIConfig.normalize_config`` 与
  ``UIConfig.normalize_auto_subscribe_dates`` 都调它；
* ``normalize_channel_rules``：渠道规则校验/归一化，住在
  ``tg/monitor.py``（与 TG 监控状态耦合，不适合搬到这里）。
"""

from __future__ import annotations

import datetime
import re
from typing import Any, Dict, Optional


from app.log import logger

#: 已退役配置键 -> 迁移目标（None 表示无替代，仅丢弃）。
#: 丢弃时告警一次，避免用户改了旧键却不知道不生效（见 docs/plan/2026-12-06-...）。
DEPRECATED_KEY_MIGRATIONS: dict[str, str | None] = {
    "block_platform_downloads": "platform_download_policy",
    "takeover_platform_downloads": "platform_download_policy",
    "unblock_start_time": "（已退役，无替代）",
    "unblock_end_time": "（已退役，无替代）",
    "quality_prefer_enabled": "（已退役，无替代）",
    "organize_source_path": "organize_staging_path",
    "organize_after_transfer": "organize_after_upload",
    "cs_lite_mode": "（已退役，无替代）",
    "notify_template_organize": "（已退役，无替代）",
    "organize_schedule_cron": "organize_schedule_interval_hours",
}
#: 已告警过的键（模块级，避免每次 normalize 刷屏）；纯函数外的唯一副作用。
_WARNED_DEPRECATED_KEYS: set = set()


def _warn_deprecated_key(key: str) -> None:
    """废弃键丢弃时告警一次；同一进程内同键只告警一次。"""
    if key in _WARNED_DEPRECATED_KEYS:
        return
    _WARNED_DEPRECATED_KEYS.add(key)
    target = DEPRECATED_KEY_MIGRATIONS.get(key) or "（已退役，无替代）"
    logger.warning(f"插件配置键 {key!r} 已退役，已忽略；请改用 {target}。")


#: 整理定时改间隔（3.8.0）：新键 organize_schedule_interval_hours（小时）。
ORGANIZE_SCHEDULE_INTERVAL_DEFAULT = 24
ORGANIZE_SCHEDULE_INTERVAL_MIN = 1
ORGANIZE_SCHEDULE_INTERVAL_MAX = 168
#: 存量 organize_schedule_cron 的默认值（每天 04:00 一次）。
ORGANIZE_SCHEDULE_CRON_DEFAULT = "0 4 * * *"


def clamp_organize_schedule_interval_hours(value: Any) -> int:
    """把整理定时间隔钳制到 1–168 小时；非法值回落默认 24 小时。"""
    if isinstance(value, bool):
        return ORGANIZE_SCHEDULE_INTERVAL_DEFAULT
    try:
        hours = int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return ORGANIZE_SCHEDULE_INTERVAL_DEFAULT
    if hours < ORGANIZE_SCHEDULE_INTERVAL_MIN:
        return ORGANIZE_SCHEDULE_INTERVAL_DEFAULT
    return min(hours, ORGANIZE_SCHEDULE_INTERVAL_MAX)


def cron_to_organize_interval_hours(cron: Any) -> int:
    """存量 organize_schedule_cron → 等效间隔小时数（3.8.0 一次性迁移）。

    映射规则（解析不了的一律落到 24 小时，频率只降不升、绝不加速）：
    - ``0 */N * * *``（每 N 小时）→ N 小时；
    - ``0 H1,H2,... * * *``（每天固定 k 个时刻，等距）→ 24/k 小时；
    - ``0 H * * *``（每天固定时刻一次，任意 H）→ 24 小时；
    - ``*/M * * * *``（M>=60 且整除 60）→ M/60 小时；
    - 其余（每周/每月/不规则/非法）→ 24 小时。
    注意间隔触发不保留原 cron 的壁钟时刻：原每天 04:00 一次的用户
    迁移后为每 24 小时一次（首次在插件启动/保存后 24 小时内触发，
    由 APScheduler IntervalTrigger 决定），频率不变、时刻不再固定。
    """
    text = str(cron or "").strip()
    if not text:
        return ORGANIZE_SCHEDULE_INTERVAL_DEFAULT
    parts = text.split()
    if len(parts) != 5:
        return ORGANIZE_SCHEDULE_INTERVAL_DEFAULT
    minute, hour, dom, month, dow = parts
    if dom != "*" or month != "*" or dow != "*":
        return ORGANIZE_SCHEDULE_INTERVAL_DEFAULT

    def _single_int(field: str) -> Optional[int]:
        if not re.fullmatch(r"\d+", field or ""):
            return None
        return int(field)

    def _step(field: str) -> Optional[int]:
        match = re.fullmatch(r"\*/(\d+)", field or "")
        if not match:
            return None
        return int(match.group(1))

    minute_value = _single_int(minute)
    if minute_value is None or not 0 <= minute_value <= 59:
        # 分字段是步长：*/M 且小时字段为 * 时按分钟换算小时。
        minute_step = _step(minute)
        if minute_step and hour == "*" and minute_step >= 60 and minute_step % 60 == 0:
            hours = minute_step // 60
            if 1 <= hours <= ORGANIZE_SCHEDULE_INTERVAL_MAX:
                return hours
        return ORGANIZE_SCHEDULE_INTERVAL_DEFAULT
    hour_step = _step(hour)
    if hour_step is not None:
        if hour_step < 1:
            return ORGANIZE_SCHEDULE_INTERVAL_DEFAULT
        return min(hour_step, ORGANIZE_SCHEDULE_INTERVAL_MAX)
    hour_value = _single_int(hour)
    if hour_value is not None:
        return ORGANIZE_SCHEDULE_INTERVAL_DEFAULT
    hour_list = [
        int(item) for item in str(hour).split(",") if re.fullmatch(r"\d+", item)
    ]
    if (
        len(hour_list) >= 2
        and len(hour_list) == len(str(hour).split(","))
        and all(0 <= value <= 23 for value in hour_list)
        and len(set(hour_list)) == len(hour_list)
    ):
        ordered = sorted(hour_list)
        gaps = {
            ordered[index + 1] - ordered[index]
            for index in range(len(ordered) - 1)
        } | {ordered[0] + 24 - ordered[-1]}
        if len(gaps) == 1 and 24 % len(ordered) == 0:
            return 24 // len(ordered)
    return ORGANIZE_SCHEDULE_INTERVAL_DEFAULT

#: 自动追更起算年月的键：7 个榜单来源各一对（mikan 多一个当年 year 键）。
_AUTO_SUBSCRIBE_YEAR_KEYS = (
    "auto_subscribe_douban_min_year",
    "auto_subscribe_tmdb_min_year",
    "auto_subscribe_bangumi_min_year",
    "auto_subscribe_anilist_min_year",
    "auto_subscribe_maoyan_min_year",
    "auto_subscribe_netflix_min_year",
    "auto_subscribe_mikan_year",
    "auto_subscribe_mikan_min_year",
)
_AUTO_SUBSCRIBE_MONTH_PROVIDERS = (
    "douban", "tmdb", "bangumi", "anilist", "maoyan", "netflix", "mikan",
)


def clamp_auto_subscribe_dates(config: Dict[str, Any]) -> Dict[str, Any]:
    """把自动追更各榜单的起算年月钳制到合法范围（原地改、返回同一字典）。

    年份：<= 0、缺失或非数字 → 当前年；正数原样保留（不过问未来年份）。
    月份：不在 1–12、缺失或非数字 → 当前月。
    旧的两处实现（``UIConfig.normalize_config`` 与
    ``UIConfig.normalize_auto_subscribe_dates``）规则并不一致：前者漏了
    ``auto_subscribe_anilist_min_year``，后者年份只处理 ``== 0``（负数会
    漏过去）；这里以“全 8 个年份键 + ``<= 0``”为准收敛。
    """
    current_year = datetime.datetime.now().year
    current_month = datetime.datetime.now().month
    for key in _AUTO_SUBSCRIBE_YEAR_KEYS:
        try:
            value = int(config.get(key) or 0)
        except (TypeError, ValueError):
            value = 0
        if value <= 0:
            config[key] = current_year
    for provider_id in _AUTO_SUBSCRIBE_MONTH_PROVIDERS:
        key = f"auto_subscribe_{provider_id}_min_month"
        try:
            month = int(config.get(key) or 0)
        except (TypeError, ValueError):
            month = 0
        config[key] = month if 1 <= month <= 12 else current_month
    return config


def normalize_plugin_config(config: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """清理并迁移插件配置，返回新副本（不写回）。

    只做纯转换，写回由调用方决定：

    * 丢弃已移除搜索渠道的历史配置（``butailing_`` 前缀的旧字段），避免
      旧字段继续进入运行态或保存结果；
    * 旧版两个布尔开关（block_platform_downloads / takeover_platform_downloads）
      迁移为 platform_download_policy（allow / block / cloud）后删除；
    * 未知的 platform_download_policy 回退为 block。
    """
    config = dict(config or {})
    # 丢弃已移除搜索渠道的历史配置，避免旧字段继续进入运行态或保存结果。
    removed_config_prefixes = ("but" + "ailing_",)
    config = {
        key: value
        for key, value in config.items()
        if not str(key).lower().startswith(removed_config_prefixes)
    }
    legacy_download_keys = (
        "block_platform_downloads", "takeover_platform_downloads"
    )
    if (
            "platform_download_policy" not in config
            and any(key in config for key in legacy_download_keys)
    ):
        config["platform_download_policy"] = (
            "cloud"
            if bool(config.get("takeover_platform_downloads", False))
            else "block"
            if bool(config.get("block_platform_downloads", True))
            else "allow"
        )
    for deprecated_key in (
            *legacy_download_keys, "unblock_start_time", "unblock_end_time",
            # v1.29.4：体积/分辨率优先分支随判定器统一删除，旧值静默丢弃
            #（不再读该键；若留在配置里会在 _apply_plugin_config 的白名单
            # 循环里报“忽略未知插件配置键”警告）。
            "quality_prefer_enabled",
            # v1.30.0 阶段 4：整理台源目录与转存后自动整理退役，旧值静默
            # 丢弃；3.8.0 漏斗删除后定时整理改为间隔触发，扫描源目录改读
            # organize_staging_path（待整理目录）。手动整理仍可在整理台
            # 页面上现选源目录。
            "organize_source_path",
            "organize_after_transfer",
            # 阶段 D：Lite 模式已删（后端键 + 前端字段均已移除），旧用户
            # 配置里残留的 cs_lite_mode 在此静默丢弃，不再进白名单循环
            # 报“忽略未知插件配置键”警告。
            "cs_lite_mode",
            # 阶段 E：整理通知模板已删（后端 DEFAULT_TEMPLATES 不再含
            # notify_template_organize，无消费方），旧配置残留键在此
            # 静默丢弃，不再写回、也不进运行期 _notify_templates。
            "notify_template_organize",
    ):
        if deprecated_key in config:
            _warn_deprecated_key(deprecated_key)
        config.pop(deprecated_key, None)
    if "platform_download_policy" in config:
        policy = str(config.get("platform_download_policy") or "block").strip().lower()
        if policy not in {"allow", "block", "cloud"}:
            logger.warning(f"未知平台下载策略：{policy}，已回退为阻止平台下载")
            policy = "block"
        config["platform_download_policy"] = policy
    # 3.8.0：整理定时由 cron 改间隔。存量 organize_schedule_cron 若还在
    # 且新键尚未写入过，按 cron_to_organize_interval_hours 派生一次
    # （只在新键缺失时派生，已写入的新键绝不被旧 cron 覆盖）；新键
    # 随后钳制到 1–168 小时。organize_schedule_cron 键本身保留定义，
    # 不再参与调度、不再出现在 UI（见 core/config.py）。
    if "organize_schedule_interval_hours" not in config and "organize_schedule_cron" in config:
        config["organize_schedule_interval_hours"] = cron_to_organize_interval_hours(
            config.get("organize_schedule_cron")
        )
    if "organize_schedule_interval_hours" in config:
        config["organize_schedule_interval_hours"] = clamp_organize_schedule_interval_hours(
            config.get("organize_schedule_interval_hours")
        )
    # dev.32：STRM2 配置迁移——旧键保留读取兼容，新键生效（只在缺失时派生，
    # 已保存的新键绝不覆盖）。旧 strm_generate_enabled / overwrite_mode /
    # cleanup_confirm_mode 三键不删除（2.5：旧键保留读取兼容）。
    for old_key, new_key in (
            ("strm_generate_enabled", "strm2_enabled"),
            ("strm_full_scan_overwrite_mode", "strm2_overwrite_mode"),
            ("strm_full_sync_cleanup_confirm_mode", "strm2_cleanup_confirm_mode"),
    ):
        if new_key not in config and old_key in config:
            config[new_key] = config[old_key]
    return config
