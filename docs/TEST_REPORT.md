# Test Report — SafeDrive AI Driver Monitoring System

**Environment:** Windows, Python 3.13.2, Node.js v24.15.0, npm 11.12.1  
**Automated Test Suite:** `pytest -v` in `backend/` — **35 passed in 3.77s**  
**Frontend Production Build:** `npm run build` in `frontend/` — **built cleanly in 1.23s**

> **Honesty Policy:** Tests using mocked/simulated hardware or SMTP are explicitly marked `PARTIALLY TESTED` (logic verified via simulation; physical hardware/live SMTP unverified). Untested physical components are marked `NOT TESTED`.

---

## Test Summary Table

| Component | Test Performed | Result | Remarks |
|---|---|---|---|
| **Feature Extraction** | `test_feature_vector_completeness`, `test_ear_calculation_normal`, `test_ear_calculation_closed_eyes`, `test_mar_calculation_normal_vs_yawning`, `test_perclos_and_temporal_variation`, `test_head_pose_estimation_returns_floats`, `test_invalid_landmarks_raises_or_handles` | **PASSED** | 7/7 unit tests passed against synthetic 478-point landmarks. |
| **ML Pipeline** | `test_dataset_loading_and_validation`, `test_model_training_save_load_and_inference`, `test_model_not_found_handling`, `scripts/train_model.py` | **PASSED** | Trained Random Forest on `data/illustrative_dataset.csv` (260 rows, 12 features); saved and loaded `models/drowsiness_model.joblib`. |
| **Temporal Analyzer** | `test_single_prediction_stays_safe`, `test_sustained_drowsiness_triggers_attention`, `test_sustained_severe_escalates`, `test_recovery_from_severe`, `test_empty_window_returns_safe_zero_conf` | **PASSED** | 5/5 tests passed. |
| **Driver State Machine** | `test_initial_state`, `test_safe_to_needs_attention`, `test_needs_attention_to_safe`, `test_needs_attention_acknowledgement`, `test_acknowledgement_continues_monitoring_and_new_warning`, `test_needs_attention_to_severe`, `test_acknowledgement_overridden_by_severe`, `test_severe_to_recovery`, `test_monitoring_unavailable_and_hardware_disconnected` | **PASSED** | 9/9 tests passed, including critical rule that `SEVERE_DROWSINESS` overrides `"I'm Awake"` acknowledgement. |
| **Database (SQLite / SQLAlchemy)** | `test_driver_and_contact_cascade_delete` | **PASSED** | Verified driver, contact, incident creation, acknowledgement timestamp, filtering, and cascade delete. |
| **FastAPI REST API** | `test_health_and_system_endpoints`, `test_driver_crud_api`, `test_contact_crud_and_email_validation`, `test_incidents_and_monitoring_status` | **PASSED** | 4/4 integration tests passed via `TestClient`. |
| **End-to-End AI Pipeline** | `test_full_pipeline_and_severe_override` | **PASSED** | Verified train → load → predict → temporal smooth → state machine → critical command with simulated serial. |
| **Arduino Serial Manager** | `test_invalid_command_rejected`, `test_disconnected_send_returns_none`, `test_simulated_serial_commands_and_duplicate_prevention` | **PARTIALLY TESTED** | Logic, command formatting, duplicate suppression, and ACK parsing passed using `FakeSerial`. Physical Arduino UNO not connected. |
| **Emergency Email Service** | `test_not_configured_returns_status`, `test_simulated_send_multiple_recipients_and_duplicate_prevention` | **PARTIALLY TESTED** | Missing-credential handling, multi-recipient formatting, and duplicate-incident prevention passed using mocked `smtplib.SMTP`. Live SMTP delivery not tested (no credentials). |
| **React Frontend Build** | `npm install` and `npm run build` (`vite build`) | **PASSED** | 91 modules transformed cleanly (`dist/index.html`, CSS, JS). Live browser UI interaction not run. |
| **Physical Webcam + MediaPipe Live Feed** | — | **NOT TESTED** | Requires live laptop webcam stream and `mediapipe==0.10.8` on Python 3.10/3.11 (current env has Python 3.13 + `mediapipe 1.2.2` without `mp.solutions`). |
| **Physical Arduino UNO Hardware** | — | **NOT TESTED** | Requires physical Arduino UNO, relay module, DC motor, LEDs, buzzer, and external power supply. |
| **Live SMTP Email Delivery** | — | **NOT TESTED** | Requires valid SMTP server credentials in `.env`. |
