# export_tree.py —— STRM 增量（导出目录树比对）+ 孤儿清扫 + 只读校验。
"""STRM 增量：复用旧导出目录树能力，新驱动缺失的部分在这里补齐。

已定决策 3：新驱动没有 ``export_directory_tree``；这里复用旧
``drive/p115/strm_export.py`` 的 ``P115StrmExport`` 逻辑（只依赖
``client`` + ``rate_limiter``），阶段 C 已把该类物理搬入本模块
（见下方 ``P115StrmExport``）；``client`` 由壳注入的 ``client_getter``
提供；不改 driver/p115。

增量流程（旧 ``utils/strm_export.py::rebuild_strm_by_export_tree``，
直接 import 复用）：
1. 一次 ``export_dir`` 拿整棵目录树，与本地 ``.strm`` 集合比对，只补缺失；
2. ``sweep_orphan_strms`` 清掉本地有、115 已无的陈旧指针（待删比例超
   30% 且样本 ≥20 时整轮放弃，见 ``utils/strm_export.py``）；
3. 只对差异目录各取一次文件列表拿 pickcode 后落盘。

已定决策 7：增量失败（无导出能力 / 导出失败）时降级为逐目录遍历
（旧 ``run_strm_increment`` 的降级语义保留），由 ``rebuild_incremental_tree``
内部完成，调用方只看返回的统计（``fallback_to_scan=1`` 表示走了降级）。
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, Iterator, List, Optional
from urllib.parse import parse_qs, urlparse

from ..utils.strm_export import (
    rebuild_strm_by_export_tree as _rebuild_by_export_tree,
)
from ..utils.strm_export import sweep_orphan_strms
from .scan import DirectoryOpsAdapter, _entry_from_dict

logger = logging.getLogger(__name__)

__all__ = [
    "P115StrmExport",
    "create_exporter",
    "rebuild_incremental_tree",
    "sweep_orphan_strms",
    "unwrap_p115_client",
    "verify_strm_tree",
]

#: 孤儿清扫安全阀（与旧 ``sweep_orphan_strms`` 默认值一致）。
ORPHAN_MAX_RATIO = 0.3
ORPHAN_MIN_SAMPLE = 20

#: 状态轮询间隔（秒）；导出是服务端任务，2 秒轮询足够且温和
_POLL_INTERVAL = 2.0
#: 单次导出最长等待（秒）
_EXPORT_TIMEOUT = 600.0
#: 115 导出目录树会在网盘根目录留下的文件名后缀
_STALE_EXPORT_SUFFIX = "_目录树.txt"
#: 只清理超过该年龄（秒）的残留，避免误删并发任务正在生成的导出文件
_STALE_EXPORT_MIN_AGE = 1800.0


@dataclass(frozen=True)
class P115StrmExport:
    """把 115 导出目录树包装成可迭代的路径来源。

    阶段 C：从已删的 ``drive/p115/strm_export.py`` 原样搬入本模块
    （类体逐字未改，只删了仅供类型提示的 ``drive.common`` 引用）；
    旧驱动 ``drive/p115/provider.py`` 的 STRM_EXPORT 能力注册仍用它
    （函数内延迟 import，避免模块级循环）。
    导出结果**不含 pickcode**，只用于「本地 STRM 与云端路径」的差异比较，
    真正落盘时仍需对差异所在目录取一次文件列表。
    """

    manager: Any

    @staticmethod
    def _cleanup_stale_exports(client: Any, call: Any, provider: Any = None) -> None:
        """清理网盘根目录里历史超时任务遗留的导出目录树文件。

        115 的 ``files/export_dir`` 会把结果写成根目录下的
        ``<目录名><时间戳>_目录树.txt``。正常完成时 ``export_dir_parse_iter(delete=True)``
        会删掉它，但导出一旦超时，本插件已放弃等待，服务端任务却仍在继续跑，
        几分钟后才落盘，于是文件永久残留。这里在每次导出前顺手清掉半小时以前的残留。

        #46：删除改走新驱动 provider 的 ``delete_files``（熔断 + 429
        退避表）；provider 不可用时跳过清理（best-effort），绝不直接调
        ``client.fs_delete``。
        """
        try:
            response = call(client.fs_files, {"cid": 0, "show_dir": 0, "limit": 1150})
            items = (response or {}).get("data") or []
            now = time.time()
            stale = []
            for item in items:
                name = str(item.get("n") or "")
                if not name.endswith(_STALE_EXPORT_SUFFIX):
                    continue
                modified = float(item.get("te") or item.get("pt") or 0)
                if modified and now - modified < _STALE_EXPORT_MIN_AGE:
                    continue
                file_id = item.get("fid")
                if file_id:
                    stale.append(int(file_id))
            if not stale:
                return
            if provider is None:
                logger.debug("跳过残留导出目录树清理：新驱动未就绪")
                return
            result = provider.delete_files(stale)
            if result.get("errors"):
                logger.warning(
                    f"清理残留导出目录树文件部分失败：{'; '.join(result['errors'])}"
                )
            else:
                logger.info(f"115 已清理 {len(stale)} 个残留导出目录树文件（网盘根目录）")
        except Exception as error:  # noqa: BLE001 - 清理失败不影响主流程
            logger.warning(f"清理残留导出目录树文件失败（忽略）：{error}")

    def export_directory_tree(
            self, directory_id: str, *, timeout_seconds: float = _EXPORT_TIMEOUT,
    ) -> Iterator[str]:
        from p115client.tool.export_dir import (
            export_dir_parse_iter,
            export_dir_start,
            export_dir_status,
        )

        client = getattr(self.manager, "client", None)
        if client is None:
            raise RuntimeError("115 客户端未初始化，无法导出目录树")
        limiter = getattr(self.manager, "rate_limiter", None)
        call = limiter.call if limiter is not None else (lambda func, *args, **kwargs: func(*args, **kwargs))

        # #46：清理经新驱动 provider（见 _cleanup_stale_exports）。
        get_driver_provider = getattr(self.manager, "get_driver_provider", None)
        provider = get_driver_provider() if callable(get_driver_provider) else None
        self._cleanup_stale_exports(client, call, provider)

        export_id = call(export_dir_start, client, file_ids=str(directory_id))
        logger.info(f"115 导出目录树已提交：cid={directory_id} 任务={export_id}")

        deadline = time.monotonic() + float(timeout_seconds) if timeout_seconds else None
        polls = 0
        while True:
            status = call(export_dir_status, client, export_id)
            polls += 1
            if status.get("file_id"):
                break
            if deadline is not None and time.monotonic() > deadline:
                raise TimeoutError(
                    f"115 导出目录树超时（{timeout_seconds:.0f}s，轮询 {polls} 次）"
                )
            time.sleep(_POLL_INTERVAL)

        logger.info(
            f"115 导出目录树完成：cid={directory_id} 任务={export_id} 轮询={polls} 次"
        )
        yield from export_dir_parse_iter(
            client, export_id, parse_iter="path", delete=True,
        )


def _capability_value(capability: Any) -> str:
    """能力枚举 → 字符串值（不 import core.cloud 也能比对）。"""
    value = getattr(capability, "value", capability)
    return str(value or "")


class _ExportTreeProviderShim:
    """把“新驱动目录读写 + 导出目录树”拼成旧工具要的 provider 形态。

    旧 ``rebuild_strm_by_export_tree`` 要：
    - ``provider.supports(STRM_EXPORT)`` / ``provider.require(STRM_EXPORT)``
      → 带 ``export_directory_tree(directory_id, timeout_seconds)`` 的导出器；
    - ``_directory_ops(provider)`` 经 ``require(DIRECTORY_READ)`` 拿目录读写。
    """

    def __init__(self, provider: Any, exporter: Any) -> None:
        self._directory_ops = DirectoryOpsAdapter(provider)
        self._exporter = exporter

    def supports(self, capability: Any) -> bool:
        return _capability_value(capability) in {"strm_export", "directory_read"}

    def require(self, capability: Any) -> Any:
        value = _capability_value(capability)
        if value == "strm_export":
            return self._exporter
        if value == "directory_read":
            return self._directory_ops
        raise RuntimeError(f"当前网盘不支持该能力：{capability!r}")

    def resolve_directory(self, path: str, create: bool = False) -> Any:
        return self._directory_ops.resolve_directory(path, create=create)

    def list_directory(self, dir_id: Any) -> Any:
        return self._directory_ops.list_directory(dir_id)


def unwrap_p115_client(client: Any) -> Any:
    """manager 形态的对象 → 它包着的原始 115 客户端；其它对象原样返回。

    dev.22 修复 A：壳注入的 ``client_getter``
    （``bootstrap/service_init.py``）返回的是
    ``_drive_manager.get_client("115")``，即旧驱动的
    ``P115ClientManager``，不是原始 ``P115Client``。直接把它当 client
    传给 ``p115client.tool.export_dir.export_dir_start``，会在
    ``P115Client(client)`` 里报 ``'P115ClientManager' object is not
    iterable``。这里只解一层：原始 client 本身没有 ``.client`` 属性
    （取不到即原样返回）；``.client`` 为 None 时（manager 建时无
    Cookie / 原始 client 构造失败，之后也不会补建——重登录是新建
    manager）返回 None，调用方按“无导出能力”降级，绝不把 None 当
    client 传下去。
    """
    if client is None:
        return None
    try:
        raw = getattr(client, "client")
    except Exception:  # noqa: BLE001 - 无 .client 属性即已是原始 client
        return client
    if raw is client:
        return client
    return raw


def create_exporter(
        client: Any = None,
        rate_limiter: Any = None,
        client_getter: Optional[Callable[[], Any]] = None,
) -> Any:
    """用 ``P115StrmExport`` 建一个导出目录树器（只依赖 client + rate_limiter）。

    返回对象带 ``export_directory_tree(directory_id, *, timeout_seconds)``。
    ``client`` 为空时返回 None（调用方走降级）。``P115StrmExport`` 本身是
    frozen dataclass（``manager`` 字段），这里给它一个只带 ``client`` /
    ``rate_limiter`` 的 manager 替身。
    """
    resolved_client = None
    if client_getter is not None:
        try:
            resolved_client = client_getter()
        except Exception as error:  # noqa: BLE001 - 取 client 失败即无导出能力
            logger.debug(f"STRM 增量：取 115 客户端失败：{error}")
    if resolved_client is None:
        resolved_client = client
    # dev.22 修复 A：getter / client 给的可能是 P115ClientManager，先解包；
    # 解包后为 None（manager.client 不存在）时无导出能力，返回 None。
    resolved_client = unwrap_p115_client(resolved_client)
    if resolved_client is None:
        return None
    manager = _ExportManager(client=resolved_client, rate_limiter=rate_limiter)
    return P115StrmExport(manager=manager)


class _ExportManager:
    """``P115StrmExport`` 要的 manager 最小形态：只有 client + rate_limiter。"""

    def __init__(self, client: Any, rate_limiter: Any = None) -> None:
        self.client = client
        self.rate_limiter = rate_limiter


def rebuild_incremental_tree(
        provider: Any,
        generator: Any,
        local_root: str,
        cloud_root: str,
        video_extensions: Iterable[str],
        reference_values: Callable[[Any], Dict[str, str]],
        timeout_seconds: float = 600.0,
        exporter: Any = None,
        client: Any = None,
        rate_limiter: Any = None,
        client_getter: Optional[Callable[[], Any]] = None,
        progress: Optional[Callable[[Dict[str, int]], None]] = None,
        on_strm_deleted: Optional[Callable[[Path], None]] = None,
        generate_blacklist: Iterable[str] = (),
        cleanup_orphans: bool = True,
) -> Dict[str, int]:
    """STRM 增量：导出目录树比对补缺失 + 孤儿清扫；失败时降级逐目录遍历。

    返回统计含旧 ``rebuild_strm_by_export_tree`` 的全部键
    （directories/files/created/updated/skipped/errors/exported/orphans），
    走了降级时另含 ``fallback_to_scan=1``。``exporter`` 可直接注入
    （带 ``export_directory_tree`` 的对象，供测试与集成复用已建好的导出器）。
    ``generate_blacklist``（dev.19）：命中黑名单的文件名不补齐、仍算期望。
    ``cleanup_orphans=False`` 时跳过内部孤儿清扫（目录对模式下由服务层
    按 115STRM remove_unless 统一清理）。
    """
    resolved_exporter = exporter
    if resolved_exporter is None:
        resolved_exporter = create_exporter(
            client=client, rate_limiter=rate_limiter, client_getter=client_getter,
        )
    if resolved_exporter is not None:
        stats = _rebuild_by_export_tree(
            provider=_ExportTreeProviderShim(provider, resolved_exporter),
            generator=generator,
            local_root=local_root,
            cloud_root=cloud_root,
            video_extensions=video_extensions,
            reference_values=reference_values,
            overwrite=False,
            timeout_seconds=timeout_seconds,
            progress=progress,
            on_strm_deleted=on_strm_deleted,
            generate_blacklist=generate_blacklist,
            cleanup_orphans=cleanup_orphans,
        )
        # 导出失败（errors>0 且一个文件都没检查到）时降级为逐目录遍历，
        # 与旧壳 run_strm_increment 的降级语义一致。
        if not (stats.get("errors", 0) and stats.get("files", 0) == 0):
            return stats
        logger.warning("STRM 增量：导出目录树失败，降级为逐目录遍历补齐")
    else:
        logger.info("STRM 增量：当前网盘不支持导出目录树，降级为逐目录遍历补齐")

    from .scan import rebuild_full_tree

    fallback = rebuild_full_tree(
        provider=provider,
        generator=generator,
        local_root=local_root,
        cloud_root=cloud_root,
        video_extensions=video_extensions,
        reference_values=reference_values,
        overwrite=False,
        interval_seconds=0.0,
        time_budget_seconds=float(timeout_seconds or 0),
        state_store=None,
        generate_blacklist=generate_blacklist,
    )
    fallback.setdefault("exported", 0)
    fallback.setdefault("orphans", 0)
    fallback["fallback_to_scan"] = 1
    return fallback


def _strm_content_valid(content: str) -> bool:
    """STRM 内容是否有效：单行 URL，且带 pickcode 或分享三元组。"""
    text = str(content or "").strip()
    if not text or "\n" in text:
        return False
    try:
        query = parse_qs(urlparse(text).query)
    except Exception:  # noqa: BLE001 - 解析失败即无效
        return False

    def _first(key: str) -> str:
        values = query.get(key) or []
        return str(values[0] or "").strip() if values else ""

    if _first("pickcode"):
        return True
    return bool(_first("share_code") and _first("receive_code") and _first("id"))


def verify_strm_tree(
        provider: Any,
        generator: Any,
        local_root: str,
        cloud_root: str,
        video_extensions: Iterable[str],
        exporter: Any = None,
        client: Any = None,
        rate_limiter: Any = None,
        client_getter: Optional[Callable[[], Any]] = None,
        timeout_seconds: float = 600.0,
) -> Dict[str, int]:
    """只校验不写：导出树（或递归列目录）vs 本地 .strm 集合。

    返回 ``{checked, files, missing, orphans, invalid, guard_blocked, errors}``：
    ``missing`` 是云端有、本地缺的；``orphans`` 是本地有、云端已无的；
    ``invalid`` 是内容读不到 pickcode/分享 id 的；``guard_blocked=1``
    表示孤儿比例超 30% 且样本 ≥20（与清扫安全阀同口径），此时孤儿数仅供
    参考、不应直接批量删除。导出器不可用时改用 ``list_files_recursive``
    递归列目录（新驱动自带该方法）。
    """
    stats: Dict[str, int] = {
        "checked": 0, "files": 0, "missing": 0, "orphans": 0,
        "invalid": 0, "guard_blocked": 0, "errors": 0,
    }
    extensions = {
        str(ext or "").strip().lower()
        for ext in video_extensions
        if str(ext or "").strip()
    }
    root_path = "/" + str(cloud_root or "/").replace("\\", "/").strip("/")

    expected_local: List[str] = []
    cloud_files = 0
    tree_paths: Optional[List[str]] = None
    resolved_exporter = exporter
    if resolved_exporter is None:
        resolved_exporter = create_exporter(
            client=client, rate_limiter=rate_limiter, client_getter=client_getter,
        )
    if resolved_exporter is not None:
        try:
            adapter = DirectoryOpsAdapter(provider)
            lookup = adapter.resolve_directory(root_path)
            if not lookup.checked or lookup.directory_id is None:
                stats["errors"] += 1
                return stats
            tree_paths = list(
                resolved_exporter.export_directory_tree(
                    str(lookup.directory_id), timeout_seconds=timeout_seconds,
                )
            )
        except Exception as error:  # noqa: BLE001 - 导出失败则改走递归列目录
            logger.warning(f"STRM 校验：导出目录树失败，改走递归列目录：{error}")
            tree_paths = None
    if tree_paths is not None:
        for raw_path in tree_paths:
            relative = str(raw_path or "").replace("\\", "/").strip()
            if not relative:
                continue
            if not relative.startswith("/"):
                relative = "/" + relative
            name = Path(relative).name
            if Path(name).suffix.lower() not in extensions:
                continue
            parent_relative = relative.rsplit("/", 1)[0]
            cloud_dir = (
                f"{root_path.rstrip('/')}{parent_relative}"
                if parent_relative not in ("", "/")
                else root_path
            )
            cloud_files += 1
            try:
                target = generator.local_path(
                    local_root, cloud_root, cloud_dir, name,
                )
            except Exception:  # noqa: BLE001 - 路径算不出即跳过
                stats["errors"] += 1
                continue
            expected_local.append(str(target.resolve()))
    else:
        list_recursive = getattr(provider, "list_files_recursive", None)
        if not callable(list_recursive):
            stats["errors"] += 1
            logger.warning("STRM 校验：无导出器且提供方不支持递归列目录")
            return stats
        try:
            items = list_recursive(root_path)
        except Exception as error:  # noqa: BLE001
            stats["errors"] += 1
            logger.warning(f"STRM 校验：递归列目录失败：{error}")
            return stats
        for raw in items or []:
            entry = _entry_from_dict(raw)
            if entry is None or Path(entry.name).suffix.lower() not in extensions:
                continue
            raw_path = str(raw.get("path") or "")
            if not raw_path:
                continue
            cloud_dir = raw_path.rsplit("/", 1)[0] or "/"
            cloud_files += 1
            try:
                target = generator.local_path(
                    local_root, cloud_root, cloud_dir, entry.name,
                )
            except Exception:  # noqa: BLE001
                stats["errors"] += 1
                continue
            expected_local.append(str(target.resolve()))
    stats["files"] = cloud_files

    try:
        base = Path(
            generator.local_path(local_root, cloud_root, cloud_root, "probe.mp4")
        ).parent
    except Exception as error:  # noqa: BLE001 - 算不出镜像根即无法校验本地
        logger.debug(f"STRM 校验：算镜像根失败（{error}）", exc_info=True)
        stats["errors"] += 1
        return stats
    if not base.is_dir():
        stats["missing"] = len(expected_local)
        return stats
    local_strms = [path for path in base.rglob("*.strm") if path.is_file()]
    stats["checked"] = len(local_strms)
    expected = {str(item) for item in expected_local if str(item or "")}
    local_resolved = {str(path.resolve()): path for path in local_strms}
    stats["missing"] = len([item for item in expected if item not in local_resolved])
    orphans = [path for key, path in local_resolved.items() if key not in expected]
    stats["orphans"] = len(orphans)
    if (
        len(local_strms) >= ORPHAN_MIN_SAMPLE
        and local_strms
        and len(orphans) / len(local_strms) > ORPHAN_MAX_RATIO
    ):
        stats["guard_blocked"] = 1
    for path in local_strms:
        try:
            content = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            stats["invalid"] += 1
            continue
        if not _strm_content_valid(content):
            stats["invalid"] += 1
    return stats
