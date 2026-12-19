"""dev.32 STRM 生成器：URL 模板渲染 + PSH 语义的文件名换算。

照搬 p115strmhelper ``utils/strm.py::StrmGenerater`` 语义（只读参考，
不 import）：视频文件换扩展名为 ``.strm``，主干原样保留；非视频返回空串。
URL 仍走 CSX 现有 ``/redirect`` 端点（``emby/redirect.py`` 不动）。

本模块只依赖标准库（判重 / 全量 / 增量测试可不加载宿主环境）。
"""

from __future__ import annotations

from pathlib import Path, PurePosixPath
from string import Formatter
from typing import Any, Callable, Dict, Mapping, Optional
from urllib.parse import quote

from .scope import excluded_directory

__all__ = [
    "StrmTemplateError",
    "StrmGenerater",
    "StrmUrlGetter",
    "VIDEO_EXTENSIONS",
    "get_strm_filename",
    "mirror_path",
]


class StrmTemplateError(ValueError):
    """STRM URL 模板配置错误（与 utils.strm 的同名异常语义一致）。"""


#: 视频后缀表（与 CSX 默认一致，覆盖 PSH 常见 ts/m2ts/webm）。
VIDEO_EXTENSIONS = frozenset({
    ".mkv", ".mp4", ".avi", ".iso", ".ts", ".m2ts", ".wmv", ".mov",
    ".flv", ".rmvb", ".rm", ".webm", ".mpg", ".mpeg",
})

REDIRECT_PATH = "/api/v1/plugin/CloudSubscribeX/redirect"
REDIRECT_TEMPLATE = (
    "{base_url}" + REDIRECT_PATH + "?pickcode={pickcode}&file_name={file_name}"
)
DEFAULT_BASE_URL = "http://moviepilot-v3:3000"


def get_strm_filename(file_name: str, *, video_extensions: Any = None) -> str:
    """115 文件名 → STRM 文件名（PSH ``get_strm_filename`` 语义）。

    PSH 默认规则（``utils/strm.py:678-683``）：去掉视频扩展名；``.iso``
    保留成 ``.iso.strm``（Emby 对 ISO 的识别需要双后缀）。已是 ``.strm``
    原样返回；非视频文件返回空串。
    """
    name = str(file_name or "").strip()
    if not name:
        return ""
    allowed = {
        str(ext).lower() for ext in (
            video_extensions if video_extensions is not None else VIDEO_EXTENSIONS
        )
    }
    suffix = PurePosixPath(name).suffix.lower()
    if suffix == ".strm":
        return name
    if suffix not in allowed:
        return ""
    stem = PurePosixPath(name).stem
    return f"{stem}.iso.strm" if suffix == ".iso" else f"{stem}.strm"


def mirror_path(mirror_root: Any, relative_path: Any) -> Path:
    """镜像根 + 相对路径 → 本地路径（拒绝对路径/越界）。"""
    root = Path(str(mirror_root or "")).expanduser()
    if not str(root) or str(root) == ".":
        raise StrmTemplateError("镜像根不能为空")
    text = str(relative_path or "").replace("\\", "/").strip("/")
    rel = PurePosixPath(text)
    if rel.is_absolute() or ".." in rel.parts:
        raise StrmTemplateError(f"非法镜像相对路径：{relative_path}")
    target = root.joinpath(*rel.parts)
    root_resolved = root.resolve(strict=False)
    target_resolved = target.resolve(strict=False)
    if target_resolved != root_resolved and root_resolved not in target_resolved.parents:
        raise StrmTemplateError(f"镜像路径越出镜像根：{target_resolved}")
    if target_resolved != root_resolved.joinpath(*rel.parts):
        raise StrmTemplateError("镜像路径不可穿过符号链接")
    return target


def _normalize_base(base_url: Any) -> str:
    """老配置把完整端点写进 base_url 时截回纯主机地址。"""
    value = str(base_url if base_url is not None else DEFAULT_BASE_URL).strip().rstrip("/")
    if value.endswith(REDIRECT_PATH):
        value = value[: -len(REDIRECT_PATH)].rstrip("/")
    return value


class StrmUrlGetter:
    """pickcode/file_name → 插件 ``/redirect`` URL。"""

    def __init__(
            self,
            base_url: str = "",
            template: Optional[str] = None,
            provider_variables: Any = ("pickcode",),
    ) -> None:
        self.base_url = _normalize_base(base_url or DEFAULT_BASE_URL)
        raw = str(template or "").strip()
        if raw in ("{base_url}?pickcode={pickcode}&file_name={file_name}",):
            raw = REDIRECT_TEMPLATE
        self.template = raw or REDIRECT_TEMPLATE
        self.allowed = {"base_url", "file_name", "file_path", "pickcode"} | {
            str(name).strip() for name in (provider_variables or ()) if str(name).strip()
        }
        variables = set()
        try:
            for _, field, spec, conv in Formatter().parse(self.template):
                if field is None:
                    continue
                if field not in self.allowed or spec or conv:
                    raise StrmTemplateError(f"不支持的 STRM 模板变量：{field}")
                variables.add(field)
        except ValueError as error:
            raise StrmTemplateError(f"STRM URL 模板格式错误：{error}") from error
        if not variables:
            raise StrmTemplateError("STRM URL 模板至少需要一个变量")
        self.variables = variables

    @staticmethod
    def template_values(item: Any) -> Dict[str, str]:
        """从驱动 dict / FileEntry 提取 pickcode（不静默写缺变量链接）。"""
        raw = dict(item) if isinstance(item, Mapping) else {}
        # CloudFile 是 Mapping，但 playback_values 不在其枚举字段里；
        # move/find_file 返回该模型，不能只读 dict(item) 丢掉播放引用。
        for key in ("pickcode", "pc"):
            value = getattr(item, key, None)
            if value:
                raw.setdefault(key, value)
        playback = raw.get("playback_values")
        if not isinstance(playback, Mapping):
            playback = getattr(item, "playback_values", None)
        pickcode = raw.get("pickcode") or raw.get("pc") or ""
        if not pickcode and isinstance(playback, Mapping):
            pickcode = playback.get("pickcode") or playback.get("pc") or ""
        return {"pickcode": str(pickcode).strip()} if pickcode else {}

    def get_url(self, pickcode: str, file_name: str, file_path: str = "") -> str:
        """渲染一条 STRM URL；pickcode 为空时报错，绝不写坏链接。"""
        path = file_path or "/" + str(file_name or "").strip().lstrip("/")
        values: Dict[str, str] = {
            "base_url": self.base_url,
            "file_name": quote(str(file_name or "").strip(), safe=""),
            "file_path": quote(str(path).strip(), safe="/"),
            "pickcode": str(pickcode or "").strip(),
        }
        missing = sorted(name for name in self.variables if not values.get(name))
        if not values["file_name"]:
            raise StrmTemplateError("生成 STRM 时缺少 file_name")
        if missing:
            raise StrmTemplateError(
                f"生成 STRM 时缺少模板变量：{', '.join(missing)}"
            )
        return self.template.format_map(values)

    def render(self, entry: Any) -> str:
        """从 FileEntry/dict 直接渲染。"""
        values = self.template_values(entry)
        name = str(getattr(entry, "name", "") or (
            entry.get("name") if isinstance(entry, Mapping) else ""
        ) or "")
        path = str(getattr(entry, "path", "") or (
            entry.get("path") if isinstance(entry, Mapping) else ""
        ) or "")
        return self.get_url(values.get("pickcode", ""), name, path)


class StrmGenerater:
    """PSH 风格生成器门面：文件名换算 + URL 渲染 + 镜像路径规划。

    ``plan()`` 只返回写盘计划（路径 + 内容），落盘由 ``full.WriteQueue``
    批量执行（64 缓冲）。
    """

    def __init__(
            self,
            base_url: str = "",
            template: Optional[str] = None,
            *,
            mirror_root: str = "",
            pan_media_root: str = "/",
            video_extensions: Any = None,
            provider_variables: Any = ("pickcode",),
            overwrite_mode: str = "smart",
            writer_buffer: int = 64,
            generate_blacklist: Any = None,
            on_strm_deleted: Optional[Callable[[Any], None]] = None,
    ) -> None:
        self.url_getter = StrmUrlGetter(base_url, template, provider_variables)
        self.mirror_root = str(mirror_root or "")
        self.pan_media_root = str(pan_media_root or "/") or "/"
        self.video_extensions = frozenset(
            str(ext).lower() for ext in (
                video_extensions if video_extensions is not None else VIDEO_EXTENSIONS
            )
        )
        self.overwrite_mode = str(overwrite_mode or "smart")
        self.writer_buffer = max(1, int(writer_buffer or 64))
        self.on_strm_deleted = on_strm_deleted
        values = (generate_blacklist,) if isinstance(generate_blacklist, str) else (generate_blacklist or ())
        self.generate_blacklist = tuple(dict.fromkeys(
            keyword.strip()
            for value in values for keyword in str(value or "").splitlines()
            if keyword.strip()
        ))

    def blacklist_match(self, file_name: str) -> Optional[str]:
        """全局生成黑名单：只比文件名，不改变镜像期望集合。"""
        name = str(file_name or "").casefold()
        return next((word for word in self.generate_blacklist if word.casefold() in name), None)

    # 与 PSH ``StrmGenerater`` 同名（拼写照抄）
    get_strm_filename = staticmethod(get_strm_filename)

    def relative_path(self, entry: Any) -> str:
        """网盘条目 → 相对镜像根路径（含 Season N 子目录与 .strm 文件名）。"""
        name = str(getattr(entry, "name", "") or (
            entry.get("name") if isinstance(entry, Mapping) else ""
        ) or "")
        path = str(getattr(entry, "path", "") or (
            entry.get("path") if isinstance(entry, Mapping) else ""
        ) or "").replace("\\", "/").strip("/")
        if path.endswith(name) and name:
            parent = path[: -len(name)].strip("/")
        elif "/" in path:
            parent = path.rsplit("/", 1)[0].strip("/")
        else:
            parent = ""
        if excluded_directory(parent) or excluded_directory(self.pan_media_root):
            return ""
        strm_name = get_strm_filename(name, video_extensions=self.video_extensions)
        if not strm_name:
            return ""
        return f"{parent}/{strm_name}" if parent else strm_name

    def local_path(self, entry: Any) -> Path:
        relative = self.relative_path(entry)
        if not relative:
            raise StrmTemplateError(f"非视频文件不生成 STRM：{entry}")
        return mirror_path(self.mirror_root, relative)

    def render(self, entry: Any) -> str:
        return self.url_getter.render(entry)

    def plan(self, entry: Any) -> Optional[Dict[str, Any]]:
        """规划写盘；黑名单返回 ``skip=True`` 但保留路径供全量/增量登记期望。

        黑名单只拦生成，不把已有 STRM 变成孤儿；也无需为跳写条目读取
        pickcode。非视频返回 None。
        """
        relative = self.relative_path(entry)
        if not relative:
            return None
        path = mirror_path(self.mirror_root, relative)
        name = str(getattr(entry, "name", "") or (
            entry.get("name") if isinstance(entry, Mapping) else ""
        ) or "")
        if self.blacklist_match(name) is not None:
            return {"path": path, "content": "", "relative": relative, "skip": True}
        return {"path": path, "content": self.render(entry), "relative": relative}
