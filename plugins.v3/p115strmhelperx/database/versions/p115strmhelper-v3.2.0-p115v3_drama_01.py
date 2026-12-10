from alembic import op
import sqlalchemy as sa


revision = "p115v3_drama_01"
down_revision = "p115v3_post_01"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """
    剧集查询（Drama Inspector）结果表：只存扫描结果，不影响现有表
    """
    op.create_table(
        "drama_inspector_scan",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("started_at", sa.String(32), nullable=False),
        sa.Column("finished_at", sa.String(32), nullable=True),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("scope", sa.String(16), nullable=False),
        sa.Column("dirs_scanned", sa.Integer(), nullable=False),
        sa.Column("files_found", sa.Integer(), nullable=False),
        sa.Column("drama_count", sa.Integer(), nullable=False),
        sa.Column("missing_total", sa.Integer(), nullable=False),
        sa.Column("duplicate_groups", sa.Integer(), nullable=False),
        sa.Column("unrecognized_count", sa.Integer(), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "drama_inspector_drama",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("scan_id", sa.Integer(), nullable=False),
        sa.Column("tmdb_id", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("year", sa.String(8), nullable=True),
        sa.Column("region", sa.String(16), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("missing_count", sa.Integer(), nullable=False),
        sa.Column("duplicate_count", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_drama_inspector_drama_scan_id", "drama_inspector_drama", ["scan_id"])
    op.create_table(
        "drama_inspector_season",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("scan_id", sa.Integer(), nullable=False),
        sa.Column("drama_id", sa.Integer(), nullable=False),
        sa.Column("season_no", sa.Integer(), nullable=False),
        sa.Column("tmdb_total", sa.Integer(), nullable=True),
        sa.Column("tmdb_aired_total", sa.Integer(), nullable=True),
        sa.Column("have_json", sa.JSON(), nullable=False),
        sa.Column("transfer_only_json", sa.JSON(), nullable=False),
        sa.Column("missing_json", sa.JSON(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_drama_inspector_season_scan_id", "drama_inspector_season", ["scan_id"])
    op.create_index("ix_drama_inspector_season_drama_id", "drama_inspector_season", ["drama_id"])
    op.create_table(
        "drama_inspector_episode",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("scan_id", sa.Integer(), nullable=False),
        sa.Column("drama_id", sa.Integer(), nullable=False),
        sa.Column("season_no", sa.Integer(), nullable=False),
        sa.Column("episode_no", sa.Integer(), nullable=False),
        sa.Column("air_date", sa.String(16), nullable=True),
        sa.Column("state", sa.String(16), nullable=False),
        sa.Column("files_json", sa.JSON(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_drama_inspector_episode_scan_id", "drama_inspector_episode", ["scan_id"])
    op.create_index("ix_drama_inspector_episode_drama_id", "drama_inspector_episode", ["drama_id"])
    op.create_table(
        "drama_inspector_duplicate",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("scan_id", sa.Integer(), nullable=False),
        sa.Column("key", sa.String(64), nullable=False),
        sa.Column("tmdb_id", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("season_no", sa.Integer(), nullable=False),
        sa.Column("episode_no", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("files_json", sa.JSON(), nullable=False),
        sa.Column("smallest_path", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_drama_inspector_duplicate_scan_id", "drama_inspector_duplicate", ["scan_id"])
    op.create_table(
        "drama_inspector_unrecognized",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("scan_id", sa.Integer(), nullable=False),
        sa.Column("path", sa.Text(), nullable=False),
        sa.Column("storage", sa.String(64), nullable=False),
        sa.Column("size", sa.BigInteger(), nullable=True),
        sa.Column("location", sa.String(16), nullable=False),
        sa.Column("reason", sa.String(64), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_drama_inspector_unrecognized_scan_id", "drama_inspector_unrecognized", ["scan_id"]
    )


def downgrade() -> None:
    """
    剧集查询结果是扫描派生数据，重扫即可恢复，允许降级删除
    """
    op.drop_index("ix_drama_inspector_unrecognized_scan_id", table_name="drama_inspector_unrecognized")
    op.drop_table("drama_inspector_unrecognized")
    op.drop_index("ix_drama_inspector_duplicate_scan_id", table_name="drama_inspector_duplicate")
    op.drop_table("drama_inspector_duplicate")
    op.drop_index("ix_drama_inspector_episode_drama_id", table_name="drama_inspector_episode")
    op.drop_index("ix_drama_inspector_episode_scan_id", table_name="drama_inspector_episode")
    op.drop_table("drama_inspector_episode")
    op.drop_index("ix_drama_inspector_season_drama_id", table_name="drama_inspector_season")
    op.drop_index("ix_drama_inspector_season_scan_id", table_name="drama_inspector_season")
    op.drop_table("drama_inspector_season")
    op.drop_index("ix_drama_inspector_drama_scan_id", table_name="drama_inspector_drama")
    op.drop_table("drama_inspector_drama")
    op.drop_table("drama_inspector_scan")
