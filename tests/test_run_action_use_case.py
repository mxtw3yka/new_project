import pytest

from application.dto.run_action import RunActionCommand
from application.usecase.run_action_use_case import RunActionUseCase


class FakeContext:
    def __init__(
        self,
        code: str | None,
        language: str | None = "python",
        is_from_file: bool = False,
        metadata: dict | None = None,
    ):
        self.code = code
        self.language = language
        self.is_from_file = is_from_file
        self.metadata = metadata or {}


class FakeContextManager:
    def __init__(self, context=None):
        self.context = context

    async def get_context(self, user_id: int):
        return self.context


class FakeCodeProcessor:
    def __init__(self, result=None, exc: Exception | None = None):
        self.result = result or {"success": True, "message": "Готовый ответ"}
        self.exc = exc
        self.last_call = None

    async def process(
        self,
        *,
        code: str,
        mode: str,
        user_id: int,
        action_key: str,
        is_from_file: bool,
    ):
        self.last_call = {
            "code": code,
            "mode": mode,
            "user_id": user_id,
            "action_key": action_key,
            "is_from_file": is_from_file,
        }
        if self.exc:
            raise self.exc
        return self.result


@pytest.mark.asyncio
async def test_execute_returns_missing_context_when_no_context():
    use_case = RunActionUseCase(
        code_processor=FakeCodeProcessor(),
        context_manager=FakeContextManager(context=None),
    )

    cmd = RunActionCommand(user_id=123, action_key="check_syntax")

    result = await use_case.execute(cmd)

    assert result.kind == "missing_context"
    assert result.action_key == "check_syntax"


@pytest.mark.asyncio
async def test_execute_returns_missing_context_when_context_has_no_code():
    use_case = RunActionUseCase(
        code_processor=FakeCodeProcessor(),
        context_manager=FakeContextManager(context=FakeContext(code=None)),
    )

    cmd = RunActionCommand(user_id=123, action_key="check_syntax")

    result = await use_case.execute(cmd)

    assert result.kind == "missing_context"


@pytest.mark.asyncio
async def test_execute_returns_unknown_action_for_missing_action_data():
    context = FakeContext(code="print('hello')", language="python")
    use_case = RunActionUseCase(
        code_processor=FakeCodeProcessor(),
        context_manager=FakeContextManager(context=context),
    )

    cmd = RunActionCommand(user_id=123, action_key="totally_unknown_action")

    result = await use_case.execute(cmd)

    assert result.kind == "unknown_action"
    assert result.action_key == "totally_unknown_action"


@pytest.mark.asyncio
async def test_execute_returns_process_error_when_processor_raises():
    context = FakeContext(
        code="print('hello')",
        language="python",
        metadata={"detected_kind": "code"},
    )
    use_case = RunActionUseCase(
        code_processor=FakeCodeProcessor(exc=RuntimeError("boom")),
        context_manager=FakeContextManager(context=context),
    )

    cmd = RunActionCommand(user_id=123, action_key="check_syntax")

    result = await use_case.execute(cmd)

    assert result.kind == "process_error"
    assert result.mode == "code_review"
    assert result.action_key == "check_syntax"
    assert result.detected_kind == "code"
    assert result.language == "python"
    assert result.query_preview == "print('hello')"


@pytest.mark.asyncio
async def test_execute_returns_action_error_when_processor_returns_unsuccessful():
    context = FakeContext(
        code="print('hello')",
        language="python",
        metadata={"detected_kind": "code"},
    )
    use_case = RunActionUseCase(
        code_processor=FakeCodeProcessor(
            result={"success": False, "message": "Ошибка действия"}
        ),
        context_manager=FakeContextManager(context=context),
    )

    cmd = RunActionCommand(user_id=123, action_key="check_syntax")

    result = await use_case.execute(cmd)

    assert result.kind == "action_error"
    assert result.mode == "code_review"
    assert result.error_message == "Ошибка действия"
    assert result.detected_kind == "code"
    assert result.language == "python"
    assert result.query_preview == "print('hello')"


@pytest.mark.asyncio
async def test_execute_returns_action_ok_for_code_review_action():
    context = FakeContext(
        code="print('hello')",
        language="python",
        is_from_file=True,
        metadata={"detected_kind": "code"},
    )
    processor = FakeCodeProcessor(
        result={"success": True, "message": "Синтаксис выглядит нормально"}
    )
    use_case = RunActionUseCase(
        code_processor=processor,
        context_manager=FakeContextManager(context=context),
    )

    cmd = RunActionCommand(user_id=123, action_key="check_syntax")

    result = await use_case.execute(cmd)

    assert result.kind == "action_ok"
    assert result.mode == "code_review"
    assert result.action_key == "check_syntax"
    assert result.detected_kind == "code"
    assert result.language == "python"
    assert result.response_text == "Синтаксис выглядит нормально"
    assert result.query_preview == "print('hello')"

    assert processor.last_call == {
        "code": "print('hello')",
        "mode": "code_review",
        "user_id": 123,
        "action_key": "check_syntax",
        "is_from_file": True,
    }


@pytest.mark.asyncio
async def test_execute_routes_json_action_to_json_analysis():
    context = FakeContext(
        code='{"items":[{"id":1},{"id":2}],"total":2}',
        language="json",
        metadata={"detected_kind": "json_data"},
    )
    processor = FakeCodeProcessor(
        result={"success": True, "message": "DTO можно построить так-то"}
    )
    use_case = RunActionUseCase(
        code_processor=processor,
        context_manager=FakeContextManager(context=context),
    )

    cmd = RunActionCommand(user_id=123, action_key="generate_json_schema")

    result = await use_case.execute(cmd)

    assert result.kind == "action_ok"
    assert result.mode == "json_analysis"
    assert result.detected_kind == "json_data"
    assert result.language == "json"
    assert result.response_text == "DTO можно построить так-то"

    assert processor.last_call is not None
    assert processor.last_call["mode"] == "json_analysis"
    assert processor.last_call["action_key"] == "generate_json_schema"