import pytest
from unittest.mock import AsyncMock, patch, MagicMock, Mock
from services.archive_ingestion_service import ArchiveIngestionService, MAX_FILE_SIZE
from io import BytesIO
from typing import List, Tuple
from zipfile import ZipFile, ZIP_DEFLATED, BadZipFile
from aiogram.fsm.context import FSMContext

@pytest.mark.asyncio
async def test_extract_from_zip():
    zip_buffer = BytesIO()
    context_manager = AsyncMock()
    code_processor = AsyncMock()
    archive_ingestion_service = ArchiveIngestionService(code_processor, context_manager)
    with ZipFile(zip_buffer, 'a', ZIP_DEFLATED) as zf:
        zf.writestr('test_script.py', 'print("Hello world from zip")')
        zf.writestr('notes.txt', 'Some documentation')
        zf.writestr('image.png', b'\x89PNG...')
    zip_buffer.seek(0)
    extracted_files = await archive_ingestion_service._extract_from_zip(zip_buffer)

    assert len(extracted_files) == 2
    name, content = extracted_files[0]
    assert name == 'test_script.py'
    assert content == 'print("Hello world from zip")'
    extracted_name = [file[0] for file in extracted_files]
    assert 'image.png' not in extracted_name

@pytest.mark.asyncio
async def test_for_bad_files():
    zip_buffer = BytesIO()
    code_processor = AsyncMock()
    context_manager = AsyncMock()
    archive_ingestion = ArchiveIngestionService(code_processor, context_manager)
    with ZipFile(zip_buffer, 'a') as zf:
        zf.writestr('image.jpg', b'fake_data')
    zip_buffer.seek(0)
    result = await archive_ingestion._extract_from_zip(zip_buffer)
    assert result == []

@pytest.fixture
def state_mock():
    mock = AsyncMock()
    mock.get_data.return_value = {'selected_mode': 'Ревью Кода'}
    return mock

@pytest.mark.asyncio
async def test_handle_doc_file_limit(state_mock):
    message = AsyncMock()
    message.document.file_size = MAX_FILE_SIZE + 1024
    message.document.file_name = 'huge_file.py'
    code_processor = AsyncMock()
    context_manager = AsyncMock()
    message_splitter = MagicMock()
    feedback_logger = MagicMock()
    from bot import handle_document
    await handle_document(message, state_mock, code_processor, context_manager, message_splitter, feedback_logger)
    args, kwargs = message.answer.call_args
    assert 'слишком большой' in args[0]
    assert message.bot.download.called is False

@pytest.mark.asyncio
async def test_zip_bomb_prevention():
    zip_buffer = BytesIO()
    code_processor = AsyncMock()
    context_manager = AsyncMock()
    archive_ingestion = ArchiveIngestionService(code_processor, context_manager)
    with ZipFile(zip_buffer, 'a') as zf:
        zf.writestr('bomb.py', 'a' * (MAX_FILE_SIZE * 2))
    zip_buffer.seek(0)

    result = await archive_ingestion._extract_from_zip(zip_buffer)
    assert len(result) == 0 or len(result[0][1]) <= MAX_FILE_SIZE


@pytest.mark.asyncio
async def test_handle_document_state_consistency(state_mock):
    from bot import handle_document, UserState

    message = AsyncMock()
    message.document.file_name = "test.py"
    message.document.file_size = 100
    message.document.file_id = "file_id"
    message.from_user.id = 123
    message.chat.id = 456

    status_mock = AsyncMock()
    status_mock.edit_text = AsyncMock()
    message.answer = AsyncMock(side_effect=[status_mock, AsyncMock(message_id=999)])

    with patch("aiogram.Bot.get_file", new_callable=AsyncMock) as mock_get_file, \
         patch("aiogram.Bot.download_file", new_callable=AsyncMock) as mock_dl, \
         patch("bot.FileIngestionService") as mock_service_cls:

        mock_get_file.return_value.file_path = "path"

        file_obj = MagicMock()
        file_obj.read.return_value = b"print('hello world from file')" * 3
        mock_dl.return_value = file_obj

        mock_service = AsyncMock()
        mock_service.process_single_file.return_value = {
            "ok": True,
            "kind": "summary_ok",
            "summary_text": "Краткое summary"
        }
        mock_service_cls.return_value = mock_service

        await handle_document(
            message,
            state_mock,
            AsyncMock(),   # code_processor
            AsyncMock(),   # context_manager
            MagicMock(),   # message_splitter
            AsyncMock(),   # feedback_logger
        )

    status_mock.edit_text.assert_any_call("⏳ Анализирую код...")
    state_mock.set_state.assert_called_with(UserState.waiting_for_action)
    state_mock.update_data.assert_called()

@pytest.mark.asyncio
async def test_handle_document_download_error():
    from bot import handle_document
    from unittest.mock import AsyncMock, MagicMock, patch
    message = AsyncMock()
    message.document = AsyncMock()
    message.document.file_size = 5000
    message.document.file_name = 'test.py'
    message.document.file_id = 'file_id'
    message.from_user.id = 123
    state_mock = AsyncMock(spec=FSMContext)
    state_mock.get_state = AsyncMock(return_value='UserState:waiting_for_file')
    state_mock.set_state = AsyncMock()
    state_mock.get_data = AsyncMock(return_value={'selected_mode': 'Ревью Кода'})
    status_mock = AsyncMock()
    status_mock.edit_text = AsyncMock()
    message.answer.return_value = status_mock
    code_processor = AsyncMock()
    context_manager = AsyncMock()
    message_splitter = MagicMock()
    feedback_logger = AsyncMock()
    with patch('bot.bot.get_file', side_effect=Exception("Download error")):
        await handle_document(
            message, 
            state_mock, 
            code_processor, 
            context_manager, 
            message_splitter, 
            feedback_logger
        )
    status_mock.edit_text.assert_called_once()
    error_text = status_mock.edit_text.call_args[0][0].lower()
    assert any(word in error_text for word in ['не удалось', 'ошибка'])
    context_manager.save_context.assert_not_called()

@pytest.mark.asyncio
async def test_extract_from_zip_preserves_paths():
    code_processor = AsyncMock()
    context_manager = AsyncMock()
    archive_ingestion = ArchiveIngestionService(code_processor, context_manager)
    zip_buffer = BytesIO()
    with ZipFile(zip_buffer, 'a') as zf:
        zf.writestr('folder_a/main.py', 'code_a')
        zf.writestr('folder_b/main.py', 'code_b')
    zip_buffer.seek(0)
    result = await archive_ingestion._extract_from_zip(zip_buffer)
    assert len(result) == 2
    names = [r[0] for r in result]
    assert 'folder_a/main.py' in names
    assert 'folder_b/main.py' in names

class DummyAsyncContextManager:
    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False


@pytest.mark.asyncio
async def test_handle_document_routes_single_file_to_file_ingestion(state_mock):
    from bot import handle_document, UserState

    message = AsyncMock()
    message.document.file_name = "main.py"
    message.document.file_size = 100
    message.document.file_id = "file_id"
    message.from_user.id = 123
    message.chat.id = 456

    status_mock = AsyncMock()
    final_msg_mock = AsyncMock()
    final_msg_mock.message_id = 999
    message.answer = AsyncMock(side_effect=[status_mock, final_msg_mock])

    with patch("aiogram.Bot.get_file", new_callable=AsyncMock) as mock_get_file, \
         patch("aiogram.Bot.download_file", new_callable=AsyncMock) as mock_dl, \
         patch("bot.FileIngestionService") as mock_file_service_cls, \
         patch("bot.ArchiveIngestionService") as mock_archive_service_cls, \
         patch("bot.ChatActionSender.typing", return_value=DummyAsyncContextManager()), \
         patch("bot.quick_analysis_keyboard", return_value=MagicMock()):

        mock_get_file.return_value.file_path = "path"

        file_obj = MagicMock()
        file_obj.read.return_value = b"def foo():\n    return 1\n" * 5
        mock_dl.return_value = file_obj

        mock_file_service = AsyncMock()
        mock_file_service.process_single_file.return_value = {
            "ok": True,
            "kind": "summary_ok",
            "summary_text": "Краткое summary"
        }
        mock_file_service_cls.return_value = mock_file_service

        mock_archive_service = AsyncMock()
        mock_archive_service_cls.return_value = mock_archive_service

        await handle_document(
            message,
            state_mock,
            AsyncMock(),   # code_processor
            AsyncMock(),   # context_manager
            MagicMock(),   # message_splitter
            AsyncMock(),   # feedback_logger
        )

    mock_file_service.process_single_file.assert_awaited_once_with(
        user_id=123,
        file_name="main.py",
        file_bytes=b"def foo():\n    return 1\n" * 5
    )
    mock_archive_service.process_archive.assert_not_called()
    state_mock.set_state.assert_called_with(UserState.waiting_for_action)


@pytest.mark.asyncio
async def test_handle_document_routes_archive_to_archive_ingestion(state_mock):
    from bot import handle_document, UserState

    message = AsyncMock()
    message.document.file_name = "archive.zip"
    message.document.file_size = 100
    message.document.file_id = "file_id"
    message.from_user.id = 123
    message.chat.id = 456

    status_mock = AsyncMock()
    final_msg_mock = AsyncMock()
    final_msg_mock.message_id = 999
    message.answer = AsyncMock(side_effect=[status_mock, final_msg_mock])

    with patch("aiogram.Bot.get_file", new_callable=AsyncMock) as mock_get_file, \
         patch("aiogram.Bot.download_file", new_callable=AsyncMock) as mock_dl, \
         patch("bot.FileIngestionService") as mock_file_service_cls, \
         patch("bot.ArchiveIngestionService") as mock_archive_service_cls, \
         patch("bot.ChatActionSender.typing", return_value=DummyAsyncContextManager()), \
         patch("bot.quick_analysis_keyboard", return_value=MagicMock()):

        mock_get_file.return_value.file_path = "path"

        file_obj = MagicMock()
        file_obj.read.return_value = b"fake-zip-bytes"
        mock_dl.return_value = file_obj

        mock_file_service = AsyncMock()
        mock_file_service_cls.return_value = mock_file_service

        mock_archive_service = AsyncMock()
        mock_archive_service.process_archive.return_value = {
            "ok": True,
            "kind": "archive_ok",
            "active_file_name": "main.py",
            "active_summary": "Суммаризация активного файла",
            "summaries": {
                "main.py": {
                    "summary": "Суммаризация активного файла",
                    "language": "python",
                    "code_len": 120
                }
            },
            "files": [("main.py", "def foo():\n    return 1\n" * 5)],
        }
        mock_archive_service_cls.return_value = mock_archive_service

        await handle_document(
            message,
            state_mock,
            AsyncMock(),   # code_processor
            AsyncMock(),   # context_manager
            MagicMock(),   # message_splitter
            AsyncMock(),   # feedback_logger
        )

    mock_archive_service.process_archive.assert_awaited_once_with(
        "archive.zip",
        123,
        b"fake-zip-bytes"
    )
    mock_file_service.process_single_file.assert_not_called()
    state_mock.update_data.assert_called()
    state_mock.set_state.assert_called_with(UserState.waiting_for_action)