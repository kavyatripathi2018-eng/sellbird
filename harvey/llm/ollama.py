"""The only place Harvey talks to a language model.

Every request goes to the Ollama address checked in config.py. There is no
second provider: if Ollama can't answer, the caller gets an exception.
"""

import functools
import json

import httpx

from harvey.config import load_settings


class OllamaUnavailable(RuntimeError):
    """Ollama isn't running, or the model isn't installed. Worth waiting for."""


class ModelError(RuntimeError):
    """Ollama answered, but not with something usable."""


@functools.lru_cache(maxsize=2)
def _client(url: str) -> httpx.Client:
    """One client per address. Building one loads TLS certificates, which takes
    over a second on Windows."""
    # trust_env=False: a proxy setting must not carry prompts off this machine.
    return httpx.Client(base_url=url, trust_env=False)


def _timeout(url: str, seconds: float) -> httpx.Timeout:
    # Windows spends two seconds retrying a closed local port. Don't wait for it.
    local = httpx.URL(url).host in ("127.0.0.1", "localhost", "::1")
    return httpx.Timeout(seconds, connect=0.5 if local else 3)


def installed_models() -> list[dict]:
    url = load_settings().ollama_url
    try:
        r = _client(url).get("/api/tags", timeout=_timeout(url, 5))
        r.raise_for_status()
    except httpx.HTTPError as e:
        raise OllamaUnavailable(
            f"Ollama is not reachable at {url}. "
            "Start the Ollama app (or run 'ollama serve') and Harvey will carry on.") from e
    return [{"name": m["name"], "size_gb": round(m.get("size", 0) / 1e9, 1),
             "parameters": m.get("details", {}).get("parameter_size", ""),
             "quantization": m.get("details", {}).get("quantization_level", "")}
            for m in r.json().get("models", [])
            # Ollama can also list hosted models. They are not local.
            if not m.get("remote_host") and not is_cloud(m["name"])]


def is_cloud(model: str) -> bool:
    """Ollama sells hosted models under tags ending in 'cloud'."""
    return model.rpartition(":")[2].endswith("cloud")


def generate(model: str, system: str, prompt: str, schema: dict,
             temperature: float, max_tokens: int) -> dict:
    """One completion constrained to a JSON schema. Returns Ollama's reply."""
    if is_cloud(model):
        raise ModelError(f"{model} is a hosted model. Harvey only runs local ones.")
    settings = load_settings()
    body = {
        "model": model, "stream": False, "think": False, "format": schema,
        "keep_alive": "20m",
        "messages": [{"role": "system", "content": system},
                     {"role": "user", "content": prompt}],
        "options": {"temperature": temperature, "num_ctx": settings.num_ctx,
                    "num_predict": max_tokens},
    }
    try:
        r = _client(settings.ollama_url).post(
            "/api/chat", json=body, timeout=_timeout(settings.ollama_url, settings.timeout))
    except httpx.ReadTimeout as e:
        raise ModelError(f"{model} took longer than {settings.timeout:.0f}s. "
                         "A smaller model may suit this machine better.") from e
    except httpx.HTTPError as e:
        raise OllamaUnavailable(
            f"Lost the connection to Ollama at {settings.ollama_url}.") from e
    if r.status_code == 404:
        raise OllamaUnavailable(f"The model {model} is not installed. Run: ollama pull {model}")
    if r.status_code != 200:
        raise ModelError(f"Ollama returned {r.status_code}: {r.text[:200]}")
    try:
        return r.json()
    except json.JSONDecodeError as e:
        raise ModelError("Ollama returned something that isn't JSON") from e
