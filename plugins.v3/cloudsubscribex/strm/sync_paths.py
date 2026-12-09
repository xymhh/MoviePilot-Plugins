# sync_paths.py —— STRM 同步目录对（本地目录#网盘目录）与生成黑名单。
"""STRM 同步范围：目录对解析 + 归属判定 + 黑名单匹配（纯函数，无宿主依赖）。

照抄 115STRM（``~/workspace/ddsrem-plugins/plugins.v3/p115strmhelper``）：
- 目录对格式 ``本地目录#网盘目录``，每行一对（115STRM
  ``core/config.py:full_sync_strm_paths / increment_sync_strm_paths``，
  默认 None；解析见 ``helper/strm/full/__init__.py:generate_strm_files``
  与 ``generate_database``：按行切，``split("#", 2)``，行尾 ``#0`` 表示
  该对停用；增量另有“网盘/本地目录不能为根目录”的校验）。
- 黑名单（115STRM ``core/config.py:strm_generate_blacklist``，默认 None，
  即空）：按文件名做不区分大小写的子串匹配（115STRM
  ``utils/strm.py:StrmGenerater.not_blacklist_key`` / Aho-Corasick 版
  ``not_blacklist_key_automaton``，匹配对象都是文件名本身，不是全路径）。
  黑名单只拦新生成：115STRM 全量里期望集合登记（``path_entry``）在黑名
  单检查之前（``helper/strm/full/__init__.py:613-614`` 在
  ``should_generate_strm`` 调用之前），所以已有的 .strm 不会因此被清掉，
  这里照抄——黑名单命中的文件仍进期望集合。
"""

from __future__ import annotations

import logging
from typing import Iterable, List, Optional, Tuple

logger = logging.getLogger(__name__)

__all__ = [
    "SyncPair",
    "format_sync_pair",
    "is_blacklisted_filename",
    "match_sync_pair",
    "normalize_cloud_path",
    "normalize_local_path",
    "parse_blacklist",
    "parse_sync_paths",
]

#: 目录对：(本地根，网盘根)，两边都已归一化。
SyncPair = Tuple[str, str]


def normalize_cloud_path(value: object) -> str:
    """网盘路径归一化为 ``/a/b`` 形式（根目录为 ``/``）。"""
    text = "/" + str(value or "").replace("\\", "/").strip().strip("/")
    return text if text != "/" else "/"


def normalize_local_path(value: object) -> str:
    """本地路径归一化：去空白、去尾部 ``/``（根 ``/`` 本身保留）。"""
    text = str(value or "").strip().rstrip("/")
    return text or "/"


def parse_sync_paths(raw: object) -> List[SyncPair]:
    """解析目录对配置 → ``[(本地根, 网盘根), ...]``（保序、去重）。

    接受 ``List[str]`` 或换行分隔的字符串；空行、缺 ``#``、任一侧为空、
    行尾 ``#0``（停用）的行一律跳过并记一条 warning，不抛错。
    """
    if raw is None:
        return []
    if isinstance(raw, str):
        lines = raw.splitlines()
    elif isinstance(raw, (list, tuple, set)):
        lines: List[str] = []
        for item in raw:
            lines.extend(str(item or "").splitlines())
    else:
        return []
    pairs: List[SyncPair] = []
    seen = set()
    for line in lines:
        text = str(line or "").strip()
        if not text:
            continue
        parts = text.split("#", 2)
        if len(parts) < 2:
            logger.warning(f"STRM 同步目录对格式不对，已跳过：{text!r}（应为 本地目录#网盘目录）")
            continue
        if len(parts) >= 3 and str(parts[2]).strip() == "0":
            continue  # 115STRM 同款：行尾 #0 表示该对停用
        local = normalize_local_path(parts[0])
        cloud = normalize_cloud_path(parts[1])
        if not parts[0].strip() or not parts[1].strip():
            logger.warning(f"STRM 同步目录对有一侧为空，已跳过：{text!r}")
            continue
        pair = (local, cloud)
        if pair in seen:
            continue
        seen.add(pair)
        pairs.append(pair)
    return pairs


def format_sync_pair(local_root: str, cloud_root: str) -> str:
    """一对目录对格式化回配置行（``本地目录#网盘目录``）。"""
    return f"{normalize_local_path(local_root)}#{normalize_cloud_path(cloud_root)}"


def match_sync_pair(
        cloud_dir: str, pairs: Iterable[SyncPair],
) -> Optional[SyncPair]:
    """按网盘目录找归属的目录对（云根最长前缀优先）。

    ``cloud_dir`` 等于某对云根、或在其之下时命中；不在任何对里返回 None。
    云根为 ``/`` 的对会命中一切目录（115STRM 增量明确拒绝根目录对，
    这里不硬拦——配了根对就等于旧单根行为，由用户自担）。
    """
    target = normalize_cloud_path(cloud_dir)
    best: Optional[SyncPair] = None
    best_len = -1
    for local_root, cloud_root in pairs:
        if cloud_root == "/":
            matched = True
        elif target == cloud_root:
            matched = True
        elif target.startswith(cloud_root + "/"):
            matched = True
        else:
            matched = False
        if matched and len(cloud_root) > best_len:
            best = (local_root, cloud_root)
            best_len = len(cloud_root)
    return best


def parse_blacklist(raw: object) -> List[str]:
    """解析生成黑名单 → 去重后的关键词列表（保序）。

    接受 ``List[str]`` 或字符串（按行切，关键词本身可含空格/逗号，
    只按行切分，不按逗号/空白切）；空行丢弃。
    """
    if raw is None:
        return []
    if isinstance(raw, str):
        items = raw.splitlines()
    elif isinstance(raw, (list, tuple, set)):
        items = []
        for entry in raw:
            items.extend(str(entry or "").splitlines())
    else:
        return []
    result: List[str] = []
    seen = set()
    for item in items:
        keyword = str(item or "").strip()
        if not keyword or keyword in seen:
            continue
        seen.add(keyword)
        result.append(keyword)
    return result


def is_blacklisted_filename(
        file_name: str, blacklist: Iterable[str],
) -> Optional[str]:
    """文件名是否命中黑名单（115STRM ``not_blacklist_key`` 语义）。

    不区分大小写的子串匹配，匹配对象是文件名本身（不是全路径）；
    命中返回该关键词原文，否则返回 None。黑名单为空时永远不命中。
    """
    name = str(file_name or "").lower()
    if not name:
        return None
    for keyword in blacklist or ():
        word = str(keyword or "").strip()
        if not word:
            continue
        if word.lower() in name:
            return str(keyword)
    return None
