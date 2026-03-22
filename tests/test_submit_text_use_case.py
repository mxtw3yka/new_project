import pytest

from application.dto.text_submit import SubmitTextCommand
from application.usecase.text_submit_usecase import SubmitTextUseCase


class FakeDetection:
    def __init__(
        self,
        kind: str,
        confidence: float = 0.9,
        language_hint: str | None = None,
        reasons: list[str] | None = None,
    ):
        self.kind = kind
        self.confidence = confidence
        self.language_hint = language_hint
        self.reasons = reasons or []
        self.scores = {}


class FakeContentDetector:
    def __init__(self, detection: FakeDetection):
        self.detection = detection
        self.last_text = None

    def detect(self, text: str):
        self.last_text = text
        return self.detection


class FakeCodeProcessor:
    def __init__(self, summary_result=None, summary_exception=None):
        self.summary_result = summary_result or {
            "success": True,
            "message": "Краткое summary",
        }
        self.summary_exception = summary_exception
        self.last_call = None

    async def quick_summary(
        self,
        code: str,
        language: str,
        detected_kind: str = "code",
    ):
        self.last_call = {
            "code": code,
            "language": language,
            "detected_kind": detected_kind,
        }
        if self.summary_exception:
            raise self.summary_exception
        return self.summary_result


class FakeContextManager:
    def __init__(self, language: str = "python"):
        self.language = language
        self.saved = None

    def _detect_language(self, text: str) -> str:
        return self.language

    async def save_context(
        self,
        user_id,
        code,
        mode=None,
        language=None,
        metadata=None,
        is_from_file=False,
    ):
        self.saved = {
            "user_id": user_id,
            "code": code,
            "mode": mode,
            "language": language,
            "metadata": metadata,
            "is_from_file": is_from_file,
        }


@pytest.mark.asyncio
async def test_execute_returns_command_input_for_slash_command():
    use_case = SubmitTextUseCase(
        code_processor=FakeCodeProcessor(),
        context_manager=FakeContextManager(),
        content_detector=FakeContentDetector(FakeDetection(kind="code")),
    )

    cmd = SubmitTextCommand(
        user_id=123,
        text="/clear",
        selected_mode="code_review",
    )

    result = await use_case.execute(cmd)

    assert result.kind == "command_input"


@pytest.mark.asyncio
async def test_execute_returns_invalid_input_for_empty_text():
    use_case = SubmitTextUseCase(
        code_processor=FakeCodeProcessor(),
        context_manager=FakeContextManager(),
        content_detector=FakeContentDetector(FakeDetection(kind="empty")),
    )

    cmd = SubmitTextCommand(
        user_id=123,
        text="   ",
        selected_mode="code_review",
    )

    result = await use_case.execute(cmd)

    assert result.kind == "invalid_input"


@pytest.mark.asyncio
async def test_execute_returns_short_input_for_short_text():
    use_case = SubmitTextUseCase(
        code_processor=FakeCodeProcessor(),
        context_manager=FakeContextManager(),
        content_detector=FakeContentDetector(FakeDetection(kind="code")),
    )

    cmd = SubmitTextCommand(
        user_id=123,
        text='print("hi")',
        selected_mode="code_review",
    )

    result = await use_case.execute(cmd)

    assert result.kind == "short_input"


@pytest.mark.asyncio
async def test_execute_returns_not_code_for_plain_text():
    use_case = SubmitTextUseCase(
        code_processor=FakeCodeProcessor(),
        context_manager=FakeContextManager(),
        content_detector=FakeContentDetector(
            FakeDetection(kind="plain_text", reasons=["fallback_plain_text"])
        ),
    )

    cmd = SubmitTextCommand(
        user_id=123,
        text="Это просто обычный текст, а не технический контент для анализа",
        selected_mode="code_review",
    )

    result = await use_case.execute(cmd)

    assert result.kind == "not_code"
    assert result.detected_kind == "plain_text"


@pytest.mark.asyncio
async def test_execute_returns_summary_error_when_quick_summary_raises():
    use_case = SubmitTextUseCase(
        code_processor=FakeCodeProcessor(summary_exception=RuntimeError("boom")),
        context_manager=FakeContextManager(),
        content_detector=FakeContentDetector(
            FakeDetection(kind="code", language_hint="python")
        ),
    )

    cmd = SubmitTextCommand(
        user_id=123,
        text='print("hello world")\nprint("again and again")',
        selected_mode="code_review",
    )

    result = await use_case.execute(cmd)

    assert result.kind == "summary_error"
    assert result.detected_kind == "code"
    assert result.language == "python"


@pytest.mark.asyncio
async def test_execute_returns_summary_error_when_quick_summary_unsuccessful():
    use_case = SubmitTextUseCase(
        code_processor=FakeCodeProcessor(
            summary_result={"success": False, "message": "Ошибка summary"}
        ),
        context_manager=FakeContextManager(),
        content_detector=FakeContentDetector(
            FakeDetection(kind="code", language_hint="python")
        ),
    )

    cmd = SubmitTextCommand(
        user_id=123,
        text='print("hello world")\nprint("again and again")',
        selected_mode="code_review",
    )

    result = await use_case.execute(cmd)

    assert result.kind == "summary_error"
    assert result.error_message == "Ошибка summary"
    assert result.detected_kind == "code"


@pytest.mark.asyncio
async def test_execute_returns_summary_ok_and_saves_context_for_code():
    code_processor = FakeCodeProcessor(
        summary_result={"success": True, "message": "Краткое summary"}
    )
    context_manager = FakeContextManager(language="python")
    use_case = SubmitTextUseCase(
        code_processor=code_processor,
        context_manager=context_manager,
        content_detector=FakeContentDetector(
            FakeDetection(kind="code", language_hint="python")
        ),
    )

    cmd = SubmitTextCommand(
        user_id=123,
        text='print("hello world")\nprint("again and again")',
        selected_mode="code_review",
    )

    result = await use_case.execute(cmd)

    assert result.kind == "summary_ok"
    assert result.mode == "code_review"
    assert result.language == "python"
    assert result.detected_kind == "code"
    assert result.summary_text == "Краткое summary"

    assert context_manager.saved is not None
    assert context_manager.saved["user_id"] == 123
    assert context_manager.saved["mode"] == "code_review"
    assert context_manager.saved["language"] == "python"
    assert context_manager.saved["is_from_file"] is False
    assert context_manager.saved["metadata"]["detected_kind"] == "code"

    assert code_processor.last_call is not None
    assert code_processor.last_call["detected_kind"] == "code"


@pytest.mark.asyncio
async def test_execute_routes_json_data_to_json_analysis_mode():
    code_processor = FakeCodeProcessor(
        summary_result={"success": True, "message": "JSON summary"}
    )
    context_manager = FakeContextManager(language="json")
    use_case = SubmitTextUseCase(
        code_processor=code_processor,
        context_manager=context_manager,
        content_detector=FakeContentDetector(
            FakeDetection(kind="json_data", language_hint="json")
        ),
    )

    cmd = SubmitTextCommand(
        user_id=123,
        text='{"items":[{"id":1,"name":"Alice"},{"id":2,"name":"Bob"}],"total":2}',
        selected_mode=None,
    )

    result = await use_case.execute(cmd)

    assert result.kind == "summary_ok"
    assert result.mode == "json_analysis"
    assert result.detected_kind == "json_data"
    assert result.language == "json"

    assert context_manager.saved is not None
    assert context_manager.saved["mode"] == "json_analysis"