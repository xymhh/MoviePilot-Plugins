"""删除网盘整理漏斗队列表 funnel_queue。

3.8.0：漏斗整个删除（订阅/转存链路回旧流水线），队列表不再有任何
读写方；已部署的库里若表存在则删掉，不存在则跳过。

Revision ID: 20261203_01
Revises: 20261121_06
Create Date: 2026-12-03
"""

from alembic import op
import sqlalchemy as sa


revision = "20261203_01"
down_revision = "20261121_06"
branch_labels = None
depends_on = None


def _existing_tables() -> set:
    return set(sa.inspect(op.get_bind()).get_table_names())


def upgrade() -> None:
    if "funnel_queue" in _existing_tables():
        op.drop_table("funnel_queue")


def downgrade() -> None:
    # 漏斗已删，不恢复队列表。
    return None
