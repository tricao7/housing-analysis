"""Loads the current trained model artifact produced by `flask train-model`."""

from pathlib import Path

import joblib


class ModelNotTrainedError(RuntimeError):
    pass


def load(model_artifact_path: str) -> dict:
    path = Path(model_artifact_path)
    if not path.exists():
        raise ModelNotTrainedError(
            f"No model artifact at {path}. Run `flask train-model` first."
        )
    return joblib.load(path)
