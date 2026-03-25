# tests/test_archive_ingestion_use_case.py

import pytest

from application.dto.archive_ingestion import ArchiveIngestionCommand
from application.usecase.archive_ingestion_use_case import ArchiveIngestionUseCase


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
        self.scores: dict[str, float] = {}


class FakeContentDetector:
    def detect(self, text: str, filename: str | None = None):
        stripped = (text or "").strip()
        lower_name = (filename or "").lower()

        if not stripped:
            return FakeDetection(kind="empty")

        if lower_name.endswith(".log"):
            return FakeDetection(kind="log", language_hint="text")

        if lower_name.endswith(
            (".json", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".conf", ".env")
        ):
            return FakeDetection(kind="config", language_hint="json")

        if "def " in stripped or "print(" in stripped or "return " in stripped:
            return FakeDetection(kind="code", language_hint="python")

        return FakeDetection(kind="plain_text")


class FakeCodeProcessor:
    def __init__(self, summary_map=None):
        self.summary_map = summary_map or {}

    async def quick_summary(self, code: str, language: str):
        result = self.summary_map.get(code)
        if result is not None:
            return result
        return {"success": True, "message": f"summary for {language}"}


class FakeContextManager:
    def __init__(self):
        self.saved = None

    def _detect_language(self, text: str) -> str:
        return "python"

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
async def test_execute_returns_unsupported_archive():
    use_case = ArchiveIngestionUseCase(
        FakeCodeProcessor(),
        FakeContextManager(),
        FakeContentDetector(),
    )

    result = await use_case.execute(
        ArchiveIngestionCommand(
            file_name="data.txt",
            user_id=123,
            file_bytes=b"hello",
        )
    )

    assert result.kind == "unsupported_archive"


@pytest.mark.asyncio
async def test_execute_returns_empty_archive(monkeypatch):
    use_case = ArchiveIngestionUseCase(
        FakeCodeProcessor(),
        FakeContextManager(),
        FakeContentDetector(),
    )

    async def fake_extract(_):
        return []

    monkeypatch.setattr(use_case, "_extract_from_zip", fake_extract)

    result = await use_case.execute(
        ArchiveIngestionCommand(
            file_name="archive.zip",
            user_id=123,
            file_bytes=b"fake-zip",
        )
    )

    assert result.kind == "empty_archive"


@pytest.mark.asyncio
async def test_execute_returns_no_valid_code_files(monkeypatch):
    use_case = ArchiveIngestionUseCase(
        FakeCodeProcessor(),
        FakeContextManager(),
        FakeContentDetector(),
    )

    async def fake_extract(_):
        return [
            ("empty.py", "   "),
            ("short.py", "x=1"),
            ("notes.py", "это просто текст без кода"),
        ]

    monkeypatch.setattr(use_case, "_extract_from_zip", fake_extract)

    result = await use_case.execute(
        ArchiveIngestionCommand(
            file_name="archive.zip",
            user_id=123,
            file_bytes=b"fake-zip",
        )
    )

    assert result.kind == "no_valid_code_files"


@pytest.mark.asyncio
async def test_execute_success_one_valid_file(monkeypatch):
    context_manager = FakeContextManager()
    use_case = ArchiveIngestionUseCase(
        FakeCodeProcessor(),
        context_manager,
        FakeContentDetector(),
    )

    valid_code = "def foo():\n    return 1\n" * 5

    async def fake_extract(_):
        return [
            ("main.py", valid_code),
        ]

    monkeypatch.setattr(use_case, "_extract_from_zip", fake_extract)

    result = await use_case.execute(
        ArchiveIngestionCommand(
            file_name="archive.zip",
            user_id=123,
            file_bytes=b"fake-zip",
        )
    )

    assert result.kind == "archive_ok"
    assert result.active_file_name == "main.py"
    assert "main.py" in result.summaries

    assert context_manager.saved is not None
    assert context_manager.saved["user_id"] == 123
    assert context_manager.saved["code"] == valid_code.strip()
    assert context_manager.saved["mode"] is None
    assert context_manager.saved["is_from_file"] is True
    assert context_manager.saved["metadata"]["source_file"] == "main.py"


@pytest.mark.asyncio
async def test_execute_selects_first_valid_file(monkeypatch):
    context_manager = FakeContextManager()
    use_case = ArchiveIngestionUseCase(
        FakeCodeProcessor(),
        context_manager,
        FakeContentDetector(),
    )

    invalid_code = "x=1"
    valid_code = "def bar():\n    print('ok')\n" * 5

    async def fake_extract(_):
        return [
            ("short.py", invalid_code),
            ("main.py", valid_code),
        ]

    monkeypatch.setattr(use_case, "_extract_from_zip", fake_extract)

    result = await use_case.execute(
        ArchiveIngestionCommand(
            file_name="archive.zip",
            user_id=123,
            file_bytes=b"fake-zip",
        )
    )

    assert result.kind == "archive_ok"
    assert result.active_file_name == "main.py"
    assert context_manager.saved["code"] == valid_code.strip()
    assert context_manager.saved["metadata"]["source_file"] == "main.py"


@pytest.mark.asyncio
async def test_execute_keeps_invalid_files_in_summaries_but_not_as_active(monkeypatch):
    context_manager = FakeContextManager()
    use_case = ArchiveIngestionUseCase(
        FakeCodeProcessor(),
        context_manager,
        FakeContentDetector(),
    )

    valid_code = "def baz():\n    return 42\n" * 5

    async def fake_extract(_):
        return [
            ("empty.py", "   "),
            ("notes.py", "просто обычный текст"),
            ("main.py", valid_code),
        ]

    monkeypatch.setattr(use_case, "_extract_from_zip", fake_extract)

    result = await use_case.execute(
        ArchiveIngestionCommand(
            file_name="archive.zip",
            user_id=123,
            file_bytes=b"fake-zip",
        )
    )

    assert result.kind == "archive_ok"
    assert "empty.py" in result.summaries
    assert "notes.py" in result.summaries
    assert result.active_file_name == "main.py"


@pytest.mark.asyncio
async def test_execute_success_with_log_file(monkeypatch):
    context_manager = FakeContextManager()
    use_case = ArchiveIngestionUseCase(
        FakeCodeProcessor(),
        context_manager,
        FakeContentDetector(),
    )

    log_text = (
        "2026-03-17 18:28:14 - bot - INFO - start\n2026-03-17 18:28:15 - bot - ERROR - failed\n"
    )

    async def fake_extract(_):
        return [
            ("app.log", log_text),
        ]

    monkeypatch.setattr(use_case, "_extract_from_zip", fake_extract)

    result = await use_case.execute(
        ArchiveIngestionCommand(
            file_name="archive.zip",
            user_id=123,
            file_bytes=b"fake-zip",
        )
    )

    assert result.kind == "archive_ok"
    assert result.active_file_name == "app.log"
    assert context_manager.saved["metadata"]["source_file"] == "app.log"
    assert context_manager.saved["metadata"]["detected_kind"] == "log"


@pytest.mark.asyncio
async def test_execute_success_with_config_file(monkeypatch):
    context_manager = FakeContextManager()
    use_case = ArchiveIngestionUseCase(
        FakeCodeProcessor(),
        context_manager,
        FakeContentDetector(),
    )

    config_text = '{\n  "host": "localhost",\n  "port": 5432\n}'

    async def fake_extract(_):
        return [
            ("config.json", config_text),
        ]

    monkeypatch.setattr(use_case, "_extract_from_zip", fake_extract)

    result = await use_case.execute(
        ArchiveIngestionCommand(
            file_name="archive.zip",
            user_id=123,
            file_bytes=b"fake-zip",
        )
    )

    assert result.kind == "archive_ok"
    assert result.active_file_name == "config.json"
    assert context_manager.saved["metadata"]["source_file"] == "config.json"
    assert context_manager.saved["metadata"]["detected_kind"] == "config"
