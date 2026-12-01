"""SQLAlchemy ORM models."""

from datetime import datetime
from sqlalchemy import (
    Column,
    Integer,
    String,
    Float,
    Boolean,
    DateTime,
    ForeignKey,
    Text,
)
from sqlalchemy.orm import relationship as orm_relationship, DeclarativeBase


class Base(DeclarativeBase):
    """Declarative base for all models."""
    pass


class Driver(Base):
    __tablename__ = "drivers"

    id: int = Column(Integer, primary_key=True, index=True, autoincrement=True)
    name: str = Column(String(120), nullable=False)
    license_number: str = Column(String(50), unique=True, nullable=False)
    phone: str = Column(String(20), nullable=True)
    created_at: datetime = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at: datetime = Column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False
    )
    is_active: bool = Column(Boolean, default=True, nullable=False)

    emergency_contacts = orm_relationship(
        "EmergencyContact", back_populates="driver", cascade="all, delete-orphan"
    )
    incidents = orm_relationship(
        "Incident", back_populates="driver", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return f"<Driver id={self.id} name={self.name!r}>"


class EmergencyContact(Base):
    __tablename__ = "emergency_contacts"

    id: int = Column(Integer, primary_key=True, index=True, autoincrement=True)
    driver_id: int = Column(Integer, ForeignKey("drivers.id"), nullable=False)
    name: str = Column(String(120), nullable=False)
    email: str = Column(String(255), nullable=False)
    phone: str = Column(String(20), nullable=True)
    relationship: str = Column(String(60), nullable=True)
    created_at: datetime = Column(DateTime, default=datetime.utcnow, nullable=False)

    driver = orm_relationship("Driver", back_populates="emergency_contacts")

    def __repr__(self) -> str:
        return f"<EmergencyContact id={self.id} name={self.name!r}>"


class Incident(Base):
    __tablename__ = "incidents"

    id: int = Column(Integer, primary_key=True, index=True, autoincrement=True)
    driver_id: int = Column(Integer, ForeignKey("drivers.id"), nullable=False)
    timestamp: datetime = Column(DateTime, default=datetime.utcnow, nullable=False)
    predicted_state: str = Column(String(50), nullable=False)
    confidence: float = Column(Float, nullable=True)

    # Feature snapshot
    ear_value: float = Column(Float, nullable=True)
    mar_value: float = Column(Float, nullable=True)
    perclos_value: float = Column(Float, nullable=True)
    head_pitch: float = Column(Float, nullable=True)
    head_yaw: float = Column(Float, nullable=True)
    head_roll: float = Column(Float, nullable=True)

    # Response tracking & lifecycle
    initial_state: str = Column(String(50), nullable=True)
    highest_state: str = Column(String(50), nullable=True)
    status: str = Column(String(30), default="ACTIVE", nullable=False)
    recovery_timestamp: datetime = Column(DateTime, nullable=True)
    duration_seconds: float = Column(Float, nullable=True)
    behaviour_summary: str = Column(Text, nullable=True)

    acknowledged: bool = Column(Boolean, default=False, nullable=False)
    acknowledged_at: datetime = Column(DateTime, nullable=True)
    hardware_command_sent: str = Column(String(50), nullable=True)
    email_sent: bool = Column(Boolean, default=False, nullable=False)
    email_status: str = Column(String(255), nullable=True)
    description: str = Column(Text, nullable=True)

    driver = orm_relationship("Driver", back_populates="incidents")

    def __repr__(self) -> str:
        return f"<Incident id={self.id} state={self.predicted_state!r}>"


class SystemConfig(Base):
    __tablename__ = "system_config"

    id: int = Column(Integer, primary_key=True, index=True, autoincrement=True)
    key: str = Column(String(120), unique=True, nullable=False, index=True)
    value: str = Column(Text, nullable=True)
    updated_at: datetime = Column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False
    )

    def __repr__(self) -> str:
        return f"<SystemConfig key={self.key!r}>"


class MonitoringLog(Base):
    __tablename__ = "monitoring_logs"

    id: int = Column(Integer, primary_key=True, index=True, autoincrement=True)
    timestamp: datetime = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)
    session_id: str = Column(String(64), nullable=True, index=True)
    driver_id: int = Column(Integer, ForeignKey("drivers.id"), nullable=True)

    # Facial feature measurements
    ear: float = Column(Float, nullable=True)
    mar: float = Column(Float, nullable=True)
    perclos: float = Column(Float, nullable=True)
    blink_frequency: float = Column(Float, nullable=True)
    yawn_frequency: float = Column(Float, nullable=True)
    head_pitch: float = Column(Float, nullable=True)
    head_yaw: float = Column(Float, nullable=True)
    head_roll: float = Column(Float, nullable=True)

    # AI & system decision
    ml_prediction: str = Column(String(50), nullable=False)
    effective_state: str = Column(String(50), nullable=False, index=True)
    confidence: float = Column(Float, nullable=True)

    # Hardware, acknowledgement, availability & email tracking
    behaviour_summary: str = Column(Text, nullable=True)
    camera_status: str = Column(String(50), nullable=True)
    model_status: str = Column(String(50), nullable=True)
    arduino_command: str = Column(String(50), nullable=True)
    arduino_ack: str = Column(String(100), nullable=True)
    acknowledged_used: bool = Column(Boolean, default=False, nullable=False)
    email_status: str = Column(String(255), nullable=True)
    incident_id: int = Column(Integer, nullable=True)

    def __repr__(self) -> str:
        return f"<MonitoringLog id={self.id} state={self.effective_state!r}>"
