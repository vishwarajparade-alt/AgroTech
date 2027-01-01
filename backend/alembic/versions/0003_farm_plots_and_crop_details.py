"""Session 2: Normalized farm_plots, profile land/country metadata, and crop variety/growth-stage fields

Revision ID: 0003_farm_plots_crop_details
Revises: 0002_farmer_profile_allocations
Create Date: 2026-12-29 11:20:00.000000

"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = "0003_farm_plots_crop_details"
down_revision = "0002_farmer_profile_allocations"
branch_labels = None
depends_on = None

_MYSQL_TABLE_KWARGS = {
    "mysql_engine": "InnoDB",
    "mysql_charset": "utf8mb4",
    "mysql_collate": "utf8mb4_unicode_ci",
}


def upgrade() -> None:
    op.create_table(
        "farm_plots",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("user_id", sa.String(length=64), nullable=False),
        sa.Column("plot_name", sa.String(length=100), nullable=False),
        sa.Column("acres", sa.Numeric(precision=10, scale=2), nullable=False),
        sa.Column("soil_type", sa.String(length=80), nullable=True),
        sa.Column("water_availability", sa.String(length=120), nullable=True),
        sa.Column("irrigation_facility", sa.String(length=120), nullable=True),
        sa.Column("water_source", sa.String(length=120), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        **_MYSQL_TABLE_KWARGS,
    )
    op.create_index("ix_farm_plots_user_id", "farm_plots", ["user_id"], unique=False)

    with op.batch_alter_table("farmer_profiles") as batch_op:
        batch_op.add_column(
            sa.Column("country", sa.String(length=80), nullable=False, server_default="India")
        )
        batch_op.add_column(sa.Column("irrigation_facilities", sa.String(length=160), nullable=True))
        batch_op.add_column(sa.Column("water_source", sa.String(length=160), nullable=True))

    with op.batch_alter_table("farm_crop_allocations") as batch_op:
        batch_op.add_column(sa.Column("plot_id", sa.String(length=64), nullable=True))
        batch_op.add_column(sa.Column("variety", sa.String(length=100), nullable=True))
        batch_op.add_column(sa.Column("current_growth_stage", sa.String(length=80), nullable=True))
        batch_op.create_foreign_key(
            "fk_farm_crop_allocations_plot_id",
            "farm_plots",
            ["plot_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch_op.create_index("ix_farm_crop_allocations_plot_id", ["plot_id"], unique=False)


def downgrade() -> None:
    with op.batch_alter_table("farm_crop_allocations") as batch_op:
        batch_op.drop_index("ix_farm_crop_allocations_plot_id")
        batch_op.drop_constraint("fk_farm_crop_allocations_plot_id", type_="foreignkey")
        batch_op.drop_column("current_growth_stage")
        batch_op.drop_column("variety")
        batch_op.drop_column("plot_id")

    with op.batch_alter_table("farmer_profiles") as batch_op:
        batch_op.drop_column("water_source")
        batch_op.drop_column("irrigation_facilities")
        batch_op.drop_column("country")

    op.drop_index("ix_farm_plots_user_id", table_name="farm_plots")
    op.drop_table("farm_plots")
