"""Temporal smoothing, recent behaviour analysis, and explainable AI summaries."""

import time
from collections import deque
from typing import Any, Dict, List, Optional, Tuple

from app.core.config import settings
from app.core.logging_config import get_logger

logger = get_logger(__name__)


class TemporalAnalyzer:
    """Rolling-window smoother that prevents jittery state transitions.

    Rules
    -----
    * Uses a time-bounded rolling window (default 12s) without capping at 30 frames.
    * Uses rolling model class probabilities (when available) + label ratios.
    * SAFE → NEEDS_ATTENTION  : drowsiness ratio >= ATTENTION_THRESHOLD (40 %) or
      rolling non-safe probability >= 0.45.
    * NEEDS_ATTENTION → SEVERE: drowsiness ratio >= SEVERE_THRESHOLD (60 %),
      rolling severe probability >= 0.55, or sustained high-confidence critical prediction
      (suppressed if it is only a brief head turn/nod while eyes remain open).
    * SEVERE / NEEDS_ATTENTION → SAFE: sustained safe ratio >= 70 % (and mean P(SAFE) >= 0.60
      when probabilities are provided).
    * Missing face observations are never pushed as SAFE.
    """

    _RECOVERY_RATIO = 0.70  # 70 % safe in window to recover

    def __init__(
        self,
        window_size: int | None = None,
        min_warmup: int | None = None,
        window_seconds: float | None = None,
    ) -> None:
        self._explicit_window_size = window_size is not None
        self._window_seconds = window_seconds or settings.TEMPORAL_WINDOW_SECONDS
        self._window_size = window_size or max(
            int(self._window_seconds * settings.MONITORING_FPS * 2), 300
        )
        self._min_warmup = min(
            min_warmup if min_warmup is not None else settings.MIN_WARMUP_OBSERVATIONS,
            self._window_size,
        )
        self._predictions: deque[Dict[str, Any]] = deque(maxlen=self._window_size)
        self._current_state: str = "SAFE"
        self._last_confirmed: bool = False
        self._brief_head_suppressed: bool = False

    # ------------------------------------------------------------------
    # Public
    # ------------------------------------------------------------------

    def add_prediction(
        self,
        label: str,
        confidence: float,
        features: Optional[Dict[str, float]] = None,
        timestamp: Optional[float] = None,
        probabilities: Optional[Dict[str, float]] = None,
    ) -> None:
        """Push a new per-frame prediction into the rolling window."""
        now = timestamp if timestamp is not None else time.time()
        self._predictions.append(
            {
                "label": label,
                "confidence": float(confidence),
                "features": dict(features or {}),
                "probabilities": dict(probabilities or {}),
                "timestamp": now,
            }
        )
        if len(self._predictions) > 1 and self._window_seconds > 0:
            cutoff = now - self._window_seconds
            while len(self._predictions) > 1 and self._predictions[0]["timestamp"] < cutoff:
                self._predictions.popleft()

    def get_smoothed_state(self) -> Tuple[str, float]:
        """Return (smoothed_state, aggregate_confidence)."""
        if len(self._predictions) == 0:
            self._last_confirmed = False
            return (self._current_state, 0.0)

        total = len(self._predictions)
        self._brief_head_suppressed = False

        counts: Dict[str, int] = {}
        confidence_sums: Dict[str, float] = {}
        prob_sums: Dict[str, float] = {"SAFE": 0.0, "NEEDS_ATTENTION": 0.0, "SEVERE_DROWSINESS": 0.0}
        prob_count = 0

        for p in self._predictions:
            lbl = p["label"]
            counts[lbl] = counts.get(lbl, 0) + 1
            confidence_sums[lbl] = confidence_sums.get(lbl, 0.0) + p["confidence"]
            probs = p.get("probabilities") or {}
            if probs:
                prob_count += 1
                prob_sums["SAFE"] += float(probs.get("SAFE", 0.0))
                prob_sums["NEEDS_ATTENTION"] += float(probs.get("NEEDS_ATTENTION", 0.0))
                prob_sums["SEVERE_DROWSINESS"] += float(
                    probs.get("SEVERE_DROWSINESS", probs.get("SEVERE", 0.0))
                )

        safe_count = counts.get("SAFE", 0)
        drowsy_count = total - safe_count
        drowsy_ratio = drowsy_count / total
        safe_ratio = safe_count / total

        has_probs = prob_count > 0
        mean_p_safe = (prob_sums["SAFE"] / prob_count) if has_probs else 0.0
        mean_p_attn = (prob_sums["NEEDS_ATTENTION"] / prob_count) if has_probs else 0.0
        mean_p_severe = (prob_sums["SEVERE_DROWSINESS"] / prob_count) if has_probs else 0.0

        latest = self._predictions[-1]
        latest_feats = latest.get("features") or {}
        latest_ear = latest_feats.get("avg_ear")
        latest_perclos = latest_feats.get("perclos", 0.0)
        latest_pitch = abs(latest_feats.get("head_pitch", 0.0))
        latest_yaw = abs(latest_feats.get("head_yaw", 0.0))

        is_brief_head_glance = (
            (latest_pitch > 15.0 or latest_yaw > 20.0)
            and (latest_ear is not None and latest_ear >= settings.EAR_THRESHOLD)
            and latest_perclos < settings.PERCLOS_THRESHOLD
        )

        # Require at least 3 observations (or explicit small test) before escalating from SAFE
        can_escalate_from_safe = total >= min(3, self._min_warmup) if not self._explicit_window_size else True

        prev_state = self._current_state
        confirmed = False

        # ---- State transition logic ----
        if self._current_state == "SAFE":
            if can_escalate_from_safe and (
                drowsy_ratio >= settings.ATTENTION_THRESHOLD
                or (has_probs and (mean_p_attn + mean_p_severe) >= 0.45)
            ):
                if is_brief_head_glance and drowsy_ratio < settings.ATTENTION_THRESHOLD:
                    self._brief_head_suppressed = True
                else:
                    self._current_state = "NEEDS_ATTENTION"
                    confirmed = True
                    logger.debug("Temporal: SAFE → NEEDS_ATTENTION (drowsy_ratio=%.2f)", drowsy_ratio)
            elif is_brief_head_glance and latest["label"] != "SAFE":
                self._brief_head_suppressed = True

        elif self._current_state == "NEEDS_ATTENTION":
            if drowsy_ratio >= settings.SEVERE_THRESHOLD or (has_probs and mean_p_severe >= 0.55):
                self._current_state = "SEVERE_DROWSINESS"
                confirmed = True
                logger.debug("Temporal: NEEDS_ATTENTION → SEVERE (drowsy_ratio=%.2f)", drowsy_ratio)
            elif latest["label"] in ("SEVERE_DROWSINESS", "SEVERE") and latest["confidence"] > 0.85:
                if is_brief_head_glance:
                    self._brief_head_suppressed = True
                    logger.debug("Temporal: Suppressed instant SEVERE during brief head glance")
                else:
                    self._current_state = "SEVERE_DROWSINESS"
                    confirmed = True
                    logger.debug("Temporal: NEEDS_ATTENTION → SEVERE (instant critical)")
            elif safe_ratio >= self._RECOVERY_RATIO and (not has_probs or mean_p_safe >= 0.60):
                self._current_state = "SAFE"
                confirmed = True
                logger.debug("Temporal: NEEDS_ATTENTION → SAFE (safe_ratio=%.2f)", safe_ratio)

        elif self._current_state == "SEVERE_DROWSINESS":
            if safe_ratio >= self._RECOVERY_RATIO and (not has_probs or mean_p_safe >= 0.60):
                self._current_state = "SAFE"
                confirmed = True
                logger.debug("Temporal: SEVERE → SAFE (safe_ratio=%.2f)", safe_ratio)

        if self._current_state == prev_state:
            confirmed = total >= self._min_warmup

        self._last_confirmed = confirmed

        dominant_label = max(counts, key=counts.get)  # type: ignore[arg-type]
        avg_conf = confidence_sums[dominant_label] / counts[dominant_label]

        return (self._current_state, round(avg_conf, 4))

    def get_window_summary(self) -> Dict[str, Any]:
        """Compute recent-behaviour summary metrics across the rolling window."""
        n = len(self._predictions)
        if n == 0:
            return {
                "observation_duration_s": 0.0,
                "target_window_s": self._window_seconds,
                "observation_coverage_pct": 0.0,
                "valid_observations": 0,
                "min_warmup_observations": self._min_warmup,
                "warming_up": True,
                "avg_ear": None,
                "perclos": None,
                "blink_frequency_per_min": None,
                "avg_blink_duration_s": None,
                "yawn_frequency_per_min": None,
                "head_movement_pattern": "No observations",
                "trend": "Stable",
                "confirmed": False,
                "brief_head_suppressed": False,
                "drowsy_ratio": 0.0,
                "rolling_probabilities": {},
            }

        first_ts = self._predictions[0]["timestamp"]
        last_ts = self._predictions[-1]["timestamp"]
        duration_s = round(max(0.0, last_ts - first_ts), 1)
        coverage_pct = min(100.0, round((duration_s / max(self._window_seconds, 0.1)) * 100.0, 1))

        ears: List[float] = []
        closed_obs = 0
        pitches: List[float] = []
        yaws: List[float] = []
        drowsy_count = 0
        prob_sums = {"SAFE": 0.0, "NEEDS_ATTENTION": 0.0, "SEVERE_DROWSINESS": 0.0}
        prob_count = 0

        for p in self._predictions:
            if p["label"] != "SAFE":
                drowsy_count += 1
            f = p.get("features") or {}
            if "avg_ear" in f:
                ear_v = float(f["avg_ear"])
                ears.append(ear_v)
                if ear_v < settings.EAR_THRESHOLD:
                    closed_obs += 1
            if "head_pitch" in f:
                pitches.append(float(f["head_pitch"]))
            if "head_yaw" in f:
                yaws.append(float(f["head_yaw"]))
            probs = p.get("probabilities") or {}
            if probs:
                prob_count += 1
                prob_sums["SAFE"] += float(probs.get("SAFE", 0.0))
                prob_sums["NEEDS_ATTENTION"] += float(probs.get("NEEDS_ATTENTION", 0.0))
                prob_sums["SEVERE_DROWSINESS"] += float(
                    probs.get("SEVERE_DROWSINESS", probs.get("SEVERE", 0.0))
                )

        latest_feats = self._predictions[-1].get("features") or {}
        avg_ear = round(sum(ears) / len(ears), 4) if ears else None
        window_perclos = round(closed_obs / len(ears), 4) if ears else None
        blink_freq_min = latest_feats.get("blink_frequency_per_min", 0.0)
        avg_blink_dur_s = latest_feats.get("avg_blink_duration_s", 0.0)
        yawn_freq_min = latest_feats.get("yawn_frequency_per_min", 0.0)

        max_pitch = max((abs(v) for v in pitches), default=0.0)
        max_yaw = max((abs(v) for v in yaws), default=0.0)
        if max_pitch > 15.0 and max_yaw <= 18.0:
            head_pattern = "Downward head pitch detected"
        elif max_yaw > 18.0 and max_pitch <= 15.0:
            head_pattern = "Sideways head turn detected"
        elif max_pitch > 15.0 and max_yaw > 18.0:
            head_pattern = "Frequent multi-axis head movement"
        else:
            head_pattern = "Steady forward posture"

        trend = "Stable"
        if len(ears) >= 6:
            mid = len(ears) // 2
            first_ear = sum(ears[:mid]) / mid
            second_ear = sum(ears[mid:]) / (len(ears) - mid)
            ear_delta = second_ear - first_ear
            if ear_delta < -0.025:
                trend = "Increasing risk (EAR decreasing)"
            elif ear_delta > 0.025:
                trend = "Decreasing risk (EAR recovering)"

        rolling_probs = (
            {k: round(v / prob_count, 4) for k, v in prob_sums.items()} if prob_count > 0 else {}
        )

        return {
            "observation_duration_s": duration_s,
            "target_window_s": self._window_seconds,
            "observation_coverage_pct": coverage_pct,
            "valid_observations": n,
            "min_warmup_observations": self._min_warmup,
            "warming_up": n < self._min_warmup,
            "avg_ear": avg_ear,
            "perclos": window_perclos,
            "blink_frequency_per_min": blink_freq_min,
            "avg_blink_duration_s": avg_blink_dur_s,
            "yawn_frequency_per_min": yawn_freq_min,
            "head_movement_pattern": head_pattern,
            "trend": trend,
            "confirmed": self._last_confirmed,
            "brief_head_suppressed": self._brief_head_suppressed,
            "drowsy_ratio": round(drowsy_count / n, 3),
            "rolling_probabilities": rolling_probs,
        }

    def build_explanation(
        self,
        raw_label: str,
        effective_state: str,
        features: Dict[str, float],
        summary: Dict[str, Any],
        model_features: Optional[List[str]] = None,
    ) -> str:
        """Generate a human-readable explanation grounded in actual features & model state."""
        if summary.get("warming_up"):
            return (
                f"Warming up temporal window ({summary['valid_observations']}/"
                f"{summary['min_warmup_observations']} observations, {summary.get('observation_coverage_pct', 0)}% coverage). "
                "Collecting baseline eye and mouth behaviour."
            )

        ear = features.get("avg_ear")
        perclos = features.get("perclos")
        mar = features.get("mar")
        yawn = features.get("yawn_indicator", 0.0)
        blink_min = features.get("blink_frequency_per_min", 0.0)
        pitch = features.get("head_pitch", 0.0)
        yaw = features.get("head_yaw", 0.0)

        reasons: List[str] = []
        if ear is not None and ear < settings.EAR_THRESHOLD:
            reasons.append(f"low eye aspect ratio (EAR={ear:.3f} < {settings.EAR_THRESHOLD})")
        if perclos is not None and perclos >= settings.PERCLOS_THRESHOLD:
            reasons.append(f"elevated eye closure ratio (PERCLOS={perclos:.2f})")
        if yawn > 0.5 or (mar is not None and mar > settings.MAR_THRESHOLD):
            reasons.append(f"yawning activity (MAR={mar:.3f})" if mar is not None else "yawning activity")
        if blink_min > 25:
            reasons.append(f"elevated blink rate ({blink_min:.0f}/min)")
        if abs(pitch) > 15 or abs(yaw) > 20:
            reasons.append(f"head deviation (pitch={pitch:.1f}°, yaw={yaw:.1f}°)")

        if summary.get("brief_head_suppressed"):
            return (
                "Brief head movement detected while eyes remained open; temporal logic prevented "
                "an immediate severe escalation."
            )

        if effective_state == "SEVERE_DROWSINESS":
            detail = ", ".join(reasons) if reasons else f"sustained non-safe predictions ({summary['drowsy_ratio']*100:.0f}% of window)"
            return (
                f"Confirmed severe drowsiness due to {detail} across {summary['valid_observations']} "
                f"observations ({summary.get('observation_duration_s', 0)} s)."
            )

        if effective_state == "NEEDS_ATTENTION":
            detail = ", ".join(reasons) if reasons else f"elevated drowsiness ratio ({summary['drowsy_ratio']*100:.0f}% of window)"
            return (
                f"Recent observations show {detail} (raw ML: {raw_label}). "
                f"Continued monitoring and driver attention recommended."
            )

        if reasons:
            return (
                f"Momentary indicator ({', '.join(reasons)}) was not sustained across the "
                f"{summary['valid_observations']}-observation ({summary.get('observation_duration_s', 0)} s) window; effective state remains SAFE."
            )
        return (
            f"Recent {summary['valid_observations']} observations ({summary.get('observation_duration_s', 0)} s) show stable eye behaviour "
            f"(avg EAR={summary['avg_ear'] if summary['avg_ear'] is not None else '—'}), "
            f"normal blinking, and no persistent drowsiness indicators."
        )

    def reset(self) -> None:
        """Clear the window and reset to SAFE."""
        self._predictions.clear()
        self._current_state = "SAFE"
        self._last_confirmed = False
        self._brief_head_suppressed = False

    @property
    def window_fill(self) -> int:
        return len(self._predictions)

    @property
    def is_warming_up(self) -> bool:
        return len(self._predictions) < self._min_warmup
