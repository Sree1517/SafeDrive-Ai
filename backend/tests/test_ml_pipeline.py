"""Tests for ML training, saving, loading, and inference pipeline."""

from pathlib import Path
import pytest

from app.ai.model_trainer import ModelTrainer, FEATURE_COLUMNS
from app.ai.inference import InferenceEngine, InferenceStatus

DATASET_PATH = (
    Path(__file__).resolve().parent.parent.parent / "data" / "illustrative_dataset.csv"
)


def test_dataset_loading_and_validation():
    assert DATASET_PATH.exists(), f"Missing dataset at {DATASET_PATH}"
    trainer = ModelTrainer()
    X, y = trainer.load_dataset(str(DATASET_PATH))
    assert X.shape[1] == len(FEATURE_COLUMNS)
    assert len(X) == len(y)
    assert set(trainer.label_encoder.classes_) == {
        "SAFE",
        "NEEDS_ATTENTION",
        "SEVERE_DROWSINESS",
    }


def test_model_training_save_load_and_inference(tmp_path, sample_features_safe, sample_features_severe):
    trainer = ModelTrainer()
    X, y = trainer.load_dataset(str(DATASET_PATH))
    model, metrics = trainer.train(X, y, n_estimators=20)
    assert 0.0 <= metrics["accuracy"] <= 1.0
    assert "classification_report" in metrics
    assert "confusion_matrix" in metrics

    model_file = tmp_path / "test_model.joblib"
    trainer.save_model(model, str(model_file))
    assert model_file.exists()

    engine = InferenceEngine()
    assert engine.load_model(str(model_file)) is True
    assert engine.is_loaded is True
    assert engine.status == InferenceStatus.MODEL_LOADED

    label_safe, conf_safe, probs_safe = engine.predict(sample_features_safe)
    assert label_safe == "SAFE"
    assert 0.0 < conf_safe <= 1.0
    assert abs(sum(probs_safe.values()) - 1.0) < 1e-4

    label_sev, conf_sev, _ = engine.predict(sample_features_severe)
    assert label_sev == "SEVERE_DROWSINESS"
    assert 0.0 < conf_sev <= 1.0


def test_model_not_found_handling(tmp_path):
    engine = InferenceEngine()
    ok = engine.load_model(str(tmp_path / "does_not_exist.joblib"))
    assert ok is False
    assert engine.is_loaded is False
    assert engine.status == InferenceStatus.MODEL_UNAVAILABLE
    label, conf, probs = engine.predict({"avg_ear": 0.3})
    assert label == "UNKNOWN"
    assert conf == 0.0
    assert probs == {}
