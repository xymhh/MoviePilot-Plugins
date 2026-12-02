# __init__.py —— 115 驱动包入口：P115Driver 外观 + create_driver 工厂。
"""115 驱动包入口（``driver-p115`` 的外观层）。

``P115Driver`` 按配置组装基础层（client / transport / cache /
ratelimit / retry）与本包的引擎与接口层（engine / upload /
storage / provider / resume），对外暴露：

- ``storage``：MP 存储接口对象（``P115Storage``，17 个方法 +
  ``move`` / ``copy`` 在对象上、不进 ``get_module``）。
- ``provider``：CSX 内部接口对象（``P115Provider``）。
- ``upload_file`` / ``rapid_upload`` / ``get_account`` /
  ``clear_cache`` / ``breaker_state`` 等便捷方法。

配置（``config`` dict，键都有默认值）：

- ``cookie``：115 Cookie（字符串或路径），无则客户端不建。
- ``proxy``：OSS 数据面代理（URL 字符串，或
  ``{server, username, password}`` dict）；为空时回落 MP 全局
  ``settings.PROXY_HOST``，仍为空则直连。115 API 永不走代理。
- ``partsize_mb``（默认 64）、``upload_concurrency``（默认 2）。
- ``breaker_threshold``（默认 5）、``breaker_cooldown_seconds``（默认 300）。
- ``upload_engine``（默认 ``"auto"``）：``auto``=p115oss 首选、失败回落
  oss2；``p115oss``/``oss2``=只走该引擎，失败即报、不回落。
- ``verify_enabled``（默认 True）、``verify_retries``（默认 2）：
  上传后校验开关与重传总次数（含首次）；校验关时上传成功即返回、
  不再校验（默认开，是 3.1.9 堵 0 字节假成功的防线）。
- ``resume_enabled``（默认 True）：断点续传总开关，仅 oss2 路径生效；
  关时不建 ``ResumeStore``，oss2 失败整体重传。开时也只记同次 abort
  后的状态，不跨次恢复（3.7.8 砍掉跨次续传，见 resume.py）。
- ``backoff_429_base_delay``（默认 5.0）、``backoff_429_factor``
  （默认 2.0）、``backoff_429_max_delay``（默认 60.0）：429/限流退避
  三参数（#46 可配，见 ``retry.configure_429_backoff``；改配置后驱动
  重建即生效）。
- ``upload_rate_limit``（默认 0，单位 MB/s）：上传限速（#46），0=关；
  开时在 oss2 数据面 PUT pacing 处按 TokenBucket 节流
  （``engine.upload_via_oss2`` 的 ``_pace_put``）；关时行为与原来完全
  一致。p115oss 路径在 p115client 内部传分片，不经过该 pacing，
  暂不限速（见报告残留）。
- ``timeout_enabled``（默认 True）、``timeout_default``（默认
  ``{"connect": 30, "pool": 15, "read": 60, "write": 60}``）、
  ``timeout_slow``（默认 ``{"connect": 30, "pool": 15, "read": 300,
  "write": 300}``）。
- ``transfer_dir``（默认 ``/Alist/影视/moviepilot/转存``）、
  ``library_dir``（默认 ``/Alist/影视/moviepilot/媒体库``）。
- ``resume_path``（可选）：断点续传状态文件路径。

注意：``create_client(cookies)`` 默认就启用两档超时；要关闭超时注入
必须显式传空 dict ``{}``（传 ``None`` 会启用默认超时）。所以本文件
在 ``timeout_enabled=False`` 时传 ``{}``，绝不传 ``None``。
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Dict, Optional

from .cache import IdPathCache, ItemIdCache, Sha1Cache
from .client import build_timeout_config, create_client
from .provider import P115Provider
from .ratelimit import CircuitBreaker, DriveRateLimiter, TokenBucket
from .resume import ResumeStore
from .retry import configure_429_backoff
from .storage import DISK_NAME, P115Storage
from .transport import build_proxy_url, get_http_pool, normalize_proxies
from .upload import UploadService

logger = logging.getLogger(__name__)

#: 默认配置（调用方只传要改的键即可）。
DEFAULT_CONFIG: Dict[str, Any] = {
    "cookie": "",
    "proxy": "",
    "partsize_mb": 64,
    "upload_concurrency": 2,
    "breaker_threshold": 5,
    "breaker_cooldown_seconds": 300,
    # #46：429 退避三参数（默认值 = 此前硬编码，见 retry.UPLOAD_429_BACKOFF）
    # 与上传限速（MB/s，0=关）。
    "backoff_429_base_delay": 5.0,
    "backoff_429_factor": 2.0,
    "backoff_429_max_delay": 60.0,
    "upload_rate_limit": 0,
    "timeout_enabled": True,
    "timeout_default": {"connect": 30, "pool": 15, "read": 60, "write": 60},
    "timeout_slow": {"connect": 30, "pool": 15, "read": 300, "write": 300},
    "upload_engine": "auto",
    "verify_enabled": True,
    "verify_retries": 2,
    "resume_enabled": True,
    "transfer_dir": "/Alist/影视/moviepilot/转存",
    "library_dir": "/Alist/影视/moviepilot/媒体库",
    "resume_path": None,
}

__all__ = ["P115Driver", "create_driver", "DEFAULT_CONFIG", "DISK_NAME"]


def _timeout_dicts(config: Dict[str, Any]) -> tuple:
    """算传给 ``create_client`` 的两档超时。

    启用时按配置值建 dict；关闭时返回 ``({}, {})``——必须传空 dict，
    传 ``None`` 会让 ``create_client`` 启用默认超时。
    """
    if not config.get("timeout_enabled", True):
        return {}, {}
    default_cfg = config.get("timeout_default") or {}
    slow_cfg = config.get("timeout_slow") or {}
    default_timeout = build_timeout_config(
        True,
        connect=int(default_cfg.get("connect", 30)),
        pool=int(default_cfg.get("pool", 15)),
        read=int(default_cfg.get("read", 60)),
        write=int(default_cfg.get("write", 60)),
    )
    slow_timeout = build_timeout_config(
        True,
        connect=int(slow_cfg.get("connect", 30)),
        pool=int(slow_cfg.get("pool", 15)),
        read=int(slow_cfg.get("read", 300)),
        write=int(slow_cfg.get("write", 300)),
    )
    # build_timeout_config 在值全 <=0 时返回 None；这里绝不能把 None
    # 交给 create_client（会被当成“用默认超时”），改用显式默认值。
    if default_timeout is None:
        default_timeout = {"connect": 30, "pool": 15, "read": 60, "write": 60}
    if slow_timeout is None:
        slow_timeout = {"connect": 30, "pool": 15, "read": 300, "write": 300}
    return default_timeout, slow_timeout


def _resolve_proxy_url(proxy: Any) -> str:
    """解析 OSS 数据面代理 URL：配置为空时回落 MP 全局 PROXY_HOST。

    MP 的 ``settings`` 拿不到时（MP 进程外）直接返回空串（直连）。
    """
    value = proxy
    if isinstance(value, dict):
        try:
            value = build_proxy_url(
                value.get("server"), value.get("username"), value.get("password")
            )
        except Exception:  # noqa: BLE001 - 代理配置非法时直连并记日志
            logger.warning("代理配置非法，已忽略：%s", value)
            return ""
    value = str(value or "").strip()
    if value:
        return value
    try:
        from app.core.config import settings
        return str(getattr(settings, "PROXY_HOST", "") or "").strip()
    except Exception:  # noqa: BLE001 - MP 进程外无 settings，直连
        return ""


class P115Driver:
    """115 驱动外观：一个驱动、一个账号、一个连接池、一个限流器。

    构造只做组装（建 client / 池 / 缓存 / 熔断器 / 各层对象），不发
    任何网络请求；无 Cookie 时 ``client`` 为 None，各接口返回失败值
    而不是抛错（注册机理与 Lite/CSX 一致：无 Cookie 时驱动不注册，
    由插件壳判断 ``client is None`` 决定是否注册存储）。
    全部方法都是实例方法。
    """

    def __init__(self, config: Optional[Dict[str, Any]] = None) -> None:
        merged = dict(DEFAULT_CONFIG)
        merged.update(config or {})
        self.config = merged
        self.disk_name = DISK_NAME
        self.transfer_dir = str(merged.get("transfer_dir") or "")
        self.library_dir = str(merged.get("library_dir") or "")
        self.partsize_mb = max(5, min(int(merged.get("partsize_mb") or 64), 512))
        self.upload_concurrency = max(1, min(int(merged.get("upload_concurrency") or 1), 16))

        # 3.2.0：上传引擎三档 + 上传后校验 + 断点续传（非法值回落默认值）。
        engine = str(merged.get("upload_engine") or "auto").strip().lower()
        self.upload_engine = engine if engine in {"auto", "p115oss", "oss2"} else "auto"
        self.verify_enabled = bool(merged.get("verify_enabled", True))
        try:
            verify_retries = int(merged.get("verify_retries", 2))
        except (TypeError, ValueError):
            verify_retries = 2
        self.verify_retries = max(1, min(verify_retries, 5))
        self.resume_enabled = bool(merged.get("resume_enabled", True))

        # client：超时两档（关闭时传 {}，见模块 docstring）。
        cookies = merged.get("cookie") or ""
        default_timeout, slow_timeout = _timeout_dicts(merged)
        self.client = None
        if cookies:
            try:
                self.client = create_client(
                    cookies,
                    default_timeout=default_timeout,
                    slow_timeout=slow_timeout,
                )
            except Exception as error:  # noqa: BLE001 - 建 client 失败不抛错
                logger.error("创建 115 客户端失败：%s", error)
                self.client = None

        # transport：OSS 数据面共享连接池（代理只走数据面，API 直连）。
        self.proxy_url = _resolve_proxy_url(merged.get("proxy"))
        self.proxies = normalize_proxies(self.proxy_url)
        self.http_pool = get_http_pool(self.proxy_url)

        # cache / ratelimit。
        self.id_cache = IdPathCache(maxsize=4096)
        self.item_cache = ItemIdCache()
        self.sha1_cache = Sha1Cache()
        self.rate_limiter = DriveRateLimiter()
        self.breaker = CircuitBreaker(
            failure_threshold=int(merged.get("breaker_threshold") or 5),
            cooldown_seconds=float(merged.get("breaker_cooldown_seconds") or 300),
        )

        # #46：429 退避表按配置更新（模块级表，驱动重建即生效）。
        self.backoff_429 = configure_429_backoff(
            base_delay=merged.get("backoff_429_base_delay"),
            factor=merged.get("backoff_429_factor"),
            max_delay=merged.get("backoff_429_max_delay"),
        )

        # #46：上传限速 TokenBucket（MB/s → 字节/秒；0=关，不建桶）。
        # 容量取 1 秒流量与一个分片的较大者，空桶起步（首个分片也要等
        # 令牌攒够，不吃启动突发）；关时 upload_rate_bucket 为 None，
        # 数据面 pacing 行为与原来完全一致。
        try:
            rate_limit_mbps = max(0.0, float(merged.get("upload_rate_limit") or 0))
        except (TypeError, ValueError):
            rate_limit_mbps = 0.0
        self.upload_rate_limit_mbps = rate_limit_mbps
        if rate_limit_mbps > 0:
            rate_bytes = rate_limit_mbps * 1024 * 1024
            part_bytes = max(5, min(int(merged.get("partsize_mb") or 64), 512))
            part_bytes *= 1024 * 1024
            self.upload_rate_bucket = TokenBucket(
                rate=rate_bytes,
                capacity=max(rate_bytes, part_bytes),
                initial_tokens=0,
            )
        else:
            self.upload_rate_bucket = None

        # resume：断点续传状态。开关关时不建 ResumeStore（oss2 路径
        # 见 resume_store is None 即跳过续传）；开时 resume_path 为空
        # 即默认路径（~/.local/share/cloudsubscribex/driver-p115-resume.json）。
        self.resume_store = (
            ResumeStore(merged.get("resume_path")) if self.resume_enabled else None
        )

        # 接口层：upload → storage → provider（storage 依赖 upload）。
        self.upload_service = UploadService(
            self.client,
            id_cache=self.id_cache,
            item_cache=self.item_cache,
            sha1_cache=self.sha1_cache,
            breaker=self.breaker,
            rate_limiter=self.rate_limiter,
            rate_bucket=self.upload_rate_bucket,
            partsize_mb=self.partsize_mb,
            upload_concurrency=self.upload_concurrency,
            http_pool=self.http_pool,
            proxies=self.proxies,
            resume_store=self.resume_store,
            upload_engine=self.upload_engine,
            verify_enabled=self.verify_enabled,
            verify_retries=self.verify_retries,
            verify_fn=None,  # 下面 storage 建好后再接上，避免循环引用
        )
        self.storage = P115Storage(
            self.client,
            disk_name=self.disk_name,
            id_cache=self.id_cache,
            item_cache=self.item_cache,
            sha1_cache=self.sha1_cache,
            rate_limiter=self.rate_limiter,
            breaker=self.breaker,
            upload_service=self.upload_service,
        )
        self.upload_service.verify_fn = lambda save_path: self.storage.get_file_item(
            storage=self.disk_name, path=Path(save_path)
        )
        self.provider = P115Provider(
            self.client,
            storage=self.storage,
            upload_service=self.upload_service,
            id_cache=self.id_cache,
            item_cache=self.item_cache,
            sha1_cache=self.sha1_cache,
            rate_limiter=self.rate_limiter,
            breaker=self.breaker,
        )

    # -- 便捷方法（供插件壳 / 业务层直接调）--

    def upload_file(
        self, local_path: Any, save_path: Any,
        sha1: Optional[str] = None, size: Optional[int] = None,
    ) -> Dict[str, Any]:
        """上传本地文件到 115（秒传优先，分片上传，上传后校验）。"""
        return self.upload_service.upload_file(
            local_path, save_path, sha1=sha1, size=size
        )

    def rapid_upload(self, sha1: str, size: int, target: str) -> Dict[str, Any]:
        """秒传探针（纯 API，不传数据）。"""
        return self.provider.rapid_upload(sha1, size, target)

    def get_account(self) -> Dict[str, Any]:
        """账号状态（是否连接、VIP、用量）。"""
        return self.provider.get_account()

    def clear_cache(self) -> Dict[str, int]:
        """清缓存（目录 ID、文件详情、SHA1、p115client 的目录节点缓存）。"""
        return self.storage.clear_cache()

    def breaker_state(self) -> Dict[str, Any]:
        """熔断器状态：``{state, open, cooldown_remaining, last_opened_at}``。

        ``last_opened_at`` 是上次触发熔断的 wall-clock 时间戳（秒），
        从未触发过为 None；与 ``telemetry.breaker_status`` 的字段对齐。
        """
        state = "unknown"
        remaining = 0.0
        last_opened_at = None
        try:
            state = self.breaker.state()
        except Exception:  # noqa: BLE001
            pass
        try:
            remaining = float(self.breaker.cooldown_remaining())
        except Exception:  # noqa: BLE001
            pass
        getter = getattr(self.breaker, "last_opened_at", None)
        if callable(getter):
            try:
                last_opened_at = getter()
            except Exception:  # noqa: BLE001
                pass
        return {
            "state": state,
            "open": state == "open",
            "cooldown_remaining": remaining,
            "last_opened_at": last_opened_at,
        }

    def breaker_configure(
        self, failure_threshold: Optional[int] = None,
        cooldown_seconds: Optional[float] = None,
    ) -> None:
        """热更新熔断器阈值 / 冷却（改配置即生效，不重置已有计数）。"""
        self.breaker.configure(
            failure_threshold=failure_threshold,
            cooldown_seconds=cooldown_seconds,
        )

    def get_module(self) -> Dict[str, Any]:
        """MP get_module 声明（17 个存储方法，move/copy 不在其中）。"""
        return self.storage.get_module()

    def move(self, fileitem: Any, path: Any, new_name: str) -> bool:
        """115 内移动（不进 get_module，供 storage_oper_selection 交 MP 核心）。"""
        return self.storage.move(fileitem, path, new_name)

    def copy(self, fileitem: Any, path: Any, new_name: str) -> bool:
        """115 内复制（不进 get_module，供 storage_oper_selection 交 MP 核心）。"""
        return self.storage.copy(fileitem, path, new_name)

    def is_connected(self) -> bool:
        """客户端是否在位（有 Cookie 且建 client 成功）。"""
        return self.client is not None


def create_driver(config: Optional[Dict[str, Any]] = None) -> P115Driver:
    """建一个 ``P115Driver``（``config`` 只传要改的键，其余走默认值）。"""
    return P115Driver(config)
