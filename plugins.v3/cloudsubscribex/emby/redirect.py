"""STRM 播放直链：pickcode → 网盘直链的 302 跳转。

STRM 文件里只保存 ``pickcode``（115 直链约 12h 过期，不能落盘），
由本端点实时换取直链并 302。对标 P115StrmHelper 的 ``/redirect_url``，
但直接复用 CS 自己的网盘客户端，无需外部直链服务。
"""

import threading
import time
from typing import Any, Dict, Optional, Tuple
from urllib.parse import parse_qs, quote, urlparse

from app.log import logger
from fastapi import Request
from fastapi.responses import JSONResponse, RedirectResponse, Response

from ..domain.cloud import CloudDriveCapability, CloudFile
from ..domain.delegation import OwnerDelegator

#: pickcode 固定 17 位字母数字（115）
_PICKCODE_LENGTH = 17
#: 直链缓存 TTL。115 直链实测寿命远短于官方描述：
#: 2026-10-26 实测 19:46 签发的直链 20:56 已返回
#: ``{"message":"request expired","status":403}``（≤70 分钟），
#: 缓存 6h 会让 ffprobe / 定时提取任务拿到失效链接（403 无媒体信息）。
#: 取 45 分钟，低于实测寿命且不会显著抬高换链频次。
_CACHE_TTL_SECONDS = 45 * 60
#: 缓存条目上限
_CACHE_MAX_ENTRIES = 512
#: 直链 t 参数与缓存过期之间留的余量（秒）：t 是 115 直链的绝对过期
#: unix 时间戳，提前 5 分钟失效，避免刚好卡在过期点上拿到 403。
_T_PARAM_EXPIRY_MARGIN_SECONDS = 300


def _direct_link_expires_at(url: str) -> float:
    """直链缓存过期时间：优先从 URL 的 ``t`` 参数推导。

    115 直链的 ``t`` 是绝对过期 unix 时间戳（与 115STRM 同款做法），
    ``t`` 能解析为整数且 ``t > now + 300`` 时取 ``int(t) - 300``；
    否则（无 ``t``、``t`` 已过期或非法）回落 ``now + _CACHE_TTL_SECONDS``。
    """
    now = time.time()
    try:
        raw = (parse_qs(urlparse(str(url or "")).query).get("t") or [""])[0]
        expires = int(str(raw).strip())
    except (TypeError, ValueError):
        return now + _CACHE_TTL_SECONDS
    if expires <= now + _T_PARAM_EXPIRY_MARGIN_SECONDS:
        return now + _CACHE_TTL_SECONDS
    return float(expires - _T_PARAM_EXPIRY_MARGIN_SECONDS)


def _content_disposition(file_name: str) -> str:
    """生成 302 响应的 Content-Disposition：ASCII 直出，非 ASCII 用 RFC5987。"""
    name = str(file_name or "").strip()
    if not name:
        return ""
    try:
        name.encode("ascii")
        return f'attachment; filename="{name}"'
    except UnicodeEncodeError:
        return f"attachment; filename*=UTF-8''{quote(name, safe='')}"


class RedirectApi(OwnerDelegator):
    """把 STRM 中的 pickcode 换成直链并 302 到网盘 CDN。"""

    #: pickcode/分享换链缓存（类级共享：每次请求都新建 RedirectApi
    #: 实例，缓存必须跨实例共享才有意义）。uvicorn 线程与 MP 线程会
    #: 并发访问，读写一律经 ``_cache_lock``。
    _link_cache: Dict[str, Tuple[str, float]] = {}
    _cache_lock = threading.Lock()
    #: 同 (pickcode/share, UA) 的换链互斥：多个客户端同时开播时只向上游
    #: 换一次链，其余等结果复用缓存，避免重复请求把 115 打限流。
    _mint_locks: Dict[str, threading.Lock] = {}
    _mint_guard = threading.Lock()

    def _mint_lock(self, key: str) -> threading.Lock:
        with type(self)._mint_guard:
            lock = type(self)._mint_locks.get(key)
            if lock is None:
                lock = threading.Lock()
                type(self)._mint_locks[key] = lock
            return lock

    # ------------------------------------------------------------------ 缓存
    def _cache_get(self, key: str) -> Optional[str]:
        with type(self)._cache_lock:
            entry = type(self)._link_cache.get(key)
            if not entry:
                return None
            url, expires_at = entry
            if expires_at <= time.time():
                type(self)._link_cache.pop(key, None)
                return None
            return url

    def _cache_put(self, key: str, url: str) -> None:
        with type(self)._cache_lock:
            cache = type(self)._link_cache
            if len(cache) >= _CACHE_MAX_ENTRIES:
                now = time.time()
                expired = [k for k, (_, exp) in cache.items() if exp <= now]
                for item in expired[: _CACHE_MAX_ENTRIES // 4]:
                    cache.pop(item, None)
                while len(cache) >= _CACHE_MAX_ENTRIES:
                    cache.pop(next(iter(cache)), None)
            cache[key] = (url, _direct_link_expires_at(url))

    # ------------------------------------------------------------------ 换链
    def _resolve_link(
            self, pickcode: str, file_name: str, user_agent: str = "",
    ) -> Tuple[str, int]:
        """返回 (直链, 错误码)；错误时直链为空。

        User-Agent 参与缓存键：115 的直链签名绑定取链时的 UA（``f=1``），
        同一个 pickcode 在不同播放器上必须各自换链。
        """
        cache_key = f"{pickcode}|{user_agent or ''}"
        cached = self._cache_get(cache_key)
        if cached:
            return cached, 0
        with self._mint_lock(cache_key):
            cached = self._cache_get(cache_key)
            if cached:
                return cached, 0
            return self._mint_pickcode(pickcode, file_name, user_agent, cache_key)

    def _mint_pickcode(
            self, pickcode: str, file_name: str, user_agent: str, cache_key: str,
    ) -> Tuple[str, int]:
        provider = getattr(self._owner, "_cloud_drive", None)
        if provider is None:
            logger.warning("302 跳转：网盘客户端未初始化")
            return "", 503
        try:
            downloader = provider.require(CloudDriveCapability.FILE_DOWNLOAD)
        except Exception as error:  # noqa: BLE001 - 能力缺失按服务不可用处理
            logger.warning(f"302 跳转：当前网盘不支持直链（{error}）")
            return "", 503

        item = CloudFile(
            id="",
            name=file_name or f"{pickcode}.mkv",
            is_directory=False,
            playback_values={"pickcode": pickcode},
        )
        try:
            url, _headers = downloader.resolve_download_link(
                item, user_agent=user_agent or "",
            )
        except TypeError:
            # 老能力实现不接受额外参数（理论上已全部支持）
            try:
                url, _headers = downloader.resolve_download_link(item)
            except Exception as error:  # noqa: BLE001
                logger.warning(
                    f"302 跳转：换取直链失败 pickcode={pickcode}（{error}）"
                )
                return "", 502
        except Exception as error:  # noqa: BLE001 - 上游异常统一转 502
            logger.warning(f"302 跳转：换取直链失败 pickcode={pickcode}（{error}）")
            return "", 502
        if not url:
            return "", 502
        self._cache_put(cache_key, str(url))
        return str(url), 0

    def _resolve_share_link(
            self, share_code: str, receive_code: str, file_id: str,
            user_agent: str = "",
    ) -> Tuple[str, int]:
        """分享文件换链（不转存）：返回 (直链, 错误码)。"""
        cache_key = f"share|{share_code}|{receive_code}|{file_id}|{user_agent or ''}"
        cached = self._cache_get(cache_key)
        if cached:
            return cached, 0
        with self._mint_lock(cache_key):
            cached = self._cache_get(cache_key)
            if cached:
                return cached, 0
            return self._mint_share(share_code, receive_code, file_id, user_agent, cache_key)

    def _mint_share(
            self, share_code: str, receive_code: str, file_id: str,
            user_agent: str, cache_key: str,
    ) -> Tuple[str, int]:
        provider = getattr(self._owner, "_cloud_drive", None)
        if provider is None:
            logger.warning("302 跳转：网盘客户端未初始化")
            return "", 503
        try:
            share_service = provider.require(CloudDriveCapability.SHARE_TRANSFER)
        except Exception as error:  # noqa: BLE001
            logger.warning(f"302 跳转：当前网盘不支持分享换链（{error}）")
            return "", 503

        try:
            url = share_service.resolve_share_download_link(
                share_code, receive_code, file_id, user_agent=user_agent or "",
            )
        except Exception as error:  # noqa: BLE001 - 上游异常统一转 502
            logger.warning(
                f"302 跳转：分享换链失败 share_code={share_code} id={file_id}（{error}）"
            )
            return "", 502
        if not url:
            return "", 502
        self._cache_put(cache_key, str(url))
        return str(url), 0

    # ------------------------------------------------------------------ 路由
    async def api_strm_redirect(
            self, request: Request, pickcode: str = "", file_name: str = "",
            share_code: str = "", receive_code: str = "", id: str = "",
    ) -> Response:
        """GET：302 到直链；HEAD：返回元信息供播放器探测。

        ``share_code`` 非空时按「分享文件」换链（不转存），否则走 pickcode。
        """
        pickcode = str(pickcode or "").strip()
        file_name = str(file_name or "").strip()
        share_code = str(share_code or "").strip()
        receive_code = str(receive_code or "").strip()
        share_file_id = str(id or "").strip()

        if share_code:
            try:
                user_agent = str(request.headers.get("user-agent") or "")
            except AttributeError:  # 测试替身可能没有 headers
                user_agent = ""
            url, error_code = self._resolve_share_link(
                share_code, receive_code, share_file_id, user_agent,
            )
            if error_code:
                return JSONResponse(
                    status_code=error_code,
                    content={
                        "success": False,
                        "message": "获取分享直链失败" if error_code != 503
                        else "网盘客户端不可用",
                        "share_code": share_code,
                        "id": share_file_id,
                    },
                )
            if request.method == "HEAD":
                return Response(
                    status_code=200, headers={"Accept-Ranges": "bytes"},
                )
            logger.debug(
                f"302 跳转：share_code={share_code} id={share_file_id}"
            )
            share_headers: Dict[str, Any] = {"Cache-Control": "no-store"}
            share_disposition = _content_disposition(file_name)
            if share_disposition:
                share_headers["Content-Disposition"] = share_disposition
            return RedirectResponse(
                url=url, status_code=302, headers=share_headers,
            )

        if not pickcode:
            return JSONResponse(
                status_code=400,
                content={"success": False, "message": "缺少 pickcode 参数"},
            )
        if len(pickcode) != _PICKCODE_LENGTH or not pickcode.isalnum():
            return JSONResponse(
                status_code=400,
                content={"success": False, "message": f"pickcode 非法：{pickcode}"},
            )

        try:
            user_agent = str(request.headers.get("user-agent") or "")
        except AttributeError:  # 测试替身可能没有 headers
            user_agent = ""
        url, error_code = self._resolve_link(pickcode, file_name, user_agent)
        if error_code:
            return JSONResponse(
                status_code=error_code,
                content={
                    "success": False,
                    "message": "获取网盘直链失败" if error_code != 503
                    else "网盘客户端不可用",
                    "pickcode": pickcode,
                },
            )

        if request.method == "HEAD":
            headers: Dict[str, Any] = {"Accept-Ranges": "bytes"}
            return Response(status_code=200, headers=headers)

        logger.debug(f"302 跳转：pickcode={pickcode} 文件={file_name or '-'}")
        headers: Dict[str, Any] = {"Cache-Control": "no-store"}
        disposition = _content_disposition(file_name)
        if disposition:
            headers["Content-Disposition"] = disposition
        return RedirectResponse(url=url, status_code=302, headers=headers)
