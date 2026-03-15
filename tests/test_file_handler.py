import pytest
from io import BytesIO
from zipfile import ZipFile, ZIP_DEFLATED, BadZipFile
from unittest.mock import AsyncMock, MagicMock, patch

from services.archive_ingestion_service import ArchiveIngestionService, MAX_FILE_SIZE
from routers.file_flow import handle_document


@pytest.fixture
def state_mock():
    mock = AsyncMock()
    mock.get_data.return_value = {"selected_mode": "Ревью Кода"}
    return mock


@pytest.mark.asyncio
async def test_extract_from_zip():
    zip_buffer = BytesIO()
    context_manager = AsyncMock()
    code_processor = AsyncMock()
    archive_ingestion_service = ArchiveIngestionService(code_processor, context_manager)

    with ZipFile(zip_buffer, "a", ZIP_DEFLATED) as zf:
        zf.writestr("test_script.py", 'print("Hello world from zip")')
        zf.writestr("notes.txt", "Some documentation")
        zf.writestr("image.png", b"\x89PNG...")

    zip_buffer.seek(0)
    extracted_files = await archive_ingestion_service._extract_from_zip(zip_buffer)

    assert len(extracted_files) == 2
    name, content = extracted_files[0]
    assert name == "test_script.py"
    assert content == 'print("Hello world from zip")'
    extracted_names = [file[0] for file in extracted_files]
    assert "image.png" not in extracted_names


@pytest.mark.asyncio
async def test_for_bad_files():
    zip_buffer = BytesIO()
    code_processor = AsyncMock()
    context_manager = AsyncMock()
    archive_ingestion = ArchiveIngestionService(code_processor, context_manager)

    with ZipFile(zip_buffer, "a") as zf:
        zf.writestr("image.jpg", b"fake_data")

    zip_buffer.seek(0)
    result = await archive_ingestion._extract_from_zip(zip_buffer)

    assert result == []


@pytest.mark.asyncio
async def test_handle_doc_file_limit(state_mock):
    message = AsyncMock()
    message.document.file_size = MAX_FILE_SIZE + 1024
    message.document.file_name = "huge_file.py"
    message.document.file_id = "file_id"
    message.from_user.id = 123
    message.chat.id = 456

    code_processor = AsyncMock()
    context_manager = AsyncMock()
    message_splitter = MagicMock()
    feedback_logger = MagicMock()
    bot = AsyncMock()

    await handle_document(
        message,
        state_mock,
        code_processor,
        context_manager,
        bot,
    )

    message.answer.assert_called_once_with("❌ Файл слишком большой (>10 MB)")
    state_mock.set_state.assert_called()


@pytest.mark.asyncio
async def test_handle_document_state_consistency(state_mock):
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
    message_splitter = MagicMock()
    feedback_logger = AsyncMock()
    bot = AsyncMock()

    bot.get_file.return_value.file_path = "path"
    file_obj = MagicMock()
    file_obj.read.return_value = b"print('hello world from file')" * 3
    bot.download_file.return_value = file_obj

    with patch("routers.file_flow.FileIngestionService") as mock_service_cls:
        mock_service = AsyncMock()
        mock_service.process_single_file.return_value = {
            "ok": True,
            "kind": "summary_ok",
            "summary_text": "Краткое summary",
        }
        mock_service_cls.return_value = mock_service

        await handle_document(
            message,
            state_mock,
            code_processor,
            context_manager,
            bot,
        )

    status_mock.edit_text.assert_any_call("⏳ Анализирую код...")
    state_mock.set_state.assert_called()
    state_mock.update_data.assert_called()


@pytest.mark.asyncio
async def test_handle_document_download_error(state_mock):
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
    message_splitter = MagicMock()
    feedback_logger = AsyncMock()
    bot = AsyncMock()

    bot.get_file.side_effect = RuntimeError("download failed")

    await handle_document(
        message,
        state_mock,
        code_processor,
        context_manager,
        bot,
    )

    status_mock.edit_text.assert_called_with("⚠️ Не удалось обработать файл")
    state_mock.set_state.assert_called()


@pytest.mark.asyncio
async def test_handle_document_routes_single_file_to_file_ingestion(state_mock):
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
    message_splitter = MagicMock()
    feedback_logger = AsyncMock()
    bot = AsyncMock()

    bot.get_file.return_value.file_path = "path"
    file_obj = MagicMock()
    file_obj.read.return_value = b"print('ok')" * 10
    bot.download_file.return_value = file_obj

    with patch("routers.file_flow.FileIngestionService") as mock_file_service_cls, \
         patch("routers.file_flow.ArchiveIngestionService") as mock_archive_service_cls:
        mock_file_service = AsyncMock()
        mock_file_service.process_single_file.return_value = {
            "ok": True,
            "kind": "summary_ok",
            "summary_text": "summary",
        }
        mock_file_service_cls.return_value = mock_file_service
        mock_archive_service_cls.return_value = AsyncMock()

        await handle_document(
            message,
            state_mock,
            code_processor,
            context_manager,
            bot,
        )

        mock_file_service.process_single_file.assert_awaited_once()
        mock_archive_service_cls.return_value.process_archive.assert_not_called()


@pytest.mark.asyncio
async def test_handle_document_routes_archive_to_archive_ingestion(state_mock):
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
    message_splitter = MagicMock()
    feedback_logger = AsyncMock()
    bot = AsyncMock()

    bot.get_file.return_value.file_path = "path"
    file_obj = MagicMock()
    file_obj.read.return_value = b"zip-bytes"
    bot.download_file.return_value = file_obj

    with patch("routers.file_flow.FileIngestionService") as mock_file_service_cls, \
         patch("routers.file_flow.ArchiveIngestionService") as mock_archive_service_cls:
        mock_archive_service = AsyncMock()
        mock_archive_service.process_archive.return_value = {
            "ok": True,
            "kind": "archive_ok",
            "active_file_name": "main.py",
            "active_summary": "archive summary",
            "summaries": {"main.py": {"summary": "archive summary"}},
            "files": [("main.py", "print('ok')")],
        }
        mock_archive_service_cls.return_value = mock_archive_service
        mock_file_service_cls.return_value = AsyncMock()

        await handle_document(
            message,
            state_mock,
            code_processor,
            context_manager,
            bot,
        )

        mock_archive_service.process_archive.assert_awaited_once()
        mock_file_service_cls.return_value.process_single_file.assert_not_called()