"""Arduino serial communication manager.

Handles USB serial communication with the Arduino UNO for hardware control.
Protocol: SET_STATE:<state>, PING, STOP → ACK:<state>, ACK:PING, ERR:<msg>
"""

from datetime import datetime, timezone
import threading
import time
import logging
from typing import Optional

logger = logging.getLogger(__name__)

# Explicit AI effective-state -> Arduino command mapping
AI_STATE_TO_ARDUINO_COMMAND = {
    "SAFE": "SET_STATE:SAFE",
    "NEEDS_ATTENTION": "SET_STATE:ATTENTION",
    "ATTENTION": "SET_STATE:ATTENTION",
    "SEVERE_DROWSINESS": "SET_STATE:CRITICAL",
    "CRITICAL": "SET_STATE:CRITICAL",
}


def map_ai_state_to_arduino_command(effective_state: str) -> Optional[str]:
    """Map a final effective AI state to a valid Arduino serial command."""
    return AI_STATE_TO_ARDUINO_COMMAND.get(str(effective_state).upper())

try:
    import serial
    import serial.tools.list_ports
    SERIAL_AVAILABLE = True
except ImportError:
    SERIAL_AVAILABLE = False
    logger.warning("pyserial not installed – Arduino communication disabled")


class ArduinoSerialManager:
    """Manages serial communication with the Arduino UNO."""

    VALID_COMMANDS = {
        "SET_STATE:SAFE",
        "SET_STATE:ATTENTION",
        "SET_STATE:CRITICAL",
        "PING",
        "STOP",
    }

    EXPECTED_ACKS = {
        "SET_STATE:SAFE": "ACK:SAFE",
        "SET_STATE:ATTENTION": "ACK:ATTENTION",
        "SET_STATE:CRITICAL": "ACK:CRITICAL",
        "PING": "ACK:PING",
        "STOP": "ACK:STOP",
    }

    def __init__(self):
        self._serial: Optional[serial.Serial] = None if SERIAL_AVAILABLE else None
        self._port: Optional[str] = None
        self._baud: int = 9600
        self._connected: bool = False
        self._lock = threading.Lock()
        self._last_command: Optional[str] = None
        self._last_ack: Optional[str] = None
        self._requested_state: Optional[str] = None
        self._acknowledged_state: Optional[str] = None
        self._pending_command: Optional[str] = None
        self._pending_seq: int = 0
        self._last_timeout: bool = False
        self._reconnecting: bool = False
        self._manual_override: bool = False
        self._last_command_timestamp: Optional[str] = None
        self._last_ack_timestamp: Optional[str] = None
        self._last_error: Optional[str] = None
        self._read_thread: Optional[threading.Thread] = None
        self._worker_thread: Optional[threading.Thread] = None
        self._cmd_event = threading.Event()
        self._running: bool = False
        self._status: str = "DISCONNECTED"
        self._reconnect_thread: Optional[threading.Thread] = None
        self._auto_reconnect: bool = False
        # Hardware state tracking
        self._hardware_state = {
            "motor": "UNKNOWN",
            "relay": "UNKNOWN",
            "green_led": "UNKNOWN",
            "red_led": "UNKNOWN",
            "buzzer": "UNKNOWN",
        }

    @property
    def is_connected(self) -> bool:
        return self._connected

    @property
    def status(self) -> str:
        return self._status

    @property
    def last_ack(self) -> Optional[str]:
        return self._last_ack

    @property
    def hardware_state(self) -> dict:
        return self._hardware_state.copy()

    @property
    def port(self) -> Optional[str]:
        return self._port

    @staticmethod
    def list_ports() -> list:
        """List available serial ports."""
        if not SERIAL_AVAILABLE:
            return []
        try:
            ports = serial.tools.list_ports.comports()
            return [{"port": p.device, "description": p.description} for p in ports]
        except Exception as exc:
            logger.error("Error listing serial ports: %s", exc)
            return []

    def connect(self, port: str, baud: int = 9600) -> bool:
        """Connect to Arduino on the given serial port."""
        if not SERIAL_AVAILABLE:
            logger.error("pyserial not available")
            self._status = "ERROR"
            return False

        with self._lock:
            if self._connected:
                logger.info("Already connected to %s", self._port)
                return True

            self._port = port
            self._baud = baud

            try:
                self._serial = serial.Serial(
                    port=port,
                    baudrate=baud,
                    timeout=2,
                    write_timeout=2,
                )
                time.sleep(2)  # Wait for Arduino reset after serial connect
                self._connected = True
                self._status = "CONNECTED"
                # Drain any startup banner (e.g., "READY") before pinging
                while self._serial.in_waiting:
                    self._serial.readline()

                # Ping to verify before starting background reader
                self._do_send("PING")

                # Start background reader and non-blocking command worker
                self._running = True
                logger.info("Connected to Arduino on %s @ %d baud", port, baud)

                self._read_thread = threading.Thread(
                    target=self._read_loop, daemon=True, name="ArduinoReader"
                )
                self._read_thread.start()

                self._worker_thread = threading.Thread(
                    target=self._command_worker_loop, daemon=True, name="ArduinoCmdWorker"
                )
                self._worker_thread.start()
                return True

            except serial.SerialException as exc:
                logger.error("Failed to connect to %s: %s", port, exc)
                self._status = "ERROR"
                self._connected = False
                return False

    def disconnect(self):
        """Disconnect from Arduino."""
        with self._lock:
            self._running = False
            self._auto_reconnect = False
            if self._serial and self._serial.is_open:
                try:
                    self._do_send("STOP")
                    time.sleep(0.1)
                    self._serial.close()
                except Exception as exc:
                    logger.error("Error closing serial: %s", exc)
            self._connected = False
            self._status = "DISCONNECTED"
            self._reconnecting = False
            self._last_command = None
            self._requested_state = None
            self._acknowledged_state = None
            self._pending_command = None
            self._last_timeout = False
            self._cmd_event.set()
            self._hardware_state = {k: "OFF" for k in self._hardware_state}
            logger.info("Disconnected from Arduino")

    def enqueue_command(self, command: str) -> None:
        """Non-blocking: queue latest command for the background serial worker.

        If a newer command arrives before an older pending command is sent, the
        older pending command is superseded so stale commands never overwrite
        newer states.
        """
        if command not in self.VALID_COMMANDS:
            self._last_error = f"Invalid command: {command}"
            return
        if not self._connected:
            return
        if (
            command.startswith("SET_STATE:")
            and self._pending_command is None
            and command == self._last_command
            and self._acknowledged_state == command.split(":", 1)[1]
            and not self._last_timeout
        ):
            return

        self._pending_seq += 1
        self._pending_command = command
        if command.startswith("SET_STATE:"):
            self._requested_state = command.split(":", 1)[1]
        elif command == "STOP":
            self._requested_state = "IDLE"
        self._cmd_event.set()

    def _command_worker_loop(self):
        """Background thread transmitting the latest queued command without blocking inference."""
        while self._running:
            self._cmd_event.wait(timeout=0.5)
            self._cmd_event.clear()
            while self._running and self._pending_command and self._connected:
                cmd = self._pending_command
                seq = self._pending_seq
                # Clear pending slot before sending; if a newer command arrives during _do_send,
                # _pending_command will be populated again with a higher _pending_seq.
                self._pending_command = None
                self.send_command(cmd, _expected_seq=seq)

    def send_command(self, command: str, _expected_seq: Optional[int] = None) -> Optional[str]:
        """Send a command to Arduino and return the validated ACK (or None on failure).

        Serializes all commands with _lock. Only suppresses duplicate SET_STATE:*
        commands if that exact state was already acknowledged by the Arduino.
        """
        if command not in self.VALID_COMMANDS:
            self._last_error = f"Invalid command: {command}"
            logger.warning("Invalid command: %s", command)
            return None

        # Only suppress duplicate state command if it was already acknowledged
        if (
            command.startswith("SET_STATE:")
            and command == self._last_command
            and self._acknowledged_state == command.split(":", 1)[1]
        ):
            logger.debug("Duplicate acknowledged command suppressed: %s", command)
            return self._last_ack

        if not self._connected:
            self._last_error = f"Not connected – cannot send {command}"
            logger.warning("Not connected – cannot send %s", command)
            return None

        with self._lock:
            self._last_command = command
            self._last_command_timestamp = datetime.now(timezone.utc).isoformat()
            if command.startswith("SET_STATE:"):
                self._requested_state = command.split(":", 1)[1]
            elif command == "STOP":
                self._requested_state = "IDLE"

            result = self._do_send(command)
            expected_ack = self.EXPECTED_ACKS.get(command)
            if result == expected_ack:
                self._last_error = None
                self._last_timeout = False
                self._last_ack_timestamp = datetime.now(timezone.utc).isoformat()
                # Ignore stale ACK if a newer command superseded this one
                if _expected_seq is not None and _expected_seq != self._pending_seq:
                    logger.info("Superseded ACK %s ignored (newer command pending)", result)
                    return result
                if command.startswith("SET_STATE:"):
                    self._acknowledged_state = command.split(":", 1)[1]
                elif command == "STOP":
                    self._acknowledged_state = "IDLE"
                self._update_hardware_state(command)
                return result

            if result and result.startswith("ERR:"):
                self._last_timeout = False
                self._last_error = f"Arduino error for {command}: {result}"
            elif result:
                self._last_timeout = False
                self._last_error = f"Unexpected response for {command}: {result} (expected {expected_ack})"
            else:
                self._last_timeout = True
                self._last_error = f"Acknowledgement timeout waiting for {expected_ack} on {command}"
            logger.warning(self._last_error)
            return None

    def _do_send(self, command: str) -> Optional[str]:
        """Low-level send (must hold _lock or be called from init)."""
        expected_ack = self.EXPECTED_ACKS.get(command)
        try:
            if not self._serial or not self._serial.is_open:
                self._last_error = "Serial port is not open"
                return None

            # Drain stale unread lines before transmitting to avoid reading old ACKs
            while self._serial.in_waiting:
                stale = self._serial.readline().decode("utf-8", errors="replace").strip()
                if stale:
                    logger.debug("Drained stale serial line before %s: %s", command, stale)

            msg = (command + "\n").encode("utf-8")
            self._serial.write(msg)
            self._serial.flush()
            logger.debug("Sent: %s", command)

            # Wait briefly for matching ACK (ignore startup READY or stale ACKs)
            deadline = time.time() + 1.5
            while time.time() < deadline:
                if self._serial.in_waiting:
                    line = self._serial.readline().decode("utf-8", errors="replace").strip()
                    if line:
                        if line == "READY":
                            logger.debug("Ignored startup banner: %s", line)
                            continue
                        self._last_ack = line
                        logger.debug("Received: %s", line)
                        if expected_ack is None or line == expected_ack or line.startswith("ERR:"):
                            return line
                        logger.debug("Ignoring mismatched ACK %s while waiting for %s", line, expected_ack)
                time.sleep(0.05)
            logger.warning("No ACK received for %s", command)
            return None

        except serial.SerialException as exc:
            self._last_error = f"Serial error sending {command}: {exc}"
            logger.error(self._last_error)
            self._connected = False
            self._status = "ERROR"
            return None

    def _read_loop(self):
        """Background thread reading unsolicited serial data."""
        while self._running:
            try:
                if self._lock.acquire(blocking=False):
                    try:
                        if self._serial and self._serial.is_open and self._serial.in_waiting:
                            line = self._serial.readline().decode("utf-8", errors="replace").strip()
                            if line:
                                self._last_ack = line
                                logger.debug("Async received: %s", line)
                    finally:
                        self._lock.release()
                time.sleep(0.05)
            except serial.SerialException:
                logger.error("Serial read error – connection lost")
                self._connected = False
                self._status = "DISCONNECTED"
                if self._auto_reconnect:
                    self._attempt_reconnect()
                break
            except Exception as exc:
                logger.error("Reader thread error: %s", exc)
                time.sleep(0.5)

    def _attempt_reconnect(self):
        """Try to reconnect periodically."""
        self._reconnecting = True
        while self._auto_reconnect and not self._connected:
            logger.info("Attempting reconnect to %s ...", self._port)
            try:
                if self._serial:
                    try:
                        self._serial.close()
                    except Exception:
                        pass
                self._serial = serial.Serial(
                    port=self._port,
                    baudrate=self._baud,
                    timeout=2,
                    write_timeout=2,
                )
                time.sleep(2)
                self._connected = True
                self._status = "CONNECTED"
                self._reconnecting = False
                self._running = True
                logger.info("Reconnected to %s", self._port)
                self._read_thread = threading.Thread(
                    target=self._read_loop, daemon=True, name="ArduinoReader"
                )
                self._read_thread.start()
                if not self._worker_thread or not self._worker_thread.is_alive():
                    self._worker_thread = threading.Thread(
                        target=self._command_worker_loop, daemon=True, name="ArduinoCmdWorker"
                    )
                    self._worker_thread.start()
                return
            except Exception:
                time.sleep(5)
        self._reconnecting = False

    def enable_auto_reconnect(self):
        self._auto_reconnect = True

    def _update_hardware_state(self, command: str):
        """Update internal hardware state tracking based on command sent."""
        if command == "SET_STATE:SAFE":
            self._hardware_state.update({
                "motor": "ON", "relay": "ON",
                "green_led": "ON", "red_led": "OFF", "buzzer": "OFF",
            })
        elif command == "SET_STATE:ATTENTION":
            self._hardware_state.update({
                "motor": "ON", "relay": "ON",
                "green_led": "BLINKING", "red_led": "BLINKING", "buzzer": "ON",
            })
        elif command == "SET_STATE:CRITICAL":
            self._hardware_state.update({
                "motor": "OFF", "relay": "OFF",
                "green_led": "OFF", "red_led": "BLINKING", "buzzer": "ON",
            })
        elif command == "STOP":
            self._hardware_state = {k: "OFF" for k in self._hardware_state}

    def get_status_dict(self) -> dict:
        """Return a JSON-friendly status snapshot."""
        if not self._connected:
            sync_status = "HARDWARE UNAVAILABLE"
            conn_status = "RECONNECTING" if self._reconnecting else "DISCONNECTED"
        elif self._pending_command is not None:
            sync_status = "COMMAND PENDING"
            conn_status = "CONNECTED"
        elif self._last_timeout:
            sync_status = "ACKNOWLEDGEMENT TIMEOUT"
            conn_status = "CONNECTED"
        elif self._requested_state is not None and self._acknowledged_state == self._requested_state:
            sync_status = "SYNCHRONIZED"
            conn_status = "CONNECTED"
        else:
            sync_status = "OUT OF SYNC"
            conn_status = "CONNECTED"

        synchronized = sync_status == "SYNCHRONIZED"
        return {
            "connected": self._connected,
            "status": conn_status,
            "sync_status": sync_status,
            "port": self._port,
            "baud": self._baud,
            "last_command": self._last_command,
            "last_ack": self._last_ack,
            "pending_command": self._pending_command,
            "manual_override": self._manual_override,
            "requested_state": self._requested_state,
            "acknowledged_state": self._acknowledged_state,
            "last_command_timestamp": self._last_command_timestamp,
            "last_ack_timestamp": self._last_ack_timestamp,
            "last_error": self._last_error,
            "synchronized": synchronized,
            "hardware": self._hardware_state.copy(),
            "available_ports": self.list_ports(),
        }
