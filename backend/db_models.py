"""
AgroTech AI — SQLAlchemy 2.0 ORM Models (MySQL 8 Compatible)

All indexed string columns define explicit lengths so MySQL 8 DDL + Alembic migrations
compile cleanly with utf8mb4, foreign keys, cascade deletes, and unique constraints.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any, Dict, Optional

from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class UserModel(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    email: Mapped[str] = mapped_column(String(254), unique=True, index=True, nullable=False)
    mobile: Mapped[Optional[str]] = mapped_column(String(20), unique=True, index=True, nullable=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    verified: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    verified_via: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    registered_at: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)

    profile: Mapped[Optional["FarmerProfileModel"]] = relationship(
        back_populates="user", uselist=False, cascade="all, delete-orphan"
    )
    preferences: Mapped[Optional["UserPreferenceModel"]] = relationship(
        back_populates="user", uselist=False, cascade="all, delete-orphan"
    )
    crop_recommendations: Mapped[list["CropRecommendationModel"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    farming_records: Mapped[list["FarmingRecordModel"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    farm_reports: Mapped[list["FarmReportModel"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    chat_conversations: Mapped[list["ChatConversationModel"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    disease_records: Mapped[list["DiseaseDetectionRecordModel"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    crop_allocations: Mapped[list["FarmCropAllocationModel"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    farm_plots: Mapped[list["FarmPlotModel"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )


class FarmerProfileModel(Base):
    __tablename__ = "farmer_profiles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("users.id", ondelete="CASCADE"), unique=True, index=True, nullable=False
    )
    farmer_code: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    phone: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    state: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    district: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    taluka: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    village: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    country: Mapped[str] = mapped_column(String(80), default="India", nullable=False)
    farm_area: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    total_farm_acres: Mapped[Optional[Decimal]] = mapped_column(Numeric(10, 2), nullable=True)
    latitude: Mapped[Optional[Decimal]] = mapped_column(Numeric(9, 6), nullable=True)
    longitude: Mapped[Optional[Decimal]] = mapped_column(Numeric(9, 6), nullable=True)
    location_permission_status: Mapped[str] = mapped_column(String(32), default="unknown", nullable=False)
    location_source: Mapped[str] = mapped_column(String(16), default="manual", nullable=False)
    soil_type: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    water_availability: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    irrigation_facilities: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    water_source: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    current_crop: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    current_crop_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    season: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    language: Mapped[str] = mapped_column(String(32), default="English", nullable=False)
    weather_location: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    total_budget: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    budget_plan_json: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSON, nullable=True)
    budget_revisions_json: Mapped[Optional[list[Dict[str, Any]]]] = mapped_column(JSON, nullable=True)
    seasonal_plan_json: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSON, nullable=True)
    selected_crop_requirements_json: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSON, nullable=True)
    crop_recommendation_inputs_json: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSON, nullable=True)
    active_crop_recommendation_json: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSON, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)

    user: Mapped["UserModel"] = relationship(back_populates="profile")


class UserPreferenceModel(Base):
    __tablename__ = "user_preferences"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("users.id", ondelete="CASCADE"), unique=True, index=True, nullable=False
    )
    preferred_language: Mapped[str] = mapped_column(String(32), default="English", nullable=False)
    weather_location: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    preferred_chat_model: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    theme: Mapped[str] = mapped_column(String(20), default="light", nullable=False)
    extra_json: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSON, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)

    user: Mapped["UserModel"] = relationship(back_populates="preferences")


class OtpRecordModel(Base):
    __tablename__ = "otp_records"

    challenge_key: Mapped[str] = mapped_column(String(320), primary_key=True)
    challenge_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    purpose: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    channel: Mapped[str] = mapped_column(String(16), nullable=False)
    target: Mapped[str] = mapped_column(String(254), index=True, nullable=False)
    salt: Mapped[str] = mapped_column(String(64), nullable=False)
    otp_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    consumed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at_ts: Mapped[int] = mapped_column(BigInteger, nullable=False)
    last_sent_at_ts: Mapped[int] = mapped_column(BigInteger, nullable=False)
    expires_at_ts: Mapped[int] = mapped_column(BigInteger, index=True, nullable=False)
    send_history_json: Mapped[list[int]] = mapped_column(JSON, default=list, nullable=False)


class PendingRegistrationModel(Base):
    __tablename__ = "pending_registrations"

    email: Mapped[str] = mapped_column(String(254), primary_key=True)
    mobile: Mapped[Optional[str]] = mapped_column(String(20), index=True, nullable=True)
    payload_json: Mapped[Dict[str, Any]] = mapped_column(JSON, nullable=False)
    created_at_ts: Mapped[int] = mapped_column(BigInteger, index=True, nullable=False)


class ChatConversationModel(Base):
    __tablename__ = "chat_conversations"
    __table_args__ = (
        Index("ix_chat_conv_owner_updated", "owner_scope", "updated_at_ts"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    owner_scope: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    user_id: Mapped[Optional[str]] = mapped_column(
        String(64), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=True
    )
    title: Mapped[str] = mapped_column(String(120), default="New Chat", nullable=False)
    model: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    language: Mapped[str] = mapped_column(String(32), default="auto", nullable=False)
    created_at_ts: Mapped[float] = mapped_column(Float, nullable=False)
    updated_at_ts: Mapped[float] = mapped_column(Float, index=True, nullable=False)

    user: Mapped[Optional["UserModel"]] = relationship(back_populates="chat_conversations")
    messages: Mapped[list["ChatMessageModel"]] = relationship(
        back_populates="conversation",
        cascade="all, delete-orphan",
        order_by="ChatMessageModel.created_at_ts",
    )


class ChatMessageModel(Base):
    __tablename__ = "chat_messages"
    __table_args__ = (
        Index("ix_chat_msg_conv_created", "conversation_id", "created_at_ts"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    conversation_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("chat_conversations.id", ondelete="CASCADE"), index=True, nullable=False
    )
    role: Mapped[str] = mapped_column(String(20), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    msg_type: Mapped[str] = mapped_column(String(32), default="text", nullable=False)
    source: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    model: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    model_id: Mapped[Optional[str]] = mapped_column(String(140), nullable=True)
    feedback: Mapped[str] = mapped_column(String(16), default="none", nullable=False)
    metadata_json: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSON, nullable=True)
    created_at_ts: Mapped[float] = mapped_column(Float, index=True, nullable=False)

    conversation: Mapped["ChatConversationModel"] = relationship(back_populates="messages")


class CropRecommendationModel(Base):
    __tablename__ = "crop_recommendations"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    farmer_code: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    budget: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    farm_details_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    farmer_selected_crops_json: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    ai_alternatives_json: Mapped[list[Dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    final_plan_json: Mapped[list[Dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    financial_summary_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[str] = mapped_column(String(64), index=True, nullable=False)

    user: Mapped["UserModel"] = relationship(back_populates="crop_recommendations")


class FarmingRecordModel(Base):
    __tablename__ = "farming_records"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    season: Mapped[str] = mapped_column(String(80), nullable=False)
    crop: Mapped[str] = mapped_column(String(80), nullable=False)
    yield_text: Mapped[str] = mapped_column(String(80), nullable=False)
    revenue: Mapped[str] = mapped_column(String(64), nullable=False)
    profit: Mapped[str] = mapped_column(String(64), nullable=False)
    risk: Mapped[str] = mapped_column(String(32), nullable=False)
    score: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    logged_at: Mapped[str] = mapped_column(String(64), index=True, nullable=False)

    user: Mapped["UserModel"] = relationship(back_populates="farming_records")


class FarmReportModel(Base):
    __tablename__ = "farm_reports"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    report_format: Mapped[str] = mapped_column(String(32), default="JSON/PDF", nullable=False)
    source: Mapped[str] = mapped_column(String(64), default="AgroTech AI", nullable=False)
    summary_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    generated_at: Mapped[str] = mapped_column(String(64), index=True, nullable=False)

    user: Mapped["UserModel"] = relationship(back_populates="farm_reports")


class DiseaseDetectionRecordModel(Base):
    __tablename__ = "disease_detection_records"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[Optional[str]] = mapped_column(
        String(64), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=True
    )
    input_mode: Mapped[str] = mapped_column(String(32), default="image", nullable=False)
    crop: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    disease: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    confidence: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="identified", nullable=False)
    detected_via: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    result_json: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, index=True, nullable=False)

    user: Mapped[Optional["UserModel"]] = relationship(back_populates="disease_records")


class FarmPlotModel(Base):
    __tablename__ = "farm_plots"
    __table_args__ = {
        "mysql_engine": "InnoDB",
        "mysql_charset": "utf8mb4",
        "mysql_collate": "utf8mb4_unicode_ci",
    }

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    plot_name: Mapped[str] = mapped_column(String(100), nullable=False)
    acres: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    soil_type: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    water_availability: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    irrigation_facility: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    water_source: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)

    user: Mapped["UserModel"] = relationship(back_populates="farm_plots")
    allocations: Mapped[list["FarmCropAllocationModel"]] = relationship(back_populates="plot")


class FarmCropAllocationModel(Base):
    __tablename__ = "farm_crop_allocations"
    __table_args__ = (
        Index("ix_farm_crop_alloc_user_status", "user_id", "crop_status"),
        {
            "mysql_engine": "InnoDB",
            "mysql_charset": "utf8mb4",
            "mysql_collate": "utf8mb4_unicode_ci",
        },
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    plot_id: Mapped[Optional[str]] = mapped_column(
        String(64), ForeignKey("farm_plots.id", ondelete="SET NULL"), index=True, nullable=True
    )
    crop_id: Mapped[Optional[str]] = mapped_column(String(64), index=True, nullable=True)
    crop_name: Mapped[str] = mapped_column(String(100), nullable=False)
    variety: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    allocated_acres: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    season: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    planting_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    current_growth_stage: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    crop_status: Mapped[str] = mapped_column(String(32), default="planned", index=True, nullable=False)
    irrigation_info: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    soil_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    confirmed: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)

    user: Mapped["UserModel"] = relationship(back_populates="crop_allocations")
    plot: Mapped[Optional["FarmPlotModel"]] = relationship(back_populates="allocations")
