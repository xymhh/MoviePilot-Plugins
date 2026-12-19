"""Gopeed 专属下载策略（第 3 步 + 第 4 步）：多分享拆包选集 → Gopeed 下载 → 改名 → 落盘校验。

编排层在服务内：resolve 各分享 → ``domain.share_unpack`` 拆包选集 →
按分享回推 ``selectFiles``（R1.1：建任务前按新鲜解析复核、建任务后按
任务 meta 再复核名称 + 大小 + fid，失配立即删任务 fail fast）→ 建任务
→ 轮询到 done → 逐个校验落盘（大小校验）→ 下载后改名（第 4 步）→
返回本机路径（标准名；改名失败回落原名，MP 整理再认）。

- 下载只用 Gopeed：扩展失败 → 直链 Gopeed（resolve 出来的 ``req.url``），
  直链失败直接抛错，**不回落内置下载器**（Howard 2026-12-08 定）。
- 失败分类（R3.1）：超时 / 连接失败 / 429 / 5xx / 空解析结果是
  transient，可退避重试；401 鉴权 / 分享失效 / 无权限是 terminal，
  不重试；任务 error 状态是单文件 terminal（可走直链回落一次）。
- kill switch（R3.2）：连续 transient 不可用满 3 次、且首发 15 分钟
  未恢复 → 跳闸，后续调用直接失败并通知一次；冷却 15 分钟后自动复位。
- 幂等（R2.3）：按来源、分享、fid、原名和大小持久记录完成凭据；
  复用前核对文件大小、inode 与 mtime，重启后也可恢复。未知旧文件
  保留并用稳定后缀另下；仅同一 Gopeed 暂停任务可继续写半成品。
- 批次部分失败：收齐各文件结果后抛 ``GopeedPartialDownloadError``，
  附成功文件与逐项错误；落盘记录回调失败时禁止交给 MP 整理。
- 并发（R3.3）：单账号，每账号并发闸门 = ``max_concurrent_tasks``
  （默认 5，Howard 实测包络）。
- 改名（第 4 步）：下载后、返回路径前，按 TMDB 媒体信息 + MP 重命名
  模板算标准集名（只改文件名，不动目录）；算不出 / 目标已存在 /
  改名失败都回落原名、不抛错。交 MP 整理复用现有链路，不在
  downloader 层调 manual_transfer / do_transfer、不 import subscribe：
  transfer_engine 的 ``_run_downloader_source`` 把实际落盘路径记为
  ``method="download_only"`` + ``result_local_path``，再由
  ``_transfer_file_impl`` 调 ``mp_organize.trigger_mp_organize``。
- 不碰 ``app.*``（模块级只 import 标准库 + domain 协议 / 纯函数 +
  同包客户端异常；改名用的 MediaChain / MetaInfo /
  FileManagerModule 只在默认解析器与命名器里懒加载）；日志懒加载
  + try/兜底。
- 安全约束：直链（``req.url``）、令牌绝不写日志、历史、通知或异常
  消息；日志里只有分享链接、文件名、大小与任务 ID。
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import stat
import subprocess as subprocess  # compatibility for callers patching the shared probe runner
import tempfile
import threading
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from contextlib import ExitStack
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from ...domain.gopeed import GopeedClientProtocol
from ...domain.download_space import reserve_download_space, check_download_free_bytes
from ...domain.share_unpack import (
    group_selected_by_share,
    parse_episode,
    unpack_shares,
)
from ..base import normalize_file_info
from .client import GopeedError, GopeedPaused, GopeedStopped
from .media_naming import _VIDEO_SUFFIXES, _sanitize_name, _stream_name

try:
    from app.log import logger
except Exception:  # noqa: BLE001 - 测试桩环境无 app.*，退回标准日志
    import logging

    logger = logging.getLogger(__name__)

__all__ = [
    "GopeedDownloadService",
    "GopeedKillSwitch",
    "GopeedPartialDownloadError",
    "resolve_gopeed_download_dir",
]


def resolve_gopeed_download_dir(configured: Any, client: Any) -> str:
    """解析 Gopeed 侧实际下载目录（存量配置自愈）。

    ``gopeed_download_path`` 为空或仍是旧默认 ``/downloads`` 时，读一次
    Gopeed ``/api/v1/config`` 的 ``downloadDir`` 作为实际值；Gopeed
    离线、无 token、接口报错或返回空都保留原值。已是其它值（含
    ``/app/Downloads``）不发起请求。
    """
    value = str(configured or "").strip()
    if value and value != "/downloads":
        return value
    getter = getattr(client, "download_dir", None)
    if not callable(getter):
        return value
    try:
        detected = str(getter() or "").strip()
    except Exception as error:  # noqa: BLE001 - 识别失败不阻塞插件
        logger.warning(
            f"Gopeed 下载目录自动识别失败，保留配置值 "
            f"{value or '<空>'}：{error}"
        )
        return value
    if detected:
        logger.info(
            f"Gopeed 下载目录自动识别：{detected}"
            f"（配置值 {value or '<空>'}）"
        )
        return detected
    return value

#: 瞬时失败的标志（出现在 GopeedError 消息里时可退避重试）。
_TRANSIENT_MARKERS = (
    "超时",
    "context deadline exceeded",
    "连接 Gopeed 失败",
    "HTTP 429",
    "HTTP 502",
    "HTTP 503",
    "HTTP 504",
    "解析结果为空",
)

#: 目录名里的季号标记，如 "21806-极恶老大 S2" 里的 S2。
_SEASON_IN_DIR_RE = re.compile(r"[Ss](\d{1,2})\b")
#: 目录名前导的数字编号前缀，如 "21806-极恶老大" 里的 "21806-"。
_LEADING_NUM_PREFIX_RE = re.compile(r"^\d+\s*[-_]\s*")
#: 纯数字文件名，如 "4.mp4" 的 stem "4"。
_BARE_DIGITS_RE = re.compile(r"^(\d{1,3})$")


def _redact_text(value: Any, limit: int = 200) -> str:
    """外部错误文本脱敏，避免 token/cookie/直链进日志或通知。"""
    context = ""
    if isinstance(value, GopeedError) and value.request_context:
        # 给诊断关联预留长度；先截原因，再附上下文，总摘要仍受 limit 约束。
        context = _redact_text(value.request_context, max(0, limit - 2))
        value = value.reason
    text = str(value or "").strip().replace("\n", " ")
    text = re.sub(r"https?://\S+", "<url>", text, flags=re.I)
    text = re.sub(r"(?i)((?:proxy-)?authorization)\s*[:=]\s*(?:bearer|basic)\s+\S+", r"\1=<redacted>", text)
    text = re.sub(r"(?i)(token|cookie|authorization|secret|password)([^=:\s]*)\s*[:=]\s*\S+", r"\1\2=<redacted>", text)
    suffix = f"（{context}）" if context else ""
    return (text[:max(0, limit - len(suffix))] + suffix)[:limit]


def _safe_int(value: Any) -> int:
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError):
        return 0


def _classify_error(error: BaseException) -> str:
    """把一次失败分成 transient / terminal / auth 三类。

    transient 可退避重试；terminal（分享失效、无权限、任务 error 等）
    不重试；auth（401 / 1001）是配置问题，不重试也不触发 kill switch。
    """
    # 请求标识/任务摘要可能包含 401、1001；它们不参与失败分类。
    text = error.reason if isinstance(error, GopeedError) else str(error or "")
    if "401" in text or "鉴权失败" in text or "1001" in text:
        return "auth"
    if "HTTP 5" in text:
        return "transient"
    if any(marker in text for marker in _TRANSIENT_MARKERS):
        return "transient"
    return "terminal"


def _direct_link(
    req: Any,
) -> tuple[str, Dict[str, str], Dict[str, Any]]:
    """从 resolve 文件项的 ``req`` 里取直链 URL、请求头与 labels。

    ``req`` 是 Gopeed 的不透明请求结构，只读 ``url`` /
    ``extra.header`` / ``labels``；缺失时返回空串/空字典。``labels``
    会原样带进 Gopeed 任务，扩展 ``onStart`` 靠 ``labels.fid`` 在直链
    过期时刷新（2026-12-09：Gopeed 2.0 建分享任务会把分享页 HTML
    当成文件下完，改为用 resolve 出的直链建任务）。
    """
    if not isinstance(req, dict):
        return "", {}, {}
    url = str(req.get("url") or "").strip()
    headers: Dict[str, str] = {}
    extra = req.get("extra")
    if isinstance(extra, dict):
        raw_headers = extra.get("header")
        if isinstance(raw_headers, dict):
            headers = {str(k): str(v) for k, v in raw_headers.items()}
    raw_labels = req.get("labels")
    labels = dict(raw_labels) if isinstance(raw_labels, dict) else {}
    return url, headers, labels


def _file_id(entry: Dict[str, Any]) -> str:
    direct = str(entry.get("file_id") or entry.get("id") or "")
    request = entry.get("req")
    labels = request.get("labels") if isinstance(request, dict) else None
    return direct or (str(labels.get("fid") or "") if isinstance(labels, dict) else "")


def _file_matches(entry: Any, name: str, size: int, file_id: str) -> bool:
    """R1.1 复核：名称 + 大小必须相等；fid 两边都有时也必须相等。"""
    if not isinstance(entry, dict):
        return False
    if str(entry.get("name") or "") != str(name or ""):
        return False
    if _safe_int(entry.get("size")) != max(0, int(size or 0)):
        return False
    entry_fid = _file_id(entry)
    if file_id and entry_fid and entry_fid != file_id:
        return False
    return True


def _default_mediainfo_resolver(tmdbid: int, mtype_hint: str) -> Any:
    """按 tmdbid 取 TMDB MediaInfo（默认解析器，懒加载 MP 链）。

    走进程内 ``MediaChain.tmdb_info`` / ``get_tmdbinfo``（与
    ``core/downloader_view.py`` 的海报解析同款，不直接调 TMDB 公网）；
    先按 ``mtype_hint``（tv/movie）取，取不到再换另一类型试一次；
    任何异常都返回 None（调用方不改名、原名落盘，MP 整理再认）。
    """
    try:
        key = int(tmdbid or 0)
    except (TypeError, ValueError):
        return None
    if key <= 0:
        return None
    try:
        from app.chain.media import MediaChain

        chain = MediaChain()
    except Exception as error:  # noqa: BLE001 - 链不可用只回落不改名
        logger.debug(f"Gopeed 改名：MediaChain 不可用：{error}", exc_info=True)
        return None
    hints = [str(mtype_hint or "").strip().lower()]
    for other in ("tv", "movie"):
        if other not in hints:
            hints.append(other)
    for hint in hints:
        mtype = hint if hint in ("tv", "movie") else None
        for fetcher_name in ("tmdb_info", "get_tmdbinfo"):
            fetcher = getattr(chain, fetcher_name, None)
            if not callable(fetcher):
                continue
            for kwargs in (
                {"tmdbid": key, "mtype": mtype},
                {"tmdbid": key},
            ):
                try:
                    info = fetcher(**kwargs)
                except TypeError:
                    continue
                except Exception:  # noqa: BLE001 - 单次取数失败换下一组参数
                    info = None
                if info:
                    return info
    return None


def _default_namer(
    display_name: str,
    season: Optional[int],
    episode: Optional[int],
    mediainfo: Any,
) -> Optional[str]:
    """按 MP 重命名模板算标准集名（默认命名器，只取文件名部分）。

    与 ``library/naming.py`` 的 ``_platform_rename_path`` 同款核心
    （MetaInfo + ``FileManagerModule.recommend_name``），只取返回的相对
    路径里的文件名——文件仍落在本目录，媒体库路径由 MP 整理算。
    算不出 / 异常时返回 None（调用方原名落盘）。
    """
    if mediainfo is None:
        return None
    try:
        from app.core.metainfo import MetaInfo
        from app.modules.filemanager import FileManagerModule
    except Exception as error:  # noqa: BLE001 - 命名模块不可用只回落原名
        logger.debug(f"Gopeed 改名：MP 命名模块不可用：{error}", exc_info=True)
        return None
    try:
        meta = MetaInfo(str(display_name or ""))
        media_type = getattr(mediainfo, "type", None)
        if media_type is not None:
            meta.type = media_type
        year = getattr(mediainfo, "year", None)
        if year:
            meta.year = year
        if season is not None:
            meta.begin_season = int(season)
        if episode is not None:
            setter = getattr(meta, "set_episode", None)
            if callable(setter):
                setter(int(episode))
            else:
                meta.begin_episode = int(episode)
        relative_name = FileManagerModule.recommend_name(meta, mediainfo)
        if not isinstance(relative_name, str) or not relative_name.strip():
            return None
        return Path(relative_name).name
    except Exception as error:  # noqa: BLE001 - 算名失败只回落原名
        logger.debug(f"Gopeed 改名：算标准名失败：{error}", exc_info=True)
        return None


class GopeedKillSwitch(RuntimeError):
    """Gopeed kill switch 已跳闸：连续不可用达到阈值，后续调用直接失败。"""


class _DownloadSpaceError(GopeedError):
    """容量不足或不可核实时，停止本批新增下载。"""


class GopeedPartialDownloadError(GopeedError):
    """批次有失败；保留逐文件成功结果，调用方仍须按失败状态结束批次。"""

    def __init__(self, result: Dict[str, Any]) -> None:
        self.partial_result = result
        self.result = result
        self.files = list(result.get("files") or [])
        self.failures = list(result.get("failures") or [])
        self.handoff_blocked = bool(result.get("handoff_blocked"))
        details = "; ".join(
            f"{_redact_text(item.get('name'))}: {_redact_text(item.get('error'))}"
            for item in self.failures[:3]
        )
        super().__init__(
            f"Gopeed 下载批次失败：已完成 {len(self.files)} 个，"
            f"失败 {len(self.failures)} 项" + (f"（{details}）" if details else "")
        )


def _local_source_key(
    source: str, share_url: str, name: str, size: int, file_id: str = "",
    sha1: str = "", md5: str = "",
) -> str:
    """来源身份只存摘要，不把分享口令、直链或请求头写入本地凭据。"""
    raw = json.dumps(
        [source, share_url, file_id, name, _safe_int(size), sha1.upper(), md5.upper()],
        ensure_ascii=False, separators=(",", ":"),
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


class _LocalDownloadState:
    """每来源一个小凭据：路径预留 + 已完成文件的大小、inode 和 mtime。

    只认本版本写过的完成凭据；未知同名文件即使大小相等也不复用或覆盖。
    路径 claim 用独占创建，使不同来源的并发下载不会选中同一个文件名。
    """

    _guard = threading.Lock()
    _locks: Dict[tuple[str, str], Any] = {}

    def __init__(self, dest_dir: str, source_key: str, size: int) -> None:
        self.root = Path(dest_dir).resolve()
        self.key = source_key
        self.size = _safe_int(size)
        self.directory = self.root / ".csx-downloads"
        self.receipt = self.directory / f"{source_key}.json"
        with self._guard:
            self.lock = self._locks.setdefault((str(self.root), source_key), threading.RLock())

    @staticmethod
    def _read(path: Path) -> Dict[str, Any]:
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
            return value if isinstance(value, dict) else {}
        except (OSError, ValueError):
            return {}

    @staticmethod
    def _signature(path: Path) -> Dict[str, int]:
        try:
            info = path.lstat()
            if not stat.S_ISREG(info.st_mode) or info.st_size <= 0:
                return {}
            return {
                "size": info.st_size, "device": info.st_dev,
                "inode": info.st_ino, "mtime_ns": info.st_mtime_ns,
            }
        except OSError:
            return {}

    def _path(self, name: Any) -> Optional[Path]:
        text = str(name or "")
        if not text or text in {".", ".."} or Path(text).name != text:
            return None
        return self.root / text

    def _record(self) -> Dict[str, Any]:
        record = self._read(self.receipt)
        if (record.get("version") != 1 or record.get("source_key") != self.key
                or record.get("expected_size") != self.size):
            return {}
        return record

    def _save(self, record: Dict[str, Any]) -> None:
        self.directory.mkdir(parents=True, exist_ok=True)
        temporary = ""
        try:
            with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=self.directory,
                prefix=".receipt-", delete=False,
            ) as handle:
                temporary = handle.name
                json.dump(record, handle, ensure_ascii=False)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, self.receipt)
        finally:
            if temporary:
                Path(temporary).unlink(missing_ok=True)

    def ready(self) -> str:
        record = self._record()
        if record.get("state") != "complete":
            return ""
        signature = record.get("signature")
        if not signature or (self.size > 0 and signature.get("size") != self.size):
            return ""
        # 先存改名前的文件身份和预定标准名，跨改名崩溃也能核对同一 inode。
        for name in (record.get("name"), record.get("rename_to")):
            path = self._path(name)
            if path is not None and self._signature(path) == signature:
                return str(path)
        return ""

    def select(self, name: str, resumable: Optional[Callable[[str], bool]] = None) -> str:
        hit = self.ready()
        if hit:
            return hit
        self.directory.mkdir(parents=True, exist_ok=True)
        record = self._record()
        pending = self._path(record.get("name"))
        base = self._path(name)
        if base is None:
            raise GopeedError("本地下载目标文件名无效")
        candidates = [pending] if pending is not None else []
        candidates.append(base)
        candidates.extend(
            base.with_name(
                f"{base.stem} (csx-{self.key[:12]}{('-' + str(index)) if index else ''}){base.suffix}"
            )
            for index in range(1000)
        )
        for candidate in candidates:
            digest = hashlib.sha256(candidate.name.encode("utf-8")).hexdigest()
            claim = self.directory / f"path-{digest}.json"
            owner = self._read(claim)
            occupied = any(os.path.lexists(str(candidate) + suffix) for suffix in ("", ".bin", ".gopeed"))
            ours = owner.get("source_key") == self.key
            if occupied and not (
                ours and record.get("state") == "pending" and candidate == pending
                and resumable is not None and resumable(str(candidate))
            ):
                continue
            if not ours:
                if claim.exists():
                    continue
                try:
                    with claim.open("x", encoding="utf-8") as handle:
                        json.dump({"version": 1, "source_key": self.key}, handle)
                        handle.flush()
                        os.fsync(handle.fileno())
                except FileExistsError:
                    continue
            self._save({
                "version": 1, "source_key": self.key, "expected_size": self.size,
                "state": "pending", "name": candidate.name,
            })
            return str(candidate)
        raise GopeedError("本地下载目标同名冲突过多，未覆盖已有文件")

    def owns_link_pair(self, current: Path, target: Path) -> bool:
        """只允许继续本任务已登记、两个文件名仍指向同一落盘文件的改名。"""
        record = self._record()
        signature = record.get("signature")
        claim = self.directory / f"path-{hashlib.sha256(target.name.encode('utf-8')).hexdigest()}.json"
        return bool(signature and record.get("state") == "complete"
                    and record.get("naming_stage") == "rename"
                    and self._path(record.get("name")) == current
                    and self._path(record.get("rename_to")) == target
                    and self._read(claim).get("source_key") == self.key
                    and self._signature(current) == self._signature(target) == signature)

    def reserve_rename(self, name: str) -> bool:
        """标准名也遵守下载路径预留，避免撞上尚未创建文件的并发任务。"""
        target = self._path(name)
        if target is None or any(os.path.lexists(str(target) + suffix) for suffix in ("", ".bin", ".gopeed")):
            return False
        claim = self.directory / f"path-{hashlib.sha256(name.encode('utf-8')).hexdigest()}.json"
        owner = self._read(claim)
        if owner.get("source_key") == self.key:
            return True
        try:
            with claim.open("x", encoding="utf-8") as handle:
                json.dump({"version": 1, "source_key": self.key}, handle)
                handle.flush()
                os.fsync(handle.fileno())
            return True
        except OSError:
            return False

    def complete(self, path: str, rename_to: str = "", *, naming_stage: str = "") -> None:
        target = Path(path)
        signature = self._signature(target)
        if target.parent.resolve() != self.root or not signature:
            raise GopeedError("本地下载完成凭据校验失败：落盘位置无效或文件为空")
        if self.size > 0 and signature["size"] != self.size:
            raise GopeedError("本地下载完成凭据校验失败：文件大小不符")
        self._save({
            "version": 1, "source_key": self.key, "expected_size": self.size,
            "state": "complete", "name": target.name,
            "rename_to": rename_to, "signature": signature, "naming_stage": naming_stage,
        })


class GopeedDownloadService:
    """Gopeed 下载服务：多分享拆包选集 + 单文件下载（Downloader 协议）。

    构造参数：

    - ``client``：Gopeed 客户端（按 ``domain.gopeed`` 协议调用，
      测试传假客户端，不走真实网络）。
    - ``download_dir``：默认落盘目录（MP 侧，``cross_transfer_download_path``，
      默认 ``/downloads``）：校验、改名、台账、返回的 landed、MP 整理链
      全程都用这个 MP 路径。
    - ``gopeed_download_dir``：Gopeed 容器内下载目录（``gopeed_download_path``，
      默认 ``/app/Downloads``）。Gopeed 与 MP 共用一个宿主下载目录，
      只是容器里名字不同（Gopeed /app/Downloads，MP /downloads）：
      建任务时 opts.path 必须用 Gopeed 路径，否则 Gopeed 白名单
      （whiteDownloadDirs 只有 /app/Downloads）会拦下任务；为空时
      不做翻译（向后兼容）。
    - ``connections``：任务级连接数（>0 才显式传，默认 0 = 沿用服务端全局）。
    - ``max_concurrent_tasks``：每账号并发闸门（默认 5）。
    - ``residue_cleanup``：失败时是否删 Gopeed 任务并清残留（默认开）。
    - ``on_kill_switch``：跳闸时调一次的回调（接 MP 通知，默认只记日志）。
    - ``retry_attempts`` / ``retry_backoff_base``：transient 重试次数
      （默认 3）与退避基数（秒，默认 1.0，按 1/2/4 指数退避）。
    - ``kill_switch_trips`` / ``kill_switch_window_seconds`` /
      ``kill_switch_cooldown_seconds``：连续 transient 满 N 次、且首发
      满 window 秒未恢复 → 跳闸；跳闸后 cooldown 秒自动复位
      （默认 3 次 / 900 秒 / 900 秒，即 Copaw 建议值）。
    - ``resolve_retries``：单次 resolve 的 transient 重试次数（默认 3）。
    - ``mediainfo_resolver``：按 tmdbid 取 MediaInfo 的回调
      ``(tmdbid, mtype_hint) -> MediaInfo | None``，默认走进程内
      MediaChain（第 4 步改名用）；返回 None 或抛错时不改名。
    - ``namer``：算标准集名的回调
      ``(display_name, season, episode, mediainfo) -> str | None``，
      默认走 MP 重命名模板（只取文件名）；返回 None / 空串时不改名。
    - ``time_fn`` / ``sleep_fn``：时钟与睡眠注入（默认单调时钟与
      ``time.sleep``，测试可注入假时钟跳过等待）。
    """

    def __init__(
        self,
        client: GopeedClientProtocol,
        download_dir: str = "/downloads",
        gopeed_download_dir: str = "",
        connections: int = 0,
        max_concurrent_tasks: int = 5,
        residue_cleanup: bool = True,
        on_kill_switch: Optional[Callable[[str], None]] = None,
        retry_attempts: int = 3,
        retry_backoff_base: float = 1.0,
        kill_switch_trips: int = 3,
        kill_switch_window_seconds: float = 900.0,
        kill_switch_cooldown_seconds: float = 900.0,
        resolve_retries: int = 3,
        task_timeout_seconds: float = 3600.0,
        mediainfo_resolver: Optional[Callable[[int, str], Any]] = None,
        namer: Optional[
            Callable[[str, Optional[int], Optional[int], Any], Optional[str]]
        ] = None,
        time_fn: Optional[Callable[[], float]] = None,
        sleep_fn: Optional[Callable[[float], None]] = None,
    ) -> None:
        self._client = client
        self._download_dir = str(download_dir or "/downloads").strip() or "/downloads"
        # Gopeed 侧根目录：空 = 不翻译（向后兼容）；与 MP 根相同时也不翻译。
        self._gopeed_download_dir = str(gopeed_download_dir or "").strip()
        self._connections = max(0, int(connections or 0))
        self._max_concurrent_tasks = max(1, int(max_concurrent_tasks or 5))
        self._residue_cleanup = bool(residue_cleanup)
        self._on_kill_switch = on_kill_switch
        self._retry_attempts = max(1, int(retry_attempts or 3))
        self._retry_backoff_base = max(0.0, float(retry_backoff_base or 0.0))
        self._kill_switch_trips = max(1, int(kill_switch_trips or 3))
        self._kill_switch_window = max(0.0, float(kill_switch_window_seconds or 0.0))
        self._kill_switch_cooldown = max(
            0.0, float(kill_switch_cooldown_seconds or 0.0)
        )
        self._resolve_retries = max(1, int(resolve_retries or 3))
        self._task_timeout = max(60.0, float(task_timeout_seconds or 3600.0))
        self._mediainfo_resolver = (
            mediainfo_resolver or _default_mediainfo_resolver
        )
        self._namer = namer or _default_namer
        self._time = time_fn or time.monotonic
        self._sleep = sleep_fn or time.sleep
        self._lock = threading.Lock()
        self._download_sem = threading.BoundedSemaphore(self._max_concurrent_tasks)
        self._rename_locks: Dict[str, threading.Lock] = {}
        # 幂等台账：幂等键 → 已落盘路径（内存，进程内有效）。
        self._ledger: Dict[str, str] = {}
        # 任务台账：task_id → 目标文件（R2.3，失败时按它清理）。
        self._task_ledger: Dict[str, str] = {}
        self._landing_fault = ""
        # kill switch 状态：连续 transient 计数、首发时间、跳闸时间。
        self._unavailable_count = 0
        self._unavailable_since: Optional[float] = None
        self._kill_tripped_at: Optional[float] = None

    # -- kill switch --

    def _check_kill_switch(self) -> None:
        """跳闸时直接失败（冷却期过后自动复位）。"""
        if self._landing_fault:
            raise GopeedError(self._landing_fault)
        if self._kill_tripped_at is None:
            return
        now = self._time()
        if now - self._kill_tripped_at >= self._kill_switch_cooldown:
            self._kill_tripped_at = None
            self._unavailable_count = 0
            self._unavailable_since = None
            logger.info("Gopeed kill switch 已自动复位（冷却期结束）")
            return
        raise GopeedKillSwitch(
            "Gopeed 不可用已跳闸，"
            f"{int(now - self._kill_tripped_at)} 秒前触发，"
            "请稍后重试"
        )

    def _record_unavailable(self) -> None:
        """记一次 transient 不可用；满阈值且跨满窗口即跳闸并通知一次。"""
        now = self._time()
        with self._lock:
            if self._unavailable_since is None:
                self._unavailable_since = now
            self._unavailable_count += 1
            count = self._unavailable_count
            since = self._unavailable_since
            tripped = self._kill_tripped_at is not None
        if tripped or count < self._kill_switch_trips:
            return
        if since is None or now - since < self._kill_switch_window:
            return
        with self._lock:
            if self._kill_tripped_at is not None:
                return
            self._kill_tripped_at = now
        message = (
            "Gopeed 连续不可用已跳闸："
            f"{count} 次 transient 失败，首发 {int(now - since)} 秒前"
        )
        logger.error(message)
        if self._on_kill_switch is not None:
            try:
                self._on_kill_switch(message)
            except Exception:  # noqa: BLE001 - 通知失败不得影响下载主流程
                logger.debug("Gopeed kill switch 通知回调失败", exc_info=True)

    def _record_success(self) -> None:
        """一次成功调用：清掉连续不可用计数（跳闸本身只按冷却复位）。"""
        with self._lock:
            self._unavailable_count = 0
            self._unavailable_since = None

    # -- 下载后改名（第 4 步） --

    def _standard_name(
        self,
        display_name: str,
        season: Optional[int],
        episode: Optional[int],
        mediainfo: Any,
    ) -> str:
        """给一个选中文件算标准集名；算不出返回空串（调用方原名落盘）。"""
        if mediainfo is None:
            return ""
        try:
            result = self._namer(display_name, season, episode, mediainfo)
        except Exception:  # noqa: BLE001 - 命名失败只回落原名
            logger.debug(
                f"Gopeed 改名失败，回落原名：{display_name}", exc_info=True
            )
            return ""
        if not isinstance(result, str):
            return ""
        result = Path(result).name
        source_suffix = Path(str(display_name or "")).suffix
        # 模板可能带错后缀或重复后缀。只剥离末尾的视频扩展名，保留 H.265、DDP5.1 等标签。
        if source_suffix.lower() in _VIDEO_SUFFIXES:
            while Path(result).suffix.lower() in _VIDEO_SUFFIXES:
                result = Path(result).stem
            if not result or result in {".", ".."}:
                return ""
            result += source_suffix
        elif source_suffix and Path(result).suffix.lower() != source_suffix.lower():
            result += source_suffix
        return _sanitize_name(result, download_task=False)

    def _rename_landed(self, landed: str, rename_to: str, state: Optional[_LocalDownloadState] = None) -> str:
        """把已落盘文件改成标准名，返回最终路径。

        目标已存在 / 改名失败时返回原路径，不覆盖、不抛错（MP 整理
        会再认）；同目录硬链接独占创建目标后移除原名，避免检查后覆盖竞态。
        """
        target_name = _sanitize_name(rename_to, download_task=False)
        if not target_name or target_name in {".", ".."}:
            return landed
        current = Path(landed)
        if current.name == target_name:
            return landed
        target = current.with_name(target_name)
        with self._rename_locks.setdefault(str(target), threading.Lock()):
            if state is not None and os.path.lexists(target) and state.owns_link_pair(current, target):
                current.unlink()
                return str(target)
            if os.path.lexists(target) or (state is not None and not state.reserve_rename(target_name)):
                logger.warning(
                    f"Gopeed 改名跳过（目标已存在或被预留）：{current.name} -> {target_name}"
                )
                return landed
            try:
                os.link(current, target)
            except OSError as error:
                logger.warning(f"Gopeed 创建目标失败，保留原名：{_redact_text(error)}")
                return landed
            if state is not None and not state.owns_link_pair(current, target):
                raise GopeedError("改名期间文件身份已变更，保留两个路径")
            try:
                current.unlink()
            except OSError as error:
                if state is not None:
                    raise GopeedError("改名尚未完成，保留凭据待恢复") from error
                logger.warning(
                    f"Gopeed 改名失败，回落原名：{current.name}：{_redact_text(error)}"
                )
                return landed
        logger.info(f"Gopeed 下载后改名：{current.name} -> {target_name}")
        return str(target)

    # -- 幂等与落盘校验 --

    @staticmethod
    def _idempotency_key(share_url: str, name: str, size: int) -> str:
        """每文件幂等键：sha1(分享 | 名称 | 大小)，重试不重复下载。"""
        raw = f"{share_url}\n{name}\n{max(0, int(size or 0))}".encode("utf-8")
        return hashlib.sha256(raw).hexdigest()[:16]

    @staticmethod
    def _size_matches(path: Any, expected_size: int) -> bool:
        """目标文件存在且大小相符（期望大小 <=0 时只要求文件非空）。"""
        try:
            target = Path(str(path or ""))
            if not target.is_file():
                return False
            actual = target.stat().st_size
            if expected_size > 0:
                return actual == expected_size
            return actual > 0
        except (OSError, ValueError):
            return False

    def _verify_landed(self, path: str, expected_size: int) -> str:
        """落盘校验：文件存在、大小相符、非空（照 V2 _verify_landed）。"""
        target = Path(str(path or ""))
        if not target.is_file():
            raise GopeedError(f"Gopeed 任务完成但本机未见文件：{path}")
        actual = target.stat().st_size
        if expected_size > 0 and actual != expected_size:
            raise GopeedError(
                f"Gopeed 下载文件大小不符：{path}，"
                f"期望 {expected_size}，实际 {actual}"
            )
        if actual <= 0:
            raise GopeedError(f"Gopeed 下载为空文件：{path}")
        return str(target)

    def find_task_id_by_path(self, expected_path: str) -> str:
        """按 MP 侧预期落盘路径反查进行中的 Gopeed 任务 id（暂停/恢复用）。

        台账只记本服务建的任务；暂停时条目保留、成功/失败时才删，
        所以暂停中的任务也能查到。找不到返回空串。
        """
        wanted = str(expected_path or "").strip()
        if not wanted:
            return ""
        with self._lock:
            for task_id, path in self._task_ledger.items():
                if str(path or "").strip() == wanted:
                    return str(task_id or "")
        return ""

    def pause_task(self, task_id: str) -> None:
        """暂停一个 Gopeed 任务（保留任务与半成品，断点续传用）。"""
        self._client.pause_task(task_id)

    def continue_task(self, task_id: str) -> None:
        """继续一个已暂停的 Gopeed 任务。"""
        self._client.continue_task(task_id)

    def _find_paused_task(self, expected_path: str) -> str:
        """按落盘路径找已暂停的 Gopeed 任务 id；没有或状态不对返回空串。

        只认 Gopeed 侧状态确实为 pause 的任务：台账里可能还留着已
        完成/失败的残留条目（成功后删记录失败时），续错任务会把文件
        下错。读不到任务快照时按没有处理（调用方走新建任务）。
        """
        task_id = self.find_task_id_by_path(expected_path)
        if not task_id:
            return ""
        try:
            task = self._client.get_task(task_id)
        except Exception:  # noqa: BLE001 - 读不到快照就不续传
            logger.debug(
                f"Gopeed 暂停任务快照读取失败，不续传：task_id={task_id}",
                exc_info=True,
            )
            return ""
        if str((task or {}).get("status") or "").strip().lower() != "pause":
            return ""
        return task_id

    def cleanup_task(self, task_id: str, expected_path: str) -> None:
        """清残留：删 Gopeed 任务记录（不删文件），删半成品 / .bin。

        只在失败 / 中断路径调用；成功落盘后不经过这里。
        """
        if task_id:
            try:
                self._client.delete_task(task_id, force=False)
            except Exception:  # noqa: BLE001 - 清理失败只记日志
                logger.debug(
                    f"清理 Gopeed 任务记录失败：task_id={task_id}",
                    exc_info=True,
                )
        if not self._residue_cleanup or not expected_path:
            return
        for candidate in (
            str(expected_path) + ".bin",
            str(expected_path) + ".gopeed",
        ):
            try:
                target = Path(candidate)
                if target.is_file():
                    target.unlink()
                    logger.debug(f"已清理 Gopeed 残留文件：{candidate}")
            except OSError:
                logger.debug(
                    f"清理 Gopeed 残留文件失败：{candidate}", exc_info=True
                )

    # -- 解析与选集 --

    def _resolve_with_retry(self, share_url: str) -> Dict[str, Any]:
        """解析一个分享：transient / 空结果退避重试，terminal 直接抛错。"""
        last_error: Optional[BaseException] = None
        for attempt in range(self._resolve_retries):
            try:
                result = self._client.resolve(share_url)
            except GopeedStopped:
                raise
            except InterruptedError:
                raise
            except Exception as error:  # noqa: BLE001 - 分类后决定重试与否
                if _classify_error(error) != "transient":
                    raise
                self._record_unavailable()
                last_error = error
                if attempt + 1 < self._resolve_retries:
                    self._sleep(self._retry_backoff_base * (2**attempt))
                    continue
                raise
            files = result.get("files") or [] if isinstance(result, dict) else []
            if files:
                self._record_success()
                return result if isinstance(result, dict) else {"files": files}
            # 空结果（扩展首次调用偶发）：当 transient 处理。
            self._record_unavailable()
            last_error = GopeedError("Gopeed 解析结果为空，稍后重试")
            if attempt + 1 < self._resolve_retries:
                self._sleep(self._retry_backoff_base * (2**attempt))
        if last_error is not None:
            raise last_error
        raise GopeedError("Gopeed 解析结果为空，稍后重试")

    @staticmethod
    def _enrich_for_unpack(file: Dict[str, Any]) -> Dict[str, Any]:
        """给拆包选集准备文件名：原名能解析就原样，否则借目录名补上下文。

        夸克分享常见形态是目录名带剧名与季号（“21806-极恶老大 S2”）、
        文件只有集号（“4.mp4”）：此时合成“极恶老大 S02E04.mp4”再喂
        拆包；合成不出时原样返回，由拆包放进未识别清单。合成名只用于
        选集分组与后续改名，下载与复核永远用原始文件名。
        """
        orig = dict(file) if isinstance(file, dict) else {}
        name = str(orig.get("name") or "")
        display = name
        try:
            if name and not parse_episode(name):
                path = str(orig.get("path") or "")
                dir_name = path.rsplit("/", 1)[-1].strip()
                season_match = _SEASON_IN_DIR_RE.search(dir_name)
                stem = os.path.splitext(name)[0].strip()
                episode_match = _BARE_DIGITS_RE.match(stem)
                if season_match and episode_match:
                    season = int(season_match.group(1))
                    title = dir_name[: season_match.start()].strip()
                    title = _LEADING_NUM_PREFIX_RE.sub("", title).strip(" -_")
                    episode = int(episode_match.group(1))
                    ext = os.path.splitext(name)[1]
                    if title and episode > 0:
                        display = f"{title} S{season:02d}E{episode:02d}{ext}"
        except Exception:  # noqa: BLE001 - 合成失败就原样返回
            display = name
        return {
            "name": display,
            "size": _safe_int(orig.get("size")),
            "id": _file_id(orig),
            "file_id": _file_id(orig),
            "path": str(orig.get("path") or ""),
        }

    # -- 单文件下载 --

    def _verify_task_meta(
        self,
        task_id: str,
        index: Optional[int],
        expected_name: str,
        expected_size: int,
    ) -> None:
        """建任务后复核（R1.1 第二道）：按任务 meta 核对选中文件。

        扩展在建任务时又解析一次，两次解析的顺序可能不同：以 meta 里
        该序号的文件为准，名称或大小对不上就 fail fast（调用方删任务）。
        meta 未带文件清单时无法复核，记 warning 后放行（e2e 再验形状）。
        """
        try:
            task = self._client.get_task(task_id)
        except Exception as error:  # noqa: BLE001 - meta 读不到时放行
            logger.warning(
                "Gopeed 任务 meta 读取失败，跳过建任务后复核："
                f"task_id={task_id}（{type(error).__name__}）"
            )
            return
        meta = task.get("meta") if isinstance(task.get("meta"), dict) else {}
        res = meta.get("res") if isinstance(meta.get("res"), dict) else {}
        files = res.get("files") if isinstance(res.get("files"), list) else None
        if files is None:
            if res.get("name") or res.get("size"):
                # 直链任务：res 本身就是单文件资源。
                if not _file_matches(res, expected_name, expected_size, ""):
                    raise GopeedError(
                        "Gopeed 选集失配（R1.1）：直链任务 meta 与期望不符："
                        f"期望 {expected_name}（{expected_size}），"
                        f"实际 {res.get('name')}（{res.get('size')}）"
                    )
                return
            logger.warning(
                "Gopeed 任务 meta 未带文件清单，跳过建任务后复核："
                f"task_id={task_id}"
            )
            return
        if index is None:
            if len(files) == 1:
                index = 0
            else:
                logger.warning(
                    "Gopeed 任务 meta 文件清单多于 1 个且未给序号，"
                    f"跳过建任务后复核：task_id={task_id}"
                )
                return
        if index >= len(files):
            raise GopeedError(
                "Gopeed 选集失配（R1.1）：任务 meta 文件序号越界："
                f"task_id={task_id}，序号 {index}，共 {len(files)} 个"
            )
        if not _file_matches(files[index], expected_name, expected_size, ""):
            actual = files[index]
            raise GopeedError(
                "Gopeed 选集失配（R1.1）："
                f"序号 {index} 期望 {expected_name}（{expected_size}），"
                f"实际 {actual.get('name')}（{actual.get('size')}）"
            )

    def _gopeed_path(self, mp_path: str) -> str:
        """MP 侧路径 → Gopeed 侧路径（同一宿主目录，两边名字不同）。

        只在建任务的 ``path=`` 实参上用；校验、落盘、改名、台账、
        返回的 landed、MP 整理链全程仍用 MP 路径。``gopeed_download_dir``
        为空、或与 MP 根相同时不翻译；``mp_path`` 不在 MP 根下时原样
        返回（调用方配置问题，不猜）。
        """
        mp_root = str(Path(self._download_dir).resolve()).rstrip("/")
        gopeed_root = str(self._gopeed_download_dir or "").strip().rstrip("/")
        path = str(mp_path or "").strip()
        if not gopeed_root or not mp_root or mp_root == gopeed_root:
            return path
        if path == mp_root:
            return gopeed_root
        if path.startswith(mp_root + "/"):
            return gopeed_root + path[len(mp_root):]
        return path

    def _run_task(
        self,
        *,
        share_url: str,
        index: Optional[int],
        target: str,
        dest_dir: str,
        expected_name: str,
        expected_size: int,
        direct_url: str = "",
        direct_headers: Optional[Dict[str, str]] = None,
        direct_labels: Optional[Dict[str, Any]] = None,
        progress_callback: Optional[Callable[[int, int], None]] = None,
        stop_requested: Optional[Callable[[], bool]] = None,
    ) -> str:
        """建一个 Gopeed 任务并等到 done，返回校验后的落盘路径。

        ``direct_url`` 为空时走扩展分享任务（仅兼容旧调用；Gopeed 2.0
        会把分享页 HTML 当文件下完，生产改用 resolve 出的直链）；
        非空时走直链（``req.url``），并带上 resolve 的 labels/headers。
        失败时删任务并清残留。
        """
        expected_path = str(Path(dest_dir) / target)
        # 只在这里翻译：Gopeed 任务的 opts.path 必须用 Gopeed 侧路径；
        # expected_path / 校验 / 台账 / 返回值仍用 MP 侧路径。
        gopeed_dest = self._gopeed_path(dest_dir)
        prior_names = {p.name for p in Path(dest_dir).iterdir()}
        # 断点续传：同一落盘路径已有已暂停的 Gopeed 任务时，直接继续
        # 它（半成品保留），不再新建任务从 0 下；建任务时的 meta 复核
        # 已做过，续传不再重复。continue 失败时直接抛错、不建新任务
        #（同一路径两个任务会互相覆盖半成品）。
        resumed_task_id = self._find_paused_task(expected_path)
        if resumed_task_id:
            try:
                self._client.continue_task(resumed_task_id)
            except Exception as error:  # noqa: BLE001 - 续传失败即本次失败
                if isinstance(error, GopeedError):
                    cause = error.reason
                    context = error.request_context
                else:
                    cause = _redact_text(error)
                    context = ""
                safe_reason = f"Gopeed 断点续传失败：{cause}"
                raise GopeedError(safe_reason, request_context=context) from error
            task_id = resumed_task_id
            logger.info(f"Gopeed 断点续传：task_id={task_id}")
        elif direct_url:
            task_id = self._client.create_task(
                direct_url,
                headers=direct_headers or {},
                path=gopeed_dest,
                name=target,
                connections=self._connections,
                labels=direct_labels,
            )
        else:
            task_id = self._client.create_task_by_share(
                share_url,
                path=gopeed_dest,
                name=target,
                select_files=[index] if index is not None else [],
                connections=self._connections,
            )
        with self._lock:
            self._task_ledger[task_id] = expected_path
        try:
            if not resumed_task_id:
                # 直链任务的 meta.res.name 是 opts.name（目标/消歧名），不是
                # 分享里的原名；按目标名校验大小即可（直链本身已指向该文件）。
                self._verify_task_meta(
                    task_id,
                    None if direct_url else index,
                    target if direct_url else expected_name,
                    expected_size,
                )
            completed = self._client.wait_until_done(
                task_id,
                poll_interval=1.0,
                timeout=self._task_timeout,
                progress_callback=progress_callback,
                stop_requested=stop_requested,
            )
            try:
                landed = self._completed_path(completed, expected_path, gopeed_dest, expected_size, prior_names)
            except GopeedError as error:
                self._landing_fault = (
                    "Gopeed 落盘核验失败，已阻止后续下载；请检查下载目录映射和任务实际文件名"
                )
                logger.error(self._landing_fault, exc_info=True)
                if self._on_kill_switch is not None:
                    try:
                        self._on_kill_switch(self._landing_fault)
                    except Exception:  # noqa: BLE001 - 告警失败不改变失败结算
                        logger.debug("Gopeed 落盘故障告警失败", exc_info=True)
                raise error
        except GopeedPaused:
            # 真暂停：Gopeed 任务与半成品都保留、台账保留（恢复时按落盘
            # 路径反查），绝不走失败清理；原样上抛给转存层记 paused。
            raise
        except BaseException:
            if self._landing_fault:
                # 保留任务快照用于诊断；禁止再次下同一来源填满磁盘。
                raise
            self.cleanup_task(task_id, expected_path)
            with self._lock:
                self._task_ledger.pop(task_id, None)
            raise
        try:
            self._client.delete_task(task_id, force=False)
        except Exception:  # noqa: BLE001 - 成功后删记录失败不影响落盘
            logger.debug(
                f"Gopeed 任务记录删除失败（已落盘）：task_id={task_id}",
                exc_info=True,
            )
        with self._lock:
            self._task_ledger.pop(task_id, None)
        return landed

    def _completed_path(self, task: Any, expected_path: str, gopeed_dest: str, expected_size: int, prior_names: set) -> str:
        """只采用本任务终态的确切输出；禁止扫描同名/同大小文件猜测归属。"""
        meta = task.get("meta") if isinstance(task, dict) else None
        opts = meta.get("opts") if isinstance(meta, dict) else None
        actual = expected_path
        if isinstance(opts, dict) and opts.get("name"):
            name = str(opts["name"])
            directory = str(opts.get("path") or gopeed_dest)
            if name in {".", ".."} or Path(name).name != name or "\\" in name:
                raise GopeedError("Gopeed 任务输出文件名无效")
            if os.path.normpath(directory) != os.path.normpath(gopeed_dest):
                raise GopeedError("Gopeed 任务输出目录与本次下载目录不符")
            actual = str(Path(expected_path).parent / name)
            if actual != expected_path and (name in prior_names or expected_size <= 0):
                raise GopeedError("Gopeed 实际输出指向已有文件或大小未知，拒绝误认")
        path = Path(actual)
        if path.is_symlink() or path.resolve().parent != Path(expected_path).parent.resolve():
            raise GopeedError("Gopeed 任务输出越过本地下载目录")
        return self._verify_landed(actual, expected_size)

    def _budgeted_download(self, **kwargs) -> str:
        directory = kwargs["dest_dir"]
        original = kwargs.get("progress_callback")

        def progress(done, total):
            try:
                allowed, reason = check_download_free_bytes(shutil.disk_usage(directory).free)
            except OSError as error:
                raise _DownloadSpaceError("无法读取下载磁盘余量，停止下载") from error
            if not allowed:
                raise _DownloadSpaceError(reason)
            if original:
                original(done, total)

        with ExitStack() as stack:
            # 仅分类预留阶段的异常，下载中的停止请求也属于 OSError。
            try:
                stack.enter_context(reserve_download_space(directory, kwargs["expected_size"]))
            except (OSError, ValueError) as error:
                raise _DownloadSpaceError("下载容量检查失败：" + str(error)) from error
            kwargs["progress_callback"] = progress
            return self._attempt_download(**kwargs)

    def _attempt_download(
        self,
        *,
        share_url: str,
        index: int,
        target: str,
        dest_dir: str,
        expected_name: str,
        expected_size: int,
        entry_req: Any,
        progress_callback: Optional[Callable[[int, int], None]] = None,
        stop_requested: Optional[Callable[[], bool]] = None,
    ) -> str:
        """一次下载尝试：优先用 resolve 出的直链建 Gopeed 任务。

        2026-12-09 真机定性：Gopeed 2.0 对 ``create_task_by_share`` 不会
        走扩展的 ``onResolve``，会把分享页 HTML（``<share>.ehtml``，
        约 11KB）当文件下完并标 done；插件随后按 17GB 校验，报“大小
        不符”并回落。扩展实际在 ``/api/v1/resolve`` 阶段已把直链算好，
        所以这里直接用该直链建任务，并带 ``labels``（扩展 ``onStart``
        靠 ``labels.fid`` 在链接过期时刷新）与请求头。
        直链缺失时直接报错，避免 Gopeed 把分享页 HTML 当成媒体文件；
        直链失败直接抛错，不回落内置下载器。
        """
        direct_url, direct_headers, direct_labels = _direct_link(entry_req)
        if direct_url:
            return self._run_task(
                share_url=share_url,
                index=None,
                target=target,
                dest_dir=dest_dir,
                expected_name=expected_name,
                expected_size=expected_size,
                direct_url=direct_url,
                direct_headers=direct_headers,
                direct_labels=direct_labels,
                progress_callback=progress_callback,
                stop_requested=stop_requested,
            )
        raise GopeedError(
            f"Gopeed 解析结果缺少直链，未创建分享页任务：{share_url} 序号 {index}"
        )

    manages_local_files = True

    def _finish_naming(self, state: _LocalDownloadState, landed: str, original: str) -> str:
        """持有来源锁时推进命名。无阶段标记的旧凭据可能已交给 MP，保持路径不变。"""
        record = state._record()
        if record.get("state") != "complete" or state.ready() != landed:
            raise GopeedError("媒体命名缺少有效的落盘凭据")
        stage = record.get("naming_stage")
        if not stage:
            return landed
        if stage not in {"probe", "rename"}:
            raise GopeedError("未识别的媒体命名阶段")
        planned = record.get("rename_to") or ""
        if stage == "probe":
            planned = _stream_name(landed, planned, original)
            if state.ready() != landed:
                raise GopeedError("媒体探测期间落盘文件已变更")
            state.complete(landed, planned, naming_stage="rename")
        if state.ready() != landed:
            raise GopeedError("改名前落盘文件已变更")
        result = self._rename_landed(landed, planned, state)
        if state.ready() != result:
            raise GopeedError("改名后落盘文件已变更")
        state.complete(result)
        return result

    def recover_completed(self, manifest: List[Dict[str, Any]], *, dest_dir: str = "") -> List[Dict[str, Any]]:
        """仅从来源身份与完成凭据恢复；选集路径和预分配大小不作完成证明。"""
        files = []
        for item in manifest:
            if not isinstance(item, dict):
                continue
            identity = {
                "share_url": str(item.get("share_url") or ""),
                "name": str(item.get("name") or ""),
                "size": _safe_int(item.get("size")),
                "file_id": str(item.get("file_id") or ""),
            }
            if not identity["share_url"] or not identity["name"]:
                continue
            state = self._local_state(
                identity["share_url"], identity["name"], identity["size"],
                identity["file_id"], str(dest_dir or self._download_dir),
            )
            with state.lock:
                path = state.ready()
                if path:
                    path = self._finish_naming(state, path, identity["name"])
            if path:
                files.append({**identity, "path": path})
        return files

    def prepare_local_path(self, file_info: Any, dest_dir: str) -> str:
        """转存层先记实际目标；暂停/恢复仍按同一 MP 路径反查任务。"""
        info = normalize_file_info(file_info)
        share_url = str(info.get("gopeed_share_url") or info.get("url") or info.get("share_url") or "").strip()
        name = str(info.get("gopeed_orig_name") or info.get("orig_name") or info.get("name") or "").strip()
        size = _safe_int(info.get("gopeed_orig_size") if "gopeed_orig_size" in info else info.get("size"))
        file_id = str(info.get("gopeed_orig_fid") or info.get("file_id") or info.get("id") or "")
        state = self._local_state(share_url, name, size, file_id, dest_dir)
        with state.lock:
            return state.select(_sanitize_name(info.get("name") or name), self._find_paused_task)

    def _local_state(
        self, share_url: str, name: str, size: int, file_id: str, dest_dir: str,
    ) -> _LocalDownloadState:
        return _LocalDownloadState(
            dest_dir, _local_source_key("gopeed", share_url, name, size, file_id), size,
        )

    def _download_one(
        self, *, share_url: str, index: int, expected_name: str,
        expected_size: int, expected_fid: str, target_name: str, dest_dir: str,
        resolved_files: Optional[List[Dict[str, Any]]] = None,
        rename_to: Optional[str] = None,
        progress_callback: Optional[Callable[[int, int], None]] = None,
        stop_requested: Optional[Callable[[], bool]] = None,
    ) -> str:
        state = self._local_state(
            share_url, expected_name, expected_size, expected_fid,
            str(dest_dir or self._download_dir),
        )
        with state.lock:
            if stop_requested and stop_requested():
                raise GopeedStopped("下载已停止")
            hit = state.ready()
            if hit:
                logger.info(f"Gopeed 下载幂等复用（来源与大小已验证）：{hit}")
                return self._finish_naming(state, hit, expected_name)
            target = state.select(_sanitize_name(target_name), self._find_paused_task)
            return self._download_claimed(
                share_url=share_url, index=index, expected_name=expected_name,
                expected_size=expected_size, expected_fid=expected_fid,
                target_name=Path(target).name, dest_dir=str(state.root),
                resolved_files=resolved_files, rename_to=rename_to,
                progress_callback=progress_callback, stop_requested=stop_requested,
                state=state,
            )

    def _download_claimed(
        self,
        *,
        share_url: str,
        index: int,
        expected_name: str,
        expected_size: int,
        expected_fid: str,
        target_name: str,
        dest_dir: str,
        resolved_files: Optional[List[Dict[str, Any]]] = None,
        rename_to: Optional[str] = None,
        progress_callback: Optional[Callable[[int, int], None]] = None,
        stop_requested: Optional[Callable[[], bool]] = None,
        state: _LocalDownloadState,
    ) -> str:
        """下载一个选中文件：幂等复用 → 建任务前复核 → 下载 → 校验落盘 → 改名。

        ``resolved_files`` 为空时现解析一次并按新鲜解析复核（单文件
        入口）；多分享入口传已解析好的清单，不重复解析。transient 失败
        退避重试 ``retry_attempts`` 次；terminal / auth 直接抛错。
        ``rename_to`` 非空时下载后改成该标准名（第 4 步），幂等复用也
        认改名后的目标；改名失败回落原名。
        """
        self._check_kill_switch()
        if stop_requested and stop_requested():
            raise GopeedStopped("下载已停止")
        with self._download_sem:
            dest = Path(str(dest_dir or self._download_dir or "/downloads"))
            dest.mkdir(parents=True, exist_ok=True)
            target = _sanitize_name(target_name)
            if not target:
                raise GopeedError("Gopeed 下载失败：文件名为空")
            renamed_name = _sanitize_name(rename_to or "", download_task=False)
            key = state.key
            files = resolved_files
            if files is None:
                resolved = self._resolve_with_retry(share_url)
                files = resolved.get("files") or []
            if index < 0 or index >= len(files):
                raise GopeedError(
                    "Gopeed 选集失配（R1.1）：分享解析后文件序号越界："
                    f"{share_url} 序号 {index}，共 {len(files)} 个"
                )
            entry = files[index] if isinstance(files[index], dict) else {}
            if not _file_matches(
                entry, expected_name, expected_size, expected_fid
            ):
                raise GopeedError(
                    "Gopeed 选集失配（R1.1）："
                    f"{share_url} 序号 {index} 期望 {expected_name}"
                    f"（{expected_size}），实际 {entry.get('name')}"
                    f"（{entry.get('size')}）"
                )
            entry_req = entry.get("req")
            last_error: Optional[BaseException] = None
            for attempt in range(self._retry_attempts):
                try:
                    self._check_kill_switch()
                    landed = self._budgeted_download(
                        share_url=share_url,
                        index=index,
                        target=target,
                        dest_dir=str(dest),
                        expected_name=expected_name,
                        expected_size=expected_size,
                        entry_req=entry_req,
                        progress_callback=progress_callback,
                        stop_requested=stop_requested,
                    )
                    self._record_success()
                    break
                except GopeedPaused:
                    # 真暂停：原样上抛，不重试、不清理（半成品与任务都保留）。
                    raise
                except (GopeedStopped, InterruptedError):
                    raise
                except Exception as error:  # noqa: BLE001 - 分类后决定重试与否
                    if _classify_error(error) != "transient":
                        raise
                    self._record_unavailable()
                    last_error = error
                    if attempt + 1 < self._retry_attempts:
                        self._sleep(self._retry_backoff_base * (2**attempt))
                        continue
                    raise
            else:
                if last_error is not None:
                    raise last_error
                raise GopeedError("Gopeed 下载失败：未知错误")
            # 落盘后的命名或凭据异常不能触发网络下载重试。
            state.complete(landed, renamed_name, naming_stage="probe")
            landed = self._finish_naming(state, landed, expected_name)
            with self._lock:
                self._ledger[key] = landed
        with self._lock:
            self._landing_fault = ""
        return landed

    # -- Downloader 协议（接 transfer_engine 的单文件任务） --

    def resolve(self, share_url: str) -> Dict[str, Any]:
        """解析夸克分享链接，返回第一个文件的文件信息。

        返回 ``FileInfo``（``id`` / ``name`` / ``size`` / ``sha1`` /
        ``md5``），另带 ``gopeed_share_url`` / ``gopeed_index`` /
        ``gopeed_orig_name`` / ``gopeed_orig_size`` / ``gopeed_orig_fid``
        供 ``download`` 复核与回推。``id`` 优先取 ``req.labels.fid``，
        没有时按分享 + 名称 + 大小合成稳定 ID（transfer_engine 要求
        ``id`` 非空）。
        """
        share_url = str(share_url or "").strip()
        if not share_url:
            raise GopeedError("Gopeed 解析失败：分享链接为空")
        resolved = self._resolve_with_retry(share_url)
        files = resolved.get("files") or []
        if not files:
            raise GopeedError(f"Gopeed 分享中没有可下载的文件：{share_url}")
        first = files[0] if isinstance(files[0], dict) else {}
        name = str(first.get("name") or "")
        size = _safe_int(first.get("size"))
        file_id = _file_id(first)
        if not file_id:
            file_id = "gopeed-" + self._idempotency_key(share_url, name, size)
        return {
            "id": file_id,
            "name": name,
            "size": size,
            "sha1": "",
            "md5": "",
            "gopeed_share_url": share_url,
            "gopeed_index": 0,
            "gopeed_orig_name": name,
            "gopeed_orig_size": size,
            "gopeed_orig_fid": file_id,
        }

    def download(
        self,
        file_info: Any,
        dest_dir: str,
        progress_callback: Optional[Callable[[int, int], None]] = None,
    ) -> str:
        """把 ``file_info`` 下载到 ``dest_dir``，返回本地完整路径。

        两类入参：

        - 经本下载器 ``resolve`` 拿到的 ``file_info``（带
          ``gopeed_share_url`` / ``gopeed_index``）：按序号下载，下载前
          按新鲜解析复核原始文件（R1.1）。
        - 生产 ``file_info``（订阅流的 CloudFile，只有 ``id`` / ``name`` /
          ``size``）：分享链接在 ``info["url"]``（transfer_engine 在
          ``_run_downloader_source`` 里把任务的分享链接注入；内置下载器
          不读该键，不受影响），现解析一次，按名称 + 大小匹配目标文件，
          fid 能对上时优先取该条；对不上就 fail fast，不猜序号。
          落盘名用 ``file_info["name"]``（transfer_engine 已按任务算好
          消歧名）；匹配用的原名取 ``orig_name``（同上，本地消歧前的名）。
        """
        info = normalize_file_info(file_info)
        share_url = str(info.get("gopeed_share_url") or "").strip()
        try:
            index = int(info.get("gopeed_index"))
        except (TypeError, ValueError):
            index = -1
        if share_url and index >= 0:
            expected_name = str(info.get("gopeed_orig_name") or "").strip()
            expected_size = _safe_int(info.get("gopeed_orig_size"))
            expected_fid = str(info.get("gopeed_orig_fid") or "")
            target_name = str(info.get("name") or "").strip()
            if not expected_name:
                raise GopeedError("Gopeed 下载失败：文件信息缺少原始文件名")
            return self._download_one(
                share_url=share_url,
                index=index,
                expected_name=expected_name,
                expected_size=expected_size,
                expected_fid=expected_fid,
                target_name=target_name or expected_name,
                dest_dir=dest_dir,
                resolved_files=None,
                progress_callback=progress_callback,
            )
        # 生产 file_info：没有 gopeed_* 字段时走分享链接 + 新鲜解析匹配。
        share_url = str(
            info.get("url") or info.get("share_url") or ""
        ).strip()
        if not share_url:
            raise GopeedError(
                "Gopeed 下载失败：文件信息缺少分享链接 / 序号"
                "（须经本下载器 resolve，或带分享链接）"
            )
        expected_name = str(
            info.get("orig_name") or info.get("name") or ""
        ).strip()
        expected_size = _safe_int(info.get("size"))
        expected_fid = str(
            info.get("file_id") or info.get("id") or ""
        )
        target_name = str(info.get("name") or "").strip()
        if not expected_name:
            raise GopeedError("Gopeed 下载失败：文件信息缺少原始文件名")
        resolved = self._resolve_with_retry(share_url)
        resolved_files = [
            item for item in (resolved.get("files") or [])
            if isinstance(item, dict)
        ]
        candidates = [
            (pos, entry)
            for pos, entry in enumerate(resolved_files)
            if str(entry.get("name") or "") == expected_name
            and _safe_int(entry.get("size")) == expected_size
        ]
        if not candidates:
            # 扩展转存时因空间不足跳过大文件，会在分享名后加
            # “（因空间满已跳过 N 个大文件）”，此时“找不到”真正原因是
            # 空间不足而非分享里没文件：直接说清，否则日志与用户在
            # 分享里看到的文件自相矛盾（2026-12-09 丢失的圣诞礼物）。
            share_name = str(resolved.get("name") or "").strip()
            if "跳过" in share_name or "空间" in share_name:
                raise GopeedError(
                    "Gopeed 选集失配（R1.1）：夸克空间不足，"
                    "扩展跳过了大文件："
                    f"{expected_name}（{expected_size}），分享：{share_name}"
                )
            raise GopeedError(
                "Gopeed 选集失配（R1.1）：分享里找不到该文件："
                f"{expected_name}（{expected_size}）"
            )
        index = candidates[0][0]
        for pos, entry in candidates:
            entry_fid = _file_id(entry)
            if expected_fid and entry_fid and entry_fid == expected_fid:
                index = pos
                break
        matched = resolved_files[index]
        return self._download_one(
            share_url=share_url,
            index=index,
            expected_name=str(matched.get("name") or expected_name),
            expected_size=_safe_int(matched.get("size")),
            expected_fid=str(
                matched.get("file_id") or matched.get("id") or ""
            ),
            target_name=target_name or expected_name,
            dest_dir=dest_dir,
            resolved_files=resolved_files,
            progress_callback=progress_callback,
        )

    # -- 多分享入口：选集先行 + 按选中文件建现有单文件任务 --

    def download_shares(
        self,
        share_urls: Any,
        dest_dir: Optional[str] = None,
        tmdbid: Any = None,
        progress_callback: Optional[Callable[[int, int], None]] = None,
        stop_requested: Optional[Callable[[], bool]] = None,
        landed_callback: Optional[Callable[[str, Dict[str, Any]], None]] = None,
        selected_callback: Optional[Callable[[List[Dict[str, Any]]], None]] = None,
    ) -> Dict[str, Any]:
        """多分享拆包选集下载：resolve 各分享 → 选集 → 逐文件下载 → 改名。

        返回 ``{"landed": [...], "unrecognized": [...], "specials": [...],
        "media_type": "tv" | "movie"}``：
        ``landed`` 是校验后、改名后的本机路径（标准名；取不到媒体信息
        或算不出标准名时回落原名，MP 整理再认）；
        ``unrecognized`` / ``specials`` 是拆包未选中的清单（只含名称 /
        分享 / 原因，不含直链，调用方人工处理）。
        ``media_type`` 是整批媒体类型（选中有季/集按剧，否则按电影，
        与改名取 TMDB 信息同款口径）：调用方把它传给 MP 整理链，
        ``trigger_mp_organize`` 拼最小 MediaInfo 必须有 media_type，
        否则目标目录解析不到（no_target_dir）。
        """
        urls: List[str] = []
        seen = set()
        for raw in share_urls or []:
            text = str(raw or "").strip()
            if text and text not in seen:
                seen.add(text)
                urls.append(text)
        if not urls:
            raise GopeedError("Gopeed 下载失败：分享链接为空")
        self._check_kill_switch()
        dest = Path(str(dest_dir or self._download_dir or "/downloads"))
        dest.mkdir(parents=True, exist_ok=True)
        originals_by_share: Dict[str, List[Dict[str, Any]]] = {}
        shares: List[Dict[str, Any]] = []
        for url in urls:
            if stop_requested and stop_requested():
                raise GopeedStopped("下载已停止")
            resolved = self._resolve_with_retry(url)
            originals = [
                item for item in (resolved.get("files") or [])
                if isinstance(item, dict)
            ]
            originals_by_share[url] = originals
            entry: Dict[str, Any] = {
                "files": [self._enrich_for_unpack(item) for item in originals],
                "share": url,
            }
            if tmdbid is not None and str(tmdbid).strip():
                entry["tmdbid"] = str(tmdbid).strip()
            shares.append(entry)
        unpacked = unpack_shares(shares, tmdbid=tmdbid)
        grouped = group_selected_by_share(unpacked)
        # 整批媒体类型：选中有季/集按剧，否则按电影（与改名取 TMDB
        # 信息同款口径）；返回给调用方作 MP 整理的 media_type。
        media_type = (
            "tv"
            if any(
                item.season or item.episode for item in unpacked.selected
            )
            else "movie"
        )
        # 第 4 步改名：媒体信息只取一次（选中有季/集按剧取，否则按电影取）；
        # 取不到就原名落盘，MP 整理再认。
        mediainfo = None
        try:
            tmdb_key = int(tmdbid or 0)
        except (TypeError, ValueError):
            tmdb_key = 0
        if tmdb_key > 0:
            try:
                mediainfo = self._mediainfo_resolver(tmdb_key, media_type)
            except Exception as error:  # noqa: BLE001 - 取不到媒体信息就原名落盘
                logger.debug(
                    f"Gopeed 改名：取 TMDB 信息失败（tmdbid={tmdb_key}）：{error}",
                    exc_info=True,
                )
                mediainfo = None
        total_size = sum(max(0, int(item.size or 0)) for item in unpacked.selected)
        items: List[Dict[str, Any]] = []
        for share_url, selected_list in grouped.items():
            originals = originals_by_share.get(share_url) or []
            enriched = next(
                (entry["files"] for entry in shares if entry["share"] == share_url),
                [],
            )
            index_of = {id(item): pos for pos, item in enumerate(enriched)}
            for selected in selected_list:
                index = index_of.get(id(selected.file))
                if index is None or index >= len(originals):
                    continue
                orig = originals[index]
                items.append(
                    {
                        "share_url": share_url,
                        "index": index,
                        "expected_name": str(orig.get("name") or ""),
                        "expected_size": _safe_int(orig.get("size")),
                        "expected_fid": _file_id(orig),
                        "target_name": str(orig.get("name") or ""),
                        "rename_to": self._standard_name(
                            selected.name,
                            selected.season,
                            selected.episode,
                            mediainfo,
                        ),
                        "size": _safe_int(orig.get("size")),
                    }
                )
        def _identity(item: Dict[str, Any]) -> Dict[str, Any]:
            return {
                "name": item["expected_name"], "file_id": item["expected_fid"],
                "size": item["expected_size"], "share_url": item["share_url"],
            }

        if selected_callback is not None:
            manifest = []
            for item in items:
                state = self._local_state(
                    item["share_url"], item["expected_name"], item["expected_size"],
                    item["expected_fid"], str(dest),
                )
                with state.lock:
                    expected_path = state.select(_sanitize_name(item["target_name"]), self._find_paused_task)
                manifest.append({**_identity(item), "expected_path": expected_path})
            try:
                selected_callback(manifest)
            except Exception as error:
                raise GopeedError(
                    "Gopeed 选集记录失败，未开始下载：" + _redact_text(error)
                ) from error

        progress_lock = threading.Lock()
        file_progress: Dict[str, int] = {}
        done_bytes = 0
        last_reported = 0

        def _emit_locked() -> None:
            """锁内汇总并回调（调用方必须已持 progress_lock）。

            竞态修复（Copaw 复审阻断 2）：回调必须在锁内调，否则主线程
            的完成回调会被工作线程的进度回调超车，done 回退
            （[100, 300, 100, 300]）；last_reported 再加一道单调保护。
            """
            nonlocal last_reported
            if progress_callback is None:
                return
            current = max(
                done_bytes + sum(file_progress.values()), last_reported
            )
            last_reported = current
            progress_callback(current, total_size)

        def _aggregate_progress(item_key: str) -> Callable[[int, int], None]:
            def _report(done: int, _total: int) -> None:
                if progress_callback is None:
                    return
                with progress_lock:
                    file_progress[item_key] = max(0, int(done or 0))
                    _emit_locked()

            return _report

        def _run(item: Dict[str, Any]) -> str:
            key = f"{item['share_url']}|{item['index']}"
            return self._download_one(
                share_url=item["share_url"],
                index=item["index"],
                expected_name=item["expected_name"],
                expected_size=item["expected_size"],
                expected_fid=item["expected_fid"],
                target_name=item["target_name"],
                dest_dir=str(dest),
                resolved_files=originals_by_share.get(item["share_url"]),
                rename_to=item.get("rename_to") or "",
                progress_callback=_aggregate_progress(key),
                stop_requested=stop_requested,
            )

        failures: List[Dict[str, Any]] = []
        ordered: List[Optional[str]] = [None] * len(items)
        handoff_blocked = False
        first_error: Optional[Exception] = None
        with ThreadPoolExecutor(max_workers=self._max_concurrent_tasks) as pool:
            # 交接处理后再补充空位。容量或落盘记录异常时，仅收完已提交任务。
            def completed_downloads():
                futures = {}
                next_pos = 0
                while futures or next_pos < len(items):
                    if handoff_blocked or space_blocked:
                        for pos in range(next_pos, len(items)):
                            failures.append({
                                **_identity(items[pos]), "stage": "deferred",
                                "error": "落盘记录失败，暂缓下载" if handoff_blocked else "容量检查未通过，暂缓下载",
                            })
                        next_pos = len(items)
                    while next_pos < len(items) and len(futures) < self._max_concurrent_tasks:
                        futures[pool.submit(_run, items[next_pos])] = next_pos
                        next_pos += 1
                    if not futures:
                        break
                    done, _ = wait(futures, return_when=FIRST_COMPLETED)
                    for future in done:
                        yield future, futures.pop(future)

            space_blocked = False
            for future, pos in completed_downloads():
                item = items[pos]
                identity = _identity(item)
                try:
                    path = future.result()
                except Exception as error:
                    first_error = first_error or error
                    if isinstance(error, _DownloadSpaceError):
                        space_blocked = True
                    failures.append({
                        **identity, "stage": "download", "error": _redact_text(error),
                    })
                    with progress_lock:
                        file_progress.pop(f"{item['share_url']}|{item['index']}", None)
                    continue
                ordered[pos] = path
                if landed_callback is not None:
                    try:
                        landed_callback(path, dict(identity))
                    except Exception as error:
                        first_error = first_error or error
                        handoff_blocked = True
                        failures.append({
                            **identity, "path": path, "stage": "landed_callback",
                            "error": "落盘记录失败：" + _redact_text(error),
                        })
                with progress_lock:
                    done_bytes += int(item["size"] or 0)
                    file_progress.pop(f"{item['share_url']}|{item['index']}", None)
                    try:
                        _emit_locked()
                    except Exception as error:
                        first_error = first_error or error
                        failures.append({
                            **identity, "path": path, "stage": "progress_callback",
                            "error": _redact_text(error),
                        })
        landed = [path for path in ordered if path]
        result: Dict[str, Any] = {
            "landed": landed,
            "files": [
                {**_identity(items[pos]), "path": path}
                for pos, path in enumerate(ordered) if path
            ],
            "failures": failures,
            "success": not failures,
            "status": ("partial" if landed else "failed") if failures else "success",
            "handoff_blocked": handoff_blocked,
            "media_type": media_type,
            "unrecognized": [
                {
                    "name": item.name,
                    "share": item.share,
                    "reason": item.reason,
                }
                for item in unpacked.unrecognized
            ],
            "specials": [
                {
                    "name": item.name,
                    "share": item.share,
                    "season": item.season,
                    "episode": item.episode,
                }
                for item in unpacked.specials
            ],
        }
        if failures:
            raise GopeedPartialDownloadError(result) from first_error
        return result
