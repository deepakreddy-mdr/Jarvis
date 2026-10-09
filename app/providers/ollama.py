"""Ollama chat provider using only Python's standard-library HTTP client."""

from __future__ import annotations

import json
import socket
from http.client import HTTPException
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from app.providers.base import ProviderError


class OllamaChatProvider:
    """Call the configured local Ollama chat endpoint."""

    def __init__(
        self,
        *,
        base_url: str,
        model: str,
        timeout_seconds: float,
        system_prompt: str,
        num_predict: int,
        temperature: float,
    ) -> None:
        if not base_url or not model:
            raise ValueError("Ollama endpoint and model configuration are required")
        if not 1 <= timeout_seconds <= 600:
            raise ValueError("timeout_seconds must be between 1 and 600")
        if not system_prompt.strip():
            raise ValueError("system_prompt must not be empty")
        if not 1 <= num_predict <= 8192:
            raise ValueError("num_predict must be between 1 and 8192")
        if not 0 <= temperature <= 2:
            raise ValueError("temperature must be between 0 and 2")
        self._chat_url = f"{base_url.rstrip('/')}/api/chat"
        self._model = model
        self._timeout_seconds = timeout_seconds
        self._system_prompt = system_prompt
        self._num_predict = num_predict
        self._temperature = temperature

    def generate_response(
        self, message: str, *, system_prompt: str | None = None
    ) -> str:
        """Send one non-streaming chat request and return the assistant text."""

        effective_system_prompt = system_prompt or self._system_prompt
        if not effective_system_prompt.strip():
            raise ValueError("system_prompt must not be empty")

        payload = json.dumps(
            {
                "model": self._model,
                "messages": [
                    {"role": "system", "content": effective_system_prompt},
                    {"role": "user", "content": message},
                ],
                "options": {
                    "num_predict": self._num_predict,
                    "temperature": self._temperature,
                },
                "stream": False,
            }
        ).encode("utf-8")
        request = Request(
            self._chat_url,
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )

        try:
            with urlopen(request, timeout=self._timeout_seconds) as response:
                response_payload = json.loads(response.read().decode("utf-8"))
        except (TimeoutError, socket.timeout):
            raise ProviderError(
                "The local Ollama request timed out. Try again or increase the configured timeout."
            ) from None
        except HTTPError as error:
            if error.code == 404:
                message_text = (
                    "Ollama returned HTTP 404. Check that the configured model is available."
                )
            else:
                message_text = f"Ollama returned HTTP {error.code}. Try again later."
            raise ProviderError(message_text) from None
        except URLError:
            raise ProviderError(
                "Could not connect to the local Ollama service. Confirm Ollama is running and try again."
            ) from None
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise ProviderError("Ollama returned an invalid response.") from None
        except HTTPException:
            raise ProviderError("Ollama returned an incomplete response.") from None
        except OSError:
            raise ProviderError(
                "Could not read a response from the local Ollama service."
            ) from None

        try:
            content = response_payload["message"]["content"]
        except (KeyError, TypeError):
            raise ProviderError("Ollama returned an unexpected response format.") from None
        if not isinstance(content, str) or not content.strip():
            raise ProviderError("Ollama returned an empty response.")
        return content.strip()
