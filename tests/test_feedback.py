import pytest

from routers import feedback_flow
from routers.feedback_support import cleanup_feedback_before_new_action
from states import UserState


class FakeState:
    def __init__(self, data=None):
        self.data = data or {}
        self.state = None

    async def get_data(self):
        return dict(self.data)

    async def update_data(self, **kwargs):
        self.data.update(kwargs)

    async def set_state(self, state):
        self.state = state


class FakeFeedbackLogger:
    def __init__(self):
        self.calls = []

    async def log_feedback(self, **kwargs):
        self.calls.append(kwargs)


class FakeBot:
    def __init__(self):
        self.edit_message_text_calls = []
        self.delete_message_calls = []
        self.edit_message_reply_markup_calls = []

    async def edit_message_text(self, **kwargs):
        self.edit_message_text_calls.append(kwargs)

    async def delete_message(self, chat_id, message_id):
        self.delete_message_calls.append(
            {"chat_id": chat_id, "message_id": message_id}
        )

    async def edit_message_reply_markup(self, **kwargs):
        self.edit_message_reply_markup_calls.append(kwargs)


class FakeUser:
    def __init__(self, user_id=123, first_name="Ivan", last_name=None, username=None):
        self.id = user_id
        self.first_name = first_name
        self.last_name = last_name
        self.username = username


class FakeMessage:
    def __init__(
        self,
        message_id,
        text="",
        *,
        caption=None,
        reply_markup=None,
        from_user=None,
        next_answer_id=1000,
    ):
        self.message_id = message_id
        self.text = text
        self.caption = caption
        self.reply_markup = reply_markup
        self.from_user = from_user or FakeUser()
        self.next_answer_id = next_answer_id

        self.edit_reply_markup_calls = []
        self.edit_text_calls = []
        self.answer_calls = []
        self.deleted = False

    async def edit_reply_markup(self, reply_markup=None):
        self.edit_reply_markup_calls.append(reply_markup)
        self.reply_markup = reply_markup

    async def edit_text(self, text, reply_markup=None, parse_mode=None):
        self.edit_text_calls.append(
            {
                "text": text,
                "reply_markup": reply_markup,
                "parse_mode": parse_mode,
            }
        )
        self.text = text
        self.reply_markup = reply_markup
        return self

    async def answer(self, text, reply_markup=None, parse_mode=None):
        msg = FakeMessage(
            message_id=self.next_answer_id,
            text=text,
            reply_markup=reply_markup,
            from_user=self.from_user,
            next_answer_id=self.next_answer_id + 1,
        )
        self.next_answer_id += 1
        self.answer_calls.append(
            {
                "text": text,
                "reply_markup": reply_markup,
                "parse_mode": parse_mode,
                "message": msg,
            }
        )
        return msg

    async def delete(self):
        self.deleted = True


class FakeCallbackQuery:
    def __init__(self, data, message, from_user=None):
        self.data = data
        self.message = message
        self.from_user = from_user or FakeUser()
        self.answer_calls = []

    async def answer(self, text=None, show_alert=False):
        self.answer_calls.append(
            {"text": text, "show_alert": show_alert}
        )


@pytest.mark.asyncio
async def test_handle_bad_fb_without_quick_action_creates_standalone_prompt(monkeypatch):
    monkeypatch.setattr(
        feedback_flow,
        "feedback_reasons_kb",
        lambda response_message_id: f"reasons:{response_message_id}",
    )
    monkeypatch.setattr(
        feedback_flow,
        "remove_feedback_buttons",
        lambda markup: None,
    )

    state = FakeState(
        {
            "main_menu_msg_id": 500,
            "feedback_query_preview": "query",
        }
    )
    bot = FakeBot()
    message = FakeMessage(
        message_id=10,
        text="print('hello')",
        reply_markup="feedback-kb",
        from_user=FakeUser(user_id=123),
        next_answer_id=700,
    )
    callback = FakeCallbackQuery(
        data="feedback_bad_10",
        message=message,
        from_user=FakeUser(user_id=123),
    )

    await feedback_flow.handle_bad_fb(callback, state, bot)

    assert callback.answer_calls[0]["text"] == "Спасибо, это полезно 🙏"
    assert message.edit_reply_markup_calls == [None]
    ...


@pytest.mark.asyncio
async def test_feedback_reason_standalone_host_deleted(monkeypatch):
    monkeypatch.setattr(feedback_flow, "FOLLOWUP_HEADERS", {"code_review": "FOLLOWUP"})
    monkeypatch.setattr(
        feedback_flow,
        "quick_actions_keyboard",
        lambda mode_key: f"qa:{mode_key}",
    )

    state = FakeState(
        {
            "feedback_query_preview": "query",
            "pending_response_preview": "response text",
            "pending_response_message_id": 11,
            "pending_feedback_rating": "bad",
            "feedback_host_msg_id": 77,
            "feedback_host_kind": "standalone",
            "feedback_ui_message_ids": [77],
            "last_mode_key": "code_review",
            "last_action_key": "find_bugs",
            "last_button_text": "🐛 Баги",
            "last_content_kind": "code",
            "last_is_download_preview": False,
        }
    )
    bot = FakeBot()
    feedback_logger = FakeFeedbackLogger()
    message = FakeMessage(
        message_id=77,
        text="🙏 Спасибо, это полезно. Что именно стоит улучшить?",
        reply_markup="reasons-kb",
        from_user=FakeUser(user_id=123),
    )
    callback = FakeCallbackQuery(
        data="feedback_reason:11:too_brief",
        message=message,
        from_user=FakeUser(user_id=123),
    )

    await feedback_flow.feedback_reason(callback, state, feedback_logger, bot)

    assert len(feedback_logger.calls) == 1
    assert feedback_logger.calls[0]["reason_code"] == "too_brief"

    assert message.edit_reply_markup_calls == [None]
    assert bot.delete_message_calls == [{"chat_id": 123, "message_id": 77}]
    assert bot.edit_message_text_calls == []

    assert state.state == UserState.waiting_for_code
    assert state.data["pending_feedback_rating"] is None
    assert state.data["pending_reason_code"] is None
    assert state.data["pending_response_preview"] is None
    assert state.data["pending_response_message_id"] is None
    assert state.data["feedback_host_msg_id"] is None
    assert state.data["feedback_host_kind"] is None
    assert state.data["feedback_ui_message_ids"] == []

    assert callback.answer_calls[-1]["text"] == "Спасибо, записал 👍"


@pytest.mark.asyncio
async def test_feedback_reason_quick_action_host_restored(monkeypatch):
    monkeypatch.setattr(feedback_flow, "FOLLOWUP_HEADERS", {"code_review": "FOLLOWUP"})
    monkeypatch.setattr(
        feedback_flow,
        "quick_actions_keyboard",
        lambda mode_key: f"qa:{mode_key}",
    )

    state = FakeState(
        {
            "feedback_query_preview": "query",
            "pending_response_preview": "response text",
            "pending_response_message_id": 11,
            "pending_feedback_rating": "bad",
            "feedback_host_msg_id": 55,
            "feedback_host_kind": "quick_action",
            "feedback_ui_message_ids": [55],
            "last_mode_key": "code_review",
            "last_action_key": "find_bugs",
            "last_button_text": "🐛 Баги",
            "last_content_kind": "code",
            "last_is_download_preview": False,
        }
    )
    bot = FakeBot()
    feedback_logger = FakeFeedbackLogger()
    message = FakeMessage(
        message_id=55,
        text="🙏 Спасибо, это полезно. Что именно стоит улучшить?",
        reply_markup="reasons-kb",
        from_user=FakeUser(user_id=123),
    )
    callback = FakeCallbackQuery(
        data="feedback_reason:11:wrong_result",
        message=message,
        from_user=FakeUser(user_id=123),
    )

    await feedback_flow.feedback_reason(callback, state, feedback_logger, bot)

    assert len(feedback_logger.calls) == 1
    assert feedback_logger.calls[0]["reason_code"] == "wrong_result"

    assert bot.delete_message_calls == []
    assert len(bot.edit_message_text_calls) == 1
    assert bot.edit_message_text_calls[0]["chat_id"] == 123
    assert bot.edit_message_text_calls[0]["message_id"] == 55
    assert bot.edit_message_text_calls[0]["text"] == "FOLLOWUP"
    assert bot.edit_message_text_calls[0]["reply_markup"] == "qa:code_review"

    assert state.state == UserState.waiting_for_code
    assert state.data["feedback_host_msg_id"] is None
    assert state.data["feedback_host_kind"] is None
    assert state.data["feedback_ui_message_ids"] == []

    assert callback.answer_calls[-1]["text"] == "Спасибо, записал 👍"


@pytest.mark.asyncio
async def test_handle_detailed_feedback_standalone_host_deleted(monkeypatch):
    monkeypatch.setattr(feedback_flow, "FOLLOWUP_HEADERS", {"code_review": "FOLLOWUP"})
    monkeypatch.setattr(
        feedback_flow,
        "quick_actions_keyboard",
        lambda mode_key: f"qa:{mode_key}",
    )

    state = FakeState(
        {
            "feedback_query_preview": "query",
            "pending_response_preview": "response text",
            "pending_response_message_id": 11,
            "pending_reason_code": "other",
            "feedback_host_msg_id": 88,
            "feedback_host_kind": "standalone",
            "feedback_ui_message_ids": [88],
            "last_mode_key": "code_review",
            "last_action_key": "find_bugs",
            "last_button_text": "🐛 Баги",
            "last_content_kind": "code",
            "last_is_download_preview": False,
        }
    )
    bot = FakeBot()
    feedback_logger = FakeFeedbackLogger()
    message = FakeMessage(
        message_id=99,
        text="Ответ получился слишком общим, не хватает деталей",
        from_user=FakeUser(user_id=123),
    )

    await feedback_flow.handle_detailed_feedback(message, state, feedback_logger, bot)

    assert message.deleted is True

    assert len(feedback_logger.calls) == 1
    assert feedback_logger.calls[0]["reason_code"] == "other"
    assert feedback_logger.calls[0]["feedback_text"] == "Ответ получился слишком общим, не хватает деталей"

    assert bot.delete_message_calls == [{"chat_id": 123, "message_id": 88}]
    assert bot.edit_message_text_calls == []

    assert state.state == UserState.waiting_for_code
    assert state.data["pending_feedback_rating"] is None
    assert state.data["pending_reason_code"] is None
    assert state.data["pending_response_preview"] is None
    assert state.data["pending_response_message_id"] is None
    assert state.data["feedback_host_msg_id"] is None
    assert state.data["feedback_host_kind"] is None
    assert state.data["feedback_ui_message_ids"] == []


@pytest.mark.asyncio
async def test_cleanup_feedback_before_new_action_cleans_abandoned_prompt():
    state = FakeState(
        {
            "pending_feedback_rating": "bad",
            "pending_reason_code": None,
            "pending_response_preview": "response text",
            "pending_response_message_id": 11,
            "feedback_host_msg_id": 202,
            "feedback_host_kind": "standalone",
            "feedback_ui_message_ids": [201, 202],
        }
    )
    bot = FakeBot()

    await cleanup_feedback_before_new_action(
        bot,
        chat_id=123,
        state=state,
        preserve_ids={200},
    )

    assert bot.delete_message_calls == [
        {"chat_id": 123, "message_id": 201},
        {"chat_id": 123, "message_id": 202},
    ]

    assert state.data["pending_feedback_rating"] is None
    assert state.data["pending_reason_code"] is None
    assert state.data["pending_response_preview"] is None
    assert state.data["pending_response_message_id"] is None
    assert state.data["feedback_host_msg_id"] is None
    assert state.data["feedback_host_kind"] is None
    assert state.data["feedback_ui_message_ids"] == []