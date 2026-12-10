"""基于 115「导出目录树」的 STRM 差异补齐。

思路（与 P115StrmHelper 一致）：

1. 一次 ``export_dir`` 拿到云端整棵目录树的全部路径（服务端任务，请求数恒定）；
2. 用这些路径和本地 ``.strm`` 做差集，得出「云端有、本地没有」的文件；
3. 只对差异文件**所在目录**各取一次文件列表拿 pickcode，落盘 STRM。

稳定期（无新增）不产生任何 ``list_directory`` 调用，请求数从「目录数」降到常数级。
"""

import math
import statistics
import time
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional

from app.log import logger

# 不能在模块级 import core.*：core/__init__.py 会 import utils/__init__，
# 而 utils/__init__ 又 import 本模块——若本模块反向 import core.cloud，
# core 尚未初始化完就递归拿同一把模块锁，MP 热重载报
# `deadlock detected by _ModuleLock('app.plugins.cloudsubscribex.core.api.sync')`
# （2026-11-12 真机 13:51 / 16:38 两次复现，导致插件更新失败）。
# 改为函数内延迟 import，此时 core 包已完全初始化。


def _strip_duplicated_prefix(root_path: str, relative: str) -> str:
    """去掉导出树路径里与媒体库根重复的那一段。

    115 的 ``export_dir`` 是以「导出目录自身」为根给出相对路径的，但我们拿到的
    ``directory_id`` 可能指向媒体库的某级父目录，于是 ``relative`` 开头会带上
    ``root_path`` 的尾部（线上实测：root=``/Alist/影视/moviepilot/媒体库``，
    relative=``/moviepilot/媒体库/电影/...``）。直接拼接会得到
    ``.../媒体库/moviepilot/媒体库/...`` 这种不存在的路径，每个目录都解析失败。
    这里找 ``root_path`` 的最长后缀并去掉。
    """
    root_parts = [part for part in str(root_path or "").strip("/").split("/") if part]
    rel_parts = [part for part in str(relative or "").strip("/").split("/") if part]
    if not root_parts or not rel_parts:
        return relative

    # 情况一：导出路径本身已经是从根开始的完整路径（线上实测还会出现这种）
    if rel_parts[:len(root_parts)] == root_parts:
        rest = rel_parts[len(root_parts):]
        return "/" + "/".join(rest) if rest else ""

    # 情况二：导出路径以媒体库根的一段后缀开头，反复剥离直到不再重复
    while True:
        for size in range(min(len(root_parts), len(rel_parts)), 0, -1):
            if rel_parts[:size] == root_parts[-size:]:
                rel_parts = rel_parts[size:]
                break
        else:
            break
    return "/" + "/".join(rel_parts) if rel_parts else ""


def _directory_ops(provider):
    """取目录读取服务。

    ``CloudDriveProvider`` 只是能力容器，自身不暴露 ``resolve_directory`` /
    ``list_directory``，必须用 ``require(DIRECTORY_READ)`` 拿到带 IO 限流的服务对象；
    直接传入服务对象（测试与内部直调）时原样返回。
    """
    from ..domain.cloud import CloudDriveCapability

    require = getattr(provider, "require", None)
    if callable(require) and hasattr(provider, "supports"):
        try:
            return require(CloudDriveCapability.DIRECTORY_READ)
        except Exception as error:  # noqa: BLE001 - 能力缺失时退回原对象
            logger.debug(f"取目录读取服务失败，按原对象调用：{error}", exc_info=True)
    return provider


def _delete_orphan_companions(path: Path) -> List[Path]:
    """删孤儿 .strm 的同主干关联文件（.nfo / .jpg / .jpeg），返回删掉的路径。"""
    deleted: List[Path] = []
    for suffix in (".nfo", ".jpg", ".jpeg"):
        companion = path.with_suffix(suffix)
        if companion.is_file():
            try:
                companion.unlink()
                deleted.append(companion)
            except OSError as error:  # noqa: BLE001 - 单个失败不影响其余
                logger.debug(f"孤儿关联文件删除失败：{companion}（{error}）", exc_info=True)
    return deleted


def _prune_empty_parents(path: Path, base: Path) -> List[Path]:
    """删掉 path 向上直到 base（含）的空父目录，返回删掉的目录。"""
    removed: List[Path] = []
    try:
        current = path.parent.resolve()
        stop = base.resolve()
    except OSError:
        return removed
    while current != stop and stop in current.parents:
        try:
            current.rmdir()  # 非空时抛 OSError，停在该层
        except OSError:
            break
        removed.append(current)
        current = current.parent
    return removed


def is_stable_cv(data_points: Iterable, threshold: float = 0.05) -> bool:
    """变异系数稳定性判断（抄 115STRM ``utils/math.py:MathUtils.is_stable_cv``）。

    恰好 3 个数据点时：CV = 总体标准差 / 均值 <= 阈值即稳定（默认 0.05，
    即波动不超过 5%）；均值≈0 时看标准差是否≈0。115STRM 用 numpy 的
    mean/std（总体标准差，ddof=0），这里用 stdlib ``statistics``
    （``fmean``/``pstdev``，口径一致），不引入 numpy 依赖。
    点数不是 3 时返回 False（115STRM 原版抛 ValueError；调用方保证
    攒满 3 点才调，这里防御式返回 False、不抛错）。
    """
    points = [float(item) for item in (data_points or [])]
    if len(points) != 3:
        return False
    try:
        mean = statistics.fmean(points)
        std_dev = statistics.pstdev(points)
    except statistics.StatisticsError:
        return False
    if math.isclose(mean, 0.0):
        return math.isclose(std_dev, 0.0)
    return (std_dev / mean) <= float(threshold)


def remove_unless_strms(
        local_root: str,
        expected_local: Iterable,
        *,
        history_store: Any = None,
        history_key: str = "",
        scope: str = "",
        max_threshold: float = 10,
        stable_threshold: float = 5,
        delete_related_files: bool = False,
        delete_empty_dirs: bool = False,
        has_failures: bool = False,
        dry_run: bool = False,
) -> Dict[str, Any]:
    """清理无效 STRM（抄 115STRM remove_unless，见模块头注释）。

    115STRM 原版位置：全量 ``helper/strm/full/__init__.py:1135-1200``、
    增量 ``helper/strm/increment.py:948-1032``；计数持久化在插件数据
    ``full_remove_unless_strm`` / ``increment_remove_unless_strm``
    （按目录对 base64 分键），CV 判断在 ``utils/math.py:MathUtils``。

    语义（照抄）：
    - 待删 = 本地 .strm 集合 − 本轮期望集合（本轮遍历到的云视频映射
      的本地 .strm）；只删本地指针文件，不动网盘视频。
    - 占比 ``rp = |本地数 − 期望数| / 本地数 × 100``——115STRM 的
      ``compare_entry_counts``（``utils/tree.py``）用的就是两个集合
      数量差的绝对值，不是真实差集大小，照抄。
    - ``rp > max_threshold``（默认 10%）时本轮不删：把本次待删数记一笔
      （``history_store`` 持久化，调用方按范围分键）；攒满 3 个点且
      CV 稳定（``stable_threshold`` 默认 5，即 CV <= 0.05）才删；CV 不
      稳定时计数器重置为 ``[本次待删数]`` 再等下一轮。
    - ``rp <= max_threshold`` 时直接删，并清空历史计数。
    - 前置条件（照抄）：本轮有失败（``has_failures``）、本地 .strm 数为 0、
      期望数为 0 时一律跳过（防导出/遍历不完整时误删）。
    - dev.22 修复 C（CSX 偏离 115STRM）：期望数不到本地数一半时永不删，
      即使 3 个数据点都稳定；历史计数按“不稳定”重置为 [本次待删数]，
      不留可删授权。真机 2026-12-09：期望 406、本地 12951——遍历本身
      只走到了 406 个视频，3 次稳定后会真删 12545 个 .strm。全量与
      增量共用本函数，一处修两处生效。
    - 删时附带项（照抄 ``__apply_remove_unless_strm_path``）：
      ``delete_related_files`` 开时删同主干 .nfo/.jpg；
      ``delete_empty_dirs`` 开时删删空后的父目录（只删到本地根为止）。

    CSX 与 115STRM 的一点不同：115STRM 按每对本地根扫本地树；CSX 全量
    按本地总根（``/strm``）扫、期望集合是各对期望的并集，这样目录对之
    外的越界 .strm（如 ``/strm/个人文件/``）也能进待删集合；增量仍按
    每对调（本地根即该对本地根）。

    ``history_store`` 需带 ``load(key, default)`` / ``save(key, value)``
    （CSX 里是 ``state_store.runtime_store("strm_remove_unless")``）；
    传 None 时计数不持久化（超阈值永远攒不满 3 点，即永远不删——安全侧）。
    ``scope``（"full"/"increment"，调用方传）只进日志，用于复盘时
    区分全量与增量。

    dev.23：每次调用都在日志里留一行汇总（history_key、scope、
    local/expected/remove_count、历史数组、skipped/deleted），
    下次事故不用猜——17:12 复盘时就是缺这条。

    返回 ``{local_count, expected_count, remove_count, ratio_percent,
    deleted: [Path...], deferred: bool, skipped: str}``。
    """
    result: Dict[str, Any] = {
        "local_count": 0, "expected_count": 0, "remove_count": 0,
        "ratio_percent": 0.0, "deleted": [], "deferred": False, "skipped": "",
    }
    try:
        base = Path(str(local_root or "")).resolve()
    except OSError:
        result["skipped"] = "local_root_invalid"
        logger.info(
            "无效 STRM 清理调用：scope=%s history_key=%s skipped=%s",
            scope or "-", history_key or "-", "local_root_invalid",
        )
        return result
    if not base.is_dir():
        result["skipped"] = "local_root_missing"
        logger.info(
            "无效 STRM 清理调用：scope=%s history_key=%s skipped=%s",
            scope or "-", history_key or "-", "local_root_missing",
        )
        return result
    try:
        local_strms = [path for path in base.rglob("*.strm") if path.is_file()]
    except OSError as error:  # noqa: BLE001 - 列不出目录不删
        logger.debug(f"无效 STRM 清理：遍历失败（{error}）", exc_info=True)
        result["skipped"] = "local_scan_failed"
        logger.info(
            "无效 STRM 清理调用：scope=%s history_key=%s skipped=%s",
            scope or "-", history_key or "-", "local_scan_failed",
        )
        return result
    expected = set()
    for item in expected_local or ():
        text = str(item or "")
        if not text:
            continue
        try:
            expected.add(str(Path(text).resolve()))
        except OSError:
            expected.add(text)
    local_count = len(local_strms)
    expected_count = len(expected)
    result["local_count"] = local_count
    result["expected_count"] = expected_count
    # 115STRM compare_entry_counts：数量差的绝对值（不是真实差集大小）。
    remove_count = abs(local_count - expected_count)
    result["remove_count"] = remove_count
    ratio = (remove_count / local_count * 100) if local_count else 0.0
    result["ratio_percent"] = ratio

    def _load_counts() -> List[int]:
        if history_store is None:
            return []
        try:
            saved = history_store.load(history_key, [])
        except Exception as error:  # noqa: BLE001 - 读不到历史按空处理
            logger.debug(f"无效 STRM 清理：历史计数读取失败（{error}）", exc_info=True)
            return []
        if not isinstance(saved, list):
            return []
        counts = []
        for item in saved:
            try:
                counts.append(int(item))
            except (TypeError, ValueError):
                continue
        return counts

    def _save_counts(counts: List[int]) -> None:
        if history_store is None:
            return
        try:
            history_store.save(history_key, list(counts))
        except Exception as error:  # noqa: BLE001 - 写失败只记日志
            logger.debug(f"无效 STRM 清理：历史计数保存失败（{error}）", exc_info=True)

    def _log_call(skipped: str = "", deleted: int = 0) -> None:
        """每次调用留一行汇总：复盘时只看这一行就能定性（dev.23）。

        含 history_key、scope、local/expected/remove_count、历史数组、
        skipped/deleted。历史数组取调用结束时的持久化值（本次写入后）。
        """
        try:
            history = _load_counts()
        except Exception:  # noqa: BLE001 - 日志不影响主流程
            history = []
        logger.info(
            "无效 STRM 清理调用：scope=%s history_key=%s local=%d "
            "expected=%d remove=%d ratio=%.1f%% history=%s "
            "skipped=%s deleted=%d",
            scope or "-", history_key or "-",
            local_count, expected_count, remove_count, ratio,
            history, skipped or "-", deleted,
        )

    if has_failures:
        result["skipped"] = "has_failures"
        logger.warning("无效 STRM 清理已跳过：本轮存在生成失败")
        _log_call(skipped="has_failures")
        return result
    if local_count == 0:
        result["skipped"] = "empty_local"
        _log_call(skipped="empty_local")
        return result
    if expected_count == 0:
        result["skipped"] = "empty_expected"
        logger.warning("无效 STRM 清理已跳过：期望集合为空（疑似遍历不完整）")
        _log_call(skipped="empty_expected")
        return result

    # dev.22 修复 C：期望集合不到本地一半时永不删——遍历一定不完整
    # （真机 2026-12-09：期望 406、本地 12951，占比 96.9%；只靠 3 点
    # CV 稳定性，3 次稳定后会真删 12545 个 .strm）。即使 3 个数据点都
    # 稳定也不删；历史计数按“不稳定”重置为 [本次待删数]，不留可删授权。
    # 放在阈值分支之前：占比超阈值走 CV、阈值内直接删，两条路都被拦住。
    # 全量与增量共用本函数，一处修两处生效。
    if expected_count * 2 < local_count:
        logger.warning(
            "无效 STRM 清理已跳过：期望集合过小（期望 "
            f"{expected_count} 个，不到本地 {local_count} 个的一半），"
            "疑似遍历不完整，永不删除"
        )
        _save_counts([remove_count])
        result["deferred"] = True
        result["skipped"] = "expected_too_small"
        _log_call(skipped="expected_too_small")
        return result

    if ratio > float(max_threshold):
        logger.warning(
            f"无效 STRM 清理：本次待删 {remove_count} 个（占比 {ratio:.1f}%），"
            f"超过安全阈值 {max_threshold}%，不进行删除操作"
        )
        counts = _load_counts()
        counts.append(remove_count)
        if len(counts) < 3:
            logger.info(
                f"无效 STRM 清理：删除数据稳定性检查，已收集 {len(counts)}/3 "
                f"个数据点 {counts}"
            )
            _save_counts(counts)
            result["deferred"] = True
            result["skipped"] = "over_threshold_collecting"
            _log_call(skipped="over_threshold_collecting")
            return result
        if len(counts) == 3 and is_stable_cv(counts, float(stable_threshold) / 100):
            logger.info(f"无效 STRM 清理：删除数据稳定性检查通过：{counts}")
            _save_counts([])
        else:
            logger.warning(
                f"无效 STRM 清理：删除数据稳定性检查失败，重置计数器：{counts}"
            )
            _save_counts([remove_count])
            result["deferred"] = True
            result["skipped"] = "unstable"
            _log_call(skipped="unstable")
            return result
    else:
        counts = _load_counts()
        if counts:
            _save_counts([])
    local_resolved = {}
    for path in local_strms:
        try:
            local_resolved[str(path.resolve())] = path
        except OSError:
            continue
    deleted: List[Path] = []
    for key, path in local_resolved.items():
        if key in expected:
            continue
        if dry_run:
            deleted.append(path)
            logger.info(f"无效 STRM 待确认（dry_run）：{path}")
            continue
        try:
            path.unlink()
            deleted.append(path)
            logger.info(f"无效 STRM 已删除：{path}")
            if delete_related_files:
                _delete_orphan_companions(path)
            if delete_empty_dirs:
                _prune_empty_parents(path, base)
        except OSError as error:  # noqa: BLE001 - 单个失败不影响其余
            logger.debug(f"无效 STRM 删除失败：{path}（{error}）", exc_info=True)
    result["deleted"] = deleted
    if deleted:
        logger.info(
            f"无效 STRM 清理完成：删除 {len(deleted)} 份"
            f"（检查本地 {local_count} 份，期望 {expected_count} 份）"
        )
    _log_call(deleted=len(deleted))
    return result


def sweep_orphan_strms(
        generator,
        local_root: str,
        cloud_root: str,
        expected_local: Iterable,
        *,
        max_ratio: float = 0.3,
        min_sample: int = 20,
        delete_nfo: bool = False,
        delete_empty_dirs: bool = False,
) -> List[Path]:
    """删掉「本地有 .strm、但 115 目录树里已经没有对应视频」的陈旧指针。

    1.33.0：增量扫描对已存在的 .strm 直接跳过，兄弟清理只在写新文件时触发，
    所以历史上因改名/换代（带不带 ``{tmdb-id}``、原始发布名 vs 模板名）
    留下的重复 .strm 永远不会自愈——现网 85 组重复里 46 组至少一份已对不上
    任何 115 视频（Emby 里就是同一集多出几个条目）。

    只删本地指针文件，不动网盘视频；一次要删的比例超过 ``max_ratio`` 时判定
    目录树导出不完整，整轮放弃（宁可不删）。返回被删的 .strm 路径列表。
    #46 strm：``delete_nfo`` 开时顺带删同主干 .nfo/.jpg；``delete_empty_dirs``
    开时顺带删删空后的父目录（只删到镜像根为止）；两项默认都关。
    """
    deleted: List[Path] = []
    try:
        base = Path(
            generator.local_path(local_root, cloud_root, cloud_root, "probe.mp4")
        ).parent
    except Exception as error:  # noqa: BLE001 - 算不出镜像根就放弃
        logger.debug(f"陈旧 STRM 清扫：算镜像根失败（{error}）", exc_info=True)
        return deleted
    if not base.is_dir():
        return deleted
    expected = {str(item) for item in expected_local or () if str(item or "")}
    if not expected:
        return deleted
    try:
        local_strms = [
            path for path in base.rglob("*.strm") if path.is_file()
        ]
    except OSError as error:  # noqa: BLE001 - 列不出目录不删
        logger.debug(f"陈旧 STRM 清扫：遍历失败（{error}）", exc_info=True)
        return deleted
    if not local_strms:
        return deleted
    orphans = [path for path in local_strms if str(path.resolve()) not in expected]
    if not orphans:
        return deleted
    ratio = len(orphans) / len(local_strms)
    if len(local_strms) >= int(min_sample or 0) and ratio > max_ratio:
        logger.warning(
            f"陈旧 STRM 清扫已放弃：待删 {len(orphans)}/{len(local_strms)} "
            f"（{ratio * 100:.0f}% 超过 {max_ratio * 100:.0f}% 安全阀，"
            "疑似目录树导出不完整）"
        )
        return deleted
    for path in orphans:
        try:
            path.unlink()
            deleted.append(path)
            if delete_nfo:
                _delete_orphan_companions(path)
            if delete_empty_dirs:
                _prune_empty_parents(path, base)
        except OSError as error:  # noqa: BLE001 - 单个失败不影响其余
            logger.debug(f"陈旧 STRM 删除失败：{path}（{error}）", exc_info=True)
    if deleted:
        logger.info(
            f"陈旧 STRM 已清理：{len(deleted)} 份（115 里已无对应视频，"
            f"检查本地 {len(local_strms)} 份）"
        )
    return deleted


def rebuild_strm_by_export_tree(
        provider,
        generator,
        local_root: str,
        cloud_root: str,
        video_extensions: Iterable[str],
        reference_values: Callable,
        *,
        overwrite: bool = False,
        timeout_seconds: float = 600.0,
        progress: Optional[Callable[[Dict[str, int]], None]] = None,
        on_strm_deleted: Optional[Callable[[Path], None]] = None,
        generate_blacklist: Iterable[str] = (),
        cleanup_orphans: bool = True,
) -> Dict[str, int]:
    """用导出目录树比对本地 STRM，只补缺失（或按需覆盖）。

    ``generate_blacklist``（dev.19，抄 115STRM）：文件名命中黑名单的云视频
    不补齐，但仍进期望集合（115STRM 全量里期望登记在黑名单检查之前，
    已有的 .strm 不会因此被清掉）；命中数计 ``stats["blacklisted"]``。
    ``cleanup_orphans=False`` 时跳过内部的 ``sweep_orphan_strms``（目录对
    模式下由服务层统一按 115STRM remove_unless 清理，避免两套口径打架）。
    """
    stats: Dict[str, int] = {
        "directories": 0,
        "files": 0,
        "created": 0,
        "updated": 0,
        "skipped": 0,
        "errors": 0,
        "exported": 0,
        "orphans": 0,
        "blacklisted": 0,
    }
    blacklist = [
        str(item or "").strip()
        for item in (generate_blacklist or ())
        if str(item or "").strip()
    ]
    from ..domain.cloud import CloudDriveCapability

    if not provider.supports(CloudDriveCapability.STRM_EXPORT):
        stats["errors"] += 1
        logger.warning("STRM 增量：当前网盘不支持导出目录树")
        return stats

    directory_ops = _directory_ops(provider)
    lookup = directory_ops.resolve_directory(cloud_root)
    if not lookup.checked or lookup.directory_id is None:
        stats["errors"] += 1
        logger.warning(f"STRM 增量：无法解析媒体库根目录 {cloud_root}")
        return stats

    extensions = {
        str(ext or "").strip().lower()
        for ext in video_extensions
        if str(ext or "").strip()
    }
    root_path = "/" + str(cloud_root or "/").replace("\\", "/").strip("/")

    started = time.monotonic()
    exporter = provider.require(CloudDriveCapability.STRM_EXPORT)
    try:
        tree_paths = list(
            exporter.export_directory_tree(
                str(lookup.directory_id), timeout_seconds=timeout_seconds,
            )
        )
    except Exception as error:  # noqa: BLE001 - 导出失败交由调用方降级
        stats["errors"] += 1
        logger.warning(f"STRM 增量：导出目录树失败（{error}）")
        return stats

    stats["exported"] = len(tree_paths)
    logger.info(
        f"STRM 增量：目录树 {len(tree_paths)} 条路径，"
        f"耗时 {time.monotonic() - started:.1f} 秒"
    )

    # 第一遍：只算差异，不产生网盘请求
    pending: Dict[str, List[str]] = {}
    expected_local: List[str] = []
    for raw_path in tree_paths:
        relative = str(raw_path or "").replace("\\", "/").strip()
        if not relative:
            continue
        if not relative.startswith("/"):
            relative = "/" + relative
        name = Path(relative).name
        if not name:
            continue
        suffix = Path(name).suffix.lower()
        if suffix not in extensions:
            continue  # 目录行与非视频文件
        parent_relative = relative.rsplit("/", 1)[0]
        parent_relative = _strip_duplicated_prefix(root_path, parent_relative)
        cloud_dir = (
            f"{root_path.rstrip('/')}{parent_relative}"
            if parent_relative not in ("", "/")
            else root_path
        )
        stats["files"] += 1
        try:
            target = generator.local_path(
                local_root, cloud_root, cloud_dir, name,
            )
        except Exception as error:  # noqa: BLE001
            logger.debug(f"STRM 增量：路径计算失败 {cloud_dir}/{name}（{error}）")
            stats["errors"] += 1
            continue
        try:
            expected_local.append(str(target.resolve()))
        except OSError:
            expected_local.append(str(target))
        # dev.19：黑名单命中的文件仍进期望集合（不删已有 .strm），只不补齐。
        lowered = name.lower()
        if any(word.lower() in lowered for word in blacklist):
            stats["blacklisted"] += 1
            stats["skipped"] += 1
            continue
        if target.exists() and not overwrite:
            stats["skipped"] += 1
            continue
        pending.setdefault(cloud_dir, []).append(name)

    # 1.33.0：顺手清掉「本地有、115 已无」的陈旧指针（存量重复自愈）。
    # 放在补齐之前：本轮的期望集合已经算全，新写的文件天然在集合里。
    # dev.19：目录对模式下由服务层按 115STRM remove_unless 统一清理，
    # 这里按 cleanup_orphans 开关跳过内部清扫。
    swept: List[Path] = []
    if cleanup_orphans:
        try:
            swept = sweep_orphan_strms(
                generator, local_root, cloud_root, expected_local,
            )
        except Exception as error:  # noqa: BLE001 - 清扫失败不影响补齐
            swept = []
            logger.debug(f"陈旧 STRM 清扫异常（忽略）：{error}", exc_info=True)
    if swept:
        stats["orphans"] = len(swept)
        if on_strm_deleted is not None:
            for path in swept:
                try:
                    on_strm_deleted(path)
                except Exception as error:  # noqa: BLE001 - 登记失败不影响主流程
                    logger.debug(
                        f"陈旧 STRM 删除登记失败：{path}（{error}）",
                        exc_info=True,
                    )

    if not pending:
        logger.info(
            f"STRM 增量：无缺失，检查 {stats['files']} 个视频，"
            f"耗时 {time.monotonic() - started:.1f} 秒"
        )
        return stats

    logger.info(
        f"STRM 增量：待补 {sum(len(v) for v in pending.values())} 个文件，"
        f"涉及 {len(pending)} 个目录"
    )

    # 第二遍：只对差异目录各取一次列表，拿 pickcode 后落盘
    for cloud_dir, names in pending.items():
        if progress:
            progress(stats)
        lookup = directory_ops.resolve_directory(cloud_dir)
        if not lookup.checked or lookup.directory_id is None:
            stats["errors"] += len(names)
            logger.warning(f"STRM 增量：无法解析目录 {cloud_dir}")
            continue
        listing = directory_ops.list_directory(str(lookup.directory_id))
        if not listing.checked:
            stats["errors"] += len(names)
            continue
        stats["directories"] += 1
        index = {
            str(getattr(item, "name", "") or "").strip(): item
            for item in listing.files
            if not getattr(item, "is_directory", False)
        }
        for name in names:
            item = index.get(name)
            if item is None:
                stats["errors"] += 1
                logger.debug(f"STRM 增量：目录列表中未找到 {cloud_dir}/{name}")
                continue
            values = reference_values(item) or {}
            if not values:
                stats["skipped"] += 1
                continue
            try:
                target = generator.local_path(
                    local_root, cloud_root, cloud_dir, name,
                )
                existed = target.exists()
                generator.write(
                    local_root=local_root,
                    cloud_root=cloud_root,
                    cloud_dir=cloud_dir,
                    file_name=name,
                    template_values=values,
                )
                if existed:
                    stats["updated"] += 1
                else:
                    stats["created"] += 1
            except Exception as error:  # noqa: BLE001
                stats["errors"] += 1
                logger.warning(f"STRM 增量：写入失败 {cloud_dir}/{name}（{error}）")

    logger.info(
        f"STRM 增量完成：新增 {stats['created']}，更新 {stats['updated']}，"
        f"跳过 {stats['skipped']}，失败 {stats['errors']}，"
        f"清陈旧指针 {stats.get('orphans', 0)}，"
        f"耗时 {time.monotonic() - started:.1f} 秒"
    )
    return stats
