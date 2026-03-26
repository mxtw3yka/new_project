import pytest

from services.summary_cache_service import SummaryCacheService


class FakeRedis:
    def __init__(self):
        self.store = {}
        self.set_calls = []

    async def get(self, key):
        return self.store.get(key)

    async def set(self, key, value, ex=None):
        self.store[key] = value
        self.set_calls.append({"key": key, "value": value, "ex": ex})


@pytest.fixture
def cache():
    return SummaryCacheService(
        redis_client=FakeRedis(),
        cache_prefix="llm_cache",
        cache_ttl=3600,
    )


def test_build_summary_key_is_stable_for_same_content(cache):
    key1 = cache.build_summary_key(
        content="print('hello')",
        language="python",
        detected_kind="code",
    )
    key2 = cache.build_summary_key(
        content="print('hello')",
        language="python",
        detected_kind="code",
    )
    assert key1 == key2


def test_build_summary_key_changes_when_content_changes(cache):
    key1 = cache.build_summary_key(
        content="print('hello')",
        language="python",
        detected_kind="code",
    )
    key2 = cache.build_summary_key(
        content="print('world')",
        language="python",
        detected_kind="code",
    )
    assert key1 != key2


def test_build_summary_key_changes_when_language_changes(cache):
    key1 = cache.build_summary_key(
        content="same",
        language="python",
        detected_kind="code",
    )
    key2 = cache.build_summary_key(
        content="same",
        language="javascript",
        detected_kind="code",
    )
    assert key1 != key2


def test_build_summary_key_changes_when_detected_kind_changes(cache):
    key1 = cache.build_summary_key(
        content="same",
        language="python",
        detected_kind="code",
    )
    key2 = cache.build_summary_key(
        content="same",
        language="python",
        detected_kind="config",
    )
    assert key1 != key2


@pytest.mark.asyncio
async def test_get_summary_returns_none_on_cache_miss(cache):
    result = await cache.get_summary(
        content="print('hello')",
        language="python",
        detected_kind="code",
    )
    assert result is None


@pytest.mark.asyncio
async def test_set_summary_saves_value_with_ttl(cache):
    await cache.set_summary(
        content="print('hello')",
        language="python",
        detected_kind="code",
        summary="cached summary",
    )

    assert len(cache.redis_client.set_calls) == 1
    assert cache.redis_client.set_calls[0]["value"] == "cached summary"
    assert cache.redis_client.set_calls[0]["ex"] == 3600


@pytest.mark.asyncio
async def test_get_summary_returns_saved_value(cache):
    await cache.set_summary(
        content="print('hello')",
        language="python",
        detected_kind="code",
        summary="cached summary",
    )

    result = await cache.get_summary(
        content="print('hello')",
        language="python",
        detected_kind="code",
    )

    assert result == "cached summary"