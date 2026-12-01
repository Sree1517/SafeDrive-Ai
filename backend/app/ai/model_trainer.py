"""ML model training for drowsiness classification."""

from pathlib import Path
from typing import Any, Dict, List, Tuple

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import LabelEncoder
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix

from app.core.logging_config import get_logger

logger = get_logger(__name__)

# Feature columns expected in the training CSV — must match the feature
# extractor output keys (order matters for model input).
FEATURE_COLUMNS: List[str] = [
    "avg_ear",
    "left_ear",
    "right_ear",
    "mar",
    "blink_rate",
    "eye_closure_duration",
    "perclos",
    "head_pitch",
    "head_yaw",
    "head_roll",
    "yawn_indicator",
    "temporal_variation",
]


class ModelTrainer:
    """Train, evaluate and persist a RandomForest drowsiness classifier."""

    def __init__(self) -> None:
        self.label_encoder = LabelEncoder()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def load_dataset(self, csv_path: str) -> Tuple[np.ndarray, np.ndarray]:
        """Load a labelled CSV and return (X, y) arrays.

        The CSV must contain columns listed in FEATURE_COLUMNS plus a
        ``label`` column with the target class.
        """
        logger.info("Loading dataset from %s", csv_path)
        df = pd.read_csv(csv_path)

        missing = [c for c in FEATURE_COLUMNS if c not in df.columns]
        if missing:
            raise ValueError(f"Missing columns in CSV: {missing}")

        if "label" not in df.columns:
            raise ValueError("CSV must contain a 'label' column.")

        X = df[FEATURE_COLUMNS].values.astype(np.float32)
        y = self.label_encoder.fit_transform(df["label"].values)
        logger.info(
            "Dataset loaded: %d samples, %d features, classes=%s",
            X.shape[0],
            X.shape[1],
            list(self.label_encoder.classes_),
        )
        return X, y

    def train(
        self,
        X: np.ndarray,
        y: np.ndarray,
        test_size: float = 0.2,
        random_state: int = 42,
        n_estimators: int = 100,
    ) -> Tuple[Any, Dict[str, Any]]:
        """Train a RandomForestClassifier and return (model, metrics_dict)."""
        X_train, X_test, y_train, y_test = train_test_split(
            X, y, test_size=test_size, random_state=random_state, stratify=y
        )

        model = RandomForestClassifier(
            n_estimators=n_estimators,
            random_state=random_state,
            n_jobs=-1,
            class_weight="balanced",
        )
        logger.info("Training RandomForest (n_estimators=%d) …", n_estimators)
        model.fit(X_train, y_train)

        metrics = self.evaluate(model, X_test, y_test)
        logger.info("Training complete — accuracy=%.4f", metrics["accuracy"])
        return model, metrics

    def evaluate(
        self, model: Any, X_test: np.ndarray, y_test: np.ndarray
    ) -> Dict[str, Any]:
        """Evaluate the model and return metrics."""
        y_pred = model.predict(X_test)
        acc = accuracy_score(y_test, y_pred)
        report = classification_report(
            y_test, y_pred, target_names=self.label_encoder.classes_, output_dict=True
        )
        cm = confusion_matrix(y_test, y_pred)
        return {
            "accuracy": float(acc),
            "classification_report": report,
            "confusion_matrix": cm.tolist(),
        }

    def save_model(self, model: Any, path: str) -> None:
        """Persist the model and label encoder to disk."""
        out = Path(path)
        out.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "model": model,
            "label_encoder": self.label_encoder,
            "feature_columns": FEATURE_COLUMNS,
        }
        joblib.dump(payload, str(out))
        logger.info("Model saved to %s", out)
