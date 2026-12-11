"""插件启动时自动配置 MoviePilot 目录监控（助手 X v2.4.0）。

真机踩坑：MP ``POST /api/v1/system/setting``（SystemConfigKey.Directories）
的 body 必须是 **裸数组**，不能包 ``{"value": [...]}``——包了写入不生效。
只改 name 含「下载剧集」/「下载电影」的条目：``download_path`` 改为
``/downloads/ready/``，``monitor_type`` 设为 ``monitor``；只在值与期望不同
才写，写前记日志（令牌绝不写日志）。

关闭 ``mp_monitor_setup`` 时本模块不自动恢复原状：用户可自行把这两个条目
的 ``download_path`` 改回 ``/downloads/``、``monitor_type`` 改回 ``manual``。
"""

from __future__ import annotations

import json
import logging
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable, Dict, List, Optional, Tuple

try:
    from app.sdk.logging import logger
except ImportError:
    try:
        from app.log import logger
    except ImportError:
        logger = logging.getLogger(__name__)

from .mp_organize import DEFAULT_MP_API_BASE, _api_token, _mp_api_base

__all__ = [
    "READY_DOWNLOAD_PATH",
    "MONITOR_TARGETS",
    "prepare_monitor_directories",
    "setup_mp_monitor",
]

#: 中转目录在 MP 侧配置的路径（末尾斜杠与 MP 目录条目既有风格一致）。
READY_DOWNLOAD_PATH = "/downloads/ready/"
#: 需要自动配置的 MP 目录条目名关键字 → 期望值。
MONITOR_TARGETS: Tuple[Tuple[str, str], ...] = (
    ("下载剧集", READY_DOWNLOAD_PATH),
    ("下载电影", READY_DOWNLOAD_PATH),
)


def _name_of(entry: Any) -> str:
    return str(entry.get("name") or "") if isinstance(entry, dict) else ""


def prepare_monitor_directories(
    directories: Any,
    targets: Tuple[Tuple[str, str], ...] = MONITOR_TARGETS,
) -> Tuple[List[Dict[str, Any]], bool]:
    """在本地目录列表副本上应用期望值，返回 ``(新列表, 是否有变更)``。

    找不到目标条目时只记 warning，不新增（MP 目录条目由用户先行创建）；
    非字典项原样保留。幂等：重复调用第二次 ``changed=False``。
    """
    original = [dict(item) for item in (directories or []) if isinstance(item, dict)]
    entries: List[Dict[str, Any]] = [
        dict(item) for item in original
    ]
    changed = False
    for keyword, expected_path in targets:
        matched = [
            item for item in entries
            if isinstance(item, dict) and keyword in _name_of(item)
        ]
        if not matched:
            logger.warning(f"MP 目录监控自动配置：未找到含「{keyword}」的目录条目，跳过")
            continue
        for entry in matched:
            name = _name_of(entry)
            if (str(entry.get("download_path") or "") != expected_path
                    or str(entry.get("monitor_type") or "") != "monitor"):
                logger.info(
                    f"MP 目录监控自动配置：{name} "
                    f"download_path→{expected_path} monitor_type→monitor"
                )
                entry["download_path"] = expected_path
                entry["monitor_type"] = "monitor"
                changed = True
    # 非字典项过滤掉（MP Directories 配置理应全是字典），保持写入体干净。
    clean = [item for item in entries if isinstance(item, dict)]
    return clean, changed and clean != original



def _read_directories(base: str, token: str) -> List[Dict[str, Any]]:
    """GET MP 系统配置，取 Fields.Directories 对应的目录列表。"""
    url = f"{base}/api/v1/system/config"
    request = urllib.request.Request(url, headers={"X-API-KEY": token})
    with urllib.request.urlopen(request, timeout=10) as response:
        payload = json.loads(response.read().decode("utf-8"))
    if not isinstance(payload, dict):
        return []
    data = payload.get("data")
    if not isinstance(data, dict):
        return []
    # MP 配置返回形态通常是 dict[config_key] = {"value": ...}；
    # 同时兼容已经展开的裸列表与不同 key 大小写。
    for key in ("Directories", "directories", "directory", "Directory"):
        raw = data.get(key)
        if isinstance(raw, dict):
            raw = raw.get("value")
        if isinstance(raw, list):
            return [item for item in raw if isinstance(item, dict)]
    for value in data.values():
        if isinstance(value, dict) and isinstance(value.get("value"), list):
            candidate = [item for item in value["value"] if isinstance(item, dict)]
            if candidate and any(
                keyword in _name_of(item)
                for keyword, _ in MONITOR_TARGETS
                for item in candidate
            ):
                return candidate
    return []


def _write_directories(
    base: str, token: str, directories: List[Dict[str, Any]]
) -> None:
    """POST MP 系统设置（SystemConfigKey.Directories，body 为**裸数组**）。"""
    body = json.dumps(directories, ensure_ascii=False).encode("utf-8")
    # MP v3 设置端点：POST /api/v1/system/setting/{key}，
    # body 直接是设置值（裸数组），不能包 {"value": [...]}。
    url = f"{base}/api/v1/system/setting/Directories"
    request = urllib.request.Request(
        url, data=body, headers={"X-API-KEY": token, "Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=10) as response:
        response.read()


def setup_mp_monitor(
    plugin: Any = None,
    *,
    base_url: str = "",
    token: str = "",
    read_fn: Optional[Callable[[str, str], List[Dict[str, Any]]]] = None,
    write_fn: Optional[Callable[[str, str, List[Dict[str, Any]]], None]] = None,
) -> Tuple[bool, str]:
    """把 MP「下载剧集/下载电影」目录条指向中转目录并设为 monitor。

    :return: ``(changed, message)``。失败只记日志并返回 False，绝不阻断插件启动。
    """
    base = str(base_url or _mp_api_base()).rstrip("/") or DEFAULT_MP_API_BASE
    secret = str(token or _api_token() or "")
    if not secret:
        return False, "MP API_TOKEN 不可用，跳过目录监控自动配置"
    reader = read_fn or _read_directories
    writer = write_fn or _write_directories
    try:
        directories = reader(base, secret) or []
    except Exception as error:  # noqa: BLE001 - MP 不可达时静默跳过
        logger.debug(
            f"MP 目录监控自动配置：读取 Directories 失败（{type(error).__name__}），跳过"
        )
        return False, "读取 MP 目录配置失败，跳过"
    updated, changed = prepare_monitor_directories(directories)
    if not changed:
        return False, "目录配置已符合预期"
    try:
        writer(base, secret, updated)
    except Exception as error:  # noqa: BLE001 - 写失败不阻断插件
        logger.warning(
            f"MP 目录监控自动配置：写入 Directories 失败（{type(error).__name__}）"
        )
        return False, "写入 MP 目录配置失败"
    logger.info("MP 目录监控自动配置完成（下载剧集/下载电影 → /downloads/ready/）")
    return True, "已配置"


def ensure_mp_monitor_for_plugin(plugin: Any) -> Tuple[bool, str]:
    """按插件配置 ``mp_monitor_setup`` 决定是否自动配置（init 时调用）。"""
    config = getattr(plugin, "_config", None) or {}
    if not bool(config.get("mp_monitor_setup", True)):
        return False, "已关闭自动配置"
    return setup_mp_monitor(plugin=plugin)
