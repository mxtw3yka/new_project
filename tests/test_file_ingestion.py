import pytest

from services.file_ingestion_service import FileIngestionService


class FakeCodeProcessor:
    def __init__(
        self,
        looks_like=True,
        summary_result=None,
        summary_exception=None,
    ):
        self.looks_like = looks_like
        self.summary_result = summary_result or {
            "success": True,
            "message": "Краткое summary по файлу"
        }
        self.summary_exception = summary_exception

    def looks_like_code(self, text: str) -> bool:
        return self.looks_like

    async def quick_summary(self, code: str, language: str):
        if self.summary_exception:
            raise self.summary_exception
        return self.summary_result


class FakeContextManager:
    def __init__(self, language="python"):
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


@pytest.mark.asyncio
async def test_process_single_file_unsupported_file():
    service = FileIngestionService(
        FakeContextManager(),
        FakeCodeProcessor(),
    )

    result = await service.process_single_file(
        user_id=123,
        file_name="photo.jpg",
        file_bytes=b"fake-bytes",
    )

    assert result["ok"] is False
    assert result["kind"] == "unsupported_file"


@pytest.mark.asyncio
async def test_process_single_file_broken_file():
    service = FileIngestionService(
        FakeContextManager(),
        FakeCodeProcessor(),
    )

    result = await service.process_single_file(
        user_id=123,
        file_name="code.py",
        file_bytes=12345,
    )

    assert result["ok"] is False
    assert result["kind"] == "unsupported_file_content"


@pytest.mark.asyncio
async def test_process_single_file_empty_file():
    service = FileIngestionService(
        FakeContextManager(),
        FakeCodeProcessor(),
    )

    result = await service.process_single_file(
        user_id=123,
        file_name="empty.py",
        file_bytes=b"",
    )

    assert result["ok"] is False
    assert result["kind"] == "empty_file"


@pytest.mark.asyncio
async def test_process_single_file_short_file():
    service = FileIngestionService(
        FakeContextManager(),
        FakeCodeProcessor(),
    )

    result = await service.process_single_file(
        user_id=123,
        file_name="small.py",
        file_bytes=b"x=1",
    )

    assert result["ok"] is False
    assert result["kind"] == "short_file"


@pytest.mark.asyncio
async def test_process_single_file_not_code():
    service = FileIngestionService(
        FakeContextManager(),
        FakeCodeProcessor(looks_like=False),
    )

    result = await service.process_single_file(
        user_id=123,
        file_name="notes.py",
        file_bytes="Это просто текст без программного кода".encode("utf-8"),
    )

    assert result["ok"] is False
    assert result["kind"] in {"not_code", "is_not_code"}


@pytest.mark.asyncio
async def test_process_single_file_summary_error():
    service = FileIngestionService(
        FakeContextManager(language="python"),
        FakeCodeProcessor(
            looks_like=True,
            summary_result={"success": False, "message": "Ошибка summary"}
        ),
    )

    result = await service.process_single_file(
        user_id=123,
        file_name="main.py",
        file_bytes=("def foo():\n    return 1\n" * 5).encode("utf-8"),
    )

    assert result["ok"] is False
    assert result["kind"] == "summary_error"
    assert result["message"] == "Ошибка summary"


@pytest.mark.asyncio
async def test_process_single_file_success():
    context_manager = FakeContextManager(language="python")
    code_processor = FakeCodeProcessor(
        looks_like=True,
        summary_result={"success": True, "message": "Файл успешно проанализирован"}
    )
    service = FileIngestionService(context_manager, code_processor)

    result = await service.process_single_file(
        user_id=123,
        file_name="main.py",
        file_bytes=("def foo():\n    return 1\n" * 5).encode("utf-8"),
    )

    assert result["ok"] is True
    assert result["kind"] == "summary_ok"
    assert result["summary_text"] == "Файл успешно проанализирован"

    assert context_manager.saved is not None
    assert context_manager.saved["user_id"] == 123
    assert context_manager.saved["mode"] is None
    assert context_manager.saved["language"] == "python"
    assert context_manager.saved["is_from_file"] is True
    assert context_manager.saved["metadata"]["source_file"] == "main.py"

@pytest.mark.asyncio
async def test_process_single_file_log_success():
    context_manager = FakeContextManager(language="text")
    code_processor = FakeCodeProcessor(
        summary_result={"success": True, "message": "Лог успешно проанализирован"}
    )
    service = FileIngestionService(context_manager, code_processor)

    file_bytes = (
        "2026-03-17 18:28:14 - bot - INFO - start\n"
        "2026-03-17 18:28:15 - bot - ERROR - failed\n"
    ).encode("utf-8")

    result = await service.process_single_file(
        user_id=123,
        file_name="app.log",
        file_bytes=file_bytes,
    )

    assert result["ok"] is True
    assert result["kind"] == "summary_ok"
    assert result["summary_text"] == "Лог успешно проанализирован"
    assert context_manager.saved["metadata"]["source_file"] == "app.log"
    assert context_manager.saved["metadata"]["detected_kind"] == "log"

@pytest.mark.asyncio
async def test_process_single_file_diff_success():
    context_manager = FakeContextManager(language="text")
    code_processor = FakeCodeProcessor(
        summary_result={"success": True, "message": "Diff успешно проанализирован"}
    )
    service = FileIngestionService(context_manager, code_processor)

    diff_text = (
        "diff --git a/main.py b/main.py\n"
        "index 1111111..2222222 100644\n"
        "--- a/main.py\n"
        "+++ b/main.py\n"
        "@@ -1 +1 @@\n"
        "-print('old')\n"
        "+print('new')\n"
    )

    result = await service.process_single_file(
        user_id=123,
        file_name="changes.diff",
        file_bytes=diff_text.encode("utf-8"),
    )

    assert result["ok"] is True
    assert result["kind"] == "summary_ok"
    assert context_manager.saved["metadata"]["source_file"] == "changes.diff"
    assert context_manager.saved["metadata"]["detected_kind"] == "diff"