"""3.5.0：设置页换回上游视觉（方案 B 修订版阶段 3）。

只换视觉，不改结构与功能：顶栏脏态徽标自研 pill、侧栏计数徽标自研样式、
底部毛玻璃 Dock、保存按钮紫渐变、激活导航渐变胶囊全部改回 plain Vuetify；
自研 csx-* 类名从设置页清干净；设置页样式块去重并删毛玻璃规则。
验收红线：6 个任务组、232 项设置零丢失（v1.29.5 的 227 项之后加了漏斗等
字段，见 tests/test_config_regroup_1_29_5.py 的 TASK_COUNTS；设计稿 §8
写的 227 是旧数，以本文件与 regroup 测试的 232 为准；#46 驱动方删了 8 个
与 drive/p115/definition.py 动态 schema 重复的上传字段，240−8=232，
键未丢失，仍在 definition.py“网盘驱动”组里）、常用 19 项（#46：20→19，见上）、
搜索、⌘S 保存、脏态徽标行为、保存与加载逻辑、后端配置键名全部保留。
静态断言 + node 真实组装比对；不拼 UI 行为，行为由 vite 构建 + 全量套件保证。
"""

import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FRONTEND = os.path.join(REPO_ROOT, "frontend", "cloudsubscribex")
CONFIG_VUE = os.path.join(FRONTEND, "src", "components", "Config.vue")
SIDEBAR_VUE = os.path.join(
    FRONTEND, "src", "components", "config", "ConfigSidebar.vue"
)
SECTION_VUE = os.path.join(
    FRONTEND, "src", "components", "config", "ConfigSection.vue"
)
PROTO_CSS = os.path.join(FRONTEND, "src", "styles", "csx-prototype.css")
FIELDS_JS = os.path.join(FRONTEND, "src", "config", "fields.js")

# 改动前基线（2026-12-02，node 真实组装 createConfigSections 空 options
# 盘点）：232 个静态设置 key，按字母排序。少一项、多一项、改名都算丢失。
# #46：240−8（删 8 个与 definition.py 重复的上传字段，见 regroup 测试注释）。
# Gopeed 第 1 步（2026-12-08）：+gopeed_enabled，去重 258→259。
BASELINE_KEYS = [
    "account_info",
    "agent_enabled",
    "anime_pack_preferred",
    "auto_subscribe_anilist_enabled",
    "auto_subscribe_anilist_limit",
    "auto_subscribe_anilist_min_month",
    "auto_subscribe_anilist_min_vote",
    "auto_subscribe_anilist_min_year",
    "auto_subscribe_anilist_proxy",
    "auto_subscribe_anilist_ranks",
    "auto_subscribe_anilist_test",
    "auto_subscribe_bangumi_enabled",
    "auto_subscribe_bangumi_limit",
    "auto_subscribe_bangumi_min_month",
    "auto_subscribe_bangumi_min_vote",
    "auto_subscribe_bangumi_min_year",
    "auto_subscribe_bangumi_proxy",
    "auto_subscribe_bangumi_test",
    "auto_subscribe_cron",
    "auto_subscribe_douban_enabled",
    "auto_subscribe_douban_limit",
    "auto_subscribe_douban_min_month",
    "auto_subscribe_douban_min_vote",
    "auto_subscribe_douban_min_year",
    "auto_subscribe_douban_proxy",
    "auto_subscribe_douban_ranks",
    "auto_subscribe_douban_test",
    "auto_subscribe_enabled",
    "auto_subscribe_maoyan_base_url",
    "auto_subscribe_maoyan_enabled",
    "auto_subscribe_maoyan_limit",
    "auto_subscribe_maoyan_min_month",
    "auto_subscribe_maoyan_min_vote",
    "auto_subscribe_maoyan_min_year",
    "auto_subscribe_maoyan_movie_box",
    "auto_subscribe_maoyan_proxy",
    "auto_subscribe_maoyan_test",
    "auto_subscribe_maoyan_web_platform_map",
    "auto_subscribe_media_types",
    "auto_subscribe_mikan_base_urls",
    "auto_subscribe_mikan_enabled",
    "auto_subscribe_mikan_limit",
    "auto_subscribe_mikan_min_month",
    "auto_subscribe_mikan_min_vote",
    "auto_subscribe_mikan_min_year",
    "auto_subscribe_mikan_proxy",
    "auto_subscribe_mikan_resolve_bangumi_id",
    "auto_subscribe_mikan_season",
    "auto_subscribe_mikan_test",
    "auto_subscribe_mikan_year",
    "auto_subscribe_netflix_base_url",
    "auto_subscribe_netflix_country_selections",
    "auto_subscribe_netflix_enabled",
    "auto_subscribe_netflix_global",
    "auto_subscribe_netflix_global_dataset",
    "auto_subscribe_netflix_global_media_types",
    "auto_subscribe_netflix_limit",
    "auto_subscribe_netflix_max_workers",
    "auto_subscribe_netflix_min_month",
    "auto_subscribe_netflix_min_vote",
    "auto_subscribe_netflix_min_year",
    "auto_subscribe_netflix_proxy",
    "auto_subscribe_netflix_rich_metadata",
    "auto_subscribe_netflix_test",
    "auto_subscribe_netflix_use_cache",
    "auto_subscribe_notify",
    "auto_subscribe_onlyonce",
    "auto_subscribe_proxy",
    "auto_subscribe_proxy_password",
    "auto_subscribe_proxy_username",
    "auto_subscribe_skip_history",
    "auto_subscribe_skip_library",
    "auto_subscribe_skip_season_zero",
    "auto_subscribe_skip_subscribed",
    "auto_subscribe_tmdb_enabled",
    "auto_subscribe_tmdb_limit",
    "auto_subscribe_tmdb_min_month",
    "auto_subscribe_tmdb_min_vote",
    "auto_subscribe_tmdb_min_year",
    "auto_subscribe_tmdb_proxy",
    "auto_subscribe_tmdb_ranks",
    "auto_subscribe_tmdb_test",
    "auto_subscribe_username",
    "batch_interval",
    "batch_size",
    "block_end_time",
    "block_start_time",
    "block_system_subscribe",
    "checkin_auto_retry",
    "checkin_cron",
    "checkin_retry_count",
    "checkin_timeline",
    "cloud_drive",
    "cookies",
    "cron",
    "cross_season_path_guard",
    "cross_transfer_aria2_connections",
    "cross_transfer_aria2_disk_cache",
    "cross_transfer_aria2_enabled",
    "cross_transfer_aria2_max_concurrent",
    "cross_transfer_aria2_min_split_size",
    "cross_transfer_backpressure_threshold",
    "cross_transfer_cleanup_residue",
    "cross_transfer_daily_upload_limit_gb",
    "cross_transfer_direct_stream",
    "cross_transfer_download_path",
    "cross_transfer_download_threads",
    "cross_transfer_enabled",
    "cross_transfer_info",
    "cross_transfer_max_concurrent",
    "cross_transfer_media_types",
    "cross_transfer_rapid_miss_action",
    "cross_transfer_real_name_retention_hours",
    "cross_transfer_residue_cleanup",
    "cross_transfer_upload_breaker_cooldown_seconds",
    "cross_transfer_upload_breaker_threshold",
    "cross_transfer_upload_concurrency",
    "cross_transfer_upload_partsize_mb",
    "cross_transfer_upload_proxy",
    "cross_transfer_upload_proxy_password",
    "cross_transfer_upload_proxy_username",
    "diagnostic_export",
    "direct_transfer_enabled",
    "doctor_run",
    "drive_test",
    "emby_mediainfo_enabled",
    "emby_proxy_allowed_clients",
    "emby_proxy_enabled",
    "emby_proxy_port",
    "emby_proxy_upstream",
    "enable_cloud_upgrade",
    "enable_pt_upgrade",
    "enabled",
    "episode_dedup_enabled",
    "exclude_subscribes",
    "gopeed_connections",
    "gopeed_download_path",
    "gopeed_enabled",
    "gopeed_max_concurrent_tasks",
    "gopeed_residue_cleanup",
    "gopeed_token",
    "gopeed_url",
    "image_scrape_enabled",
    "include_subscribes",
    "local_resource_path",
    "log_level",
    "magnet_metadata_url_template",
    "media_exists_guard_enabled",
    "media_library_webhook_help",
    "media_library_webhook_urls",
    "media_server_ignore_paths",
    "media_server_path_mappings",
    "media_server_refresh_delay",
    "media_server_refresh_enabled",
    "media_servers",
    "mp_base_url",
    "mp_organize_after_share_save",
    "nfo_scrape_enabled",
    "notification_type",
    "notify",
    "notify_template_checkin",
    "notify_template_delete",
    "notify_template_upgrade",
    "offline_timeout",
    "organize_after_upload",
    "organize_conflict_policy",
    "organize_enabled",
    "organize_include_subtitles",
    "organize_max_depth",
    "organize_max_files",
    "organize_schedule_auto_execute",
    "organize_schedule_enabled",
    "organize_schedule_interval_hours",
    "organize_schedule_notify",
    "organize_staging_cleanup",
    "organize_staging_path",
    "organize_subtitles",
    "p115_media_path",
    "p115_transfer_path",
    "period_episode_rules",
    "platform_deep_delete_enabled",
    "platform_deep_delete_title_keywords",
    "platform_download_policy",
    "platform_download_strategy",
    "platform_media_sync_enabled",
    "platform_transfer_history_enabled",
    "prefer_template_named_version",
    "quality_min_gain_mb",
    "quality_min_gain_percent",
    "resource_type_order",
    "search_cache_enabled",
    "search_cache_ttl_minutes",
    "search_circuit_breaker_cooldown",
    "search_circuit_breaker_enabled",
    "search_circuit_breaker_threshold",
    "search_concurrency",
    "search_proxy",
    "search_proxy_password",
    "search_proxy_username",
    "search_source_timeout",
    "self_heal_interval",
    "show_sidebar_nav",
    "skip_other_season_dirs",
    "storage_module",
    "strm2_cleanup_confirm_mode",
    "strm2_emby_mediainfo_enabled",
    "strm2_enabled",
    "strm2_full_batch_num",
    "strm2_full_cron",
    "strm2_increment_cron",
    "strm2_increment_enabled",
    "strm2_media_server_refresh_delay",
    "strm2_media_server_refresh_enabled",
    "strm2_min_file_size",
    "strm2_mirror_root",
    "strm2_overwrite_mode",
    "strm2_pan_media_root",
    "strm2_remove_unless_dir",
    "strm2_remove_unless_file",
    "strm2_remove_unless_max_threshold",
    "strm2_remove_unless_stable_threshold",
    "strm2_remove_unless_strm",
    "strm2_writer_buffer",
    "strm_base_url",
    "strm_full_scan_enabled",
    "strm_full_scan_now",
    "strm_full_scan_overwrite_mode",
    "strm_full_sync_cleanup_confirm_mode",
    "strm_full_sync_paths",
    "strm_full_sync_remove_unless_dir",
    "strm_full_sync_remove_unless_file",
    "strm_full_sync_remove_unless_max_threshold",
    "strm_full_sync_remove_unless_stable_threshold",
    "strm_full_sync_remove_unless_strm",
    "strm_generate_blacklist",
    "strm_generate_enabled",
    "strm_increment_budget",
    "strm_increment_enabled",
    "strm_increment_minutes",
    "strm_increment_sync_paths",
    "strm_increment_sync_remove_unless_dir",
    "strm_increment_sync_remove_unless_file",
    "strm_increment_sync_remove_unless_max_threshold",
    "strm_increment_sync_remove_unless_stable_threshold",
    "strm_increment_sync_remove_unless_strm",
    "strm_url_template",
    "subscribe_all_missing_seasons",
    "subscribe_filter_mode",
    "subscribe_season_limit",
    "subscribe_skip_season_zero",
    "subscription_concurrency",
    "subtitle_extensions",
    "subtitle_traditional_to_simplified",
    "takeover_new_subscribes",
    "tg_api_hash",
    "tg_api_id",
    "tg_monitor_enabled",
    "tg_monitor_interval_minutes",
    "tg_monitor_max_items",
    "tg_quality_codec_order",
    "tg_quality_hdr_order",
    "tg_quality_preference_enabled",
    "tg_quality_preferred_groups",
    "tg_quality_resolution_order",
    "tg_session",
    "timeout_default_connect",
    "timeout_default_pool",
    "timeout_default_read",
    "timeout_default_write",
    "timeout_enabled",
    "timeout_slow_connect",
    "timeout_slow_pool",
    "timeout_slow_read",
    "timeout_slow_write",
    "title_subscribe_enabled",
    "transfer_risk_cooldown",
    "transfer_task_batch_size",
    "type_folder_enabled",
    "type_folder_info",
    "type_folder_movie",
    "type_folder_tv",
    "upgrade_episode_limit",
    "upgrade_mode",
    "upgrade_subscribe_ids",
    "upload_429_backoff_base_delay",
    "upload_429_backoff_factor",
    "upload_429_backoff_max_delay",
    "upload_engine",
    "upload_rate_limit",
    "upload_resume_enabled",
    "upload_verify_enabled",
    "upload_verify_retries",
    "verify_landed_enabled",
    "video_extensions",
    "webhook_enabled",
    "webhook_method",
    "webhook_timeout",
    "webhook_url",
]
TASK_COUNTS = {
    # 3.8.0：232 − 11 漏斗键 + 驱动静态 30 = 251。
    # 3.9.7 P1：总数 253→262（去重 253→258；跨组复用 4 键不变）——
    # 基础 7→10、订阅同步 149→139、网盘管理 47→39、其他 15→26、
    # 系统 9→22（见 tests/test_config_regroup_1_29_5.py 的 TASK_COUNTS 注释）。
    # Gopeed 第 1 步（2026-12-08）：订阅同步 139→140（+gopeed_enabled）。
    "basic": 10,
    "subscribe-sync": 146,
    "drive-mgmt": 39,
    "strm-gen": 59,  # dev.19：+13（目录对 3 + 清理 10）
    "other": 26,
    "system": 22,
}

COMMON_FIELD_KEYS = [
    "enabled",
    "cloud_drive",
    "cron",
    "platform_download_policy",
    "cross_transfer_enabled",
    # 3.8.0：漏斗已删，常用键改为定时整理开关 + 间隔（仍是 19 项）。
    "organize_schedule_enabled",
    "organize_schedule_interval_hours",
    "enable_cloud_upgrade",
    "tg_monitor_enabled",
    "strm_generate_enabled",
    "notify",
    "auto_subscribe_enabled",
    "media_server_refresh_enabled",
    "emby_proxy_enabled",
    "search_concurrency",
    # #46：20→19（每日上传上限随 transfer.js 去重改到网盘驱动页动态 schema，不再进常用）。
    "transfer_risk_cooldown",
    "upgrade_episode_limit",
    "checkin_auto_retry",
    "batch_size",
]


def _read(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def _template(path):
    """只取 <template> 部分：注释里提到的旧类名不算残留。"""
    source = _read(path)
    return source.split("<script", 1)[0]


class TestNoSelfStyledClasses(unittest.TestCase):
    def test_no_csx_classes_in_settings_templates(self):
        # 3.8.1：设置模板按 115STRM 复刻原型合法使用主题类名（见
        # test_csx_channels_upstream_3_5_2.ALLOWED_RESIDUE），白名单
        # 之外的自研类名仍不得出现；模板类名集合按实测值钉死。
        expected = {
            CONFIG_VUE: {"csx-prototype", "csx-scope"},
            SIDEBAR_VUE: {"csx-nav"},
            SECTION_VUE: {"csx-prototype"},
        }
        for path, allowed in expected.items():
            template = _template(path)
            found = set(re.findall(r"csx-[a-z][a-z-]*", template))
            self.assertEqual(
                found,
                allowed,
                f"{os.path.basename(path)} 模板主题类名超出白名单：{found - allowed}",
            )

    def test_glass_rules_in_settings_files(self):
        # 3.9.8：毛玻璃是复刻原型的刻意设计，不再禁——Config.vue 的
        # .config-shell（blur 22px saturate 170%）仍在；底部 Dock
        # 改原型 .dock，玻璃在原型 CSS 里（blur 18px saturate 160%）；
        # 侧栏与字段区的玻璃在主题里，本文件不得自带。
        config = _read(CONFIG_VUE)
        self.assertIn("backdrop-filter: blur(22px) saturate(170%)", config)
        proto = _read(PROTO_CSS)
        self.assertIn("backdrop-filter:blur(18px) saturate(160%)", proto, "原型 .dock 应有毛玻璃")
        for path in (SIDEBAR_VUE, SECTION_VUE):
            source = _read(path)
            self.assertNotIn(
                "backdrop-filter", source, f"{os.path.basename(path)} 不得自带毛玻璃规则（玻璃在主题里）"
            )
            self.assertNotIn(
                'data-theme="transparent"', source,
                f"{os.path.basename(path)} 仍有透明主题特判",
            )

    def test_no_gradient_save_button_or_active_pill(self):
        config = _read(CONFIG_VUE)
        self.assertNotIn("#7c4dff", config, "保存按钮紫渐变还在")
        self.assertNotIn("linear-gradient(135deg", config, "保存按钮渐变还在")
        self.assertNotIn("translateY(-2px)", config, "保存按钮上浮 hover 还在")
        self.assertNotIn("translateY(-0.5px)", config, "顶栏按钮上浮还在")
        sidebar = _read(SIDEBAR_VUE)
        self.assertNotIn(
            "linear-gradient(90deg", sidebar, "激活导航渐变胶囊还在"
        )
        self.assertNotIn("0 0 5px rgba(var(--v-theme-primary)", sidebar)


class TestNativeVuetifyReplacements(unittest.TestCase):
    def test_dirty_badge_is_csx_badge(self):
        # 3.9.8：脏态徽标改原型 .badge（琥珀“有未保存修改”/蓝
        # “已同步”），不再是 Vuetify v-chip；还原更改仍在顶栏，dirty 才显示。
        template = _template(CONFIG_VUE)
        self.assertNotIn("<v-chip", template, "3.9.8 设置顶栏徽标不再用 v-chip")
        self.assertIn(":class=\"['badge', isDirty ? 'amber' : 'blue']\"", template)
        self.assertIn("有未保存修改", template)
        self.assertIn("已同步", template)
        self.assertIn('@click="restoreConfig"', template, "脏态才显示的还原更改没了")

    def test_count_badges_are_v_chip(self):
        # 3.9.8：侧栏计数改原型 .nav-count（span 徽标，就绪门控），
        # 不再用 Vuetify v-chip；basic 显示“开/关”，其余显示“N 开”。
        template = _template(SIDEBAR_VUE)
        self.assertNotIn("<v-chip", template, "3.9.8 侧栏计数不再用 v-chip")
        self.assertIn('class="nav-count"', template)
        self.assertIn("sectionCountsReady[section.value]", template)
        self.assertIn("sectionBadge(section)", template)

    def test_footer_and_save_button_are_plain(self):
        # 3.9.8：底部 Dock 是原型 <footer class="dock">，保存按钮是
        # 原型 .btn primary（#btn-save，全页唯一保存入口）。
        template = _template(CONFIG_VUE)
        self.assertIn('<footer class="dock">', template)
        self.assertIn("保存配置", template)
        self.assertIn('@click="save"', template)
        self.assertIn('id="btn-save"', template)
        self.assertIn('class="btn primary"', template)


class TestSettingsBehaviourKept(unittest.TestCase):
    def test_search_shortcuts_and_dirty_wiring(self):
        config = _read(CONFIG_VUE)
        # 3.7.5：搜索框按 115STRM 截图移到侧栏顶部，与 Config.vue 共用 searchQuery。
        self.assertIn(':search-query="searchQuery"', config)
        self.assertIn("handleConfigShortcuts", config)
        self.assertIn("event.metaKey || event.ctrlKey", config)
        self.assertIn('key === "s"', config)
        self.assertIn("void save()", config)
        self.assertIn("const isDirty = computed(", config)
        self.assertIn("function restoreConfig()", config)

    def test_common_19_keys_unchanged(self):
        config = _read(CONFIG_VUE)
        keys_block = re.search(
            r"const COMMON_FIELD_KEYS = Object\.freeze\(\[(.*?)\]\)",
            config,
            re.S,
        )
        self.assertIsNotNone(keys_block, "缺少 COMMON_FIELD_KEYS")
        found = re.findall(r'"([a-z_]+)"', keys_block.group(1))
        self.assertEqual(found, COMMON_FIELD_KEYS)


def _run_node(script):
    """跑一段 node 脚本，返回其最后一行 stdout 解析后的 JSON。"""
    with tempfile.NamedTemporaryFile(
        "w", suffix=".mjs", delete=False, encoding="utf-8"
    ) as tmp:
        tmp.write(script)
        tmp_path = tmp.name
    try:
        result = subprocess.run(
            ["node", tmp_path],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=60,
        )
    finally:
        os.unlink(tmp_path)
    if result.returncode != 0:
        raise AssertionError(f"node 脚本失败：{result.stderr}")
    return json.loads(result.stdout.strip().splitlines()[-1])


def _sections_script(extra):
    return (
        "import {createConfigSections} from %r;\n"
        "const options = new Proxy({cloud_drive: \"\"}, "
        "{ get: (t, k) => (k in t ? t[k] : []) });\n"
        "const sections = createConfigSections(options, {});\n"
        + extra
    ) % (FIELDS_JS,)


@unittest.skipIf(shutil.which("node") is None, "node 不可用")
class TestSettingsZeroLoss(unittest.TestCase):
    def test_counts_keys_and_advanced_unchanged(self):
        data = _run_node(
            _sections_script(
                "const allKeys = sections.flatMap((s) => (s.groups || [])"
                ".flatMap((g) => (g.fields || []).map((f) => f.key))).filter(Boolean);\n"
                "const advanced = sections.flatMap((s) => (s.groups || [])"
                ".flatMap((g) => (g.fields || []).filter((f) => f.advanced).map((f) => f.key)));\n"
                "console.log(JSON.stringify({\n"
                "  counts: Object.fromEntries(sections.map((s) => [s.value, "
                "(s.groups || []).flatMap((g) => g.fields || []).length])),\n"
                "  totalKeys: allKeys.length,\n"
                "  uniqueKeys: new Set(allKeys).size,\n"
                "  sortedKeys: [...new Set(allKeys)].sort(),\n"
                "  advancedCount: advanced.length,\n"
                "}));\n"
            )
        )
        self.assertEqual(data["counts"], TASK_COUNTS)
        # Gopeed 第 1 步（2026-12-08）：+gopeed_enabled，总数 262→263，去重 258→259。
        # dev.19：+13，总数 265→278，去重 261→274。
        self.assertEqual(data["totalKeys"], 302)
        self.assertEqual(data["uniqueKeys"], 298)
        self.assertEqual(data["sortedKeys"], BASELINE_KEYS)
        # 3.8.0：36 + 驱动静态 30 = 66（见 settings_tidy 测试同口径）。
        # 3.9.7 P1：67→71——账号凭证 2 键与直链与 STRM 2 键跨组复用，
        # advanced 各多计一次。
        # dev.19：+13，strm 高级字段 9→22，71→84。
        self.assertEqual(data["advancedCount"], 104)


if __name__ == "__main__":
    unittest.main()
