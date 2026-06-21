from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.base import StorageKey
from aiogram.fsm.storage.memory import MemoryStorage

from routers.analysis_flow import process_quick_action
from routers.start_menu import cmd_start
from states import UserState


@asynccontextmanager
async def noop_typing(*args, **kwargs):
    yield


def make_state(user_id: int = 123, chat_id: int = 123) -> FSMContext:
    storage = MemoryStorage()
    key = StorageKey(bot_id=1, chat_id=chat_id, user_id=user_id)
    return FSMContext(storage=storage, key=key)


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
        state = make_state(user_id=123, chat_id=123)

        mock_context_manager = AsyncMock()
        mock_context_manager.get_context.return_value = None

        with (
            patch("routers.start_menu.main_logger"),
            patch("routers.start_menu.request_logger"),
            patch("routers.start_menu.cleanup_feedback_before_new_action", new_callable=AsyncMock),
        ):
            await cmd_start(
                message,
                state,
                context_manager=mock_context_manager,
                bot=bot,
            )

        current_state = await state.get_state()
        assert current_state == UserState.waiting_for_code.state
        message.answer.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_quick_action_processing(self):
        callback = AsyncMock()
        callback.from_user.id = 123
        callback.data = "action:check_syntax"
        callback.answer = AsyncMock()

        callback.message = AsyncMock()
        callback.message.chat.id = 456

        defense_session_store = AsyncMock()
        study_progress_store = AsyncMock()
        quick_msg = AsyncMock()
        quick_msg.message_id = 333
        callback.message.answer = AsyncMock(return_value=quick_msg)

        bot = AsyncMock()
        state = make_state(user_id=123, chat_id=456)

        message_splitter = MagicMock()
        message_splitter.split_message.return_value = ["Синтаксис верный"]

        rendered_msg = AsyncMock()
        rendered_msg.message_id = 222
        rendered_msg.edit_reply_markup = AsyncMock()

        status = AsyncMock()
        status.message_id = 111
        status.edit_text = AsyncMock(return_value=rendered_msg)

        run_action_use_case = AsyncMock()
        run_action_use_case.execute.return_value = SimpleNamespace(
            kind="action_ok",
            mode="code_review",
            action_key="check_syntax",
            detected_kind="code",
            language="python",
            response_text="Синтаксис верный",
            error_message=None,
            query_preview="def test():\n    return 1\n",
        )
        context_manager = AsyncMock()
        context_manager.get_context = AsyncMock(return_value=None)

        profile_history_store = AsyncMock()
        request_limits_store = AsyncMock()

        config = SimpleNamespace(
            admin_ids=[],
            limits_enabled=False,
        )
        with (
            patch(
                "routers.analysis_flow.cleanup_feedback_before_new_action", new_callable=AsyncMock
            ),
            patch(
                "routers.analysis_flow.deactivate_previous_response_markup", new_callable=AsyncMock
            ),
            patch(
                "routers.analysis_flow.start_callback_status",
                new_callable=AsyncMock,
                return_value=status,
            ),
            patch("routers.analysis_flow.should_offer_full_response_download", return_value=False),
            patch("routers.analysis_flow.quick_actions_keyboard", return_value=None),
            patch("routers.analysis_flow.feedback_kb", return_value=None),
            patch("routers.analysis_flow.ChatActionSender.typing", return_value=noop_typing()),
            patch("routers.analysis_flow.save_history_entry", new_callable=AsyncMock),
        ):
            await process_quick_action(
                c=callback,
                state=state,
                bot=bot,
                run_action_use_case=run_action_use_case,
                message_splitter=message_splitter,
                context_manager=context_manager,
                profile_history_store=profile_history_store,
                request_limits_store=request_limits_store,
                defense_session_store=defense_session_store,
                study_progress_store=study_progress_store,
                config=config,
            )

        run_action_use_case.execute.assert_awaited_once()
        cmd = run_action_use_case.execute.await_args.args[0]
        assert cmd.user_id == 123
        assert cmd.action_key == "check_syntax"

        rendered_msg.edit_reply_markup.assert_awaited_once()
        callback.message.answer.assert_awaited_once()

        data = await state.get_data()
        assert data["last_mode_key"] == "code_review"
        assert data["last_action_key"] == "check_syntax"
        assert data["last_content_kind"] == "code"
        assert data["last_is_download_preview"] is False
        assert data["quick_action_msg_id"] == 333
