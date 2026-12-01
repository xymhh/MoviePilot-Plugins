# retry.py —— 上传重试策略表 + 429 退避 + 限流识别（策略部分移植自 CSX upload_policy.py；限流识别按 CSX core/failure.is_rate_limit_error 的逻辑）。
from __future__ import annotations

import random
from typing import Any, Callable, Dict, Mapping

#: 阶段 -> {attempts: 最多尝试次数, base_delay: 首次退避秒数,
#: factor: 指数底数, jitter: 抖动比例（±）}。
#: 次数与基数沿用 v1.17.0 各实现的既有值，只把散落的常量收拢到一张表：
#: init 3 次 / 2 秒起、每片 2 次 / 1 秒起、整文件 3 次 / 2 秒起、
#: 源盘 Range 读 3 次 / 0.5 秒起。
UPLOAD_RETRY_POLICY: Dict[str, Dict[str, float]] = {
    "init": {"attempts": 3, "base_delay": 2.0, "factor": 2.0, "jitter": 0.2},
    "part": {"attempts": 2, "base_delay": 1.0, "factor": 2.0, "jitter": 0.2},
    "file": {"attempts": 3, "base_delay": 2.0, "factor": 2.0, "jitter": 0.2},
    "range": {"attempts": 3, "base_delay": 0.5, "factor": 2.0, "jitter": 0.2},
}

#: 429/限流退避：5 秒起步、指数翻倍、±20% 抖动、上限 60 秒。
UPLOAD_429_BACKOFF: Dict[str, float] = {
    "base_delay": 5.0,
    "factor": 2.0,
    "jitter": 0.2,
    "max_delay": 60.0,
}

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
    else:
        base = entry["base_delay"]
        factor = entry["factor"]
        jitter = entry["jitter"]
    delay = base * (factor ** max(0, int(attempt) - 1))
    delay = min(delay, UPLOAD_RETRY_MAX_DELAY_SECONDS)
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
