import pytest
import asyncio
from datetime import timedelta
from fakeredis.aioredis import FakeRedis
from context.context_manager import ContextManager

@pytest.fixture
async def redis_client():
    """Создаёт фейковый Redis клиент для тестов."""
    client = FakeRedis(decode_responses=True)
    yield client
    await client.flushall()  # очистка после каждого теста

@pytest.mark.asyncio
async def test_save_and_get_context(redis_client):
    cm = ContextManager(redis_client)
    test_code = "def test(): pass"

    await cm.save_context(
        user_id=123,
        code=test_code,
        mode="Ревью Кода",
        language="python"
    )

    context = await cm.get_context(123)
    assert context is not None
    assert context.code == test_code
    assert context.mode == "Ревью Кода"
    assert context.language == "python"

@pytest.mark.asyncio
async def test_context_expiration(redis_client):
    cm = ContextManager(redis_client)
    cm.expiry_time = timedelta(seconds=1)  # увеличиваем до 1 секунды

    await cm.save_context(123, "code", "mode")

    context = await cm.get_context(123)
    assert context is not None

    await asyncio.sleep(1.2)  # ждём чуть больше секунды

    context2 = await cm.get_context(123)
    assert context2 is None

@pytest.mark.asyncio
async def test_clear_context(redis_client):
    cm = ContextManager(redis_client)

    await cm.save_context(123, "code", "mode")
    await cm.clear_context(123)

    context = await cm.get_context(123)
    assert context is None

def test_detect_language(redis_client):
    cm = ContextManager(redis_client)

    test_cases = [
        ("def hello(): pass", "python"),
        ("function test() {}", "javascript"),
        ("public class Test {}", "java"),
        ("<?php echo 'test';", "php"),
        ("#include <stdio.h>", "c/c++"),
        ("просто текст", "text"),
    ]

    for code, expected_lang in test_cases:
        result = cm._detect_language(code)
        assert result == expected_lang, f"Failed for: {code[:30]}..."

@pytest.mark.asyncio
async def test_concurrent_access(redis_client):
    cm = ContextManager(redis_client)

    async def save_for_user(user_id):
        await cm.save_context(user_id, f"code_{user_id}", "mode")
        return await cm.get_context(user_id)

    tasks = [save_for_user(i) for i in range(10)]
    results = await asyncio.gather(*tasks)

    assert all(r is not None for r in results)
    assert len(set(r.code for r in results)) == 10