
import pytest
from fakeredis.aioredis import FakeRedis

from services.study_progress_store import StudyProgressStore


@pytest.fixture
async def redis_client():
    client = FakeRedis(decode_responses=True)
    yield client
    await client.flushall()
    await client.aclose()


@pytest.mark.asyncio
async def test_record_answer_deduplicates_same_question(redis_client):
    store = StudyProgressStore(redis_client)

    await store.record_answer(
        user_id=1,
        question_key="same code + same question",
        category="logic",
        total_score=4,
        label="ok",
    )
    await store.record_answer(
        user_id=1,
        question_key="same code + same question",
        category="logic",
        total_score=7,
        label="strong",
    )

    progress = await store.get_progress(1)

    assert progress.answers_reviewed == 1
    assert progress.strong_answers == 1
    assert progress.category_totals == {"logic": 1}
    assert progress.category_strong == {"logic": 1}


@pytest.mark.asyncio
async def test_record_answer_updates_streak(redis_client):
    store = StudyProgressStore(redis_client)

    await store.record_answer(
        user_id=2,
        question_key="q1",
        category="overview",
        total_score=6,
        label="strong",
    )

    key = store._key(2)
    await redis_client.hset(key, "last_training_date", "2026-03-27")
    await redis_client.hset(key, "current_streak", 1)
    await redis_client.hset(key, "longest_streak", 1)

    class _FrozenDateTime:
        @classmethod
        def now(cls, tz=None):
            import datetime as _dt
            return _dt.datetime(2026, 3, 28, 12, 0, tzinfo=_dt.UTC)

        @classmethod
        def fromisoformat(cls, value):
            import datetime as _dt
            return _dt.datetime.fromisoformat(value)

    # direct call keeps the test deterministic without patching module globals
    await store._record_training_day(key=key, today="2026-03-28")
    progress = await store.get_progress(2)

    assert progress.current_streak == 2
    assert progress.longest_streak == 2
    assert progress.last_training_date == "2026-03-28"
