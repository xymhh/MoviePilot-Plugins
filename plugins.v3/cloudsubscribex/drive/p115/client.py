"""
115网盘客户端封装
"""
import copy
import hashlib
import threading
import time
from base64 import b64encode
from inspect import signature as inspect_signature
from io import BytesIO
from typing import Optional, List, Dict, Any, Callable

import qrcode
from app.log import logger

from .files import P115FileService
from .offline import OfflineDownloadService
from .share import ShareService
from ...driver.p115.retry import UPLOAD_DATA_PUT_MIN_INTERVAL
from ..common import DriveRateLimiter, create_directory_path_cache
from ...core import get_component, resolve_component
from ...utils.cache import create_platform_ttl_cache
from ...driver.p115.auth import P115AuthMixin, P115CheckinError  # noqa: F401 - 旧调用方仍从本模块导入

try:
    from p115client import P115Client, check_response
    from p115client.const import APP_TO_SSOENT
    from urllib3_future.util import Timeout as _Urllib3Timeout
    PAVAILABLE = True
except ImportError:
    PAVAILABLE = False
    _Urllib3Timeout = None
    logger.warning("p115client 未安装，115网盘功能不可用，请安装: pip install p115client")

IOS_USER_AGENT = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5_1 like Mac OS X) "
    "AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148 "
    "115wangpan_ios/36.2.20"
)



def _accepts_extra_kwargs(func: Callable) -> bool:
    try:
        return any(
            parameter.kind == parameter.VAR_KEYWORD
            for parameter in inspect_signature(func).parameters.values()
        )
    except (TypeError, ValueError):
        return False

from ...driver.p115.client import P115ClientWithTimeout


_COMPONENT_TYPES = (
    ShareService, OfflineDownloadService, P115FileService
)


class P115ClientManager(P115AuthMixin):
    """115网盘客户端管理器"""

    # 默认配置常量
    DEFAULT_MIN_INTERVAL = 1.5  # API 请求基础间隔（秒），实际会有 ±30% 随机浮动
    DEFAULT_PATH_CACHE_TTL = 3600  # 路径缓存过期时间（秒）
    DEFAULT_MAX_RETRIES = 3  # 最大重试次数
    DEFAULT_JITTER_RATIO = 0.3  # 请求间隔随机抖动比例（±30%）
    _login_rate_limiter = DriveRateLimiter(min_interval=0.8)
    SHARE_TRANSFER_PAGE_SIZE = 115  # 分享接收接口单页文件数
    OFFLINE_TASK_CACHE_TTL = 600  # 115 离线任务接口最短刷新间隔（秒）


    def _get_component(self, component_type):
        return get_component(self, component_type, "_client_components")

    def __getattr__(self, name):
        return resolve_component(self, _COMPONENT_TYPES, name, "_client_components")

    @classmethod

    @classmethod

    @classmethod

    def __init__(
            self,
            cookies: str,
            user_agent: str = None,
            min_interval: float = None,
            path_cache_ttl: int = None,
            share_cache_ttl_minutes: int = 30,
            timeout_enabled: bool = True,
            default_timeout: Optional[Dict[str, float]] = None,
            slow_timeout: Optional[Dict[str, float]] = None,
            proxies: Optional[Dict[str, str]] = None,
    ):
        """
        初始化115客户端

        :param cookies: 115 Cookie
        :param user_agent: User-Agent
        :param min_interval: API 请求最小间隔（秒），默认 1.5
        :param path_cache_ttl: 路径缓存过期时间（秒），默认 3600
        """
        self.cookies = cookies
        self._upload_proxies = proxies or None
        cache_scope = hashlib.sha1(cookies.encode("utf-8")).hexdigest()[:12]
        self.user_agent = user_agent or "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
        self.client: Optional[Any] = None
        self._login_checked = False
        self._login_check_lock = threading.Lock()
        self.is_vip = False
        self.vip_expire_date = ""

        # 速率限制
        _min_interval = min_interval if min_interval is not None else self.DEFAULT_MIN_INTERVAL
        self.rate_limiter = DriveRateLimiter.shared(
            "p115", cookies, min_interval=_min_interval
        )
        # 数据面 PUT 起步 pacing（与控制面 1.5 秒是两个独立实例）：
        # 分片 PUT 只平滑突发（0.1 秒），不节流吞吐；真正的刹车是
        # 分片并发度上限 + 上传熔断器。见 driver/p115/ratelimit.py。
        self.data_rate_limiter = DriveRateLimiter.shared(
            "p115", cookies, min_interval=UPLOAD_DATA_PUT_MIN_INTERVAL
        )

        # 路径缓存（带 TTL）
        _path_cache_ttl = path_cache_ttl if path_cache_ttl is not None else self.DEFAULT_PATH_CACHE_TTL
        self.path_cache = create_directory_path_cache(
            "p115",
            cache_scope,
            0,
            ttl=_path_cache_ttl,
        )

        # 分享信息缓存（URL -> {share_code, receive_code}）
        self._share_info_cache_limit = 500
        self._share_cache_ttl = max(60, int(share_cache_ttl_minutes or 30) * 60)
        self._share_status_cache_limit = 500
        self._share_file_cache_limit = 300
        self._share_info_cache = create_platform_ttl_cache(
            "p115:share_info",
            cache_scope,
            maxsize=self._share_info_cache_limit,
            ttl=self._share_cache_ttl,
        )
        self._share_status_cache = create_platform_ttl_cache(
            "p115:share_status",
            cache_scope,
            maxsize=self._share_status_cache_limit,
            ttl=self._share_cache_ttl,
        )
        self._share_file_cache = create_platform_ttl_cache(
            "p115:share_files",
            cache_scope,
            maxsize=self._share_file_cache_limit,
            ttl=max(self._share_cache_ttl, 24 * 60 * 60),
        )
        self._share_cache_lock = threading.RLock()
        self._offline_task_cache: List[Dict[str, Any]] = []
        self._offline_task_cache_time = 0.0
        self._offline_task_status: Dict[str, str] = {}
        self._offline_task_refresh_ok = False
        self._offline_task_lock = threading.RLock()
        self._offline_task_condition = threading.Condition(self._offline_task_lock)
        self._offline_task_refreshing = False
        self._offline_task_cache_revision = 0
        self._offline_quota_cache: Dict[str, Any] = {}
        self._offline_quota_cache_time = 0.0
        self._offline_quota_refreshing = False
        self._target_file_cache = create_platform_ttl_cache(
            "p115:target_files",
            cache_scope,
            maxsize=200,
            ttl=60,
        )
        self._account_info_cache = create_platform_ttl_cache(
            "p115:account_info",
            cache_scope,
            maxsize=2,
            ttl=3600,
        )
        self._account_info_lock = threading.Lock()

        if PAVAILABLE and cookies:
            try:
                if timeout_enabled and default_timeout is None:
                    default_timeout = {
                        "connect": 30,
                        "pool": 15,
                        "read": 60,
                        "write": 60,
                    }
                if timeout_enabled and slow_timeout is None:
                    slow_timeout = {
                        "connect": 30,
                        "pool": 15,
                        "read": 300,
                        "write": 300,
                    }
                self.client = P115ClientWithTimeout(
                    cookies,
                    default_timeout=default_timeout if timeout_enabled else None,
                    slow_timeout=slow_timeout if timeout_enabled else None,
                    proxies=self._upload_proxies,
                )
            except Exception as e:
                logger.error(f"初始化 P115Client 失败: {e}")

    def _rate_limited_call(self, func: Callable, *args, **kwargs):
        """
        带速率限制的 API 调用封装

        :param func: 要调用的函数
        :return: 函数返回值
        """
        self._record_control_call(func)
        return self.rate_limiter.call(func, *args, **kwargs)

    def get_driver_provider(self) -> Any:
        """取新驱动的 ``P115Provider``（#46 收敛口）。

        旧栈（share / offline / files）的写操作改走它，不再直接调
        p115client。来源两路：

        1. 插件壳 ``_init_driver_p115`` 在驱动建好后注入的
           ``_driver_provider``（每次应用配置都重注）；
        2. 驱动注册时 ``drive/p115/provider.py`` 挂的
           ``_driver_provider_getter``（读插件实例 ``__dict__`` 里
           现成的 ``_driver_p115.provider``，懒取——扫码重注册建出新
           manager 时也能拿到当前驱动）。

        两路都没有时返回 None（无 Cookie、驱动未建好）：调用方按
        “驱动未就绪”失败，绝不回落到直接调 p115client。
        """
        provider = getattr(self, "_driver_provider", None)
        if provider is not None:
            return provider
        getter = getattr(self, "_driver_provider_getter", None)
        if callable(getter):
            try:
                return getter()
            except Exception:  # noqa: BLE001 - 取驱动失败按未就绪处理
                return None
        return None

    @staticmethod
    def _record_control_call(func: Callable) -> None:
        """控制面调用计量（telemetry/meter.py，1.12.17 风控面观测）。

        调用前记一次（含失败的尝试——风控看的是发出去的量）。计量
        是观测手段：解析失败（测试替身环境）时静默跳过，绝不能影响
        调用本身。
        """
        try:
            from ...telemetry import api_meter
        except Exception:
            return
        name = getattr(func, "__name__", "") or "unknown"
        api_meter.record(f"control:{name}")

    def close(self) -> None:
        pass

    @staticmethod
    def _ios_request_kwargs(app: bool = True) -> Dict[str, Any]:
        kwargs: Dict[str, Any] = {"headers": {"user-agent": IOS_USER_AGENT}}
        if app:
            kwargs["app"] = "ios"
        return kwargs

    @staticmethod

    @staticmethod


    @staticmethod



    def get_cache_stats(self) -> Dict[str, Any]:
        """返回各类115缓存的实时占用，不触发远端请求。"""
        with self._share_cache_lock:
            share_info = len(self._share_info_cache)
            share_status = len(self._share_status_cache)
            share_files = len(self._share_file_cache)
        target_files = len(list(self._target_file_cache.items()))
        with self._offline_task_lock:
            offline_tasks = len(self._offline_task_cache)
        return {
            "path": self.path_cache.stats(),
            "share_info": share_info,
            "share_status": share_status,
            "share_files": share_files,
            "target_files": target_files,
            "offline_tasks": offline_tasks,
        }

    def clear_cache(self) -> Dict[str, int]:
        """清空当前提供方的可重建缓存。"""
        counts = self.clear_share_cache()
        path_count = int(self.path_cache.stats().get("entries") or 0)
        self.clear_path_cache()
        target_count = len(list(self._target_file_cache.items()))
        self._target_file_cache.clear()
        with self._offline_task_lock:
            offline_task_count = len(self._offline_task_cache)
            offline_quota_count = bool(self._offline_quota_cache)
            self._offline_task_cache = []
            self._offline_task_cache_time = 0.0
            self._offline_task_status = {}
            self._offline_task_refresh_ok = False
            self._offline_task_cache_revision += 1
            self._offline_quota_cache = {}
            self._offline_quota_cache_time = 0.0
        counts.update({
            "path": path_count,
            "target_files": target_count,
            "offline_tasks": offline_task_count,
            "offline_quota": int(offline_quota_count),
        })
        return counts


