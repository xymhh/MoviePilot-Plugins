"""
剧集查询（Drama Inspector）数据表。

只记查得到、算得出的东西。扫描只读，不改任何文件；这些表只存扫描结果。
"""

from typing import Optional

from sqlalchemy import JSON as SA_JSON
from sqlalchemy import BigInteger, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from ...db_manager import P115StrmHelperXBase


class DramaScan(P115StrmHelperXBase):
    """一次扫描任务"""

    __tablename__ = "drama_inspector_scan"

    id: Mapped[int] = mapped_column(
        Integer().with_variant(BigInteger(), "postgresql"), primary_key=True
    )
    started_at: Mapped[str] = mapped_column(String(32), nullable=False)
    finished_at: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="running")
    scope: Mapped[str] = mapped_column(String(16), nullable=False, default="all")
    dirs_scanned: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    files_found: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    drama_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    missing_total: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    duplicate_groups: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    unrecognized_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


class DramaDrama(P115StrmHelperXBase):
    """一部剧一条（只保留最新一次扫描的结果）"""

    __tablename__ = "drama_inspector_drama"

    id: Mapped[int] = mapped_column(
        Integer().with_variant(BigInteger(), "postgresql"), primary_key=True
    )
    scan_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    tmdb_id: Mapped[int] = mapped_column(Integer, nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    year: Mapped[Optional[str]] = mapped_column(String(8), nullable=True)
    region: Mapped[str] = mapped_column(String(16), nullable=False, default="其他")
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="未知")
    missing_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    duplicate_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


class DramaSeason(P115StrmHelperXBase):
    """一部剧的一季一条"""

    __tablename__ = "drama_inspector_season"

    id: Mapped[int] = mapped_column(
        Integer().with_variant(BigInteger(), "postgresql"), primary_key=True
    )
    scan_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    drama_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    season_no: Mapped[int] = mapped_column(Integer, nullable=False)
    tmdb_total: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    tmdb_aired_total: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    have_json: Mapped[list] = mapped_column(SA_JSON, default=list, nullable=False)
    transfer_only_json: Mapped[list] = mapped_column(SA_JSON, default=list, nullable=False)
    missing_json: Mapped[list] = mapped_column(SA_JSON, default=list, nullable=False)


class DramaEpisode(P115StrmHelperXBase):
    """每集一条，只记有文件或应有的集"""

    __tablename__ = "drama_inspector_episode"

    id: Mapped[int] = mapped_column(
        Integer().with_variant(BigInteger(), "postgresql"), primary_key=True
    )
    scan_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    drama_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    season_no: Mapped[int] = mapped_column(Integer, nullable=False)
    episode_no: Mapped[int] = mapped_column(Integer, nullable=False)
    air_date: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    state: Mapped[str] = mapped_column(String(16), nullable=False, default="missing")
    files_json: Mapped[list] = mapped_column(SA_JSON, default=list, nullable=False)


class DramaDuplicate(P115StrmHelperXBase):
    """重复组：同一集有 >= 2 个文件时一组"""

    __tablename__ = "drama_inspector_duplicate"

    id: Mapped[int] = mapped_column(
        Integer().with_variant(BigInteger(), "postgresql"), primary_key=True
    )
    scan_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    key: Mapped[str] = mapped_column(String(64), nullable=False)
    tmdb_id: Mapped[int] = mapped_column(Integer, nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    season_no: Mapped[int] = mapped_column(Integer, nullable=False)
    episode_no: Mapped[int] = mapped_column(Integer, nullable=False)
    kind: Mapped[str] = mapped_column(String(32), nullable=False, default="transfer_library")
    files_json: Mapped[list] = mapped_column(SA_JSON, default=list, nullable=False)
    smallest_path: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


class DramaUnrecognized(P115StrmHelperXBase):
    """未识别文件：识别不到 tmdb_id，只列出，不进分组"""

    __tablename__ = "drama_inspector_unrecognized"

    id: Mapped[int] = mapped_column(
        Integer().with_variant(BigInteger(), "postgresql"), primary_key=True
    )
    scan_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    path: Mapped[str] = mapped_column(Text, nullable=False)
    storage: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    size: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    location: Mapped[str] = mapped_column(String(16), nullable=False, default="transfer")
    reason: Mapped[str] = mapped_column(String(64), nullable=False, default="识别失败")
