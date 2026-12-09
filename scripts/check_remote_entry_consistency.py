#!/usr/bin/env python3
"""校验 cloudsubscribex 联邦构建产物的一致性（dev.19 坏包的根因门禁）。

dev.19 的教训：vite.config.js 的 outDir 在 Vite root 之外，
emptyOutDir: true 不生效，旧哈希 chunk 永远不清；两次构建写进同一个
dist/，后一次把 remoteEntry.js 覆盖回旧版，dist 里新旧两代 chunk 混存，
真机装完后端是新的、前端还是旧的。

本脚本在打包前跑，任一失败即退出非 0，打包脚本不得继续：

1. 单代：dist/assets/ 里每个 chunk 家族（同 stem + 同扩展名）只能有一
   个哈希世代；上一代残留（无入口引用的孤儿产物）也直接失败。
   同名多哈希不一律放行：dev.19 的坏包里新 Config expose 虽被兄弟
   chunk 引用、却不在 remoteEntry 加载链上，可达性不能当放行理由；
   唯一例外是白名单里的同代重名（见 SAME_BUILD_COLLISIONS）。
2. remoteEntry 链：remoteEntry.js 必须引用且仅引用一个
   __federation_expose_Config-<hash>.js，且该文件存在；
   该 Config expose 必须引用且仅引用一个 tabFields-<hash>.js，且存在。
3. 新字段：链尾的 tabFields-<hash>.js 必须含“同步目录范围”
   （dev.19 新增的 STRM 目录对字段，旧世代没有）。
4. 存在性：remoteEntry.js 引用的全部带哈希产物文件必须存在于 dist/assets/。

用法：
    python3 scripts/check_remote_entry_consistency.py [--dist DIR]
    （默认 plugins.v3/cloudsubscribex/dist/assets）
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DIST = ROOT / "plugins.v3" / "cloudsubscribex" / "dist" / "assets"

# Vite 产物哈希：8 位 [A-Za-z0-9_-]，如 9CFXY5Bm、EzDO2G7-、BKdJdo-h。
HASHED_RE = re.compile(r"^(?P<stem>.+)-(?P<hash>[A-Za-z0-9_-]{8})\.(?P<ext>[A-Za-z0-9]+)$")
CONFIG_REF_RE = re.compile(r"__federation_expose_Config-[A-Za-z0-9_-]+\.js")
TABFIELDS_REF_RE = re.compile(r"tabFields-[A-Za-z0-9_-]+\.js")
ANY_HASHED_REF_RE = re.compile(r"[A-Za-z0-9_.\-]+-[A-Za-z0-9_-]{8}\.(?:js|css)")
HTML_REF_RE = re.compile(r'(?:src|href)="\./([^"]+)"')
NEW_FIELD_MARKER = "同步目录范围"
# Vite 产物的两个入口：联邦入口（MP 加载）与独立工作台入口。
ENTRY_FILES = ("remoteEntry.js", "index.html")
# 同代重名白名单：同一构建里两个不同模块恰好同名，家族必然多哈希。
# index：入口 chunk（main.js，约 500k）与共享工具 barrel（约 3k，
# cloudDrives/resourceTypes  helper），每次干净构建都同时出现；
# 新增白名单条目须先核实两文件内容确为不同模块，否则一律按混代失败。
SAME_BUILD_COLLISIONS = {"index"}


def reachable_files(dist: Path, files: set[str]) -> set[str]:
    """从两个入口出发，沿 JS/CSS 引用 BFS，返回可达文件集合。"""
    graph: dict[str, set[str]] = {}
    for name in files:
        if not name.endswith(".js"):
            continue
        text = (dist / name).read_text(encoding="utf-8", errors="ignore")
        graph[name] = {r for r in ANY_HASHED_REF_RE.findall(text) if r in files}
    if "index.html" in files:
        html = (dist / "index.html").read_text(encoding="utf-8", errors="ignore")
        graph["index.html"] = {r for r in HTML_REF_RE.findall(html) if r in files}
    seen: set[str] = set()
    stack = [e for e in ENTRY_FILES if e in files]
    while stack:
        cur = stack.pop()
        if cur in seen:
            continue
        seen.add(cur)
        stack.extend(graph.get(cur, ()))
    return seen


def main() -> int:
    parser = argparse.ArgumentParser(description="校验联邦构建产物 remoteEntry 一致性")
    parser.add_argument("--dist", type=Path, default=DEFAULT_DIST,
                        help="dist/assets 目录（默认 plugins.v3/cloudsubscribex/dist/assets）")
    args = parser.parse_args()
    dist = args.dist
    errors: list[str] = []

    if not dist.is_dir():
        print(f"  FAIL dist 目录不存在：{dist}")
        return 1
    files = {p.name for p in dist.iterdir() if p.is_file()}
    print(f"dist={dist} files={len(files)}")

    # 1. 单代：孤儿判定（可达性 BFS）
    reachable = reachable_files(dist, files)
    orphans = sorted(
        n for n in files - reachable if HASHED_RE.match(n))
    if orphans:
        for name in orphans:
            errors.append(f"孤儿产物（上一代残留，无入口引用）：{name}")
            print(f"  FAIL 孤儿产物（上一代残留，无入口引用）：{name}")
    families: dict[tuple[str, str], set[str]] = {}
    for name in files:
        m = HASHED_RE.match(name)
        if m:
            families.setdefault((m.group("stem"), m.group("ext")), set()).add(m.group("hash"))
    for (stem, ext), hashes in sorted(families.items()):
        if len(hashes) > 1:
            hashes_str = ", ".join(sorted(hashes))
            if stem in SAME_BUILD_COLLISIONS:
                print(f"  同名多哈希（白名单同代重名，放行）：{stem}(*.{ext}) {hashes_str}")
                continue
            errors.append(f"混代：{stem}(*.{ext}) 有 {len(hashes)} 个哈希世代：{hashes_str}")
            print(f"  FAIL {errors[-1]}")

    # 2. remoteEntry 链
    remote_entry = dist / "remoteEntry.js"
    if not remote_entry.is_file():
        print("  FAIL remoteEntry.js 缺失")
        return 1
    remote_text = remote_entry.read_text(encoding="utf-8")
    config_refs = sorted(set(CONFIG_REF_RE.findall(remote_text)))
    if len(config_refs) != 1:
        errors.append(f"remoteEntry.js 引用 Config expose 数量 != 1：{config_refs}")
        print(f"  FAIL {errors[-1]}")
        config_name = config_refs[0] if config_refs else ""
    else:
        config_name = config_refs[0]
    print(f"remoteEntry -> {config_name or '(无)'}")
    tabfields_name = ""
    if config_name:
        config_path = dist / config_name
        if not config_path.is_file():
            errors.append(f"remoteEntry 引用的 Config expose 不存在：{config_name}")
            print(f"  FAIL {errors[-1]}")
        else:
            config_text = config_path.read_text(encoding="utf-8")
            tabfields_refs = sorted(set(TABFIELDS_REF_RE.findall(config_text)))
            if len(tabfields_refs) != 1:
                errors.append(f"Config expose 引用 tabFields 数量 != 1：{tabfields_refs}")
                print(f"  FAIL {errors[-1]}")
            else:
                tabfields_name = tabfields_refs[0]
            print(f"{config_name} -> {tabfields_name or '(无)'}")

    # 3. 新字段在链尾 tabFields 里
    if tabfields_name:
        tabfields_path = dist / tabfields_name
        if not tabfields_path.is_file():
            errors.append(f"Config expose 引用的 tabFields 不存在：{tabfields_name}")
            print(f"  FAIL {errors[-1]}")
        else:
            count = tabfields_path.read_text(encoding="utf-8").count(NEW_FIELD_MARKER)
            print(f"{tabfields_name} 含“{NEW_FIELD_MARKER}”x{count}")
            if count < 1:
                errors.append(f"链尾 tabFields 不含新字段“{NEW_FIELD_MARKER}”：{tabfields_name}")
                print(f"  FAIL {errors[-1]}")

    # 4. remoteEntry 引用的全部带哈希产物必须存在
    for ref in sorted(set(ANY_HASHED_REF_RE.findall(remote_text))):
        if not (dist / ref).is_file():
            errors.append(f"remoteEntry 引用的产物不存在：{ref}")
            print(f"  FAIL {errors[-1]}")

    if errors:
        print(f"remoteEntry 一致性校验失败：{len(errors)} 项")
        return 1
    print("remoteEntry 一致性校验通过：单代 + 链完整 + 新字段在链尾")
    return 0


if __name__ == "__main__":
    sys.exit(main())
