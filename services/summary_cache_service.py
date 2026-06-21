from utils.hashing import compute_hash


class SummaryCacheService:
    def __init__(
        self,
        redis_client,
        *,
        cache_prefix: str,
        cache_ttl: int,
    ) -> None:
        self.redis_client = redis_client
        self.cache_prefix = cache_prefix
        self.cache_ttl = cache_ttl

    def build_summary_key(
        self,
        *,
        content: str,
        language: str,
        detected_kind: str,
    ) -> str:
        content_hash = compute_hash(content)
        safe_language = (language or "text").strip().lower()
        safe_kind = (detected_kind or "unknown").strip().lower()
        return f"{self.cache_prefix}:summary:{safe_kind}:{safe_language}:{content_hash}"

    async def get_summary(
        self,
        *,
        content: str,
        language: str,
        detected_kind: str,
    ) -> str | None:
        key = self.build_summary_key(
            content=content,
            language=language,
            detected_kind=detected_kind,
        )
        value = await self.redis_client.get(key)
        if isinstance(value, bytes):
            return value.decode("utf-8")
        return value

    async def set_summary(
        self,
        *,
        content: str,
        language: str,
        detected_kind: str,
        summary: str,
    ) -> None:
        key = self.build_summary_key(
            content=content,
            language=language,
            detected_kind=detected_kind,
        )
        await self.redis_client.set(key, summary, ex=self.cache_ttl)