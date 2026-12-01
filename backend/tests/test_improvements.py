"""Tests for temporal brief-head suppression, XAI summaries, monitoring logs, CSV export, and email status."""

import smtplib
from unittest.mock import MagicMock, patch

from app.ai.temporal_analyzer import TemporalAnalyzer
from app.core.config import settings
from app.services.email_service import EmailService


def test_brief_head_glance_with_open_eyes_does_not_escalate_to_severe():
    ta = TemporalAnalyzer(window_size=10, min_warmup=3)
    for _ in range(4):
        ta.add_prediction(
            "SAFE",
            0.95,
            {"avg_ear": 0.31, "perclos": 0.0, "head_pitch": 0.0, "head_yaw": 0.0},
        )
    ta.get_smoothed_state()

    # Transition to NEEDS_ATTENTION first
    for _ in range(4):
        ta.add_prediction(
            "NEEDS_ATTENTION",
            0.80,
            {"avg_ear": 0.26, "perclos": 0.2, "head_pitch": 5.0, "head_yaw": 5.0},
        )
    state, _ = ta.get_smoothed_state()
    assert state == "NEEDS_ATTENTION"

    # Single instantaneous SEVERE prediction caused only by brief downward glance with open eyes
    ta.add_prediction(
        "SEVERE_DROWSINESS",
        0.95,
        {"avg_ear": 0.30, "perclos": 0.1, "head_pitch": 25.0, "head_yaw": 0.0},
    )
    state2, _ = ta.get_smoothed_state()
    assert state2 == "NEEDS_ATTENTION"
    summary = ta.get_window_summary()
    assert summary["brief_head_suppressed"] is True


def test_window_summary_warmup_and_explanations():
    ta = TemporalAnalyzer(window_size=10, min_warmup=5)
    ta.add_prediction("SAFE", 0.9, {"avg_ear": 0.31, "perclos": 0.0, "mar": 0.2, "blink_rate": 1.0})
    ta.get_smoothed_state()
    summary = ta.get_window_summary()
    assert summary["warming_up"] is True
    assert summary["valid_observations"] == 1
    assert "Warming up" in ta.build_explanation("SAFE", "SAFE", {"avg_ear": 0.31}, summary)

    for _ in range(5):
        ta.add_prediction(
            "SEVERE_DROWSINESS",
            0.92,
            {"avg_ear": 0.17, "perclos": 0.7, "mar": 0.72, "yawn_indicator": 1.0, "blink_rate": 2.0},
        )
    state, _ = ta.get_smoothed_state()
    summary2 = ta.get_window_summary()
    assert summary2["warming_up"] is False
    expl = ta.build_explanation(
        "SEVERE_DROWSINESS",
        state,
        {"avg_ear": 0.17, "perclos": 0.7, "mar": 0.72, "yawn_indicator": 1.0},
        summary2,
    )
    assert "EAR=0.170" in expl
    assert "PERCLOS=0.70" in expl


def test_monitoring_logs_and_csv_export(client, db_session):
    from app.database import crud

    crud.create_monitoring_log(
        db_session,
        driver_id=None,
        ml_prediction="NEEDS_ATTENTION",
        effective_state="NEEDS_ATTENTION",
        confidence=0.84,
        ear=0.21,
        mar=0.65,
        perclos=0.35,
        blink_frequency=4.0,
        yawn_frequency=0.2,
        head_pitch=6.0,
        head_yaw=-3.0,
        head_roll=1.0,
        arduino_command="SET_STATE:ATTENTION",
        arduino_ack="ACK:ATTENTION",
        acknowledged_used=False,
        email_status="NOTIFICATION PENDING",
    )

    resp = client.get("/api/logs?state=NEEDS_ATTENTION&limit=10")
    assert resp.status_code == 200
    rows = resp.json()
    assert len(rows) >= 1
    assert rows[0]["effective_state"] == "NEEDS_ATTENTION"

    csv_resp = client.get("/api/logs/export?state=NEEDS_ATTENTION")
    assert csv_resp.status_code == 200
    assert "text/csv" in csv_resp.headers["content-type"]
    assert "ml_prediction,effective_state" in csv_resp.text


def test_email_display_statuses_and_auth_error(monkeypatch):
    monkeypatch.setattr(settings, "SMTP_HOST", "smtp.gmail.com")
    monkeypatch.setattr(settings, "SMTP_PORT", 587)
    monkeypatch.setattr(settings, "SMTP_USER", "sender@gmail.com")
    monkeypatch.setattr(settings, "SMTP_PASSWORD", "badpass")
    monkeypatch.setattr(settings, "SMTP_FROM", "sender@gmail.com")

    mock_server = MagicMock()
    mock_server.login.side_effect = smtplib.SMTPAuthenticationError(535, b"Bad credentials")
    mock_cls = MagicMock()
    mock_cls.return_value.__enter__.return_value = mock_server

    with patch("app.services.email_service.smtplib.SMTP", mock_cls):
        svc = EmailService()
        ok, msg = svc.send_test_email("dest@gmail.com")
        assert ok is False
        assert "authentication failed" in msg.lower()
        assert svc.display_status == "CONFIGURATION ERROR"


def test_feature_extractor_blink_perclos_roll_and_face_loss():
    from types import SimpleNamespace
    from app.computer_vision.feature_extractor import (
        FeatureExtractor,
        LEFT_EYE,
        RIGHT_EYE,
        UPPER_LIP_TOP,
        LOWER_LIP_BOTTOM,
        LEFT_MOUTH,
        RIGHT_MOUTH,
        NOSE_TIP,
        CHIN,
        LEFT_EYE_CORNER,
        RIGHT_EYE_CORNER,
    )

    def make_lm(eye_open: bool, mouth_open: bool = False, swap_eyes: bool = False):
        pts = [SimpleNamespace(x=0.5, y=0.5, z=0.0) for _ in range(478)]
        def set_eye(idx, top_y, bot_y, lx, rx):
            pts[idx[0]] = SimpleNamespace(x=lx, y=0.4, z=0.0)
            pts[idx[1]] = SimpleNamespace(x=lx + 0.02, y=top_y, z=0.0)
            pts[idx[2]] = SimpleNamespace(x=rx - 0.02, y=top_y, z=0.0)
            pts[idx[3]] = SimpleNamespace(x=rx, y=0.4, z=0.0)
            pts[idx[4]] = SimpleNamespace(x=rx - 0.02, y=bot_y, z=0.0)
            pts[idx[5]] = SimpleNamespace(x=lx + 0.02, y=bot_y, z=0.0)

        if eye_open:
            set_eye(LEFT_EYE, 0.38, 0.42, 0.35, 0.45)
            set_eye(RIGHT_EYE, 0.38, 0.42, 0.55, 0.65)
        else:
            set_eye(LEFT_EYE, 0.398, 0.402, 0.35, 0.45)
            set_eye(RIGHT_EYE, 0.398, 0.402, 0.55, 0.65)

        pts[LEFT_MOUTH[0]] = SimpleNamespace(x=0.42, y=0.70, z=0.0)
        pts[RIGHT_MOUTH[0]] = SimpleNamespace(x=0.58, y=0.70, z=0.0)
        pts[UPPER_LIP_TOP[0]] = SimpleNamespace(x=0.50, y=0.63 if mouth_open else 0.69, z=0.0)
        pts[LOWER_LIP_BOTTOM[0]] = SimpleNamespace(x=0.50, y=0.77 if mouth_open else 0.71, z=0.0)
        pts[NOSE_TIP] = SimpleNamespace(x=0.50, y=0.55, z=0.0)
        pts[CHIN] = SimpleNamespace(x=0.50, y=0.85, z=0.0)
        if swap_eyes:
            pts[RIGHT_EYE_CORNER] = SimpleNamespace(x=0.45, y=0.40, z=0.0)
            pts[LEFT_EYE_CORNER] = SimpleNamespace(x=0.55, y=0.40, z=0.0)
        else:
            pts[RIGHT_EYE_CORNER] = SimpleNamespace(x=0.55, y=0.40, z=0.0)
            pts[LEFT_EYE_CORNER] = SimpleNamespace(x=0.45, y=0.40, z=0.0)
        return SimpleNamespace(landmark=pts)

    fe = FeatureExtractor(window_seconds=12.0)
    t = 1000.0
    # Verify head_roll never wraps to +-180 on either eye-corner x-ordering
    f_roll_a = fe.extract(make_lm(True, swap_eyes=False), (480, 640, 3), timestamp=t)
    f_roll_b = FeatureExtractor().extract(make_lm(True, swap_eyes=True), (480, 640, 3), timestamp=t)
    assert abs(f_roll_a["head_roll"]) < 5.0
    assert abs(f_roll_b["head_roll"]) < 5.0

    # 10 open frames, 2 closed frames (1 blink), then 28 open frames (past 30 frames!)
    for i in range(1, 10):
        fe.extract(make_lm(True), (480, 640, 3), timestamp=t + i * 0.1)
    for i in range(10, 12):
        fe.extract(make_lm(False), (480, 640, 3), timestamp=t + i * 0.1)
    for i in range(12, 40):
        f = fe.extract(make_lm(True), (480, 640, 3), timestamp=t + i * 0.1)

    # Exactly 1 completed blink over ~3.9s -> ~15.4/min, never 188/min or PERCLOS=1.0 spike
    assert f["blink_rate"] == 1.0
    assert 10.0 <= f["blink_frequency_per_min"] <= 25.0
    assert f["perclos"] < 0.15

    # Missing face gap during closed eye must not count as a blink
    fe.extract(make_lm(False), (480, 640, 3), timestamp=t + 5.0)
    fe.on_face_lost()
    f_after = fe.extract(make_lm(True), (480, 640, 3), timestamp=t + 8.0)
    assert f_after["blink_rate"] == 1.0


def test_rolling_12_second_window_not_capped_at_30_frames():
    ta = TemporalAnalyzer(window_seconds=12.0)
    t0 = 2000.0
    # Push 100 observations at 10 FPS (10 seconds)
    for i in range(100):
        ta.add_prediction(
            "SAFE",
            0.9,
            {"avg_ear": 0.31, "perclos": 0.0, "blink_frequency_per_min": 15.0},
            timestamp=t0 + i * 0.1,
            probabilities={"SAFE": 0.9, "NEEDS_ATTENTION": 0.08, "SEVERE_DROWSINESS": 0.02},
        )
    ta.get_smoothed_state()
    summary = ta.get_window_summary()
    assert summary["valid_observations"] == 100
    assert summary["observation_duration_s"] >= 9.5
    assert summary["observation_coverage_pct"] >= 80.0


def test_primary_emergency_contact_and_email_security(client):
    # No driver registration required
    resp = client.get("/api/emergency-contact")
    assert resp.status_code == 200
    assert resp.json()["configured"] is False

    save = client.put("/api/emergency-contact", json={"name": "Alex", "email": "alex@example.com"})
    assert save.status_code == 200
    assert save.json()["configured"] is True
    assert save.json()["primary"]["email"] == "alex@example.com"

    # SMTP credentials must never be exposed by /api/email/config
    cfg = client.get("/api/email/config")
    assert cfg.status_code == 200
    body = cfg.json()
    assert "smtp_user" not in body
    assert "smtp_password" not in body
    assert "smtp_from" not in body


def test_incident_lifecycle_escalate_and_resolve(db_session):
    from app.database import crud

    driver = crud.get_or_create_default_driver(db_session)
    inc = crud.create_incident(db_session, driver.id, "NEEDS_ATTENTION", 0.78)
    assert inc.status == "ACTIVE"
    assert inc.initial_state == "NEEDS_ATTENTION"

    esc = crud.escalate_incident(db_session, inc.id, "SEVERE_DROWSINESS", 0.94, "SET_STATE:CRITICAL")
    assert esc.id == inc.id
    assert esc.highest_state == "SEVERE_DROWSINESS"
    assert esc.status == "ACTIVE"

    res = crud.resolve_incident(db_session, inc.id)
    assert res.status == "RECOVERED"
    assert res.recovery_timestamp is not None
    assert res.duration_seconds is not None


def test_manual_ai_predict_and_live_explanation(client):
    from app.main import monitoring_service
    from app.core.config import settings

    monitoring_service.inference_engine.load_model(settings.MODEL_PATH)

    # Alert inputs
    r1 = client.post("/api/ai/manual-predict", json={
        "avg_ear": 0.32, "mar": 0.24, "perclos": 0.02, "blink_rate": 3,
        "eye_closure_duration": 0, "head_pitch": 0, "head_yaw": 0, "head_roll": 0,
    })
    assert r1.status_code == 200
    d1 = r1.json()
    assert d1["simulated"] is True
    assert d1["predicted_class"] == "SAFE"
    assert "SAFE" in d1["probabilities"]

    # Severe drowsiness inputs
    r2 = client.post("/api/ai/manual-predict", json={
        "avg_ear": 0.14, "mar": 0.78, "perclos": 0.85, "blink_rate": 2,
        "eye_closure_duration": 22, "head_pitch": 20, "head_yaw": 4, "head_roll": 5,
    })
    assert r2.status_code == 200
    d2 = r2.json()
    assert d2["predicted_class"] in ("NEEDS_ATTENTION", "SEVERE_DROWSINESS")

    # Invalid out-of-range input rejected (422)
    r_bad = client.post("/api/ai/manual-predict", json={
        "avg_ear": -1.0, "mar": 0.2, "perclos": 0.1, "blink_rate": 2,
        "eye_closure_duration": 0, "head_pitch": 0, "head_yaw": 0, "head_roll": 0,
    })
    assert r_bad.status_code == 422

    # Live explanation endpoints
    assert client.get("/api/ai/live-explanation").status_code == 200
    assert client.get("/api/ai/explanation-history").status_code == 200
