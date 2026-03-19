import pytest

from services.analysis_service import AnalysisService


class FakeCodeProcessor:
    def __init__(
        self,
        look_like=True,
        summary_result=None,
        summary_exception=None,
        process_result=None,
        process_exception=None,
    ):
        self.look_like = look_like
        self.summary_result = summary_result or {
            "success": True,
            "message": "Краткое summary",
        }
        self.summary_exception = summary_exception
        self.process_result = process_result or {
            "success": True,
            "message": "Результат действия",
        }
        self.process_exception = process_exception

    def looks_like_code(self, text: str) -> bool:
        return self.look_like

    async def quick_summary(
        self,
        code: str,
        language: str,
        detected_kind: str = "code",
    ):
        if self.summary_exception:
            raise self.summary_exception
        return self.summary_result

    async def process(
        self,
        code: str,
        mode: str,
        user_id: int,
        action_key: str,
        is_from_file: bool,
    ):
        if self.process_exception:
            raise self.process_exception
        return self.process_result


class FakeContextManager:
    def __init__(self, language="Python", context=None):
        self.language = language
        self.saved = None
        self.context = context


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

    async def get_context(self, user_id):
        return self.context


class FakeContext:
    def __init__(
        self,
        code="def foo():\n    return 1\n",
        language="python",
        is_from_file=False,
        metadata=None,
        mode='code_review'
    ):
        self.code = code
        self.language = language
        self.is_from_file = is_from_file
        self.metadata = metadata or {}
        self.mode = mode


@pytest.mark.asyncio
async def test_submit_text_code_success():
    code_processor = FakeCodeProcessor(
        summary_result={'success': True, 'message': 'Краткое summary'}
    )
    context_manager = FakeContextManager(language='Python')
    service = AnalysisService(code_processor, context_manager)
    text = 'print("hello, mirea!")\nprint("ok again")'
    result = await service.submit_text_code(text, 123)
    assert result['ok'] is True
    assert result['kind'] == 'summary_ok'
    assert result['summary_text'] == 'Краткое summary'
    assert context_manager.saved is not None
    assert context_manager.saved['user_id'] == 123
    assert context_manager.saved['mode'] == 'code_review'


@pytest.mark.asyncio
async def test_submit_text_command_code():
    service = AnalysisService(FakeCodeProcessor(), FakeContextManager())

    result = await service.submit_text_code("/clear", 123)

    assert result["ok"] is False
    assert result["message"] == "Это команда, а не контент"
    assert result["kind"] == "command_input"


@pytest.mark.asyncio
async def test_submit_text_short_code():
    service = AnalysisService(FakeCodeProcessor(), FakeContextManager())

    result = await service.submit_text_code("print(2**2)", 123)

    assert result["ok"] is False
    assert result["message"] == "Контент слишком короткий для анализа"
    assert result["kind"] == "short_input"


@pytest.mark.asyncio
async def test_submit_text_not_code():
    service = AnalysisService(FakeCodeProcessor(), FakeContextManager())

    result = await service.submit_text_code("", 123)

    assert result["ok"] is False
    assert result["message"] == "Нет контента для анализа"
    assert result["kind"] == "invalid_input"


@pytest.mark.asyncio
async def test_submit_text_not_look_like_code():
    service = AnalysisService(
        FakeCodeProcessor(look_like=False),
        FakeContextManager(),
    )

    result = await service.submit_text_code(
        "Это просто обычный текст, а не программный код",
        123,
    )

    assert result["ok"] is False
    assert result["kind"] == "not_code"


@pytest.mark.asyncio
async def test_submit_text_summary_error():
    service = AnalysisService(
        FakeCodeProcessor(look_like=True, summary_exception=RuntimeError("boom")),
        FakeContextManager(),
    )

    result = await service.submit_text_code('print("hello, world!")', 123)

    assert result["ok"] is False
    assert result["kind"] == "summary_error"


@pytest.mark.asyncio
async def test_run_action_on_saved_code_missing_context():
    service = AnalysisService(
        FakeCodeProcessor(),
        FakeContextManager(context=None),
    )

    result = await service.run_action_on_saved_code(123, "find_bugs")

    assert result["ok"] is False
    assert result["kind"] == "missing_context"


@pytest.mark.asyncio
async def test_run_action_on_saved_code_action_error():
    context = FakeContext()
    service = AnalysisService(
        FakeCodeProcessor(
            process_result={"success": False, "message": "Ошибка обработки"},
        ),
        FakeContextManager(context=context),
    )

    result = await service.run_action_on_saved_code(123, "find_bugs")

    assert result["ok"] is False
    assert result["kind"] == "action_error"
    assert result["message"] == "Ошибка обработки"


@pytest.mark.asyncio
async def test_run_action_on_saved_code_process_error():
    context = FakeContext()
    service = AnalysisService(
        FakeCodeProcessor(process_exception=RuntimeError("process crashed")),
        FakeContextManager(context=context),
    )

    result = await service.run_action_on_saved_code(123, "find_bugs")

    assert result["ok"] is False
    assert result["kind"] == "process_error"


@pytest.mark.asyncio
async def test_run_action_on_saved_code_success():
    context = FakeContext(language="python", is_from_file=False)
    service = AnalysisService(
        FakeCodeProcessor(
            process_result={"success": True, "message": "Найдены возможные ошибки"},
        ),
        FakeContextManager(context=context),
    )

    result = await service.run_action_on_saved_code(123, "find_bugs")

    assert result["ok"] is True
    assert result["kind"] == "action_ok"
    assert result["message"] == "Найдены возможные ошибки"
    assert result["language"] == "python"
    assert "mode_key" in result
    assert "mode_title" in result
    assert "button_text" in result


@pytest.mark.asyncio
async def test_run_action_on_saved_code_updates_context_mode_on_success():
    context = FakeContext(
        code="def foo():\n    return 1\n",
        language="python",
        is_from_file=False,
    )
    code_processor = FakeCodeProcessor(
        process_result={
            "success": True,
            "message": "Найдены возможные ошибки",
        }
    )
    context_manager = FakeContextManager(context=context)
    service = AnalysisService(code_processor, context_manager)

    result = await service.run_action_on_saved_code(123, "find_bugs")

    assert result["ok"] is True
    assert result["kind"] == "action_ok"
    assert context_manager.saved is not None
    assert context_manager.saved["user_id"] == 123
    assert context_manager.saved["code"] == context.code
    assert context_manager.saved["language"] == context.language
    assert context_manager.saved["is_from_file"] is False
    assert context_manager.saved["mode"] == result["mode_key"]

@pytest.mark.asyncio
async def test_submit_text_diff_success():
    code_processor = FakeCodeProcessor(
        summary_result={"success": True, "message": "Краткое summary по diff"}
    )
    context_manager = FakeContextManager(language="text")
    service = AnalysisService(code_processor, context_manager)

    diff_text = (
        "diff --git a/main.py b/main.py\n"
        "index 1111111..2222222 100644\n"
        "--- a/main.py\n"
        "+++ b/main.py\n"
        "@@ -1 +1 @@\n"
        "-print('old')\n"
        "+print('new')\n"
    )

    result = await service.submit_text_code(diff_text, 123)

    assert result["ok"] is True
    assert result["kind"] == "summary_ok"
    assert result["detected_kind"] == "diff"
    assert context_manager.saved is not None
    assert context_manager.saved["metadata"]["detected_kind"] == "diff"

@pytest.mark.asyncio
async def test_submit_text_log_success():
    code_processor = FakeCodeProcessor(
        summary_result={"success": True, "message": "Краткое summary по логам"}
    )
    context_manager = FakeContextManager(language="text")
    service = AnalysisService(code_processor, context_manager)

    log_text = (
        "2026-03-17 18:28:14 - bot - INFO - started\n"
        "2026-03-17 18:28:15 - bot - ERROR - failed\n"
    )

    result = await service.submit_text_code(log_text, 123)

    assert result["ok"] is True
    assert result["kind"] == "summary_ok"
    assert result["detected_kind"] == "log"
    assert context_manager.saved is not None
    assert context_manager.saved["metadata"]["detected_kind"] == "log"

@pytest.mark.asyncio
async def test_submit_text_config_success():
    code_processor = FakeCodeProcessor(
        summary_result={"success": True, "message": "Краткое summary по конфигу"}
    )
    context_manager = FakeContextManager(language="json")
    service = AnalysisService(code_processor, context_manager)

    config_text = '{\n  "host": "localhost",\n  "port": 5432\n}'

    result = await service.submit_text_code(config_text, 123)

    assert result["ok"] is True
    assert result["kind"] == "summary_ok"
    assert result["detected_kind"] == "config"
    assert context_manager.saved is not None
    assert context_manager.saved["metadata"]["detected_kind"] == "config"