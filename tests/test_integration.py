import pytest
from unittest.mock import patch, AsyncMock, Mock, ANY
from aiogram import types
from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.memory import MemoryStorage
import bot
import keyboard
from services.code_processor import CodeProcessor

class TestBotIntegration:
    @pytest.mark.asyncio
    async def test_start_command(self):
        message = AsyncMock()
        message.from_user.id = 123
        message.from_user.username = 'test_user'
        message.text = '/start'
        key = '123:123'

        state = FSMContext(MemoryStorage(), key)

        with patch('bot.main_logger') as mock_logger:
            await bot.cmd_start(message, state)

            current_state = await state.get_state()
            assert current_state == 'UserState:waiting_for_mode'

            message.answer.assert_called_once()
            call_args = message.answer.call_args
            assert 'Code Review Assistant' in call_args[0][0]
            assert call_args[1]['parse_mode'] == 'Markdown'

    @pytest.mark.asyncio
    async def test_mode_selection_with_existing_context(self):
        message = AsyncMock()
        message.from_user.id = 123
        message.text = 'Ревью Кода'
        key = '123:123'

        state = FSMContext(MemoryStorage(), key)
        await state.set_state(bot.UserState.waiting_for_mode)

        mock_context = AsyncMock()
        mock_context.code = 'def test(): pass'
        mock_context.mode = 'Ревью Кода'
        mock_context.is_from_file = False
        mock_context.language = 'python'

        mock_context_manager = AsyncMock()
        mock_context_manager.get_context.return_value = mock_context

        with patch('bot.create_quick_actions_keyboard') as mock_keyboard:
            mock_keyboard.return_value = 'keyboard_mock'

            await bot.handle_mode_selection(
                message,
                state,
                mock_context_manager
            )

            mock_context_manager.save_context.assert_called_once_with(
                123,
                mock_context.code,
                'Ревью Кода',
                language='python',
                is_from_file=False
            )
            message.answer.assert_called_once()
            assert 'сохраненный код' in message.answer.call_args[0][0].lower()

    @pytest.mark.asyncio
    async def test_quick_action_processing(self):
        callback = AsyncMock()
        callback.from_user.id = 123
        callback.data = 'quick_check_syntax'
        callback.message = AsyncMock()
        key = '123:123'
        state = FSMContext(MemoryStorage(), key)

        mock_context = AsyncMock()
        mock_context.code = 'def test(): pass'
        mock_context.mode = 'Ревью Кода'
        mock_context.is_from_file = False
        mock_context.language = 'python'

        mock_context_manager = AsyncMock()
        mock_context_manager.get_context.return_value = mock_context

        mock_processor = AsyncMock()
        mock_processor.process.return_value = {
            'success': True,
            'message': 'Синтаксис верный'
        }

        with patch('bot.prompts.get_mode_by_key_or_title') as mock_prompts:
            mock_prompts.return_value = {
                    "actions": {
                    "check_syntax": {
                        "button_text": "Проверить синтаксис",
                        "prompt": "Проверь синтаксис"
                    }
                }
            }
            
            await bot.handle_quick_action(
                callback, state,
                mock_processor,
                mock_context_manager,
                AsyncMock()
            )

            mock_processor.process.assert_called_once()
            callback.message.answer.assert_called()