"""FastAPI REST and WebSocket routes."""

import re
import logging
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from app.database.database import get_db
from app.database import crud

logger = logging.getLogger(__name__)

router = APIRouter()

# ---------------------------------------------------------------------------
# Pydantic schemas
# ---------------------------------------------------------------------------

class DriverCreate(BaseModel):
    name: str
    license_number: str
    phone: Optional[str] = None

class DriverUpdate(BaseModel):
    name: Optional[str] = None
    license_number: Optional[str] = None
    phone: Optional[str] = None
    is_active: Optional[bool] = None

class ContactCreate(BaseModel):
    name: str
    email: str
    phone: Optional[str] = None
    relationship: Optional[str] = None

    @field_validator("email")
    @classmethod
    def validate_email(cls, v: str) -> str:
        pattern = r"^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$"
        if not re.match(pattern, v):
            raise ValueError("Invalid email address")
        return v

class ContactUpdate(BaseModel):
    name: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    relationship: Optional[str] = None

    @field_validator("email")
    @classmethod
    def validate_email(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        pattern = r"^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$"
        if not re.match(pattern, v):
            raise ValueError("Invalid email address")
        return v

class MonitoringStart(BaseModel):
    driver_id: Optional[int] = None
    webcam_index: int = 0
    emergency_email: Optional[str] = None

class TestEmailRequest(BaseModel):
    recipient: str

class EmailConfigRequest(BaseModel):
    smtp_host: str = "smtp.gmail.com"
    smtp_port: int = 587
    smtp_user: str
    smtp_password: str
    smtp_from: Optional[str] = None

class HardwareCommandRequest(BaseModel):
    command: str

# ---------------------------------------------------------------------------
# Helpers – serialise ORM objects
# ---------------------------------------------------------------------------

def _driver_to_dict(d) -> dict:
    return {
        "id": d.id,
        "name": d.name,
        "license_number": d.license_number,
        "phone": d.phone,
        "is_active": d.is_active,
        "created_at": d.created_at.isoformat() if d.created_at else None,
        "updated_at": d.updated_at.isoformat() if d.updated_at else None,
    }

def _contact_to_dict(c) -> dict:
    return {
        "id": c.id,
        "driver_id": c.driver_id,
        "name": c.name,
        "email": c.email,
        "phone": c.phone,
        "relationship": c.relationship,
        "created_at": c.created_at.isoformat() if c.created_at else None,
    }

def _incident_to_dict(i) -> dict:
    return {
        "id": i.id,
        "driver_id": i.driver_id,
        "timestamp": i.timestamp.isoformat() if i.timestamp else None,
        "predicted_state": i.predicted_state,
        "initial_state": i.initial_state or i.predicted_state,
        "highest_state": i.highest_state or i.predicted_state,
        "status": i.status or "ACTIVE",
        "recovery_timestamp": i.recovery_timestamp.isoformat() if i.recovery_timestamp else None,
        "duration_seconds": i.duration_seconds,
        "behaviour_summary": i.behaviour_summary,
        "confidence": i.confidence,
        "ear_value": i.ear_value,
        "mar_value": i.mar_value,
        "perclos_value": i.perclos_value,
        "head_pitch": i.head_pitch,
        "head_yaw": i.head_yaw,
        "head_roll": i.head_roll,
        "acknowledged": i.acknowledged,
        "acknowledged_at": i.acknowledged_at.isoformat() if i.acknowledged_at else None,
        "hardware_command_sent": i.hardware_command_sent,
        "email_sent": i.email_sent,
        "email_status": i.email_status,
        "description": i.description,
    }

# ---------------------------------------------------------------------------
# Health
# ---------------------------------------------------------------------------

@router.get("/api/health")
async def health():
    return {"status": "ok", "service": "SafeDrive AI Backend"}

# ---------------------------------------------------------------------------
# Drivers
# ---------------------------------------------------------------------------

@router.post("/api/drivers")
def create_driver(body: DriverCreate, db: Session = Depends(get_db)):
    driver = crud.create_driver(db, body.name, body.license_number, body.phone)
    return _driver_to_dict(driver)

@router.get("/api/drivers")
def list_drivers(db: Session = Depends(get_db)):
    drivers = crud.get_drivers(db)
    return [_driver_to_dict(d) for d in drivers]

@router.get("/api/drivers/{driver_id}")
def get_driver(driver_id: int, db: Session = Depends(get_db)):
    driver = crud.get_driver(db, driver_id)
    if not driver:
        raise HTTPException(status_code=404, detail="Driver not found")
    return _driver_to_dict(driver)

@router.put("/api/drivers/{driver_id}")
def update_driver(driver_id: int, body: DriverUpdate, db: Session = Depends(get_db)):
    updates = body.model_dump(exclude_none=True)
    if not updates:
        raise HTTPException(status_code=400, detail="No fields to update")
    driver = crud.update_driver(db, driver_id, **updates)
    if not driver:
        raise HTTPException(status_code=404, detail="Driver not found")
    return _driver_to_dict(driver)

@router.delete("/api/drivers/{driver_id}")
def delete_driver(driver_id: int, db: Session = Depends(get_db)):
    ok = crud.delete_driver(db, driver_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Driver not found")
    return {"success": True, "message": "Driver deleted"}

# ---------------------------------------------------------------------------
# Emergency contacts
# ---------------------------------------------------------------------------

@router.post("/api/drivers/{driver_id}/contacts")
def create_contact(driver_id: int, body: ContactCreate, db: Session = Depends(get_db)):
    driver = crud.get_driver(db, driver_id)
    if not driver:
        raise HTTPException(status_code=404, detail="Driver not found")
    contact = crud.create_emergency_contact(
        db, driver_id, body.name, body.email, body.phone, body.relationship
    )
    return _contact_to_dict(contact)

@router.get("/api/drivers/{driver_id}/contacts")
def list_contacts(driver_id: int, db: Session = Depends(get_db)):
    contacts = crud.get_emergency_contacts(db, driver_id)
    return [_contact_to_dict(c) for c in contacts]

@router.put("/api/contacts/{contact_id}")
def update_contact(contact_id: int, body: ContactUpdate, db: Session = Depends(get_db)):
    updates = body.model_dump(exclude_none=True)
    if not updates:
        raise HTTPException(status_code=400, detail="No fields to update")
    contact = crud.update_emergency_contact(db, contact_id, **updates)
    if not contact:
        raise HTTPException(status_code=404, detail="Contact not found")
    return _contact_to_dict(contact)

@router.delete("/api/contacts/{contact_id}")
def delete_contact(contact_id: int, db: Session = Depends(get_db)):
    ok = crud.delete_emergency_contact(db, contact_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Contact not found")
    return {"success": True, "message": "Contact deleted"}

# ---------------------------------------------------------------------------
# Monitoring
# ---------------------------------------------------------------------------

@router.post("/api/monitoring/start")
async def start_monitoring(body: MonitoringStart):
    from app.main import monitoring_service  # avoid circular import
    result = await monitoring_service.start_monitoring(
        body.driver_id,
        body.webcam_index,
        emergency_email=body.emergency_email,
    )
    if not result["success"]:
        raise HTTPException(status_code=400, detail=result["message"])
    return result

@router.post("/api/monitoring/stop")
async def stop_monitoring():
    from app.main import monitoring_service
    result = await monitoring_service.stop_monitoring()
    return result

@router.get("/api/monitoring/status")
async def monitoring_status():
    from app.main import monitoring_service
    return monitoring_service.get_status_dict()

@router.post("/api/monitoring/acknowledge")
async def acknowledge_alert():
    from app.main import monitoring_service
    result = await monitoring_service.acknowledge()
    if not result["success"]:
        raise HTTPException(status_code=400, detail=result["message"])
    return result

# ---------------------------------------------------------------------------
# Incidents
# ---------------------------------------------------------------------------

@router.get("/api/incidents")
def list_incidents(
    driver_id: Optional[int] = None,
    state: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
    db: Session = Depends(get_db),
):
    incidents = crud.get_incidents(db, driver_id=driver_id, state=state, limit=limit, offset=offset)
    return [_incident_to_dict(i) for i in incidents]

@router.get("/api/incidents/{incident_id}")
def get_incident(incident_id: int, db: Session = Depends(get_db)):
    incident = crud.get_incident(db, incident_id)
    if not incident:
        raise HTTPException(status_code=404, detail="Incident not found")
    return _incident_to_dict(incident)

# ---------------------------------------------------------------------------
# Hardware
# ---------------------------------------------------------------------------

@router.get("/api/hardware/status")
async def hardware_status():
    from app.main import monitoring_service
    return monitoring_service.serial_manager.get_status_dict()

@router.get("/api/hardware/ports")
async def hardware_ports():
    from app.hardware.serial_manager import ArduinoSerialManager
    return {"ports": ArduinoSerialManager.list_ports()}

class HardwareConnectRequest(BaseModel):
    port: str
    baud: int = 9600

@router.post("/api/hardware/connect")
async def hardware_connect(body: HardwareConnectRequest):
    from app.main import monitoring_service
    sm = monitoring_service.serial_manager
    if sm.is_connected:
        sm.disconnect()
    ok = sm.connect(body.port, body.baud)
    return {"success": ok, "status": sm.get_status_dict()}

@router.post("/api/hardware/disconnect")
async def hardware_disconnect():
    from app.main import monitoring_service
    sm = monitoring_service.serial_manager
    sm.disconnect()
    return {"success": True, "status": sm.get_status_dict()}

@router.post("/api/hardware/test")
async def test_hardware():
    import asyncio
    from app.main import monitoring_service
    sm = monitoring_service.serial_manager
    if not sm.is_connected:
        return {"success": False, "message": "ARDUINO DISCONNECTED", "status": sm.get_status_dict()}
    ack = await asyncio.to_thread(sm.send_command, "PING")
    return {"success": ack is not None, "message": ack or "No ACK received", "status": sm.get_status_dict()}

@router.post("/api/hardware/command")
async def send_hardware_command(body: HardwareCommandRequest):
    import asyncio
    from app.main import monitoring_service
    sm = monitoring_service.serial_manager
    if body.command not in sm.VALID_COMMANDS:
        raise HTTPException(status_code=400, detail=f"Invalid command: {body.command}")
    if not sm.is_connected:
        return {"success": False, "message": "ARDUINO DISCONNECTED", "status": sm.get_status_dict()}
    if body.command != "PING":
        sm._manual_override = True
    ack = await asyncio.to_thread(sm.send_command, body.command)
    return {"success": ack is not None, "message": ack or "No ACK received", "status": sm.get_status_dict()}

@router.post("/api/hardware/restore-ai")
async def restore_ai_hardware_control():
    from app.main import monitoring_service
    sm = monitoring_service.serial_manager
    sm._manual_override = False
    if monitoring_service.is_monitoring:
        st = monitoring_service.state_machine.get_state()
        st_str = st.value if hasattr(st, "value") else str(st)
        monitoring_service._sync_hardware_state(st_str, force=True)
    return {"success": True, "message": "AI hardware control restored", "status": sm.get_status_dict()}

# ---------------------------------------------------------------------------
# System health
# ---------------------------------------------------------------------------

@router.get("/api/system/health")
async def system_health():
    from app.main import monitoring_service
    ms = monitoring_service
    return {
        "webcam": "RUNNING" if ms.webcam.is_running else "CAMERA UNAVAILABLE",
        "ai_model": ms.inference_engine.status.value,
        "backend": "RUNNING",
        "database": "CONNECTED",
        "arduino": ms.serial_manager.status,
        "email": ms.email_service.status,
        "monitoring": ms.is_monitoring,
    }

# ---------------------------------------------------------------------------
# Monitoring Logs & CSV Export
# ---------------------------------------------------------------------------

def _log_to_dict(l) -> dict:
    return {
        "id": l.id,
        "timestamp": l.timestamp.isoformat() if l.timestamp else None,
        "session_id": l.session_id,
        "driver_id": l.driver_id,
        "ear": l.ear,
        "mar": l.mar,
        "perclos": l.perclos,
        "blink_frequency": l.blink_frequency,
        "yawn_frequency": l.yawn_frequency,
        "head_pitch": l.head_pitch,
        "head_yaw": l.head_yaw,
        "head_roll": l.head_roll,
        "ml_prediction": l.ml_prediction,
        "effective_state": l.effective_state,
        "confidence": l.confidence,
        "behaviour_summary": l.behaviour_summary,
        "camera_status": l.camera_status,
        "model_status": l.model_status,
        "arduino_command": l.arduino_command,
        "arduino_ack": l.arduino_ack,
        "acknowledged_used": l.acknowledged_used,
        "email_status": l.email_status,
        "incident_id": l.incident_id,
    }


def _parse_iso_date(val: Optional[str], end_of_day: bool = False):
    from datetime import datetime, timedelta
    if not val:
        return None
    dt = datetime.fromisoformat(val)
    if end_of_day and len(val) <= 10:
        dt = dt + timedelta(days=1) - timedelta(microseconds=1)
    return dt


@router.get("/api/logs")
def list_monitoring_logs(
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    state: Optional[str] = None,
    incident_only: bool = False,
    limit: int = 100,
    offset: int = 0,
    db: Session = Depends(get_db),
):
    logs = crud.get_monitoring_logs(
        db,
        start_date=_parse_iso_date(start_date, end_of_day=False),
        end_date=_parse_iso_date(end_date, end_of_day=True),
        state=state or None,
        incident_only=incident_only,
        skip=max(0, offset),
        limit=min(max(1, limit), 500),
    )
    return [_log_to_dict(l) for l in logs]


@router.get("/api/logs/export")
def export_monitoring_logs_csv(
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    state: Optional[str] = None,
    incident_only: bool = False,
    db: Session = Depends(get_db),
):
    import csv
    import io
    from fastapi.responses import StreamingResponse

    logs = crud.get_monitoring_logs(
        db,
        start_date=_parse_iso_date(start_date, end_of_day=False),
        end_date=_parse_iso_date(end_date, end_of_day=True),
        state=state or None,
        incident_only=incident_only,
        skip=0,
        limit=5000,
    )

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "id", "timestamp", "driver_id", "ml_prediction", "effective_state",
        "confidence", "ear", "mar", "perclos", "blink_frequency", "yawn_frequency",
        "head_pitch", "head_yaw", "head_roll", "arduino_command", "arduino_ack",
        "acknowledged_used", "email_status", "incident_id",
    ])
    for l in logs:
        writer.writerow([
            l.id,
            l.timestamp.isoformat() if l.timestamp else "",
            l.driver_id or "",
            l.ml_prediction,
            l.effective_state,
            l.confidence if l.confidence is not None else "",
            l.ear if l.ear is not None else "",
            l.mar if l.mar is not None else "",
            l.perclos if l.perclos is not None else "",
            l.blink_frequency if l.blink_frequency is not None else "",
            l.yawn_frequency if l.yawn_frequency is not None else "",
            l.head_pitch if l.head_pitch is not None else "",
            l.head_yaw if l.head_yaw is not None else "",
            l.head_roll if l.head_roll is not None else "",
            l.arduino_command or "",
            l.arduino_ack or "",
            l.acknowledged_used,
            l.email_status or "",
            l.incident_id or "",
        ])

    output.seek(0)
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=monitoring_logs.csv"},
    )


# ---------------------------------------------------------------------------
# Primary Emergency Contact (No driver registration required)
# ---------------------------------------------------------------------------

class PrimaryContactRequest(BaseModel):
    name: str
    email: str

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("Contact name is required")
        return v.strip()

    @field_validator("email")
    @classmethod
    def validate_email(cls, v: str) -> str:
        pattern = r"^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$"
        if not v or not re.match(pattern, v.strip()):
            raise ValueError("Invalid email address")
        return v.strip()


@router.get("/api/emergency-contact")
def get_primary_emergency_contact(db: Session = Depends(get_db)):
    driver = crud.get_or_create_default_driver(db)
    contacts = crud.get_emergency_contacts(db, driver.id)
    if not contacts:
        return {"configured": False, "contacts": [], "primary": None}
    return {
        "configured": True,
        "primary": _contact_to_dict(contacts[0]),
        "contacts": [_contact_to_dict(c) for c in contacts],
    }


@router.put("/api/emergency-contact")
def save_primary_emergency_contact(body: PrimaryContactRequest, db: Session = Depends(get_db)):
    driver = crud.get_or_create_default_driver(db)
    contacts = crud.get_emergency_contacts(db, driver.id)
    if contacts:
        c = crud.update_emergency_contact(db, contacts[0].id, name=body.name, email=body.email)
    else:
        c = crud.create_emergency_contact(db, driver.id, name=body.name, email=body.email)
    return {"configured": True, "primary": _contact_to_dict(c)}


@router.post("/api/emergency-contact")
def add_primary_emergency_contact(body: PrimaryContactRequest, db: Session = Depends(get_db)):
    driver = crud.get_or_create_default_driver(db)
    c = crud.create_emergency_contact(db, driver.id, name=body.name, email=body.email)
    return {"configured": True, "contact": _contact_to_dict(c)}


# ---------------------------------------------------------------------------
# AI Explainability & Manual Simulation (Isolated from Live Monitoring)
# ---------------------------------------------------------------------------

class ManualPredictRequest(BaseModel):
    avg_ear: float = Field(..., ge=0.0, le=0.6)
    left_ear: Optional[float] = Field(default=None, ge=0.0, le=0.6)
    right_ear: Optional[float] = Field(default=None, ge=0.0, le=0.6)
    mar: float = Field(..., ge=0.0, le=1.5)
    blink_rate: float = Field(..., ge=0.0, le=60.0)
    eye_closure_duration: float = Field(..., ge=0.0, le=300.0)
    perclos: float = Field(..., ge=0.0, le=1.0)
    head_pitch: float = Field(..., ge=-90.0, le=90.0)
    head_yaw: float = Field(..., ge=-90.0, le=90.0)
    head_roll: float = Field(..., ge=-90.0, le=90.0)
    yawn_indicator: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    temporal_variation: float = Field(default=0.02, ge=0.0, le=0.5)


@router.post("/api/ai/manual-predict")
async def manual_ai_predict(body: ManualPredictRequest):
    from app.main import monitoring_service
    from app.ai.explainer import compute_group_contributions
    from app.core.config import settings

    eng = monitoring_service.inference_engine
    if not eng.is_loaded:
        raise HTTPException(status_code=503, detail="MODEL UNAVAILABLE — trained model is not loaded")

    features = {
        "avg_ear": float(body.avg_ear),
        "left_ear": float(body.left_ear if body.left_ear is not None else body.avg_ear),
        "right_ear": float(body.right_ear if body.right_ear is not None else body.avg_ear),
        "mar": float(body.mar),
        "blink_rate": float(body.blink_rate),
        "eye_closure_duration": float(body.eye_closure_duration),
        "perclos": float(body.perclos),
        "head_pitch": float(body.head_pitch),
        "head_yaw": float(body.head_yaw),
        "head_roll": float(body.head_roll),
        "yawn_indicator": float(
            body.yawn_indicator
            if body.yawn_indicator is not None
            else (1.0 if body.mar > settings.MAR_THRESHOLD else 0.0)
        ),
        "temporal_variation": float(body.temporal_variation),
    }

    label, confidence, probabilities = eng.predict(features)
    if label == "UNKNOWN":
        raise HTTPException(status_code=500, detail="Model prediction failed")

    contributions = compute_group_contributions(eng, features, label, probabilities)
    eye_c = contributions.get("eye", {})
    yawn_c = contributions.get("yawning", {})
    head_c = contributions.get("head_movement", {})

    explanation = (
        f"Simulated input classified as {label} by the loaded Random Forest model. "
        f"Local feature-group influence: Eye behaviour ({eye_c.get('strength', 'N/A')}), "
        f"Yawning behaviour ({yawn_c.get('strength', 'N/A')}), "
        f"Head movement ({head_c.get('strength', 'N/A')})."
    )

    return {
        "simulated": True,
        "predicted_class": label,
        "confidence": round(confidence, 4),
        "probabilities": {k: round(v, 4) for k, v in probabilities.items()},
        "feature_order": list(getattr(eng, "_feature_columns", [])),
        "inputs": features,
        "contributions": contributions,
        "explanation": explanation,
        "status": "PREDICTION_COMPLETE",
    }


@router.get("/api/ai/live-explanation")
async def get_live_ai_explanation():
    from app.main import monitoring_service
    return monitoring_service.get_live_explanation()


@router.get("/api/ai/explanation-history")
async def get_live_ai_explanation_history():
    from app.main import monitoring_service
    return {"history": monitoring_service.get_explanation_history()}


# ---------------------------------------------------------------------------
# Email
# ---------------------------------------------------------------------------

@router.get("/api/email/config")
async def get_email_config():
    from app.core.config import settings
    from app.main import monitoring_service
    es = monitoring_service.email_service
    return {
        "configured": es.is_configured,
        "status": es.status,
        "display_status": es.display_status,
        "last_error": es.last_error,
        "last_attempt": es.last_attempt,
        "smtp_host": settings.SMTP_HOST or "smtp.gmail.com",
        "smtp_port": settings.SMTP_PORT,
    }

@router.post("/api/email/config")
async def save_email_config(body: EmailConfigRequest):
    from pathlib import Path
    from app.main import monitoring_service

    monitoring_service.email_service.configure(
        smtp_host=body.smtp_host,
        smtp_port=body.smtp_port,
        smtp_user=body.smtp_user,
        smtp_password=body.smtp_password,
        smtp_from=body.smtp_from,
    )

    # Persist to project .env so settings survive restarts
    env_path = Path(__file__).resolve().parents[3] / ".env"
    if env_path.exists():
        updates = {
            "SMTP_HOST": body.smtp_host.strip(),
            "SMTP_PORT": str(body.smtp_port),
            "SMTP_USER": body.smtp_user.strip(),
            "SMTP_PASSWORD": body.smtp_password,
            "SMTP_FROM": (body.smtp_from or body.smtp_user).strip(),
        }
        lines = env_path.read_text(encoding="utf-8").splitlines()
        seen = set()
        new_lines = []
        for line in lines:
            key = line.split("=", 1)[0].strip() if "=" in line and not line.lstrip().startswith("#") else None
            if key in updates:
                new_lines.append(f"{key}={updates[key]}")
                seen.add(key)
            else:
                new_lines.append(line)
        for key, val in updates.items():
            if key not in seen:
                new_lines.append(f"{key}={val}")
        env_path.write_text("\n".join(new_lines) + "\n", encoding="utf-8")

    return {
        "success": monitoring_service.email_service.is_configured,
        "status": monitoring_service.email_service.status,
        "message": "SMTP configuration saved",
    }

@router.post("/api/email/test")
async def test_email(body: TestEmailRequest):
    from app.main import monitoring_service
    success, msg = monitoring_service.email_service.send_test_email(body.recipient)
    if not success:
        raise HTTPException(status_code=400, detail=msg)
    return {"success": True, "message": msg}

# ---------------------------------------------------------------------------
# Model
# ---------------------------------------------------------------------------

@router.get("/api/model/status")
async def model_status():
    from app.main import monitoring_service
    eng = monitoring_service.inference_engine
    return {
        "status": eng.status.value,
        "loaded": eng.is_loaded,
        "classes": eng.classes,
    }

@router.post("/api/model/train")
async def train_model():
    import os
    from app.ai.model_trainer import ModelTrainer
    from app.core.config import settings

    trainer = ModelTrainer()
    dataset_path = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "data", "illustrative_dataset.csv")
    if not os.path.exists(dataset_path):
        # Try alternative path
        dataset_path = os.path.join("data", "illustrative_dataset.csv")
    if not os.path.exists(dataset_path):
        raise HTTPException(status_code=404, detail="Training dataset not found")

    try:
        X, y = trainer.load_dataset(dataset_path)
        model, metrics = trainer.train(X, y)
        trainer.save_model(model, settings.MODEL_PATH)

        # Reload model in inference engine
        from app.main import monitoring_service
        monitoring_service.inference_engine.load_model(settings.MODEL_PATH)

        return {"success": True, "metrics": metrics}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))

# ---------------------------------------------------------------------------
# WebSocket
# ---------------------------------------------------------------------------

@router.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    from app.main import monitoring_service
    ws_manager = monitoring_service.ws_manager

    await ws_manager.connect(websocket)
    try:
        while True:
            # Keep connection alive – client can send heartbeats
            data = await websocket.receive_text()
            # Optional: handle incoming messages (e.g. ping)
            if data == "ping":
                await websocket.send_text('{"type":"pong"}')
    except WebSocketDisconnect:
        await ws_manager.disconnect(websocket)
    except Exception:
        await ws_manager.disconnect(websocket)
