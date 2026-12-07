"""
剧集查询结果存取（只读扫描的结果写这里；不删文件、不删整理记录）。

函数都接受一个 SQLAlchemy Session，由调用方（service）负责开会话；
单测直接传内存 SQLite 会话即可。
"""

from typing import Any, Dict, List, Optional

from sqlalchemy import delete, select

from ..db_manager.models.drama_inspector import (
    DramaDrama,
    DramaDuplicate,
    DramaEpisode,
    DramaScan,
    DramaSeason,
    DramaUnrecognized,
)


def _scan_to_dict(row: DramaScan) -> Dict[str, Any]:
    return {
        "id": row.id,
        "started_at": row.started_at,
        "finished_at": row.finished_at,
        "status": row.status,
        "scope": row.scope,
        "dirs_scanned": row.dirs_scanned,
        "files_found": row.files_found,
        "drama_count": row.drama_count,
        "missing_total": row.missing_total,
        "duplicate_groups": row.duplicate_groups,
        "unrecognized_count": row.unrecognized_count,
        "error": row.error,
    }


def save_scan_result(db, result: Dict[str, Any], status: str = "done", error: Optional[str] = None) -> int:
    """
    保存一次扫描结果：只保留最新一次的明细（旧明细清掉重写），扫描任务行保留历史。

    :param db: SQLAlchemy Session
    :param result: scanner.scan 返回的结果 dict
    :param status: done / failed
    :param error: 失败原因
    :return: 新扫描任务 id
    """
    scan = DramaScan(
        started_at=result.get("started_at", ""),
        finished_at=result.get("finished_at"),
        status=status,
        scope=result.get("scope", "all"),
        dirs_scanned=result.get("dirs_scanned", 0),
        files_found=result.get("files_found", 0),
        drama_count=len(result.get("dramas", [])),
        missing_total=sum(d.get("missing_count", 0) for d in result.get("dramas", [])),
        duplicate_groups=len(result.get("duplicates", [])),
        unrecognized_count=len(result.get("unrecognized", [])),
        error=error,
    )
    db.add(scan)
    db.flush()

    # 只保留最新一次明细：清掉之前所有扫描的明细行
    for model in (DramaDrama, DramaSeason, DramaEpisode, DramaDuplicate, DramaUnrecognized):
        db.execute(delete(model).where(model.scan_id != scan.id))

    drama_id_map: Dict[int, int] = {}
    for drama in result.get("dramas", []):
        row = DramaDrama(
            scan_id=scan.id,
            tmdb_id=drama["tmdb_id"],
            title=drama.get("title", ""),
            year=drama.get("year"),
            region=drama.get("region", "其他"),
            status=drama.get("status", "未知"),
            missing_count=drama.get("missing_count", 0),
            duplicate_count=drama.get("duplicate_count", 0),
        )
        db.add(row)
        db.flush()
        drama_id_map[drama["tmdb_id"]] = row.id
        for season in drama.get("seasons", []):
            db.add(
                DramaSeason(
                    scan_id=scan.id,
                    drama_id=row.id,
                    season_no=season["season_no"],
                    tmdb_total=season.get("tmdb_total"),
                    tmdb_aired_total=season.get("tmdb_aired_total"),
                    have_json=list(season.get("have", [])),
                    transfer_only_json=list(season.get("transfer_only", [])),
                    missing_json=list(season.get("missing", [])),
                )
            )
            for ep in season.get("episodes", []):
                db.add(
                    DramaEpisode(
                        scan_id=scan.id,
                        drama_id=row.id,
                        season_no=season["season_no"],
                        episode_no=ep["episode_no"],
                        air_date=ep.get("air_date"),
                        state=ep.get("state", "missing"),
                        files_json=list(ep.get("files", [])),
                    )
                )

    for dup in result.get("duplicates", []):
        db.add(
            DramaDuplicate(
                scan_id=scan.id,
                key=dup["key"],
                tmdb_id=dup["tmdb_id"],
                title=dup.get("title", ""),
                season_no=dup["season_no"],
                episode_no=dup["episode_no"],
                kind=dup.get("kind", "transfer_library"),
                files_json=list(dup.get("files", [])),
                smallest_path=dup.get("smallest_path"),
            )
        )

    for item in result.get("unrecognized", []):
        db.add(
            DramaUnrecognized(
                scan_id=scan.id,
                path=item["path"],
                storage=item.get("storage", ""),
                size=item.get("size"),
                location=item.get("location", "transfer"),
                reason=item.get("reason", "识别失败"),
            )
        )

    db.flush()
    return scan.id


def get_last_scan(db) -> Optional[Dict[str, Any]]:
    """最新一次扫描任务，没有返回 None。"""
    row = db.execute(select(DramaScan).order_by(DramaScan.id.desc()).limit(1)).scalars().first()
    return _scan_to_dict(row) if row else None


def get_result(
    db,
    scan_id: int,
    region: Optional[str] = None,
    status_filter: Optional[str] = None,
) -> Dict[str, Any]:
    """
    取一次扫描的完整结果（剧集按筛选条件过滤，重复组与未识别不过滤）。

    :param region: 全部 / 欧美 / 国产 / 日韩 / 其他（None 或 全部 不过滤）
    :param status_filter: all / missing / duplicate / normal / unrecognized
    """
    scan = db.execute(select(DramaScan).where(DramaScan.id == scan_id)).scalars().first()
    if not scan:
        return {"scan": None, "dramas": [], "duplicates": [], "unrecognized": []}

    dramas: List[Dict[str, Any]] = []
    drama_rows = db.execute(
        select(DramaDrama).where(DramaDrama.scan_id == scan_id).order_by(DramaDrama.title)
    ).scalars().all()
    for d in drama_rows:
        if region and region != "全部" and d.region != region:
            continue
        if status_filter == "missing" and d.missing_count <= 0:
            continue
        if status_filter == "duplicate" and d.duplicate_count <= 0:
            continue
        if status_filter == "normal" and (d.missing_count > 0 or d.duplicate_count > 0):
            continue
        seasons = []
        season_rows = db.execute(
            select(DramaSeason)
            .where(DramaSeason.scan_id == scan_id, DramaSeason.drama_id == d.id)
            .order_by(DramaSeason.season_no)
        ).scalars().all()
        for s in season_rows:
            ep_rows = db.execute(
                select(DramaEpisode)
                .where(
                    DramaEpisode.scan_id == scan_id,
                    DramaEpisode.drama_id == d.id,
                    DramaEpisode.season_no == s.season_no,
                )
                .order_by(DramaEpisode.episode_no)
            ).scalars().all()
            seasons.append(
                {
                    "season_no": s.season_no,
                    "tmdb_total": s.tmdb_total,
                    "tmdb_aired_total": s.tmdb_aired_total,
                    "have": list(s.have_json or []),
                    "transfer_only": list(s.transfer_only_json or []),
                    "missing": list(s.missing_json or []),
                    "episodes": [
                        {
                            "episode_no": e.episode_no,
                            "air_date": e.air_date,
                            "state": e.state,
                            "files": list(e.files_json or []),
                        }
                        for e in ep_rows
                    ],
                }
            )
        dramas.append(
            {
                "id": d.id,
                "tmdb_id": d.tmdb_id,
                "title": d.title,
                "year": d.year,
                "region": d.region,
                "status": d.status,
                "missing_count": d.missing_count,
                "duplicate_count": d.duplicate_count,
                "seasons": seasons,
            }
        )

    dup_rows = db.execute(
        select(DramaDuplicate).where(DramaDuplicate.scan_id == scan_id).order_by(DramaDuplicate.title)
    ).scalars().all()
    duplicates = [
        {
            "key": r.key,
            "tmdb_id": r.tmdb_id,
            "title": r.title,
            "season_no": r.season_no,
            "episode_no": r.episode_no,
            "kind": r.kind,
            "files": list(r.files_json or []),
            "smallest_path": r.smallest_path,
        }
        for r in dup_rows
    ]

    un_rows = db.execute(
        select(DramaUnrecognized).where(DramaUnrecognized.scan_id == scan_id).order_by(DramaUnrecognized.path)
    ).scalars().all()
    unrecognized = [
        {
            "path": r.path,
            "storage": r.storage,
            "size": r.size,
            "location": r.location,
            "reason": r.reason,
        }
        for r in un_rows
    ]

    return {"scan": _scan_to_dict(scan), "dramas": dramas, "duplicates": duplicates, "unrecognized": unrecognized}


def replace_drama(db, scan_id: int, drama: Dict[str, Any], duplicates: List[Dict[str, Any]]) -> None:
    """
    单部剧刷新：替换该部剧的季/集行，以及涉及它的重复组行。

    :param db: SQLAlchemy Session
    :param scan_id: 所属扫描任务
    :param drama: 新的剧集 dict（含 seasons）
    :param duplicates: 重新算过的全量重复组（只取属于这部剧的写入）
    """
    old = db.execute(
        select(DramaDrama).where(
            DramaDrama.scan_id == scan_id, DramaDrama.tmdb_id == drama["tmdb_id"]
        )
    ).scalars().first()
    if old is None:
        return
    drama_id = old.id
    for model in (DramaSeason, DramaEpisode):
        db.execute(
            delete(model).where(model.scan_id == scan_id, model.drama_id == drama_id)
        )
    db.execute(
        delete(DramaDuplicate).where(
            DramaDuplicate.scan_id == scan_id, DramaDuplicate.tmdb_id == drama["tmdb_id"]
        )
    )
    old.title = drama.get("title", old.title)
    old.year = drama.get("year", old.year)
    old.region = drama.get("region", old.region)
    old.status = drama.get("status", old.status)
    old.missing_count = drama.get("missing_count", 0)
    old.duplicate_count = drama.get("duplicate_count", 0)
    for season in drama.get("seasons", []):
        db.add(
            DramaSeason(
                scan_id=scan_id,
                drama_id=drama_id,
                season_no=season["season_no"],
                tmdb_total=season.get("tmdb_total"),
                tmdb_aired_total=season.get("tmdb_aired_total"),
                have_json=list(season.get("have", [])),
                transfer_only_json=list(season.get("transfer_only", [])),
                missing_json=list(season.get("missing", [])),
            )
        )
        for ep in season.get("episodes", []):
            db.add(
                DramaEpisode(
                    scan_id=scan_id,
                    drama_id=drama_id,
                    season_no=season["season_no"],
                    episode_no=ep["episode_no"],
                    air_date=ep.get("air_date"),
                    state=ep.get("state", "missing"),
                    files_json=list(ep.get("files", [])),
                )
            )
    for dup in duplicates:
        if dup["tmdb_id"] != drama["tmdb_id"]:
            continue
        db.add(
            DramaDuplicate(
                scan_id=scan_id,
                key=dup["key"],
                tmdb_id=dup["tmdb_id"],
                title=dup.get("title", ""),
                season_no=dup["season_no"],
                episode_no=dup["episode_no"],
                kind=dup.get("kind", "transfer_library"),
                files_json=list(dup.get("files", [])),
                smallest_path=dup.get("smallest_path"),
            )
        )
    db.flush()
