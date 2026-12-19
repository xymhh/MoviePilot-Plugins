"""电影和剧集共用的大小覆盖规则。仅使用文件清单中的精确字节数。"""


def exact_bytes(value) -> int:
    if isinstance(value, str) and value.isascii() and value.isdecimal():
        try:
            value = int(value)
        except ValueError:
            return 0
    return value if type(value) is int and value > 0 else 0


def exact_file_size(item: dict) -> int:
    return exact_bytes(item.get("size"))


def is_larger(item: dict, previous_size) -> bool:
    return 0 < exact_bytes(previous_size) < exact_file_size(item)


def snapshot_allows(candidate, prior, current, *, present):
    """空目录允许补缺。已有文件须与选源时的快照一致且候选严格更大。"""
    if not present:
        return prior is None
    return bool(current and current == prior and is_larger(candidate, current.get("size")))


def episode_upgrade_allowed(candidate, prior, season, episode, versions) -> bool:
    """有判重明细时，旧文件必须仍在，且仍是最大版。"""
    try:
        season = int(season)
    except (TypeError, ValueError, OverflowError):
        return False
    if (prior.get("season") != season or prior.get("episode") != episode
            or not prior.get("fileid") or not is_larger(candidate, prior.get("size"))):
        return False
    # 判重关闭或无附加记录时沿用已复查的季目录快照。
    if not versions:
        return True
    expected = exact_file_size(prior)
    found = False
    for version in versions:
        if not isinstance(version, dict):
            return False
        size = exact_bytes(version.get("file_size"))
        if not 0 < size <= expected:
            return False
        if str(version.get("file_id")) == str(prior["fileid"]):
            if size != expected:
                return False
            found = True
    return found
