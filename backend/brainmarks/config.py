import os
import ipaddress
import secrets
import json
from urllib.parse import urlparse
from typing import Optional, Dict, Any, List
from pathlib import Path
from pydantic import BaseModel, Field, model_validator
from dotenv import load_dotenv, dotenv_values
import yaml


class McpServerConfig(BaseModel):
    name: str
    command: Optional[str] = None
    args: List[str] = Field(default_factory=list)
    url: Optional[str] = None
    auth_token: Optional[str] = None
    enabled: bool = True



PROVIDER_BASE_URLS: Dict[str, str] = {
    "ollama": "http://localhost:11434/v1",
    "openai": "https://api.openai.com/v1",
    "groq": "https://api.groq.com/openai/v1",
    "anthropic": "https://api.anthropic.com/v1",
    "openrouter": "https://openrouter.ai/api/v1",
}


def resolve_litellm_model(provider: str, model: str) -> str:
    """Return the provider-prefixed model string litellm requires.

    - empty provider: model passes through
    - ollama: prefixed ``ollama/<model>`` so litellm routes to the Ollama
      provider using the configured api_base (litellm rejects a bare model name
      for ollama, #263)
    - custom (OpenAI-compatible endpoint): prefixed with ``openai/`` so litellm
      routes to the OpenAI-compatible path using the custom api_base
    - any other provider: prefixed with ``<provider>/`` unless already prefixed
    """
    provider = (provider or "").lower()
    model = (model or "").strip()
    if provider == "":
        return model
    if provider == "ollama":
        return f"ollama/{model}" if not model.startswith("ollama/") else model
    if provider == "custom":
        return f"openai/{model}" if not model.startswith("openai/") else model
    return f"{provider}/{model}" if not model.startswith(f"{provider}/") else model


def resolve_litellm_base_url(provider: str, base_url: Optional[str]) -> Optional[str]:
    """Return the api_base litellm needs for the provider.

    The native litellm 'ollama/' provider hits /api/chat directly, so the base
    must NOT carry the OpenAI-compatible '/v1' suffix (litellm appends its own
    path → 404 otherwise, #263). Other providers pass through unchanged.
    """
    if not base_url:
        return base_url
    if (provider or "").lower() == "ollama":
        cleaned = base_url.rstrip("/")
        if cleaned.endswith("/v1"):
            return cleaned[:-3]
    return base_url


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
    llm_provider: str = Field(default="ollama")
    llm_base_url: str = Field(default="http://localhost:11434/v1")
    llm_api_key: str = Field(default="ollama")
    llm_model: str = Field(default="qwen2.5:1.5b")
    embedding_provider: str = Field(default="local")
    embedding_model: str = Field(default="all-MiniLM-L6-v2")
    embedding_base_url: Optional[str] = Field(default=None)
    embedding_api_key: Optional[str] = Field(default=None)

    # Tagger config — categories (v5): one category per source across all source types.
    # Default OFF: zero LLM calls and no category UI until a user enables it.
    tagger_model: Optional[str] = Field(default=None)
    tagger_base_url: Optional[str] = Field(default=None)
    tagging_enabled: bool = Field(default=False)

    # Memory config. backend: 'local' (air-gapped SQLite+vectors) or 'mem0'
    # (Mem0 library, LLM-based extraction — opt-in).
    memory_backend: str = Field(default="local")
    memory_enabled: bool = Field(default=True)

    # Graph memory (opt-in; default OFF). Uses a lightweight entity-relation store.
    cognee_enabled: bool = Field(default=False)

    # MCP server (P2-D1): stdio via CLI always available; HTTP is opt-in localhost.
    mcp_enabled: bool = Field(default=True)
    mcp_http_enabled: bool = Field(default=False)
    mcp_http_port: int = Field(default=8900)

    # MCP client servers (P2-D2): external MCP servers whose tools join the agent loop.
    mcp_servers: List[McpServerConfig] = Field(default_factory=list)

    # Tool-permission policies (P2-D3): tool name -> allow | ask | deny.
    tool_policies: Dict[str, str] = Field(default_factory=dict)

    # Dead-link probe (P2-F1): opt-in background health check of stored sources.
    dead_link_probe_enabled: bool = Field(default=False)
    dead_link_probe_interval_hours: int = Field(default=168)

    # Scheduled digests (P2-H3): opt-in periodic summaries of saved topics.
    digest_enabled: bool = Field(default=False)
    digest_topics: List[str] = Field(default_factory=list)
    digest_interval_hours: int = Field(default=168)

    # Data storage path
    data_dir: Path = Field(default_factory=lambda: Path.home() / ".brainmarks")

    # Privacy mode: 'strict' or 'disabled'
    privacy_mode: str = Field(default="strict")

    # Access token for API / extension auth
    access_token: str = Field(default="")

    # Backend URL clients should use (remote mode P2-G2); default localhost.
    backend_url: str = Field(default="http://127.0.0.1:8008")

    # Run traces (P2-J1): always-on local session traces + Langfuse opt-in export.
    langfuse_host: Optional[str] = Field(default=None)
    langfuse_public_key: Optional[str] = Field(default=None)
    langfuse_secret_key: Optional[str] = Field(default=None)

    # Evaluation toggles (P2-J3): each independently switchable in Admin.
    eval_agent_metrics: bool = Field(default=False)
    eval_rag_metrics: bool = Field(default=False)
    eval_llm_judge: bool = Field(default=False)
    # Sampled live auto-eval (P2-J6): "off" | "1-in-5" | "1-in-10" | "1-in-20".
    # Samples real chat responses and runs the ground-truth-free trio.
    eval_live_sampling: str = Field(default="off")

    # Agent-side caching (P2-J5): toggles + answer TTL (hours).
    cache_embedding: bool = Field(default=True)
    cache_retrieval: bool = Field(default=True)
    cache_answer: bool = Field(default=True)
    cache_answer_ttl_hours: int = Field(default=24)
    # Live-tool answers (P2-J5, #199): cache web_search/fetch_page answers too, with a
    # short TTL since web content goes stale. Separate toggle + TTL.
    cache_live_tools: bool = Field(default=True)
    cache_live_tools_ttl_hours: int = Field(default=1)


    @model_validator(mode="after")
    def validate_provider_and_privacy(self) -> "Settings":
        provider_key = self.llm_provider.lower()
        if provider_key not in PROVIDER_BASE_URLS and provider_key != "custom":
            valid_list = ", ".join(list(PROVIDER_BASE_URLS.keys()) + ["custom"])
            raise ValueError(f"Unknown provider '{self.llm_provider}'. Must be one of: {valid_list}")

        emb_provider = self.embedding_provider.lower()
        if emb_provider not in ("local", "openai", "voyage", "custom"):
            raise ValueError(f"Unknown embedding provider '{self.embedding_provider}'. Must be one of: local, openai, voyage, custom")

        if self.eval_live_sampling not in ("off", "1-in-5", "1-in-10", "1-in-20"):
            self.eval_live_sampling = "off"

        if self.memory_backend.lower() not in ("local", "mem0"):
            raise ValueError(f"Unknown memory backend '{self.memory_backend}'. Must be one of: local, mem0")

        # Resolve base URL from provider map if default/unspecified
        if provider_key in PROVIDER_BASE_URLS:
            # If base_url was not custom-modified away from default, resolve from provider
            if self.llm_base_url == "http://localhost:11434/v1" or not self.llm_base_url:
                self.llm_base_url = PROVIDER_BASE_URLS[provider_key]

        # Privacy mode validation
        if self.privacy_mode.lower() == "strict":
            is_cloud = provider_key in ("openai", "groq", "anthropic", "openrouter")
            if is_cloud or (self.llm_base_url and not is_localhost_url(self.llm_base_url)):
                raise ValueError(
                    f"PRIVACY_MODE=strict blocks non-localhost LLM provider '{self.llm_provider}' ({self.llm_base_url}). Requires PRIVACY_MODE=disabled."
                )
            if emb_provider in ("openai", "voyage"):
                raise ValueError(
                    f"PRIVACY_MODE=strict blocks non-localhost Embedding provider '{self.embedding_provider}'. Requires PRIVACY_MODE=disabled."
                )
            if self.embedding_base_url and not is_localhost_url(self.embedding_base_url):
                raise ValueError(
                    f"PRIVACY_MODE=strict blocks non-localhost Embedding endpoint: {self.embedding_base_url}"
                )
            if self.tagger_base_url and not is_localhost_url(self.tagger_base_url):
                raise ValueError(
                    f"PRIVACY_MODE=strict blocks non-localhost Tagger endpoint: {self.tagger_base_url}"
                )
        return self


def load_settings(config_path: Optional[str] = None) -> Settings:
    """Load settings with precedence: Environment Vars > YAML config > data_dir/.env > CWD .env > Defaults."""
    initial_env = dict(os.environ)

    # 1. Determine data_dir location
    data_dir_env = initial_env.get("DATA_DIR")
    data_dir = Path(data_dir_env) if data_dir_env else Path.home() / ".brainmarks"
    data_dir_env_file = data_dir / ".env"

    data_dir_dotenv: Dict[str, Optional[str]] = {}
    if data_dir_env_file.exists() and data_dir_env_file.is_file():
        data_dir_dotenv = dotenv_values(dotenv_path=data_dir_env_file)

    # 2. CWD .env file
    cwd_env_file = Path.cwd() / ".env"
    cwd_dotenv: Dict[str, Optional[str]] = {}
    if cwd_env_file.exists() and cwd_env_file.is_file():
        cwd_dotenv = dotenv_values(dotenv_path=cwd_env_file)

    # 3. Optional YAML configuration file
    yaml_data: Dict[str, Any] = {}
    if config_path:
        path = Path(config_path)
        if path.exists() and path.is_file():
            with open(path, "r", encoding="utf-8") as f:
                loaded = yaml.safe_load(f)
                if isinstance(loaded, dict):
                    yaml_data = loaded

    def get_val(env_name: str, yaml_keys: list[str], default: Any) -> Any:
        # Precedence 1: Shell environment variables
        if env_name in initial_env and initial_env[env_name] != "":
            return initial_env[env_name]

        # Precedence 2: YAML configuration file
        curr = yaml_data
        for k in yaml_keys:
            if isinstance(curr, dict) and k in curr:
                curr = curr[k]
            else:
                curr = None
                break
        if curr is not None:
            return curr

        # Precedence 3: data_dir/.env (~/.brainmarks/.env) — the runtime config the
        # Admin panel manages. It must win over a repo-level CWD .env so that changes
        # made in Admin actually take effect after restart.
        if env_name in data_dir_dotenv and data_dir_dotenv[env_name] is not None and data_dir_dotenv[env_name] != "":
            return data_dir_dotenv[env_name]

        # Precedence 4: CWD .env file (repo-level dev convenience)
        if env_name in cwd_dotenv and cwd_dotenv[env_name] is not None and cwd_dotenv[env_name] != "":
            return cwd_dotenv[env_name]

        # Precedence 5: Default value
        return default

    port_raw = get_val("PORT", ["server", "port"], 8008)
    try:
        port = int(port_raw)
    except (ValueError, TypeError):
        port = 8008

    tagging_raw = get_val("TAGGING_ENABLED", ["tagger", "enabled"], False)
    if isinstance(tagging_raw, str):
        tagging_enabled = tagging_raw.lower() in ("true", "1", "yes")
    else:
        tagging_enabled = bool(tagging_raw)

    memory_raw = get_val("MEMORY_ENABLED", ["memory", "enabled"], True)
    if isinstance(memory_raw, str):
        memory_enabled = memory_raw.lower() in ("true", "1", "yes")
    else:
        memory_enabled = bool(memory_raw)

    memory_backend = str(get_val("MEMORY_BACKEND", ["memory", "backend"], "local")).lower()

    cognee_raw = get_val("COGNEE_ENABLED", ["cognee", "enabled"], False)
    if isinstance(cognee_raw, str):
        cognee_enabled = cognee_raw.lower() in ("true", "1", "yes")
    else:
        cognee_enabled = bool(cognee_raw)

    mcp_raw = get_val("MCP_ENABLED", ["mcp", "enabled"], True)
    mcp_enabled = str(mcp_raw).lower() in ("true", "1", "yes") if isinstance(mcp_raw, str) else bool(mcp_raw)
    mcp_http_raw = get_val("MCP_HTTP_ENABLED", ["mcp", "http_enabled"], False)
    mcp_http_enabled = str(mcp_http_raw).lower() in ("true", "1", "yes") if isinstance(mcp_http_raw, str) else bool(mcp_http_raw)
    mcp_port_raw = get_val("MCP_HTTP_PORT", ["mcp", "http_port"], 8900)
    try:
        mcp_http_port = int(mcp_port_raw)
    except (ValueError, TypeError):
        mcp_http_port = 8900

    mcp_servers_raw = get_val("MCP_SERVERS", ["mcp", "servers"], "[]")
    mcp_servers: List[McpServerConfig] = []
    if isinstance(mcp_servers_raw, str) and mcp_servers_raw.strip():
        try:
            parsed = json.loads(mcp_servers_raw)
            mcp_servers = [McpServerConfig(**s) for s in parsed if isinstance(s, dict)]
        except Exception:
            mcp_servers = []

    digest_topics_raw = get_val("DIGEST_TOPICS", ["digest", "topics"], "[]")
    digest_topics: List[str] = []
    if isinstance(digest_topics_raw, str) and digest_topics_raw.strip():
        try:
            parsed_topics = json.loads(digest_topics_raw)
            if isinstance(parsed_topics, list):
                digest_topics = [str(t) for t in parsed_topics if str(t).strip()]
        except Exception:
            digest_topics = []

    tool_policies_raw = get_val("TOOL_POLICIES", ["permissions", "tool_policies"], "{}")
    tool_policies: Dict[str, str] = {}
    if isinstance(tool_policies_raw, str) and tool_policies_raw.strip():
        try:
            parsed_pol = json.loads(tool_policies_raw)
            if isinstance(parsed_pol, dict):
                tool_policies = {str(k): str(v) for k, v in parsed_pol.items() if str(v) in ("allow", "ask", "deny")}
        except Exception:
            tool_policies = {}

    provider = str(get_val("PROVIDER", ["llm", "provider"], get_val("LLM_PROVIDER", ["llm", "provider"], "ollama")))
    base_url = str(get_val("LLM_BASE_URL", ["llm", "base_url"], PROVIDER_BASE_URLS.get(provider.lower(), "http://localhost:11434/v1")))

    settings = Settings(
        host=str(get_val("HOST", ["server", "host"], "127.0.0.1")),
        port=port,
        data_dir=data_dir,
        llm_provider=provider,
        llm_base_url=base_url,
        llm_api_key=str(get_val("LLM_API_KEY", ["llm", "api_key"], "ollama")),
        llm_model=str(get_val("LLM_MODEL", ["llm", "model"], "qwen2.5:1.5b")),
        embedding_provider=str(get_val("EMBEDDING_PROVIDER", ["embedding", "provider"], "local")),
        embedding_model=str(get_val("EMBEDDING_MODEL", ["embedding", "model"], "all-MiniLM-L6-v2")),
        embedding_base_url=get_val("EMBEDDING_BASE_URL", ["embedding", "base_url"], None) or None,
        embedding_api_key=get_val("EMBEDDING_API_KEY", ["embedding", "api_key"], None) or None,
        tagger_model=get_val("TAGGER_MODEL", ["tagger", "model"], None) or None,
        tagger_base_url=get_val("TAGGER_BASE_URL", ["tagger", "base_url"], None) or None,
        tagging_enabled=tagging_enabled,
        memory_enabled=memory_enabled,
        memory_backend=memory_backend,
        cognee_enabled=cognee_enabled,
        mcp_enabled=mcp_enabled,
        mcp_http_enabled=mcp_http_enabled,
        mcp_http_port=mcp_http_port,
        mcp_servers=mcp_servers,
        tool_policies=tool_policies,
        dead_link_probe_enabled=str(get_val("DEAD_LINK_PROBE_ENABLED", ["probe", "enabled"], "false")).lower() in ("true", "1", "yes"),
        dead_link_probe_interval_hours=int(get_val("DEAD_LINK_PROBE_INTERVAL_HOURS", ["probe", "interval_hours"], 168)),
        digest_enabled=str(get_val("DIGEST_ENABLED", ["digest", "enabled"], "false")).lower() in ("true", "1", "yes"),
        digest_topics=digest_topics,
        digest_interval_hours=int(get_val("DIGEST_INTERVAL_HOURS", ["digest", "interval_hours"], 168)),
        privacy_mode=str(get_val("PRIVACY_MODE", ["privacy", "mode"], "strict")),
        backend_url=str(get_val("BACKEND_URL", ["server", "backend_url"], "http://127.0.0.1:8008")),
        langfuse_host=get_val("LANGFUSE_HOST", ["langfuse", "host"], None) or None,
        langfuse_public_key=get_val("LANGFUSE_PUBLIC_KEY", ["langfuse", "public_key"], None) or None,
        langfuse_secret_key=get_val("LANGFUSE_SECRET_KEY", ["langfuse", "secret_key"], None) or None,
        eval_agent_metrics=str(get_val("EVAL_AGENT_METRICS", ["eval", "agent_metrics"], "false")).lower() in ("true", "1", "yes"),
        eval_rag_metrics=str(get_val("EVAL_RAG_METRICS", ["eval", "rag_metrics"], "false")).lower() in ("true", "1", "yes"),
        eval_llm_judge=str(get_val("EVAL_LLM_JUDGE", ["eval", "llm_judge"], "false")).lower() in ("true", "1", "yes"),
        eval_live_sampling=str(get_val("EVAL_LIVE_SAMPLING", ["eval", "live_sampling"], "off")).lower(),
        cache_embedding=str(get_val("CACHE_EMBEDDING", ["cache", "embedding"], "true")).lower() in ("true", "1", "yes"),
        cache_retrieval=str(get_val("CACHE_RETRIEVAL", ["cache", "retrieval"], "true")).lower() in ("true", "1", "yes"),
        cache_answer=str(get_val("CACHE_ANSWER", ["cache", "answer"], "true")).lower() in ("true", "1", "yes"),
        cache_answer_ttl_hours=int(get_val("CACHE_ANSWER_TTL_HOURS", ["cache", "answer_ttl_hours"], 24)),
        cache_live_tools=str(get_val("CACHE_LIVE_TOOLS", ["cache", "live_tools"], "true")).lower() in ("true", "1", "yes"),
        cache_live_tools_ttl_hours=int(get_val("CACHE_LIVE_TOOLS_TTL_HOURS", ["cache", "live_tools_ttl_hours"], 1)),
        access_token="",
    )

    token_val = get_val("ACCESS_TOKEN", ["security", "access_token"], get_val("TOKEN", ["security", "token"], None))
    if not token_val:
        token_val = secrets.token_hex(16)
        # Persist generated ACCESS_TOKEN to data_dir/.env if not present
        try:
            data_dir.mkdir(parents=True, exist_ok=True)
            env_file = data_dir / ".env"
            existing_lines = []
            if env_file.exists() and env_file.is_file():
                with open(env_file, "r", encoding="utf-8") as f:
                    existing_lines = f.readlines()
            if not any(line.strip().startswith("ACCESS_TOKEN=") for line in existing_lines):
                with open(env_file, "a", encoding="utf-8") as f:
                    f.write(f"ACCESS_TOKEN={token_val}\n")
                os.chmod(env_file, 0o600)
        except Exception:
            pass

    settings.access_token = str(token_val)

    return settings

