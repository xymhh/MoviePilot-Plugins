# retry.py —— 上传重试策略表 + 429 退避 + 限流识别（策略部分移植自 CSX upload_policy.py；限流识别按 CSX core/failure.is_rate_limit_error 的逻辑）。
from __future__ import annotations

import logging
import random
import time
from typing import Any, Callable, Dict, Mapping

logger = logging.getLogger(__name__)

#: 阶段 -> {attempts: 最多尝试次数, base_delay: 首次退避秒数,
#: factor: 指数底数, jitter: 抖动比例（±）}。
#: 次数与基数沿用 v1.17.0 各实现的既有值，只把散落的常量收拢到一张表：
#: init 3 次 / 2 秒起、每片 3 次 / 1 秒起、整文件 3 次 / 2 秒起、
#: 源盘 Range 读 3 次 / 0.5 秒起。part 的 3 次与 P115DiskX 对齐
#: （3.7.8：此前 CSX 是 2 次，P115DiskX 串行/并发分片均为 3 次）。
UPLOAD_RETRY_POLICY: Dict[str, Dict[str, float]] = {
    "init": {"attempts": 3, "base_delay": 2.0, "factor": 2.0, "jitter": 0.2},
    "part": {"attempts": 3, "base_delay": 1.0, "factor": 2.0, "jitter": 0.2},
    "file": {"attempts": 3, "base_delay": 2.0, "factor": 2.0, "jitter": 0.2},
    "range": {"attempts": 3, "base_delay": 0.5, "factor": 2.0, "jitter": 0.2},
}

#: 429/限流退避：5 秒起步、指数翻倍、±20% 抖动、上限 60 秒。
#: #46：三参数可配（见 core/config.py 的 #46 driver 块与
#: ``configure_429_backoff``）；默认值 = 此前的硬编码。
UPLOAD_429_BACKOFF: Dict[str, float] = {
    "base_delay": 5.0,
    "factor": 2.0,
    "jitter": 0.2,
    "max_delay": 60.0,
}


def configure_429_backoff(
    base_delay: Any = None,
    factor: Any = None,
    jitter: Any = None,
    max_delay: Any = None,
) -> Dict[str, float]:
    """热更新 429 退避表（#46：驱动重建时按配置调一次）。

    只改传了的参数；非法值回落当前值。改配置后驱动重建即生效
    （``_init_driver_p115`` 每次应用配置都重建驱动，无需另设热更新）。
    返回更新后的表（供测试断言）。
    """
    if base_delay is not None:
        try:
            UPLOAD_429_BACKOFF["base_delay"] = max(
                0.1, min(float(base_delay), 300.0)
            )
        except (TypeError, ValueError):
            logger.debug("热更新 429 base_delay 参数非法，已忽略", exc_info=True)
    if factor is not None:
        try:
            UPLOAD_429_BACKOFF["factor"] = max(1.0, min(float(factor), 10.0))
        except (TypeError, ValueError):
            logger.debug("热更新 429 factor 参数非法，已忽略", exc_info=True)
    if jitter is not None:
        try:
            UPLOAD_429_BACKOFF["jitter"] = max(0.0, min(float(jitter), 0.9))
        except (TypeError, ValueError):
            pass
    if max_delay is not None:
        try:
            UPLOAD_429_BACKOFF["max_delay"] = max(
                1.0, min(float(max_delay), 3600.0)
            )
        except (TypeError, ValueError):
            pass
    return dict(UPLOAD_429_BACKOFF)


def guarded_call(
    breaker: Any,
    paced_call: Callable[..., Any],
    func: Any,
    *args: Any,
    max_attempts: int = 3,
    **kwargs: Any,
) -> Any:
    """115 写操作统一调用门：熔断检查 → pacing 调用 → 429 按表退避重试
    → 熔断记账（#46：旧栈收敛后全部写操作都走这里）。

    - ``breaker`` 为 None 时不设门、不记账（只 pacing + 429 重试）。
    - 熔断开：直接抛 ``RuntimeError``，不发请求（调用方按失败处理）。
    - 429/限流：按 ``UPLOAD_429_BACKOFF`` 表等待后重试，最多
      ``max_attempts`` 次（含首次）；用尽后抛最后一次异常。
    - 收到响应（无论 ``state`` 真假）即记一次成功——一轮往返成功即
      证明链路通；业务失败（``state=False``）由调用方按响应处理，
      不碰熔断器。抛错时记一次失败。
    """
    if breaker is not None:
        can_upload = getattr(breaker, "can_upload", None)
        if callable(can_upload):
            try:
                allowed = bool(can_upload())
            except Exception:  # noqa: BLE001 - 熔断器异常不阻塞写操作
                allowed = True
            if not allowed:
                remaining = 0.0
                getter = getattr(breaker, "cooldown_remaining", None)
                if callable(getter):
                    try:
                        remaining = float(getter())
                    except Exception:  # noqa: BLE001
                        remaining = 0.0
                raise RuntimeError(
                    "115 熔断器开启中（剩余冷却 "
                    f"{remaining:.0f}s），跳过写操作："
                    f"{getattr(func, '__name__', '') or 'unknown'}"
                )
    last_error: Any = None
    for attempt in range(1, max(1, int(max_attempts or 3)) + 1):
        try:
            result = paced_call(func, *args, **kwargs)
        except Exception as error:  # noqa: BLE001 - 按表重试 / 熔断记账
            last_error = error
            if is_rate_limit_error(error) and attempt < max_attempts:
                delay = retry_delay(
                    "file", attempt, rate_limited=True,
                )
                logger.warning(
                    "115 写操作遇限流，%.1fs 后重试（第 %d/%d 次）：%s",
                    delay, attempt, max_attempts, error,
                )
                time.sleep(delay)
                continue
            record_failure = getattr(breaker, "record_failure", None)
            if breaker is not None and callable(record_failure):
                try:
                    record_failure()
                except Exception:  # noqa: BLE001 - 记账失败不掩盖原错
                    pass
            raise
        record_success = getattr(breaker, "record_success", None)
        if breaker is not None and callable(record_success):
            try:
                record_success()
            except Exception:  # noqa: BLE001 - 记账失败不影响调用结果
                pass
        return result
    if last_error is not None:
        record_failure = getattr(breaker, "record_failure", None)
        if breaker is not None and callable(record_failure):
            try:
                record_failure()
            except Exception:  # noqa: BLE001
                pass
        raise last_error
    raise RuntimeError("115 写操作重试用尽")

#: 单次退避上限（秒），所有阶段共用。
UPLOAD_RETRY_MAX_DELAY_SECONDS = 60.0

#: 数据面 PUT 起步 pacing 间隔（秒）。注意：这不是控制面 1.5 秒的
#: 翻版——控制面每次调用都是轻量 API，1.5 秒能防刷；数据面每个 PUT
#: 是 10–16MB 的分片，1.5GB 文件上百个分片若每片等 1.5 秒会被拖垮。
#: 0.1 秒只做突发平滑：起步速率上限 10 次/秒 ≈ 100MB/s（10MB/片），
#: 远高于真实吞吐，分片本身耗时数秒时这 0.1 秒基本不产生等待；
#: 真正的刹车是分片并发度上限 + 上传熔断器。
UPLOAD_DATA_PUT_MIN_INTERVAL = 0.1

#: 数字码 429 可能出现的属性名 / 字典键名（oss2/p115/httpx 各家不同）。
_RATE_LIMIT_CODE_ATTRS = (
    "status", "code", "errno", "errcode", "errNo", "status_code",
)

#: 限流 / 风控文本信号（与 CSX core/failure 的 KIND_RISK_CONTROL
#: 关键词表一致；退避方向上宁可多等，不可把一次限流当成普通抖动原地硬顶）。
_RATE_LIMIT_TEXT_SIGNALS = (
    "风控", "请求过于频繁", "操作太频繁", "频率限制", "限流",
    "账号异常", "429", "rate limit", "too many requests", "too many",
)


def retry_delay(
    stage: str,
    attempt: int,
    *,
    rate_limited: bool = False,
    rand: Callable[[float, float], float] = random.uniform,
) -> float:
    """算一次重试前要等的秒数。

    ``stage`` 是 ``UPLOAD_RETRY_POLICY`` 的键（未知键按 part 计）；
    ``attempt`` 从 1 计（第 1 次失败后等待 ``base`` 秒）；
    ``rate_limited`` 为真时改用 429 退避（5 秒起步）。
    ``rand`` 供测试注入确定性随机，生产默认 ``random.uniform``。
    """
    entry = UPLOAD_RETRY_POLICY.get(stage) or UPLOAD_RETRY_POLICY["part"]
    if rate_limited:
        base = UPLOAD_429_BACKOFF["base_delay"]
        factor = UPLOAD_429_BACKOFF["factor"]
        jitter = UPLOAD_429_BACKOFF["jitter"]
        # #46：429 上限取表的 max_delay（可配），不再取 60 秒常量；
        # 默认值 60 与原来完全一致。
        cap = UPLOAD_429_BACKOFF["max_delay"]
    else:
        base = entry["base_delay"]
        factor = entry["factor"]
        jitter = entry["jitter"]
        cap = UPLOAD_RETRY_MAX_DELAY_SECONDS
    delay = base * (factor ** max(0, int(attempt) - 1))
    delay = min(delay, cap)
    if jitter > 0:
        delay = delay + rand(-jitter * delay, jitter * delay)
    return max(0.0, delay)


def is_rate_limit_error(error: Any) -> bool:
    """异常是否由 429/限流引起（上传 429 退避与熔断的统一判据）。

    与 CSX ``core/failure.py:is_rate_limit_error`` 同款逻辑，改为
    自包含实现（不依赖 core 层，避免驱动层循环引用）：
    1. 沿异常链（__cause__/__context__、args 里的 dict）找 429 数字码；
    2. 找不到数字码时，把异常文本按风控关键词归类，命中即算。
    第 2 路故意覆盖整个风控家族（风控/限流/频繁/账号异常）。
    """
    if error is None:
        return False
    seen = set()
    current: Any = error
    depth = 0
    while current is not None and depth < 8:
        depth += 1
        if id(current) in seen:
            break
        seen.add(id(current))
        for attr in _RATE_LIMIT_CODE_ATTRS:
            try:
                value = getattr(current, attr, None)
            except Exception:
                value = None
            if value is not None and str(value).strip() == "429":
                return True
        args = getattr(current, "args", None) or ()
        for arg in args:
            if isinstance(arg, Mapping):
                for key in _RATE_LIMIT_CODE_ATTRS:
                    if key in arg and str(arg[key]).strip() == "429":
                        return True
        current = getattr(current, "__cause__", None) or getattr(
            current, "__context__", None
        )
    try:
        text = str(error or "").casefold()
    except Exception:
        return False
    if not text:
        return False
    return any(signal.casefold() in text for signal in _RATE_LIMIT_TEXT_SIGNALS)
