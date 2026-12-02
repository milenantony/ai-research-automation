import os
from time import sleep

from google import genai
from google.genai import errors, types

from app.services.llm_exceptions import LLMConfigurationError, LLMProviderError
from app.services.passage_retrieval import EMBEDDING_DIMENSIONS


class GeminiEmbeddingProvider:
    model = "gemini-embedding-001"

    def __init__(self):
        api_key = os.getenv("GEMINI_API_KEY")
        if not api_key:
            raise LLMConfigurationError("GEMINI_API_KEY is missing")
        self.client = genai.Client(api_key=api_key)

    def embed(self, content: str, *, is_query: bool) -> list[float]:
        return self._embed(content, expected=1, is_query=is_query)[0]

    def embed_documents(self, contents: list[str]) -> list[list[float]]:
        embeddings = []
        for start in range(0, len(contents), 32):
            batch = contents[start:start + 32]
            embeddings.extend(self._embed(batch, expected=len(batch), is_query=False))
        return embeddings

    def _embed(self, contents: str | list[str], *, expected: int, is_query: bool) -> list[list[float]]:
        config = types.EmbedContentConfig(
            task_type="RETRIEVAL_QUERY" if is_query else "RETRIEVAL_DOCUMENT",
            output_dimensionality=EMBEDDING_DIMENSIONS,
        )
        for attempt in range(3):
            try:
                response = self.client.models.embed_content(
                    model=self.model, contents=contents, config=config,
                )
                break
            except errors.APIError as exc:
                delay = self._quota_retry_delay(exc)
                if delay is None or attempt == 2:
                    raise LLMProviderError("Gemini embedding request failed") from exc
                sleep(delay + 1)
            except Exception as exc:
                raise LLMProviderError("Gemini embedding request failed") from exc

        vectors = [embedding.values for embedding in (response.embeddings or [])]
        if len(vectors) != expected or not all(vectors):
            raise LLMProviderError("Gemini returned incomplete embeddings")
        return vectors


    @staticmethod
    def _quota_retry_delay(error: errors.APIError) -> float | None:
        if error.code != 429:
            return None
        for detail in error.details.get("error", {}).get("details", []):
            if detail.get("@type") != "type.googleapis.com/google.rpc.RetryInfo":
                continue
            retry_delay = detail.get("retryDelay", "")
            if not isinstance(retry_delay, str) or not retry_delay.endswith("s"):
                continue
            try:
                seconds = float(retry_delay[:-1])
            except ValueError:
                continue
            if 0 <= seconds <= 60:
                return seconds
        return None
