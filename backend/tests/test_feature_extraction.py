"""Unit tests for facial feature extraction."""

from types import SimpleNamespace
import pytest

from app.computer_vision.feature_extractor import (
    FeatureExtractor,
    LEFT_EYE,
    RIGHT_EYE,
    UPPER_LIP_TOP,
    LOWER_LIP_BOTTOM,
    LEFT_MOUTH,
    RIGHT_MOUTH,
    NOSE_TIP,
    CHIN,
    LEFT_EYE_CORNER,
    RIGHT_EYE_CORNER,
    LEFT_MOUTH_CORNER,
    RIGHT_MOUTH_CORNER,
)


def _make_landmarks(eye_open: bool = True, mouth_open: bool = False):
    """Build a synthetic 478-point landmark list for deterministic testing."""
    pts = [SimpleNamespace(x=0.5, y=0.5, z=0.0) for _ in range(478)]

    def _set_eye(indices, top_y, bot_y, left_x, right_x):
        # [p1(left), p2(top1), p3(top2), p4(right), p5(bot2), p6(bot1)]
        pts[indices[0]] = SimpleNamespace(x=left_x, y=0.4, z=0.0)
        pts[indices[1]] = SimpleNamespace(x=left_x + 0.02, y=top_y, z=0.0)
        pts[indices[2]] = SimpleNamespace(x=right_x - 0.02, y=top_y, z=0.0)
        pts[indices[3]] = SimpleNamespace(x=right_x, y=0.4, z=0.0)
        pts[indices[4]] = SimpleNamespace(x=right_x - 0.02, y=bot_y, z=0.0)
        pts[indices[5]] = SimpleNamespace(x=left_x + 0.02, y=bot_y, z=0.0)

    if eye_open:
        _set_eye(LEFT_EYE, 0.38, 0.42, 0.35, 0.45)
        _set_eye(RIGHT_EYE, 0.38, 0.42, 0.55, 0.65)
    else:
        _set_eye(LEFT_EYE, 0.398, 0.402, 0.35, 0.45)
        _set_eye(RIGHT_EYE, 0.398, 0.402, 0.55, 0.65)

    # Mouth
    pts[LEFT_MOUTH[0]] = SimpleNamespace(x=0.42, y=0.70, z=0.0)
    pts[RIGHT_MOUTH[0]] = SimpleNamespace(x=0.58, y=0.70, z=0.0)
    if mouth_open:
        pts[UPPER_LIP_TOP[0]] = SimpleNamespace(x=0.50, y=0.63, z=0.0)
        pts[LOWER_LIP_BOTTOM[0]] = SimpleNamespace(x=0.50, y=0.77, z=0.0)
    else:
        pts[UPPER_LIP_TOP[0]] = SimpleNamespace(x=0.50, y=0.69, z=0.0)
        pts[LOWER_LIP_BOTTOM[0]] = SimpleNamespace(x=0.50, y=0.71, z=0.0)

    # Head pose keypoints (consistent with eye corners: 33=right outer, 263=left outer)
    pts[NOSE_TIP] = SimpleNamespace(x=0.50, y=0.55, z=0.0)
    pts[CHIN] = SimpleNamespace(x=0.50, y=0.85, z=0.0)
    pts[RIGHT_EYE_CORNER] = SimpleNamespace(x=0.55, y=0.40, z=0.0)
    pts[LEFT_EYE_CORNER] = SimpleNamespace(x=0.45, y=0.40, z=0.0)
    pts[LEFT_MOUTH_CORNER] = SimpleNamespace(x=0.42, y=0.70, z=0.0)
    pts[RIGHT_MOUTH_CORNER] = SimpleNamespace(x=0.58, y=0.70, z=0.0)

    return SimpleNamespace(landmark=pts)


def test_feature_vector_completeness():
    extractor = FeatureExtractor(window_size=10)
    lm = _make_landmarks(eye_open=True, mouth_open=False)
    features = extractor.extract(lm, (480, 640, 3))
    expected_keys = {
        "left_ear",
        "right_ear",
        "avg_ear",
        "mar",
        "blink_rate",
        "eye_closure_duration",
        "perclos",
        "head_pitch",
        "head_yaw",
        "head_roll",
        "yawn_indicator",
        "temporal_variation",
    }
    assert expected_keys.issubset(features.keys())


def test_ear_calculation_normal():
    extractor = FeatureExtractor(window_size=10)
    lm = _make_landmarks(eye_open=True)
    features = extractor.extract(lm, (480, 640, 3))
    assert features["avg_ear"] > 0.25
    assert abs(features["left_ear"] - features["right_ear"]) < 0.05


def test_ear_calculation_closed_eyes():
    extractor = FeatureExtractor(window_size=10)
    lm = _make_landmarks(eye_open=False)
    features = extractor.extract(lm, (480, 640, 3))
    assert features["avg_ear"] < 0.10


def test_mar_calculation_normal_vs_yawning():
    extractor = FeatureExtractor(window_size=10)
    f_closed = extractor.extract(_make_landmarks(mouth_open=False), (480, 640, 3))
    f_yawn = extractor.extract(_make_landmarks(mouth_open=True), (480, 640, 3))
    assert f_yawn["mar"] > f_closed["mar"]
    assert f_yawn["yawn_indicator"] == 1.0
    assert f_closed["yawn_indicator"] == 0.0


def test_perclos_and_temporal_variation():
    extractor = FeatureExtractor(window_size=10)
    open_lm = _make_landmarks(eye_open=True)
    closed_lm = _make_landmarks(eye_open=False)

    for _ in range(3):
        extractor.extract(open_lm, (480, 640, 3))
    for _ in range(3):
        f = extractor.extract(closed_lm, (480, 640, 3))

    assert f["perclos"] == pytest.approx(0.5, abs=0.05)
    assert f["eye_closure_duration"] == 3.0
    assert f["temporal_variation"] > 0.0


def test_head_pose_estimation_returns_floats():
    extractor = FeatureExtractor(window_size=10)
    f = extractor.extract(_make_landmarks(), (480, 640, 3))
    assert isinstance(f["head_pitch"], float)
    assert isinstance(f["head_yaw"], float)
    assert isinstance(f["head_roll"], float)
    assert abs(f["head_roll"]) < 1.0


def test_invalid_landmarks_raises_or_handles():
    extractor = FeatureExtractor(window_size=10)
    with pytest.raises((AttributeError, IndexError)):
        extractor.extract(None, (480, 640, 3))
