import pytest
from unittest.mock import AsyncMock, patch, MagicMock
from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.memory import MemoryStorage

from routers.start_menu import cmd_start
from routers.analysis_flow import process_quick_action


class TestBotIntegration:
    @pytest.mark.asyncio
    async def test_start_command(self):
        message = AsyncMock()
        message.from_user.id = 123
        message.from_user.username = "test_user"
        message.from_user.first_name = "Test"
        message.from_user.last_name = None
        message.text = "/start"
        bot = AsyncMock()
        storage = MemoryStorage()
        state = FSMContext(storage=storage, key="123")

        mock_context_manager = AsyncMock()
        mock_context_manager.get_context.return_value = None

        with patch("routers.start_menu.main_logger"), \
             patch("routers.start_menu.request_logger"):
            await cmd_start(message, state, context_manager=mock_context_manager, bot=bot)

        current_state = await state.get_state()
        assert current_state == "UserState:waiting_for_code"
        message.answer.assert_called_once()


    @pytest.mark.asyncio
    async def test_quick_action_processing(self):
        callback = AsyncMock()
        callback.from_user.id = 123
        callback.data = "action:check_syntax"
        callback.message = AsyncMock()
        callback.message.edit_text = AsyncMock()
        callback.message.answer = AsyncMock()
        callback.message.chat.id = 456

        storage = MemoryStorage()
        state = FSMContext(storage=storage, key="123")
        await state.update_data(selected_mode="Ревью Кода")

        mock_context = AsyncMock()
        mock_context.code = "def test():\n    return 1\n"
        mock_context.mode = "Ревью Кода"
        mock_context.is_from_file = False
        mock_context.language = "python"
        mock_context.metadata = {}

        mock_context_manager = AsyncMock()
        mock_context_manager.get_context.return_value = mock_context

        mock_processor = AsyncMock()
        mock_splitter = MagicMock()
        mock_splitter.split_message.return_value = ["Синтаксис верный"]

        mock_service_result = {
            "ok": True,
            "kind": "action_ok",
            "message": "Синтаксис верный",
            "language": "python",
            "mode_key": "code_review",
            "mode_title": "Ревью Кода",
            "button_text": "Проверить синтаксис",
        }

        with patch("routers.analysis_flow.AnalysisService") as mock_service_cls, \
             patch("routers.analysis_flow.deactivate_previous_response_markup", new_callable=AsyncMock), \
             patch("routers.analysis_flow.start_callback_status", new_callable=AsyncMock) as mock_start_status, \
             patch("routers.analysis_flow.should_offer_full_response_download", return_value=False), \
             patch("routers.analysis_flow.quick_actions_keyboard"):

            status = AsyncMock()
            status.message_id = 111
            mock_start_status.return_value = status

            mock_service = AsyncMock()
            mock_service.run_action_on_saved_code.return_value = mock_service_result
            mock_service_cls.return_value = mock_service

            await process_quick_action(
                callback,
                state,
                mock_processor,
                mock_context_manager,
                mock_splitter,
                callback.bot if hasattr(callback, "bot") else AsyncMock(),
            )

        mock_service.run_action_on_saved_code.assert_awaited_once()