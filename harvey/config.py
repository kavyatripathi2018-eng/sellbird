"""Settings, read from the environment or .env. There are no API keys to set."""

import ipaddress
import os
from dataclasses import dataclass
from urllib.parse import urlparse

from dotenv import load_dotenv

from harvey.paths import ROOT

load_dotenv(ROOT / ".env")

DEFAULT_OLLAMA_URL = "http://127.0.0.1:11434"
EMBEDDING_MODEL = "sentence-transformers/all-MiniLM-L6-v2"


class ConfigError(ValueError):
    pass


def check_local_url(url: str) -> str:
    """Accept only this machine or a private network address.

    Hostnames other than localhost are refused, because a name can point
    anywhere. That makes it impossible to aim Harvey at a hosted endpoint by
    changing a setting.
    """
    parsed = urlparse(url)
    host = parsed.hostname or ""
    if parsed.scheme not in ("http", "https") or not host:
        raise ConfigError(f"OLLAMA_URL is not a valid address: {url!r}")
    if host != "localhost":
        try:
            ip = ipaddress.ip_address(host)
        except ValueError:
            raise ConfigError(
                f"OLLAMA_URL must be localhost or a private IP address, not {host!r}. "
                "Harvey only uses local inference.") from None
        if not (ip.is_loopback or ip.is_private) or ip.is_unspecified:
            raise ConfigError(f"OLLAMA_URL points at a public address ({host}). "
                              "Harvey only uses local inference.")
    return url.rstrip("/")


@dataclass(frozen=True)
class Settings:
    ollama_url: str
    model: str          # empty means "use what the hardware check recommends"
    timeout: float
    num_ctx: int
    offline: bool


def load_settings() -> Settings:
    return Settings(
        ollama_url=check_local_url(os.environ.get("OLLAMA_URL") or DEFAULT_OLLAMA_URL),
        model=(os.environ.get("HARVEY_MODEL") or "").strip(),
        timeout=float(os.environ.get("HARVEY_MODEL_TIMEOUT") or 600),
        num_ctx=int(os.environ.get("HARVEY_NUM_CTX") or 4096),
        offline=(os.environ.get("HARVEY_OFFLINE") or "").lower() in ("1", "true", "yes"),
    )
