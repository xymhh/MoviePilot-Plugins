"""搜索接口的纯数据操作（P2 第 1 步从 core/api/search.py 抽出）。

这里只做“拿数据、算结果”：结果整形、测试候选均衡、代理探针。
不碰 MoviePilot 的 chain、配置、网盘注册表——那些留在接口层
core/api/search.py；本模块的入参全部是普通 dict / 标量。
"""

import ipaddress
import re
import time
from typing import Any, Dict, List, Tuple
from urllib.parse import urlparse

from app.log import logger
from app.utils.string import StringUtils

from ..utils.http_client import (
    build_proxy_url,
    normalize_proxies,
    request_error_summary,
    requests,
    validate_proxy_address,
)
from .magnet import parse_size_str
from .matching import extract_resource_tags
from .types import (
    PREVIEW_RESOURCE_TYPES,
    RESOURCE_TYPE_PRIORITY,
    SUPPORTED_RESOURCE_TYPES,
    normalize_resource_type,
    resource_type_from_url,
    resource_type_name,
)

_PROXY_TEST_URL = "https://www.cloudflare.com/cdn-cgi/trace"


def display_size(item: Dict[str, Any]) -> Any:
    """把候选资源的大小转成展示文本（原 SearchApi._display_size）。"""
    human = str(item.get("size_human") or "").strip()
    if human:
        return human
    value = item.get("size")
    if not isinstance(value, (int, float)) or value <= 0:
        return value or 0
    return StringUtils.format_size(int(value))


def sort_size_value(value: Any) -> float:
    """将候选资源大小转换为稳定的排序值，兼容数值与带单位文本。"""
    if isinstance(value, (int, float)):
        return max(0.0, float(value))
    return float(parse_size_str(value))


def display_tags(item: Dict[str, Any]) -> List[str]:
    """从候选资源里抽展示用标签（原 SearchApi._display_tags）。"""
    raw_tags = item.get("tags")
    tag_candidates: List[str] = []
    if isinstance(raw_tags, (list, tuple, set)):
        tag_candidates.extend(str(x).strip() for x in raw_tags if x)
    elif isinstance(raw_tags, str) and raw_tags.strip():
        tag_candidates.append(raw_tags.strip())

    for key in (
        "resolution", "quality", "source_type", "codec",
        "audio_codec", "hdr_type", "subtitle",
    ):
        val = item.get(key)
        if isinstance(val, (list, tuple, set)):
            tag_candidates.extend(str(x).strip() for x in val if x)
        elif isinstance(val, str) and val.strip():
            tag_candidates.append(val.strip())

    title = str(item.get("title") or item.get("name") or "").strip()
    return extract_resource_tags(title, tag_candidates)


def preview_file(item: Any) -> Dict[str, Any]:
    """把预览到的文件条目统一成 {id, name, size, is_dir, can_enter}。"""
    if not isinstance(item, dict):
        item = getattr(item, "__dict__", {}) or {}
    name = next((str(item.get(key) or "").strip() for key in
                 ("name", "path", "file_name", "filename", "fileName")
                 if item.get(key)), "")
    size = next((item.get(key) for key in
                 ("size", "file_size", "fileSize")
                 if item.get(key) is not None), 0)
    is_dir = bool(item.get("is_dir") or item.get("is_folder")
                  or item.get("isDirectory") or item.get("type") == "folder")
    file_id = next((str(item.get(key) or "").strip() for key in
                    ("id", "file_id", "fileId", "fid", "cid")
                    if item.get(key) is not None), "")
    return {
        "id": file_id,
        "name": name or "未命名文件",
        "size": size or 0,
        "is_dir": is_dir,
        "can_enter": bool(is_dir and file_id),
    }


def preview_error_message(error: Exception) -> str:
    """优先返回第三方异常携带的结构化错误信息。"""
    for value in reversed(getattr(error, "args", ())):
        if not isinstance(value, dict):
            continue
        message = value.get("message") or value.get("msg") or value.get("error")
        if message:
            return str(message)
    return str(error) or error.__class__.__name__


def balance_test_results(
        results: Any, limit: int
) -> List[Dict[str, Any]]:
    """按资源类型轮询选取测试候选，避免单一类型占满展示额度。"""
    groups: Dict[str, List[Dict[str, Any]]] = {}
    for item in results or []:
        if not isinstance(item, dict):
            continue
        resource_type = str(
            item.get("resource_type") or item.get("pan_type") or "unknown"
        ).strip().lower() or "unknown"
        groups.setdefault(resource_type, []).append(item)
    target = max(1, int(limit or 20))
    offsets = {resource_type: 0 for resource_type in groups}
    balanced = []
    while groups and len(balanced) < target:
        for resource_type in list(groups):
            rows = groups[resource_type]
            offset = offsets[resource_type]
            balanced.append(rows[offset])
            offset += 1
            offsets[resource_type] = offset
            if offset >= len(rows):
                groups.pop(resource_type)
                offsets.pop(resource_type, None)
            if len(balanced) >= target:
                break
    return balanced


def shape_test_search_items(
        results: Any,
        source: str,
        source_names: Dict[str, str],
        display_limit: int,
) -> Tuple[List[Dict[str, Any]], Dict[str, int], int, int]:
    """整形单渠道测试搜索的候选：过滤支持类型、轮询均衡、拼展示字段。

    返回 (items, resource_type_counts, total_result_count, displayed_result_count)。
    """
    supported_results = []
    for result in results or []:
        if not isinstance(result, dict):
            continue
        resource_type = normalize_resource_type(
            result.get("resource_type") or result.get("pan_type") or ""
        )
        if resource_type not in SUPPORTED_RESOURCE_TYPES:
            continue
        if result.get("resource_type") != resource_type:
            result = {**result, "resource_type": resource_type}
        supported_results.append(result)
    results = supported_results
    total_result_count = len(results)
    results = balance_test_results(results, display_limit)
    displayed_result_count = len(results or [])
    items = []
    resource_type_counts: Dict[str, int] = {}

    for item in (results or [])[:display_limit]:
        source_url = ""
        for value in (item.get("source_url"), item.get("media_page_url")):
            candidate = str(value or "").strip()
            parsed = urlparse(candidate)
            if (parsed.scheme in {"http", "https"} and parsed.netloc
                    and (parsed.path.rstrip("/") or parsed.query)):
                source_url = candidate
                break
        resource_type = str(
            item.get("resource_type") or item.get("pan_type") or "unknown"
        ).strip().lower()
        try:
            unlock_points = max(0, int(item.get("unlock_points") or 0))
        except (TypeError, ValueError):
            unlock_points = 0
        provider_data = dict(item.get("provider_data") or {})
        items.append({
            "title": str(item.get("title") or "未命名资源"),
            "source": str(item.get("source") or source),
            "source_name": source_names.get(
                str(item.get("source") or source), source_names[source]
            ),
            "resource_type": resource_type,
            "resource_type_name": resource_type_name(
                resource_type, resource_type.upper() or "未知"
            ),
            "size": display_size(item),
            "size_bytes": item.get("size") or 0,
            "tags": display_tags(item),
            "description": str(item.get("description") or "").strip(),
            "source_url": source_url,
            "url": str(
                item.get("url") or item.get("share_url")
                or ""
            ).strip(),
            "resource_ref": str(item.get("resource_ref") or "").strip(),
            "provider_data": provider_data,
            "media_page_url": str(item.get("media_page_url") or "").strip(),
            "unlock_points": unlock_points,
            "need_unlock": bool(item.get("need_unlock")),
            "need_access": bool(item.get("need_access")),
            "is_unlocked": bool(item.get("is_unlocked")),
            "is_free": bool(item.get("is_free")),
            "target_season": item.get("target_season"),
            "target_episodes": item.get("target_episodes") or [],
            "preview_episodes": item.get("preview_episodes") or {},
            "pending_resolution": bool(item.get("pending_resolution")),
            "can_preview": resource_type in PREVIEW_RESOURCE_TYPES,
            "fansub": str(item.get("fansub") or "").strip(),
        })
        resource_type_counts[resource_type] = (
                resource_type_counts.get(resource_type, 0) + 1
        )
    return items, resource_type_counts, total_result_count, displayed_result_count


def shape_resource_search_items(
        source_results: Any,
        allowed_resource_types: Any,
        source_display_names: Dict[str, str],
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """整形网盘资源详情页的多渠道检索结果：归一化、排序、按类型统计。

    返回 (all_items, resource_types_list)。
    """
    all_items = []
    resource_type_counts: Dict[str, int] = {}
    for src, items in (source_results or {}).items():
        src_items_count = len(items) if isinstance(items, list) else 0
        logger.debug(
            f"📡 [网盘资源嗅探] 渠道 [{source_display_names.get(src, src)}] 返回 {src_items_count} 条候选资源")
        for item in items or []:
            if not isinstance(item, dict):
                continue
            url = str(item.get("url") or item.get("share_url") or "").strip()
            raw_type = item.get("resource_type") or item.get("pan_type")
            r_type = resource_type_from_url(url) or normalize_resource_type(raw_type)
            # 资源页与订阅搜索同口径：只保留「资源类型优先级」里勾选的类型，
            # 未配置该字段时退回全部支持类型。
            if r_type not in allowed_resource_types:
                continue

            item_copy = dict(item)
            item_copy["source"] = src
            item_copy["source_name"] = source_display_names.get(src, src)
            try:
                cost_points = max(0, int(item.get("unlock_points") or 0))
            except (TypeError, ValueError):
                cost_points = 0
            item_copy["unlock_points"] = cost_points
            item_copy["cost_label"] = (
                f"{cost_points} 积分"
                if cost_points > 0 and not item.get("is_unlocked")
                else ("已解锁" if cost_points > 0 else "免费")
            )
            item_copy["resource_type"] = r_type
            item_copy["resource_type_name"] = resource_type_name(
                r_type, r_type.upper() if r_type else "未知"
            )
            item_copy["can_preview"] = bool(
                item.get("can_preview") or (r_type in PREVIEW_RESOURCE_TYPES)
            )
            item_copy["tags"] = display_tags(item)
            if not item_copy.get("size_formatted"):
                item_copy["size_formatted"] = display_size(item)

            size_bytes = sort_size_value(item.get("size"))
            item_copy["size_bytes"] = size_bytes
            try:
                seeders_count = int(item.get("seeders") or 0)
            except (TypeError, ValueError):
                seeders_count = 0
            item_copy["seeders"] = seeders_count

            all_items.append(item_copy)
            resource_type_counts[r_type] = resource_type_counts.get(r_type, 0) + 1

    # 排序：有做种数排前面，其次按大小降序（纯数值比较，无正则开销）
    all_items.sort(
        key=lambda x: (x.get("seeders", 0), x.get("size_bytes", 0)),
        reverse=True,
    )

    # 构造网盘分类和资源类型 tabs 统计列表（统一按资源优先级与数量排列）
    resource_types_list = [
        {
            "value": t_val,
            "title": resource_type_name(t_val, t_val.upper() if t_val else "未知"),
            "count": t_cnt,
        }
        for t_val, t_cnt in sorted(
            resource_type_counts.items(),
            key=lambda pair: (
                RESOURCE_TYPE_PRIORITY.get(pair[0], 99),
                -pair[1],
            ),
        )
    ]
    return all_items, resource_types_list


def probe_search_proxy(proxy: Any, username: Any, password: Any) -> dict:
    """通过 Cloudflare Trace 测试搜索代理出口和请求延迟。"""
    response = None
    try:
        proxy_address = validate_proxy_address(proxy)
        if not proxy_address:
            raise ValueError("请先填写搜索渠道代理地址")
        proxy_url = build_proxy_url(
            proxy_address,
            username,
            password,
        )
        started = time.perf_counter()
        response = requests.get(
            _PROXY_TEST_URL,
            proxies=normalize_proxies(proxy_url),
            timeout=15,
            allow_redirects=True,
            impersonate="chrome",
        )
        latency_ms = max(0, round((time.perf_counter() - started) * 1000))
        if response.status_code != 200:
            raise RuntimeError(
                f"Cloudflare Trace 返回 HTTP {response.status_code}"
            )
        trace = {}
        for line in str(response.text or "").splitlines():
            key, separator, value = line.partition("=")
            if separator and key:
                trace[key.strip().lower()] = value.strip()
        ip_value = str(trace.get("ip") or "").strip()
        try:
            ipaddress.ip_address(ip_value)
        except ValueError as error:
            raise RuntimeError("Cloudflare Trace 未返回有效出口 IP") from error
        location = str(trace.get("loc") or "").strip().upper()
        colo = str(trace.get("colo") or "").strip().upper()
        return {
            "success": True,
            "message": "代理连接成功",
            "data": {
                "latency_ms": latency_ms,
                "ip": ip_value,
                "loc": location if re.fullmatch(r"[A-Z]{2}", location) else "",
                "colo": colo if re.fullmatch(r"[A-Z0-9-]{2,12}", colo) else "",
            },
        }
    except requests.exceptions.RequestException as error:
        return {
            "success": False,
            "message": f"代理测试失败：{request_error_summary(error)}",
        }
    except (ValueError, RuntimeError) as error:
        return {"success": False, "message": f"代理测试失败：{error}"}
    finally:
        if response is not None:
            response.close()
