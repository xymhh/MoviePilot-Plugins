"""
剧集查询扫描器：只读扫描，不改任何文件、不删任何东西。

流程：定扫描目录（媒体库剧集目录 + 待整理目录）→ 分页列文件
→ 按目录包识别一次（识别失败的文件单独走每文件识别兜底）
→ 调 TMDB 拿季集数（7 天缓存）→ 算缺集 / 重复组 → 写数据库。

MoviePilot 的链（chain / StorageChain / DirectoryHelper）都由调用方注入，
便于单测用假对象驱动；app.* 只在方法内懒导入，模块本身不依赖宿主。
"""

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from .analyzer import compute_season, drama_status, group_duplicates
from .classifier import classify_region, parse_resolution

# 媒体文件后缀兜底（运行时优先用 settings.RMT_MEDIAEXT）
DEFAULT_MEDIA_EXTS = frozenset(
    {
        ".mkv", ".mp4", ".ts", ".avi", ".rmvb", ".wmv", ".mov",
        ".flv", ".webm", ".mpg", ".mpeg", ".m2ts", ".m2t", ".iso",
    }
)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _norm_ext(ext: Optional[str]) -> str:
    ext = (ext or "").strip().lower()
    if not ext:
        return ""
    return ext if ext.startswith(".") else f".{ext}"


class DramaScanner:
    """
    扫描器：把目录里的视频文件认出来，分到各部剧、季、集，算出缺集与重复。

    :param chain: MediaChain（recognize_media / tmdb_episodes），单测可传假对象
    :param storage_chain: StorageChain（get_file_item / list_files），None 时懒建
    :param directory_helper: DirectoryHelper（get_library_dirs），None 时懒用
    :param history_lookup: callable(list[str]) -> set[str]，入参转存文件路径，
        返回其中有成功整理记录的路径集合；None 表示不标注
    :param storage_module: 115 存储名（如 u115 / 115网盘Plus），None 时读插件配置
    :param transfer_paths: 待整理目录（换行分隔字符串或列表），None 时读插件配置
    :param media_exts: 媒体后缀集合，None 时读 settings.RMT_MEDIAEXT，拿不到用兜底
    :param tmdb_cache: dict-like 缓存（get/set），供 tmdb_episodes 跨扫描复用
    :param meta_factory: callable(title, isfile=False) -> MetaBase，None 时用 MetaVideo
    :param progress_cb: callable(current_dir, files_found, dirs_done, dirs_total)
    """

    def __init__(
        self,
        chain: Any,
        storage_chain: Any = None,
        directory_helper: Any = None,
        history_lookup: Optional[Callable[[List[str]], set]] = None,
        storage_module: Optional[str] = None,
        transfer_paths: Optional[Any] = None,
        media_exts: Optional[Any] = None,
        tmdb_cache: Optional[Any] = None,
        meta_factory: Optional[Callable[..., Any]] = None,
        progress_cb: Optional[Callable[..., None]] = None,
    ):
        self.chain = chain
        self._storage_chain = storage_chain
        self._directory_helper = directory_helper
        self.history_lookup = history_lookup
        self._storage_module = storage_module
        self._transfer_paths = transfer_paths
        self._media_exts = media_exts
        self.tmdb_cache: Any = tmdb_cache if tmdb_cache is not None else {}
        self._meta_factory = meta_factory
        self.progress_cb = progress_cb

    # -- 懒解析的运行期依赖 --

    @property
    def storage_chain(self) -> Any:
        if self._storage_chain is None:
            from app.chain.storage import StorageChain

            self._storage_chain = StorageChain()
        return self._storage_chain

    @property
    def storage_module(self) -> str:
        if self._storage_module is None:
            try:
                from ..core.config import configer

                self._storage_module = configer.storage_module or "u115"
            except Exception:
                self._storage_module = "u115"
        return self._storage_module

    @property
    def media_exts(self) -> Any:
        if self._media_exts is None:
            try:
                from app.sdk.config import settings

                exts = getattr(settings, "RMT_MEDIAEXT", None) or []
                self._media_exts = {_norm_ext(e) for e in exts if _norm_ext(e)}
            except Exception:
                self._media_exts = set()
            if not self._media_exts:
                self._media_exts = set(DEFAULT_MEDIA_EXTS)
        return self._media_exts

    def _make_meta(self, title: str, isfile: bool = False) -> Any:
        if self._meta_factory is not None:
            return self._meta_factory(title, isfile=isfile)
        from app.sdk.media import MetaVideo

        return MetaVideo(title=title, isfile=isfile)

    # -- 扫描目录 --

    def resolve_roots(self, scope: str = "all") -> List[Tuple[str, str, str]]:
        """
        定扫描目录：[(存储, 路径, 位置)]，位置为 library 或 transfer。
        """
        roots: List[Tuple[str, str, str]] = []
        if scope in ("all", "library"):
            helper = self._directory_helper
            if helper is None:
                from app.application.directory import DirectoryHelper

                helper = DirectoryHelper
            try:
                for d in helper.get_library_dirs() or []:
                    if not getattr(d, "library_path", None):
                        continue
                    media_type = getattr(d, "media_type", None)
                    if media_type and media_type != "tv":
                        continue
                    storage = getattr(d, "library_storage", None) or self.storage_module
                    roots.append((storage, str(d.library_path), "library"))
            except Exception:
                pass
        if scope in ("all", "transfer"):
            paths = self._transfer_path_list()
            for p in paths:
                roots.append((self.storage_module, p, "transfer"))
        return roots

    def _transfer_path_list(self) -> List[str]:
        raw = self._transfer_paths
        if raw is None:
            try:
                from ..core.config import configer

                raw = configer.pan_transfer_paths
            except Exception:
                raw = None
        if not raw:
            return []
        if isinstance(raw, (list, tuple, set)):
            items = [str(p).strip() for p in raw]
        else:
            items = [p.strip() for p in str(raw).replace(";", "\n").split("\n")]
        return [p for p in items if p]

    # -- TMDB --

    def tmdb_episodes(self, tmdb_id: int, season: int) -> Optional[List[Dict[str, Any]]]:
        """
        季集数：缓存 7 天由调用方提供的 tmdb_cache 保证（这里只做键去重）。
        出错或返回空都算拿不到，返回 None，不瞎报缺集。
        """
        key = f"{tmdb_id}:{season}"
        try:
            cached = self.tmdb_cache.get(key)
        except Exception:
            cached = None
        if cached is not None:
            return cached
        try:
            episodes = self.chain.tmdb_episodes(tmdbid=tmdb_id, season=season) or []
        except Exception:
            return None
        if not episodes:
            return None
        out = [
            {"episode_number": e.get("episode_number"), "air_date": e.get("air_date")}
            for e in episodes
            if getattr(e, "get", None) and e.get("episode_number") is not None
        ]
        if not out:
            # 兼容对象式返回（episode_number / air_date 属性）
            out = [
                {
                    "episode_number": getattr(e, "episode_number", None),
                    "air_date": getattr(e, "air_date", None),
                }
                for e in episodes
                if getattr(e, "episode_number", None) is not None
            ]
        try:
            self.tmdb_cache[key] = out
        except Exception:
            pass
        return out or None

    # -- 识别 --

    def _recognize(self, title: str, isfile: bool = False) -> Optional[Any]:
        try:
            meta = self._make_meta(title, isfile=isfile)
            return self.chain.recognize_media(meta=meta, cache=True)
        except Exception:
            return None

    def _file_episodes(self, filename: str) -> Tuple[Optional[int], List[int]]:
        """从文件名解析（季号，集号列表）。"""
        try:
            meta = self._make_meta(filename, isfile=True)
            episodes = list(getattr(meta, "episode_list", None) or [])
            return getattr(meta, "begin_season", None), episodes
        except Exception:
            return None, []

    # -- 单目录扫描（可供单部剧刷新复用） --

    def scan_show_dir(
        self, show_item: Any, location: str, success_srcs: Optional[set] = None
    ) -> Tuple[Optional[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]]]:
        """
        扫一个剧集目录（或转存根目录）：按目录包识别一次，文件共享识别结果；
        目录识别失败的文件单独走每文件识别兜底。

        :return: (drama_dict | None, recognized_files, unrecognized_files)
            drama_dict 为 {tmdb_id, title, year, region, seasons: {季号: compute_season 结果}}
        """
        show_name = getattr(show_item, "name", "") or ""
        try:
            items = self.storage_chain.list_files(show_item, recursion=True) or []
        except Exception:
            items = []
        media_files = [
            it
            for it in items
            if getattr(it, "type", None) == "file"
            and _norm_ext(getattr(it, "extension", None)) in self.media_exts
        ]
        return self._scan_media_list(show_item, location, media_files, success_srcs)

    # -- 全量扫描 --

    def scan(self, scope: str = "all", roots: Optional[List[Tuple[str, str, str]]] = None) -> Dict[str, Any]:
        """
        全量扫描：先扫媒体库剧集目录，再扫待整理目录。

        :param scope: all / library / transfer
        :param roots: 直接指定扫描目录（单测用），否则按 scope 解析
        :return: {started_at, finished_at, scope, dirs_scanned, files_found,
            dramas: [...], duplicates: [...], unrecognized: [...]}
        """
        started = _now_iso()
        roots = list(roots) if roots is not None else self.resolve_roots(scope)
        show_dirs: List[Tuple[Any, str, bool]] = []
        dirs_scanned = 0
        for storage, path, location in roots:
            try:
                from pathlib import Path as _Path

                root_item = self.storage_chain.get_file_item(storage=storage, path=_Path(path))
            except Exception:
                root_item = None
            if root_item is None:
                continue
            dirs_scanned += 1
            try:
                children = self.storage_chain.list_files(root_item, recursion=False) or []
            except Exception:
                children = []
            subdirs = [c for c in children if getattr(c, "type", None) == "dir"]
            root_files = [
                c
                for c in children
                if getattr(c, "type", None) == "file"
                and _norm_ext(getattr(c, "extension", None)) in self.media_exts
            ]
            for sub in subdirs:
                show_dirs.append((sub, location, True))
            if root_files or not subdirs:
                # 根下直放的文件也要扫（转存根常见）；有子目录时根只列直属文件，避免重复计
                show_dirs.append((root_item, location, not subdirs))

        # 先把文件列出来，再批量查一次整理成功记录（只查转存路径）
        all_files: List[Tuple[Any, str]] = []
        per_show: List[Tuple[Any, str, List[Any]]] = []
        for show_item, location, recursive in show_dirs:
            try:
                items = self.storage_chain.list_files(show_item, recursion=recursive) or []
            except Exception:
                items = []
            media = [
                it
                for it in items
                if getattr(it, "type", None) == "file"
                and _norm_ext(getattr(it, "extension", None)) in self.media_exts
            ]
            per_show.append((show_item, location, media))
            all_files.extend(media)
            if self.progress_cb:
                try:
                    self.progress_cb(
                        str(getattr(show_item, "path", "") or ""),
                        len(all_files),
                        len(per_show),
                        len(show_dirs),
                    )
                except Exception:
                    pass

        success_srcs: set = set()
        transfer_paths = [str(getattr(it, "path", "") or "") for it in all_files]
        if self.history_lookup and transfer_paths:
            try:
                success_srcs = set(self.history_lookup(transfer_paths) or set())
            except Exception:
                success_srcs = set()

        dramas_by_id: Dict[int, Dict[str, Any]] = {}
        all_recognized: List[Dict[str, Any]] = []
        unrecognized: List[Dict[str, Any]] = []
        files_found = 0
        for show_item, location, media in per_show:
            files_found += len(media)
            # scan_show_dir 会自己再列一次文件；这里直接复用已列出的 media 做轻量分发
            drama, recognized, unrec = self._scan_media_list(show_item, location, media, success_srcs)
            unrecognized.extend(unrec)
            all_recognized.extend(recognized)
            if drama is None:
                continue
            tmdb_id = drama["tmdb_id"]
            if tmdb_id not in dramas_by_id:
                dramas_by_id[tmdb_id] = drama
            else:
                # 同一部剧分布在多个目录（媒体库 + 转存）：合并季
                existing = dramas_by_id[tmdb_id]
                for season_no, season in drama["seasons"].items():
                    if season_no not in existing["seasons"]:
                        existing["seasons"][season_no] = season
                    else:
                        merged_files = []
                        for ep in existing["seasons"][season_no]["episodes"]:
                            merged_files.extend(ep.get("files", []))
                        for ep in season["episodes"]:
                            merged_files.extend(ep.get("files", []))
                        tmdb_eps = self.tmdb_episodes(tmdb_id, season_no)
                        by_season_files: Dict[int, List[Dict[str, Any]]] = {}
                        for f in merged_files:
                            by_season_files.setdefault(int(f["episode_no"]), []).append(f)
                        flat = [f for fs in by_season_files.values() for f in fs]
                        existing["seasons"][season_no] = compute_season(season_no, tmdb_eps, flat)
                existing["status"] = drama_status(
                    {
                        s: self.tmdb_episodes(tmdb_id, s)
                        for s in existing["seasons"]
                    }
                )

        dramas = []
        for drama in sorted(dramas_by_id.values(), key=lambda d: d.get("title", "")):
            seasons = [drama["seasons"][s] for s in sorted(drama["seasons"])]
            missing_count = sum(len(s["missing"]) for s in seasons)
            dup_here = group_duplicates(
                [f for s in seasons for ep in s["episodes"] for f in ep.get("files", [])]
            )
            dramas.append(
                {
                    "tmdb_id": drama["tmdb_id"],
                    "title": drama.get("title", ""),
                    "year": drama.get("year", ""),
                    "region": drama.get("region", "其他"),
                    "status": drama.get("status", "未知"),
                    "missing_count": missing_count,
                    "duplicate_count": len(dup_here),
                    "seasons": seasons,
                }
            )
        duplicates = group_duplicates(all_recognized)

        return {
            "started_at": started,
            "finished_at": _now_iso(),
            "scope": scope,
            "dirs_scanned": dirs_scanned,
            "files_found": files_found,
            "dramas": dramas,
            "duplicates": duplicates,
            "unrecognized": unrecognized,
        }

    def _scan_media_list(
        self,
        show_item: Any,
        location: str,
        media: List[Any],
        success_srcs: Optional[set] = None,
    ) -> Tuple[Optional[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]]]:
        """
        对已列出的文件列表做识别与分季（scan 的内部步骤；scan_show_dir 的轻量版，
        避免重复列目录）。返回 (drama_dict | None, recognized_files, unrecognized_files)。
        """
        show_name = getattr(show_item, "name", "") or ""
        if not media:
            return None, [], []
        mediainfo = self._recognize(show_name) if show_name else None
        tmdb_id = getattr(mediainfo, "tmdb_id", None) if mediainfo else None
        media_type = getattr(mediainfo, "type", None) if mediainfo else None
        if mediainfo and (not tmdb_id or (media_type and media_type != "tv")):
            mediainfo = None
            tmdb_id = None

        recognized: List[Dict[str, Any]] = []
        unrecognized: List[Dict[str, Any]] = []
        per_season_files: Dict[int, List[Dict[str, Any]]] = {}
        for item in media:
            path = str(getattr(item, "path", "") or "")
            name = getattr(item, "name", "") or Path(path).name
            season, episodes = self._file_episodes(name)
            info = mediainfo
            item_tmdb = tmdb_id
            if info is None:
                info = self._recognize(name, isfile=True)
                item_tmdb = getattr(info, "tmdb_id", None) if info else None
                if info and getattr(info, "type", None) not in (None, "tv"):
                    info = None
                    item_tmdb = None
            if info is None or not item_tmdb:
                unrecognized.append(
                    {
                        "path": path,
                        "storage": getattr(item, "storage", "") or "",
                        "size": getattr(item, "size", None),
                        "location": location,
                        "reason": "识别失败",
                    }
                )
                continue
            if season is None:
                season = getattr(info, "season", None) or 1
            if not episodes:
                unrecognized.append(
                    {
                        "path": path,
                        "storage": getattr(item, "storage", "") or "",
                        "size": getattr(item, "size", None),
                        "location": location,
                        "reason": "无法解析集号",
                    }
                )
                continue
            base = {
                "tmdb_id": int(item_tmdb),
                "title": getattr(info, "title", "") or show_name,
                "season_no": int(season),
                "path": path,
                "storage": getattr(item, "storage", "") or "",
                "size": getattr(item, "size", None),
                "location": location,
                "resolution": parse_resolution(name),
                "has_success_record": bool(success_srcs and path in success_srcs),
            }
            for ep in episodes:
                one = dict(base)
                one["episode_no"] = int(ep)
                recognized.append(one)
                per_season_files.setdefault(int(season), []).append(one)

        if not recognized:
            return None, [], unrecognized
        first = recognized[0]
        tmdb_by_season: Dict[int, Optional[List[Dict[str, Any]]]] = {}
        seasons: Dict[int, Dict[str, Any]] = {}
        for season_no, files in sorted(per_season_files.items()):
            tmdb_eps = self.tmdb_episodes(int(first["tmdb_id"]), season_no)
            tmdb_by_season[season_no] = tmdb_eps
            seasons[season_no] = compute_season(season_no, tmdb_eps, files)
        drama = {
            "tmdb_id": int(first["tmdb_id"]),
            "title": first["title"],
            "year": str(getattr(mediainfo, "year", "") or "") if mediainfo else "",
            "region": classify_region(
                getattr(mediainfo, "origin_country", None) if mediainfo else None,
                getattr(mediainfo, "original_language", None) if mediainfo else None,
            ),
            "status": drama_status(tmdb_by_season),
            "seasons": seasons,
        }
        return drama, recognized, unrecognized
