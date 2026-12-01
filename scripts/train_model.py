#!/usr/bin/env python
"""
Train the drowsiness detection ML model.

Usage:
    python scripts/train_model.py

This script loads the illustrative dataset, trains a RandomForest classifier,
prints evaluation metrics, and saves the trained model to the models/ directory.
"""

import sys
import os

# Add the backend directory to the Python path so we can import app modules
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'backend'))

from app.ai.model_trainer import ModelTrainer


def main():
    print("=" * 50)
    print(" Driver Drowsiness Model Training")
    print("=" * 50)
    print()

    trainer = ModelTrainer()

    # Resolve paths relative to this script
    script_dir = os.path.dirname(os.path.abspath(__file__))
    dataset_path = os.path.join(script_dir, '..', 'data', 'illustrative_dataset.csv')
    model_path = os.path.join(script_dir, '..', 'models', 'drowsiness_model.joblib')

    # Ensure the models directory exists
    os.makedirs(os.path.dirname(model_path), exist_ok=True)

    # Load dataset
    print(f"Loading dataset from: {dataset_path}")
    X, y = trainer.load_dataset(dataset_path)
    print(f"  Samples loaded: {len(X)}")
    print(f"  Features: {X.shape[1]}")
    print(f"  Labels: {', '.join(str(l) for l in set(y))}")
    print()

    # Train model
    print("Training model...")
    model, metrics = trainer.train(X, y)
    print(f"  Training complete.")
    print(f"  Accuracy: {metrics['accuracy']:.4f}")
    print()

    if 'classification_report' in metrics:
        print("Classification Report:")
        print(metrics['classification_report'])

    # Save model
    trainer.save_model(model, model_path)
    print(f"Model saved to: {model_path}")
    print()
    print("Done!")


if __name__ == '__main__':
    main()
