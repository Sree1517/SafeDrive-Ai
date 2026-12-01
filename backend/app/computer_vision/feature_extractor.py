"""Feature extraction from MediaPipe face landmarks.

This module computes numeric features only — it does NOT classify drowsiness.
Classification is the job of the ML model / inference engine.
"""

import math
import time
from collections import deque
from typing import Any, Deque, Dict, Optional, Tuple

import numpy as np

from app.core.config import settings
from app.core.logging_config import get_logger

logger = get_logger(__name__)

# ---------------------------------------------------------------------------
# Landmark index constants (MediaPipe 478-point face mesh)
# ---------------------------------------------------------------------------

# Right eye (6-point EAR)
RIGHT_EYE = [33, 160, 158, 133, 153, 144]
# Left eye (6-point EAR)
LEFT_EYE = [362, 385, 387, 263, 373, 380]

# Mouth landmarks for MAR (outer lip vertical + horizontal)
UPPER_LIP = [13]
LOWER_LIP = [14]
LEFT_MOUTH = [78]
RIGHT_MOUTH = [308]
UPPER_LIP_TOP = [82]
LOWER_LIP_BOTTOM = [87]

# Head-pose estimation key points
NOSE_TIP = 1
CHIN = 152
LEFT_EYE_CORNER = 263
RIGHT_EYE_CORNER = 33
LEFT_MOUTH_CORNER = 61
RIGHT_MOUTH_CORNER = 291


def _distance(p1: Tuple[float, float], p2: Tuple[float, float]) -> float:
    """Euclidean distance between two 2-D points."""
    return math.sqrt((p1[0] - p2[0]) ** 2 + (p1[1] - p2[1]) ** 2)


def _landmark_to_point(landmark: Any, fw: int, fh: int) -> Tuple[float, float]:
    """Convert a normalised MediaPipe landmark to pixel coordinates."""
    return (landmark.x * fw, landmark.y * fh)


class FeatureExtractor:
    """Extracts numeric features from face-mesh landmarks.

    Maintains time-bounded rolling buffers for PERCLOS, completed blink events,
    blink duration, and yawn frequency so missing-face gaps or buffer rollovers
    never cause artificial spikes.
    """

    def __init__(
        self,
        window_size: int | None = None,
        window_seconds: float | None = None,
    ) -> None:
        self._explicit_window_size = window_size is not None
        self._window_size = window_size or settings.TEMPORAL_WINDOW_SIZE
        self._window_seconds = window_seconds or settings.TEMPORAL_WINDOW_SECONDS
        max_obs = self._window_size if self._explicit_window_size else max(self._window_size * 10, 300)

        self._ear_history: Deque[float] = deque(maxlen=self._window_size)
        self._eye_closed_history: Deque[Tuple[float, bool]] = deque(maxlen=max_obs)
        self._blink_events: Deque[Tuple[float, float, int]] = deque(maxlen=max_obs)  # (end_ts, duration_s, frames)
        self._yawn_events: Deque[float] = deque(maxlen=max_obs)  # yawn start timestamps

        self._eye_closed_frames: int = 0
        self._eye_closed_start_ts: Optional[float] = None
        self._was_eye_closed: bool = False
        self._was_yawning: bool = False

    # ------------------------------------------------------------------
    # Public
    # ------------------------------------------------------------------

    def on_face_lost(self) -> None:
        """Reset in-progress blink/yawn states when face landmarks are missing.

        Prevents a missing-face gap from being merged into a fake closed-eye
        duration or blink event when the face reappears.
        """
        self._was_eye_closed = False
        self._eye_closed_frames = 0
        self._eye_closed_start_ts = None
        self._was_yawning = False

    def extract(
        self,
        landmarks: Any,
        frame_shape: Tuple[int, ...],
        timestamp: Optional[float] = None,
    ) -> Dict[str, float]:
        """Return a dict of all extracted features.

        Parameters
        ----------
        landmarks : mediapipe NormalizedLandmarkList
        frame_shape : (height, width, channels)
        timestamp : optional epoch seconds (defaults to time.time())
        """
        now = timestamp if timestamp is not None else time.time()
        fh, fw = frame_shape[0], frame_shape[1]
        lm = landmarks.landmark

        # --- EAR ---
        left_ear = self._compute_ear(lm, LEFT_EYE, fw, fh)
        right_ear = self._compute_ear(lm, RIGHT_EYE, fw, fh)
        avg_ear = (left_ear + right_ear) / 2.0

        # --- MAR ---
        mar = self._compute_mar(lm, fw, fh)

        # --- Rolling eye-state & blink tracking ---
        self._ear_history.append(avg_ear)
        eye_closed = avg_ear < settings.EAR_THRESHOLD
        self._eye_closed_history.append((now, eye_closed))

        if eye_closed:
            if not self._was_eye_closed:
                self._was_eye_closed = True
                self._eye_closed_start_ts = now
            self._eye_closed_frames += 1
        else:
            if self._was_eye_closed:
                duration_s = max(0.0, now - (self._eye_closed_start_ts or now))
                # Record completed blink once on eye-reopen (ignore multi-second prolonged closures as blinks)
                if self._eye_closed_frames >= 1 and duration_s <= 1.2:
                    self._blink_events.append((now, duration_s, self._eye_closed_frames))
                self._was_eye_closed = False
                self._eye_closed_start_ts = None
            self._eye_closed_frames = 0

        # --- Yawn tracking ---
        yawn_indicator = 1.0 if mar > settings.MAR_THRESHOLD else 0.0
        is_yawning = yawn_indicator > 0.5
        if is_yawning and not self._was_yawning:
            self._yawn_events.append(now)
            self._was_yawning = True
        elif not is_yawning:
            self._was_yawning = False

        # Prune time-windowed histories when using real timestamps
        cutoff = now - self._window_seconds
        while len(self._eye_closed_history) > 1 and self._eye_closed_history[0][0] < cutoff:
            self._eye_closed_history.popleft()
        while self._blink_events and self._blink_events[0][0] < cutoff:
            self._blink_events.popleft()
        while self._yawn_events and self._yawn_events[0] < cutoff:
            self._yawn_events.popleft()

        # PERCLOS — proportion of valid observations in rolling window with eyes closed
        total_obs = len(self._eye_closed_history)
        closed_obs = sum(1 for _, closed in self._eye_closed_history if closed)
        perclos = closed_obs / max(total_obs, 1)

        # Elapsed time across valid observations in the window
        elapsed_s = (
            max(0.0, self._eye_closed_history[-1][0] - self._eye_closed_history[0][0])
            if total_obs > 1
            else 0.0
        )

        # Blink rate (count in window for ML model) & calibrated blinks/min
        blink_rate = float(len(self._blink_events))
        blink_frequency_per_min = (
            round((len(self._blink_events) / elapsed_s) * 60.0, 1)
            if elapsed_s >= 3.0
            else 0.0
        )
        yawn_frequency_per_min = (
            round((len(self._yawn_events) / elapsed_s) * 60.0, 1)
            if elapsed_s >= 3.0
            else 0.0
        )

        if self._blink_events:
            avg_blink_duration_s = round(
                sum(d for _, d, _ in self._blink_events) / len(self._blink_events), 3
            )
            avg_blink_duration_frames = round(
                sum(f for _, _, f in self._blink_events) / len(self._blink_events), 1
            )
        else:
            avg_blink_duration_s = 0.0
            avg_blink_duration_frames = 0.0

        # Temporal variation (std dev of recent EAR values)
        temporal_variation = (
            float(np.std(list(self._ear_history))) if len(self._ear_history) > 1 else 0.0
        )

        # --- Head pose ---
        head_pitch, head_yaw, head_roll = self._estimate_head_pose(lm, fw, fh)

        return {
            "left_ear": round(left_ear, 4),
            "right_ear": round(right_ear, 4),
            "avg_ear": round(avg_ear, 4),
            "mar": round(mar, 4),
            "blink_rate": blink_rate,
            "eye_closure_duration": float(self._eye_closed_frames),
            "perclos": round(perclos, 4),
            "head_pitch": round(head_pitch, 4),
            "head_yaw": round(head_yaw, 4),
            "head_roll": round(head_roll, 4),
            "yawn_indicator": yawn_indicator,
            "temporal_variation": round(temporal_variation, 4),
            # Calibrated telemetry metrics for dashboard & logging
            "blink_frequency_per_min": blink_frequency_per_min,
            "yawn_frequency_per_min": yawn_frequency_per_min,
            "avg_blink_duration_s": avg_blink_duration_s,
            "avg_blink_duration_frames": avg_blink_duration_frames,
        }

    def reset(self) -> None:
        """Clear all internal buffers."""
        self._ear_history.clear()
        self._eye_closed_history.clear()
        self._blink_events.clear()
        self._yawn_events.clear()
        self._eye_closed_frames = 0
        self._eye_closed_start_ts = None
        self._was_eye_closed = False
        self._was_yawning = False

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _compute_ear(
        lm: Any, eye_indices: list, fw: int, fh: int
    ) -> float:
        """Standard 6-point Eye Aspect Ratio.

        EAR = (|p2-p6| + |p3-p5|) / (2 * |p1-p4|)
        """
        pts = [_landmark_to_point(lm[i], fw, fh) for i in eye_indices]
        vertical_1 = _distance(pts[1], pts[5])
        vertical_2 = _distance(pts[2], pts[4])
        horizontal = _distance(pts[0], pts[3])
        if horizontal == 0:
            return 0.0
        return (vertical_1 + vertical_2) / (2.0 * horizontal)

    @staticmethod
    def _compute_mar(lm: Any, fw: int, fh: int) -> float:
        """Mouth Aspect Ratio.

        MAR = (|upper_top - lower_bottom|) / (|left - right|)
        """
        upper = _landmark_to_point(lm[UPPER_LIP_TOP[0]], fw, fh)
        lower = _landmark_to_point(lm[LOWER_LIP_BOTTOM[0]], fw, fh)
        left = _landmark_to_point(lm[LEFT_MOUTH[0]], fw, fh)
        right = _landmark_to_point(lm[RIGHT_MOUTH[0]], fw, fh)

        vertical = _distance(upper, lower)
        horizontal = _distance(left, right)
        if horizontal == 0:
            return 0.0
        return vertical / horizontal

    @staticmethod
    def _estimate_head_pose(
        lm: Any, fw: int, fh: int
    ) -> Tuple[float, float, float]:
        """Rough head-pose estimation from key landmarks (pitch, yaw, roll) in degrees.

        Normalises roll into [-90, 90] so level eyes always read ~0 deg regardless
        of camera mirroring.
        """
        nose = _landmark_to_point(lm[NOSE_TIP], fw, fh)
        chin = _landmark_to_point(lm[CHIN], fw, fh)
        left_eye = _landmark_to_point(lm[LEFT_EYE_CORNER], fw, fh)
        right_eye = _landmark_to_point(lm[RIGHT_EYE_CORNER], fw, fh)

        # Yaw — horizontal asymmetry between nose and midpoint of eyes
        eye_mid_x = (left_eye[0] + right_eye[0]) / 2.0
        face_width = _distance(left_eye, right_eye)
        if face_width == 0:
            return (0.0, 0.0, 0.0)

        yaw_ratio = (nose[0] - eye_mid_x) / face_width
        yaw = math.degrees(math.atan2(yaw_ratio, 1.0))

        # Pitch — vertical angle nose–chin relative to face height
        face_height = _distance(nose, chin)
        if face_height == 0:
            return (0.0, round(yaw, 2), 0.0)
        nose_chin_ratio = (chin[1] - nose[1]) / face_height
        pitch = math.degrees(math.atan2(nose_chin_ratio - 1.0, 1.0))

        # Roll — angle of the line connecting the two eyes, wrapped to [-90, 90]
        dy = right_eye[1] - left_eye[1]
        dx = right_eye[0] - left_eye[0]
        roll = math.degrees(math.atan2(dy, dx))
        if roll > 90.0:
            roll -= 180.0
        elif roll < -90.0:
            roll += 180.0

        return (round(pitch, 2), round(yaw, 2), round(roll, 2))
