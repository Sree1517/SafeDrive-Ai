"""Unit tests for DriverStateMachine."""

from app.ai.state_machine import DriverState, DriverStateMachine


def test_initial_state():
    sm = DriverStateMachine()
    assert sm.get_state() == DriverState.SAFE
    assert sm.is_acknowledged is False


def test_safe_to_needs_attention():
    sm = DriverStateMachine()
    state, changed, cmd = sm.transition("NEEDS_ATTENTION", 0.85)
    assert state == DriverState.NEEDS_ATTENTION
    assert changed is True
    assert cmd == "SET_STATE:ATTENTION"


def test_needs_attention_to_safe():
    sm = DriverStateMachine()
    sm.transition("NEEDS_ATTENTION", 0.8)
    state, changed, cmd = sm.transition("SAFE", 0.9)
    assert state == DriverState.SAFE
    assert changed is True
    assert cmd == "SET_STATE:SAFE"


def test_needs_attention_acknowledgement():
    sm = DriverStateMachine()
    sm.transition("NEEDS_ATTENTION", 0.8)
    assert sm.acknowledge() is True
    assert sm.is_acknowledged is True

    # Cannot acknowledge while SAFE
    sm.reset()
    assert sm.acknowledge() is False


def test_acknowledgement_continues_monitoring_and_new_warning():
    sm = DriverStateMachine()
    sm.transition("NEEDS_ATTENTION", 0.8)
    assert sm.acknowledge() is True
    # Recovery to SAFE clears acknowledgement
    sm.transition("SAFE", 0.95)
    assert sm.is_acknowledged is False
    # New warning re-triggers unacknowledged NEEDS_ATTENTION
    state, changed, cmd = sm.transition("NEEDS_ATTENTION", 0.85)
    assert state == DriverState.NEEDS_ATTENTION
    assert changed is True
    assert sm.is_acknowledged is False
    assert cmd == "SET_STATE:ATTENTION"


def test_needs_attention_to_severe():
    sm = DriverStateMachine()
    sm.transition("NEEDS_ATTENTION", 0.8)
    state, changed, cmd = sm.transition("SEVERE_DROWSINESS", 0.92)
    assert state == DriverState.SEVERE_DROWSINESS
    assert changed is True
    assert cmd == "SET_STATE:CRITICAL"


def test_acknowledgement_overridden_by_severe():
    """CRITICAL RULE: SEVERE_DROWSINESS must ALWAYS override acknowledgement."""
    sm = DriverStateMachine()
    sm.transition("NEEDS_ATTENTION", 0.8)
    assert sm.acknowledge() is True
    assert sm.is_acknowledged is True

    state, changed, cmd = sm.transition("SEVERE_DROWSINESS", 0.95)
    assert state == DriverState.SEVERE_DROWSINESS
    assert changed is True
    assert sm.is_acknowledged is False
    assert cmd == "SET_STATE:CRITICAL"

    # Acknowledge must be rejected while in SEVERE_DROWSINESS
    assert sm.acknowledge() is False


def test_severe_to_recovery():
    sm = DriverStateMachine()
    sm.transition("SEVERE_DROWSINESS", 0.95)
    state, changed, cmd = sm.transition("NEEDS_ATTENTION", 0.75)
    assert state == DriverState.NEEDS_ATTENTION
    assert changed is True
    assert cmd == "SET_STATE:ATTENTION"


def test_monitoring_unavailable_and_hardware_disconnected():
    sm = DriverStateMachine()
    sm.set_monitoring_unavailable()
    assert sm.get_state() == DriverState.MONITORING_UNAVAILABLE

    sm.set_hardware_disconnected()
    assert sm.get_state() == DriverState.HARDWARE_DISCONNECTED
