from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    JSON,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import Uuid

from app.db.base import Base
from app.models.auth import TimestampMixin


JSON_DOCUMENT = JSONB().with_variant(JSON(), "sqlite")


class HomeSite(TimestampMixin, Base):
    __tablename__ = "home_sites"
    __table_args__ = (
        CheckConstraint("status IN ('active', 'inactive', 'archived')", name="valid_status"),
        {"schema": "smart_home"},
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    owner_user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("auth.users.id", ondelete="SET NULL")
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    timezone_name: Mapped[str] = mapped_column(String(80), nullable=False, default="UTC", server_default="UTC")
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active", server_default="active")


class HomeMember(Base):
    __tablename__ = "home_members"
    __table_args__ = (
        UniqueConstraint("site_id", "user_id", name="uq_home_members_site_user"),
        CheckConstraint("status IN ('active', 'invited', 'suspended')", name="valid_status"),
        CheckConstraint("role_module = 'smart_home'", name="smart_home_role_module"),
        ForeignKeyConstraint(
            ["role_id", "role_module"],
            ["auth.roles.id", "auth.roles.module"],
            ondelete="RESTRICT",
            name="fk_home_members_role_module",
        ),
        Index("ix_home_members_user_status", "user_id", "status"),
        {"schema": "smart_home"},
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    site_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("smart_home.home_sites.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("auth.users.id", ondelete="CASCADE"), nullable=False
    )
    role_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    role_module: Mapped[str] = mapped_column(String(30), nullable=False, default="smart_home", server_default="smart_home")
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active", server_default="active")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class Device(TimestampMixin, Base):
    __tablename__ = "devices"
    __table_args__ = (
        CheckConstraint(
            "status IN ('provisioning', 'online', 'offline', 'disabled', 'error')",
            name="valid_status",
        ),
        Index("ix_devices_site_status", "site_id", "status"),
        {"schema": "smart_home"},
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    site_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("smart_home.home_sites.id", ondelete="CASCADE"), nullable=False
    )
    hardware_id: Mapped[str] = mapped_column(String(160), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    device_type: Mapped[str] = mapped_column(String(80), nullable=False)
    firmware_version: Mapped[str | None] = mapped_column(String(80))
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="provisioning", server_default="provisioning"
    )
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class DeviceSetting(TimestampMixin, Base):
    __tablename__ = "device_settings"
    __table_args__ = (
        UniqueConstraint("device_id", "setting_key", name="uq_device_settings_device_key"),
        CheckConstraint("status IN ('active', 'inactive')", name="valid_status"),
        {"schema": "smart_home"},
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    device_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("smart_home.devices.id", ondelete="CASCADE"), nullable=False
    )
    setting_key: Mapped[str] = mapped_column(String(120), nullable=False)
    setting_value: Mapped[dict[str, Any]] = mapped_column(JSON_DOCUMENT, nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active", server_default="active")


class SensorReading(Base):
    __tablename__ = "sensor_readings"
    __table_args__ = (
        UniqueConstraint(
            "device_id", "sensor_key", "source_reading_id", name="uq_sensor_readings_source"
        ),
        CheckConstraint("quality IN ('valid', 'suspect', 'invalid')", name="valid_quality"),
        Index("ix_sensor_readings_device_recorded", "device_id", "recorded_at"),
        Index("ix_sensor_readings_sensor_recorded", "sensor_key", "recorded_at"),
        {"schema": "smart_home"},
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    device_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("smart_home.devices.id", ondelete="CASCADE"), nullable=False
    )
    sensor_key: Mapped[str] = mapped_column(String(120), nullable=False)
    source_reading_id: Mapped[str | None] = mapped_column(String(160))
    value: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    unit: Mapped[str | None] = mapped_column(String(32))
    quality: Mapped[str] = mapped_column(String(16), nullable=False, default="valid", server_default="valid")
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class AutomationRule(TimestampMixin, Base):
    __tablename__ = "automation_rules"
    __table_args__ = (
        UniqueConstraint("site_id", "name", name="uq_automation_rules_site_name"),
        CheckConstraint("status IN ('active', 'inactive', 'archived')", name="valid_status"),
        Index("ix_automation_rules_site_status_enabled", "site_id", "status", "is_enabled"),
        {"schema": "smart_home"},
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    site_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("smart_home.home_sites.id", ondelete="CASCADE"), nullable=False
    )
    created_by_user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("auth.users.id", ondelete="SET NULL")
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    trigger_definition: Mapped[dict[str, Any]] = mapped_column(JSON_DOCUMENT, nullable=False)
    actions_definition: Mapped[list[dict[str, Any]]] = mapped_column(JSON_DOCUMENT, nullable=False)
    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="active", server_default="active")


class DeviceEvent(Base):
    __tablename__ = "device_events"
    __table_args__ = (
        UniqueConstraint("device_id", "source_event_id", name="uq_device_events_source"),
        Index("ix_device_events_device_created", "device_id", "created_at"),
        Index("ix_device_events_type_created", "event_type", "created_at"),
        {"schema": "audit"},
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    device_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("smart_home.devices.id", ondelete="RESTRICT"), nullable=False
    )
    source_event_id: Mapped[str | None] = mapped_column(String(160))
    event_type: Mapped[str] = mapped_column(String(120), nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON_DOCUMENT, nullable=False, default=dict)
    occurred_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
