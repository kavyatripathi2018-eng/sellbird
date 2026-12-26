"""Local sentence embeddings, used to find relevant text and compare meanings."""

import functools
import os

import numpy as np

from harvey.config import EMBEDDING_MODEL


@functools.lru_cache(maxsize=1)
def _model():
    # Read from the local cache only. `harvey setup` does the one download.
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
    from sentence_transformers import SentenceTransformer
    from transformers.utils import logging
    logging.disable_progress_bar()
    try:
        return SentenceTransformer(EMBEDDING_MODEL, device="cpu", local_files_only=True)
    except OSError as e:
        raise RuntimeError("The embedding model is not downloaded yet. "
                           "Run 'harvey setup' once while online.") from e


def download() -> None:
    from sentence_transformers import SentenceTransformer
    SentenceTransformer(EMBEDDING_MODEL, device="cpu")


def embed(texts: list[str]) -> np.ndarray:
    return _model().encode(texts, normalize_embeddings=True, show_progress_bar=False)


def similarity(query: str, texts: list[str]) -> list[float]:
    if not texts:
        return []
    vectors = embed([query, *texts])
    return [float(x) for x in vectors[1:] @ vectors[0]]
