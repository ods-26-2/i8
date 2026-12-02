"""Reference-normal distance, persisted with explicit compatibility metadata."""
from dataclasses import dataclass
import math
import numpy as np

from . import NormalModel

@dataclass(frozen=True)
class NormalDistance:
    score: float
    distance: float

def distance_to_normal(embedding, model: NormalModel) -> NormalDistance:
    value = np.asarray(embedding, dtype=np.float64)
    mean = np.asarray(model.mean, dtype=np.float64)
    std = np.asarray(model.std, dtype=np.float64)
    if value.shape != (model.embedding_dim,):
        raise ValueError("embedding possui dimensão incompatível com o modelo normal")
    if not np.isfinite(value).all():
        raise ValueError("embedding não finito")
    if model.method == "logistic_conformity":
        norm = float(np.linalg.norm(value))
        if norm <= 0:
            raise ValueError("embedding nulo")
        score = float(1.0 / (1.0 + math.exp(-(float(np.dot(model.coef, value / norm)) + model.intercept))))
        return NormalDistance(score=score, distance=1.0 - score)
    if model.method == "knn_cosine":
        # Similaridade = maior cosseno com uma referência normal (embeddings ReLU >= 0, logo em [0, 1]).
        norm = float(np.linalg.norm(value))
        if norm <= 0:
            raise ValueError("embedding nulo")
        score = float(np.clip((np.asarray(model.references) @ (value / norm)).max(), 0.0, 1.0))
        return NormalDistance(score=score, distance=1.0 - score)
    # Standardised Euclidean distance; score is a bounded monotonic evidence score.
    distance = float(np.sqrt(np.mean(((value - mean) / np.maximum(std, 1e-6)) ** 2)))
    score = float(math.exp(-distance))
    return NormalDistance(score=score, distance=distance)
