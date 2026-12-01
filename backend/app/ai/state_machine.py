"""Driver-state finite state machine with hardware command mapping."""

import time
from enum import Enum
from typing import Optional, Tuple

from app.core.logging_config import get_logger

logger = get_logger(__name__)


class DriverState(str, Enum):
    SAFE = "SAFE"
    NEEDS_ATTENTION = "NEEDS_ATTENTION"
    SEVERE_DROWSINESS = "SEVERE_DROWSINESS"
    MONITORING_UNAVAILABLE = "MONITORING_UNAVAILABLE"
    HARDWARE_DISCONNECTED = "HARDWARE_DISCONNECTED"


# Mapping from driver state to the hardware serial command
_HARDWARE_COMMANDS = {
    DriverState.SAFE: "SET_STATE:SAFE",
    DriverState.NEEDS_ATTENTION: "SET_STATE:ATTENTION",
    DriverState.SEVERE_DROWSINESS: "SET_STATE:CRITICAL",
}


class DriverStateMachine:
    """Deterministic FSM governing the driver's safety state.

    Key rules
    ---------
    * SEVERE always overrides any acknowledgement.
    * ``acknowledge()`` works only in NEEDS_ATTENTION.
    * Returns the hardware command that should be sent on each transition.
    """

    def __init__(self) -> None:
        self._state: DriverState = DriverState.SAFE
        self._acknowledged: bool = False
        self._last_state_change: float = time.time()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def transition(
        self, new_prediction: str, confidence: float
    ) -> Tuple[DriverState, bool, Optional[str]]:
        """Process a smoothed prediction and return (state, changed, hw_command).

        Parameters
        ----------
        new_prediction : str
            Smoothed state label from the temporal analyser.
        confidence : float
            Aggregate confidence.

        Returns
        -------
        (current_state, state_changed, hardware_command_or_None)
        """
        try:
            target = DriverState(new_prediction)
        except ValueError:
            # Unknown label — map to MONITORING_UNAVAILABLE
            target = DriverState.MONITORING_UNAVAILABLE

        previous = self._state
        changed = False
        hw_cmd: Optional[str] = None

        # SEVERE always overrides
        if target == DriverState.SEVERE_DROWSINESS:
            self._acknowledged = False
            if self._state != DriverState.SEVERE_DROWSINESS:
                changed = True
            self._state = DriverState.SEVERE_DROWSINESS

        elif target == DriverState.NEEDS_ATTENTION:
            if self._state != DriverState.NEEDS_ATTENTION:
                self._acknowledged = False
                changed = True
            self._state = DriverState.NEEDS_ATTENTION

        elif target == DriverState.SAFE:
            if self._state != DriverState.SAFE:
                self._acknowledged = False
                changed = True
            self._state = DriverState.SAFE

        elif target in (DriverState.MONITORING_UNAVAILABLE, DriverState.HARDWARE_DISCONNECTED):
            if self._state != target:
                changed = True
            self._state = target

        if changed:
            self._last_state_change = time.time()
            hw_cmd = _HARDWARE_COMMANDS.get(self._state)
            logger.info(
                "State transition: %s → %s (confidence=%.2f, hw_cmd=%s)",
                previous.value,
                self._state.value,
                confidence,
                hw_cmd,
            )

        return (self._state, changed, hw_cmd)

    def acknowledge(self) -> bool:
        """Acknowledge the current alert.

        Only works in NEEDS_ATTENTION; SEVERE cannot be acknowledged.
        Returns True if the acknowledgement was accepted.
        """
        if self._state == DriverState.NEEDS_ATTENTION:
            self._acknowledged = True
            logger.info("Alert acknowledged in NEEDS_ATTENTION state.")
            return True
        logger.warning(
            "Acknowledge rejected — current state is %s", self._state.value
        )
        return False

    def get_state(self) -> DriverState:
        return self._state

    @property
    def is_acknowledged(self) -> bool:
        return self._acknowledged

    @property
    def last_state_change_time(self) -> float:
        return self._last_state_change

    def set_monitoring_unavailable(self) -> None:
        """Transition to MONITORING_UNAVAILABLE."""
        if self._state != DriverState.MONITORING_UNAVAILABLE:
            logger.warning("Monitoring unavailable – transitioning from %s", self._state.value)
            self._state = DriverState.MONITORING_UNAVAILABLE
            self._last_state_change = time.time()

    def set_hardware_disconnected(self) -> None:
        """Transition to HARDWARE_DISCONNECTED."""
        if self._state != DriverState.HARDWARE_DISCONNECTED:
            logger.warning("Hardware disconnected – transitioning from %s", self._state.value)
            self._state = DriverState.HARDWARE_DISCONNECTED
            self._last_state_change = time.time()

    def reset(self) -> None:
        """Reset the state machine to SAFE."""
        self._state = DriverState.SAFE
        self._acknowledged = False
        self._last_state_change = time.time()
