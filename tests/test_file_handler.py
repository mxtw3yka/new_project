from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from routers.file_flow import handle_document
from services.archive_policy import MAX_FILE_SIZE


@pytest.fixture
def state_mock():
    return AsyncMock()


@pytest.fixture
def file_ingestion_use_case():
    return AsyncMock()


@pytest.fixture
def archive_ingestion_use_case():
    return AsyncMock()


@pytest.mark.asyncio
async def test_handle_doc_file_limit(
    state_mock,
    file_ingestion_use_case,
    archive_ingestion_use_case,
):
    message = AsyncMock()
    message.document.file_size = MAX_FILE_SIZE + 1024
    message.document.file_name = "huge_file.py"
    message.document.file_id = "file_id"
    message.from_user.id = 123
    message.chat.id = 456

    code_processor = AsyncMock()
    context_manager = AsyncMock()
    bot = AsyncMock()

    await handle_document(
        message=message,
        state=state_mock,
        code_processor=code_processor,
        context_manager=context_manager,
        bot=bot,
        file_ingestion_use_case=file_ingestion_use_case,
        archive_ingestion_use_case=archive_ingestion_use_case,
    )

    message.answer.assert_awaited_once_with("❌ Файл слишком большой (>10 MB)")
    state_mock.set_state.assert_awaited()
    file_ingestion_use_case.execute.assert_not_awaited()
    archive_ingestion_use_case.execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_handle_document_state_consistency(
    state_mock,
    file_ingestion_use_case,
    archive_ingestion_use_case,
):
    message = AsyncMock()
    message.document.file_name = "test.py"
    message.document.file_size = 100
    message.document.file_id = "file_id"
    message.from_user.id = 123
    message.chat.id = 456

    status_mock = AsyncMock()
    status_mock.edit_text = AsyncMock()

    final_msg = AsyncMock()
    final_msg.message_id = 999

    message.answer = AsyncMock(side_effect=[status_mock, final_msg])

    code_processor = AsyncMock()
    context_manager = AsyncMock()
    bot = AsyncMock()

    bot.get_file.return_value.file_path = "path"

    file_obj = MagicMock()
    file_obj.read.return_value = b"print('hello world from file')" * 3
    bot.download_file.return_value = file_obj

    file_ingestion_use_case.execute.return_value = SimpleNamespace(
        kind="summary_ok",
        mode="code_review",
        language="python",
        detected_kind="code",
        summary_text="Краткое summary",
        error_message=None,
    )

    await handle_document(
        message=message,
        state=state_mock,
        code_processor=code_processor,
        context_manager=context_manager,
        bot=bot,
        file_ingestion_use_case=file_ingestion_use_case,
        archive_ingestion_use_case=archive_ingestion_use_case,
    )

    status_mock.edit_text.assert_any_await("⏳ Анализирую файл...")
    state_mock.update_data.assert_awaited()
    state_mock.set_state.assert_awaited()

    file_ingestion_use_case.execute.assert_awaited_once()
    archive_ingestion_use_case.execute.assert_not_awaited()

    cmd = file_ingestion_use_case.execute.await_args.args[0]
    assert cmd.user_id == 123
    assert cmd.filename == "test.py"
    assert isinstance(cmd.file_bytes, bytes)


@pytest.mark.asyncio
async def test_handle_document_download_error(
    state_mock,
    file_ingestion_use_case,
    archive_ingestion_use_case,
):
    message = AsyncMock()
    message.document.file_name = "test.py"
    message.document.file_size = 100
    message.document.file_id = "file_id"
    message.from_user.id = 123
    message.chat.id = 456

    status_mock = AsyncMock()
    message.answer = AsyncMock(return_value=status_mock)

    code_processor = AsyncMock()
    context_manager = AsyncMock()
    bot = AsyncMock()

    bot.get_file.side_effect = RuntimeError("download failed")

    await handle_document(
        message=message,
        state=state_mock,
        code_processor=code_processor,
        context_manager=context_manager,
        bot=bot,
        file_ingestion_use_case=file_ingestion_use_case,
        archive_ingestion_use_case=archive_ingestion_use_case,
    )

    status_mock.edit_text.assert_awaited_once_with("⚠️ Не удалось обработать файл")
    state_mock.set_state.assert_awaited()
    file_ingestion_use_case.execute.assert_not_awaited()
    archive_ingestion_use_case.execute.assert_not_awaited()


@pytest.mark.asyncio
async def test_handle_document_routes_single_file_to_file_ingestion(
    state_mock,
    file_ingestion_use_case,
    archive_ingestion_use_case,
):
    message = AsyncMock()
    message.document.file_name = "main.py"
    message.document.file_size = 100
    message.document.file_id = "file_id"
    message.from_user.id = 123
    message.chat.id = 456

    status_mock = AsyncMock()
    second_msg = AsyncMock()
    second_msg.message_id = 777
    message.answer = AsyncMock(side_effect=[status_mock, second_msg])

    code_processor = AsyncMock()
    context_manager = AsyncMock()
    bot = AsyncMock()

    bot.get_file.return_value.file_path = "path"

    file_obj = MagicMock()
    file_obj.read.return_value = b"print('ok')" * 10
    bot.download_file.return_value = file_obj

    file_ingestion_use_case.execute.return_value = SimpleNamespace(
        kind="summary_ok",
        mode="code_review",
        language="python",
        detected_kind="code",
        summary_text="summary",
        error_message=None,
    )

    await handle_document(
        message=message,
        state=state_mock,
        code_processor=code_processor,
        context_manager=context_manager,
        bot=bot,
        file_ingestion_use_case=file_ingestion_use_case,
        archive_ingestion_use_case=archive_ingestion_use_case,
    )

    file_ingestion_use_case.execute.assert_awaited_once()
    archive_ingestion_use_case.execute.assert_not_awaited()

    cmd = file_ingestion_use_case.execute.await_args.args[0]
    assert cmd.filename == "main.py"
    assert cmd.user_id == 123
    assert isinstance(cmd.file_bytes, bytes)


@pytest.mark.asyncio
async def test_handle_document_routes_archive_to_archive_ingestion(
    state_mock,
    file_ingestion_use_case,
    archive_ingestion_use_case,
):
    message = AsyncMock()
    message.document.file_name = "src.zip"
    message.document.file_size = 100
    message.document.file_id = "file_id"
    message.from_user.id = 123
    message.chat.id = 456

    status_mock = AsyncMock()
    second_msg = AsyncMock()
    second_msg.message_id = 555
    message.answer = AsyncMock(side_effect=[status_mock, second_msg])

    code_processor = AsyncMock()
    context_manager = AsyncMock()
    bot = AsyncMock()

    bot.get_file.return_value.file_path = "path"

    file_obj = MagicMock()
    file_obj.read.return_value = b"zip-bytes"
    bot.download_file.return_value = file_obj

    archive_ingestion_use_case.execute.return_value = SimpleNamespace(
        kind="archive_ok",
        active_file_name="main.py",
        active_summary="archive summary",
        summaries={"main.py": {"summary": "archive summary"}},
        files=[("main.py", "print('ok')")],
        error_message=None,
    )

    await handle_document(
        message=message,
        state=state_mock,
        code_processor=code_processor,
        context_manager=context_manager,
        bot=bot,
        file_ingestion_use_case=file_ingestion_use_case,
        archive_ingestion_use_case=archive_ingestion_use_case,
    )

    archive_ingestion_use_case.execute.assert_awaited_once()
    file_ingestion_use_case.execute.assert_not_awaited()

    cmd = archive_ingestion_use_case.execute.await_args.args[0]
    assert cmd.file_name == "src.zip"
    assert cmd.user_id == 123
    assert isinstance(cmd.file_bytes, bytes)
