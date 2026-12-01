# SafeDrive AI — Driver Drowsiness Detection & Safety Monitoring System

> **Academic Prototype Disclaimer:** This system is an academic demonstration prototype. Webcam-based computer vision cannot medically confirm unconsciousness or microsleep and must **never** be used as a certified or real-vehicle control system.

---

## Architecture

```
Webcam → OpenCV → MediaPipe Face Mesh → Feature Extraction (EAR, MAR, PERCLOS, Head Pose)
   → Random Forest ML Inference → Temporal Analyzer → Backend State Machine
   → WebSocket Broadcast → React Dashboard
   → USB Serial (SET_STATE:*) → Arduino UNO → Relay/Motor, LEDs, Buzzer
   → SQLite Incident Logging → Optional SMTP Emergency Email
```

- **Backend (Single Source of Truth):** FastAPI, Uvicorn, SQLAlchemy, SQLite, OpenCV, MediaPipe, Scikit-learn, Joblib, PySerial, smtplib.
- **Frontend:** React 18, Vite, Axios, WebSockets.
- **Hardware:** Arduino UNO, 5V Relay Module, DC Geared Motor (benchtop wheel demo), Green/Red LEDs, Buzzer.

---

## Key Features
- **Continuous Temporal Monitoring:** Rolling observation window (`TEMPORAL_WINDOW_SECONDS = 12s`) with `WARMING UP` indicator, brief head-movement false-alarm suppression, and prompt escalation on persistent drowsiness.
- **AI Decision Explanation:** Live dashboard panel showing current facial features, recent behaviour analysis, raw ML vs. effective system state, class probabilities, data-driven explanation, and prediction timeline.
- **Monitoring Logs & CSV Export:** SQLite `monitoring_logs` table with date/state/incident filters, pagination, and one-click CSV export (`/api/logs/export`).
- **Gmail App Password Alerts:** Configure Gmail + 16-character Google App Password in `.env` or **Settings → Email Notification Settings**, test SMTP delivery, and receive risk/emergency alerts on the Dashboard's **Emergency Alert Email** (no personal driver registration required).

---

## Windows Setup & Execution

### 1. Prerequisites
- **Python 3.10 or 3.11** (ensure `Add Python to PATH` is checked)
- **Node.js 18+** (includes `npm`)
- **Arduino IDE** (for uploading firmware to Arduino UNO)

### 2. Backend Setup
```powershell
cd driver-monitoring-system\backend
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
```
Edit `backend\.env` to set your `SERIAL_PORT` (e.g., `COM3`) and optional SMTP credentials.

### 3. Train the Demonstration ML Model
From the `driver-monitoring-system` root (with backend `venv` activated):
```powershell
python scripts\train_model.py
```
This trains the Random Forest classifier on `data/illustrative_dataset.csv` and saves `models/drowsiness_model.joblib`.

### 4. Frontend Setup
```powershell
cd driver-monitoring-system\frontend
npm install
```

### 5. Arduino Firmware Upload
1. Wire components according to [docs/HARDWARE_WIRING.md](docs/HARDWARE_WIRING.md).
2. Open `arduino/driver_monitor.ino` in Arduino IDE.
3. Select **Board: Arduino UNO** and your **COM Port**.
4. Click **Upload**.

### 6. Run the Application
- **Option A (Batch Scripts):**
  - Double-click `scripts/start_backend.bat`
  - Double-click `scripts/start_frontend.bat`
- **Option B (Manual Terminals):**
  - Backend: `cd backend && venv\Scripts\activate && python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload`
  - Frontend: `cd frontend && npm run dev`
- Open `http://localhost:5173` in Chrome/Edge and grant webcam permissions when prompted.

---

## Running Tests
```powershell
cd driver-monitoring-system\backend
venv\Scripts\activate
pytest -v
```

---

## Documentation
- [API Documentation](docs/API_DOCUMENTATION.md)
- [Hardware Wiring Guide](docs/HARDWARE_WIRING.md)
- [Dataset Format](docs/DATASET_FORMAT.md)
- [Test Report](docs/TEST_REPORT.md)

---

## Known Limitations
1. Trained on synthetic illustrative data (`AI MODEL: DEMONSTRATION MODE`) — requires real-world driver data for production accuracy.
2. Physical Arduino UNO + motor + LEDs + buzzer and live SMTP server require physical hardware / valid SMTP credentials to validate end-to-end.
3. Webcam availability depends on Windows privacy permissions and hardware presence.

## License
MIT
