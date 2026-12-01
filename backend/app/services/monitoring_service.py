"""Core monitoring service.

Orchestrates the full pipeline:
  webcam → face detection → feature extraction → ML inference →
  temporal analysis → state machine → Arduino command →
  incident recording → email notification → WebSocket broadcast.
"""

import asyncio
import base64
from collections import deque
import time
import logging
import uuid
from datetime import datetime
from typing import Optional

import cv2
import numpy as np

from app.core.config import settings
from app.computer_vision.webcam_manager import WebcamManager
from app.computer_vision.face_detector import FaceDetector
from app.computer_vision.feature_extractor import FeatureExtractor
from app.ai.inference import InferenceEngine
from app.ai.temporal_analyzer import TemporalAnalyzer
from app.ai.state_machine import DriverStateMachine
from app.ai.explainer import build_behavioural_explanation
from app.hardware.serial_manager import ArduinoSerialManager, map_ai_state_to_arduino_command
from app.services.email_service import EmailService
from app.services.websocket_manager import WebSocketManager
from app.database.database import SessionLocal
from app.database import crud

logger = logging.getLogger(__name__)

# State → Arduino command mapping
STATE_TO_COMMAND = {
    "SAFE": "SET_STATE:SAFE",
    "NEEDS_ATTENTION": "SET_STATE:ATTENTION",
    "SEVERE_DROWSINESS": "SET_STATE:CRITICAL",
}


class MonitoringService:
    """Main monitoring orchestrator."""

    def __init__(self):
        self.webcam = WebcamManager()
        self.face_detector = FaceDetector()
        self.feature_extractor = FeatureExtractor()
        self.inference_engine = InferenceEngine()
        self.temporal_analyzer = TemporalAnalyzer(window_size=settings.TEMPORAL_WINDOW_SIZE)
        self.state_machine = DriverStateMachine()
        self.serial_manager = ArduinoSerialManager()
        self.email_service = EmailService()
        self.ws_manager = WebSocketManager()

        self._monitoring: bool = False
        self._task: Optional[asyncio.Task] = None
        self._driver_id: Optional[int] = None
        self._driver_name: str = "Active Driver"
        self._emergency_email: Optional[str] = None
        self._current_features: dict = {}
        self._current_frame_b64: Optional[str] = None
        self._fps_actual: float = 0.0
        self._frames_processed: int = 0
        self._last_incident_id: Optional[int] = None
        self._active_incident_id: Optional[int] = None
        self._session_id: Optional[str] = None
        self._face_lost_frames: int = 0
        self._status: str = "IDLE"
        self._raw_prediction: str = "UNKNOWN"
        self._raw_confidence: float = 0.0
        self._raw_probabilities: dict = {}
        self._previous_prediction: Optional[str] = None
        self._prediction_history: deque = deque(maxlen=25)
        self._explanation_history: deque = deque(maxlen=25)
        self._last_live_explanation: Optional[dict] = None
        self._last_hw_command: Optional[str] = None
        self._last_hw_retry_time: float = 0.0
        self._last_log_time: float = 0.0
        self._last_email_status: str = "NOTIFICATION PENDING"

    @property
    def is_monitoring(self) -> bool:
        return self._monitoring

    @property
    def status(self) -> str:
        return self._status

    async def start_monitoring(
        self,
        driver_id: Optional[int] = None,
        webcam_index: int = 0,
        emergency_email: Optional[str] = None,
    ) -> dict:
        """Start the monitoring loop."""
        if self._monitoring:
            return {"success": False, "message": "Already monitoring"}

        self._emergency_email = emergency_email.strip() if emergency_email else None

        # Look up driver, or use/create a default anonymous session driver
        db = SessionLocal()
        try:
            if driver_id is not None:
                driver = crud.get_driver(db, driver_id)
                if not driver:
                    return {"success": False, "message": "Driver not found"}
            else:
                driver = crud.get_driver_by_license(db, "DEFAULT-DRIVER")
                if not driver:
                    driver = crud.create_driver(
                        db,
                        name="Active Driver",
                        license_number="DEFAULT-DRIVER",
                        phone=None,
                    )
            self._driver_id = driver.id
            self._driver_name = driver.name
        finally:
            db.close()

        # Load ML model
        if not self.inference_engine.is_loaded:
            loaded = self.inference_engine.load_model(settings.MODEL_PATH)
            if not loaded:
                logger.warning("ML model not loaded – will run in degraded mode")

        # Start webcam
        success = self.webcam.start(webcam_index)
        if not success:
            return {"success": False, "message": "CAMERA UNAVAILABLE"}

        # Reset temporal state
        self.temporal_analyzer.reset()
        self.feature_extractor.reset()
        self.state_machine.reset()
        self._session_id = uuid.uuid4().hex[:12]
        self._active_incident_id = None
        self._last_incident_id = None
        self._face_lost_frames = 0
        self._frames_processed = 0
        self._raw_prediction = "UNKNOWN"
        self._raw_confidence = 0.0
        self._raw_probabilities = {}
        self._previous_prediction = None
        self._prediction_history.clear()
        self._explanation_history.clear()
        self._last_live_explanation = None
        self._last_hw_command = None
        self._last_log_time = 0.0
        self._last_email_status = "NOTIFICATION PENDING"
        self._monitoring = True
        self._status = "RUNNING"

        # Launch background loop
        self._task = asyncio.create_task(self._monitoring_loop())

        # Clear any manual hardware test override on new monitoring session
        if hasattr(self.serial_manager, "_manual_override"):
            self.serial_manager._manual_override = False

        # Put Arduino into initial SAFE state (Green LED ON, Motor/Relay ON)
        self._sync_hardware_state("SAFE", force=True)

        logger.info("Monitoring started for driver %s (id=%d)", self._driver_name, self._driver_id)
        return {"success": True, "message": "Monitoring started"}

    async def stop_monitoring(self) -> dict:
        """Stop the monitoring loop and release resources."""
        if not self._monitoring:
            return {"success": False, "message": "Not monitoring"}

        self._monitoring = False
        if self._task and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass

        self.webcam.stop()
        self._status = "IDLE"
        if self._active_incident_id is not None:
            db = SessionLocal()
            try:
                crud.resolve_incident(db, self._active_incident_id)
            finally:
                db.close()
            self._active_incident_id = None

        # Send STOP to Arduino
        if self.serial_manager.is_connected:
            ack = self.serial_manager.send_command("STOP")
            hw_dict = self.serial_manager.get_status_dict()
            logger.info(
                "Hardware Sync | ui_effective_state=IDLE -> arduino_cmd=STOP -> arduino_resp=%s -> ack_state=%s",
                ack,
                hw_dict.get("acknowledged_state"),
            )

        # Broadcast stopped state
        await self.ws_manager.broadcast({
            "type": "monitoring_stopped",
            "timestamp": datetime.utcnow().isoformat(),
        })

        logger.info("Monitoring stopped")
        return {"success": True, "message": "Monitoring stopped"}

    async def acknowledge(self) -> dict:
        """Handle 'I'm Awake' acknowledgement from dashboard."""
        result = self.state_machine.acknowledge()
        if result:
            # Send SAFE command to Arduino (clears buzzer, steady green)
            self._sync_hardware_state("SAFE", force=True)

            # Record acknowledgement in DB
            if self._last_incident_id:
                db = SessionLocal()
                try:
                    crud.update_incident_acknowledgement(db, self._last_incident_id)
                finally:
                    db.close()

            await self.ws_manager.broadcast({
                "type": "acknowledged",
                "driver_state": self.state_machine.get_state(),
                "timestamp": datetime.utcnow().isoformat(),
            })

            logger.info("Alert acknowledged by driver")
            return {"success": True, "message": "Acknowledged"}

        return {
            "success": False,
            "message": "Cannot acknowledge in current state: " + self.state_machine.get_state(),
        }

    async def _monitoring_loop(self):
        """Main monitoring loop – runs as an asyncio task."""
        frame_interval = 1.0 / settings.MONITORING_FPS
        last_time = time.time()

        while self._monitoring:
            loop_start = time.time()
            try:
                await self._process_frame()

                # FPS tracking
                self._frames_processed += 1
                now = time.time()
                if now - last_time >= 1.0:
                    self._fps_actual = self._frames_processed / (now - last_time)
                    self._frames_processed = 0
                    last_time = now

                # Rate limiting
                elapsed = time.time() - loop_start
                sleep_time = max(0, frame_interval - elapsed)
                if sleep_time > 0:
                    await asyncio.sleep(sleep_time)

            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.error("Monitoring loop error: %s", exc, exc_info=True)
                await asyncio.sleep(0.5)

    async def _process_frame(self):
        """Process a single webcam frame through the full pipeline."""
        # 1. Capture frame
        frame = self.webcam.get_frame()
        if frame is None:
            self._face_lost_frames += 1
            self.feature_extractor.on_face_lost()
            if self._face_lost_frames > settings.MONITORING_FPS * 3:
                prev_unavailable = self.state_machine.get_state() == "MONITORING_UNAVAILABLE"
                self.state_machine.set_monitoring_unavailable()
                if not prev_unavailable and self.serial_manager.is_connected:
                    self.serial_manager.send_command("STOP")
            await self._broadcast_state(None)
            return

        # 2. Detect face
        landmarks = self.face_detector.detect(frame)
        display_frame = frame.copy()

        if landmarks is None:
            self._face_lost_frames += 1
            self.feature_extractor.on_face_lost()
            if self._face_lost_frames > settings.MONITORING_FPS * 3:
                prev_unavailable = self.state_machine.get_state() == "MONITORING_UNAVAILABLE"
                self.state_machine.set_monitoring_unavailable()
                if not prev_unavailable and self.serial_manager.is_connected:
                    self.serial_manager.send_command("STOP")
            # Still send frame (without overlay)
            self._current_frame_b64 = self._encode_frame(display_frame)
            await self._broadcast_state(None)
            return

        # Face found – reset loss counter
        self._face_lost_frames = 0

        # 3. Draw landmarks
        display_frame = self.face_detector.draw_landmarks(display_frame, landmarks)

        # 4. Extract features
        features = self.feature_extractor.extract(landmarks, frame.shape)
        self._current_features = features

        # 5. ML inference
        if self.inference_engine.is_loaded:
            label, confidence, probabilities = self.inference_engine.predict(features)
        else:
            label = "SAFE"
            confidence = 0.0
            probabilities = {}

        if self._raw_prediction != "UNKNOWN":
            self._previous_prediction = self._raw_prediction
        self._raw_prediction = label
        self._raw_confidence = confidence
        self._raw_probabilities = probabilities

        # 6. Temporal analysis
        self.temporal_analyzer.add_prediction(
            label, confidence, features, probabilities=probabilities
        )
        smoothed_state, smoothed_confidence = self.temporal_analyzer.get_smoothed_state()

        # 7. State machine transition
        state, changed, hw_command = self.state_machine.transition(
            smoothed_state, smoothed_confidence
        )
        effective_state_str = state.value if hasattr(state, "value") else str(state)

        self._prediction_history.append({
            "timestamp": datetime.utcnow().isoformat() + "Z",
            "ml_prediction": label,
            "effective_state": effective_state_str,
            "confidence": round(confidence, 4),
        })

        # 8. Arduino command (ONLY from final effective state, non-blocking)
        if changed and hw_command:
            self._last_hw_command = hw_command
            self._sync_hardware_state(effective_state_str, force=True)
        elif effective_state_str in STATE_TO_COMMAND and self.serial_manager.is_connected:
            hw_dict = self.serial_manager.get_status_dict()
            if not hw_dict.get("manual_override"):
                expected_hw_state = STATE_TO_COMMAND[effective_state_str].split(":", 1)[1]
                if hw_dict.get("acknowledged_state") != expected_hw_state and (time.time() - self._last_hw_retry_time >= 2.0):
                    self._sync_hardware_state(effective_state_str, force=False)

        # 9. Incident lifecycle (create once, escalate in place, resolve on SAFE)
        summary = self.temporal_analyzer.get_window_summary()
        beh_summary = self.temporal_analyzer.build_explanation(
            raw_label=label,
            effective_state=effective_state_str,
            features=features,
            summary=summary,
        )
        if effective_state_str in ("NEEDS_ATTENTION", "SEVERE_DROWSINESS"):
            if self._active_incident_id is None:
                await self._record_incident(effective_state_str, smoothed_confidence, features, beh_summary)
                await self._send_emergency_email(effective_state_str, smoothed_confidence)
            elif changed:
                await self._escalate_incident(effective_state_str, smoothed_confidence, hw_command, beh_summary)
                await self._send_emergency_email(effective_state_str, smoothed_confidence)
        elif changed and effective_state_str == "SAFE" and self._active_incident_id is not None:
            await self._resolve_active_incident()

        # 10b. Periodic / state-change monitoring log (without raw frames)
        now_ts = time.time()
        if changed or (now_ts - self._last_log_time >= settings.LOG_INTERVAL_SECONDS):
            self._last_log_time = now_ts
            self._write_monitoring_log(
                features=features,
                ml_prediction=label,
                effective_state=effective_state_str,
                confidence=smoothed_confidence,
                yawn_frequency=features.get("yawn_frequency_per_min"),
                arduino_command=hw_command or self._last_hw_command,
                incident_id=self._active_incident_id if changed else None,
                behaviour_summary=beh_summary,
            )

        # 11. Encode frame for WebSocket
        self._current_frame_b64 = self._encode_frame(display_frame)

        # 12. Broadcast
        await self._broadcast_state(features, smoothed_confidence)

    async def _record_incident(self, state: str, confidence: float, features: dict, behaviour_summary: Optional[str] = None):
        """Record a new active incident in the database."""
        db = SessionLocal()
        try:
            incident = crud.create_incident(
                db,
                driver_id=self._driver_id,
                predicted_state=state,
                confidence=confidence,
                ear_value=features.get("avg_ear"),
                mar_value=features.get("mar"),
                perclos_value=features.get("perclos"),
                head_pitch=features.get("head_pitch"),
                head_yaw=features.get("head_yaw"),
                head_roll=features.get("head_roll"),
                hardware_command_sent=STATE_TO_COMMAND.get(state, ""),
                description=f"AI detected {state} (confidence: {confidence:.2%})",
                behaviour_summary=behaviour_summary,
            )
            self._last_incident_id = incident.id
            self._active_incident_id = incident.id
            logger.info("Incident #%d recorded: %s", incident.id, state)
        finally:
            db.close()

    async def _escalate_incident(self, state: str, confidence: float, hw_command: Optional[str], behaviour_summary: Optional[str] = None):
        """Escalate the currently active incident without creating a duplicate row."""
        if not self._active_incident_id:
            return
        db = SessionLocal()
        try:
            crud.escalate_incident(
                db,
                self._active_incident_id,
                new_state=state,
                confidence=confidence,
                hardware_command_sent=hw_command or STATE_TO_COMMAND.get(state, ""),
                behaviour_summary=behaviour_summary,
            )
        finally:
            db.close()

    async def _resolve_active_incident(self):
        """Mark the active incident as recovered when state returns to SAFE."""
        if not self._active_incident_id:
            return
        db = SessionLocal()
        try:
            crud.resolve_incident(db, self._active_incident_id)
        finally:
            db.close()
        self._active_incident_id = None

    async def _send_emergency_email(self, state: str, confidence: float):
        """Send alert email to session emergency email and/or registered contacts."""
        if not self.email_service.is_configured:
            logger.warning("Email not configured – skipping notification")
            return

        db = SessionLocal()
        try:
            contacts = crud.get_emergency_contacts(db, self._driver_id) if self._driver_id else []
            contact_dicts = [
                {"name": c.name, "email": c.email, "phone": c.phone}
                for c in contacts
            ]
            if self._emergency_email:
                existing = {c["email"].lower() for c in contact_dicts if c.get("email")}
                if self._emergency_email.lower() not in existing:
                    contact_dicts.insert(0, {
                        "name": "Emergency Contact",
                        "email": self._emergency_email,
                        "phone": None,
                    })

            if not contact_dicts:
                logger.warning("No emergency email or contacts configured for driver %s", self._driver_id)
                return

            motor_status = "OFF (Emergency Stop)" if state == "SEVERE_DROWSINESS" else "ON (Warning Active)"
            success, msg = self.email_service.send_emergency_email(
                driver_name=self._driver_name,
                incident_id=self._last_incident_id,
                predicted_state=state,
                confidence=confidence,
                timestamp=datetime.utcnow(),
                contacts=contact_dicts,
                motor_status=motor_status,
            )

            # Update incident email status
            if self._last_incident_id:
                incident = crud.get_incident(db, self._last_incident_id)
                if incident:
                    incident.email_sent = success
                    incident.email_status = msg
                    db.commit()

            self._last_email_status = msg
            logger.info("Email notification result: %s – %s", success, msg)
        finally:
            db.close()

    def _write_monitoring_log(
        self,
        features: dict,
        ml_prediction: str,
        effective_state: str,
        confidence: float,
        yawn_frequency: Optional[float] = None,
        arduino_command: Optional[str] = None,
        incident_id: Optional[int] = None,
        behaviour_summary: Optional[str] = None,
    ):
        """Persist a compact monitoring observation to SQLite (no raw frames)."""
        db = SessionLocal()
        try:
            crud.create_monitoring_log(
                db,
                driver_id=self._driver_id,
                ml_prediction=ml_prediction,
                effective_state=effective_state,
                confidence=round(float(confidence), 4),
                ear=features.get("avg_ear"),
                mar=features.get("mar"),
                perclos=features.get("perclos"),
                blink_frequency=features.get("blink_frequency_per_min", features.get("blink_rate")),
                yawn_frequency=yawn_frequency if yawn_frequency is not None else features.get("yawn_frequency_per_min", 0.0),
                head_pitch=features.get("head_pitch"),
                head_yaw=features.get("head_yaw"),
                head_roll=features.get("head_roll"),
                arduino_command=arduino_command,
                arduino_ack=self.serial_manager.last_ack,
                acknowledged_used=self.state_machine.is_acknowledged,
                email_status=self.email_service.display_status,
                incident_id=incident_id,
                session_id=self._session_id,
                behaviour_summary=behaviour_summary,
                camera_status="RUNNING" if self.webcam.is_running else "CAMERA UNAVAILABLE",
                model_status=self.inference_engine.status.value,
            )
        except Exception as exc:
            logger.warning("Failed to write monitoring log: %s", exc)
        finally:
            db.close()

    def _sync_hardware_state(self, effective_state: str, force: bool = False) -> None:
        """Queue ONLY the final effective state to Arduino without blocking webcam inference."""
        cmd = map_ai_state_to_arduino_command(effective_state)
        if not cmd:
            return
        if getattr(self.serial_manager, "_manual_override", False):
            return
        self._last_hw_command = cmd
        if not self.serial_manager.is_connected:
            return
        self._last_hw_retry_time = time.time()
        if hasattr(self.serial_manager, "enqueue_command"):
            self.serial_manager.enqueue_command(cmd)
        else:
            self.serial_manager.send_command(cmd)

    async def _broadcast_state(self, features: Optional[dict], confidence: float = 0.0):
        """Broadcast current state and explainable AI payload to WebSocket clients."""
        state = self.state_machine.get_state()
        effective_state_str = state.value if hasattr(state, "value") else str(state)
        hw_status = self.serial_manager.get_status_dict() if self.serial_manager else {}
        summary = self.temporal_analyzer.get_window_summary()
        feats = features or {}

        if not self.webcam.is_running:
            monitoring_availability = "CAMERA UNAVAILABLE"
        elif features is None:
            monitoring_availability = "FACE NOT DETECTED"
        elif not self.inference_engine.is_loaded:
            monitoring_availability = "MODEL UNAVAILABLE"
        elif summary.get("warming_up"):
            monitoring_availability = "WARMING UP"
        else:
            monitoring_availability = "MONITORING ACTIVE"

        explanation = (
            self.temporal_analyzer.build_explanation(
                raw_label=self._raw_prediction,
                effective_state=effective_state_str,
                features=feats,
                summary=summary,
                model_features=getattr(self.inference_engine, "_feature_columns", []),
            )
            if features is not None
            else f"Monitoring unavailable ({monitoring_availability}). Cannot confirm driver safety."
        )

        behavioural_exp = build_behavioural_explanation(
            inference_engine=self.inference_engine,
            raw_label=self._raw_prediction,
            raw_probs=self._raw_probabilities,
            effective_state=effective_state_str,
            features=feats,
            summary=summary,
            monitoring_status=monitoring_availability,
        )
        self._last_live_explanation = {
            "timestamp": datetime.utcnow().isoformat() + "Z",
            "monitoring_availability": monitoring_availability,
            "raw_prediction": self._raw_prediction,
            "raw_confidence": round(self._raw_confidence, 4),
            "probabilities": self._raw_probabilities,
            "effective_state": effective_state_str,
            "confirmed": summary.get("confirmed", False),
            "window_summary": summary,
            "behavioural_explanation": behavioural_exp,
            "explanation": explanation,
        }
        if features is not None:
            if not self._explanation_history or self._explanation_history[-1]["effective_state"] != effective_state_str or (len(self._explanation_history) == 0):
                self._explanation_history.append({
                    "timestamp": self._last_live_explanation["timestamp"],
                    "raw_prediction": self._raw_prediction,
                    "effective_state": effective_state_str,
                    "explanation": behavioural_exp["natural_language"],
                })

        data = {
            "type": "monitoring_update",
            "driver_id": self._driver_id,
            "driver_name": self._driver_name,
            "driver_state": effective_state_str,
            "confidence": confidence,
            "acknowledged": self.state_machine._acknowledged,
            "model_loaded": self.inference_engine.is_loaded,
            "features": feats,
            "hardware_status": hw_status.get("hardware", {}),
            "hardware_sync": {
                "ui_effective_state": effective_state_str,
                "requested_state": hw_status.get("requested_state"),
                "acknowledged_state": hw_status.get("acknowledged_state"),
                "last_command": hw_status.get("last_command"),
                "last_ack": hw_status.get("last_ack"),
                "pending_command": hw_status.get("pending_command"),
                "manual_override": hw_status.get("manual_override", False),
                "sync_status": hw_status.get("sync_status", "HARDWARE UNAVAILABLE"),
                "last_command_timestamp": hw_status.get("last_command_timestamp"),
                "last_ack_timestamp": hw_status.get("last_ack_timestamp"),
                "last_error": hw_status.get("last_error"),
                "synchronized": hw_status.get("synchronized", False),
                "connected": self.serial_manager.is_connected,
                "status": hw_status.get("status", self.serial_manager.status),
            },
            "arduino_connected": self.serial_manager.is_connected,
            "arduino_last_ack": self.serial_manager.last_ack,
            "webcam_active": self.webcam.is_running,
            "face_detected": features is not None,
            "fps": round(self._fps_actual, 1),
            "frame": self._current_frame_b64,
            "system_health": self._get_system_health(),
            "explainable_ai": {
                "current_features": {
                    **feats,
                    "avg_blink_duration_s": feats.get("avg_blink_duration_s", summary.get("avg_blink_duration_s")),
                    "avg_blink_duration_frames": feats.get("avg_blink_duration_frames", 0.0),
                    "blink_frequency_per_min": feats.get("blink_frequency_per_min", summary.get("blink_frequency_per_min")),
                    "yawn_frequency_per_min": feats.get("yawn_frequency_per_min", summary.get("yawn_frequency_per_min")),
                },
                "window_summary": summary,
                "ml_result": {
                    "raw_prediction": self._raw_prediction,
                    "raw_confidence": round(self._raw_confidence, 4),
                    "probabilities": self._raw_probabilities,
                    "rolling_probabilities": summary.get("rolling_probabilities", {}),
                    "previous_prediction": self._previous_prediction,
                    "effective_state": effective_state_str,
                    "warming_up": summary.get("warming_up", False),
                    "confirmed": summary.get("confirmed", False),
                },
                "explanation": explanation,
                "behavioural_explanation": behavioural_exp,
                "monitoring_availability": monitoring_availability,
                "prediction_history": list(self._prediction_history)[-12:][::-1],
                "explanation_history": list(self._explanation_history)[-12:][::-1],
                "email_display_status": self.email_service.display_status,
                "email_last_attempt": self.email_service.last_attempt,
            },
            "timestamp": datetime.utcnow().isoformat() + "Z",
        }

        await self.ws_manager.broadcast(data)

    def _get_system_health(self) -> dict:
        """Get current system health status."""
        return {
            "webcam": "RUNNING" if self.webcam.is_running else "CAMERA UNAVAILABLE",
            "ai_model": "MODEL_LOADED" if self.inference_engine.is_loaded else "AI MODEL UNAVAILABLE",
            "backend": "RUNNING",
            "database": "CONNECTED",
            "arduino": self.serial_manager.status,
            "email": self.email_service.status,
        }

    def _encode_frame(self, frame: np.ndarray) -> str:
        """Encode a CV2 frame to base64 JPEG string."""
        try:
            _, buffer = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 70])
            return base64.b64encode(buffer).decode("utf-8")
        except Exception:
            return ""

    def get_live_explanation(self) -> dict:
        """Return the latest live behavioural explanation (or unavailable status)."""
        if not self._monitoring or not self._last_live_explanation:
            return {
                "monitoring": self._monitoring,
                "monitoring_availability": "MODEL UNAVAILABLE" if not self.inference_engine.is_loaded else "MONITORING INACTIVE",
                "effective_state": "MONITORING_UNAVAILABLE",
                "raw_prediction": None,
                "probabilities": {},
                "confirmed": False,
                "behavioural_explanation": build_behavioural_explanation(
                    self.inference_engine, "UNKNOWN", {}, "MONITORING_UNAVAILABLE", {}, {}, "CAMERA UNAVAILABLE"
                ),
            }
        return {"monitoring": self._monitoring, **self._last_live_explanation}

    def get_explanation_history(self) -> list:
        """Return recent live explanation history entries."""
        return list(self._explanation_history)[::-1]

    def get_status_dict(self) -> dict:
        """Return a JSON-friendly status snapshot."""
        return {
            "monitoring": self._monitoring,
            "status": self._status,
            "driver_id": self._driver_id,
            "driver_name": self._driver_name,
            "driver_state": self.state_machine.get_state(),
            "acknowledged": self.state_machine._acknowledged,
            "model_loaded": self.inference_engine.is_loaded,
            "webcam_active": self.webcam.is_running,
            "arduino_connected": self.serial_manager.is_connected,
            "email_configured": self.email_service.is_configured,
            "fps": round(self._fps_actual, 1),
            "frames_processed": self._frames_processed,
            "system_health": self._get_system_health(),
            "features": self._current_features,
            "hardware": self.serial_manager.hardware_state,
        }
