"""Explainable AI helpers using grouped-feature perturbation on the trained Random Forest."""

from typing import Any, Dict, List, Optional

from app.core.config import settings

# Neutral alert-driving baseline used strictly for local ablation/perturbation comparisons
_NEUTRAL_BASELINE: Dict[str, float] = {
    "avg_ear": 0.32,
    "left_ear": 0.32,
    "right_ear": 0.32,
    "mar": 0.25,
    "blink_rate": 2.0,
    "eye_closure_duration": 0.0,
    "perclos": 0.0,
    "head_pitch": 0.0,
    "head_yaw": 0.0,
    "head_roll": 0.0,
    "yawn_indicator": 0.0,
    "temporal_variation": 0.01,
}

FEATURE_GROUPS: Dict[str, List[str]] = {
    "eye": ["avg_ear", "left_ear", "right_ear", "blink_rate", "eye_closure_duration", "perclos", "temporal_variation"],
    "yawning": ["mar", "yawn_indicator"],
    "head_movement": ["head_pitch", "head_yaw", "head_roll"],
}


def compute_group_contributions(
    inference_engine: Any,
    features: Dict[str, float],
    target_class: str,
    base_probs: Optional[Dict[str, float]] = None,
) -> Dict[str, Dict[str, Any]]:
    """Estimate local group influence via feature-group ablation on the loaded model.

    Replaces one behavioural group's features at a time with the neutral baseline and
    measures the change in P(target_class). Returns an empty/unavailable marker if
    the model is not loaded.
    """
    if not inference_engine or not inference_engine.is_loaded or not features:
        return {}

    if not base_probs:
        _, _, base_probs = inference_engine.predict(features)
    base_p = float(base_probs.get(target_class, 0.0))

    results: Dict[str, Dict[str, Any]] = {}
    for group_name, cols in FEATURE_GROUPS.items():
        ablated = dict(features)
        for col in cols:
            ablated[col] = _NEUTRAL_BASELINE[col]
        _, _, ablated_probs = inference_engine.predict(ablated)
        ablated_p = float(ablated_probs.get(target_class, 0.0))
        delta = base_p - ablated_p  # positive => group supports target_class
        abs_d = abs(delta)
        if abs_d >= 0.25:
            strength = "Strong"
        elif abs_d >= 0.08:
            strength = "Moderate"
        else:
            strength = "Low"
        direction = "supports" if delta > 0.02 else ("opposes" if delta < -0.02 else "neutral")
        results[group_name] = {
            "strength": strength,
            "direction": direction,
            "probability_delta": round(delta, 4),
        }
    return results


def build_behavioural_explanation(
    inference_engine: Any,
    raw_label: str,
    raw_probs: Dict[str, float],
    effective_state: str,
    features: Dict[str, float],
    summary: Dict[str, Any],
    monitoring_status: str,
) -> Dict[str, Any]:
    """Build structured 4-category behavioural explanation for Tab B & Manual Testing."""
    if monitoring_status in ("CAMERA UNAVAILABLE", "FACE NOT DETECTED", "MODEL UNAVAILABLE"):
        return {
            "monitoring_status": monitoring_status,
            "categories": {
                "eye": {
                    "title": "Eye Behaviour",
                    "summary": "No valid facial observations available.",
                    "contribution": "Unavailable",
                    "direction": "unavailable",
                },
                "yawning": {
                    "title": "Yawning Behaviour",
                    "summary": "No valid mouth observations available.",
                    "contribution": "Unavailable",
                    "direction": "unavailable",
                },
                "head_movement": {
                    "title": "Head Movement Behaviour",
                    "summary": "No valid head-pose observations available.",
                    "contribution": "Unavailable",
                    "direction": "unavailable",
                },
                "temporal": {
                    "title": "Temporal Behaviour",
                    "summary": f"Monitoring unavailable ({monitoring_status}).",
                    "contribution": "Unavailable",
                    "direction": "unavailable",
                },
            },
            "natural_language": f"Live explanation unavailable because {monitoring_status.lower()}.",
            "model_contributions_available": False,
        }

    target_cls = raw_label if raw_label in ("SAFE", "NEEDS_ATTENTION", "SEVERE_DROWSINESS") else effective_state
    contribs = compute_group_contributions(inference_engine, features, target_cls, raw_probs)

    ear = features.get("avg_ear")
    perclos = features.get("perclos")
    closure_frames = features.get("eye_closure_duration", 0.0)
    blink_min = features.get("blink_frequency_per_min")
    mar = features.get("mar")
    yawn_ind = features.get("yawn_indicator", 0.0)
    yawn_min = features.get("yawn_frequency_per_min")
    pitch = features.get("head_pitch", 0.0)
    yaw = features.get("head_yaw", 0.0)

    # 1. Eye behaviour summary (qualitative, without raw-number dump)
    if ear is not None and ear < settings.EAR_THRESHOLD and closure_frames >= 5:
        eye_text = "Prolonged eye closure observed."
    elif (perclos is not None and perclos >= settings.PERCLOS_THRESHOLD) or (ear is not None and ear < settings.EAR_THRESHOLD):
        eye_text = "Frequent or elevated eye closure pattern observed."
    elif blink_min is not None and blink_min > 25:
        eye_text = "Increased blinking frequency observed."
    else:
        eye_text = "Alert eye opening and normal blinking pattern."

    # 2. Yawning behaviour summary
    if yawn_ind > 0.5 or (mar is not None and mar > settings.MAR_THRESHOLD):
        yawn_text = "Active mouth opening / yawning detected."
    elif yawn_min is not None and yawn_min > 0.0:
        yawn_text = "Repeated yawning events observed in the recent window."
    else:
        yawn_text = "No yawning pattern detected."

    # 3. Head movement summary
    if abs(pitch) > 15.0 and abs(yaw) <= 20.0:
        head_text = "Noticeable forward/downward head pitch."
    elif abs(yaw) > 20.0:
        head_text = "Sideways head turn detected."
    else:
        head_text = summary.get("head_movement_pattern", "Steady forward posture.")

    # 4. Temporal behaviour summary
    if summary.get("warming_up"):
        temp_text = f"Warming up observation window ({summary.get('valid_observations', 0)}/{summary.get('min_warmup_observations', 10)} observations)."
    elif summary.get("brief_head_suppressed"):
        temp_text = "Brief head movement suppressed because eyes remained open."
    elif summary.get("confirmed"):
        temp_text = f"Pattern persisted across {summary.get('valid_observations', 0)} observations ({summary.get('observation_duration_s', 0)}s); trend: {summary.get('trend', 'Stable')}."
    else:
        temp_text = f"Observing recent behaviour; trend: {summary.get('trend', 'Stable')}."

    eye_c = contribs.get("eye", {})
    yawn_c = contribs.get("yawning", {})
    head_c = contribs.get("head_movement", {})

    nl = (
        f"Effective state is {effective_state.replace('_', ' ')} (raw ML: {raw_label}). "
        f"{eye_text} {yawn_text} {temp_text}"
    )

    return {
        "monitoring_status": monitoring_status,
        "categories": {
            "eye": {
                "title": "Eye Behaviour",
                "summary": eye_text,
                "contribution": eye_c.get("strength", "Unavailable"),
                "direction": eye_c.get("direction", "unavailable"),
                "probability_delta": eye_c.get("probability_delta"),
            },
            "yawning": {
                "title": "Yawning Behaviour",
                "summary": yawn_text,
                "contribution": yawn_c.get("strength", "Unavailable"),
                "direction": yawn_c.get("direction", "unavailable"),
                "probability_delta": yawn_c.get("probability_delta"),
            },
            "head_movement": {
                "title": "Head Movement Behaviour",
                "summary": head_text,
                "contribution": head_c.get("strength", "Unavailable"),
                "direction": head_c.get("direction", "unavailable"),
                "probability_delta": head_c.get("probability_delta"),
            },
            "temporal": {
                "title": "Temporal Behaviour",
                "summary": temp_text,
                "contribution": "Confirmed" if summary.get("confirmed") else "Observing",
                "direction": "supports" if summary.get("confirmed") else "neutral",
            },
        },
        "natural_language": nl,
        "model_contributions_available": bool(contribs),
    }

