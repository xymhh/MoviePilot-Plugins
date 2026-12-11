"""Gopeed 任务 → MoviePilot 下载管理页的投影辅助。

MoviePilot 下载页按系统配置里的下载器名称分标签，本插件登记一个
「Gopeed」下载器条目（见 :meth:`AssistX._ensure_downloader_entry`），
实际任务由插件的 ``list_torrents`` 返回；本模块只负责下载器条目的
增删与任务字段映射，不碰任务执行、不写宿主代码。
"""

from __future__ import annotations

from typing import Any, Dict, List

# 下载管理页的标签名；type 必须与插件类名一致（宿主按 type 匹配服务）。
DOWNLOADER_NAME = "Gopeed"
DOWNLOADER_TYPE = "AssistX"

__all__ = [
    "DOWNLOADER_NAME", "DOWNLOADER_TYPE",
    "ensure_downloader_entry", "remove_downloader_entry",
]


def _make_entry(name: str, type_name: str) -> Dict[str, Any]:
    return {
        "name": name,
        "type": type_name,
        "default": False,
        "config": {},
        "enabled": True,
        "path_mapping": [],
    }


def ensure_downloader_entry(
    items: List[Dict[str, Any]],
    *,
    name: str = DOWNLOADER_NAME,
    type_name: str = DOWNLOADER_TYPE,
) -> List[Dict[str, Any]]:
    """登记（或启用）本插件的下载器条目，返回新列表。

    已存在同名条目时只把 ``enabled`` 置 True，其余字段原样保留，
    不覆盖用户在该条目上的自定义配置。
    """
    entries = [dict(item) for item in items if isinstance(item, dict)]
    existing = next((item for item in entries if item.get("name") == name), None)
    if existing is not None:
        existing["enabled"] = True
        return entries
    entries.append(_make_entry(name, type_name))
    return entries


def remove_downloader_entry(
    items: List[Dict[str, Any]],
    *,
    name: str = DOWNLOADER_NAME,
    type_name: str = DOWNLOADER_TYPE,
) -> List[Dict[str, Any]]:
    """按名称 + type 双重匹配移除本插件的下载器条目，返回新列表。"""
    return [
        dict(item)
        for item in items
        if isinstance(item, dict)
        and not (item.get("name") == name and item.get("type") == type_name)
    ]
