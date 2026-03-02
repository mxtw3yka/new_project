import pytest
from unittest.mock import patch, AsyncMock, Mock, ANY, MagicMock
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
        mock_context_manager = AsyncMock()
        mock_context_manager.get_context.return_value = None
        with patch('bot.main_logger') as mock_logger, \
            patch('bot.context_manager', mock_context_manager):
            await bot.cmd_start(message, state, context_manager=mock_context_manager)
            current_state = await state.get_state()
            assert current_state == 'UserState:waiting_for_code'
            message.answer.assert_called_once()
            call_args = message.answer.call_args
            assert 'CodexMIREA' in call_args[0][0]
            assert call_args[1]['parse_mode'] == 'Markdown'

    @pytest.mark.asyncio
    async def test_mode_selection_with_existing_context(self):
        callback = AsyncMock()
        callback.from_user.id = 123
        callback.data = 'mode:code_review'
        callback.message = AsyncMock()
        storage = MemoryStorage()
        state = FSMContext(storage=storage, key='123')
        mock_context = AsyncMock()
        mock_context.code = 'def test(): pass'
        mock_context.mode = 'Ревью Кода'
        mock_context.language = 'python'
        mock_context.is_from_file = False
        mock_context_manager = AsyncMock()
        mock_context_manager.get_context.return_value = mock_context
        with patch('bot.context_manager', mock_context_manager), \
            patch('bot.prompts.MODES', {'code_review': {'title': 'Ревью Кода'}}):
            await bot.process_mode_selection(callback, state)
    @pytest.mark.asyncio
    async def test_quick_action_processing(self):
        callback = AsyncMock()
        callback.from_user.id = 123
        callback.data = 'action:check_syntax'
        callback.message = AsyncMock()
        callback.message.edit_text = AsyncMock()
        callback.message.answer = AsyncMock()
        storage = MemoryStorage()
        key = '123'
        state = FSMContext(storage=storage, key=key)
        await state.update_data(selected_mode='Ревью Кода')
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
        mock_splitter = MagicMock()
        mock_splitter.split_message.return_value = ['Синтаксис верный']
        with patch('bot.code_processor', mock_processor), \
            patch('bot.context_manager', mock_context_manager), \
            patch('bot.message_splitter', mock_splitter):
            await bot.process_quick_action(
                callback, 
                state, 
                code_processor=mock_processor,      
                context_manager=mock_context_manager  
            )
            mock_processor.process.assert_called_once()
            args, kwargs = mock_processor.process.call_args
            assert kwargs['code'] == 'def test(): pass'
            assert kwargs.get('action_key') == 'check_syntax'