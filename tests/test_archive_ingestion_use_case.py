import asyncio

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
        self.calls: list[dict] = []

    async def quick_summary(
        self,
        code: str,
        language: str,
        detected_kind: str | None = None,
    ):
        self.calls.append(
            {
                "code": code,
                "language": language,
                "detected_kind": detected_kind,
            }
        )
        result = self.summary_map.get(code)
        if result is not None:
            return result
        return {"success": True, "message": f"summary for {language}"}


class FakeCodeProcessorWithoutDetectedKind:
    def __init__(self):
        self.calls: list[dict] = []

    async def quick_summary(self, code: str, language: str):
        self.calls.append(
            {
                "code": code,
                "language": language,
            }
        )
        return {"success": True, "message": f"summary for {language}"}


class TrackingCodeProcessor:
    def __init__(self):
        self.calls: list[dict] = []
        self.running = 0
        self.max_running = 0

    async def quick_summary(
        self,
        code: str,
        language: str,
        detected_kind: str | None = None,
    ):
        self.calls.append(
            {
                "code": code,
                "language": language,
                "detected_kind": detected_kind,
            }
        )
        self.running += 1
        self.max_running = max(self.max_running, self.running)
        try:
            await asyncio.sleep(0.02)
            return {"success": True, "message": f"summary for {language}"}
        finally:
            self.running -= 1


class PartiallyFailingCodeProcessor:
    def __init__(self):
        self.calls: list[dict] = []

    async def quick_summary(
        self,
        code: str,
        language: str,
        detected_kind: str | None = None,
    ):
        self.calls.append(
            {
                "code": code,
                "language": language,
                "detected_kind": detected_kind,
            }
        )
        if "boom" in code:
            raise RuntimeError("summary failed")
        return {"success": True, "message": f"summary for {language}"}


class FakeContextManager:
    def __init__(self):
        self.saved = None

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


class FakeSummaryCacheService:
    def __init__(self, preset=None):
        self.storage = dict(preset or {})
        self.get_calls: list[dict] = []
        self.set_calls: list[dict] = []

    async def get_summary(self, *, content, language, detected_kind):
        key = (content, language, detected_kind)
        self.get_calls.append(
            {
                "content": content,
                "language": language,
                "detected_kind": detected_kind,
            }
        )
        return self.storage.get(key)

    async def set_summary(self, *, content, language, detected_kind, summary):
        key = (content, language, detected_kind)
        self.storage[key] = summary
        self.set_calls.append(
            {
                "content": content,
                "language": language,
                "detected_kind": detected_kind,
                "summary": summary,
            }
        )


class FakePolicyResult:
    def __init__(
        self,
        *,
        action: str,
        normalized_name: str,
        normalized_content: str,
        reason: str | None = None,
        content_len: int | None = None,
    ):
        self.action = action
        self.normalized_name = normalized_name
        self.normalized_content = normalized_content
        self.reason = reason
        self.content_len = content_len if content_len is not None else len(normalized_content)


class FakeArchiveIngestionPolicyService:
    def evaluate_member(self, cmd):
        raw_content = cmd.content or ""
        content = raw_content.strip()
        name = (cmd.name or "").strip()

        if name.startswith("__MACOSX/") or name.endswith(".DS_Store"):
            return FakePolicyResult(
                action="skip",
                normalized_name=name,
                normalized_content=content,
                reason="garbage_path",
                content_len=len(content),
            )

        if not content:
            return FakePolicyResult(
                action="skip",
                normalized_name=name,
                normalized_content="",
                reason="empty_content",
                content_len=0,
            )

        if len(content) < 5:
            return FakePolicyResult(
                action="skip",
                normalized_name=name,
                normalized_content=content,
                reason="short_content",
                content_len=len(content),
            )

        return FakePolicyResult(
            action="accept",
            normalized_name=name,
            normalized_content=content,
            content_len=len(content),
        )


class SkipAllPolicyService:
    def evaluate_member(self, cmd):
        content = (cmd.content or "").strip()
        return FakePolicyResult(
            action="skip",
            normalized_name=cmd.name,
            normalized_content=content,
            reason="binary_like",
            content_len=len(content),
        )


class FakeArchiveExtractorService:
    def __init__(self, files=None):
        self.files = files or []

    async def _extract_from_zip(self, zip_content):
        return self.files

    async def _extract_from_tar(self, tar_content, filename):
        return self.files

    async def _extract_from_rar(self, rar_content):
        return self.files


def make_use_case(
    *,
    files=None,
    code_processor=None,
    context_manager=None,
    content_detector=None,
    archive_ingestion_policy_service=None,
    summary_cache_service=None,
    max_archive_file_count=100,
    max_accepted_archive_file_count=100,
    max_archive_total_text_chars=100_000,
    max_auto_summary_files=1,
    max_concurrent_summaries=3,
):
    extractor = FakeArchiveExtractorService(files=files or [])

    return ArchiveIngestionUseCase(
        code_processor=code_processor or FakeCodeProcessor(),
        context_manager=context_manager or FakeContextManager(),
        content_detector=content_detector or FakeContentDetector(),
        archive_extractor_service=extractor,
        archive_ingestion_policy_service=(
            archive_ingestion_policy_service or FakeArchiveIngestionPolicyService()
        ),
        summary_cache_service=summary_cache_service,
        max_archive_file_count=max_archive_file_count,
        max_accepted_archive_file_count=max_accepted_archive_file_count,
        max_archive_total_text_chars=max_archive_total_text_chars,
        max_auto_summary_files=max_auto_summary_files,
        max_concurrent_summaries=max_concurrent_summaries,
    )


@pytest.mark.asyncio
async def test_execute_returns_unsupported_archive():
    use_case = make_use_case()

    result = await use_case.execute(
        ArchiveIngestionCommand(
            file_name="data.txt",
            user_id=123,
            file_bytes=b"hello",
        )
    )

    assert result.kind == "unsupported_archive"


@pytest.mark.asyncio
async def test_execute_returns_empty_archive():
    use_case = make_use_case(files=[])

    result = await use_case.execute(
        ArchiveIngestionCommand(
            file_name="archive.zip",
            user_id=123,
            file_bytes=b"fake-zip",
        )
    )

    assert result.kind == "empty_archive"
    assert result.file_count == 0
    assert result.accepted_file_count == 0
    assert result.total_text_chars == 0


@pytest.mark.asyncio
async def test_execute_returns_no_valid_code_files():
    use_case = make_use_case(
        files=[
            ("empty.py", "   "),
            ("short.py", "x=1"),
            ("notes.txt", "это просто текст без кода, только обычное описание"),
        ]
    )

    result = await use_case.execute(
        ArchiveIngestionCommand(
            file_name="archive.zip",
            user_id=123,
            file_bytes=b"fake-zip",
        )
    )

    assert result.kind == "no_valid_code_files"
    assert result.file_count == 3
    assert "empty.py" in result.summaries
    assert "short.py" in result.summaries
    assert "notes.txt" in result.summaries
    assert result.summaries["empty.py"]["skip_reason"] == "empty_content"
    assert result.summaries["short.py"]["skip_reason"] == "short_content"
    assert result.summaries["notes.txt"]["skip_reason"] == "plain_text"


@pytest.mark.asyncio
async def test_execute_success_one_valid_file():
    context_manager = FakeContextManager()
    valid_code = "def foo():\n    return 1\n" * 5
    normalized = valid_code.strip()

    use_case = make_use_case(
        files=[("main.py", valid_code)],
        context_manager=context_manager,
    )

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
    assert result.file_count == 1
    assert result.accepted_file_count == 1
    assert result.total_text_chars == len(normalized)

    assert context_manager.saved is not None
    assert context_manager.saved["user_id"] == 123
    assert context_manager.saved["code"] == normalized
    assert context_manager.saved["language"] == "python"
    assert context_manager.saved["is_from_file"] is True
    assert context_manager.saved["metadata"]["source_file"] == "main.py"
    assert context_manager.saved["metadata"]["detected_kind"] == "code"


@pytest.mark.asyncio
async def test_execute_selects_first_valid_file():
    context_manager = FakeContextManager()
    invalid_code = "x=1"
    valid_code = "def bar():\n    print('ok')\n" * 5

    use_case = make_use_case(
        files=[
            ("short.py", invalid_code),
            ("main.py", valid_code),
        ],
        context_manager=context_manager,
    )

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
async def test_execute_keeps_invalid_files_in_summaries_but_not_as_active():
    context_manager = FakeContextManager()
    valid_code = "def baz():\n    return 42\n" * 5

    use_case = make_use_case(
        files=[
            ("empty.py", "   "),
            ("notes.txt", "просто обычный текст без кода, только заметки и описание"),
            ("main.py", valid_code),
        ],
        context_manager=context_manager,
    )

    result = await use_case.execute(
        ArchiveIngestionCommand(
            file_name="archive.zip",
            user_id=123,
            file_bytes=b"fake-zip",
        )
    )

    assert result.kind == "archive_ok"
    assert "empty.py" in result.summaries
    assert "notes.txt" in result.summaries
    assert result.active_file_name == "main.py"
    assert result.summaries["notes.txt"]["skip_reason"] == "plain_text"


@pytest.mark.asyncio
async def test_execute_success_with_log_file():
    context_manager = FakeContextManager()
    log_text = (
        "2026-03-17 18:28:14 - bot - INFO - start\n"
        "2026-03-17 18:28:15 - bot - ERROR - failed\n"
    )

    use_case = make_use_case(
        files=[("app.log", log_text)],
        context_manager=context_manager,
    )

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
async def test_execute_success_with_config_file():
    context_manager = FakeContextManager()
    config_text = '{\n  "host": "localhost",\n  "port": 5432\n}'

    use_case = make_use_case(
        files=[("config.json", config_text)],
        context_manager=context_manager,
    )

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


@pytest.mark.asyncio
async def test_execute_returns_too_many_files_when_archive_member_count_exceeds_limit():
    use_case = make_use_case(
        files=[
            ("src/a.py", "def a():\n    return 1"),
            ("src/b.py", "def b():\n    return 1"),
            ("src/c.py", "def c():\n    return 1"),
            ("src/d.py", "def d():\n    return 1"),
        ],
        max_archive_file_count=3,
    )

    result = await use_case.execute(
        ArchiveIngestionCommand(
            file_name="project.zip",
            user_id=123,
            file_bytes=b"fake",
        )
    )

    assert result.kind == "too_many_files"
    assert result.file_count == 4
    assert result.accepted_file_count == 0
    assert result.total_text_chars == 0
    assert result.limit_value == 3


@pytest.mark.asyncio
async def test_execute_allows_archive_when_member_count_equals_limit():
    use_case = make_use_case(
        files=[
            ("src/a.py", "def a():\n    return 1"),
            ("src/b.py", "def b():\n    return 2"),
            ("src/c.py", "def c():\n    return 3"),
        ],
        max_archive_file_count=3,
    )

    result = await use_case.execute(
        ArchiveIngestionCommand(
            file_name="project.zip",
            user_id=1,
            file_bytes=b"fake",
        )
    )

    assert result.kind == "archive_ok"
    assert result.file_count == 3
    assert result.accepted_file_count == 3


@pytest.mark.asyncio
async def test_execute_returns_too_many_accepted_files_when_filtered_members_exceed_limit():
    use_case = make_use_case(
        files=[
            ("__MACOSX/meta.py", "print('skip me')"),
            ("src/a.py", "def a():\n    return 1"),
            ("src/b.py", "def b():\n    return 2"),
            ("src/c.py", "def c():\n    return 3"),
        ],
        max_archive_file_count=10,
        max_accepted_archive_file_count=2,
    )

    result = await use_case.execute(
        ArchiveIngestionCommand(
            file_name="project.zip",
            user_id=5,
            file_bytes=b"fake",
        )
    )

    assert result.kind == "too_many_accepted_files"
    assert result.file_count == 4
    assert result.accepted_file_count == 3
    assert result.limit_value == 2
    assert "__MACOSX/meta.py" in (result.summaries or {})
    assert result.summaries["__MACOSX/meta.py"]["is_skipped"] is True
    assert result.summaries["__MACOSX/meta.py"]["skip_reason"] == "garbage_path"


@pytest.mark.asyncio
async def test_execute_returns_archive_too_large_when_total_text_budget_exceeded():
    a_code = "def alpha():\n    return '123456'"
    b_code = "def beta():\n    return 'abcdef'"

    use_case = make_use_case(
        files=[
            ("src/a.py", a_code),
            ("src/b.py", b_code),
        ],
        max_archive_total_text_chars=40,
    )

    result = await use_case.execute(
        ArchiveIngestionCommand(
            file_name="project.zip",
            user_id=7,
            file_bytes=b"fake",
        )
    )

    expected_total = len(a_code.strip()) + len(b_code.strip())

    assert result.kind == "archive_too_large"
    assert result.accepted_file_count == 2
    assert result.total_text_chars == expected_total
    assert result.limit_value == 40


@pytest.mark.asyncio
async def test_execute_does_not_count_skipped_files_into_total_text_budget():
    main_code = "def main():\n    return 'ok'"

    use_case = make_use_case(
        files=[
            ("__MACOSX/huge.py", "x" * 10_000),
            ("src/main.py", main_code),
        ],
        max_archive_total_text_chars=40,
    )

    result = await use_case.execute(
        ArchiveIngestionCommand(
            file_name="project.zip",
            user_id=11,
            file_bytes=b"fake",
        )
    )

    assert result.kind == "archive_ok"
    assert result.file_count == 2
    assert result.accepted_file_count == 1
    assert result.total_text_chars == len(main_code.strip())
    assert "__MACOSX/huge.py" in result.summaries
    assert result.summaries["__MACOSX/huge.py"]["is_skipped"] is True
    assert result.summaries["__MACOSX/huge.py"]["skip_reason"] == "garbage_path"


@pytest.mark.asyncio
async def test_execute_uses_cached_summary_without_calling_llm():
    code = "def a():\n    return 1"
    normalized = code.strip()
    cache = FakeSummaryCacheService(
        preset={
            (normalized, "python", "code"): "cached summary",
        }
    )
    code_processor = FakeCodeProcessor()

    use_case = make_use_case(
        files=[("src/a.py", code)],
        code_processor=code_processor,
        summary_cache_service=cache,
    )

    result = await use_case.execute(
        ArchiveIngestionCommand(
            file_name="project.zip",
            user_id=1,
            file_bytes=b"fake",
        )
    )

    assert result.kind == "archive_ok"
    assert result.summaries["src/a.py"]["summary"] == "cached summary"
    assert len(code_processor.calls) == 0
    assert len(cache.get_calls) == 1
    assert len(cache.set_calls) == 0


@pytest.mark.asyncio
async def test_execute_saves_summary_to_cache_on_cache_miss():
    code = "def a():\n    return 1"
    cache = FakeSummaryCacheService()
    code_processor = FakeCodeProcessor()

    use_case = make_use_case(
        files=[("src/a.py", code)],
        code_processor=code_processor,
        summary_cache_service=cache,
    )

    result = await use_case.execute(
        ArchiveIngestionCommand(
            file_name="project.zip",
            user_id=1,
            file_bytes=b"fake",
        )
    )

    assert result.kind == "archive_ok"
    assert len(code_processor.calls) == 1
    assert len(cache.set_calls) == 1
    assert cache.set_calls[0]["summary"] == "summary for python"


@pytest.mark.asyncio
async def test_execute_summarizes_only_first_valid_file_and_keeps_others_available():
    code_processor = FakeCodeProcessor()

    use_case = make_use_case(
        files=[
            ("src/a.py", "def a():\n    return 1"),
            ("src/b.py", "def b():\n    return 2"),
            ("src/c.py", "def c():\n    return 3"),
        ],
        code_processor=code_processor,
        max_auto_summary_files=1,
        max_concurrent_summaries=3,
    )

    result = await use_case.execute(
        ArchiveIngestionCommand(
            file_name="project.zip",
            user_id=101,
            file_bytes=b"fake",
        )
    )

    assert result.kind == "archive_ok"
    assert len(code_processor.calls) == 1
    assert result.active_file_name == "src/a.py"
    assert result.summaries["src/a.py"]["summary"] == "summary for python"
    assert result.summaries["src/b.py"]["summary"] == use_case._build_non_primary_file_message()
    assert result.summaries["src/c.py"]["summary"] == use_case._build_non_primary_file_message()
    assert result.files == [
        ("src/a.py", "def a():\n    return 1"),
        ("src/b.py", "def b():\n    return 2"),
        ("src/c.py", "def c():\n    return 3"),
    ]


@pytest.mark.asyncio
async def test_execute_limits_parallel_summary_calls():
    code_processor = TrackingCodeProcessor()

    use_case = make_use_case(
        files=[
            ("src/a.py", "def a():\n    return 1"),
            ("src/b.py", "def b():\n    return 2"),
            ("src/c.py", "def c():\n    return 3"),
            ("src/d.py", "def d():\n    return 4"),
        ],
        code_processor=code_processor,
        max_auto_summary_files=4,
        max_concurrent_summaries=2,
    )

    result = await use_case.execute(
        ArchiveIngestionCommand(
            file_name="project.zip",
            user_id=202,
            file_bytes=b"fake",
        )
    )

    assert result.kind == "archive_ok"
    assert len(code_processor.calls) == 4
    assert code_processor.max_running <= 2


@pytest.mark.asyncio
async def test_execute_keeps_first_valid_file_active_with_parallel_summaries():
    class OrderedDelayProcessor:
        def __init__(self):
            self.calls = []

        async def quick_summary(
            self,
            code: str,
            language: str,
            detected_kind: str | None = None,
        ):
            self.calls.append(code)
            if "slow" in code:
                await asyncio.sleep(0.03)
            else:
                await asyncio.sleep(0.001)
            return {"success": True, "message": f"summary for {language}"}

    context_manager = FakeContextManager()
    code_processor = OrderedDelayProcessor()

    use_case = make_use_case(
        files=[
            ("src/a.py", "def slow():\n    return 1\n# slow"),
            ("src/b.py", "def fast():\n    return 2"),
        ],
        code_processor=code_processor,
        context_manager=context_manager,
        max_auto_summary_files=2,
        max_concurrent_summaries=2,
    )

    result = await use_case.execute(
        ArchiveIngestionCommand(
            file_name="project.zip",
            user_id=303,
            file_bytes=b"fake",
        )
    )

    assert result.kind == "archive_ok"
    assert result.active_file_name == "src/a.py"
    assert context_manager.saved["metadata"]["source_file"] == "src/a.py"


@pytest.mark.asyncio
async def test_execute_survives_one_summary_failure_in_parallel_batch():
    code_processor = PartiallyFailingCodeProcessor()

    use_case = make_use_case(
        files=[
            ("src/bad.py", "def boom():\n    return 1\n# boom"),
            ("src/good.py", "def good():\n    return 2"),
        ],
        code_processor=code_processor,
        max_auto_summary_files=2,
        max_concurrent_summaries=2,
    )

    result = await use_case.execute(
        ArchiveIngestionCommand(
            file_name="project.zip",
            user_id=404,
            file_bytes=b"fake",
        )
    )

    assert result.kind == "archive_ok"
    assert len(code_processor.calls) == 2
    assert result.summaries["src/bad.py"]["summary"] == "⚠️ Не удалось подготовить краткий обзор файла"
    assert result.summaries["src/good.py"]["summary"] == "summary for python"


@pytest.mark.asyncio
async def test_execute_maps_skip_reason_from_policy():
    use_case = make_use_case(
        files=[("blob.bin", "abc123")],
        archive_ingestion_policy_service=SkipAllPolicyService(),
    )

    result = await use_case.execute(
        ArchiveIngestionCommand(
            file_name="archive.zip",
            user_id=123,
            file_bytes=b"fake",
        )
    )

    assert result.kind == "no_valid_code_files"
    assert result.summaries["blob.bin"]["summary"] == "Файл похож на бинарный или поврежденный текст."
    assert result.summaries["blob.bin"]["skip_reason"] == "binary_like"


@pytest.mark.asyncio
async def test_quick_summary_falls_back_when_processor_has_no_detected_kind():
    valid_code = "def foo():\n    return 1\n" * 5
    processor = FakeCodeProcessorWithoutDetectedKind()
    context_manager = FakeContextManager()

    use_case = make_use_case(
        files=[("main.py", valid_code)],
        code_processor=processor,
        context_manager=context_manager,
    )

    result = await use_case.execute(
        ArchiveIngestionCommand(
            file_name="archive.zip",
            user_id=123,
            file_bytes=b"fake",
        )
    )

    assert result.kind == "archive_ok"
    assert len(processor.calls) == 1
    assert processor.calls[0]["language"] == "python"