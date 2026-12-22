"""Use a character's learned x-vector without changing the shared Qwen instance."""

from copy import copy

import numpy as np

DIMENSION = 2048
FORMAT = "qwen3-tts-icl-speaker-v1"


def check_vector(vector):
    if (
        not isinstance(vector, np.ndarray)
        or vector.shape != (1, DIMENSION)
        or vector.dtype != np.float32
        or not np.isfinite(vector).all()
        or not 0 < np.linalg.norm(vector) < 1000
    ):
        raise ValueError("人物向量无效或与 1.7B 基座不兼容。")
    return vector


def conditioned(model, vector):
    # MLX modules are dictionaries. A shallow copy reuses the frozen weights and
    # changes only this request's speaker lookup. The reference codes stay intact.
    instance = copy(model)
    instance.extract_speaker_embedding = lambda audio: vector
    return instance
