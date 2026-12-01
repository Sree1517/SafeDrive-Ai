"""CRUD operations for all database models."""

from datetime import datetime
from typing import List, Optional

from sqlalchemy.orm import Session

from app.core.logging_config import get_logger
from app.database.models import Driver, EmergencyContact, Incident, MonitoringLog, SystemConfig

logger = get_logger(__name__)


# ---------------------------------------------------------------------------
# Driver
# ---------------------------------------------------------------------------

def create_driver(db: Session, name: str, license_number: str, phone: Optional[str] = None) -> Driver:
    driver = Driver(name=name, license_number=license_number, phone=phone)
    db.add(driver)
    db.commit()
    db.refresh(driver)
    logger.info("Created driver id=%s name=%r", driver.id, driver.name)
    return driver


def get_driver(db: Session, driver_id: int) -> Optional[Driver]:
    return db.query(Driver).filter(Driver.id == driver_id).first()


def get_driver_by_license(db: Session, license_number: str) -> Optional[Driver]:
    return db.query(Driver).filter(Driver.license_number == license_number).first()


def get_or_create_default_driver(db: Session) -> Driver:
    driver = get_driver_by_license(db, "DEFAULT-DRIVER")
    if driver is None:
        driver = create_driver(
            db,
            name="Active Driver",
            license_number="DEFAULT-DRIVER",
            phone=None,
        )
    return driver


def get_drivers(db: Session, skip: int = 0, limit: int = 100, active_only: bool = False) -> List[Driver]:
    q = db.query(Driver)
    if active_only:
        q = q.filter(Driver.is_active == True)  # noqa: E712
    return q.offset(skip).limit(limit).all()


def update_driver(db: Session, driver_id: int, **kwargs) -> Optional[Driver]:
    driver = get_driver(db, driver_id)
    if driver is None:
        return None
    for key, value in kwargs.items():
        if hasattr(driver, key):
            setattr(driver, key, value)
    db.commit()
    db.refresh(driver)
    logger.info("Updated driver id=%s fields=%s", driver_id, list(kwargs.keys()))
    return driver


def delete_driver(db: Session, driver_id: int) -> bool:
    driver = get_driver(db, driver_id)
    if driver is None:
        return False
    db.delete(driver)
    db.commit()
    logger.info("Deleted driver id=%s", driver_id)
    return True


# ---------------------------------------------------------------------------
# Emergency Contact
# ---------------------------------------------------------------------------

def create_emergency_contact(
    db: Session,
    driver_id: int,
    name: str,
    email: str,
    phone: Optional[str] = None,
    relationship: Optional[str] = None,
) -> EmergencyContact:
    contact = EmergencyContact(
        driver_id=driver_id, name=name, email=email, phone=phone, relationship=relationship
    )
    db.add(contact)
    db.commit()
    db.refresh(contact)
    logger.info("Created emergency contact id=%s for driver_id=%s", contact.id, driver_id)
    return contact


def get_emergency_contacts(db: Session, driver_id: int) -> List[EmergencyContact]:
    return db.query(EmergencyContact).filter(EmergencyContact.driver_id == driver_id).all()


def get_emergency_contact(db: Session, contact_id: int) -> Optional[EmergencyContact]:
    return db.query(EmergencyContact).filter(EmergencyContact.id == contact_id).first()


def update_emergency_contact(db: Session, contact_id: int, **kwargs) -> Optional[EmergencyContact]:
    contact = get_emergency_contact(db, contact_id)
    if contact is None:
        return None
    for key, value in kwargs.items():
        if hasattr(contact, key):
            setattr(contact, key, value)
    db.commit()
    db.refresh(contact)
    logger.info("Updated emergency contact id=%s", contact_id)
    return contact


def delete_emergency_contact(db: Session, contact_id: int) -> bool:
    contact = get_emergency_contact(db, contact_id)
    if contact is None:
        return False
    db.delete(contact)
    db.commit()
    logger.info("Deleted emergency contact id=%s", contact_id)
    return True


# ---------------------------------------------------------------------------
# Incident
# ---------------------------------------------------------------------------

def create_incident(
    db: Session,
    driver_id: int,
    predicted_state: str,
    confidence: Optional[float] = None,
    ear_value: Optional[float] = None,
    mar_value: Optional[float] = None,
    perclos_value: Optional[float] = None,
    head_pitch: Optional[float] = None,
    head_yaw: Optional[float] = None,
    head_roll: Optional[float] = None,
    hardware_command_sent: Optional[str] = None,
    description: Optional[str] = None,
    behaviour_summary: Optional[str] = None,
) -> Incident:
    incident = Incident(
        driver_id=driver_id,
        predicted_state=predicted_state,
        initial_state=predicted_state,
        highest_state=predicted_state,
        status="ACTIVE",
        confidence=confidence,
        ear_value=ear_value,
        mar_value=mar_value,
        perclos_value=perclos_value,
        head_pitch=head_pitch,
        head_yaw=head_yaw,
        head_roll=head_roll,
        hardware_command_sent=hardware_command_sent,
        description=description,
        behaviour_summary=behaviour_summary,
    )
    db.add(incident)
    db.commit()
    db.refresh(incident)
    logger.info(
        "Created incident id=%s state=%r driver=%s",
        incident.id,
        predicted_state,
        driver_id,
    )
    return incident


def get_incidents(
    db: Session,
    driver_id: Optional[int] = None,
    state: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
) -> List[Incident]:
    q = db.query(Incident)
    if driver_id is not None:
        q = q.filter(Incident.driver_id == driver_id)
    if state is not None:
        q = q.filter(Incident.predicted_state == state)
    return q.order_by(Incident.timestamp.desc()).offset(offset).limit(limit).all()


def get_incident(db: Session, incident_id: int) -> Optional[Incident]:
    return db.query(Incident).filter(Incident.id == incident_id).first()


def update_incident_acknowledgement(db: Session, incident_id: int) -> Optional[Incident]:
    incident = get_incident(db, incident_id)
    if incident is None:
        return None
    incident.acknowledged = True
    incident.acknowledged_at = datetime.utcnow()
    db.commit()
    db.refresh(incident)
    logger.info("Acknowledged incident id=%s", incident_id)
    return incident


def update_incident_email(
    db: Session, incident_id: int, email_sent: bool, email_status: str
) -> Optional[Incident]:
    incident = get_incident(db, incident_id)
    if incident is None:
        return None
    incident.email_sent = email_sent
    incident.email_status = email_status
    db.commit()
    db.refresh(incident)
    return incident


def escalate_incident(
    db: Session,
    incident_id: int,
    new_state: str,
    confidence: Optional[float] = None,
    hardware_command_sent: Optional[str] = None,
    behaviour_summary: Optional[str] = None,
) -> Optional[Incident]:
    incident = get_incident(db, incident_id)
    if incident is None:
        return None
    incident.predicted_state = new_state
    incident.highest_state = new_state
    if confidence is not None:
        incident.confidence = confidence
    if hardware_command_sent:
        incident.hardware_command_sent = hardware_command_sent
    if behaviour_summary:
        incident.behaviour_summary = behaviour_summary
    db.commit()
    db.refresh(incident)
    logger.info("Escalated incident id=%s to %s", incident_id, new_state)
    return incident


def resolve_incident(db: Session, incident_id: int) -> Optional[Incident]:
    incident = get_incident(db, incident_id)
    if incident is None:
        return None
    now = datetime.utcnow()
    incident.status = "RECOVERED"
    incident.recovery_timestamp = now
    if incident.timestamp:
        incident.duration_seconds = round(max(0.0, (now - incident.timestamp).total_seconds()), 2)
    db.commit()
    db.refresh(incident)
    logger.info("Resolved incident id=%s (duration=%.1fs)", incident_id, incident.duration_seconds or 0.0)
    return incident


# ---------------------------------------------------------------------------
# System Config
# ---------------------------------------------------------------------------

def get_system_config(db: Session, key: str) -> Optional[str]:
    cfg = db.query(SystemConfig).filter(SystemConfig.key == key).first()
    return cfg.value if cfg else None


def set_system_config(db: Session, key: str, value: str) -> SystemConfig:
    cfg = db.query(SystemConfig).filter(SystemConfig.key == key).first()
    if cfg is None:
        cfg = SystemConfig(key=key, value=value)
        db.add(cfg)
    else:
        cfg.value = value
    db.commit()
    db.refresh(cfg)
    logger.info("System config %r set", key)
    return cfg


# ---------------------------------------------------------------------------
# Monitoring Logs
# ---------------------------------------------------------------------------

def create_monitoring_log(
    db: Session,
    driver_id: Optional[int],
    ml_prediction: str,
    effective_state: str,
    confidence: Optional[float] = None,
    ear: Optional[float] = None,
    mar: Optional[float] = None,
    perclos: Optional[float] = None,
    blink_frequency: Optional[float] = None,
    yawn_frequency: Optional[float] = None,
    head_pitch: Optional[float] = None,
    head_yaw: Optional[float] = None,
    head_roll: Optional[float] = None,
    arduino_command: Optional[str] = None,
    arduino_ack: Optional[str] = None,
    acknowledged_used: bool = False,
    email_status: Optional[str] = None,
    incident_id: Optional[int] = None,
    session_id: Optional[str] = None,
    behaviour_summary: Optional[str] = None,
    camera_status: Optional[str] = None,
    model_status: Optional[str] = None,
) -> MonitoringLog:
    log = MonitoringLog(
        session_id=session_id,
        driver_id=driver_id,
        ml_prediction=ml_prediction,
        effective_state=effective_state,
        confidence=confidence,
        ear=ear,
        mar=mar,
        perclos=perclos,
        blink_frequency=blink_frequency,
        yawn_frequency=yawn_frequency,
        head_pitch=head_pitch,
        head_yaw=head_yaw,
        head_roll=head_roll,
        behaviour_summary=behaviour_summary,
        camera_status=camera_status,
        model_status=model_status,
        arduino_command=arduino_command,
        arduino_ack=arduino_ack,
        acknowledged_used=acknowledged_used,
        email_status=email_status,
        incident_id=incident_id,
    )
    db.add(log)
    db.commit()
    db.refresh(log)
    return log


def get_monitoring_logs(
    db: Session,
    start_date: Optional[datetime] = None,
    end_date: Optional[datetime] = None,
    state: Optional[str] = None,
    incident_only: bool = False,
    skip: int = 0,
    limit: int = 100,
) -> List[MonitoringLog]:
    q = db.query(MonitoringLog)
    if start_date is not None:
        q = q.filter(MonitoringLog.timestamp >= start_date)
    if end_date is not None:
        q = q.filter(MonitoringLog.timestamp <= end_date)
    if state:
        q = q.filter(MonitoringLog.effective_state == state)
    if incident_only:
        q = q.filter(MonitoringLog.incident_id.isnot(None))
    return q.order_by(MonitoringLog.timestamp.desc()).offset(skip).limit(limit).all()
