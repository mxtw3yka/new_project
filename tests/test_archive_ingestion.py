import pytest

from services.archive_ingestion_service import ArchiveIngestionService


class FakeCodeProcessor:
    def __init__(self, summary_map=None):
        self.summary_map = summary_map or {}

    def looks_like_code(self, text: str) -> bool:
        return "def " in text or "print(" in text or "class " in text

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
async def test_process_archive_unsupported_archive():
    service = ArchiveIngestionService(FakeCodeProcessor(), FakeContextManager())

    result = await service.process_archive(
        file_name="data.txt",
        user_id=123,
        file_bytes=b"hello",
    )

    assert result["ok"] is False
    assert result["kind"] == "unsupported_archive"


@pytest.mark.asyncio
async def test_process_archive_empty_archive(monkeypatch):
    service = ArchiveIngestionService(FakeCodeProcessor(), FakeContextManager())

    async def fake_extract(_):
        return []

    monkeypatch.setattr(service, "_extract_from_zip", fake_extract)

    result = await service.process_archive(
        file_name="archive.zip",
        user_id=123,
        file_bytes=b"fake-zip",
    )

    assert result["ok"] is False
    assert result["kind"] == "empty_archive"


@pytest.mark.asyncio
async def test_process_archive_no_valid_code_files(monkeypatch):
    service = ArchiveIngestionService(FakeCodeProcessor(), FakeContextManager())

    async def fake_extract(_):
        return [
            ("empty.py", "   "),
            ("short.py", "x=1"),
            ("notes.py", "это просто текст без кода"),
        ]

    monkeypatch.setattr(service, "_extract_from_zip", fake_extract)

    result = await service.process_archive(
        file_name="archive.zip",
        user_id=123,
        file_bytes=b"fake-zip",
    )

    assert result["ok"] is False
    assert result["kind"] == "no_valid_code_files"


@pytest.mark.asyncio
async def test_process_archive_success_one_valid_file(monkeypatch):
    context_manager = FakeContextManager()
    service = ArchiveIngestionService(FakeCodeProcessor(), context_manager)

    valid_code = "def foo():\n    return 1\n" * 5

    async def fake_extract(_):
        return [
            ("main.py", valid_code),
        ]

    monkeypatch.setattr(service, "_extract_from_zip", fake_extract)

    result = await service.process_archive(
        file_name="archive.zip",
        user_id=123,
        file_bytes=b"fake-zip",
    )

    assert result["ok"] is True
    assert result["kind"] == "archive_ok"
    assert result["active_file_name"] == "main.py"
    assert "main.py" in result["summaries"]

    assert context_manager.saved is not None
    assert context_manager.saved["user_id"] == 123
    assert context_manager.saved["code"] == valid_code.strip()
    assert context_manager.saved["mode"] is None
    assert context_manager.saved["is_from_file"] is True
    assert context_manager.saved["metadata"]["source_file"] == "main.py"


@pytest.mark.asyncio
async def test_process_archive_selects_first_valid_file(monkeypatch):
    context_manager = FakeContextManager()
    service = ArchiveIngestionService(FakeCodeProcessor(), context_manager)

    invalid_code = "x=1"
    valid_code = "def bar():\n    print('ok')\n" * 5

    async def fake_extract(_):
        return [
            ("short.py", invalid_code),
            ("main.py", valid_code),
        ]

    monkeypatch.setattr(service, "_extract_from_zip", fake_extract)

    result = await service.process_archive(
        file_name="archive.zip",
        user_id=123,
        file_bytes=b"fake-zip",
    )

    assert result["ok"] is True
    assert result["active_file_name"] == "main.py"
    assert context_manager.saved["code"] == valid_code.strip()
    assert context_manager.saved["metadata"]["source_file"] == "main.py"


@pytest.mark.asyncio
async def test_process_archive_keeps_invalid_files_in_summaries_but_not_as_active(monkeypatch):
    context_manager = FakeContextManager()
    service = ArchiveIngestionService(FakeCodeProcessor(), context_manager)

    valid_code = "def baz():\n    return 42\n" * 5

    async def fake_extract(_):
        return [
            ("empty.py", "   "),
            ("notes.py", "просто обычный текст"),
            ("main.py", valid_code),
        ]

    monkeypatch.setattr(service, "_extract_from_zip", fake_extract)

    result = await service.process_archive(
        file_name="archive.zip",
        user_id=123,
        file_bytes=b"fake-zip",
    )

    assert result["ok"] is True
    assert "empty.py" in result["summaries"]
    assert "notes.py" in result["summaries"]
    assert result["active_file_name"] == "main.py"

@pytest.mark.asyncio
async def test_process_archive_success_with_log_file(monkeypatch):
    context_manager = FakeContextManager()
    service = ArchiveIngestionService(FakeCodeProcessor(), context_manager)

    log_text = (
        "2026-03-17 18:28:14 - bot - INFO - start\n"
        "2026-03-17 18:28:15 - bot - ERROR - failed\n"
    )

    async def fake_extract(_):
        return [
            ("app.log", log_text),
        ]

    monkeypatch.setattr(service, "_extract_from_zip", fake_extract)

    result = await service.process_archive(
        file_name="archive.zip",
        user_id=123,
        file_bytes=b"fake-zip",
    )

    assert result["ok"] is True
    assert result["kind"] == "archive_ok"
    assert result["active_file_name"] == "app.log"
    assert context_manager.saved["metadata"]["source_file"] == "app.log"
    assert context_manager.saved["metadata"]["detected_kind"] == "log"

@pytest.mark.asyncio
async def test_process_archive_success_with_config_file(monkeypatch):
    context_manager = FakeContextManager()
    service = ArchiveIngestionService(FakeCodeProcessor(), context_manager)

    config_text = '{\n  "host": "localhost",\n  "port": 5432\n}'

    async def fake_extract(_):
        return [
            ("config.json", config_text),
        ]

    monkeypatch.setattr(service, "_extract_from_zip", fake_extract)

    result = await service.process_archive(
        file_name="archive.zip",
        user_id=123,
        file_bytes=b"fake-zip",
    )

    assert result["ok"] is True
    assert result["kind"] == "archive_ok"
    assert result["active_file_name"] == "config.json"
    assert context_manager.saved["metadata"]["source_file"] == "config.json"
    assert context_manager.saved["metadata"]["detected_kind"] == "config"