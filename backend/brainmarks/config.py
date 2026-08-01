import os
import ipaddress
from urllib.parse import urlparse
from typing import Optional, Dict, Any
from pathlib import Path
from pydantic import BaseModel, Field, model_validator
from dotenv import load_dotenv
import yaml


def is_localhost_url(url: str) -> bool:
    """Check whether a URL points to localhost / loopback interface."""
    if not url:
        return True
    try:
        parsed = urlparse(url)
        hostname = parsed.hostname
        if not hostname:
            return True

        hostname_lower = hostname.lower()
        if hostname_lower in ("localhost", "127.0.0.1", "::1", "0.0.0.0"):
            return True

        try:
            ip = ipaddress.ip_address(hostname_lower)
            return ip.is_loopback or ip.is_unspecified
        except ValueError:
            pass

        return False
    except Exception:
        return False


class Settings(BaseModel):
    # Server config
    host: str = Field(default="127.0.0.1")
    port: int = Field(default=8008)

    # LLM & Embedding config
    llm_base_url: str = Field(default="http://localhost:11434/v1")
    llm_api_key: str = Field(default="ollama")
    llm_model: str = Field(default="llama3.2:3b")
    embedding_model: str = Field(default="all-MiniLM-L6-v2")

    # Tagger config
    tagger_model: Optional[str] = Field(default=None)
    tagger_base_url: Optional[str] = Field(default=None)
    tagging_enabled: bool = Field(default=True)

    # Data storage path
    data_dir: Path = Field(default_factory=lambda: Path.home() / ".brainmarks")

    # Privacy mode: 'strict' or 'disabled'
    privacy_mode: str = Field(default="strict")


    @model_validator(mode="after")
    def validate_privacy_strict_mode(self) -> "Settings":
        if self.privacy_mode.lower() == "strict":
            if self.llm_base_url and not is_localhost_url(self.llm_base_url):
                raise ValueError(
                    f"PRIVACY_MODE=strict blocks non-localhost LLM endpoint: {self.llm_base_url}"
                )
            if self.tagger_base_url and not is_localhost_url(self.tagger_base_url):
                raise ValueError(
                    f"PRIVACY_MODE=strict blocks non-localhost Tagger endpoint: {self.tagger_base_url}"
                )
        return self


def load_settings(config_path: Optional[str] = None) -> Settings:
    """Load settings from environment variables, optional .env file, and optional YAML file."""
    # First, load .env file if present
    load_dotenv(override=False)

    yaml_data: Dict[str, Any] = {}
    if config_path:
        path = Path(config_path)
        if path.exists() and path.is_file():
            with open(path, "r", encoding="utf-8") as f:
                loaded = yaml.safe_load(f)
                if isinstance(loaded, dict):
                    yaml_data = loaded

    # Helper to resolve value priority: env var > yaml data > default
    def get_val(env_name: str, yaml_keys: list[str], default: Any) -> Any:
        env_val = os.environ.get(env_name)
        if env_val is not None and env_val != "":
            return env_val

        curr = yaml_data
        for k in yaml_keys:
            if isinstance(curr, dict) and k in curr:
                curr = curr[k]
            else:
                curr = None
                break
        if curr is not None:
            return curr

        return default

    # Parse port safely
    port_raw = get_val("PORT", ["server", "port"], 8008)
    try:
        port = int(port_raw)
    except (ValueError, TypeError):
        port = 8008

    # Parse tagging_enabled safely
    tagging_raw = get_val("TAGGING_ENABLED", ["tagger", "enabled"], True)
    if isinstance(tagging_raw, str):
        tagging_enabled = tagging_raw.lower() in ("true", "1", "yes")
    else:
        tagging_enabled = bool(tagging_raw)

    data_dir_raw = get_val("DATA_DIR", ["storage", "data_dir"], None)
    data_dir = Path(data_dir_raw) if data_dir_raw else Path.home() / ".brainmarks"

    settings = Settings(
        host=str(get_val("HOST", ["server", "host"], "127.0.0.1")),
        port=port,
        data_dir=data_dir,
        llm_base_url=str(get_val("LLM_BASE_URL", ["llm", "base_url"], "http://localhost:11434/v1")),

        llm_api_key=str(get_val("LLM_API_KEY", ["llm", "api_key"], "ollama")),
        llm_model=str(get_val("LLM_MODEL", ["llm", "model"], "llama3.2:3b")),
        embedding_model=str(get_val("EMBEDDING_MODEL", ["embedding", "model"], "all-MiniLM-L6-v2")),
        tagger_model=get_val("TAGGER_MODEL", ["tagger", "model"], None) or None,
        tagger_base_url=get_val("TAGGER_BASE_URL", ["tagger", "base_url"], None) or None,
        tagging_enabled=tagging_enabled,
        privacy_mode=str(get_val("PRIVACY_MODE", ["privacy", "mode"], "strict")),
    )

    return settings
