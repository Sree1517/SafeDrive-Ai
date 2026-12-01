"""Unit tests for TemporalAnalyzer."""

from app.ai.temporal_analyzer import TemporalAnalyzer


def test_single_prediction_stays_safe():
    ta = TemporalAnalyzer(window_size=10)
    ta.add_prediction("NEEDS_ATTENTION", 0.8)
    # 1 out of 1 is 100%, let's test brief drowsiness inside a mostly SAFE window
    ta.reset()
    for _ in range(8):
        ta.add_prediction("SAFE", 0.9)
    ta.add_prediction("NEEDS_ATTENTION", 0.8)
    state, _ = ta.get_smoothed_state()
    assert state == "SAFE"


def test_sustained_drowsiness_triggers_attention():
    ta = TemporalAnalyzer(window_size=10)
    for _ in range(5):
        ta.add_prediction("SAFE", 0.9)
    for _ in range(5):
        ta.add_prediction("NEEDS_ATTENTION", 0.85)
    state, conf = ta.get_smoothed_state()
    assert state == "NEEDS_ATTENTION"
    assert conf > 0.0


def test_sustained_severe_escalates():
    ta = TemporalAnalyzer(window_size=10)
    # First move to NEEDS_ATTENTION
    for _ in range(5):
        ta.add_prediction("NEEDS_ATTENTION", 0.85)
    state, _ = ta.get_smoothed_state()
    assert state == "NEEDS_ATTENTION"

    # Now add sustained SEVERE_DROWSINESS
    for _ in range(7):
        ta.add_prediction("SEVERE_DROWSINESS", 0.92)
    state, _ = ta.get_smoothed_state()
    assert state == "SEVERE_DROWSINESS"


def test_recovery_from_severe():
    ta = TemporalAnalyzer(window_size=10)
    for _ in range(10):
        ta.add_prediction("SEVERE_DROWSINESS", 0.9)
    ta.get_smoothed_state()  # -> NEEDS_ATTENTION or SEVERE
    for _ in range(10):
        ta.add_prediction("SEVERE_DROWSINESS", 0.9)
    state, _ = ta.get_smoothed_state()
    assert state == "SEVERE_DROWSINESS"

    # 80% SAFE recovers to SAFE
    for _ in range(10):
        ta.add_prediction("SAFE", 0.95)
    state, _ = ta.get_smoothed_state()
    assert state == "SAFE"


def test_empty_window_returns_safe_zero_conf():
    ta = TemporalAnalyzer(window_size=10)
    state, conf = ta.get_smoothed_state()
    assert state == "SAFE"
    assert conf == 0.0
