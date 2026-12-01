"""Tests for ArduinoSerialManager (SIMULATED serial interface)."""

import queue
from unittest.mock import patch
from app.hardware.serial_manager import ArduinoSerialManager


class FakeSerial:
    """Thread-safe simulated serial port for testing ArduinoSerialManager."""

    def __init__(self, *args, **kwargs):
        self.is_open = True
        self._rx = queue.Queue()
        self.writes = []

    @property
    def in_waiting(self) -> int:
        return self._rx.qsize()

    def write(self, data: bytes):
        cmd = data.decode("utf-8").strip()
        self.writes.append(cmd)
        ack_map = {
            "PING": b"ACK:PING\n",
            "SET_STATE:SAFE": b"ACK:SAFE\n",
            "SET_STATE:ATTENTION": b"ACK:ATTENTION\n",
            "SET_STATE:CRITICAL": b"ACK:CRITICAL\n",
            "STOP": b"ACK:STOP\n",
        }
        if cmd in ack_map:
            self._rx.put(ack_map[cmd])

    def flush(self):
        pass

    def readline(self) -> bytes:
        try:
            return self._rx.get(timeout=0.1)
        except queue.Empty:
            return b""

    def close(self):
        self.is_open = False


def test_invalid_command_rejected():
    sm = ArduinoSerialManager()
    assert sm.send_command("INVALID_CMD") is None


def test_disconnected_send_returns_none():
    sm = ArduinoSerialManager()
    assert sm.is_connected is False
    assert sm.send_command("SET_STATE:SAFE") is None


def test_simulated_serial_commands_and_duplicate_prevention():
    """SIMULATED serial test using FakeSerial."""
    fake_serial = FakeSerial()

    with patch("app.hardware.serial_manager.serial.Serial", return_value=fake_serial), \
         patch("app.hardware.serial_manager.time.sleep"):
        sm = ArduinoSerialManager()
        assert sm.connect("COM99", 9600) is True
        assert sm.is_connected is True
        assert sm.status == "CONNECTED"

        # SAFE
        ack1 = sm.send_command("SET_STATE:SAFE")
        assert ack1 == "ACK:SAFE"
        assert sm.hardware_state["motor"] == "ON"
        assert sm.hardware_state["green_led"] == "ON"
        assert sm.hardware_state["buzzer"] == "OFF"

        # Duplicate SAFE should be suppressed (no extra write)
        writes_before = len(fake_serial.writes)
        ack_dup = sm.send_command("SET_STATE:SAFE")
        assert ack_dup == "ACK:SAFE"
        assert len(fake_serial.writes) == writes_before

        # ATTENTION
        ack2 = sm.send_command("SET_STATE:ATTENTION")
        assert ack2 == "ACK:ATTENTION"
        assert sm.hardware_state["motor"] == "ON"
        assert sm.hardware_state["green_led"] == "BLINKING"
        assert sm.hardware_state["red_led"] == "BLINKING"
        assert sm.hardware_state["buzzer"] == "ON"

        # CRITICAL
        ack3 = sm.send_command("SET_STATE:CRITICAL")
        assert ack3 == "ACK:CRITICAL"
        assert sm.hardware_state["motor"] == "OFF"
        assert sm.hardware_state["relay"] == "OFF"
        assert sm.hardware_state["green_led"] == "OFF"
        assert sm.hardware_state["red_led"] == "BLINKING"
        assert sm.hardware_state["buzzer"] == "ON"

        sm.disconnect()
        assert sm.is_connected is False
        assert sm.status == "DISCONNECTED"


def test_sync_requires_matching_ack_and_disconnect_resets_suppression():
    """Verify ACK validation, sync tracking, and disconnect reset."""
    with patch("app.hardware.serial_manager.serial.Serial", side_effect=lambda *a, **kw: FakeSerial()), \
         patch("app.hardware.serial_manager.time.sleep"):
        sm = ArduinoSerialManager()
        assert sm.connect("COM99", 9600) is True

        # Transition through all 3 states and verify sync tracking
        for cmd, expected_state in [
            ("SET_STATE:SAFE", "SAFE"),
            ("SET_STATE:ATTENTION", "ATTENTION"),
            ("SET_STATE:CRITICAL", "CRITICAL"),
        ]:
            ack = sm.send_command(cmd)
            assert ack == f"ACK:{expected_state}"
            st = sm.get_status_dict()
            assert st["requested_state"] == expected_state
            assert st["acknowledged_state"] == expected_state
            assert st["synchronized"] is True
            assert st["last_command_timestamp"] is not None
            assert st["last_ack_timestamp"] is not None

        # Disconnect must clear _last_command / sync state so reconnect does not suppress SAFE
        sm.disconnect()
        assert sm.get_status_dict()["synchronized"] is False
        assert sm.connect("COM99", 9600) is True
        ack_after = sm.send_command("SET_STATE:SAFE")
        assert ack_after == "ACK:SAFE"
        assert sm.get_status_dict()["synchronized"] is True
