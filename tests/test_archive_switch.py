from types import SimpleNamespace
import pytest
from routers import my_code as my_code_module


class FakeState:
    def __init__(self, data=None):
        self.data = data or {}

    async def get_data(self):
        return dict(self.data)

    async def update_data(self, **kwargs):
        self.data.update(kwargs)


class FakeBot:
    def __init__(self):
        self.edit_message_text_calls = []

    async def edit_message_text(self, **kwargs):
        self.edit_message_text_calls.append(kwargs)


class FakeUser:
    def __init__(self, user_id=123):
        self.id = user_id


class FakeMessage:
    def __init__(self, message_id):
        self.message_id = message_id


class FakeCallbackQuery:
    def __init__(self, data, message, from_user=None):
        self.data = data
        self.message = message
        self.from_user = from_user or FakeUser()
        self.answer_calls = []

    async def answer(self, text=None, show_alert=False):
        self.answer_calls.append(
            {
                "text": text,
                "show_alert": show_alert,
            }
        )


class FakeArchiveContextManager:
    def __init__(self):
        self.saved = None
        self.language_fallback_calls = []
        self.context = SimpleNamespace(
            code="print('old')",
            mode="code_review",
            metadata={
                "source_file": "old.py",
                "keep": "value",
            },
        )

    async def get_context(self, user_id):
        return self.context

    def _detect_language(self, text: str) -> str:
        self.language_fallback_calls.append(text)
        return "python-fallback"

    async def save_context(
        self,
        user_id,
        code,
        mode=None,
        language=None,
        is_from_file=False,
        metadata=None,
    ):
        self.saved = {
            "user_id": user_id,
            "code": code,
            "mode": mode,
            "language": language,
            "is_from_file": is_from_file,
            "metadata": metadata,
        }
        self.context = SimpleNamespace(
            code=code,
            mode=mode,
            metadata=metadata or {},
        )


class FakeDetection:
    def __init__(self, kind, confidence, reasons, language_hint=None):
        self.kind = kind
        self.confidence = confidence
        self.reasons = reasons
        self.language_hint = language_hint


class FakeDetector:
    def __init__(self, detection):
        self.detection = detection
        self.calls = []

    def detect(self, text, filename=None):
        self.calls.append({"text": text, "filename": filename})
        return self.detection


@pytest.mark.asyncio
async def test_switch_file_from_archive_updates_detection_metadata(monkeypatch):
    detector = FakeDetector(
        FakeDetection(
            kind="config",
            confidence=0.93,
            reasons=["json-like structure"],
            language_hint="json",
        )
    )
    monkeypatch.setattr(my_code_module, "content_detector", detector, raising=False)
    monkeypatch.setattr(
        my_code_module,
        "build_my_code_text",
        lambda context, archive_name: f"{archive_name}:{context.metadata['source_file']}",
    )
    monkeypatch.setattr(
        my_code_module,
        "my_code_with_archive_kb",
        lambda current_filename, archive_files, archive_name: (
            f"kb:{current_filename}:{archive_name}"
        ),
    )

    state = FakeState(
        {
            "archive_file": [
                ("main.py", "print('hello')"),
                ("config.json", '{\n  "host": "localhost"\n}'),
            ],
            "archive_name": "project.zip",
            "my_code_msg_id": 777,
        }
    )
    context_manager = FakeArchiveContextManager()
    bot = FakeBot()
    callback = FakeCallbackQuery(
        data="switch_file_idx:1",
        message=FakeMessage(message_id=555),
        from_user=FakeUser(user_id=123),
    )

    await my_code_module.switch_file_from_archive(
        callback,
        state,
        context_manager,
        bot,
    )

    assert detector.calls == [
        {
            "text": '{\n  "host": "localhost"\n}',
            "filename": "config.json",
        }
    ]

    assert context_manager.saved is not None
    assert context_manager.saved["user_id"] == 123
    assert context_manager.saved["code"] == '{\n  "host": "localhost"\n}'
    assert context_manager.saved["mode"] == "code_review"
    assert context_manager.saved["language"] == "json"
    assert context_manager.saved["is_from_file"] is True

    assert context_manager.saved["metadata"]["source_file"] == "config.json"
    assert context_manager.saved["metadata"]["detected_kind"] == "config"
    assert context_manager.saved["metadata"]["detected_confidence"] == 0.93
    assert context_manager.saved["metadata"]["detected_reasons"] == ["json-like structure"]
    assert context_manager.saved["metadata"]["keep"] == "value"

    assert bot.edit_message_text_calls == [
        {
            "chat_id": 123,
            "message_id": 777,
            "text": "project.zip:config.json",
            "parse_mode": "Markdown",
            "reply_markup": "kb:config.json:project.zip",
        }
    ]

    assert state.data["my_code_msg_id"] == 777
    assert state.data["active_file_name"] == "config.json"
    # Если ты сохраняешь detected_kind в state — оставь этот assert.
    assert state.data["detected_kind"] == "config"

    assert callback.answer_calls[-1] == {
        "text": "Выбран файл: config.json",
        "show_alert": False,
    }


@pytest.mark.asyncio
async def test_switch_file_from_archive_uses_language_fallback_when_detector_has_no_hint(monkeypatch):
    detector = FakeDetector(
        FakeDetection(
            kind="code",
            confidence=0.88,
            reasons=["python-like syntax"],
            language_hint=None,
        )
    )
    monkeypatch.setattr(my_code_module, "content_detector", detector, raising=False)
    monkeypatch.setattr(
        my_code_module,
        "build_my_code_text",
        lambda context, archive_name: "rendered-text",
    )
    monkeypatch.setattr(
        my_code_module,
        "my_code_with_archive_kb",
        lambda current_filename, archive_files, archive_name: "rendered-kb",
    )

    state = FakeState(
        {
            "archive_file": [
                ("main.py", "def foo():\n    return 1\n"),
            ],
            "archive_name": "project.zip",
        }
    )
    context_manager = FakeArchiveContextManager()
    bot = FakeBot()
    callback = FakeCallbackQuery(
        data="switch_file_idx:0",
        message=FakeMessage(message_id=333),
        from_user=FakeUser(user_id=321),
    )

    await my_code_module.switch_file_from_archive(
        callback,
        state,
        context_manager,
        bot,
    )

    assert context_manager.saved["language"] == "python-fallback"
    assert context_manager.language_fallback_calls == ["def foo():\n    return 1\n"]

    assert bot.edit_message_text_calls == [
        {
            "chat_id": 321,
            "message_id": 333,
            "text": "rendered-text",
            "parse_mode": "Markdown",
            "reply_markup": "rendered-kb",
        }
    ]

    assert callback.answer_calls[-1]["text"] == "Выбран файл: main.py"


@pytest.mark.asyncio
async def test_switch_file_from_archive_invalid_index_shows_alert(monkeypatch):
    detector = FakeDetector(
        FakeDetection(
            kind="code",
            confidence=0.8,
            reasons=["python-like syntax"],
            language_hint="python",
        )
    )
    monkeypatch.setattr(my_code_module, "content_detector", detector, raising=False)

    state = FakeState(
        {
            "archive_file": [
                ("main.py", "print('hello')"),
            ],
            "archive_name": "project.zip",
        }
    )
    context_manager = FakeArchiveContextManager()
    bot = FakeBot()
    callback = FakeCallbackQuery(
        data="switch_file_idx:99",
        message=FakeMessage(message_id=444),
        from_user=FakeUser(user_id=123),
    )

    await my_code_module.switch_file_from_archive(
        callback,
        state,
        context_manager,
        bot,
    )

    assert callback.answer_calls == [
        {
            "text": "Файл не найден",
            "show_alert": True,
        }
    ]
    assert context_manager.saved is None
    assert bot.edit_message_text_calls == []
    assert detector.calls == []