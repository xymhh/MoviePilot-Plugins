"""媒体文件命名、目标分类路径计算与资源扫描服务。"""

import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from app.core.context import MediaInfo
from app.core.metainfo import MetaInfo
from app.log import logger
from app.modules.filemanager import FileManagerModule
from app.modules.filemanager.transhandler import TransHandler
from app.schemas.types import MediaType

#: MP 文件名识别能解析的 TMDB 标记（app/domain/metainfo.py 的
#: _EMBY_TMDB_RE_LIST）：{tmdb-123}、[tmdb-123]、{tmdbid-123} 等。
#: 仅供解析/去标签用（strm_duplicates 去重时剥存量文件名上的标记）；
#: 不再用于给新文件名加标记（Howard 决定：文件名用 MP 模板，不带标签）。
_TMDB_TAG_RE = re.compile(r"[\[{]tmdb(?:id)?-\d+[\]}]", re.IGNORECASE)

#: 已知的电视一级目录名：MP 核心 ``MediaType.TV`` 的值（“电视剧”）与插件
#: 配置的电视目录名（默认“剧集”）。上游（TransHandler / 兜底分支）可能
#: 已经在首段放了其中一个，插入配置名之前必须先剥掉，否则叠成
#: “剧集/电视剧”两层，媒体库多出一个电视剧目录。
_KNOWN_TV_TYPE_FOLDERS = frozenset({"电视剧", "剧集"})


try:
    from app.helper.directory import DirectoryHelper
except Exception:
    try:
        from app.application.directory import DirectoryHelper
    except Exception:
        DirectoryHelper = None

try:
    from app.sdk.classification import classify_media
except Exception:
    classify_media = None

try:
    from app.modules.themoviedb.category import CategoryHelper
except Exception:
    CategoryHelper = None

from ..domain.cloud import CloudFile
from ..domain.size_upgrade import exact_bytes
from ..domain.delegation import OwnerDelegator
from ..domain.episode_parse import parse_episodes_from_names, parse_season_episode
from ..domain.media import media_identity
from ..utils import FileMatcher, MediaFileParser
from ..utils.share_recognize import episode_from_name, rescue_tail_episodes_from_names
from ..utils.cache import normalize_platform_cache_key


class SyncNamingService(OwnerDelegator):
    """负责媒体分类根目录、重命名路径生成以及本地和网盘资源目录扫描。"""

    def _platform_classified_root(
            self,
            root_path: str,
            subscribe,
            mediainfo: MediaInfo,
    ) -> Optional[Path]:
        """缓存分类根目录，避免逐集重复执行相同目录规则。"""
        media_source, media_id = media_identity(mediainfo)
        type_folder = self._type_folder_name(mediainfo)
        key = (
            str(root_path),
            type_folder,
            media_source,
            media_id,
            getattr(mediainfo, "tmdb_id", None),
            getattr(mediainfo, "title", None),
            getattr(mediainfo, "year", None),
            getattr(mediainfo, "type", None),
            getattr(mediainfo, "category", None),
            getattr(subscribe, "id", None),
            getattr(subscribe, "media_category", None),
        )
        cache_key = normalize_platform_cache_key(key)
        platform_root_lock = getattr(self, "_platform_root_lock", None)
        platform_root_cache = getattr(self, "_platform_root_cache", None)

        if platform_root_lock and platform_root_cache and cache_key in platform_root_cache:
            return platform_root_cache.get(cache_key)

        category_name = self._resolve_classification_category(subscribe, mediainfo)
        if category_name:
            if not getattr(mediainfo, "category", None):
                mediainfo.category = category_name
            if not getattr(mediainfo, "library_category", None):
                mediainfo.library_category = category_name

        directory = DirectoryHelper().get_dir(media=mediainfo, include_unsorted=False) if DirectoryHelper else None
        resolved = None
        if directory:
            updates = {"library_path": root_path}
            if hasattr(directory, "model_copy"):
                target_directory = directory.model_copy(deep=True, update=updates)
            else:
                target_directory = directory.copy(deep=True, update=updates)
            classified_root = TransHandler().get_dest_dir(
                mediainfo=mediainfo,
                target_dir=target_directory,
            )
            if classified_root:
                resolved = Path(classified_root)
                # 关键守护：当目录启用了按类别建目录（library_category_folder），且媒体识别出二级分类时，
                # 若 TransHandler 返回的路径末级未包含该二级分类，自动追加该分类，防止直接堆积在一级目录
                if getattr(target_directory, "library_category_folder", True) and category_name:
                    resolved_posix = resolved.as_posix().rstrip("/")
                    cat_posix = category_name.strip("/")
                    if not resolved_posix.endswith(cat_posix):
                        resolved = resolved / cat_posix
        if resolved is None:
            media_type_value = getattr(
                getattr(mediainfo, "type", None), "value", None
            )
            if media_type_value in {
                MediaType.MOVIE.value,
                MediaType.TV.value,
            }:
                resolved = Path(str(root_path or "/"))
                # 启用媒体类型一级目录时，一级目录名以插件配置为准（以免出现 剧集/电视剧 叠层）
                if not type_folder:
                    if media_type_value == MediaType.TV.value:
                        logger.warning(
                            "类型目录未启用，电视剧分类根目录回退为 MP 核心类型名"
                            "“电视剧”（%s），与配置的电视目录名不一致时会多出"
                            "电视剧目录，建议开启类型目录并将电视目录名设为“剧集”",
                            root_path,
                        )
                    resolved = resolved / media_type_value
                if category_name:
                    resolved = resolved / category_name.strip("/")

        if resolved is not None:
            resolved = self._with_type_folder(resolved, root_path, type_folder)

        if platform_root_lock and platform_root_cache:
            with platform_root_lock:
                platform_root_cache.set(cache_key, resolved)
        return resolved

    def _type_folder_name(self, mediainfo: MediaInfo) -> str:
        """按媒体类型返回媒体库一级目录名；未启用该功能或类型未知时返回空串。

        目录名由插件配置提供（默认 电影 / 剧集），与宿主「设定 → 目录」配置无关，
        因此打开本开关只影响网盘媒体库与本地 STRM 的目录层级，不改变平台整理行为。
        """
        if not getattr(self, "_type_folder_enabled", False):
            return ""
        media_type = getattr(mediainfo, "type", None)
        if media_type == MediaType.MOVIE:
            name = getattr(self, "_type_folder_movie", "")
        elif media_type == MediaType.TV:
            name = getattr(self, "_type_folder_tv", "")
        else:
            return ""
        return str(name or "").strip().strip("/")

    @staticmethod
    def _with_type_folder(resolved: Path, root_path: str, type_folder: str) -> Path:
        """在媒体库根目录下插入媒体类型一级目录，重复调用保持幂等。

        首段已是已知电视目录名（“电视剧”/“剧集”）时先剥掉再插入配置名，
        避免叠出“剧集/电视剧”两层；首段已是配置名本身时保持不变。
        """
        if not type_folder:
            return resolved
        base = Path(str(root_path or "/"))
        try:
            relative = resolved.relative_to(base)
        except ValueError:
            return resolved
        parts = list(relative.parts)
        if parts and parts[0] in _KNOWN_TV_TYPE_FOLDERS:
            parts = parts[1:]
        if parts and parts[0] == type_folder:
            return resolved
        if not parts:
            return base / type_folder
        return base / type_folder / Path(*parts)

    def _platform_rename_path(
            self,
            root_path: str,
            subscribe,
            mediainfo: MediaInfo,
            source_name: str,
            season: int = None,
            episode: int = None,
    ) -> Optional[Path]:
        """下载时重命名：用 MP 核心的重命名模板生成完整目标路径。

        CSX 唯一的重命名点（3.2.0 Q6，Howard 2026-12-02 定）：
        名字只由 MP 核心的 ``FileManagerModule.recommend_name``（即
        MP 的 ``RENAME_FORMAT`` 模板）算，CSX 自己不发明名字——
        MP 模板算不出时返回 None（调用方回落：下载不改名，后续走
        MP 整理链由 MP 改名），不再像以前那样用内置模板手拼一个。
        文件名也不再由 CSX 加 ``{tmdb-<id>}`` 标记（文件名按 MP
        模板出标准名，如“宝珠 - S01E22.mkv”；标记只在 MP 模板算出
        的目录名里，如“宝珠 (2026) {tmdb-318349}”，目录命名不动）。
        """
        effective_media = self._effective_mediainfo(subscribe, mediainfo)
        classified_root = self._platform_classified_root(
            root_path, subscribe, effective_media
        )
        if not classified_root:
            return None
        custom_words_list = None
        if subscribe and getattr(subscribe, "custom_words", None):
            cw = subscribe.custom_words
            custom_words_list = [w for w in (cw.split("\n") if isinstance(cw, str) else list(cw)) if w.strip()]
        meta = MetaInfo(source_name, custom_words=custom_words_list)
        meta.type = effective_media.type
        meta.year = getattr(subscribe, "year", None) or effective_media.year
        if season is not None:
            meta.begin_season = season
        if episode is not None:
            if hasattr(meta, "set_episode"):
                meta.set_episode(episode)
            else:
                meta.begin_episode = episode
        relative_name = FileManagerModule.recommend_name(meta, effective_media)
        if not relative_name:
            # MP 模板算不出名字：CSX 不自己拼一个，返回 None 让调用方
            # 回落（下载不改名 / 走 MP 整理）。
            return None
        return classified_root / Path(relative_name)

    def _platform_target_file(
            self,
            root_path: str,
            subscribe,
            mediainfo: MediaInfo,
            source_name: str,
            season: int = None,
            episode: int = None,
    ) -> Optional[Path]:
        """生成平台目标文件路径。"""
        return self._platform_rename_path(
            root_path, subscribe, mediainfo, source_name, season, episode
        )

    def _platform_target(
            self,
            root_path: str,
            subscribe,
            mediainfo: MediaInfo,
            source_name: str,
            season: int = None,
            episode: int = None,
    ) -> Tuple[str, str]:
        """生成平台分类后的目标目录和规范文件名。"""
        full_path = self._platform_target_file(
            root_path, subscribe, mediainfo, source_name, season, episode
        )
        if not full_path:
            return "", ""
        parent_posix = full_path.parent.as_posix()
        if not parent_posix.startswith("/"):
            parent_posix = "/" + parent_posix.lstrip("/")
        return parent_posix, full_path.name

    @classmethod
    def _match_category_from_yaml(cls, mediainfo: MediaInfo) -> str:
        """从 /config/category.yaml 读取并匹配分类规则兜底。"""
        yaml_path = Path("/config/category.yaml")
        if not yaml_path.exists():
            return ""
        try:
            import yaml
            with open(yaml_path, "r", encoding="utf-8") as f:
                data = yaml.safe_load(f)
        except Exception:
            return ""
        if not isinstance(data, dict):
            return ""

        media_type = getattr(mediainfo, "type", None)
        type_key = "tv" if media_type == MediaType.TV else ("movie" if media_type == MediaType.MOVIE else None)
        if not type_key or type_key not in data:
            return ""

        type_rules = data.get(type_key) or {}
        if not isinstance(type_rules, dict):
            return ""

        origin_countries = [str(c).strip().upper() for c in (getattr(mediainfo, "origin_country", None) or [])]
        prod_countries = [str(c).strip().upper() for c in (getattr(mediainfo, "production_countries", None) or [])]
        all_countries = set(origin_countries + prod_countries)

        original_language = str(getattr(mediainfo, "original_language", "") or "").strip().lower()

        genre_ids = {str(gid) for gid in (getattr(mediainfo, "genre_ids", None) or [])}
        for g in getattr(mediainfo, "genres", None) or []:
            if isinstance(g, dict) and g.get("id"):
                genre_ids.add(str(g["id"]))

        for cat_name, conditions in type_rules.items():
            if not conditions:
                return str(cat_name).strip()
            if not isinstance(conditions, dict):
                continue
            matched = True
            if "genre_ids" in conditions:
                expected_genres = {str(item).strip() for item in str(conditions["genre_ids"]).split(",") if
                                   item.strip()}
                if not (genre_ids & expected_genres):
                    matched = False
            country_cond = conditions.get("origin_country") or conditions.get("production_countries")
            if country_cond and matched:
                expected_countries = {str(item).strip().upper() for item in str(country_cond).split(",") if
                                      item.strip()}
                if not (all_countries & expected_countries):
                    matched = False
            if "original_language" in conditions and matched:
                expected_langs = {str(item).strip().lower() for item in str(conditions["original_language"]).split(",")
                                  if item.strip()}
                if original_language not in expected_langs:
                    matched = False
            if matched:
                return str(cat_name).strip()
        return ""

    @classmethod
    def _resolve_classification_category(
            cls,
            subscribe,
            mediainfo: MediaInfo,
    ) -> str:
        """多级解析当前媒体的二级分类：
        1. 订阅显式指定的分类；
        2. 媒体已有有效分类；
        3. 宿主 v3 统一分类服务 (classify_media)；
        4. 宿主门面 (CategoryHelper)；
        5. 本地 /config/category.yaml 规则兜底。
        """
        sub_cat = getattr(subscribe, "media_category", None) or getattr(subscribe, "media_category_id", None)
        if sub_cat and str(sub_cat).strip():
            return str(sub_cat).strip()

        invalid_categories = {"电影", "电视剧", "tv", "movie", "未知", "default", "none"}
        for attr in ("library_category", "category"):
            val = getattr(mediainfo, attr, None)
            if val and str(val).strip() and str(val).strip().lower() not in invalid_categories:
                return str(val).strip()

        if classify_media:
            try:
                classified = classify_media(mediainfo)
                for attr in ("library_category", "category"):
                    val = getattr(classified, attr, None)
                    if val and str(val).strip() and str(val).strip().lower() not in invalid_categories:
                        return str(val).strip()
            except Exception:
                logger.debug("_resolve_classification_category 分支忽略异常", exc_info=True)

        if CategoryHelper:
            try:
                cat_helper = CategoryHelper()
                tmdb_info = getattr(mediainfo, "tmdb_info", None)
                if not tmdb_info and hasattr(mediainfo, "to_dict"):
                    try:
                        tmdb_info = mediainfo.to_dict()
                    except Exception:
                        tmdb_info = None
                if tmdb_info and isinstance(tmdb_info, dict):
                    media_type = getattr(mediainfo, "type", None)
                    cat = ""
                    if media_type == MediaType.TV:
                        cat = cat_helper.get_tv_category(tmdb_info)
                    elif media_type == MediaType.MOVIE:
                        cat = cat_helper.get_movie_category(tmdb_info)
                    if cat and str(cat).strip() and str(cat).strip().lower() not in invalid_categories:
                        return str(cat).strip()
            except Exception:
                logger.debug("_resolve_classification_category 分支忽略异常", exc_info=True)

        cat_from_yaml = cls._match_category_from_yaml(mediainfo)
        if cat_from_yaml and cat_from_yaml.lower() not in invalid_categories:
            return cat_from_yaml

        return ""

    @classmethod
    def _enrich_mediainfo_with_subscribe(
            cls, subscribe, mediainfo: MediaInfo
    ) -> MediaInfo:
        """用订阅卡片的展示信息覆盖媒体副本（标题/年份/分类）。

        由唯一实现 ``resolve_effective_mediainfo`` 在深拷贝后调用；
        不直接改调用方传入的 mediainfo。
        """
        subscribe_title = str(getattr(subscribe, "name", "") or "").strip()
        if subscribe_title:
            mediainfo.title = subscribe_title
        subscribe_year = getattr(subscribe, "year", None)
        if subscribe_year:
            mediainfo.year = subscribe_year

        cat = cls._resolve_classification_category(subscribe, mediainfo)
        if cat:
            mediainfo.category = cat
            mediainfo.library_category = cat
            if classify_media and getattr(mediainfo, "classification", None) is None:
                try:
                    c = classify_media(mediainfo)
                    if getattr(c, "classification", None) is not None:
                        mediainfo.classification = c.classification
                except Exception:
                    logger.debug("_effective_mediainfo 分支忽略异常", exc_info=True)
        return mediainfo

    @classmethod
    def _effective_mediainfo(cls, subscribe, mediainfo: MediaInfo) -> MediaInfo:
        """使用订阅卡片的展示信息与平台分类生成整理专用媒体副本。

        薄适配：唯一实现见 ``library/media_resolve.py`` 的
        ``resolve_effective_mediainfo``（Phase 3a 第 6 项）。
        """
        from .media_resolve import resolve_effective_mediainfo

        return resolve_effective_mediainfo(
            mediainfo=mediainfo,
            subscribe=subscribe,
            enrich=cls._enrich_mediainfo_with_subscribe,
        )

    def _resolve_resource_season_dir(
            self,
            resource_root: str,
            subscribe,
            mediainfo: MediaInfo,
            season: int
    ) -> Optional[Path]:
        """使用平台的目录分类和命名规则生成媒体季目录。"""
        if not resource_root or not mediainfo:
            return None

        media_type = getattr(getattr(mediainfo, "type", None), "value", None)
        media_source, media_id = media_identity(mediainfo)
        cache_key = (
            str(resource_root),
            media_type or str(getattr(mediainfo, "type", "") or ""),
            media_source,
            media_id,
            getattr(mediainfo, "tmdb_id", None),
            getattr(mediainfo, "title", None),
            getattr(mediainfo, "year", None),
            getattr(mediainfo, "category", None),
            getattr(subscribe, "id", None),
            getattr(subscribe, "name", None),
            getattr(subscribe, "year", None),
            getattr(subscribe, "media_category", None),
            int(season or 0),
        )
        platform_cache_key = normalize_platform_cache_key(cache_key)
        season_lock = getattr(self, "_resource_season_dir_lock", None)
        season_cache = getattr(self, "_resource_season_dir_cache", None)

        if season_lock and season_cache:
            with season_lock:
                if platform_cache_key in season_cache:
                    return season_cache.get(platform_cache_key)

        resolved = None
        try:
            rename_path = self._platform_rename_path(
                root_path=resource_root,
                subscribe=subscribe,
                mediainfo=mediainfo,
                source_name=getattr(subscribe, "name", None) or mediainfo.title,
                season=season,
                episode=1,
            )
            if rename_path:
                resolved = rename_path.parent
        except Exception as error:
            logger.debug(f"资源路径解析失败：{mediainfo.title_year}，{error}", exc_info=True)

        if season_lock and season_cache:
            with season_lock:
                season_cache.set(platform_cache_key, resolved)
        return resolved

    def _get_local_resource_files(
            self,
            subscribe,
            mediainfo: MediaInfo,
            season: int
    ) -> List[Path]:
        """获取平台规则生成的季目录中的本地或挂载媒体文件。"""
        season_dir = self._resolve_resource_season_dir(
            getattr(self, "_local_resource_path", ""), subscribe, mediainfo, season
        )
        if not season_dir or not season_dir.is_dir():
            return []
        try:
            allowed_extensions = set(MediaFileParser.VIDEO_EXTENSIONS) | {".strm"}
            return [
                item for item in season_dir.iterdir()
                if item.is_file() and item.suffix.lower() in allowed_extensions
            ]
        except OSError as error:
            logger.debug(f"资源季目录读取失败 {season_dir}: {error}")
            return []

    def _scan_local_resource_episodes(
            self,
            subscribe,
            mediainfo: MediaInfo,
            season: int,
            start_episode: Optional[int] = None,
            total_episode: Optional[int] = None
    ) -> Set[int]:
        """按元数据解析器识别已落盘或已挂载的剧集。"""
        resource_files = self._get_local_resource_files(subscribe, mediainfo, season)
        found_episodes = self._parse_resource_episode_names(
            (resource_file.name for resource_file in resource_files),
            season=season,
            start_episode=start_episode,
            total_episode=total_episode,
            subscribe=subscribe,
        )
        if found_episodes:
            logger.info(
                f"媒体路径检查：{getattr(subscribe, 'name', '?')} S{season:02d} "
                f"识别到 {len(found_episodes)} 集"
            )
        return found_episodes

    @staticmethod
    def _parse_resource_episode_names(
            file_names,
            season: int,
            start_episode: Optional[int] = None,
            total_episode: Optional[int] = None,
            subscribe: Any = None,
    ) -> Set[int]:
        """使用元数据解析器从文件名提取目标季集数，支持订阅卡片的自定义词与偏移规则。"""
        found_episodes = set()
        custom_words_list = None
        if subscribe and getattr(subscribe, "custom_words", None):
            cw = subscribe.custom_words
            custom_words_list = [w for w in (cw.split("\n") if isinstance(cw, str) else list(cw)) if w.strip()]

        for file_name in file_names:
            # 季集解析唯一入口：MetaInfo 口径 + 单文件兜底（见
            # domain/episode_parse.parse_season_episode；P5-2 起 MetaInfo
            # 与单文件兜底改为调用方显式注入，不再由解析函数默认拉取）。
            file_season, episodes = parse_season_episode(
                Path(str(file_name)).stem,
                custom_words_list,
                season=season,
                meta_factory=lambda stem, words: MetaInfo(
                    stem, custom_words=words
                ),
                episode_fallback=episode_from_name,
            )
            if file_season != season:
                continue
            for episode in episodes:
                if start_episode is not None and episode < start_episode:
                    continue
                if total_episode and episode > total_episode:
                    continue
                found_episodes.add(int(episode))
        return found_episodes

    def _size_upgrade_target(self, mediainfo, directory, name, size, fileid, *, season=None, episode=None):
        """只交接可定位到 MP 媒体目录的实体文件，不凭 STRM 大小推断。"""
        resolve = getattr(getattr(self._owner, "mp_organize", None), "_resolve_mp_target_directory", None)
        conf = resolve(mediainfo=mediainfo) if callable(resolve) else None
        storage = str(getattr(conf, "library_storage", "") or "").strip()
        root = Path(str(getattr(conf, "library_path", "") or ""))
        path = Path(directory) / name
        if (not storage or not root.is_absolute() or root not in path.parents
                or ".." in path.parts or not name or Path(name).name != name or "\\" in name
                or not str(fileid or "").strip() or size <= 0):
            return None
        return dict(path=path.as_posix(), size=size, storage=storage, fileid=str(fileid),
                    season=season, episode=episode)

    def _alias_inventory(self, directory, season):
        """Read sibling show folders with the same explicit TV identity."""
        current = Path(directory)
        show = current.parent
        ids = re.findall(r'(?i)[{]tmdb(?:-|id=)([0-9]+)[}]', show.name)
        if (len(ids) != 1 or not int(ids[0]) or not current.is_absolute()
                or show.parent == Path('/') or '..' in current.parts
                or not re.fullmatch(rf'(?i)Season[ ._-]*0*{int(season)}', current.name)):
            return
        dedup = self._owner.episode_dedup
        reader = dedup._cloud_directories
        category = reader.resolve_directory(str(show.parent))
        if not category.checked:
            raise ValueError('分类目录读取失败')
        if category.directory_id is None:
            return

        def children(key):
            listing = reader.list_directory(key)
            if not listing.checked:
                raise ValueError('别名目录读取失败')
            return listing.files

        for folder in children(category.directory_id):
            if not folder.is_directory or folder.name == show.name:
                continue
            if re.findall(r'(?i)[{]tmdb(?:-|id=)([0-9]+)[}]', folder.name) != ids:
                continue
            if Path(folder.name).name != folder.name or not folder.id:
                raise ValueError('别名目录身份异常')
            for sub in children(folder.id):
                if not sub.is_directory or not re.fullmatch(rf'(?i)Season[ ._-]*0*{int(season)}', sub.name):
                    continue
                if not sub.id:
                    raise ValueError('季目录身份异常')
                for row in children(sub.id):
                    if not row.is_directory and MediaFileParser.is_video(row.name) and not dedup._is_extra_clip(row.name):
                        yield dict(file_name=row.name, file_size=int(row.size or 0), file_id=row.id,
                                   alias_dir=str(show.parent / folder.name / sub.name))

    def _mp_episode_sizes(self, mediainfo, directory, season):
        """用 MP 的实际季目录独立拦截同集更大版本，不授予删除权限。"""
        try:
            from app.chain.storage import StorageChain
            from app.schemas.file import FileItem

            conf = self._owner.mp_organize._resolve_mp_target_directory(mediainfo=mediainfo)
            folder = Path(directory)
            root = Path(conf.library_path)
            if (not root.is_absolute() or root not in folder.parents or '..' in folder.parts
                    or not conf.library_storage):
                return None
            parent = FileItem(storage=conf.library_storage, type='dir', path=str(folder) + '/', name=folder.name)
            rows = StorageChain().list_files(fileitem=parent, recursion=False)
            sizes = {}
            for row in rows:
                name = Path(row.path).name
                if not MediaFileParser.is_video(name) or self._owner.episode_dedup._is_extra_clip(name):
                    continue
                episodes = parse_episodes_from_names([name], season)
                for ep in episodes:
                    size = exact_bytes(row.size)
                    if len(episodes) != 1 or size <= 0:
                        sizes[ep] = None
                    elif sizes.get(ep, 0) is not None:
                        sizes[ep] = max(sizes.get(ep, 0), size)
            return sizes
        except Exception as error:
            logger.warning(f'MP 季目录大小复核失败：{type(error).__name__}')
            return None

    def _mp_episode_size_allows(self, mediainfo, directory, season, episode, candidate_size):
        sizes = self._mp_episode_sizes(mediainfo, directory, season)
        return sizes is not None and (episode not in sizes or (
            sizes[episode] is not None and sizes[episode] < candidate_size))

    def _scan_size_inventory(self, subscribe, mediainfo, season, start_episode, total_episode):
        """普通按大小补集使用实时清单。多集文件和大小未知的任一版本均不可覆盖。"""
        valid, directory, files = self._owner.episode_dedup._season_dir_files(
            subscribe, mediainfo, season, force_refresh=True
        )
        if not valid:
            return False, {}, directory
        try:
            files = [*files, *self._alias_inventory(directory, season)]
        except Exception as error:
            logger.warning(f'跨目录库存核验失败：{type(error).__name__}')
            return False, {}, directory
        inventory = {}
        versions = {}
        for item in files:
            name = str(item.get("file_name") or "")
            episodes = self._parse_resource_episode_names(
                [name], season, start_episode, total_episode, subscribe=subscribe
            )
            # 双后缀或多段编码标签可能干扰 MetaInfo，明确的季集号也要参与盘点。
            explicit = parse_episodes_from_names([name], season)
            explicit = {ep for ep in explicit if (not start_episode or ep >= start_episode)
                        and (not total_episode or ep <= total_episode)}
            episodes = episodes | explicit
            for episode in episodes:
                if episode in inventory and inventory[episode] is None:
                    continue
                size = exact_bytes(item.get("file_size"))
                target = self._size_upgrade_target(
                    mediainfo, item.get("alias_dir", directory), name, size, item.get("file_id"), season=season, episode=episode
                ) if len(episodes) == 1 else None
                if target and item.get('alias_dir'):
                    target['comparison_only'] = True
                elif target and episode in explicit:
                    versions.setdefault(episode, []).append(target)
                if not target or episode not in inventory or size > inventory[episode]["size"]:
                    inventory[episode] = target
        for episode, candidates in versions.items():
            largest = inventory[episode]
            if not largest or largest.get("comparison_only"):
                continue
            smaller = [v for v in candidates if v["size"] < largest["size"]
                       and v["fileid"] != largest["fileid"] and v["path"] != largest["path"]]
            if smaller:
                largest["smaller_versions"] = smaller
            if len(candidates) > 1:
                logger.info(f"同集库存 S{season:02d}E{episode:02d}：{len(candidates)} 个版本，最大 {largest['size']} 字节")
        return valid, inventory, directory

    def _scan_cloud_resource_episode_files(
            self,
            subscribe,
            mediainfo: MediaInfo,
            season: int,
            start_episode: int,
            total_episode: int,
    ) -> Tuple[bool, Dict[int, CloudFile], str]:
        """一次读取目标季目录，返回真实存在的逐集网盘文件。

        Phase 3a 第 4 项：列目录走 ``_season_dir_files``（与
        ``_collect_episode_versions`` / ``_build_episode_baseline`` 共用
        ``_season_listing_cache``，同一季只列一次目录）。返回的仍是
        ``CloudFile``（按 ``file_id``/``file_name``/``file_size`` 重建），
        调用方（upgrade / pt_upgrade / ``_scan_cloud_resource_episodes``）
        只读 ``.name``/``.size``/``.id``，行为不变。
        """
        verified, cloud_path, files = self._owner.episode_dedup._season_dir_files(
            subscribe, mediainfo, season
        )
        if not verified:
            return False, {}, cloud_path
        episode_files: Dict[int, CloudFile] = {}
        upgrade_mode = getattr(self, "_upgrade_mode", "largest")
        for item in files:
            name = str(item.get("file_name") or "")
            if not MediaFileParser.is_video(name):
                continue
            episodes = self._parse_resource_episode_names(
                [name], season, start_episode, total_episode, subscribe=subscribe
            )
            candidate = CloudFile(
                id=str(item.get("file_id") or ""),
                name=name,
                is_directory=False,
                size=int(item.get("file_size") or 0),
            )
            for episode in episodes:
                current = episode_files.get(episode)
                if not current:
                    episode_files[episode] = candidate
                    continue
                current_size = int(getattr(current, "size", 0) or 0)
                candidate_size = int(getattr(candidate, "size", 0) or 0)
                prefer_candidate = (
                    candidate_size < current_size
                    if upgrade_mode == "smallest"
                    else candidate_size > current_size
                )
                if prefer_candidate:
                    episode_files[episode] = candidate
        return True, episode_files, cloud_path

    def _cloud_drive_name(self) -> str:
        """当前目标网盘名称，未获取到时回退为通用称呼。"""
        return str(getattr(getattr(self, "_cloud_drive", None), "name", "") or "网盘")

    def _scan_cloud_resource_episodes(
            self,
            subscribe,
            mediainfo: MediaInfo,
            season: int,
            start_episode: int,
            total_episode: int,
    ) -> Tuple[bool, Set[int], str]:
        """扫描平台规则生成的网盘季目录；目录不存在时不创建。"""
        valid, episode_files, cloud_path = self._scan_cloud_resource_episode_files(
            subscribe=subscribe,
            mediainfo=mediainfo,
            season=season,
            start_episode=start_episode,
            total_episode=total_episode,
        )
        drive_name = self._cloud_drive_name()
        label = f"{drive_name}媒体路径 {cloud_path}" if cloud_path else f"{drive_name}媒体路径"
        return valid, set(episode_files), label

    def _find_cloud_movie_file(
            self,
            subscribe,
            mediainfo: MediaInfo,
    ) -> Optional[Tuple[str, str, CloudFile]]:
        """检查平台规则生成的网盘电影目录，不递归扫描其他路径。

        1.6.48：目录内任一视频文件即视为已有版本（不再要求文件名与模板一致），
        避免命名模板变更后同一电影被重复转存。
        """
        verified, result = self._scan_movie_inventory(subscribe, mediainfo)
        return result if verified else None

    def _scan_movie_inventory(self, subscribe, mediainfo, *, largest=False):
        """区分目标目录确实为空和无法验证库存。"""
        cloud_media_root = getattr(self, "_CLOUD_MEDIA_ROOT", "/")
        try:
            cloud_dir, expected_name = self._platform_target(
                cloud_media_root,
                subscribe,
                mediainfo,
                f"{getattr(subscribe, 'name', None) or mediainfo.title}.mkv",
            )
        except Exception as error:
            logger.debug(
                f"{self._cloud_drive_name()}电影目标路径计算失败：{mediainfo.title_year}，{error}"
            )
            return False, None
        cloud_directories = getattr(self, "_cloud_directories", None)
        if not cloud_directories:
            return False, None
        # 季快照与驱动的目录、路径缓存彼此独立，解析目录前先刷新底层。
        refresh = getattr(cloud_directories, "refresh_directories", None)
        if largest and callable(refresh):
            try:
                refresh()
            except Exception as error:
                logger.warning(f"刷新网盘库存失败：{error}")
                return False, None
        lookup = cloud_directories.resolve_directory(cloud_dir)
        if not lookup.checked:
            return False, None
        if lookup.directory_id is None:
            return True, None
        expected_stem = Path(expected_name).stem
        listing = cloud_directories.list_directory(lookup.directory_id)
        if not listing.checked:
            return False, None
        fallback: Optional[Tuple[str, str, CloudFile]] = None
        for item in listing.files:
            if item.is_directory:
                continue
            name = item.name
            path = Path(name)
            if not MediaFileParser.is_video(name):
                continue
            if largest:
                size = exact_bytes(getattr(item, "size", 0))
                if size <= 0:
                    return True, (cloud_dir, name, item)
                if fallback is None or size > int(fallback[2].size):
                    fallback = (cloud_dir, name, item)
                continue
            if path.stem == expected_stem:
                return True, (cloud_dir, name, item)
            if fallback is None:
                fallback = (cloud_dir, name, item)
        return True, fallback

    @staticmethod
    def _summarize_share_episodes(
            files: List[dict], season: int, mediainfo: Optional[MediaInfo] = None
    ) -> Tuple[int, Set[int]]:
        """递归统计分享中的实际视频数量和目标季集数。"""
        video_count = 0
        episodes = set()
        unresolved: List[str] = []

        def walk(items: List[dict]):
            nonlocal video_count
            for item in items or []:
                if item.get("is_dir"):
                    walk(item.get("children") or [])
                    continue
                name = str(item.get("name") or "")
                if not MediaFileParser.is_video(name):
                    continue
                video_count += 1
                episode = FileMatcher.episode_from_file(item, season, mediainfo)
                if episode is not None:
                    episodes.add(episode)
                else:
                    unresolved.append(name)

        walk(files)
        if not episodes:
            # 识别阶段已有兜底，转存阶段也必须走同一套，否则计划 ready 仍会在此处判无集号。
            episodes = rescue_tail_episodes_from_names(unresolved)
        elif unresolved:
            # 2026-11-13：识别计划（classify_path）用「开头数字 + 空格 + 画质词」口径，
            # 例如 `14 DV.mkv → E14`；FileMatcher 认不出时不能只在「整批都无集号」时才兜底，
            # 否则计划 ready 选中的 E14 会在此处凭空消失（share_episodes 只到 E13）。
            # 单文件补判复用同源解析，仍排除年份/分辨率；rescue 的 3 集门槛保持不动。
            for name in unresolved:
                episode = episode_from_name(name, season)
                if episode is not None:
                    episodes.add(episode)
        return video_count, episodes
