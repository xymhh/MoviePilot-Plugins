"""助手 X 接管 MoviePilot 原生搜索（极简版）。

链路：

1. 搜索：MP 搜索页调用 ``search_torrents``，本模块用插件已有的盘搜客户端
   按关键词查一次，把每条资源登记成快照后映射为 ``TorrentInfo``；
   ``enclosure`` 指向本插件的 ``/torrent`` 合成种子接口。
2. 取种子：MP 拉 ``/torrent?sid=...&sig=...``，验签通过后按快照现场生成
   单文件合成种子（种子只负责把分享链接带到下载入口，不做 BT 下载）。
3. 下载：MP 把种子字节交给 ``mp_downloader.download``，后者从 comment
   回读 sid，找到快照后调用插件的 Gopeed 服务创建任务。

本模块只处理搜索结果映射与种子桥接，不涉及订阅、整理、STRM 或判重。
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import secrets
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional
from urllib.parse import quote

try:
    from app.domain.context import TorrentInfo
except ImportError:  # pragma: no cover - 宿主旧版 / 测试桩
    try:
        from app.schemas import TorrentInfo
    except ImportError:
        TorrentInfo = None  # type: ignore[assignment]

try:
    from app.log import logger
except ImportError:
    logger = logging.getLogger(__name__)

try:
    from fastapi.responses import Response
except ImportError:  # pragma: no cover - 测试桩环境
    class Response:  # type: ignore[no-redef]
        def __init__(self, content: bytes = b"", status_code: int = 200,
                     media_type: Optional[str] = None,
                     headers: Optional[Dict[str, str]] = None):
            self.body = bytes(content or b"")
            self.content = self.body
            self.status_code = int(status_code)
            self.media_type = media_type
            self.headers = dict(headers or {})

from .bencode import build_torrent

__all__ = [
    "ShareSnapshot", "SnapshotRegistry", "build_sid", "sign", "verify",
    "search_torrents", "api_torrent", "get_sign_secret", "registry_of",
]

MARKER_PREFIX = "assistx_sid="
DEFAULT_TTL_HOURS = 24
DEFAULT_RESULT_LIMIT = 20
CONFIG_SECRET_KEY = "mp_search_secret"
SNAPSHOT_DATA_KEY = "assistx_mp_snapshots"
SECRET_DATA_KEY = "assistx_mp_search_secret"
# 合成种子 URL 的兜底基址：MP 与插件同进程部署时 localhost 可用。
DEFAULT_MP_BASE_URL = "http://127.0.0.1:3000"
_REGISTRY_LOCK = threading.RLock()


@dataclass
class ShareSnapshot:
    """一次盘搜结果的登记信息：下载与 /torrent 都按 sid 回读它。"""

    sid: str
    share_url: str
    passcode: str = ""
    resource_type: str = ""
    title: str = ""
    file_ids: List[Any] = field(default_factory=list)
    tmdb_id: Any = None
    season: Any = None
    media_type: str = "tv"
    created_at: float = field(default_factory=time.time)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "sid": self.sid,
            "share_url": self.share_url,
            "passcode": self.passcode,
            "resource_type": self.resource_type,
            "title": self.title,
            "file_ids": list(self.file_ids or []),
            "tmdb_id": self.tmdb_id,
            "season": self.season,
            "media_type": self.media_type,
            "created_at": self.created_at,
        }

    @classmethod
    def from_dict(cls, row: Dict[str, Any]) -> "ShareSnapshot":
        sid = str(row.get("sid") or "").strip()
        if not sid:
            raise ValueError("快照缺少 sid")
        try:
            created_at = float(row.get("created_at") or 0)
        except (TypeError, ValueError):
            created_at = 0.0
        file_ids = row.get("file_ids") or []
        return cls(
            sid=sid,
            share_url=str(row.get("share_url") or ""),
            passcode=str(row.get("passcode") or ""),
            resource_type=str(row.get("resource_type") or ""),
            title=str(row.get("title") or ""),
            file_ids=list(file_ids) if isinstance(file_ids, (list, tuple)) else [],
            tmdb_id=row.get("tmdb_id"),
            season=row.get("season"),
            media_type=str(row.get("media_type") or "tv"),
            created_at=created_at,
        )


class SnapshotRegistry:
    """分享快照登记表：线程安全，TTL 过期的条目读取时即丢弃。"""

    def __init__(self, ttl_seconds: float = DEFAULT_TTL_HOURS * 3600):
        self._ttl = max(1.0, float(ttl_seconds))
        self._lock = threading.RLock()
        self._items: Dict[str, ShareSnapshot] = {}

    def put(self, snapshot: ShareSnapshot) -> None:
        with self._lock:
            snapshot.created_at = time.time()
            self._items[snapshot.sid] = snapshot

    def get(self, sid: str) -> Optional[ShareSnapshot]:
        key = str(sid or "")
        with self._lock:
            snapshot = self._items.get(key)
            if snapshot is None:
                return None
            if time.time() - (snapshot.created_at or 0) >= self._ttl:
                self._items.pop(key, None)
                return None
            return snapshot

    def clear(self) -> None:
        with self._lock:
            self._items.clear()

    def to_list(self) -> List[Dict[str, Any]]:
        with self._lock:
            now = time.time()
            return [
                item.to_dict() for item in self._items.values()
                if now - (item.created_at or 0) < self._ttl
            ]

    def load_list(self, rows: Any) -> None:
        """从插件持久化数据恢复未过期快照（坏数据整批忽略）。"""
        if not isinstance(rows, (list, tuple)):
            return
        with self._lock:
            now = time.time()
            for row in rows:
                if not isinstance(row, dict):
                    continue
                try:
                    snapshot = ShareSnapshot.from_dict(row)
                except (TypeError, ValueError):
                    continue
                if now - (snapshot.created_at or 0) < self._ttl:
                    self._items[snapshot.sid] = snapshot


def registry_of(plugin: Any) -> SnapshotRegistry:
    """取插件实例上的登记表；优先从 ``get_data/save_data`` 恢复快照。"""
    obj_dict = getattr(plugin, "__dict__", None)
    registry = obj_dict.get("_mp_search_registry") if isinstance(obj_dict, dict) else None
    if isinstance(registry, SnapshotRegistry):
        return registry
    with _REGISTRY_LOCK:
        obj_dict = getattr(plugin, "__dict__", None)
        registry = obj_dict.get("_mp_search_registry") if isinstance(obj_dict, dict) else None
        if isinstance(registry, SnapshotRegistry):
            return registry
        registry = SnapshotRegistry(_ttl_of(plugin))
        if isinstance(obj_dict, dict):
            obj_dict["_mp_search_registry"] = registry
        getter = getattr(plugin, "get_data", None)
        if callable(getter):
            try:
                registry.load_list(getter(SNAPSHOT_DATA_KEY))
            except Exception as error:  # noqa: BLE001 - 数据不可用时保持内存态
                logger.debug(f"读取搜索快照失败：{error}")
        return registry


def _persist_snapshots(plugin: Any, registry: SnapshotRegistry) -> None:
    saver = getattr(plugin, "save_data", None)
    if not callable(saver):
        return
    try:
        saver(SNAPSHOT_DATA_KEY, registry.to_list())
    except Exception as error:  # noqa: BLE001 - 持久化失败不影响本次搜索
        logger.debug(f"保存搜索快照失败：{error}")


def _ttl_of(plugin: Any) -> float:
    config = _plugin_config(plugin)
    try:
        hours = float(config.get("mp_search_snapshot_ttl_hours") or DEFAULT_TTL_HOURS)
    except (TypeError, ValueError):
        hours = DEFAULT_TTL_HOURS
    return max(1.0, hours) * 3600


def build_sid(share_url: str) -> str:
    """用分享地址生成稳定 id：sha1 前 16 位 hex。"""
    return hashlib.sha1(str(share_url or "").strip().encode("utf-8")).hexdigest()[:16]


def sign(sid: str, secret: str) -> str:
    """对 sid 生成 HMAC-SHA256 签名（32 位 hex）。"""
    return hmac.new(
        str(secret or "").encode("utf-8"),
        str(sid or "").encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()[:32]


def verify(sid: str, signature: str, secret: str) -> bool:
    """校验签名，避免匿名端点被外部枚举。"""
    if not secret or not signature:
        return False
    return hmac.compare_digest(sign(sid, secret), str(signature))


def _plugin_config(plugin: Any) -> Dict[str, Any]:
    config = getattr(plugin, "_config", None)
    if isinstance(config, dict) and config:
        return config
    getter = getattr(plugin, "get_config", None)
    if callable(getter):
        try:
            config = getter()
        except Exception:  # noqa: BLE001
            config = None
        if isinstance(config, dict):
            return config
    return {}


def get_sign_secret(plugin: Any) -> str:
    """读取 mp_search_secret；为空时自动生成并写回配置（重启后保持）。"""
    obj_dict = getattr(plugin, "__dict__", None)
    cached = obj_dict.get("_mp_search_sign_secret") if isinstance(obj_dict, dict) else None
    if cached:
        return str(cached)
    config = _plugin_config(plugin)
    secret = str(config.get(CONFIG_SECRET_KEY) or "").strip()
    if not secret:
        getter = getattr(plugin, "get_data", None)
        if callable(getter):
            try:
                secret = str(getter(SECRET_DATA_KEY) or "").strip()
            except Exception as error:  # noqa: BLE001 - 读取失败按缺失处理
                logger.debug(f"读取搜索签名密钥失败：{error}")
    if not secret:
        secret = secrets.token_hex(32)
        merged = dict(config)
        merged[CONFIG_SECRET_KEY] = secret
        updater = getattr(plugin, "update_config", None)
        if callable(updater):
            try:
                updater(merged)
            except Exception as error:  # noqa: BLE001 - 写回失败不阻断搜索
                logger.warning(f"搜索签名密钥写回配置失败：{error}")
        saver = getattr(plugin, "save_data", None)
        if callable(saver):
            try:
                saver(SECRET_DATA_KEY, secret)
            except Exception as error:  # noqa: BLE001
                logger.debug(f"保存搜索签名密钥失败：{error}")
    if isinstance(obj_dict, dict):
        obj_dict["_mp_search_sign_secret"] = secret
    return secret


def _host_setting_base_url() -> str:
    """从宿主 settings 读取 MP 对外基址（APP_DOMAIN / API_DOMAIN）。"""
    try:
        from app.core.config import settings
    except Exception:  # noqa: BLE001 - 测试桩/老宿主无宿主配置模块
        return ""
    for name in ("APP_DOMAIN", "API_DOMAIN"):
        value = str(getattr(settings, name, "") or "").strip().rstrip("/")
        if not value:
            continue
        if not value.lower().startswith(("http://", "https://")):
            # 宿主配置有时只写域名（如 moviepilot.example.com），补上协议。
            value = f"http://{value}"
        return value
    return ""


def get_mp_base_url(plugin: Any) -> str:
    """合成种子 URL 的绝对基址：插件配置 > 宿主配置 > 兜底 localhost。"""
    config = _plugin_config(plugin)
    base = str(config.get("mp_base_url") or "").strip().rstrip("/")
    if base and not base.lower().startswith(("http://", "https://")):
        base = f"http://{base}"
    if base:
        return base
    host_base = _host_setting_base_url()
    if host_base:
        return host_base
    return DEFAULT_MP_BASE_URL


def _torrent_url(plugin: Any, sid: str) -> str:
    """合成种子的绝对下载地址（带签名，/torrent 是匿名端点）。

    MP 下载器会直接用 enclosure 拉种子，相对路径在下载器进程里无法
    解析，因此必须是带 scheme/host 的完整 URL。
    """
    base = get_mp_base_url(plugin)
    return (
        f"{base}/api/v1/plugin/AssistX/torrent"
        f"?sid={quote(sid, safe='')}&sig={quote(sign(sid, get_sign_secret(plugin)), safe='')}"
    )


def _result_limit(plugin: Any) -> int:
    try:
        limit = int(_plugin_config(plugin).get("mp_search_result_limit") or DEFAULT_RESULT_LIMIT)
    except (TypeError, ValueError):
        limit = DEFAULT_RESULT_LIMIT
    return max(1, min(limit, DEFAULT_RESULT_LIMIT))


def _flatten_items(result: Dict[str, Any]) -> List[Dict[str, Any]]:
    """把 PanSou 的分组结果摊平为资源条目（每条 links 一项）。"""
    items: List[Dict[str, Any]] = []
    for row in (result or {}).get("results") or []:
        if not isinstance(row, dict):
            continue
        links = row.get("links") or []
        if not isinstance(links, (list, tuple)):
            continue
        for link in links:
            if not isinstance(link, dict):
                continue
            items.append({
                "title": str(link.get("work_title") or row.get("title") or "").strip(),
                "resource_type": str(link.get("type") or "unknown"),
                "share_url": str(link.get("url") or "").strip(),
                "passcode": str(link.get("password") or ""),
                "size": link.get("size") or row.get("size") or 0,
                "file_ids": link.get("file_ids") or [],
                "tmdb_id": link.get("tmdb_id") or row.get("tmdb_id"),
                "season": link.get("season") or row.get("season"),
                "media_type": link.get("media_type") or row.get("media_type"),
            })
    return items


def _to_size(value: Any) -> float:
    try:
        return max(0.0, float(value or 0))
    except (TypeError, ValueError):
        return 0.0


def _search_context(
    plugin: Any, mtype: Any = None, keyword: Any = None, **kwargs: Any
) -> tuple[Any, Any, str]:
    """从 MP 搜索参数里推导 (tmdb_id, season, media_type) 存进快照。

    MP 搜索页通常传 ``mtype``（MovieType.tv / "tv" / "movie"），部分宿主
    还会带 ``tmdb_id``/``season``；拿不到时留空，下载时按「不限制」处理。
    """
    raw_type = getattr(mtype, "value", mtype)
    media_type = str(raw_type or kwargs.get("media_type") or "tv").strip().lower()
    if media_type not in ("tv", "movie"):
        media_type = "tv"
    tmdb_id = kwargs.get("tmdb_id") or kwargs.get("tmdbid")
    season = kwargs.get("season")
    return tmdb_id, season, media_type


def search_torrents(plugin: Any, site: Any = None, keyword: Optional[str] = None,
                    mtype: Any = None, cat: Any = None,
                    page: int = 0, *args: Any, **kwargs: Any) -> List[Any]:
    """MP 搜索页入口：把盘搜结果映射成 TorrentInfo（失败一律返回空列表）。"""
    if not _plugin_config(plugin).get("mp_search_enabled", True):
        return []
    keyword = str(keyword or "").strip()
    if not keyword:
        return []
    try:
        if int(page or 0) > 0:
            return []
    except (TypeError, ValueError):
        return []
    api = getattr(plugin, "api", None)
    refresher = getattr(api, "sync_from_plugin", None)
    if callable(refresher):
        refresher()
    client = getattr(api, "pansou_client", None) or getattr(
        plugin, "_pansou_client", None
    )
    if client is None:
        return []
    # 宿主可能绕过 API 直接改过 plugin._config；读取时以插件当前配置为准。
    current = _plugin_config(plugin)
    config = dict(getattr(api, "config", None) or current)
    for key in ("pansou_plugins", "pansou_channels", "pansou_cloud_types"):
        if key in current:
            config[key] = current[key]
    if getattr(api, "config", None) is not None:
        api.config = config
    try:
        result = client.request_search(
            keyword,
            plugins=config.get("pansou_plugins") or [],
            channels=config.get("pansou_channels") or [],
            cloud_types=config.get("pansou_cloud_types") or [],
        )
    except Exception as error:  # noqa: BLE001 - 盘搜失败不影响 MP 搜索页
        logger.debug(f"助手 X 盘搜失败：{type(error).__name__}: {error}")
        return []
    if not isinstance(result, dict) or result.get("error"):
        logger.debug(f"助手 X 盘搜返回错误：{str(result.get('error') if isinstance(result, dict) else 'invalid')[:200]}")
        return []
    registry = registry_of(plugin)
    limit = _result_limit(plugin)
    pubdate = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    search_tmdb, search_season, search_media_type = _search_context(
        plugin, mtype=mtype, keyword=keyword, **kwargs
    )
    results: List[Any] = []
    seen: set = set()
    for item in _flatten_items(result):
        if len(results) >= limit:
            break
        share_url = str(item["share_url"]).rstrip("/")
        if not share_url or share_url in seen:
            continue
        seen.add(share_url)
        resource_type = str(item["resource_type"] or "unknown")
        type_name = {
            "quark": "夸克网盘", "baidu": "百度网盘", "alipan": "阿里云盘",
            "115": "115网盘", "123": "123网盘", "uc": "UC网盘",
            "tianyi": "天翼云盘", "xunlei": "迅雷云盘", "pikpak": "PikPak",
        }.get(resource_type, resource_type)
        snapshot = ShareSnapshot(
            sid=build_sid(share_url),
            share_url=share_url,
            passcode=item["passcode"],
            resource_type=resource_type,
            title=item["title"] or share_url,
            file_ids=item["file_ids"] if isinstance(item["file_ids"], list) else [],
            tmdb_id=item.get("tmdb_id") or search_tmdb,
            season=item.get("season") or search_season,
            media_type=str(item.get("media_type") or search_media_type or "tv"),
        )
        registry.put(snapshot)
        if TorrentInfo is None:  # pragma: no cover - 测试桩无宿主类型
            results.append(snapshot)
            continue
        try:
            results.append(TorrentInfo(
                site=None,
                site_name="助手X / PanSou",
                title=snapshot.title,
                description=f"助手 X · {type_name} · PanSou",
                enclosure=_torrent_url(plugin, snapshot.sid),
                page_url=share_url,
                size=_to_size(item["size"]),
                seeders=0,
                pubdate=pubdate,
            ))
        except TypeError as error:  # pragma: no cover - 宿主字段签名变化
            logger.debug(f"TorrentInfo 构造失败：{error}")
    _persist_snapshots(plugin, registry)
    return results


def _make_response(content: bytes, status_code: int = 200,
                   media_type: Optional[str] = None,
                   headers: Optional[Dict[str, str]] = None) -> Any:
    """构造种子接口响应（兼容只接受旧签名的 Response 测试桩）。"""
    try:
        response = Response(content=content, status_code=status_code,
                            media_type=media_type, headers=headers)
    except TypeError:
        response = Response(content=content, status_code=status_code, headers=headers)
        if not hasattr(response, "body"):
            response.body = bytes(content or b"")
        if not hasattr(response, "media_type"):
            response.media_type = media_type
    # fastapi Response 只提供 .body；测试桩习惯读 .content，两者都给。
    if not hasattr(response, "content"):
        try:
            response.content = bytes(content or b"")
        except Exception:  # pragma: no cover - 桩不允许写属性时忽略
            pass
    return response


def api_torrent(plugin: Any, sid: str = "", sig: str = "") -> Any:
    """GET /torrent：验签失败 400，快照缺失/过期 404，成功返回种子字节。

    日志只记录 sid，不打印分享链接、签名或 token。
    """
    sid = str(sid or "").strip()
    sig = str(sig or "").strip()
    if not verify(sid, sig, get_sign_secret(plugin)):
        return _make_response(b"invalid signature", status_code=400)
    snapshot = registry_of(plugin).get(sid)
    if snapshot is None:
        return _make_response(b"not found", status_code=404)
    try:
        payload = build_torrent(snapshot)
    except Exception as error:  # noqa: BLE001 - 种子生成失败按 404 处理
        logger.warning(f"生成合成种子失败（sid={sid}）：{error}")
        return _make_response(b"invalid snapshot", status_code=404)
    return _make_response(
        payload,
        status_code=200,
        media_type="application/x-bittorrent",
        headers={"Content-Disposition": f'attachment; filename="{sid}.torrent"'},
    )
