"""Thread-safe webcam capture manager."""

import threading
import time
from enum import Enum
from typing import Optional

import cv2
import numpy as np

from app.core.logging_config import get_logger

logger = get_logger(__name__)


class WebcamStatus(str, Enum):
    RUNNING = "RUNNING"
    STOPPED = "STOPPED"
    ERROR = "ERROR"
    CAMERA_UNAVAILABLE = "CAMERA_UNAVAILABLE"


class WebcamManager:
    """Manages a webcam device in a background thread for non-blocking frame capture."""

    def __init__(self) -> None:
        self._cap: Optional[cv2.VideoCapture] = None
        self._frame: Optional[np.ndarray] = None
        self._lock = threading.Lock()
        self._thread: Optional[threading.Thread] = None
        self._running = False
        self._status: WebcamStatus = WebcamStatus.STOPPED
        self._device_index: int = 0

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def start(self, device_index: int = 0) -> bool:
        """Open the camera and start the capture thread. Returns success."""
        if self._running:
            logger.warning("WebcamManager already running.")
            return True

        self._device_index = device_index
        self._cap = cv2.VideoCapture(device_index)

        if not self._cap.isOpened():
            logger.error("Cannot open camera at index %s", device_index)
            self._status = WebcamStatus.CAMERA_UNAVAILABLE
            self._cap.release()
            self._cap = None
            return False

        self._running = True
        self._status = WebcamStatus.RUNNING
        self._thread = threading.Thread(target=self._capture_loop, daemon=True, name="webcam-capture")
        self._thread.start()
        logger.info("Webcam started on device %s", device_index)
        return True

    def stop(self) -> None:
        """Stop the capture thread and release the camera."""
        self._running = False
        if self._thread is not None:
            self._thread.join(timeout=3.0)
            self._thread = None
        if self._cap is not None:
            self._cap.release()
            self._cap = None
        with self._lock:
            self._frame = None
        self._status = WebcamStatus.STOPPED
        logger.info("Webcam stopped.")

    def get_frame(self) -> Optional[np.ndarray]:
        """Return the latest captured frame (thread-safe copy), or None."""
        with self._lock:
            if self._frame is not None:
                return self._frame.copy()
        return None

    @property
    def is_running(self) -> bool:
        return self._running and self._status == WebcamStatus.RUNNING

    @property
    def status(self) -> WebcamStatus:
        return self._status

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    def _capture_loop(self) -> None:
        """Background loop that continuously grabs frames."""
        while self._running:
            try:
                if self._cap is None or not self._cap.isOpened():
                    self._status = WebcamStatus.ERROR
                    logger.error("Camera lost — stopping capture loop.")
                    self._running = False
                    break

                ret, frame = self._cap.read()
                if not ret:
                    logger.warning("Failed to read frame.")
                    time.sleep(0.05)
                    continue

                with self._lock:
                    self._frame = frame

            except Exception as exc:
                logger.exception("Webcam capture error: %s", exc)
                self._status = WebcamStatus.ERROR
                self._running = False
                break

            # Small sleep to avoid pegging the CPU
            time.sleep(0.005)

        logger.debug("Capture loop exited.")
