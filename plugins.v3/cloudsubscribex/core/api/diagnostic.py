"""诊断导出：打包一次排查用的诊断包（只读，不改任何状态）。

3.9.7 P1-11：高级配置页「诊断导出」按钮的后端端点。返回：

* ``version``：插件版本（version.py 唯一事实来源）；
* ``config``：当前生效配置的脱敏快照（默认值 + 已保存值合并，凭证类
  键一律打成 ``***``，其余字符串值再过一遍 ``sanitize_error_text``，
  绝不含 Cookie / Token 明文）；
* ``logs``：最近日志节选（MP 日志文件尾部 100 行，同样脱敏；找不
  到日志文件句柄时为空并附注原因，不报错）；
* ``doctor``：复用体检（``api_vue_doctor``）的完整结果，不另起检查。

日志文件定位：先找标准库 logging 根 logger 的 FileHandler，再找
loguru（MP 的 ``app.log.logger``）的文件 sink；两者都没有时返回空
列表 + ``logs_note``，不抛错、不硬编码任何日志路径。
"""

from __future__ import annotations

import logging
import os
import re
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from app.log import logger

from ..config import UIConfig
from ..delegation import OwnerDelegator
from ..error_text import sanitize_error_text
from ...version import VERSION

#: 配置快照里必须打码的键名（子串匹配，不区分大小写）。api_id 不在
#: 内：它是公开标识（配对用），真正的凭证是 api_hash。
_SENSITIVE_KEY_RE = re.compile(
    r"(cookie|token|password|passwd|secret|user_key|userkey|"
    r"authorization|api_hash|session|credential|private)",
    re.IGNORECASE,
)

#: 日志节选：最多行数、每行最多字符、尾部读取上限。
LOG_TAIL_LINES = 100
LOG_LINE_MAX_CHARS = 500
LOG_TAIL_MAX_BYTES = 64 * 1024


def _redact_value(key: str, value: Any) -> Any:
    """单个配置值的脱敏：敏感键打码；字符串过 sanitize；超长截断。"""
    if _SENSITIVE_KEY_RE.search(str(key or "")):
        return "***"
    if isinstance(value, str):
        text = sanitize_error_text(value)
        if len(text) > 300:
            return text[:300] + "…（已截断）"
        return text
    if isinstance(value, list):
        return [_redact_value(key, item) for item in value[:50]]
    if isinstance(value, dict):
        return {str(k): _redact_value(f"{key}.{k}", v) for k, v in list(value.items())[:50]}
    return value


def _snapshot_config(owner: Any) -> Dict[str, Any]:
    """生效配置快照：默认值 + 已保存值 + 已应用值合并后脱敏。"""
    merged: Dict[str, Any] = dict(UIConfig.get_default_config())
    for source in (getattr(owner, "get_config", None),):
        try:
            stored = source() if callable(source) else None
        except Exception:  # noqa: BLE001
            stored = None
        if isinstance(stored, dict):
            merged.update(stored)
    applied = getattr(owner, "_applied_config", None)
    if isinstance(applied, dict):
        merged.update(applied)
    return {str(key): _redact_value(key, value) for key, value in merged.items()}


def _log_file_paths() -> List[str]:
    """从 logging / loguru 的文件句柄里找日志文件路径（去重保序）。"""
    paths: List[str] = []

    def _add(path: Any) -> None:
        if isinstance(path, str) and path and path not in paths and os.path.isfile(path):
            paths.append(path)

    try:
        for lg in (logging.getLogger(), logging.getLogger("moviepilot")):
            for handler in list(getattr(lg, "handlers", []) or []):
                _add(getattr(handler, "baseFilename", None))
    except Exception:  # noqa: BLE001
        pass
    try:
        from loguru import logger as loguru_logger

        core = getattr(loguru_logger, "_core", None)
        handlers = getattr(core, "handlers", {}) or {}
        for handler in handlers.values():
            sink = getattr(handler, "_sink", None)
            stream = getattr(sink, "_stream", None) or getattr(sink, "stream", None)
            _add(getattr(stream, "name", None))
            _add(getattr(sink, "name", None))
    except Exception:  # noqa: BLE001
        pass
    return paths


def _tail_file(path: str, max_bytes: int = LOG_TAIL_MAX_BYTES) -> List[str]:
    """读文件尾部，按行切分（读不到返回空列表，不抛错）。"""
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as handle:
            handle.seek(max(0, size - max_bytes))
            chunk = handle.read()
        text = chunk.decode("utf-8", errors="replace")
        lines = text.splitlines()
        # 从中间切入时首行可能是不完整行，丢掉。
        if size > max_bytes and lines:
            lines = lines[1:]
        return lines
    except Exception:  # noqa: BLE001
        return []


def _tail_logs(limit: int = LOG_TAIL_LINES) -> Tuple[List[str], str]:
    """最近日志节选（脱敏后）+ 来源说明。"""
    paths = _log_file_paths()
    if not paths:
        return [], "未找到日志文件句柄（logging / loguru 均无文件输出），日志节选为空"
    lines: List[str] = []
    for path in paths:
        lines.extend(_tail_file(path))
    lines = [sanitize_error_text(line[:LOG_LINE_MAX_CHARS]) for line in lines if line.strip()]
    return lines[-limit:], f"取自 {len(paths)} 个日志文件尾部，共 {len(lines)} 行中最近 {min(limit, len(lines))} 行"


class DiagnosticApi(OwnerDelegator):
    """诊断导出：版本 + 脱敏配置快照 + 最近日志节选 + 体检结果。"""

    def api_vue_diagnostic_export(self) -> dict:
        """导出诊断包（GET，只读；单项失败只让该项留空，不让整包 500）。"""
        owner = self._owner
        try:
            config = _snapshot_config(owner)
        except Exception as error:  # noqa: BLE001
            logger.warning(f"诊断导出：配置快照失败：{error}", exc_info=True)
            config = {"_error": f"配置快照失败：{type(error).__name__}"}
        try:
            logs, logs_note = _tail_logs()
        except Exception as error:  # noqa: BLE001
            logger.warning(f"诊断导出：日志节选失败：{error}", exc_info=True)
            logs, logs_note = [], f"日志节选失败：{type(error).__name__}"
        try:
            doctor = self.api_vue_doctor()
        except Exception as error:  # noqa: BLE001
            logger.warning(f"诊断导出：体检失败：{error}", exc_info=True)
            doctor = {"success": False, "message": f"体检执行失败：{error}"}
        return {
            "success": True,
            "data": {
                "version": VERSION,
                "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "config": config,
                "logs": logs,
                "logs_note": logs_note,
                "doctor": doctor,
            },
        }
