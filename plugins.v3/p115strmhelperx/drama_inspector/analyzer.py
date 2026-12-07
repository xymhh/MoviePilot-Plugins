"""
缺集 / 重复集计算（纯函数，不依赖 MoviePilot，便于单测）。

规则（设计文档第 4 节）：
- 缺集以 TMDB 已播出集数为准，拿不到不报；S00 不算缺集。
- 只在转存里有的集不算“已有”，算“仅转存有”，不算缺。
- 重复按 (tmdb_id, 季, 集) 分组，组里 >= 2 个文件才叫重复组。
"""

from collections import defaultdict
from datetime import date
from typing import Any, Dict, List, Optional


def _parse_air_date(value: Optional[str]) -> Optional[date]:
    if not value:
        return None
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def compute_season(
    season_no: int,
    tmdb_episodes: Optional[List[Dict[str, Any]]],
    files: List[Dict[str, Any]],
    today: Optional[date] = None,
) -> Dict[str, Any]:
    """
    算一季的缺集与每集状态。

    :param season_no: 季号（0 为特别篇，不算缺集）
    :param tmdb_episodes: chain.tmdb_episodes 返回的集列表，每项含 episode_number/air_date；
        None 表示 TMDB 拿不到，这季标未知、不报缺集
    :param files: 这一季扫到的文件，每项含 episode_no/location 等
    :param today: 今天（单测可注入）
    :return: {season_no, tmdb_total, tmdb_aired_total, have, transfer_only, missing, episodes}
    """
    today = today or date.today()
    by_episode: Dict[int, List[Dict[str, Any]]] = defaultdict(list)
    for f in files:
        by_episode[int(f["episode_no"])].append(f)

    have = sorted(
        ep for ep, fs in by_episode.items() if any(f.get("location") == "library" for f in fs)
    )
    transfer_only = sorted(
        ep
        for ep, fs in by_episode.items()
        if ep not in have and any(f.get("location") == "transfer" for f in fs)
    )

    if tmdb_episodes is None:
        tmdb_total = None
        tmdb_aired_total = None
        aired_numbers: List[int] = []
        air_dates: Dict[int, Optional[str]] = {}
    else:
        tmdb_total = len(tmdb_episodes)
        air_dates = {}
        aired_numbers = []
        for ep in tmdb_episodes:
            num = ep.get("episode_number")
            if num is None:
                continue
            num = int(num)
            air_dates[num] = ep.get("air_date")
            air = _parse_air_date(ep.get("air_date"))
            if air is None or air <= today:
                aired_numbers.append(num)
        tmdb_aired_total = len(aired_numbers)

    if tmdb_episodes is None or season_no == 0:
        missing: List[int] = []
    else:
        missing = sorted(set(aired_numbers) - set(have) - set(transfer_only))

    episode_numbers = sorted(set(air_dates) | set(by_episode))
    episodes = []
    for num in episode_numbers:
        air_date = air_dates.get(num)
        air = _parse_air_date(air_date)
        if num in have:
            state = "have"
        elif num in transfer_only:
            state = "transfer_only"
        elif air is not None and air > today:
            state = "unaired"
        else:
            state = "missing"
        episodes.append(
            {
                "episode_no": num,
                "air_date": air_date,
                "state": state,
                "files": by_episode.get(num, []),
            }
        )

    return {
        "season_no": season_no,
        "tmdb_total": tmdb_total,
        "tmdb_aired_total": tmdb_aired_total,
        "have": have,
        "transfer_only": transfer_only,
        "missing": missing,
        "episodes": episodes,
    }


def drama_status(tmdb_by_season: Dict[int, Optional[List[Dict[str, Any]]]], today: Optional[date] = None) -> str:
    """
    播出状态：TMDB 拿不到就是未知；有任何一集播出日期在今天之后就是连载中；否则已完结。
    """
    today = today or date.today()
    any_known = False
    for episodes in tmdb_by_season.values():
        if episodes is None:
            continue
        any_known = True
        for ep in episodes:
            air = _parse_air_date(ep.get("air_date"))
            if air is not None and air > today:
                return "连载中"
    return "已完结" if any_known else "未知"


def group_duplicates(files: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    按 (tmdb_id, 季, 集) 分组，组里 >= 2 个文件才叫重复组。

    :param files: 全量已识别文件，每项含 tmdb_id/season_no/episode_no/path/storage/size/location/resolution/has_success_record/title
    :return: 重复组列表，每组 {key, tmdb_id, title, season_no, episode_no, kind, files, smallest_path}
        kind 为 library（都在库内）或 transfer_library（转存-库重复）；
        smallest_path 为组里最小文件的路径，最小并列时为 None。
    """
    grouped: Dict[tuple, List[Dict[str, Any]]] = defaultdict(list)
    for f in files:
        grouped[(f["tmdb_id"], int(f["season_no"]), int(f["episode_no"]))].append(f)

    groups = []
    for (tmdb_id, season_no, episode_no), fs in sorted(grouped.items()):
        if len(fs) < 2:
            continue
        kind = "library" if all(f.get("location") == "library" for f in fs) else "transfer_library"
        sizes = [f.get("size") or 0 for f in fs]
        min_size = min(sizes)
        smallest = [f for f in fs if (f.get("size") or 0) == min_size]
        groups.append(
            {
                "key": f"{tmdb_id}:{season_no}:{episode_no}",
                "tmdb_id": tmdb_id,
                "title": fs[0].get("title", ""),
                "season_no": season_no,
                "episode_no": episode_no,
                "kind": kind,
                "files": fs,
                "smallest_path": smallest[0].get("path") if len(smallest) == 1 else None,
            }
        )
    return groups
