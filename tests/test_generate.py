from unittest.mock import AsyncMock, patch

import pytest

from generate import generate


class TestGenerate:
    @pytest.mark.asyncio
    async def test_generate_with_special_mode(self):
        mock_response = "Анализ кода выполнен"
        with patch(
            "generate.client.chat.completions.create", new_callable=AsyncMock
        ) as mock_create:
            mock_create.return_value.choices[0].message.content = mock_response
            result = await generate("Проанализируй код: def test(): pass", mode="Ревью Кода")
            assert result == mock_response
            call_args = mock_create.call_args[1]["messages"]
            system_message = call_args[0]
            assert system_message["role"] == "system"
            assert "senior developer" in system_message["content"]
            assert "code review" in system_message["content"]

    @pytest.mark.asyncio
    async def test_generate_with_default_mode(self):
        with patch(
            "generate.client.chat.completions.create", new_callable=AsyncMock
        ) as mock_create:
            mock_create.return_value.choices[0].message.content = "Ответ"
            result = await generate("Простой запрос")
            assert result == "Ответ"
            call_args = mock_create.call_args[1]["messages"]
            system_message = call_args[0]
            assert "experienced senior developer" in system_message["content"]
            assert "ALWAYS respond in Russian" in system_message["content"]

    @pytest.mark.asyncio
    async def test_generate_api_error(self):
        with patch(
            "generate.client.chat.completions.create",
            side_effect=Exception("API недоступен"),
            new_callable=AsyncMock,
        ):
            with pytest.raises(Exception) as exc_info:
                await generate("Запрос")
            assert "API недоступен" in str(exc_info.value)
