"""Face detection using MediaPipe Face Mesh (with graceful fallback for MediaPipe >= 1.x)."""

from enum import Enum
from typing import Optional, Any

import cv2
import numpy as np
import mediapipe as mp

from app.core.logging_config import get_logger

logger = get_logger(__name__)


class FaceDetectorStatus(str, Enum):
    FACE_DETECTED = "FACE_DETECTED"
    FACE_NOT_DETECTED = "FACE_NOT_DETECTED"
    DETECTOR_UNAVAILABLE = "DETECTOR_UNAVAILABLE"


class FaceDetector:
    """Detects facial landmarks using MediaPipe Face Mesh."""

    def __init__(self) -> None:
        self._face_mesh: Optional[Any] = None
        self._mp_face_mesh: Optional[Any] = None
        self._mp_drawing: Optional[Any] = None
        self._mp_drawing_styles: Optional[Any] = None
        self._status: FaceDetectorStatus = FaceDetectorStatus.FACE_NOT_DETECTED

        if hasattr(mp, "solutions") and hasattr(mp.solutions, "face_mesh"):
            self._mp_face_mesh = mp.solutions.face_mesh
            self._mp_drawing = mp.solutions.drawing_utils
            self._mp_drawing_styles = mp.solutions.drawing_styles
            self._face_mesh = self._mp_face_mesh.FaceMesh(
                max_num_faces=1,
                refine_landmarks=True,
                min_detection_confidence=0.5,
                min_tracking_confidence=0.5,
            )
        else:
            logger.warning(
                "mediapipe.solutions.face_mesh is unavailable in mediapipe %s — "
                "install mediapipe==0.10.8 on Python 3.10/3.11 for live FaceMesh detection.",
                getattr(mp, "__version__", "unknown"),
            )
            self._status = FaceDetectorStatus.DETECTOR_UNAVAILABLE

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def detect(self, frame: np.ndarray) -> Optional[Any]:
        """Run face mesh on a BGR frame. Returns landmarks or None."""
        if self._face_mesh is None:
            self._status = FaceDetectorStatus.DETECTOR_UNAVAILABLE
            return None

        try:
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            rgb.flags.writeable = False
            results = self._face_mesh.process(rgb)

            if results.multi_face_landmarks and len(results.multi_face_landmarks) > 0:
                self._status = FaceDetectorStatus.FACE_DETECTED
                return results.multi_face_landmarks[0]

            self._status = FaceDetectorStatus.FACE_NOT_DETECTED
            return None

        except Exception as exc:
            logger.exception("Face detection error: %s", exc)
            self._status = FaceDetectorStatus.FACE_NOT_DETECTED
            return None

    def draw_landmarks(self, frame: np.ndarray, landmarks: Any) -> np.ndarray:
        """Draw face mesh landmarks on the frame and return it."""
        if self._mp_drawing is None or self._mp_face_mesh is None:
            return frame

        try:
            annotated = frame.copy()
            self._mp_drawing.draw_landmarks(
                image=annotated,
                landmark_list=landmarks,
                connections=self._mp_face_mesh.FACEMESH_TESSELATION,
                landmark_drawing_spec=None,
                connection_drawing_spec=self._mp_drawing_styles.get_default_face_mesh_tesselation_style(),
            )
            self._mp_drawing.draw_landmarks(
                image=annotated,
                landmark_list=landmarks,
                connections=self._mp_face_mesh.FACEMESH_CONTOURS,
                landmark_drawing_spec=None,
                connection_drawing_spec=self._mp_drawing_styles.get_default_face_mesh_contours_style(),
            )
            return annotated
        except Exception as exc:
            logger.exception("Error drawing landmarks: %s", exc)
            return frame

    @property
    def status(self) -> FaceDetectorStatus:
        return self._status

    def close(self) -> None:
        """Release MediaPipe resources."""
        if self._face_mesh is not None:
            self._face_mesh.close()
