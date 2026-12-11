"""Gopeed 任务管理服务（助手 X v2.2.5）。

只做：分享链接解析 → 用户勾选文件 → 建 Gopeed 任务 → 任务列表/进度/
暂停/继续/删除。不做订阅、拆包选集、改名整理、TMDB 联动。

v2.2.5：任务名以拆包层解析好的 ``season``/``episode`` 为准（调用方直接传
``build_task_name(..., season=..., episode=...)`` 生成 ``SxxExx``），不再依赖
从文件名二次解析——真机根因：纯数字 ``04.mp4`` 在拆包层(v2.2.4)能解析出 E04，
但 ``_episode_label`` 只认 SxxExx/第N集/E05，返回空串 → 6 集任务名全一样 →
Gopeed 自动加 (1)(2)(3) 区分。``_episode_label`` 也补齐纯数字兜底（1-999）。

v2.2.0：直链任务不再原样拷贝 resolve 返回的扩展 labels。真机实证——
夸克扩展 delete_file=1（解析完释放网盘空间）时，转存副本已被删除；扩展
``onStart`` 的 ``checkLinkExpire()`` 因直链 URL 无 ``Expires`` 参数永远误判
过期，只要任务 labels 带 ``fid`` 就会用已失效的 fid 调 ``apiGetDownloadLink``
刷新直链 → 任务卡住/失败。任务 labels 只保留本插件 ``assistx_*`` 媒体身份，
不带 ``fid`` / ``type=quark`` / ``share_fid_token`` / ``fid_token`` 后，扩展
不再接管刷新，直链直接下载成功（211MB→806MB→done）。headers 照常保留。

v2.1.6：任务名必须带 resolve 原始文件名的扩展名——Gopeed 直链下载
落盘名就是传给 create_task 的 name（不自动补扩展名），MP 靠扩展名
识别可整理媒体文件；无扩展名会在识别阶段报「没有找到可整理的媒体文件」。
"""

from __future__ import annotations

import logging
import re
import unicodedata
from pathlib import Path
from typing import Any, Dict, List, Optional

try:
    from app.sdk.logging import logger
except ImportError:
    try:
        from app.log import logger
    except ImportError:
        logger = logging.getLogger(__name__)

from .gopeed_client import GopeedClient, GopeedError
from .mp_organize import ASSISTX_SOURCE_NAME, build_media_labels

__all__ = [
    "GopeedTaskService",
    "normalize_filename",
    "clean_series_title",
    "format_progress",
    "resolve_download_dir",
    "build_task_name",
]

#: 兜底下载目录：Gopeed 服务端配置与插件配置都拿不到时使用。
FALLBACK_DOWNLOAD_DIR = "/app/Downloads"

# 文件名里的集号标记（S01E07 / 第7集 / 裸 E07），用于给任务名补集号。
_EPISODE_TAG_RE = re.compile(r"[Ss](\d{1,2})[\s._-]*[Ee](\d{1,4})")
_CN_EPISODE_RE = re.compile(r"第\s*(\d{1,4})\s*[集话話]")
_BARE_EPISODE_RE = re.compile(r"(?:^|[\s._-])[Ee](\d{1,3})(?=\D|$)")
# v2.2.5：与 share_unpack 纯数字规则对齐——主干整体纯数字且 1<=n<=999 视为
# 集号；``1080``/``2026`` 等 4 位不当集号，``1080p`` 带字母更不会匹配。
_PURE_NUMBER_RE = re.compile(r"^\s*(\d{1,3})\s*$")


def resolve_download_dir(client: Any, configured: Any = "") -> str:
    """解析 Gopeed 侧实际下载目录，以服务端白名单为准。

    规则：
    1. 优先用配置值，但要与 Gopeed 服务端 ``downloadDir`` 校验；
    2. 配置为空或与服务端不一致 → 采用服务端值（不一致时记 warning）；
    3. 服务端取不到（离线/超时/空值）→ 用配置值；
    4. 两者都空 → ``/app/Downloads`` 兜底；
    5. 记录一条 info 日志说明最终目录与来源，便于排障（不含令牌/配置）。
    """
    configured_value = str(configured or "").strip()
    detected = ""
    getter = getattr(client, "download_dir", None)
    if callable(getter):
        try:
            detected = str(getter() or "").strip()
        except Exception as error:  # noqa: BLE001 - 探测失败不阻断插件
            logger.warning(
                f"Gopeed 下载目录探测失败，改用配置值 "
                f"{configured_value or '<空>'}：{type(error).__name__}"
            )
            detected = ""

    if detected:
        if configured_value and configured_value != detected:
            logger.warning(
                f"配置的下载目录 {configured_value} 与 Gopeed 服务端 "
                f"{detected} 不一致，采用服务端值"
            )
            resolved, source = detected, "服务端"
        elif configured_value:
            resolved, source = configured_value, "配置"
        else:
            resolved, source = detected, "服务端"
    elif configured_value:
        resolved, source = configured_value, "配置"
    else:
        resolved, source = FALLBACK_DOWNLOAD_DIR, "兜底"

    logger.info(f"Gopeed 下载目录采用 {resolved}（来源：{source}）")
    return resolved


def _episode_label(filename: Any) -> str:
    """从文件名提取集号标签（S01E07 / E07 / 纯数字 04 → E04），无则空串。

    优先级：SxxExx → 第N集 → 裸 Exx → 纯数字主干（v2.2.5 兜底）。纯数字限制
    1-999，避免 1080/2026 这类分辨率/年份被误判为集号。
    """
    text = unicodedata.normalize("NFKC", str(filename or ""))
    match = _EPISODE_TAG_RE.search(text)
    if match:
        return f"S{int(match.group(1)):02d}E{int(match.group(2)):02d}"
    match = _CN_EPISODE_RE.search(text)
    if match:
        return f"E{int(match.group(1)):02d}"
    match = _BARE_EPISODE_RE.search(text)
    if match:
        return f"E{int(match.group(1)):02d}"
    # v2.2.5：纯数字文件名主干兜底（与 share_unpack._PURE_NUMBER_PATTERN 对齐）。
    match = _PURE_NUMBER_RE.match(_strip_extension(text))
    if match:
        value = int(match.group(1))
        if 1 <= value <= 999:
            return f"E{value:02d}"
    return ""


def _strip_extension(filename: Any) -> str:
    text = str(filename or "").strip()
    return re.sub(r"\.[A-Za-z0-9]{1,6}$", "", text)


def _has_extension(name: str) -> bool:
    """任务名末尾是否已是文件扩展名（大小写不敏感）；用 Path.suffix 判定。"""
    return bool(Path(str(name or "")).suffix)


def _format_tmdb_tag(tmdb_id: Any) -> str:
    """生成 ``{tmdb-<id>}`` 标签；无效/非正数返回空串。"""
    if tmdb_id in (None, "", 0, "0"):
        return ""
    try:
        value = int(str(tmdb_id).strip())
    except (TypeError, ValueError):
        return ""
    if value <= 0:
        return ""
    return "{tmdb-%d}" % value


def _positive_int(value: Any) -> int:
    """把 season/episode 参数安全转成正整数；非法/<=0 返回 0。"""
    try:
        number = int(str(value).strip())
    except (TypeError, ValueError):
        return 0
    return number if number > 0 else 0


def _explicit_episode_label(episode: Any, season: Any = None) -> str:
    """v2.2.5：用调用方传入的拆包集号直接构造 ``SxxExx`` 标签。

    有 ``episode``（>0）即构造 ``S{season:02d}E{episode:02d}``，season 缺省/非法
    时按 1 处理；episode 无效（None/0/非数字）时返回空串，调用方回退文件名解析。
    """
    value = _positive_int(episode)
    if not value:
        return ""
    return f"S{_positive_int(season) or 1:02d}E{value:02d}"


def build_task_name(
    title: Any, filename: Any = "", fallback: str = "assistx", tmdb_id: Any = None,
    episode: Any = None, season: Any = None,
) -> str:
    """用资源标题（剧名）生成 Gopeed 任务名，必要时补上集号与扩展名。

    - 有标题：``标题``；能从文件名解析出集号且标题尚未包含时追加 ``S01E07``；
    - 无标题：退回文件名（去扩展名），再退回 ``fallback``；
    - v2.1.5：标题先经 :func:`clean_series_title` 清洗（emoji/集号/画质/
      发布组），确保落盘名以剧名开头而不是噪声或 tmdb_id；
    - v2.1.6：结果无扩展名时，把 resolve 原始 ``filename`` 的扩展名
      （``Path(filename).suffix``）追加到末尾。Gopeed 直链落盘名就是任务名，
      不带扩展名会让 MP 在媒体识别阶段报「没有找到可整理的媒体文件」。
      结果已带扩展名（大小写不敏感）时不动，避免双扩展名；
    - v2.2.1：给了 ``tmdb_id`` 时在剧名后附加 ``{tmdb-<id>}``（标题已含则不
      重复；纯 tmdb_id 兜底名不再重复附加），如
      ``云初令 (2026) {tmdb-310818} S01E03.mkv``，让 MP 识别/判重/分类更稳。
    - v2.2.5：调用方可直接传拆包解析好的 ``season``/``episode``（优先），
      直接构造 ``S{season:02d}E{episode:02d}``（episode>0，season 缺省 1），
      不再依赖 :func:`_episode_label` 对文件名二次解析（两处解析规则不一致
      是真机「纯数字 04.mp4 落盘名无集号」的根源）。未传 episode 时才用
      ``_episode_label(filename)`` 兜底。
    """
    raw_title = str(title or "")
    tag = _format_tmdb_tag(tmdb_id)
    if tag:
        # 标题里已带 {tmdb-...} 时先剥掉，避免清洗把连字符压成空格后再重复附加。
        raw_title = re.sub(r"\{\s*tmdb[-\s]*\d+\s*\}", " ", raw_title, flags=re.I)
    base = clean_series_title(raw_title) or normalize_filename(raw_title)
    if not base:
        name = normalize_filename(_strip_extension(filename)) or str(fallback or "assistx")
    else:
        # 标题里已有 {tmdb-<id>} 则不重复；纯 tmdb_id 兜底名（无其它字符）不附加。
        if tag and tag.lower() not in base.lower() and re.search(r"\D", base):
            base = f"{base} {tag}"
        # v2.2.5：优先用调用方传入的已解析集号；无有效集号才退回文件名解析。
        label = _explicit_episode_label(episode, season) if episode is not None else ""
        label = label or _episode_label(filename)
        if label and label.lower() not in base.lower():
            name = normalize_filename(f"{base} {label}")
        else:
            name = base
    # v2.1.6：扩展名从 resolve 原始文件名取（先标准化去掉 emoji 等噪声），
    # 结果无扩展名时才追加；已带扩展名（大小写不敏感）则不动，避免双扩展名。
    suffix = Path(normalize_filename(filename)).suffix
    if suffix and not _has_extension(name):
        name = f"{name}{suffix}"
    return name


# 广告词与常见前缀，按整段/边界删除
_AD_PATTERNS = (
    r"[【\[]?(?:最新|高清|完整版|独家|精选|资源|分享|自摄|福利)[】\]]?",
    r"(?:公众号|微信|QQ群| TG群|电报群)[:：]?\S*",
    r"(?:www|https?)\s*[:：]?\s*//?\S+",
    r"[【\[][^】\]]{0,12}(?:字幕组|压制组|出品|制作组)[^】\]]*[】\]]",
)
_AD_RE = re.compile("|".join(_AD_PATTERNS), flags=re.I)
# emoji / 杂符号（CJK、字母、数字、常见文件名标点保留）
_NOISE_RE = re.compile(
    "["
    "\U0001F000-\U0001FAFF"  # emoji 扩展
    "\U00002600-\U000027BF"  # 杂符号
    "\U0001F1E6-\U0001F1FF"  # 区域指示
    "\u200d\ufe0f"
    "]"
)
_SPACE_RE = re.compile(r"\s+")


def normalize_filename(name: str) -> str:
    """简单文件名标准化：去广告词/emoji，压缩空白与重复标点。"""
    text = unicodedata.normalize("NFKC", str(name or ""))
    text = _NOISE_RE.sub("", text)
    text = _AD_RE.sub("", text)
    text = re.sub(r"([._-])\1{2,}", r"\1", text)
    text = re.sub(r"\s*-\s*", "-", text)
    text = _SPACE_RE.sub(" ", text).strip(" .-_")
    # 路径分隔符一律替换，避免脱离下载目录
    text = text.replace("/", "_").replace("\\", "_")
    return text[:200]


#: 剧名清洗：集号（S01E07 / E07 / 第7集）、画质/编解码标签、发布组、
#: 年份以外的括号注释（含剧集标题里常见的 (2026) 应保留）——参考
#: mp_organize 的同类清洗，目标是让「MP 搜索结果标题」退化成纯剧名。
_TITLE_EPISODE_RE = re.compile(
    r"[Ss]\d{1,2}\s*[Ee]\d{1,4}|(?:^|[\s._-])[Ee]\d{1,4}(?=\D|$)|第\s*\d{1,4}\s*[集话話]"
)
_TITLE_TAG_RE = re.compile(
    r"(?:2160p|1080p|720p|4K|8K|WEB-?DL|BluRay|HDR10?|Dolby\s*Vision|"
    r"DDP(?:\s*\d(?:\.\d)?)*|AAC|HEVC|x26[45]|H\s*\.?\s*26[45]|REMUX|"
    r"10bit|8bit|国配|中字|双语|国语)",
    re.I,
)
_TITLE_GROUP_RE = re.compile(r"@\s*[A-Za-z0-9_.-]+|[\[【][^\]】]{0,20}[\]】]")
# 剧名里残留的文件扩展名（如「剧名.mkv」）单独去尾，避免清洗时误伤名字中的点号。
_TITLE_SUFFIX_RE = re.compile(r"\.[A-Za-z0-9]{1,6}$")


def clean_series_title(name: Any) -> str:
    """把搜索结果标题清洗成剧名（去 emoji、集号、画质标签、发布组）。

    真机问题：MP 搜索链路的 ``snapshot.title`` 带噪声（emoji、S01Exx、
    4K/WEB-DL、发布组），甚至退化成 tmdb_id（``310818``）。本函数尽量剥掉
    噪声，只留剧名本身（含 ``(2026)`` 年份保留）；清洗后仍为空时返回空串，
    调用方按既有回退顺序使用 plan.tmdb_id。
    """
    text = normalize_filename(str(name or ""))
    if not text:
        return ""
    # v2.1.6：标题本身若带扩展名（如「剧名.mkv」），先把尾缀取掉再清洗，
    # 否则点号被压成空格后无法识别，最终会拼出「剧名 mkv S01E01.mkv」。
    text = _TITLE_SUFFIX_RE.sub("", text)
    text = _TITLE_EPISODE_RE.sub(" ", text)
    text = _TITLE_TAG_RE.sub(" ", text)
    text = _TITLE_GROUP_RE.sub(" ", text)
    text = re.sub(r"\.{2,}", ".", text)
    # 点分隔的名字（云初令.S01E07.2026...）清洗后点号两侧留空格，统一压回空格。
    text = re.sub(r"\s*\.\s*", " ", text)
    text = re.sub(r"[\s-]+", " ", text).strip(" .-_[]【】")
    return text


def format_progress(task: Dict[str, Any]) -> Dict[str, Any]:
    """从 Gopeed 任务快照提取前端友好的进度信息。"""
    progress = task.get("progress") if isinstance(task.get("progress"), dict) else {}
    try:
        downloaded = max(0, int(progress.get("downloaded") or 0))
    except (TypeError, ValueError):
        downloaded = 0
    meta = task.get("meta") if isinstance(task.get("meta"), dict) else {}
    resource = meta.get("res") if isinstance(meta.get("res"), dict) else {}
    try:
        total = max(0, int(resource.get("size") or 0))
    except (TypeError, ValueError):
        total = 0
    percent = round(downloaded * 100 / total, 1) if total > 0 else 0.0
    return {
        "id": str(task.get("id") or ""),
        "status": str(task.get("status") or ""),
        "name": str(task.get("name") or ""),
        "downloaded": downloaded,
        "size": total,
        "percent": min(100.0, percent),
    }


class GopeedTaskService:
    """Gopeed 任务的极简编排层。"""

    def __init__(
        self,
        client: GopeedClient,
        download_dir: str = "",
        max_concurrent: int = 2,
        connections: int = 0,
    ):
        self.client = client
        # 配置值（可能为空 = 自动跟随 Gopeed）；实际建任务时经
        # :func:`resolve_download_dir` 与服务端校验后取值。
        self.download_dir = str(download_dir or "").strip()
        self.max_concurrent = max(1, int(max_concurrent or 2))
        self.connections = max(0, int(connections or 0))

    def effective_download_dir(self) -> str:
        """按配置 + Gopeed 服务端解析出真正可落盘的下载目录。"""
        return resolve_download_dir(self.client, self.download_dir)

    def resolve_share(self, share_url: str) -> Dict[str, Any]:
        """解析分享链接，返回文件名、大小与文件清单（供 UI 勾选）。"""
        if not str(share_url or "").strip():
            raise GopeedError("分享链接不能为空")
        result = self.client.resolve(str(share_url).strip())
        files = []
        for index, item in enumerate(result.get("files") or []):
            files.append({
                "index": index,
                "file_id": str(item.get("file_id") or ""),
                "name": normalize_filename(item.get("name") or ""),
                "original_name": str(item.get("name") or ""),
                "size": int(item.get("size") or 0),
                "path": str(item.get("path") or ""),
                "url": str((item.get("req") or {}).get("url") or ""),
            })
        return {
            "name": normalize_filename(result.get("name") or ""),
            "size": int(result.get("size") or 0),
            "files": files,
        }

    def download(
        self,
        share_url: str,
        file_ids: Optional[List[Any]] = None,
        name: str = "",
        media: Optional[Dict[str, Any]] = None,
        files: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        """下载分享链接中勾选的文件。

        优先用 resolve 出的直链逐个建任务（Gopeed 2.0 推荐路径）；
        解析不出直链时回退到 create_task_by_share，把选中的序号交给扩展。

        ``media`` 为可选媒体身份（tmdb_id/season/media_type/title），会被写入
        每个 Gopeed 任务的 ``req.labels``，供下载完成后自动触发 MP 整理时读回。

        v2.2.0：直链任务的 labels **只保留** ``assistx_*`` 媒体身份键，绝不
        拷贝 resolve 文件项里的 ``req.labels``（``fid`` / ``type=quark`` /
        ``share_fid_token`` / ``fid_token`` 等）。delete_file=1 时转存副本已删，
        带 fid 会让扩展 ``onStart`` 误判过期并用已失效 fid 刷新直链导致失败；
        剥掉扩展 labels 后扩展不接管刷新，直链直接下载成功。headers 照常保留。

        v2.1.4：``files`` 可传入 **已 resolve 的完整文件清单**（含
        ``req``/``file_id``）。传入后 **不再调用 client.resolve**——夸克
        扩展每次 resolve 都会转存一次，同一分享连续两次 resolve 会被限流
        报「1000 提取失败」。不传时才 resolve（兼容单分享 /download 端点）。
        复用清单时直链仍按 ``file_id`` 选取，顺序无关。

        v2.1.3：``file_ids`` 先按 file_id / id 匹配本次 resolve 清单，匹配不到
        才按 0 基索引回退，避免两次 resolve 顺序变化选错文件。全部匹配不上
        抛 ``GopeedError``；部分匹配不上记 warning 并跳过；无直链回退分享
        模式必须记 warning（调用方视分享模式为失败）。
        """
        share_url = str(share_url or "").strip()
        if not share_url:
            raise GopeedError("分享链接不能为空")
        if files is not None:
            resolved = {"name": name or "", "files": files}
        else:
            # 只在调用方没有提供已解析清单时 resolve（同一流程禁止二次 resolve）。
            resolved = self.client.resolve(share_url)
        file_list = resolved.get("files") or []
        if not file_list:
            raise GopeedError("分享链接解析失败或无可用文件")

        selected_indexes = self._selected_indexes(file_ids, file_list)
        if not selected_indexes:
            raise GopeedError("请至少选择一个文件")

        # 资源标题作为任务名基础；无标题时才退回分享名/文件名。
        raw_title = str(name or resolved.get("name") or "").strip()
        # v2.2.1：任务名带 {tmdb-<id>} 标签，让 MP 识别/判重/分类更稳。
        name_tmdb_id = media.get("tmdb_id") if isinstance(media, dict) else None
        download_dir = self.effective_download_dir()
        identity = build_media_labels(media)
        headers, labels = {}, {}
        direct_tasks: List[str] = []
        for index in selected_indexes:
            item = file_list[index]
            req = item.get("req") if isinstance(item.get("req"), dict) else {}
            direct_url = str(req.get("url") or "")
            if not direct_url.startswith(("http://", "https://", "magnet:", "ed2k://")):
                continue
            extra = req.get("extra") if isinstance(req.get("extra"), dict) else {}
            raw_headers = extra.get("header") if isinstance(extra.get("header"), dict) else {}
            headers = {str(k): str(v) for k, v in raw_headers.items()}
            # v2.2.0：直链任务只写本插件媒体身份 labels（assistx_*）。
            # 绝不拷贝 resolve 返回的扩展 labels（fid/type=quark/
            # share_fid_token/fid_token）——delete_file=1 时转存副本已删，
            # 带 fid 会让扩展 onStart 误判过期并用已失效 fid 刷新直链导致失败。
            labels = dict(identity)
            file_name = str(item.get("name") or "")
            # v2.3.0：记录原始资源提示（resolve 的 path/name），供下载后从
            # 文件名/目录名提取平台/发布组/分辨率兜底生成标准点分名。
            source_hint = str(item.get("path") or item.get("name") or "").strip()
            if source_hint:
                labels[ASSISTX_SOURCE_NAME] = source_hint
            task_name = build_task_name(
                raw_title, file_name, fallback=f"assistx_{index + 1}",
                tmdb_id=name_tmdb_id,
            )
            task_id = self.client.create_task(
                url=direct_url,
                headers=headers,
                path=download_dir,
                name=task_name,
                connections=self.connections,
                labels=labels,
            )
            direct_tasks.append(task_id)

        if direct_tasks:
            return {
                "task_ids": direct_tasks,
                "count": len(direct_tasks),
                "mode": "direct",
            }

        # 兼容回退：把选中的文件序号交给 Gopeed 扩展。夸克分享模式只会产出
        # .ehtml 错误页，回退必须显式告警，不能静默吞掉。
        missing_direct = [
            file_list[index].get("name") or f"#{index}"
            for index in selected_indexes
        ]
        logger.warning(
            f"分享链接无可用直链，回退分享模式（可能只产出 .ehtml 错误页）："
            f"{share_url}；选中文件 {len(missing_direct)} 个：{missing_direct}"
        )
        task_id = self.client.create_task_by_share(
            share_url=share_url,
            path=download_dir,
            name=normalize_filename(raw_title) or "assistx",
            select_files=selected_indexes,
            connections=self.connections,
            labels=identity,
        )
        return {"task_ids": [task_id], "count": 1, "mode": "share"}

    @staticmethod
    def _selected_indexes(
        file_ids: Any, files: List[Dict[str, Any]]
    ) -> List[int]:
        """把 UI / 拆包计划传来的 file_ids 映射为本次 resolve 清单的文件序号。

        v2.1.3：优先按 ``file_id``/``id`` 字符串匹配（与两次 resolve 的
        顺序无关）；匹配不到才按 0 基数字索引解析（兼容 UI 老调用）。
        - 给定值一个都没匹配上 → 抛 ``GopeedError("文件索引/ID 均无法匹配")``；
        - 部分匹配不上 → 记 warning 并跳过，不让错误 ID 选中错文件（令牌不进日志）。
        """
        total = len(files)
        if file_ids is None:
            return list(range(total))
        if not isinstance(file_ids, (list, tuple, set)):
            file_ids = [file_ids]
        indexes: List[int] = []
        unmatched: List[Any] = []
        for value in file_ids:
            # 先按 file_id / id 匹配（字符串键，含纯数字 fid 也优先按 ID 语义）。
            key = str(value).strip() if value is not None else ""
            matched = -1
            if key:
                for pos, item in enumerate(files):
                    candidates = (
                        item.get("file_id"), item.get("id"),
                    ) if isinstance(item, dict) else (
                        getattr(item, "file_id", None), getattr(item, "id", None),
                    )
                    if any(str(candidate or "").strip() == key for candidate in candidates):
                        matched = pos
                        break
            if matched < 0:
                # 再按数字索引解析：仅当不是任何文件的 ID 时才走数字回退。
                try:
                    index = int(value)
                except (TypeError, ValueError):
                    index = -1
                if 0 <= index < total:
                    matched = index
            if matched < 0:
                unmatched.append(value)
                continue
            if matched not in indexes:
                indexes.append(matched)
        if not indexes and file_ids:
            # 全不匹配：记 warning 后抛错，绝不静默返回空。
            logger.warning("文件索引/ID 均无法匹配当前 resolve 清单")
            raise GopeedError("文件索引/ID 均无法匹配")
        if unmatched:
            logger.warning(
                f"有 {len(unmatched)} 个文件索引/ID 无法匹配当前 resolve 清单，"
                f"已跳过：{[str(item) for item in unmatched]}"
            )
        return indexes

    def list_tasks(self) -> List[Dict[str, Any]]:
        """任务列表（含进度，按 Gopeed 原始顺序）。"""
        return [format_progress(task) for task in self.client.list_tasks()]

    def list_raw_tasks(self) -> List[Dict[str, Any]]:
        """Gopeed 原始任务列表（保留 meta，供下载后整理轮询读取落盘路径/labels）。"""
        return [task for task in self.client.list_tasks() if isinstance(task, dict)]

    def get_task(self, task_id: str) -> Dict[str, Any]:
        return format_progress(self.client.get_task(task_id))

    def pause_task(self, task_id: str) -> None:
        self.client.pause_task(task_id)

    def resume_task(self, task_id: str) -> None:
        self.client.continue_task(task_id)

    def delete_task(self, task_id: str) -> None:
        self.client.delete_task(task_id)
