"""Provider adapter. The pipeline depends on Extractor and Embedder protocols, never on a vendor SDK.

MODEL_PROVIDER=fixture (default) wires the deterministic extractor and hash embedder: no network, no cost.
MODEL_PROVIDER=azure wires Azure OpenAI chat (extraction) and embeddings (node vectors).
"""

from .config import Settings
from .extraction.azure_chat import AzureChatExtractor
from .extraction.base import Extractor
from .extraction.fixture import FixtureExtractor
from .ingestion.embed import AzureEmbedder, Embedder, FixtureEmbedder


def build_extractor(settings: Settings) -> Extractor:
    if settings.provider == "azure":
        return AzureChatExtractor(
            settings.azure_endpoint,
            settings.azure_chat_deployment,
            settings.azure_api_version,
            settings.azure_api_key,
            max_retries=settings.model_max_retries,
            backoff_seconds=settings.retry_backoff_seconds,
        )
    return FixtureExtractor()


def build_embedder(settings: Settings) -> Embedder:
    if settings.provider == "azure":
        return AzureEmbedder(
            settings.azure_endpoint,
            settings.azure_embedding_deployment,
            settings.azure_api_version,
            settings.azure_api_key,
            max_retries=settings.model_max_retries,
            backoff_seconds=settings.retry_backoff_seconds,
        )
    return FixtureEmbedder()
