"""Session 1: Structured farm profile location/acreage fields and farm_crop_allocations table

Revision ID: 0002_farmer_profile_allocations
Revises: 0001_initial_agrotech
Create Date: 2026-12-29 04:55:00.000000

"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = "0002_farmer_profile_allocations"
down_revision = "0001_initial_agrotech"
branch_labels = None
depends_on = None

_MYSQL_TABLE_KWARGS = {
    "mysql_engine": "InnoDB",
    "mysql_charset": "utf8mb4",
    "mysql_collate": "utf8mb4_unicode_ci",
}


def upgrade() -> None:
    with op.batch_alter_table("farmer_profiles") as batch_op:
        batch_op.add_column(sa.Column("total_farm_acres", sa.Numeric(precision=10, scale=2), nullable=True))
        batch_op.add_column(sa.Column("latitude", sa.Numeric(precision=9, scale=6), nullable=True))
        batch_op.add_column(sa.Column("longitude", sa.Numeric(precision=9, scale=6), nullable=True))
        batch_op.add_column(
            sa.Column(
                "location_permission_status",
                sa.String(length=32),
                nullable=False,
                server_default="unknown",
            )
        )
        batch_op.add_column(
            sa.Column(
                "location_source",
                sa.String(length=16),
                nullable=False,
                server_default="manual",
            )
        )

    op.create_table(
        "farm_crop_allocations",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("user_id", sa.String(length=64), nullable=False),
        sa.Column("crop_id", sa.String(length=64), nullable=True),
        sa.Column("crop_name", sa.String(length=100), nullable=False),
        sa.Column("allocated_acres", sa.Numeric(precision=10, scale=2), nullable=False),
        sa.Column("season", sa.String(length=64), nullable=True),
        sa.Column("planting_date", sa.Date(), nullable=True),
        sa.Column("crop_status", sa.String(length=32), nullable=False, server_default="planned"),
        sa.Column("irrigation_info", sa.String(length=160), nullable=True),
        sa.Column("soil_notes", sa.Text(), nullable=True),
        sa.Column("confirmed", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        **_MYSQL_TABLE_KWARGS,
    )
    op.create_index("ix_farm_crop_allocations_user_id", "farm_crop_allocations", ["user_id"], unique=False)
    op.create_index("ix_farm_crop_allocations_crop_id", "farm_crop_allocations", ["crop_id"], unique=False)
    op.create_index("ix_farm_crop_allocations_crop_status", "farm_crop_allocations", ["crop_status"], unique=False)
    op.create_index("ix_farm_crop_alloc_user_status", "farm_crop_allocations", ["user_id", "crop_status"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_farm_crop_alloc_user_status", table_name="farm_crop_allocations")
    op.drop_index("ix_farm_crop_allocations_crop_status", table_name="farm_crop_allocations")
    op.drop_index("ix_farm_crop_allocations_crop_id", table_name="farm_crop_allocations")
    op.drop_index("ix_farm_crop_allocations_user_id", table_name="farm_crop_allocations")
    op.drop_table("farm_crop_allocations")

    with op.batch_alter_table("farmer_profiles") as batch_op:
        batch_op.drop_column("location_source")
        batch_op.drop_column("location_permission_status")
        batch_op.drop_column("longitude")
        batch_op.drop_column("latitude")
        batch_op.drop_column("total_farm_acres")
