import json
import os
from dataclasses import dataclass, field

from .contracts import Principal


@dataclass(frozen=True)
class Settings:
    """Process configuration. Secrets come from the environment, never from source."""

    database_url: str
    auth_keys: dict[str, Principal]
    provider: str = "fixture"
    azure_endpoint: str = ""
    azure_embedding_deployment: str = ""
    azure_chat_deployment: str = ""
    azure_api_version: str = "2024-10-21"
    azure_api_key: str = field(default="", repr=False)
    max_document_bytes: int = 512 * 1024
    max_chunks: int = 40  # budget: documents needing more extraction calls are rejected
    chunk_max_chars: int = 800
    run_deadline_seconds: float = 20.0  # whole-run deadline; nothing is stored after it expires
    model_max_retries: int = 2  # bounded retries for transient extractor and embedder failures
    retry_backoff_seconds: float = 0.5
    max_concurrent_runs: int = 4  # beyond this, submissions get 429 CAPACITY_EXHAUSTED
    graph_overview_limit: int = 60
    fault_injection_enabled: bool = False

    @classmethod
    def from_env(cls) -> "Settings":
        keys = json.loads(os.environ["AUTH_KEYS"])
        if not isinstance(keys, dict) or not keys:
            raise ValueError("AUTH_KEYS must be a non-empty object")
        if any(len(key) < 32 or key.startswith("replace-") for key in keys):
            raise ValueError("Every API key must be random and at least 32 characters")
        provider = os.getenv("MODEL_PROVIDER", "fixture")
        if provider not in {"fixture", "azure"}:
            raise ValueError("MODEL_PROVIDER must be fixture or azure")
        endpoint = os.getenv("AZURE_OPENAI_ENDPOINT", "")
        embedding = os.getenv("AZURE_OPENAI_EMBEDDING_DEPLOYMENT", "")
        chat = os.getenv("AZURE_OPENAI_CHAT_DEPLOYMENT", "")
        if provider == "azure" and not (endpoint and embedding and chat):
            raise ValueError("Azure provider requires endpoint, chat and embedding deployments")
        return cls(
            database_url=os.environ["DATABASE_URL"],
            auth_keys={key: Principal.model_validate(value) for key, value in keys.items()},
            provider=provider,
            azure_endpoint=endpoint,
            azure_embedding_deployment=embedding,
            azure_chat_deployment=chat,
            azure_api_version=os.getenv("AZURE_OPENAI_API_VERSION", "2024-10-21"),
            azure_api_key=os.getenv("AZURE_OPENAI_API_KEY", ""),
            run_deadline_seconds=float(os.getenv("RUN_DEADLINE_SECONDS", "20")),
            model_max_retries=int(os.getenv("MODEL_MAX_RETRIES", "2")),
            max_chunks=int(os.getenv("MAX_CHUNKS", "40")),
            fault_injection_enabled=os.getenv("FAULT_INJECTION_ENABLED", "false").lower() == "true",
        )
