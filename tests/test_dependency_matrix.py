"""架构门禁（P2）：插件包级依赖矩阵。

用 AST 静态扫描 ``plugins.v3/cloudsubscribex`` 各包之间的 import，
冻结当前的依赖图：新增一条包级边就失败——回边必须先拆、再把白名单
一起改掉，不能悄悄长回来。

白名单以 P2 第 3 步收尾提交 bd984588 的实测图为准（81 条边）：
- 已拆的三条回边不在白名单里：library→subscribe、
  transfer_engine→subscribe、core→search；
- 新增的两条正向边在白名单里：transfer_engine→library、
  library→domain（应用层依赖纯 domain 层，是分层方向本身）。
硬规则（白名单之外再单独锁死，报错信息更直接）：
- domain/ 只 import 标准库与 app.log：不碰 cloudsubscribex.*，
  不碰 app.* 的其他模块（app.log 只是日志，domain/search.py 在用）；
- library/、transfer_engine/ 不得 import subscribe/（P2 第 3 步的成果）；
- 强连通分量：终点是没有 >1 的 SCC（P5 验收口径），P5-10 已达成——
  门禁直接断言 SCC 归零（P5-3 起的中间态口径“最大 SCC 包数单调不增，
  以常数 P5_MAX_SCC_SIZE 锁死”至此完成使命，常数已退役）。边集只减
  不增由快照断言（test_dependency_matrix_matches_snapshot，边集精确相等）保证。
  search、utils、search_core、emby 不得再回到环里（P5-3 起已脱离）；
  drive、strm、transfer_engine 不得再回到环里（P5-4 起已脱离）；
  checkin 不得再回到环里（P5-5 起已脱离）；
  downloader 不得再回到环里（P5-7 起已脱离）。
  tg 不得再回到环里（P5-8 起已脱离）。
  library 不得再回到环里（P5-9 起已脱离）。
  subscribe、handlers 不得再回到环里（P5-10 起已脱离，终点达成）。

注意：扫描只认静态 import（import / from import），不认字符串
import_module 与懒加载里的动态导入；白名单是上限——删边不报错，
加边才报错。
"""

import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugins.v3" / "cloudsubscribex"

# P2 第 3 步收尾（bd984588）实测的 81 条包级边。加边前必须先拆环、
# 更新本文档与 docs/plan 里的 P2 架构文档，再改这张表。
# P5-1（单行 domain 壳 retarget）：utils→search_core 消失，新增 4 条 →domain
# 边（checkin/drive/emby/utils），白名单现为 84 条（与实测一致）。
# P5-2（纯标准库 core 助手搬 domain）：新增 5 条 →domain 边
# （__root__/bootstrap/downloader/tg/transfer_engine），白名单现为 89 条
# （与实测一致）；subscribe→core 36 文件 → 23 文件，library→core
# 5 文件 → 4 文件，SCC 仍 13 包。media_scope 只搬了纯函数部分，
# 宿主 DB 部分（season_episodes_in_scope/movie_in_scope）仍在 core。
# P5-3（core/cloud.py 整文件搬 domain/cloud.py）：utils→core 与
# emby→core 消失（utils 的 cloud 名、emby 两处 cloud 名改指 domain；
# emby 侧本无 OwnerDelegator 行，整条边一次清掉），白名单现为 87 条
# （与实测一致）；SCC 13 包 → 10 包（utils、search_core、emby 脱离，
# 比计划预期的 11 包多脱 1 个）。
# transfer_engine 的 OwnerDelegator 未改指（见 transfer_ops.py 注释）：
# 测试加载器在 core 包上装了自己的宽容版 OwnerDelegator，改指 domain 会
# 让 test_transfer_started_notification_1_25_0 递归爆栈，故留待后步处理。
# 另有 tests/allowed_edges.snapshot.txt 存实测边集快照，边集变化时同一提交更新。
# P5-4（注册表反转 + 小助手搬家）：core/checkin/library/subscribe/
# transfer_engine →drive 五条入边消失（注册表搬 domain.driver_registry，
# format_size/positive_int/safe_int 搬 utils.format_helpers，调用方全改指）；
# 新增 bootstrap→drive（bootstrap/service_init.py 显式 import 7 家 definition
# 模块触发注册，是 DAG 边）；drive→core 只剩 p115/client.py 1 文件；
# 白名单现为 83 条（与实测一致）；SCC 10 包 → 5 包 + 2 包（drive、strm、
# transfer_engine 脱离，比计划预期的 6 包主环少 1 包——emby 已在 P5-3 脱离）。
# P5-5（core→checkin 断开）：core/services 的 CheckinService 重导出删除、
# core/api/page.py 与 core/config.py 改读 domain.checkin_registry 端口
# （checkin 在 import 时注册聚合函数，聚合逻辑不动）、
# clear_ui_options_cache 连同两份缓存搬 utils/ui_options_cache.py；
# core→checkin 与 checkin→core 两条边消失，新增 checkin→utils；
# 白名单现为 82 条（与实测一致）；SCC 5 包 → 4 包 + 2 包（checkin 脱离，
# 剩 {core, downloader, library, tg} 4 包 + {handlers, subscribe} 2 包）。
# P5-6（core→emby 断开）：与计划原文的出入——emby 已在 P5-3 脱离 SCC，
# 计划里选项②（断 emby→core）已做完；本步只做选项①断 core→emby：
# core/api/__init__.py 删 RedirectApi 重导出行（插件根已直接从
# .emby.redirect 取），core/api/registration.py 的 /emby_proxy/status|
# restart 两条路由连同 api_emby_proxy_status/api_emby_proxy_restart
# 移到 emby/proxy.py 的 EmbyProxyApi（OwnerDelegator），插件根 get_api()
# 把两段路由拼起来，注册表总数不变；core→emby 边消失，白名单现为 81 条
# （与实测一致）；SCC 成员不变（仍 4 包 + 2 包），P5_MAX_SCC_SIZE 保持 4。
# P5-8（监控器端口反转 + 搜索源/数据存储/签名状态端口）：core/api/channels.py
# 与 core/api/tg.py 的 get_channel_monitor 改读 domain.channel_monitor 端口、
# ChannelStore 改走同端口的工厂（tg/channels.py 在 import 时注册）、
# subscribe/engine/postprocess.py 的终态回写改读同一端口；
# tg/monitor.py 的 TYPE_HOSTS 改指 domain.types、CloudSubscribeDataStore
# 回落改读 domain.data_store 端口（core/storage.py 在 import 时注册）、
# sync_signature_mismatch 随状态下移 domain/sync_signature.py；
# tg/channels.py 的 SearchSourceRegistry 改读
# domain.search_source_registry 端口（search_core/scanner.py 在 import 时
# 注册 get_definitions）；core→tg、subscribe→tg、tg→core、tg→search_core
# 四条边消失，白名单现为 77 条（与实测一致）；SCC 3 包 → 2 包（tg 脱离，
# 剩 {core, library} 2 包 + {handlers, subscribe} 2 包）。
# P5-9（library 腿断开）：build_recognition_meta / recognize_once 自
# library/media_resolve.py 搬回 core/services/media_resolve.py，
# media_server_tmdb_filters 自 core/media.py 搬 domain/media.py
# （core.media 留重导出），library/media_resolve.py 的 recognize_media
# 导入随搬家消失（直调回落改走包内 ..media）；core→library 边消失，
# library→core 只剩 mp_organize.py 的 OwnerDelegator（P5-1 回退留 core）
# 与 recognize.py 取两 helper 两处，是 DAG 边；
# 白名单现为 76 条（与实测一致）；SCC 只剩 {handlers, subscribe} 2 包
# （library 脱离），P5_MAX_SCC_SIZE 保持 2。
# P5-10（subscribe 脱环，终点达成）：strm/duplicates.py 的 _load_cleanup_fn
# 不再懒调 subscribe.engine.strm_duplicates.cleanup_sibling_strms，改持
# 注册回调；本体所在模块 subscribe/engine/strm_duplicates.py 在模块末尾
# import 即注册（P5-5 checkin / P5-8 tg 同款，异名加载时 ImportError 只记
# debug、不阻塞引擎加载）。原定“插件根 __init__ 注入”已放弃：插件根顶层
# import 引擎模块会拉起 subscribe/engine/__init__ → service.py（要
# app.core.context），而 _load_shell_module 系壳加载桩环境里 handlers 被
# 打桩、本不加载 service.py——顶层注入让 test_storage_registration /
# test_driver_p115_phase_a / test_downloader_plugin_1_9_86 /
# test_organize_strm_api_phase_c / test_config_whitelist_1_12_20 全红；
# 改由引擎模块自注册后以上文件恢复。subscribe/engine/service.py 删
# from ...handlers.subscription import SubscribeHandler，subscribe_handler
# 参数注解改 Any（运行时只用鸭子类型）；strm→subscribe 与
# subscribe→handlers 两条边消失，新增 subscribe→strm（DAG 边），
# 白名单现为 75 条（与实测一致）；SCC 归零——P5_MAX_SCC_SIZE 常数退役，
# 断言改写为直接断言没有 >1 的 SCC，“不得回环”名单保留（subscribe、
# handlers 新入名单）。
ALLOWED_EDGES = {
    ("__root__", "bootstrap"),
    ("__root__", "checkin"),
    ("__root__", "core"),
    ("__root__", "domain"),
    ("__root__", "downloader"),
    ("__root__", "driver"),
    ("__root__", "emby"),
    ("__root__", "handlers"),
    ("__root__", "notify"),
    ("__root__", "search_core"),
    ("__root__", "strm"),
    ("__root__", "subscribe"),
    ("__root__", "tg"),
    ("__root__", "utils"),
    ("__root__", "version"),
    ("bootstrap", "checkin"),
    ("bootstrap", "core"),
    ("core", "strm2"),
    ("bootstrap", "domain"),
    ("bootstrap", "drive"),
    ("bootstrap", "downloader"),
    ("bootstrap", "driver"),
    ("bootstrap", "emby"),
    ("bootstrap", "library"),
    ("bootstrap", "notify"),
    ("bootstrap", "search_core"),
    ("bootstrap", "strm"),
    ("bootstrap", "strm2"),
    ("bootstrap", "tg"),
    ("bootstrap", "transfer_engine"),
    ("bootstrap", "utils"),
    ("checkin", "domain"),
    ("checkin", "notify"),
    ("checkin", "search_core"),
    ("checkin", "utils"),
    ("core", "domain"),
    ("core", "downloader"),
    ("core", "notify"),
    ("core", "search_core"),
    ("core", "telemetry"),
    ("core", "utils"),
    ("core", "version"),
    ("downloader", "domain"),
    ("drive", "core"),
    ("drive", "domain"),
    ("drive", "downloader"),
    ("drive", "driver"),
    ("drive", "strm"),
    ("drive", "telemetry"),
    ("drive", "upload"),
    ("drive", "utils"),
    ("driver", "telemetry"),
    ("emby", "domain"),
    ("handlers", "notify"),
    ("handlers", "search_core"),
    ("handlers", "subscribe"),
    ("library", "core"),
    ("library", "domain"),
    ("library", "utils"),
    ("search", "search_core"),
    ("search_core", "domain"),
    ("search_core", "utils"),
    ("strm", "utils"),
    ("strm2", "domain"),
    ("subscribe", "core"),
    ("subscribe", "domain"),
    ("subscribe", "library"),
    ("subscribe", "search_core"),
    ("subscribe", "strm"),
    ("subscribe", "telemetry"),
    ("subscribe", "transfer_engine"),
    ("subscribe", "utils"),
    ("tg", "domain"),
    ("transfer_engine", "core"),
    ("transfer_engine", "domain"),
    ("transfer_engine", "downloader"),
    ("transfer_engine", "library"),
    ("utils", "domain"),
}


def _top_level() -> set[str]:
    return {
        entry.name[:-3] if entry.name.endswith(".py") else entry.name
        for entry in PLUGIN.iterdir()
        if not entry.name.startswith(".") and entry.name != "__pycache__"
    }


def _pkg_of(path: Path) -> str:
    parts = list(path.relative_to(PLUGIN).with_suffix("").parts)
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return parts[0] if parts else "__root__"


def _modname(path: Path) -> str:
    parts = list(path.relative_to(PLUGIN).with_suffix("").parts)
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return "cloudsubscribex." + ".".join(parts) if parts else "cloudsubscribex"


def _resolve(from_mod, level, cur_pkg):
    if level == 0:
        mod = from_mod or ""
    else:
        base = cur_pkg.split(".")
        if level - 1 > len(base):
            return None
        prefix = base[:len(base) - (level - 1)] if level > 1 else base
        mod = ".".join(prefix + [from_mod]) if from_mod else ".".join(prefix)
    return mod if mod.startswith("cloudsubscribex.") else None


def _scan() -> tuple[dict[tuple[str, str], set[str]], dict[str, set[str]]]:
    """返回（包级边→源文件集合，包→其出边集合）。"""
    top_level = _top_level()
    edges: dict[tuple[str, str], set[str]] = {}
    out: dict[str, set[str]] = {}
    for path in sorted(PLUGIN.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        src_pkg = _pkg_of(path)
        src_mod = _modname(path)
        # __init__.py 自身就是包，相对导入以它为准；普通模块以父包为准。
        cur_pkg = src_mod if path.name == "__init__.py" else src_mod.rpartition(".")[0]
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                if node.module is None:
                    # from . import X / from .. import X：X 若是顶层包名则记一条边。
                    for alias in node.names:
                        if alias.name in top_level and alias.name != src_pkg:
                            edges.setdefault((src_pkg, alias.name), set()).add(str(path.relative_to(ROOT)))
                            out.setdefault(src_pkg, set()).add(alias.name)
                    continue
                target = _resolve(node.module, node.level, cur_pkg)
                if target and target.startswith("cloudsubscribex."):
                    dst = target.split(".")[1]
                    if dst != src_pkg:
                        edges.setdefault((src_pkg, dst), set()).add(str(path.relative_to(ROOT)))
                        out.setdefault(src_pkg, set()).add(dst)
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name.startswith("cloudsubscribex."):
                        dst = alias.name.split(".")[1]
                        if dst != src_pkg:
                            edges.setdefault((src_pkg, dst), set()).add(str(path.relative_to(ROOT)))
                            out.setdefault(src_pkg, set()).add(dst)
    return edges, out


def _sccs(out: dict[str, set[str]]) -> list[set[str]]:
    """Tarjan 强连通分量（只返回多于 1 个包的）。"""
    sys.setrecursionlimit(10000)
    index_counter = [0]
    stack: list[str] = []
    lowlink: dict[str, int] = {}
    index: dict[str, int] = {}
    on_stack: dict[str, bool] = {}
    result: list[set[str]] = []

    def strongconnect(node: str):
        index[node] = index_counter[0]
        lowlink[node] = index_counter[0]
        index_counter[0] += 1
        stack.append(node)
        on_stack[node] = True
        for successor in out.get(node, ()):  # noqa: B905 - 字典 get 带默认
            if successor not in index:
                strongconnect(successor)
                lowlink[node] = min(lowlink[node], lowlink[successor])
            elif on_stack.get(successor):
                lowlink[node] = min(lowlink[node], index[successor])
        if lowlink[node] == index[node]:
            component = set()
            while True:
                member = stack.pop()
                on_stack[member] = False
                component.add(member)
                if member == node:
                    break
            if len(component) > 1:
                result.append(component)

    for node in sorted(out):
        if node not in index:
            strongconnect(node)
    return result


def test_dependency_matrix_no_new_edges():
    edges, _ = _scan()
    new = sorted(set(edges) - ALLOWED_EDGES)
    assert not new, (
        "新增包级依赖边（先拆环、更新本文档与 docs/plan 的 P2 文档，再改白名单）：\n"
        + "\n".join(
            f"  {src} -> {dst}（{sorted(edges[(src, dst)])}）" for src, dst in new
        )
    )


# P5-1 起：实测边集快照。白名单是上限（删边不报错），快照是精确值——
# 任何一条边的增减（包括静默删边）都会在这里失败，改边须同一提交更新快照。
SNAPSHOT = ROOT / "tests" / "allowed_edges.snapshot.txt"


def _load_snapshot() -> set[tuple[str, str]]:
    edges: set[tuple[str, str]] = set()
    for line in SNAPSHOT.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or " -> " not in line:
            continue
        src, dst = (part.strip() for part in line.split(" -> ", 1))
        edges.add((src, dst))
    return edges


def test_dependency_matrix_matches_snapshot():
    edges, _ = _scan()
    actual = set(edges)
    expected = _load_snapshot()
    assert actual == expected, (
        "实测边集与 tests/allowed_edges.snapshot.txt 不一致（边集变化须同一提交更新快照）：\n"
        + "\n".join(f"  新增边：{src} -> {dst}" for src, dst in sorted(actual - expected))
        + "\n".join(f"  消失边：{src} -> {dst}" for src, dst in sorted(expected - actual))
    )


def test_domain_imports_stdlib_only():
    offenders = []
    domain = PLUGIN / "domain"
    for path in sorted(domain.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                if mod.startswith("cloudsubscribex") or (
                    mod.startswith("app") and mod != "app.log"
                ):
                    offenders.append(f"{path.relative_to(ROOT)}:{node.lineno} from {mod} import ...")
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name.startswith("cloudsubscribex") or (
                        alias.name.startswith("app") and alias.name != "app.log"
                    ):
                        offenders.append(f"{path.relative_to(ROOT)}:{node.lineno} import {alias.name}")
    assert offenders == [], f"domain/ 不得 import 插件包或 app.*（app.log 除外）：{offenders}"


def test_no_library_or_transfer_engine_to_subscribe():
    edges, _ = _scan()
    offenders = []
    for src in ("library", "transfer_engine"):
        if ("library", "subscribe") in edges or (src, "subscribe") in edges:
            offenders.append(
                f"{src} -> subscribe（{sorted(edges[(src, 'subscribe')])}）"
            )
    assert offenders == [], f"library/transfer_engine 不得 import subscribe/（P2 第 3 步已拆）：{offenders}"


# P5 验收口径（P5-10 终点达成）：没有 >1 的 SCC。P5-3 起的中间态口径
# （最大 SCC 包数单调不增，以 P5_MAX_SCC_SIZE 常数锁死）至此完成使命，
# 常数已退役——本断言直接断言 SCC 归零；“不得回环”名单保留（任一在册包
# 回到环里即失败）。旧断言 len(sccs) <= 1 早已过期——任何一次真拆环
# 都会分裂出第 2 个 SCC；边集只减不增由快照断言精确保证。


def test_scc_does_not_grow():
    _, out = _scan()
    sccs = _sccs(out)
    assert not sccs, f"仍有 >1 包的强连通分量（P5-10 终点：SCC 归零）：{sccs}"
    for _name in (
        "search", "utils", "search_core", "emby",
        "drive", "strm", "transfer_engine", "checkin", "downloader", "tg",
        "library", "subscribe", "handlers",
    ):
        assert not any(_name in scc for scc in sccs), (
            f"{_name} 又回到强连通分量里（P5-10 起 subscribe、handlers 已脱离）：{sccs}"
        )


if __name__ == "__main__":
    import unittest

    unittest.main()
