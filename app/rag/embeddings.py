"""Local Ollama embeddings over the standard-library HTTP client."""

from __future__ import annotations

import json
import math
import socket
from http.client import HTTPException
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


class EmbeddingError(RuntimeError):
    """A local embedding request failed or returned invalid data."""


class OllamaEmbedder:
    """Generate vectors using Ollama's local legacy embeddings endpoint."""

    def __init__(self, *, base_url: str, model: str, timeout_seconds: float) -> None:
        if not base_url or not model:
            raise ValueError("Embedding endpoint and model are required")
        self._url = f"{base_url.rstrip('/')}/api/embed"
        self._model = model
        self._timeout = timeout_seconds

    def embed(self, text: str) -> list[float]:
        return self.embed_many([text])[0]

    def embed_many(self, texts: list[str]) -> list[list[float]]:
        """Embed a bounded batch using Ollama's local batch endpoint."""

        if not texts or any(not text.strip() for text in texts):
            raise ValueError("Cannot embed an empty batch or empty text")
        body = json.dumps({"model": self._model, "input": texts}).encode("utf-8")
        request = Request(
            self._url,
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urlopen(request, timeout=self._timeout) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except (TimeoutError, socket.timeout):
            raise EmbeddingError("Local embedding request timed out.") from None
        except HTTPError as error:
            if error.code == 404:
                raise EmbeddingError(
                    "Ollama could not find the configured embedding model."
                ) from None
            raise EmbeddingError(f"Ollama embeddings returned HTTP {error.code}.") from None
        except URLError:
            raise EmbeddingError("Could not connect to local Ollama embeddings.") from None
        except (UnicodeDecodeError, json.JSONDecodeError, HTTPException, OSError):
            raise EmbeddingError("Ollama returned an invalid embedding response.") from None
        try:
            vectors = payload["embeddings"]
            if not isinstance(vectors, list) or len(vectors) != len(texts):
                raise TypeError
            result: list[list[float]] = []
            for vector in vectors:
                if not isinstance(vector, list) or not vector:
                    raise TypeError
                values = [float(value) for value in vector]
                if not all(math.isfinite(value) for value in values):
                    raise ValueError
                result.append(values)
            dimensions = {len(vector) for vector in result}
            if len(dimensions) != 1:
                raise ValueError
            return result
        except (KeyError, TypeError, ValueError):
            raise EmbeddingError("Ollama returned an invalid embedding vector.") from None
