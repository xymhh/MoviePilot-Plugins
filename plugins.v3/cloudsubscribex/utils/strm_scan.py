"""STRM 全量校准：按目录 CID 遍历媒体库并补齐/校准本地 STRM。"""

from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional

from .strm import StrmGenerator, StrmTemplateError
from .strm_export import _directory_ops

logger = logging.getLogger(__name__)


def _normalize_scan_path(path: str) -> str:
    """云路径归一化（visited 键与断点续扫共用）。"""
    return "/" + str(path or "/").replace("\\", "/").strip("/")


def _visit_key(cid: str, dir_path: str) -> str:
    """目录在 visited 里的键：有 cid 用 cid，缺 cid 用规范化路径。

    dev.23 修复 D(a)：旧代码一律用 cid，缺 id 的目录全是 ""，
    多个缺 id 子目录被合并成一个，后面的悄悄跳过。
    """
    if cid:
        return cid
    return "path:" + _normalize_scan_path(dir_path)


def _load_scan_state(
        state_store: Any, cloud_root: str,
) -> Optional[Dict[str, Any]]:
    """读取上次未扫完的续扫状态；根目录不一致则丢弃。

    ``state_store`` 需提供 ``load_scan_state()``，本插件里就是
    ``CloudSubscribeDataStore``（状态落在 runtime_records 表）。

    dev.23：断点按 cloud_root 分键（payload 里 ``roots``），多对时
    各对互不干扰；期望集合也随断点持久化，续扫轮加载旧期望再续。
    旧单槽形态（顶层 cloud_root/pending）仍兼容：是本根的断点就当
    这一根的旧条目读。
    """
    if state_store is None:
        return None
    try:
        payload = state_store.load_scan_state()
    except Exception as error:  # noqa: BLE001 - 状态坏了就从头扫
        logger.debug(f"STRM 全量校准：续扫状态读取失败：{error}", exc_info=True)
        return None
    if not isinstance(payload, dict):
        return None
    entry = None
    roots = payload.get("roots")
    if isinstance(roots, dict):
        entry = roots.get(cloud_root)
    elif payload.get("cloud_root") == cloud_root:
        entry = payload
    if not isinstance(entry, dict):
        return None
    pending = entry.get("pending")
    if not isinstance(pending, list) or not pending:
        return None
    visited = entry.get("visited")
    expected = entry.get("expected")
    return {
        "pending": [
            (str(item[0]), str(item[1]))
            for item in pending
            if isinstance(item, (list, tuple)) and len(item) == 2
        ],
        "visited": [str(item) for item in visited] if isinstance(visited, list) else [],
        "expected": [str(item) for item in expected] if isinstance(expected, list) else [],
    }


def _save_scan_state(
        state_store: Any,
        cloud_root: str,
        stack: List[tuple],
        visited: set,
        expected: Iterable[str] = (),
) -> bool:
    """把未扫目录 + 已攒期望写库，供下次分批续扫（按 cloud_root 分键）。

    dev.23：旧单槽一个 key 存全部对，后一对覆盖前一对的断点；现在
    payload 里按根分 ``roots``，各对互不干扰；期望集合也随断点持久化
    （否则续扫轮的期望只有本批，拿去比全量本地就是 17:12 的删法）。
    旧单槽 payload 读到时按本根迁移进 ``roots``。
    """
    if state_store is None:
        return False
    try:
        payload = state_store.load_scan_state()
    except Exception as error:  # noqa: BLE001 - 读不到旧状态就从空起
        logger.debug(f"STRM 全量校准：续扫状态读取失败：{error}", exc_info=True)
        payload = None
    if not isinstance(payload, dict):
        payload = {}
    roots = payload.get("roots")
    if not isinstance(roots, dict):
        roots = {}
        if (payload.get("cloud_root") == cloud_root
                and isinstance(payload.get("pending"), list)):
            roots[cloud_root] = {
                key: payload[key]
                for key in ("pending", "visited")
                if key in payload
            }
    roots[cloud_root] = {
        "pending": [[cid, path] for cid, path in stack],
        "visited": sorted(visited),
        "expected": [str(item) for item in (expected or ())],
        "saved_at": int(time.time()),
    }
    try:
        return bool(state_store.save_scan_state({"roots": roots}))
    except Exception as error:  # noqa: BLE001
        logger.warning(f"STRM 全量校准：续扫状态写入失败：{error}")
        return False


def _clear_scan_state(state_store: Any, cloud_root: Optional[str] = None) -> None:
    """清断点：传 cloud_root 时只清该根（多对互不干扰），不传清整槽。

    dev.23：旧代码一律整槽清掉——多对时先跑完的一对会把后一对还没
    续完的断点清掉（17:12 复盘时第 2 轮两对都从头扫就是这么来的）。
    """
    if state_store is None:
        return
    if cloud_root is None:
        try:
            state_store.clear_scan_state()
        except Exception as error:  # noqa: BLE001
            logger.debug(f"STRM 全量校准：续扫状态清理失败：{error}", exc_info=True)
        return
    try:
        payload = state_store.load_scan_state()
    except Exception as error:  # noqa: BLE001 - 读不到就按无状态走
        logger.debug(f"STRM 全量校准：续扫状态读取失败：{error}", exc_info=True)
        return
    if not isinstance(payload, dict):
        return
    roots = payload.get("roots")
    if isinstance(roots, dict):
        if cloud_root not in roots:
            return
        del roots[cloud_root]
        try:
            if not roots:
                state_store.clear_scan_state()
            else:
                state_store.save_scan_state({"roots": roots})
        except Exception as error:  # noqa: BLE001
            logger.debug(f"STRM 全量校准：续扫状态清理失败：{error}", exc_info=True)
        return
    # 旧单槽形态：是本根的断点就整槽清掉，不是则不动。
    if payload.get("cloud_root") == cloud_root:
        try:
            state_store.clear_scan_state()
        except Exception as error:  # noqa: BLE001
            logger.debug(f"STRM 全量校准：续扫状态清理失败：{error}", exc_info=True)


def rebuild_strm_tree(
        provider: Any,
        generator: StrmGenerator,
        local_root: str,
        cloud_root: str,
        video_extensions: Iterable[str],
        reference_values: Callable[[Any], Dict[str, str]],
        overwrite: bool = False,
        overwrite_mode: str = "smart",
        progress: Optional[Callable[[Dict[str, int]], None]] = None,
        interval_seconds: float = 0.0,
        time_budget_seconds: float = 0.0,
        state_store: Any = None,
        generate_blacklist: Iterable[str] = (),
) -> Dict[str, Any]:
    """从 ``cloud_root`` 起按 cid 递归，为每个视频补齐 STRM.

    ``provider`` 需提供 ``resolve_directory(path)`` 与 ``list_directory(cid)``；
    目录项使用统一的 ``CloudFile``（``id``/``name``/``is_directory``）。
    不删除任何网盘文件；``overwrite=False`` 时只补缺失。
    ``generate_blacklist``（dev.19，抄 115STRM）：文件名命中黑名单的视频
    不生成，但仍算期望路径（115STRM 全量里期望登记在黑名单检查之前，
    已有的 .strm 不会因此被清掉）；命中数计 ``stats["blacklisted"]``。

    dev.23：stats 里多 ``resumed``（本轮是否从断点续扫）与
    ``expected_paths``（本对累计的期望集合：断点里攒下的旧期望 +
    本轮新扫的）；缺 id 目录按路径重解析、缺 pickcode 的视频计 errors。
    """
    stats: Dict[str, Any] = {
        "directories": 0,
        "files": 0,
        "created": 0,
        "updated": 0,
        "skipped": 0,
        "errors": 0,
        "blacklisted": 0,
        "resumed": 0,
    }
    # dev.23：本对累计的期望集合（本轮新扫 + 断点里攒下的旧期望），
    # 随断点持久化、跑完随 stats 返回；上层 remove_unless 只在
    # “从头开始且未中断、全部对扫完”的轮次才用它比全量本地。
    expected: List[str] = []
    seen_expected: set = set()

    def _note_expected(strm_path: Any) -> None:
        try:
            key = str(Path(strm_path).resolve())
        except OSError:
            key = str(strm_path)
        if key not in seen_expected:
            seen_expected.add(key)
            expected.append(key)

    blacklist = [
        str(item or "").strip()
        for item in (generate_blacklist or ())
        if str(item or "").strip()
    ]
    directory_ops = _directory_ops(provider)
    lookup = directory_ops.resolve_directory(cloud_root)
    if not lookup.checked or lookup.directory_id is None:
        stats["errors"] += 1
        stats["expected_paths"] = expected
        logger.warning(f"STRM 全量校准：无法解析媒体库根目录 {cloud_root}")
        return stats

    extensions = {
        str(ext or "").strip().lower()
        for ext in video_extensions
        if str(ext or "").strip()
    }
    root_path = "/" + str(cloud_root or "/").replace("\\", "/").strip("/")
    resumed = _load_scan_state(state_store, root_path)
    if resumed:
        stack: List[tuple] = list(resumed["pending"])
        visited = set(resumed["visited"])
        for item in resumed.get("expected") or ():
            if item not in seen_expected:
                seen_expected.add(item)
                expected.append(item)
        stats["resumed"] = 1
        logger.info(
            f"STRM 全量校准：从上次断点续扫，剩余 {len(stack)} 个目录待处理"
            f"，已攒期望 {len(expected)} 个"
        )
    else:
        stack = [(str(lookup.directory_id), root_path)]
        visited = set()
    deadline = (
        time.monotonic() + float(time_budget_seconds)
        if time_budget_seconds and time_budget_seconds > 0
        else None
    )

    while stack:
        if deadline is not None and time.monotonic() > deadline:
            _save_scan_state(state_store, root_path, stack, visited, expected)
            stats["interrupted"] = 1
            stats["pending_directories"] = len(stack)
            stats["expected_paths"] = expected
            logger.info(
                f"STRM 全量校准：本次已达时间上限，剩余 {len(stack)} 个目录"
                f"留待下次续扫，已攒期望 {len(expected)} 个"
            )
            return stats
        cid, dir_path = stack.pop()
        visit_key = _visit_key(cid, dir_path)
        if visit_key in visited:
            continue
        visited.add(visit_key)
        if not cid:
            # dev.23 修复 D(a)：目录缺 id 时按路径重解析拿真实 cid；
            # 解析失败计 errors（loud），不静默跳过整棵子树。
            resolved = directory_ops.resolve_directory(dir_path)
            if not resolved.checked or resolved.directory_id is None:
                stats["errors"] += 1
                logger.warning(
                    f"STRM 全量校准：目录缺 id 且按路径解析失败：{dir_path}"
                )
                continue
            cid = str(resolved.directory_id)
        listing = directory_ops.list_directory(cid)
        if not listing.checked:
            stats["errors"] += 1
            continue
        stats["directories"] += 1
        if progress and stats["directories"] % 200 == 0:
            progress(stats)
        if interval_seconds > 0:
            # 目录间主动节流：iterdir 的 cooldown 只在「翻页」之间生效，
            # 小目录单页返回时不会经过账号级限流器，全量扫描必须自己减速。
            time.sleep(interval_seconds)

        for item in listing.files:
            name = str(getattr(item, "name", "") or "").strip()
            if not name:
                continue
            child_path = (
                f"{dir_path.rstrip('/')}/{name}"
                if dir_path != "/" else f"/{name}"
            )
            if getattr(item, "is_directory", False):
                stack.append((str(item.id), child_path))
                continue
            if Path(name).suffix.lower() not in extensions:
                continue

            stats["files"] += 1
            # dev.19：黑名单命中的文件仍算期望路径（调一次 local_path 让
            # 记录型生成器记下），只不写盘、不渲染。
            lowered_name = name.lower()
            if any(word.lower() in lowered_name for word in blacklist):
                stats["blacklisted"] += 1
                try:
                    _note_expected(generator.local_path(
                        local_root=local_root,
                        cloud_root=cloud_root,
                        cloud_dir=dir_path,
                        file_name=name,
                    ))
                except StrmTemplateError as error:
                    stats["errors"] += 1
                    logger.debug(f"STRM 全量校准模板错误：{child_path}：{error}")
                stats["skipped"] += 1
                continue
            try:
                values = reference_values(item) or {}
                if not values:
                    # dev.23 修复 D(b)：缺 pickcode 意味着后续生成也写不
                    # 出有效 .strm；只计 skipped 会让残缺遍历看起来干净，
                    # 且期望集合丢了这一项。计 errors（fail-open：上层
                    # remove_unless 见 has_failures 即跳过），不静默丢期望。
                    stats["errors"] += 1
                    logger.warning(
                        f"STRM 全量校准：{child_path} 缺模板变量"
                        "（pickcode 为空），跳过生成"
                    )
                    continue
                content = generator.render(
                    file_name=name,
                    file_path=child_path,
                    template_values=values,
                )
                strm_path = generator.local_path(
                    local_root=local_root,
                    cloud_root=cloud_root,
                    cloud_dir=dir_path,
                    file_name=name,
                )
                _note_expected(strm_path)
                if strm_path.is_file():
                    # 覆盖模式（2026-12-10）：skip=只补缺失；smart=内容不一致
                    # 才重写；always=无条件重写（模板大改时用）。旧布尔
                    # overwrite=True 等价 always。
                    mode = str(overwrite_mode or "").strip().lower()
                    if mode not in ("skip", "smart", "always"):
                        mode = "always" if overwrite else "smart"
                    existing = strm_path.read_text(encoding="utf-8", errors="ignore")
                    if mode == "skip":
                        stats["skipped"] += 1
                        continue
                    if mode == "smart" and existing == content:
                        stats["skipped"] += 1
                        continue
                    stats["updated"] += 1
                else:
                    stats["created"] += 1
                generator.write(
                    local_root=local_root,
                    cloud_root=cloud_root,
                    cloud_dir=dir_path,
                    file_name=name,
                    template_values=values,
                )
            except StrmTemplateError as error:
                stats["errors"] += 1
                logger.debug(f"STRM 全量校准模板错误：{child_path}：{error}")
            except OSError as error:
                stats["errors"] += 1
                logger.debug(f"STRM 全量校准写盘失败：{child_path}：{error}")
    _clear_scan_state(state_store, root_path)
    stats["expected_paths"] = expected
    return stats
