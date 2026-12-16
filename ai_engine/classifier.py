"""Keep the optional model outside the report submission path."""

import logging
from functools import lru_cache
from pathlib import Path

MIN_SCORE = 0.80
logger = logging.getLogger("civicconnect.categories")


@lru_cache(maxsize=1)
def load(path, modified):
    # Include the modification time in the cache key when replacing local weights.
    from .network import load_model

    return load_model(path)


def suggest(jpeg, path):
    if not path:
        return None
    try:
        path = Path(path)
        modified = path.stat().st_mtime_ns
        from .network import predict

        category, score, version = predict(load(path, modified), jpeg)
        if MIN_SCORE <= score <= 1:
            return {
                "category": category,
                "confidence": round(score, 5),
                "model_version": version,
            }
    except Exception:
        # Native libraries and damaged checkpoints raise different exceptions.
        logger.warning("Category model unavailable.")
    return None
