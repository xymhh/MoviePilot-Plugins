#!/usr/bin/env python3
"""重新生成 plugins.v3/cloudsubscribex/bootstrap/settings.py（P4：配置收敛）。

用法（在仓库根目录，用测试同一个 venv）：
    ~/workspace/moviepilot-plugins-p4/.venv/bin/python scripts/generate_plugin_settings.py [--check]

- 默认：写回 settings.py（幂等：连续跑两次内容不变）。
- --check：只比对，不写文件；与当前 settings.py 有差异时退出 1。

数据来源（改配置键的流程）：
1. 默认值唯一事实来源是 core/config.py 的 UIConfig.get_default_config()
   （运行时取，含参数表 CONCURRENCY_AND_COOLDOWN_PARAMS、
   DRIVER_429_AND_RATE_LIMIT_DEFAULTS、DEFAULT_AUTO_SUBSCRIBE_USERNAME）；
   通知模板键在测试桩下会被 mock 掉，改从 notify/templates.py 静态读。
2. 不在 get_default_config() 里的键（白名单 extra 键）默认值见下表
   EXTRA_DEFAULTS，来源是各调用点 config.get 的默认值 / or 兜底 / 参数表。
3. 分组见下表 GROUPS（组名 + 组内字段顺序，与当前 settings.py 一致）；
   新键必须先登记进某组，否则脚本报错退出。
4. 字段类型由默认值类型推断；年/月键用 default_factory 现算；
   参数表键与模板键直接引用表/模板；列表/字典默认值用
   field(default_factory=lambda: ...)（实例之间不共享可变默认值）。

漂移检查：脚本会校验“分组字段集合 ==（默认值键 ∪ extra 键 ∪ 模板键）
减去 EXCLUDED_KEYS（下划线内部键与历史键，见 tests/test_plugin_settings.py）”，
对不上就报错退出，不写文件。
"""

from __future__ import annotations

import argparse
import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))

from test_downloader_plugin_1_9_86 import _load_plugin_module  # noqa: E402

SETTINGS_PATH = ROOT / "plugins.v3" / "cloudsubscribex" / "bootstrap" / "settings.py"
TEMPLATES_PATH = ROOT / "plugins.v3" / "cloudsubscribex" / "notify" / "templates.py"

#: 与 tests/test_plugin_settings.py 的 EXCLUDED_KEYS 同步：Settings 不收的键。
EXCLUDED_KEYS = {
    "block_platform_downloads", "takeover_platform_downloads",
    "unblock_start_time", "unblock_end_time", "quality_prefer_enabled",
    "organize_source_path", "organize_after_transfer", "cs_lite_mode",
    "notify_template_organize",
    "channel", "keywords", "scan_limit", "host", "cookie", "cookies",
    "apikey", "timeout_default", "timeout_slow", "upload_proxy",
    "pansou_cloud_types",
}

EXTRA_DEFAULTS = {'alipan_access_token': '',
 'alipan_refresh_token': '',
 'alipan_request_timeout': 30,
 'animegarden_exclude_re': '',
 'auto_subscribe_media_type': None,
 'checkin_auto_retry': True,
 'checkin_cron': '10 8 * * *',
 'checkin_retry_count': 2,
 'dian115_email': '',
 'dian115_password': '',
 'exclude_keywords': [],
 'guangya_access_token': '',
 'guangya_client_id': '',
 'guangya_device_id': '',
 'guangya_refresh_token': '',
 'guangya_request_timeout': 30,
 'hdhaven_password': '',
 'hdhaven_username': '',
 'hdhive_access_token': '',
 'hdhive_api_key': '',
 'hdhive_client_id': '',
 'hdhive_password': '',
 'hdhive_query_mode': 'web',
 'hdhive_refresh_token': '',
 'hdhive_request_interval': 5,
 'hdhive_token_expires_at': 0,
 'hdhive_username': '',
 'juying_password': '',
 'juying_username': '',
 'magnet_metadata_url_template': ['https://itorrents.org/torrent/{info_hash}.torrent'],
 'p123_request_timeout': 30,
 'p123_token': '',
 'pinglian_password': '',
 'pinglian_username': '',
 'quark_checkin_url': '',
 'quark_cookie': '',
 'quark_request_timeout': 30,
 'tianyi_access_token': '',
 'tianyi_cookie': '',
 'tianyi_refresh_token': '',
 'tianyi_request_timeout': 30,
 'tianyi_session_key': '',
 'woniu_password': '',
 'woniu_username': '',
 'yun139_authorization': '',
 'yun139_request_timeout': 60}

GROUPS = [('搜索',
  ['anime_pack_preferred',
   'animegarden_exclude_re',
   'hdhive_access_token',
   'hdhive_api_key',
   'hdhive_client_id',
   'hdhive_password',
   'hdhive_query_mode',
   'hdhive_refresh_token',
   'hdhive_request_interval',
   'hdhive_token_expires_at',
   'hdhive_username',
   'magnet_metadata_url_template',
   'resource_type_order',
   'search_cache_enabled',
   'search_cache_ttl_minutes',
   'search_circuit_breaker_cooldown',
   'search_circuit_breaker_enabled',
   'search_circuit_breaker_threshold',
   'search_concurrency',
   'search_proxy',
   'search_proxy_password',
   'search_proxy_username',
   'search_source_order',
   'search_source_timeout']),
 ('订阅',
  ['auto_subscribe_anilist_enabled',
   'auto_subscribe_anilist_limit',
   'auto_subscribe_anilist_min_month',
   'auto_subscribe_anilist_min_vote',
   'auto_subscribe_anilist_min_year',
   'auto_subscribe_anilist_proxy',
   'auto_subscribe_anilist_ranks',
   'auto_subscribe_bangumi_enabled',
   'auto_subscribe_bangumi_limit',
   'auto_subscribe_bangumi_min_month',
   'auto_subscribe_bangumi_min_vote',
   'auto_subscribe_bangumi_min_year',
   'auto_subscribe_bangumi_proxy',
   'auto_subscribe_cron',
   'auto_subscribe_douban_enabled',
   'auto_subscribe_douban_limit',
   'auto_subscribe_douban_min_month',
   'auto_subscribe_douban_min_vote',
   'auto_subscribe_douban_min_year',
   'auto_subscribe_douban_proxy',
   'auto_subscribe_douban_ranks',
   'auto_subscribe_enabled',
   'auto_subscribe_maoyan_base_url',
   'auto_subscribe_maoyan_enabled',
   'auto_subscribe_maoyan_limit',
   'auto_subscribe_maoyan_min_month',
   'auto_subscribe_maoyan_min_vote',
   'auto_subscribe_maoyan_movie_box',
   'auto_subscribe_maoyan_platforms',
   'auto_subscribe_maoyan_proxy',
   'auto_subscribe_maoyan_web_platform_map',
   'auto_subscribe_media_type',
   'auto_subscribe_media_types',
   'auto_subscribe_mikan_base_urls',
   'auto_subscribe_mikan_enabled',
   'auto_subscribe_mikan_limit',
   'auto_subscribe_mikan_min_month',
   'auto_subscribe_mikan_min_vote',
   'auto_subscribe_mikan_min_year',
   'auto_subscribe_mikan_proxy',
   'auto_subscribe_mikan_resolve_bangumi_id',
   'auto_subscribe_mikan_season',
   'auto_subscribe_mikan_year',
   'auto_subscribe_netflix_base_url',
   'auto_subscribe_netflix_country_selections',
   'auto_subscribe_netflix_enabled',
   'auto_subscribe_netflix_global',
   'auto_subscribe_netflix_global_dataset',
   'auto_subscribe_netflix_global_media_types',
   'auto_subscribe_netflix_limit',
   'auto_subscribe_netflix_max_workers',
   'auto_subscribe_netflix_min_month',
   'auto_subscribe_netflix_min_vote',
   'auto_subscribe_netflix_min_year',
   'auto_subscribe_netflix_proxy',
   'auto_subscribe_netflix_rich_metadata',
   'auto_subscribe_netflix_use_cache',
   'auto_subscribe_notify',
   'auto_subscribe_onlyonce',
   'auto_subscribe_proxy',
   'auto_subscribe_proxy_password',
   'auto_subscribe_proxy_username',
   'auto_subscribe_skip_history',
   'auto_subscribe_skip_library',
   'auto_subscribe_skip_season_zero',
   'auto_subscribe_skip_subscribed',
   'auto_subscribe_tmdb_enabled',
   'auto_subscribe_tmdb_limit',
   'auto_subscribe_tmdb_min_vote',
   'auto_subscribe_tmdb_min_year',
   'auto_subscribe_tmdb_proxy',
   'auto_subscribe_tmdb_ranks',
   'auto_subscribe_username',
   'direct_transfer_enabled',
   'exclude_subscribes',
   'include_subscribes',
   'subscribe_all_missing_seasons',
   'subscribe_filter_mode',
   'subscribe_season_limit',
   'subscribe_skip_season_zero',
   'takeover_new_subscribes',
   'title_subscribe_enabled']),
 ('转存与上传',
  ['batch_interval',
   'batch_size',
   'cross_transfer_aria2_connections',
   'cross_transfer_aria2_disk_cache',
   'cross_transfer_aria2_enabled',
   'cross_transfer_aria2_max_concurrent',
   'cross_transfer_aria2_min_split_size',
   'cross_transfer_backpressure_threshold',
   'cross_transfer_daily_upload_limit_gb',
   'cross_transfer_direct_stream',
   'cross_transfer_download_path',
   'cross_transfer_download_threads',
   'cross_transfer_enabled',
   'cross_transfer_max_concurrent',
   'cross_transfer_media_types',
   'cross_transfer_rapid_miss_action',
   'cross_transfer_real_name_retention_hours',
   'cross_transfer_residue_cleanup',
   'cross_transfer_upload_breaker_cooldown_seconds',
   'cross_transfer_upload_breaker_threshold',
   'cross_transfer_upload_concurrency',
   'cross_transfer_upload_partsize_mb',
   'cross_transfer_upload_proxy',
   'cross_transfer_upload_proxy_password',
   'cross_transfer_upload_proxy_username',
   'download_non115_to_local',
   'gopeed_connections',
   'gopeed_download_path',
   'gopeed_enabled',
   'gopeed_max_concurrent_tasks',
   'gopeed_residue_cleanup',
   'gopeed_token',
   'gopeed_url',
   'share_direct_to_staging',
   'subscription_concurrency',
   'transfer_risk_cooldown',
   'transfer_task_batch_size',
   'upload_429_backoff_base_delay',
   'upload_429_backoff_factor',
   'upload_429_backoff_max_delay',
   'upload_engine',
   'upload_rate_limit',
   'upload_resume_enabled',
   'upload_verify_enabled',
   'upload_verify_retries']),
 ('整理',
  ['cross_season_path_guard',
   'episode_dedup_enabled',
   'local_resource_path',
   'media_exists_guard_enabled',
   'organize_after_upload',
   'organize_batch_size',
   'organize_conflict_policy',
   'organize_enabled',
   'organize_generate_strm',
   'organize_include_subtitles',
   'organize_increment_enabled',
   'organize_max_depth',
   'organize_max_dirs',
   'organize_max_files',
   'organize_max_groups',
   'organize_quarantine_dir',
   'organize_schedule_auto_execute',
   'organize_schedule_cron',
   'organize_schedule_enabled',
   'organize_schedule_interval_hours',
   'organize_schedule_notify',
   'organize_staging_cleanup',
   'organize_staging_path',
   'organize_subtitles',
   'period_episode_rules',
   'prefer_template_named_version',
   'quality_min_gain_mb',
   'quality_min_gain_percent',
   'skip_other_season_dirs',
   'subtitle_extensions',
   'subtitle_traditional_to_simplified',
   'type_folder_enabled',
   'type_folder_movie',
   'type_folder_tv',
   'upgrade_episode_limit',
   'upgrade_mode',
   'upgrade_subscribe_ids',
   'verify_landed_enabled']),
 ('STRM',
  ['strm_base_url',
   'strm_full_scan_budget',
   'strm_full_scan_cleanup_delete_empty_dirs',
   'strm_full_scan_cleanup_delete_nfo',
   'strm_full_scan_cleanup_orphans',
   'strm_full_scan_enabled',
   'strm_full_scan_overwrite',
   'strm_full_scan_overwrite_mode',
   'strm_full_sync_cleanup_confirm_mode',
   'strm_full_sync_paths',
   'strm_full_sync_remove_unless_dir',
   'strm_full_sync_remove_unless_file',
   'strm_full_sync_remove_unless_max_threshold',
   'strm_full_sync_remove_unless_stable_threshold',
   'strm_full_sync_remove_unless_strm',
   'strm_generate_blacklist',
   'strm_generate_enabled',
   'strm_increment_budget',
   'strm_increment_enabled',
   'strm_increment_minutes',
   'strm_increment_sync_paths',
   'strm_increment_sync_remove_unless_dir',
   'strm_increment_sync_remove_unless_file',
   'strm_increment_sync_remove_unless_max_threshold',
   'strm_increment_sync_remove_unless_stable_threshold',
   'strm_increment_sync_remove_unless_strm',
   'strm2_cleanup_confirm_mode',
   'strm2_emby_mediainfo_enabled',
   'strm2_enabled',
   'strm2_full_batch_num',
   'strm2_full_cron',
   'strm2_increment_cron',
   'strm2_increment_enabled',
   'strm2_media_server_refresh_delay',
   'strm2_media_server_refresh_enabled',
   'strm2_mirror_root',
   'strm2_min_file_size',
   'strm2_overwrite_mode',
   'strm2_pan_media_root',
   'strm2_remove_unless_dir',
   'strm2_remove_unless_file',
   'strm2_remove_unless_max_threshold',
   'strm2_remove_unless_stable_threshold',
   'strm2_remove_unless_strm',
   'strm2_writer_buffer',
   'strm_url_template']),
 ('TG 频道',
  ['tg_api_hash',
   'tg_api_id',
   'tg_channel_rules',
   'tg_channels',
   'tg_monitor_enabled',
   'tg_monitor_exclude_keywords',
   'tg_monitor_interval_minutes',
   'tg_monitor_keywords',
   'tg_monitor_max_items',
   'tg_monitor_scan_limit',
   'tg_quality_codec_order',
   'tg_quality_hdr_order',
   'tg_quality_preference_enabled',
   'tg_quality_preferred_groups',
   'tg_quality_resolution_order',
   'tg_session']),
 ('Emby 与媒体服务器',
  ['emby_mediainfo_enabled',
   'emby_proxy_allowed_clients',
   'emby_proxy_enabled',
   'emby_proxy_port',
   'emby_proxy_upstream',
   'media_server_ignore_paths',
   'media_server_path_mappings',
   'media_server_refresh_delay',
   'media_server_refresh_enabled',
   'media_servers']),
 ('通知',
  ['notification_type',
   'notify',
   'notify_template_checkin',
   'notify_template_delete',
   'notify_template_upgrade',
   'webhook_enabled',
   'webhook_method',
   'webhook_timeout',
   'webhook_url']),
 ('签到',
  ['checkin_auto_retry',
   'checkin_cron',
   'checkin_retry_count',
   'dian115_email',
   'dian115_password',
   'juying_password',
   'juying_username',
   'pinglian_password',
   'pinglian_username',
   'woniu_password',
   'woniu_username']),
 ('网盘凭证',
  ['alipan_access_token',
   'alipan_refresh_token',
   'alipan_request_timeout',
   'cloud_drive',
   'guangya_access_token',
   'guangya_client_id',
   'guangya_device_id',
   'guangya_refresh_token',
   'guangya_request_timeout',
   'hdhaven_password',
   'hdhaven_username',
   'p123_request_timeout',
   'p123_token',
   'quark_checkin_url',
   'quark_cookie',
   'quark_request_timeout',
   'tianyi_access_token',
   'tianyi_cookie',
   'tianyi_refresh_token',
   'tianyi_request_timeout',
   'tianyi_session_key',
   'yun139_authorization',
   'yun139_request_timeout']),
 ('其他',
  ['agent_enabled',
   'block_end_time',
   'block_start_time',
   'block_system_subscribe',
   'cron',
   'enable_cloud_upgrade',
   'enable_pt_upgrade',
   'enabled',
   'exclude_keywords',
   'image_scrape_enabled',
   'log_level',
   'mp_base_url',
   'mp_organize_after_share_save',
   'nfo_scrape_enabled',
   'offline_timeout',
   'platform_deep_delete_enabled',
   'platform_deep_delete_title_keywords',
   'platform_download_policy',
   'platform_download_strategy',
   'platform_media_sync_enabled',
   'self_heal_interval',
   'share_strm_cleanup_cron',
   'share_strm_cleanup_delete_empty_dirs',
   'share_strm_cleanup_delete_mode',
   'share_strm_cleanup_delete_nfo',
   'share_strm_cleanup_delete_organize_records',
   'share_strm_cleanup_enabled',
   'share_strm_cleanup_paths',
   'share_strm_cleanup_register_missing_media',
   'share_strm_configs',
   'share_strm_min_file_size',
   'share_strm_organize_after_generate',
   'share_strm_sync_cron',
   'share_strm_sync_enabled',
   'show_sidebar_nav',
   'storage_module',
   'timeout_default_connect',
   'timeout_default_pool',
   'timeout_default_read',
   'timeout_default_write',
   'timeout_enabled',
   'timeout_slow_connect',
   'timeout_slow_pool',
   'timeout_slow_read',
   'timeout_slow_write',
   'video_extensions'])]



#: repr 里不显示的敏感键（令牌类）：生成 field(default=..., repr=False)，
#: 避免令牌随 PluginSettings 的 repr 进日志。新增敏感键时往这里加。
REPR_HIDDEN_KEYS = {"gopeed_token"}


def _template_values() -> dict:
    """静态读 notify/templates.py 的 DEFAULT_TEMPLATES（运行时会被 mock 掉）。"""
    tree = ast.parse(TEMPLATES_PATH.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for target in targets:
                if isinstance(target, ast.Name) and target.id == "DEFAULT_TEMPLATES":
                    return ast.literal_eval(node.value)
    raise RuntimeError("notify/templates.py 里找不到 DEFAULT_TEMPLATES")


def _type_of(value) -> str:
    if isinstance(value, bool):
        return "bool"
    if isinstance(value, int):
        return "int"
    if isinstance(value, float):
        return "float"
    if isinstance(value, str):
        return "str"
    if isinstance(value, list):
        return "List[Any]"
    if isinstance(value, dict):
        return "Dict[str, Any]"
    if value is None:
        return "Any"
    raise ValueError(f"无法推断类型：{value!r}")


def _dq(key: str) -> str:
    """键引用一律用双引号（与当前 settings.py 的写法一致）。"""
    return f'"{key}"'


def _default_expr(key, value, *, params, driver, templates) -> str:
    if key in params:
        return f'CONCURRENCY_AND_COOLDOWN_PARAMS[{_dq(key)}]["default"]'
    if key in driver:
        return f'DRIVER_429_AND_RATE_LIMIT_DEFAULTS[{_dq(key)}]'
    if key == "auto_subscribe_username":
        return "DEFAULT_AUTO_SUBSCRIBE_USERNAME"
    if key in templates:
        return f'DEFAULT_TEMPLATES[{_dq(key)}]'
    if key.endswith("_year"):
        return "field(default_factory=_current_year)"
    if key.endswith("_min_month"):
        return "field(default_factory=_current_month)"
    if isinstance(value, (list, dict)):
        return f"field(default_factory=lambda: {value!r})"
    if key in EXTRA_DEFAULTS:
        return f'_EXTRA_DEFAULTS[{_dq(key)}]'
    return repr(value)


def _render_extra_defaults() -> str:
    lines = [
        "# 不在 get_default_config() 里的键（白名单 extra 键）的默认值，",
        "# 来源：调用点 config.get 的默认值 / or 兜底 / 参数表。",
        "_EXTRA_DEFAULTS: Dict[str, Any] = {",
    ]
    for key in sorted(EXTRA_DEFAULTS):
        lines.append(f"    {_dq(key)}: {EXTRA_DEFAULTS[key]!r},")
    lines.append("}")
    return "\n".join(lines)


def _render_fields(defaults, *, params, driver, templates) -> str:
    out = []
    for group, keys in GROUPS:
        out.append(f"    # --- {group} ---")
        for key in keys:
            if key in templates:
                value = templates[key]
            elif key in defaults:
                value = defaults[key]
            else:
                value = EXTRA_DEFAULTS[key]
            rendered_default = _default_expr(
                key, value, params=params, driver=driver, templates=templates
            )
            if key in REPR_HIDDEN_KEYS:
                rendered_default = f"field(default={rendered_default}, repr=False)"
            out.append(
                f"    {key}: {_type_of(value)} = {rendered_default}"
            )
        out.append("")
    return "\n".join(out).rstrip("\n")


HEADER = '''"""CSX 插件配置（P4：配置收敛）。

一个 Settings dataclass 收拢全部插件配置键（335 个），启动时在
_apply_plugin_config 里解析一次（PluginSettings.from_config），向下传对象；
application 层禁止用字符串键访问配置。

默认值唯一事实来源仍是 core.config.get_default_config()：from_config
运行时调它取默认值（动态的当前年/月、通知模板 ** 展开都在里面），
再叠加 normalize 后的用户配置。下面字段的默认值只是直接构造
PluginSettings() 时的兜底：参数表键与模板键直接引用表/模板，
年/月键用 default_factory 现算；测试 test_plugin_settings.py
校验两者一致，漂移会被抓出来。

以下 3 处声明默认值与旧调用点兜底不一致，以声明默认值为准：
- notify：声明 True，旧调用点兜底 False
- cross_transfer_download_path：声明 '/downloads'，旧调用点兜底 ''
- search_source_order：声明 ['pansou']，旧调用点兜底 []
（宿主存量配置里这三键早已有值，兜底本就走不到；只影响全新安装缺键的边缘情形。）

本文件由 scripts/generate_plugin_settings.py 生成，不要手改；
改配置键请先改 core/config.py 再重新生成。
"""

from __future__ import annotations

import copy
import datetime
from dataclasses import dataclass, field, fields as _dc_fields
from typing import Any, Dict, FrozenSet, List

from ..core.config import (
    CONCURRENCY_AND_COOLDOWN_PARAMS,
    DEFAULT_AUTO_SUBSCRIBE_USERNAME,
    DRIVER_429_AND_RATE_LIMIT_DEFAULTS,
    UIConfig,
)
from ..domain.config_normalize import normalize_plugin_config
from ..notify.templates import DEFAULT_TEMPLATES


def _current_year() -> int:
    return datetime.datetime.now().year


def _current_month() -> int:
    return datetime.datetime.now().month

'''

TAIL = '''
    # normalize 后用户配置里实际在场的键（用于“缺省保旧值”语义）。
    present: FrozenSet[str] = frozenset()

    @classmethod
    def from_config(cls, raw: Dict[str, Any] | None) -> "PluginSettings":
        """启动时解析一次：声明默认值 + normalize 后的用户配置。

        不做值 coercion（bool/int/clamp 仍在 _apply_* 里，保持行为一字不差）。
        未知键丢弃；present 记录 normalize 后用户实际在场的键。
        """
        normalized = normalize_plugin_config(dict(raw or {}))
        merged: Dict[str, Any] = UIConfig.get_default_config()
        merged.update(_EXTRA_DEFAULTS)
        merged.update(normalized)
        field_names = {f.name for f in _dc_fields(cls)} - {"present"}
        kwargs = {
            f.name: copy.deepcopy(merged[f.name])
            for f in _dc_fields(cls)
            if f.name != "present" and f.name in merged
        }
        kwargs["present"] = frozenset(k for k in normalized if k in field_names)
        return cls(**kwargs)

    def to_dict(self) -> Dict[str, Any]:
        """回兼容：展开成普通配置 dict（仅 Settings 字段）。"""
        return {
            f.name: getattr(self, f.name)
            for f in _dc_fields(self)
            if f.name != "present"
        }
'''


def generate() -> str:
    _load_plugin_module()
    from cloudsubscribex.core.config import (  # noqa: E402
        CONCURRENCY_AND_COOLDOWN_PARAMS,
        DRIVER_429_AND_RATE_LIMIT_DEFAULTS,
        UIConfig,
    )

    defaults = UIConfig.get_default_config()
    templates = _template_values()
    grouped = [key for _, keys in GROUPS for key in keys]
    expected = {
        key
        for key in (set(defaults) | set(EXTRA_DEFAULTS) | set(templates))
        if not key.startswith("_") and key not in EXCLUDED_KEYS
    }
    missing_source = [key for key in grouped if key not in defaults and key not in EXTRA_DEFAULTS and key not in templates]
    if missing_source:
        raise RuntimeError(f"分组里的键在默认值/extra/模板里都找不到来源：{missing_source}")
    if set(grouped) != expected:
        raise RuntimeError(
            "分组字段集合与默认值漂移：\n"
            f"  多出（分组有、来源无）：{sorted(set(grouped) - expected)}\n"
            f"  缺少（来源有、分组无）：{sorted(expected - set(grouped))}"
        )
    if len(grouped) != len(set(grouped)):
        raise RuntimeError("分组里有重复键")
    parts = [
        HEADER,
        _render_extra_defaults(),
        "",
        "",
        "@dataclass",
        "class PluginSettings:",
        '    """CSX 插件全部配置（扁平，一字段一键）。"""',
        "",
        _render_fields(
            defaults,
            params=CONCURRENCY_AND_COOLDOWN_PARAMS,
            driver=DRIVER_429_AND_RATE_LIMIT_DEFAULTS,
            templates=templates,
        ),
        TAIL,
    ]
    return "\n".join(parts)


def main() -> int:
    parser = argparse.ArgumentParser(description="重新生成 bootstrap/settings.py")
    parser.add_argument("--check", action="store_true", help="只比对，不写文件")
    args = parser.parse_args()
    text = generate()
    current = SETTINGS_PATH.read_text(encoding="utf-8")
    if args.check:
        if text == current:
            print("settings.py 与生成结果一致")
            return 0
        print("settings.py 与生成结果不一致（先跑不带 --check 重新生成，再看 diff）：")
        return 1
    if text == current:
        print("settings.py 已是最新，无需改动")
        return 0
    SETTINGS_PATH.write_text(text, encoding="utf-8")
    print("已写回 settings.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
