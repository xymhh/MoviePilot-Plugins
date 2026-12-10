"""
剧集查询服务：扫描任务状态机 + 后台线程 + 结果有效期。

扫描只读，不改任何文件，不提供删除能力。
"""

import re
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from .analyzer import compute_season, drama_status, group_duplicates
from .scanner import DramaScanner, _now_iso
from .store import get_last_scan, get_result, replace_drama, save_scan_result

try:
    from app.sdk.logging import logger
except Exception:  # 单测环境没有宿主
    import logging

    logger = logging.getLogger(__name__)


def _parse_iso(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except ValueError:
        return None


def _show_dir_of(path: str) -> str:
    """文件所在剧集目录：Season 子目录再往上一层，转存根直放文件则为根目录。"""
    parent = Path(path).parent
    if re.match(r"(?i)^(season|S)\s*\d+$", parent.name or ""):
        parent = parent.parent
    return str(parent)


class DramaInspectorService:
    """
    单例服务：同一时间只跑一个扫描；进度放内存里，前端 2 秒轮询。

    依赖（chain / storage / 会话）默认从运行期插件实例取，单测可注入。
    """

    def __init__(
        self,
        chain: Any = None,
        storage_chain: Any = None,
        session_factory: Optional[Callable[[], Any]] = None,
        history_lookup: Optional[Callable[[List[str]], set]] = None,
        scanner_factory: Optional[Callable[..., DramaScanner]] = None,
    ):
        self._chain = chain
        self._storage_chain = storage_chain
        self._session_factory = session_factory
        self._history_lookup = history_lookup
        self._scanner_factory = scanner_factory
        self._lock = threading.Lock()
        self._running = False
        self._progress: Optional[Dict[str, Any]] = None
        self._tmdb_cache: Any = None

    def _resolve_chain(self) -> Any:
        if self._chain is not None:
            return self._chain
        from ..core.config import configer

        return configer.plugin_instance.chain

    def _resolve_storage_chain(self) -> Any:
        if self._storage_chain is not None:
            return self._storage_chain
        from app.chain.storage import StorageChain

        return StorageChain()

    def _session(self) -> Any:
        """开一个插件数据库会话（上下文管理器），调用方负责 commit。"""
        if self._session_factory is not None:
            return self._session_factory()
        from ..db_manager import ct_db_manager

        return ct_db_manager.get_database().session()

    def _tmdb_cache_obj(self) -> Any:
        if self._tmdb_cache is None:
            try:
                from app.sdk.cache import TTLCache

                self._tmdb_cache = TTLCache(
                    maxsize=4096,
                    ttl=7 * 24 * 3600,
                    region="p115strmhelperx:drama_inspector:tmdb",
                )
            except Exception:
                self._tmdb_cache = {}
        return self._tmdb_cache

    def _default_history_lookup(self, paths: List[str]) -> set:
        """批量查整理成功记录：按转存根做 text 包含查询，只做标注，失败返回空集。"""
        try:
            from app.sdk.queries import (
                MAX_QUERY_PAGE_SIZE,
                QueryPageRequest,
                QuerySort,
                QuerySortDirection,
                QuerySortField,
                TransferHistoryFilter,
                list_transfer_history,
            )
        except Exception:
            return set()
        wanted = set(paths)
        found: set = set()
        roots = {str(Path(p).parts[0]) for p in paths if p}
        for root in sorted(roots)[:8]:
            page_number = 1
            try:
                while page_number <= 50 and not wanted.issubset(found):
                    page = list_transfer_history(
                        filters=TransferHistoryFilter(text=root, status=True),
                        page=QueryPageRequest(
                            page=page_number,
                            count=MAX_QUERY_PAGE_SIZE,
                            sort=QuerySort(
                                field=QuerySortField.ID,
                                direction=QuerySortDirection.ASC,
                            ),
                        ),
                    )
                    for item in page.items or []:
                        src = getattr(item, "src", None)
                        if src in wanted:
                            found.add(src)
                    if not page.has_next or not page.items:
                        break
                    page_number += 1
            except Exception:
                continue
        return found

    def _build_scanner(self, progress_cb: Optional[Callable[..., None]] = None) -> DramaScanner:
        if self._scanner_factory is not None:
            return self._scanner_factory(progress_cb=progress_cb)
        return DramaScanner(
            chain=self._resolve_chain(),
            storage_chain=self._resolve_storage_chain(),
            history_lookup=self._history_lookup or self._default_history_lookup,
            tmdb_cache=self._tmdb_cache_obj(),
            progress_cb=progress_cb,
        )

    def status(self, ttl_hours: int = 24) -> Dict[str, Any]:
        """当前状态：是否在扫、进度、上次扫描（带是否过期）。"""
        with self._lock:
            running = self._running
            progress = dict(self._progress) if self._progress else None
        last = None
        try:
            with self._session() as db:
                last = get_last_scan(db)
        except Exception as e:
            logger.warning(f"【剧集查询】读上次扫描失败: {e}")
        if last is not None:
            finished = _parse_iso(last.get("finished_at"))
            expired = True
            if finished is not None:
                expired = datetime.now(timezone.utc) > finished + timedelta(hours=ttl_hours)
            last = dict(last)
            last["expired"] = expired
        return {"scanning": running, "progress": progress, "last_scan": last}

    def start_scan(self, scope: str = "all") -> Tuple[bool, str]:
        """启动后台扫描，立即返回。返回 (是否启动, 提示)。"""
        scope = scope if scope in ("all", "library", "transfer") else "all"
        with self._lock:
            if self._running:
                return False, "扫描进行中，请稍后再试"
            self._running = True
            self._progress = {"current_dir": "", "files_found": 0, "dirs_done": 0, "dirs_total": 0}
        try:
            from ..core.config import configer

            if not configer.get_config("enabled") or not configer.get_config("cookies"):
                with self._lock:
                    self._running = False
                    self._progress = None
                return False, "插件未启用或未配置cookie"
        except Exception:
            pass
        try:
            from ..service import servicer

            def _run() -> None:
                self._run_scan(scope)

            with servicer.sync_operation():
                servicer.start_background_sync(_run, "drama-inspector-scan")
        except Exception:
            # 没有 servicer 的环境（单测）直接起线程
            thread = threading.Thread(target=self._run_scan, args=(scope,), daemon=True)
            thread.start()
        return True, "扫描已启动，后台进行中"

    def _run_scan(self, scope: str) -> None:
        try:
            scanner = self._build_scanner(progress_cb=self._on_progress)
            result = scanner.scan(scope=scope)
            with self._session() as db:
                save_scan_result(db, result, status="done")
                db.commit()
            logger.info(
                f"【剧集查询】扫描完成：{result.get('dirs_scanned', 0)} 个目录、"
                f"{result.get('files_found', 0)} 个文件、{len(result.get('dramas', []))} 部剧"
            )
        except Exception as e:
            logger.error(f"【剧集查询】后台扫描失败: {e}", exc_info=True)
            try:
                with self._session() as db:
                    save_scan_result(
                        db,
                        {
                            "started_at": _now_iso(),
                            "finished_at": _now_iso(),
                            "scope": scope,
                            "dirs_scanned": 0,
                            "files_found": 0,
                            "dramas": [],
                            "duplicates": [],
                            "unrecognized": [],
                        },
                        status="failed",
                        error=str(e),
                    )
                    db.commit()
            except Exception:
                pass
        finally:
            with self._lock:
                self._running = False
                self._progress = None

    def _on_progress(self, current_dir: str, files_found: int, dirs_done: int, dirs_total: int) -> None:
        with self._lock:
            self._progress = {
                "current_dir": current_dir,
                "files_found": files_found,
                "dirs_done": dirs_done,
                "dirs_total": dirs_total,
            }

    def result(
        self, region: Optional[str] = None, status_filter: Optional[str] = None
    ) -> Dict[str, Any]:
        """取最新一次扫描结果（带筛选）。"""
        with self._session() as db:
            last = get_last_scan(db)
            if not last:
                return {"scan": None, "dramas": [], "duplicates": [], "unrecognized": []}
            return get_result(db, last["id"], region=region, status_filter=status_filter)

    def refresh_drama(self, tmdb_id: int, season: Optional[int] = None) -> Tuple[bool, Any]:
        """
        单部剧重新识别：按库里存的文件路径找到剧集目录，重扫那几个目录，
        替换这部剧的季/集行与相关重复组。

        :return: (是否成功, 剧集 dict 或错误提示)
        """
        with self._session() as db:
            last = get_last_scan(db)
            if not last:
                return False, "还没有扫描结果，先扫一遍"
            res = get_result(db, last["id"])
        drama = next((d for d in res["dramas"] if d["tmdb_id"] == tmdb_id), None)
        if not drama:
            return False, "这部剧不在上次扫描结果里"
        if season is not None:
            drama["seasons"] = [s for s in drama["seasons"] if s["season_no"] == season]
            if not drama["seasons"]:
                return False, "这部剧没有这一季"

        show_dirs: Dict[Tuple[str, str, str], bool] = {}
        for s in drama["seasons"]:
            for ep in s["episodes"]:
                for f in ep.get("files", []):
                    show_dirs[(f.get("storage", ""), _show_dir_of(f["path"]), f.get("location", "transfer"))] = True

        scanner = self._build_scanner()
        recognized_all: List[Dict[str, Any]] = []
        merged: Optional[Dict[str, Any]] = None
        for (storage, show_dir, location) in sorted(show_dirs):
            try:
                from pathlib import Path as _Path

                item = scanner.storage_chain.get_file_item(storage=storage, path=_Path(show_dir))
            except Exception:
                item = None
            if item is None:
                continue
            one, recognized, _unrec = scanner.scan_show_dir(item, location)
            recognized_all.extend(recognized)
            if one is None:
                continue
            if merged is None:
                merged = one
            else:
                for season_no, sdata in one["seasons"].items():
                    if season_no not in merged["seasons"]:
                        merged["seasons"][season_no] = sdata
                    else:
                        flat = []
                        for ep in merged["seasons"][season_no]["episodes"]:
                            flat.extend(ep.get("files", []))
                        for ep in sdata["episodes"]:
                            flat.extend(ep.get("files", []))
                        tmdb_eps = scanner.tmdb_episodes(tmdb_id, season_no)
                        merged["seasons"][season_no] = compute_season(season_no, tmdb_eps, flat)
                merged["status"] = drama_status(
                    {s: scanner.tmdb_episodes(tmdb_id, s) for s in merged["seasons"]}
                )
        if merged is None:
            return False, "重新识别失败：找不到这部剧的目录"
        seasons = [merged["seasons"][s] for s in sorted(merged["seasons"])]
        new_drama = {
            "tmdb_id": merged["tmdb_id"],
            "title": merged.get("title", drama["title"]),
            "year": merged.get("year", drama.get("year", "")),
            "region": merged.get("region", drama.get("region", "其他")),
            "status": merged.get("status", "未知"),
            "missing_count": sum(len(s["missing"]) for s in seasons),
            "duplicate_count": 0,
            "seasons": seasons,
        }
        new_duplicates = group_duplicates(recognized_all)
        new_drama["duplicate_count"] = len(
            [d for d in new_duplicates if d["tmdb_id"] == tmdb_id]
        )
        with self._session() as db:
            replace_drama(db, last["id"], new_drama, new_duplicates)
            db.commit()
            res = get_result(db, last["id"])
        refreshed = next((d for d in res["dramas"] if d["tmdb_id"] == tmdb_id), None)
        return True, refreshed


# 模块级单例：Api 层直接用
drama_service = DramaInspectorService()
