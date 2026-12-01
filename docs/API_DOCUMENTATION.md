# API Documentation — SafeDrive AI

Base URL: `http://localhost:8000`  
WebSocket URL: `ws://localhost:8000/ws`  
Authentication: None (local academic prototype).

---

## 1. Health & System

### `GET /api/health`
Basic liveness check.
```bash
curl http://localhost:8000/api/health
```
Response:
```json
{"status": "ok", "service": "SafeDrive AI Backend"}
```

### `GET /api/system/health`
Detailed health status for webcam, AI model, backend, database, Arduino, and email.
```bash
curl http://localhost:8000/api/system/health
```
Response:
```json
{
  "webcam": "CAMERA UNAVAILABLE",
  "ai_model": "MODEL_LOADED",
  "backend": "RUNNING",
  "database": "CONNECTED",
  "arduino": "DISCONNECTED",
  "email": "NOT_CONFIGURED",
  "monitoring": false
}
```

---

## 2. Drivers

### `POST /api/drivers`
Register a new driver.
```bash
curl -X POST http://localhost:8000/api/drivers \
  -H "Content-Type: application/json" \
  -d '{"name":"Alice","license_number":"DL-1001","phone":"555-0101"}'
```

### `GET /api/drivers`
List all registered drivers.

### `GET /api/drivers/{driver_id}`
Get a specific driver by ID.

### `PUT /api/drivers/{driver_id}`
Update driver profile fields (`name`, `license_number`, `phone`, `is_active`).

### `DELETE /api/drivers/{driver_id}`
Delete a driver and cascade-delete associated contacts and incidents.

---

## 3. Emergency Contacts

### `POST /api/drivers/{driver_id}/contacts`
Add an emergency contact for a driver (validates email format).
```bash
curl -X POST http://localhost:8000/api/drivers/1/contacts \
  -H "Content-Type: application/json" \
  -d '{"name":"Bob","email":"bob@example.com","phone":"555-0199","relationship":"Spouse"}'
```

### `GET /api/drivers/{driver_id}/contacts`
List all emergency contacts for a driver.

### `PUT /api/contacts/{contact_id}`
Update an emergency contact.

### `DELETE /api/contacts/{contact_id}`
Delete an emergency contact.

---

## 4. Monitoring & Acknowledgement

### `POST /api/monitoring/start`
Start webcam capture, AI inference, and hardware control for a driver.
```bash
curl -X POST http://localhost:8000/api/monitoring/start \
  -H "Content-Type: application/json" \
  -d '{"driver_id":1,"webcam_index":0}'
```

### `POST /api/monitoring/stop`
Stop monitoring and release the webcam; sends `STOP` to Arduino.

### `GET /api/monitoring/status`
Get current monitoring state, features, and hardware status.

### `POST /api/monitoring/acknowledge`
"I'm Awake" acknowledgement. Valid only when state is `NEEDS_ATTENTION`. Rejected during `SEVERE_DROWSINESS` or `SAFE`.

---

## 5. Incidents

### `GET /api/incidents`
Query parameters: `driver_id`, `state`, `limit` (default 50), `offset` (default 0).

### `GET /api/incidents/{incident_id}`
Get full details of a single incident.

---

## 6. Hardware, Model & Email

- `GET /api/hardware/status` — Current Arduino connection, available COM ports, and hardware pin states.
- `POST /api/hardware/test` — Sends `PING` over USB serial to verify Arduino `ACK:PING`.
- `GET /api/model/status` — Model load status and supported classes.
- `POST /api/model/train` — Trains Random Forest model on `data/illustrative_dataset.csv` and reloads inference engine.
- `POST /api/email/test` — Body: `{"recipient": "test@example.com"}`. Sends a test email if SMTP is configured.

---

## 7. WebSocket Protocol (`/ws`)

Connect to `ws://localhost:8000/ws`. The server broadcasts JSON messages at `MONITORING_FPS`:

```json
{
  "type": "monitoring_update",
  "driver_id": 1,
  "driver_name": "Alice",
  "driver_state": "SAFE",
  "confidence": 0.94,
  "acknowledged": false,
  "model_loaded": true,
  "features": {
    "avg_ear": 0.31,
    "mar": 0.24,
    "perclos": 0.04,
    "head_pitch": 2.1,
    "head_yaw": 0.8,
    "head_roll": 0.3,
    "blink_rate": 12.0,
    "yawn_indicator": 0.0
  },
  "hardware_status": {
    "motor": "ON",
    "relay": "ON",
    "green_led": "ON",
    "red_led": "OFF",
    "buzzer": "OFF"
  },
  "arduino_connected": true,
  "arduino_last_ack": "ACK:SAFE",
  "webcam_active": true,
  "fps": 10.0,
  "frame": "<base64 JPEG>",
  "system_health": {},
  "timestamp": "2026-11-12T12:00:00"
}
```
