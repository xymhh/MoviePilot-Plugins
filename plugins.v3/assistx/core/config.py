"""《助手 X》默认配置与配置键白名单。

只保留搜索与下载相关的最小配置集合；所有配置键均带 MP 前缀
``zhushoux_``，由插件配置存储负责持久化。
"""

from __future__ import annotations

from typing import Any, Dict, List

# 插件配置存储前缀（MP 会带给 init_plugin 的 config 已经是去掉前缀的键）
CONFIG_PREFIX = "zhushoux_"

# PanSou API 的 cloud_types 键与展示名（顺序即前端选项顺序）。
# 注意移动云盘在接口侧是 ``mobile``，不是内部 yun139。
PANSOU_CLOUD_TYPES: List[Dict[str, str]] = [
    {"title": "夸克网盘", "value": "quark"},
    {"title": "115网盘", "value": "115"},
    {"title": "阿里云盘", "value": "aliyun"},
    {"title": "天翼云盘", "value": "tianyi"},
    {"title": "移动云盘", "value": "mobile"},
    {"title": "123云盘", "value": "123"},
    {"title": "光鸭网盘", "value": "guangya"},
    {"title": "磁力", "value": "magnet"},
    {"title": "电驴", "value": "ed2k"},
]

# 列表型配置：宿主/前端可能传字符串或逗号分隔文本，统一成去重的字符串列表
LIST_KEYS = ("pansou_plugins", "pansou_channels", "pansou_cloud_types")

# 默认配置：与盘搜/Gopeed 客户端构造参数一一对应
DEFAULT_CONFIG: Dict[str, Any] = {
    "enabled": True,
    # 盘搜
    "pansou_url": "https://so.252035.xyz/",
    "pansou_auth_enabled": False,
    "pansou_username": "",
    "pansou_password": "",
    "pansou_timeout": 60,
    "pansou_proxy": "",
    # 盘搜搜索范围（空列表 = 全部）
    "pansou_plugins": [],
    "pansou_channels": [],
    "pansou_cloud_types": [],
    # Gopeed
    "gopeed_url": "http://127.0.0.1:9999",
    "gopeed_token": "",
    # 留空 = 自动跟随 Gopeed 服务端 GET /api/v1/config 的 downloadDir
    "gopeed_download_dir": "",
    "gopeed_max_concurrent": 2,
    # MP 原生搜索接管
    "mp_search_enabled": True,
    "mp_search_secret": "",
    "mp_search_snapshot_ttl_hours": 24,
    "mp_search_result_limit": 20,
    # 合成种子下载基址（空 = 用宿主 APP_DOMAIN/API_DOMAIN 或 127.0.0.1:3000）
    "mp_base_url": "",
    # 拆包取交集 + 按 MP 缺集下载（v2.0.0）
    "pack_enabled": True,
    "pack_use_missing": True,
    "pack_max_shares": 8,
    # 下载完成后由插件提交 MP 原生整理；目录规则和最终命名由 MP 决定。
    "organize_after_download": True,
    "organize_poll_interval_seconds": 30,
    "transfer_ready_dir": "/downloads/ready",
    # 旧版本配置仅保留兼容，不再更改 MP 监控或在整理前改名。
    "mp_monitor_setup": False,
    "standardize_names": False,
    "ffprobe_path": "/usr/local/bin/ffprobe",
    "name_language": "en",
}

# 只落白名单键：init_plugin 收到的配置键可能来自旧版本或被手工篡改，
# 这里严格过滤，避免任意属性覆盖。
CONFIG_WHITELIST = frozenset(DEFAULT_CONFIG)

# 脱敏后仍需在 UI 展示的敏感字段（返回空串占位，不回传真实值）
SECRET_KEYS = frozenset({"pansou_password", "gopeed_token", "mp_search_secret"})

# 布尔键：MP 配置表单/Markdown 表单可能以字符串形式传入
BOOL_KEYS = frozenset({
    "enabled", "pansou_auth_enabled", "mp_search_enabled",
    "pack_enabled", "pack_use_missing", "organize_after_download",
    "standardize_names", "mp_monitor_setup",
})

# 整数键
INT_KEYS = frozenset({
    "pansou_timeout", "gopeed_max_concurrent",
    "mp_search_snapshot_ttl_hours", "mp_search_result_limit",
    "pack_max_shares", "organize_poll_interval_seconds",
})


def _normalize_list(value: Any) -> List[str]:
    """把标量或可迭代配置值转成去重的字符串列表。"""
    if value is None or value == "":
        return []
    if isinstance(value, str):
        values = [value]
    elif isinstance(value, (list, tuple, set, frozenset)):
        values = list(value)
    else:
        values = [value]
    return list(dict.fromkeys(
        str(item).strip() for item in values if str(item or "").strip()
    ))


def coerce_config(key: str, value: Any) -> Any:
    """按字段类型转换配置值。"""
    if key in LIST_KEYS:
        return _normalize_list(value)
    if key in BOOL_KEYS:
        if isinstance(value, str):
            return value.strip().lower() in {"1", "true", "yes", "on"}
        return bool(value)
    if key in INT_KEYS:
        try:
            return int(value)
        except (TypeError, ValueError):
            return DEFAULT_CONFIG[key]
    return value


def normalize_config(config: Dict[str, Any] | None = None) -> Dict[str, Any]:
    """From defaults, merge each supplied whitelist key (legacy full-config path)."""
    result = dict(DEFAULT_CONFIG)
    if isinstance(config, dict):
        for key, value in config.items():
            if key in CONFIG_WHITELIST:
                result[key] = coerce_config(key, value)
    return _finalize_config(result)


def merge_config(base: Dict[str, Any] | None, updates: Dict[str, Any] | None) -> Dict[str, Any]:
    """Merge a *partial* update onto existing config, then coerce and clamp.

    Key presence is authoritative: ``key not in updates`` preserves ``base``
    (never falls back to a default); an empty list clears a LIST_KEY; an empty
    SECRET_KEY means "unchanged" and preserves the stored secret. Values are
    normalized with the same type rules as full config normalization.
    """
    result = dict(DEFAULT_CONFIG)
    if isinstance(base, dict):
        result.update({
            key: value for key, value in base.items()
            if key in CONFIG_WHITELIST and value is not None
        })
    if isinstance(updates, dict):
        for key, value in updates.items():
            if key not in CONFIG_WHITELIST:
                continue
            if key in SECRET_KEYS and not str(value or "").strip():
                continue
            result[key] = coerce_config(key, value)
    return _finalize_config(result)


def _finalize_config(result: Dict[str, Any]) -> Dict[str, Any]:
    """Type and boundary guards shared by full normalization and partial merge."""
    result["pansou_timeout"] = max(5, min(int(result["pansou_timeout"] or 60), 120))
    result["gopeed_max_concurrent"] = max(
        1, min(int(result["gopeed_max_concurrent"] or 2), 20)
    )
    result["mp_search_snapshot_ttl_hours"] = max(
        1, min(int(result["mp_search_snapshot_ttl_hours"] or 24), 720)
    )
    result["mp_search_result_limit"] = max(
        1, min(int(result["mp_search_result_limit"] or 20), 20)
    )
    result["pack_max_shares"] = max(1, min(int(result["pack_max_shares"] or 8), 64))
    result["organize_poll_interval_seconds"] = max(
        5, min(int(result["organize_poll_interval_seconds"] or 30), 3600)
    )
    # 命名语言仅允许 en|original|title，非法值回落默认（防止 API 直接 POST 越界值）。
    if result.get("name_language") not in {"en", "original", "title"}:
        result["name_language"] = DEFAULT_CONFIG["name_language"]
    # ffprobe 路径空串时回落默认（用户误清空也不至于探测必失败）。
    if not str(result.get("ffprobe_path") or "").strip():
        result["ffprobe_path"] = DEFAULT_CONFIG["ffprobe_path"]
    # 中转目录空串时回落默认（避免误配成下载根，导致下载中途被监控误触发）。
    if not str(result.get("transfer_ready_dir") or "").strip():
        result["transfer_ready_dir"] = DEFAULT_CONFIG["transfer_ready_dir"]
    # 列表键与脱敏键的最终类型兜底（merge 时 base 可能来自手写持久化数据）
    for key in LIST_KEYS:
        result[key] = _normalize_list(result.get(key))
    return result


def apply_whitelist(target: Any, config: Dict[str, Any]) -> Dict[str, Any]:
    """将配置按白名单 setattr 到目标对象，返回实际写入的键。

    测试与本插件的 init_plugin 共用同一套白名单逻辑：只有白名单中的键
    会被 setattr，未知键一律忽略。
    """
    applied: Dict[str, Any] = {}
    for key, value in (config or {}).items():
        if key not in CONFIG_WHITELIST:
            continue
        normalized = normalize_value(key, value)
        setattr(target, key, normalized)
        applied[key] = normalized
    return applied


def normalize_value(key: str, value: Any) -> Any:
    """按 key 类型把值归一化（用于白名单写入前）。"""
    if key in LIST_KEYS:
        return _normalize_list(value)
    if key in BOOL_KEYS:
        if isinstance(value, str):
            return value.strip().lower() in {"1", "true", "yes", "on"}
        return bool(value)
    if key in INT_KEYS:
        try:
            return int(value)
        except (TypeError, ValueError):
            return DEFAULT_CONFIG[key]
    return value


def sanitize_config(config: Dict[str, Any] | None = None) -> Dict[str, Any]:
    """返回可安全展示给前端的配置（敏感值不回传，仅给是否配置的标记）。"""
    source = dict(DEFAULT_CONFIG)
    for key, value in (config or {}).items():
        if key in CONFIG_WHITELIST:
            source[key] = value
    safe = {key: value for key, value in source.items() if key not in SECRET_KEYS}
    for key in SECRET_KEYS:
        secret = str(source.get(key) or "").strip()
        safe[key] = ""
        safe[f"has_{key}"] = bool(secret)
    return safe
