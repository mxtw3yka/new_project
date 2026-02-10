import pytest
from unittest.mock import Mock, AsyncMock
from datetime import datetime, timedelta
import asyncio
from context.context_manager import ContextManager, UserContext

class TestContextManager:
    @pytest.mark.asyncio
    async def test_save_and_get_context(self):
        cm = ContextManager()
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
    async def test_context_expiration(self):
        cm = ContextManager()
        cm.expiry_time = timedelta(seconds=0.1)
        
        await cm.save_context(123, "code", "mode")
        
        context1 = await cm.get_context(123)
        assert context1 is not None
        await asyncio.sleep(0.2)
        
        context2 = await cm.get_context(123)
        assert context2 is None

    @pytest.mark.asyncio
    async def test_clear_context(self):
        cm = ContextManager()
        
        await cm.save_context(123, "code", "mode")
        await cm.clear_context(123)
        
        context = await cm.get_context(123)
        assert context is None

    @pytest.mark.asyncio
    async def test_detect_language(self):
        cm = ContextManager()
        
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
    async def test_concurrent_access(self):
        cm = ContextManager()
        
        async def save_for_user(user_id):
            await cm.save_context(user_id, f"code_{user_id}", "mode")
            return await cm.get_context(user_id)
        
        tasks = [save_for_user(i) for i in range(10)]
        results = await asyncio.gather(*tasks)
        
        assert all(r is not None for r in results)
        assert len(set(r.code for r in results)) == 10