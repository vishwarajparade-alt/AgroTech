"""Initial AgroTech AI MySQL 8 compatible schema

Revision ID: 0001_initial_agrotech
Revises: 
Create Date: 2026-12-26 15:30:00.000000

"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = "0001_initial_agrotech"
down_revision = None
branch_labels = None
depends_on = None

_MYSQL_TABLE_KWARGS = {
    "mysql_engine": "InnoDB",
    "mysql_charset": "utf8mb4",
    "mysql_collate": "utf8mb4_unicode_ci",
}


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("email", sa.String(length=254), nullable=False),
        sa.Column("mobile", sa.String(length=20), nullable=True),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("verified", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("verified_via", sa.String(length=20), nullable=True),
        sa.Column("registered_at", sa.String(length=32), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("email", name="uq_users_email"),
        sa.UniqueConstraint("mobile", name="uq_users_mobile"),
        **_MYSQL_TABLE_KWARGS,
    )
    op.create_index("ix_users_email", "users", ["email"], unique=False)
    op.create_index("ix_users_mobile", "users", ["mobile"], unique=False)

    op.create_table(
        "farmer_profiles",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.String(length=64), nullable=False),
        sa.Column("farmer_code", sa.String(length=64), nullable=True),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("phone", sa.String(length=32), nullable=True),
        sa.Column("state", sa.String(length=80), nullable=True),
        sa.Column("district", sa.String(length=80), nullable=True),
        sa.Column("taluka", sa.String(length=80), nullable=True),
        sa.Column("village", sa.String(length=120), nullable=True),
        sa.Column("farm_area", sa.String(length=64), nullable=True),
        sa.Column("soil_type", sa.String(length=80), nullable=True),
        sa.Column("water_availability", sa.String(length=120), nullable=True),
        sa.Column("current_crop", sa.String(length=80), nullable=True),
        sa.Column("current_crop_id", sa.String(length=64), nullable=True),
        sa.Column("season", sa.String(length=64), nullable=True),
        sa.Column("language", sa.String(length=32), nullable=False, server_default="English"),
        sa.Column("weather_location", sa.String(length=120), nullable=True),
        sa.Column("total_budget", sa.Float(), nullable=True),
        sa.Column("budget_plan_json", sa.JSON(), nullable=True),
        sa.Column("budget_revisions_json", sa.JSON(), nullable=True),
        sa.Column("seasonal_plan_json", sa.JSON(), nullable=True),
        sa.Column("selected_crop_requirements_json", sa.JSON(), nullable=True),
        sa.Column("crop_recommendation_inputs_json", sa.JSON(), nullable=True),
        sa.Column("active_crop_recommendation_json", sa.JSON(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", name="uq_farmer_profiles_user_id"),
        **_MYSQL_TABLE_KWARGS,
    )
    op.create_index("ix_farmer_profiles_user_id", "farmer_profiles", ["user_id"], unique=False)

    op.create_table(
        "user_preferences",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.String(length=64), nullable=False),
        sa.Column("preferred_language", sa.String(length=32), nullable=False, server_default="English"),
        sa.Column("weather_location", sa.String(length=120), nullable=True),
        sa.Column("preferred_chat_model", sa.String(length=120), nullable=True),
        sa.Column("theme", sa.String(length=20), nullable=False, server_default="light"),
        sa.Column("extra_json", sa.JSON(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", name="uq_user_preferences_user_id"),
        **_MYSQL_TABLE_KWARGS,
    )
    op.create_index("ix_user_preferences_user_id", "user_preferences", ["user_id"], unique=False)

    op.create_table(
        "otp_records",
        sa.Column("challenge_key", sa.String(length=320), nullable=False),
        sa.Column("challenge_id", sa.String(length=64), nullable=False),
        sa.Column("purpose", sa.String(length=32), nullable=False),
        sa.Column("channel", sa.String(length=16), nullable=False),
        sa.Column("target", sa.String(length=254), nullable=False),
        sa.Column("salt", sa.String(length=64), nullable=False),
        sa.Column("otp_hash", sa.String(length=128), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("verified", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("consumed", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at_ts", sa.BigInteger(), nullable=False),
        sa.Column("last_sent_at_ts", sa.BigInteger(), nullable=False),
        sa.Column("expires_at_ts", sa.BigInteger(), nullable=False),
        sa.Column("send_history_json", sa.JSON(), nullable=False),
        sa.PrimaryKeyConstraint("challenge_key"),
        **_MYSQL_TABLE_KWARGS,
    )
    op.create_index("ix_otp_records_challenge_id", "otp_records", ["challenge_id"], unique=False)
    op.create_index("ix_otp_records_expires_at_ts", "otp_records", ["expires_at_ts"], unique=False)
    op.create_index("ix_otp_records_purpose", "otp_records", ["purpose"], unique=False)
    op.create_index("ix_otp_records_target", "otp_records", ["target"], unique=False)

    op.create_table(
        "pending_registrations",
        sa.Column("email", sa.String(length=254), nullable=False),
        sa.Column("mobile", sa.String(length=20), nullable=True),
        sa.Column("payload_json", sa.JSON(), nullable=False),
        sa.Column("created_at_ts", sa.BigInteger(), nullable=False),
        sa.PrimaryKeyConstraint("email"),
        **_MYSQL_TABLE_KWARGS,
    )
    op.create_index("ix_pending_registrations_created_at_ts", "pending_registrations", ["created_at_ts"], unique=False)
    op.create_index("ix_pending_registrations_mobile", "pending_registrations", ["mobile"], unique=False)

    op.create_table(
        "chat_conversations",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("owner_scope", sa.String(length=64), nullable=False),
        sa.Column("user_id", sa.String(length=64), nullable=True),
        sa.Column("title", sa.String(length=120), nullable=False, server_default="New Chat"),
        sa.Column("model", sa.String(length=120), nullable=True),
        sa.Column("language", sa.String(length=32), nullable=False, server_default="auto"),
        sa.Column("created_at_ts", sa.Float(), nullable=False),
        sa.Column("updated_at_ts", sa.Float(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        **_MYSQL_TABLE_KWARGS,
    )
    op.create_index("ix_chat_conv_owner_updated", "chat_conversations", ["owner_scope", "updated_at_ts"], unique=False)
    op.create_index("ix_chat_conversations_owner_scope", "chat_conversations", ["owner_scope"], unique=False)
    op.create_index("ix_chat_conversations_updated_at_ts", "chat_conversations", ["updated_at_ts"], unique=False)
    op.create_index("ix_chat_conversations_user_id", "chat_conversations", ["user_id"], unique=False)

    op.create_table(
        "chat_messages",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("conversation_id", sa.String(length=64), nullable=False),
        sa.Column("role", sa.String(length=20), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("msg_type", sa.String(length=32), nullable=False, server_default="text"),
        sa.Column("source", sa.String(length=64), nullable=True),
        sa.Column("model", sa.String(length=120), nullable=True),
        sa.Column("model_id", sa.String(length=140), nullable=True),
        sa.Column("feedback", sa.String(length=16), nullable=False, server_default="none"),
        sa.Column("metadata_json", sa.JSON(), nullable=True),
        sa.Column("created_at_ts", sa.Float(), nullable=False),
        sa.ForeignKeyConstraint(["conversation_id"], ["chat_conversations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        **_MYSQL_TABLE_KWARGS,
    )
    op.create_index("ix_chat_msg_conv_created", "chat_messages", ["conversation_id", "created_at_ts"], unique=False)
    op.create_index("ix_chat_messages_conversation_id", "chat_messages", ["conversation_id"], unique=False)
    op.create_index("ix_chat_messages_created_at_ts", "chat_messages", ["created_at_ts"], unique=False)

    op.create_table(
        "crop_recommendations",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("user_id", sa.String(length=64), nullable=False),
        sa.Column("farmer_code", sa.String(length=64), nullable=True),
        sa.Column("budget", sa.Float(), nullable=False, server_default="0"),
        sa.Column("farm_details_json", sa.JSON(), nullable=False),
        sa.Column("farmer_selected_crops_json", sa.JSON(), nullable=False),
        sa.Column("ai_alternatives_json", sa.JSON(), nullable=False),
        sa.Column("final_plan_json", sa.JSON(), nullable=False),
        sa.Column("financial_summary_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.String(length=64), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        **_MYSQL_TABLE_KWARGS,
    )
    op.create_index("ix_crop_recommendations_created_at", "crop_recommendations", ["created_at"], unique=False)
    op.create_index("ix_crop_recommendations_user_id", "crop_recommendations", ["user_id"], unique=False)

    op.create_table(
        "farming_records",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("user_id", sa.String(length=64), nullable=False),
        sa.Column("season", sa.String(length=80), nullable=False),
        sa.Column("crop", sa.String(length=80), nullable=False),
        sa.Column("yield_text", sa.String(length=80), nullable=False),
        sa.Column("revenue", sa.String(length=64), nullable=False),
        sa.Column("profit", sa.String(length=64), nullable=False),
        sa.Column("risk", sa.String(length=32), nullable=False),
        sa.Column("score", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("logged_at", sa.String(length=64), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        **_MYSQL_TABLE_KWARGS,
    )
    op.create_index("ix_farming_records_logged_at", "farming_records", ["logged_at"], unique=False)
    op.create_index("ix_farming_records_user_id", "farming_records", ["user_id"], unique=False)

    op.create_table(
        "farm_reports",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("user_id", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=160), nullable=False),
        sa.Column("report_format", sa.String(length=32), nullable=False, server_default="JSON/PDF"),
        sa.Column("source", sa.String(length=64), nullable=False, server_default="AgroTech AI"),
        sa.Column("summary_json", sa.JSON(), nullable=False),
        sa.Column("generated_at", sa.String(length=64), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        **_MYSQL_TABLE_KWARGS,
    )
    op.create_index("ix_farm_reports_generated_at", "farm_reports", ["generated_at"], unique=False)
    op.create_index("ix_farm_reports_user_id", "farm_reports", ["user_id"], unique=False)

    op.create_table(
        "disease_detection_records",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("user_id", sa.String(length=64), nullable=True),
        sa.Column("input_mode", sa.String(length=32), nullable=False, server_default="image"),
        sa.Column("crop", sa.String(length=80), nullable=True),
        sa.Column("disease", sa.String(length=160), nullable=True),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="identified"),
        sa.Column("detected_via", sa.String(length=120), nullable=True),
        sa.Column("result_json", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        **_MYSQL_TABLE_KWARGS,
    )
    op.create_index("ix_disease_detection_records_created_at", "disease_detection_records", ["created_at"], unique=False)
    op.create_index("ix_disease_detection_records_user_id", "disease_detection_records", ["user_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_disease_detection_records_user_id", table_name="disease_detection_records")
    op.drop_index("ix_disease_detection_records_created_at", table_name="disease_detection_records")
    op.drop_table("disease_detection_records")

    op.drop_index("ix_farm_reports_user_id", table_name="farm_reports")
    op.drop_index("ix_farm_reports_generated_at", table_name="farm_reports")
    op.drop_table("farm_reports")

    op.drop_index("ix_farming_records_user_id", table_name="farming_records")
    op.drop_index("ix_farming_records_logged_at", table_name="farming_records")
    op.drop_table("farming_records")

    op.drop_index("ix_crop_recommendations_user_id", table_name="crop_recommendations")
    op.drop_index("ix_crop_recommendations_created_at", table_name="crop_recommendations")
    op.drop_table("crop_recommendations")

    op.drop_index("ix_chat_messages_created_at_ts", table_name="chat_messages")
    op.drop_index("ix_chat_messages_conversation_id", table_name="chat_messages")
    op.drop_index("ix_chat_msg_conv_created", table_name="chat_messages")
    op.drop_table("chat_messages")

    op.drop_index("ix_chat_conversations_user_id", table_name="chat_conversations")
    op.drop_index("ix_chat_conversations_updated_at_ts", table_name="chat_conversations")
    op.drop_index("ix_chat_conversations_owner_scope", table_name="chat_conversations")
    op.drop_index("ix_chat_conv_owner_updated", table_name="chat_conversations")
    op.drop_table("chat_conversations")

    op.drop_index("ix_pending_registrations_mobile", table_name="pending_registrations")
    op.drop_index("ix_pending_registrations_created_at_ts", table_name="pending_registrations")
    op.drop_table("pending_registrations")

    op.drop_index("ix_otp_records_target", table_name="otp_records")
    op.drop_index("ix_otp_records_purpose", table_name="otp_records")
    op.drop_index("ix_otp_records_expires_at_ts", table_name="otp_records")
    op.drop_index("ix_otp_records_challenge_id", table_name="otp_records")
    op.drop_table("otp_records")

    op.drop_index("ix_user_preferences_user_id", table_name="user_preferences")
    op.drop_table("user_preferences")

    op.drop_index("ix_farmer_profiles_user_id", table_name="farmer_profiles")
    op.drop_table("farmer_profiles")

    op.drop_index("ix_users_mobile", table_name="users")
    op.drop_index("ix_users_email", table_name="users")
    op.drop_table("users")
