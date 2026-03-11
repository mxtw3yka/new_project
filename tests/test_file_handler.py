import pytest
from unittest.mock import AsyncMock, patch, MagicMock, Mock
from file_handler.file_handler import _extract_from_zip, process_single_file, MAX_FILE_SIZE
from io import BytesIO
from typing import List, Tuple
from zipfile import ZipFile, ZIP_DEFLATED, BadZipFile
from aiogram.fsm.context import FSMContext

@pytest.mark.asyncio
async def test_extract_from_zip():
    zip_buffer = BytesIO()
    with ZipFile(zip_buffer, 'a', ZIP_DEFLATED) as zf:
        zf.writestr('test_script.py', 'print("Hello world from zip")')
        zf.writestr('notes.txt', 'Some documentation')
        zf.writestr('image.png', b'\x89PNG...')
    zip_buffer.seek(0)
    extracted_files = await _extract_from_zip(zip_buffer)

    assert len(extracted_files) == 2
    name, content = extracted_files[0]
    assert name == 'test_script.py'
    assert content == 'print("Hello world from zip")'
    extracted_name = [file[0] for file in extracted_files]
    assert 'image.png' not in extracted_name

@pytest.mark.asyncio
async def test_for_bad_files():
    zip_buffer = BytesIO()
    with ZipFile(zip_buffer, 'a') as zf:
        zf.writestr('image.jpg', b'fake_data')
    zip_buffer.seek(0)
    result = await _extract_from_zip(zip_buffer)
    assert result == []

@pytest.fixture
def state_mock():
    mock = AsyncMock()
    mock.get_data.return_value = {'selected_mode': 'Ревью Кода'}
    return mock


@pytest.mark.asyncio
@patch('handlers.file_handler._send_parts', new_callable=AsyncMock)
async def test_process_single_file_saves_context(mock_send, state_mock):
    code_processor = AsyncMock()
    code_processor.process.return_value = {'success': True, 'message': 'Ok'}
    context_manager = AsyncMock()
    message = AsyncMock()
    message.from_user.id = 123
    mock_splitter = MagicMock()
    mock_splitter.split_message.return_value = ['Ok']

    await process_single_file(
        bot=AsyncMock(),
        message=message,
        state=state_mock,
        code='print("1")',
        file_name='test.py',
        code_processor=code_processor,
        context_manager=context_manager,
        message_splitter=mock_splitter,
        feedback_logger=AsyncMock()
    )
    assert context_manager.save_context.called
    args, kwargs = context_manager.save_context.call_args
    assert kwargs.get('is_from_file') is True

@pytest.mark.asyncio
async def test_unicode_decode_error(state_mock):
    bot = AsyncMock()
    message = AsyncMock()
    bad_bytes = b'\xff\xfe\xfd' 
    code_processor = AsyncMock()
    context_manager = AsyncMock()
    
    await process_single_file(
        bot=bot,
        message=message,
        state=state_mock,
        code=bad_bytes,
        file_name='test.py',
        code_processor=code_processor,
        context_manager=context_manager,
        message_splitter=MagicMock(),
        feedback_logger=AsyncMock()
    )
    sent_messages = [call.args[0].lower() for call in message.answer.call_args_list]
    assert any("кодировк" in m or "прочитать" in m for m in sent_messages), \
        f"Бот проигнорировал ошибку и прислал: {sent_messages}"

@pytest.mark.asyncio
async def test_for_too_big_file():
    from services.code_processor import CodeProcessor
    processor = CodeProcessor()
    result = await processor.process(
        code='a' * (MAX_FILE_SIZE + 1),
        mode = 'Ревью Кода',
        user_id=123
    )
    assert result['success'] is False
    assert 'слишком длинный' in result['message']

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
    assert code_processor.process.called is False

@pytest.mark.asyncio
async def test_zip_bomb_prevention():
    zip_buffer = BytesIO()
    with ZipFile(zip_buffer, 'a') as zf:
        zf.writestr('bomb.py', 'a' * (MAX_FILE_SIZE * 2))
    zip_buffer.seek(0)

    result = await _extract_from_zip(zip_buffer)
    assert len(result) == 0 or len(result[0][1]) <= MAX_FILE_SIZE


@pytest.mark.asyncio
async def test_send_parts_success():
    from file_handler.file_handler import _send_parts
    message = AsyncMock()
    test_parts = ["print('hello')", "print('world')"]
    await _send_parts(message, test_parts)
    assert message.answer.call_count == 2
    args_first, _ = message.answer.call_args_list[0]
    assert "[Сообщение 1/2]" in args_first[0]
    assert "print('hello')" in args_first[0]
@pytest.mark.asyncio
async def test_send_parts_with_markdown_error():
    from file_handler.file_handler import _send_parts
    from aiogram.exceptions import TelegramBadRequest
    message = AsyncMock()
    message.answer.side_effect = [
        TelegramBadRequest(Mock(), "can't parse entities"), 
        AsyncMock(),
    ]
    await _send_parts(message, ["плохой * markdown"])
    assert message.answer.call_count == 2

@pytest.mark.asyncio
async def test_handle_bad_zip_file(state_mock):
    from bot import handle_document
    from zipfile import BadZipFile
    message = AsyncMock()
    message.document.file_name = 'corrupted.zip'
    message.document.file_size = 100
    status_mock = AsyncMock()
    message.answer.return_value = status_mock
    with patch('bot._extract_from_zip', side_effect=BadZipFile):
        with patch('aiogram.Bot.get_file', new_callable=AsyncMock), \
             patch('aiogram.Bot.download_file', new_callable=AsyncMock) as mock_dl:
            mock_dl.return_value.read = MagicMock(return_value=b"bad data")
            await handle_document(
                message, state_mock, 
                AsyncMock(), AsyncMock(), 
                MagicMock(), AsyncMock()
            )
    sent_texts = [call.args[0].lower() for call in status_mock.edit_text.call_args_list]
    assert any("не удалось" in m or "поврежден" in m for m in sent_texts), \
        f"Бот не вывел ошибку. Были сообщения: {sent_texts}"

@pytest.mark.asyncio
async def test_send_parts_empty():
    from file_handler.file_handler import _send_parts
    message = AsyncMock()
    result = await _send_parts(message, [])
    assert message.answer.call_count == 0
    assert result == []
@pytest.mark.asyncio
async def test_handle_zip_no_valid_files(state_mock):
    from bot import handle_document 
    message = AsyncMock()
    message.document.file_name = 'only_images.zip'
    message.document.file_size = 1024 
    status_mock = AsyncMock()
    message.answer.return_value = status_mock
    with patch('bot._extract_from_zip', new_callable=AsyncMock) as mock_extract:
        mock_extract.return_value = []
        with patch('aiogram.Bot.get_file', new_callable=AsyncMock) as mock_get_file:
            mock_get_file.return_value.file_path = "path"
            with patch('aiogram.Bot.download_file', new_callable=AsyncMock) as mock_dl:
                mock_dl.return_value.read = MagicMock(return_value=b"any_bytes")
                await handle_document(
                    message, state_mock, 
                    AsyncMock(), AsyncMock(), 
                    MagicMock(), MagicMock()
                )
    sent_texts = []
    if status_mock.edit_text.called:
        sent_texts.extend([call.args[0].lower() for call in status_mock.edit_text.call_args_list])
    if message.answer.called:
        sent_texts.extend([call.args[0].lower() for call in message.answer.call_args_list])
    assert any("не найдено" in m for m in sent_texts), \
        f"Ожидался текст 'не найдено', но пришло: {sent_texts}"

@pytest.mark.asyncio
async def test_handle_document_state_consistency(state_mock):
    from bot import handle_document, UserState  
    message = AsyncMock()
    message.document.file_name = 'test.py'
    message.document.file_size = 100
    status_mock = AsyncMock()
    status_mock.edit_text = AsyncMock()
    message.answer.return_value = status_mock
    code_processor = AsyncMock()
    code_processor.looks_like_code.return_value = True  
    code_processor.quick_summary.return_value = {  
        'success': True,
        'message': '🔎 Нашёл: 0 багов'
    }
    context_manager = AsyncMock()
    context_manager._detect_language.return_value = 'Python'
    with patch('aiogram.Bot.get_file', new_callable=AsyncMock) as mock_get_file:
        mock_get_file.return_value.file_path = "path"
        with patch('aiogram.Bot.download_file', new_callable=AsyncMock) as mock_dl:
            mock_file_data = MagicMock()
            mock_file_data.read.return_value = b"print('Hello World from test')"
            mock_dl.return_value = mock_file_data
            await handle_document(
                message, state_mock, 
                code_processor, context_manager, 
                MagicMock(), AsyncMock()
            )
    state_mock.set_state.assert_called_with(UserState.waiting_for_action)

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
    code_processor.process.assert_not_called()
    context_manager.save_context.assert_not_called()

@pytest.mark.asyncio
async def test_extract_from_zip_preserves_paths():
    from file_handler.file_handler import _extract_from_zip
    zip_buffer = BytesIO()
    with ZipFile(zip_buffer, 'a') as zf:
        zf.writestr('folder_a/main.py', 'code_a')
        zf.writestr('folder_b/main.py', 'code_b')
    zip_buffer.seek(0)
    result = await _extract_from_zip(zip_buffer)
    assert len(result) == 2
    names = [r[0] for r in result]
    assert 'folder_a/main.py' in names
    assert 'folder_b/main.py' in names

@pytest.mark.asyncio
async def test_handle_nested_zip_content(state_mock):
    from bot import handle_document
    from io import BytesIO
    from zipfile import ZipFile
    message = AsyncMock()
    message.document.file_name = 'nested_trap.zip'
    message.document.file_size = 5000
    status_mock = AsyncMock()
    status_mock.edit_text = AsyncMock()
    message.answer.return_value = status_mock
    outer_zip_buffer = BytesIO()
    with ZipFile(outer_zip_buffer, 'w') as outer_zf:
        outer_zf.writestr('valid.py', '''
            def hello():
                print("I am valid code")
                return True
            ''')
    outer_zip_data = outer_zip_buffer.getvalue()
    code_processor = AsyncMock()
    code_processor.looks_like_code.return_value = True  
    code_processor.quick_summary.return_value = {  
        'success': True,
        'message': '🔎 Нашёл: 0 багов'
    }
    context_manager = AsyncMock()
    context_manager._detect_language.return_value = 'Python'
    with patch('aiogram.Bot.get_file', new_callable=AsyncMock) as mock_get_file:
        mock_get_file.return_value.file_path = "path"
        with patch('aiogram.Bot.download_file', new_callable=AsyncMock) as mock_dl:
            mock_dl.return_value.read = MagicMock(return_value=outer_zip_data)
            await handle_document(
                message, state_mock, 
                code_processor, context_manager, 
                MagicMock(), AsyncMock()
            )
    assert code_processor.quick_summary.called, "code_processor.quick_summary не был вызван"
    args, kwargs = code_processor.quick_summary.call_args
    code_sent = kwargs.get('code', args[0] if args else '')
    assert "I am valid" in code_sent