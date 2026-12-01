"""End-to-end pipeline integration test (with simulated serial & SMTP)."""

from pathlib import Path
from app.ai.model_trainer import ModelTrainer
from app.ai.inference import InferenceEngine
from app.ai.temporal_analyzer import TemporalAnalyzer
from app.ai.state_machine import DriverState, DriverStateMachine

DATASET_PATH = (
    Path(__file__).resolve().parent.parent.parent / "data" / "illustrative_dataset.csv"
)


def test_full_pipeline_and_severe_override(
    tmp_path, sample_features_safe, sample_features_severe, mock_serial_manager
):
    # 1. Train & load model
    trainer = ModelTrainer()
    X, y = trainer.load_dataset(str(DATASET_PATH))
    model, _ = trainer.train(X, y, n_estimators=20)
    model_path = tmp_path / "e2e_model.joblib"
    trainer.save_model(model, str(model_path))

    engine = InferenceEngine()
    assert engine.load_model(str(model_path))

    ta = TemporalAnalyzer(window_size=10)
    sm = DriverStateMachine()

    # 2. Safe phase
    for _ in range(10):
        lbl, conf, _ = engine.predict(sample_features_safe)
        ta.add_prediction(lbl, conf, sample_features_safe)
    smoothed, s_conf = ta.get_smoothed_state()
    state, _, _ = sm.transition(smoothed, s_conf)
    assert state == DriverState.SAFE

    # 3. Drowsiness -> NEEDS_ATTENTION -> Acknowledge
    sm.transition("NEEDS_ATTENTION", 0.85)
    assert sm.acknowledge() is True
    assert sm.is_acknowledged is True

    # 4. Escalate to SEVERE_DROWSINESS -> overrides acknowledgement + critical command
    for _ in range(10):
        lbl, conf, _ = engine.predict(sample_features_severe)
        ta.add_prediction(lbl, conf, sample_features_severe)
        smoothed, s_conf = ta.get_smoothed_state()
    state, changed, cmd = sm.transition(smoothed, s_conf)
    assert state == DriverState.SEVERE_DROWSINESS
    assert changed is True
    assert sm.is_acknowledged is False
    assert cmd == "SET_STATE:CRITICAL"

    mock_serial_manager.send_command(cmd)
    mock_serial_manager.send_command.assert_called_with("SET_STATE:CRITICAL")
