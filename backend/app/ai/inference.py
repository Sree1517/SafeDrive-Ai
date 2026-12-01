"""Inference engine — loads a trained model and predicts drowsiness state."""

from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import joblib
import numpy as np

from app.core.logging_config import get_logger

logger = get_logger(__name__)


class InferenceStatus(str, Enum):
    MODEL_LOADED = "MODEL_LOADED"
    MODEL_UNAVAILABLE = "MODEL_UNAVAILABLE"


class InferenceEngine:
    """Load a trained model and run predictions."""

    def __init__(self) -> None:
        self._model: Any = None
        self._label_encoder: Any = None
        self._feature_columns: List[str] = []
        self._status: InferenceStatus = InferenceStatus.MODEL_UNAVAILABLE

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def load_model(self, path: str) -> bool:
        """Load a joblib-persisted model bundle. Returns True on success."""
        model_path = Path(path)
        if not model_path.exists():
            logger.warning("Model file not found at %s", path)
            self._status = InferenceStatus.MODEL_UNAVAILABLE
            return False

        try:
            payload = joblib.load(str(model_path))
            self._model = payload["model"]
            self._label_encoder = payload["label_encoder"]
            self._feature_columns = payload.get("feature_columns", [])
            self._status = InferenceStatus.MODEL_LOADED
            logger.info(
                "Model loaded from %s — classes=%s",
                path,
                list(self._label_encoder.classes_),
            )
            return True
        except Exception as exc:
            logger.exception("Failed to load model: %s", exc)
            self._status = InferenceStatus.MODEL_UNAVAILABLE
            return False

    def predict(
        self, features_dict: Dict[str, float]
    ) -> Tuple[str, float, Dict[str, float]]:
        """Predict the driver state from a features dictionary.

        Returns
        -------
        (label, confidence, probabilities_dict)
        """
        if not self.is_loaded:
            return ("UNKNOWN", 0.0, {})

        try:
            # Build feature vector in the same order used during training
            feature_vector = np.array(
                [[features_dict.get(col, 0.0) for col in self._feature_columns]],
                dtype=np.float32,
            )

            proba = self._model.predict_proba(feature_vector)[0]
            pred_idx = int(np.argmax(proba))
            label = self._label_encoder.inverse_transform([pred_idx])[0]
            confidence = float(proba[pred_idx])

            probabilities: Dict[str, float] = {
                cls: float(p)
                for cls, p in zip(self._label_encoder.classes_, proba)
            }

            return (label, confidence, probabilities)

        except Exception as exc:
            logger.exception("Prediction error: %s", exc)
            return ("UNKNOWN", 0.0, {})

    @property
    def is_loaded(self) -> bool:
        return self._model is not None and self._status == InferenceStatus.MODEL_LOADED

    @property
    def status(self) -> InferenceStatus:
        return self._status

    @property
    def classes(self) -> List[str]:
        if self._label_encoder is not None:
            return list(self._label_encoder.classes_)
        return []
