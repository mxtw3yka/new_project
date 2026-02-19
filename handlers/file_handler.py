import os
import zipfile
import tarfile
from io import BytesIO
from typing import List, Tuple
from zipfile import BadZipFile
from aiogram import types
from aiogram.exceptions import TelegramBadRequest
from aiogram.fsm.context import FSMContext

from logger import main_logger
from utils.markdown import escape_markdown_outside_code_blocks
from utils.splitter import MessageSplitter
from keyboard import create_feedback_keyboard, create_quick_actions_keyboard, kb as main_kb
import prompts
import asyncio
from services.exeptions import CodeValidationError

CODE_EXTENSIONS = {'.py', '.js', '.java', '.cpp', '.c', '.go', '.rs', '.php', '.rb', '.txt'}
MAX_FILE_SIZE = 10 * 1024 * 1024


async def _extract_from_zip(zip_content: BytesIO) -> List[Tuple[str, str]]:
    codes = []
    try:
        with zipfile.ZipFile(zip_content) as zf:
            for name in zf.namelist():
                if not any(name.endswith(ext) for ext in CODE_EXTENSIONS):
                    continue
                with zf.open(name) as f:
                    content_bytes = f.read(MAX_FILE_SIZE + 1)
                    if len(content_bytes) > MAX_FILE_SIZE:
                        continue
                    content = content_bytes.decode('utf-8', errors='ignore')
                    codes.append((name, content))
    except BadZipFile:
        raise
    return codes


async def _extract_from_tar(tar_content: BytesIO, filename: str) -> List[Tuple[str, str]]:
    codes = []
    mode = 'r:gz' if filename.lower().endswith('.gz') else 'r'
    with tarfile.open(fileobj=tar_content, mode=mode) as tar:
        for member in tar.getmembers():
            if member.isfile() and os.path.splitext(member.name)[1].lower() in CODE_EXTENSIONS:
                f = tar.extractfile(member)
                if f:
                    try:
                        content = f.read().decode('utf-8')
                        codes.append((member.name, content))
                    except:
                        continue
    return codes


async def _extract_from_rar(rar_content: BytesIO) -> List[Tuple[str, str]]:
    try:
        import rarfile
    except ImportError:
        main_logger.error('rarfile не установлен → RAR не поддерживается')
        return []
    codes = []
    with rarfile.RarFile(rar_content) as rf:
        for name in rf.namelist():
            if os.path.splitext(name)[1].lower() in CODE_EXTENSIONS:
                try:
                    content = rf.read(name).decode('utf-8')
                    codes.append((name, content))
                except:
                    continue
    return codes


async def _send_parts(target: types.Message, parts: List[str]) -> List[types.Message]:
    sent_messages = []
    for i, part in enumerate(parts):
        if len(parts) > 1:
            part = f'*[Сообщение {i+1}/{len(parts)}]*\n' + part
        try:
            sent = await target.answer(part, parse_mode='Markdown')
            sent_messages.append(sent)
        except TelegramBadRequest as e:
            if 'parse entities' in str(e).lower():
                safe = escape_markdown_outside_code_blocks(part)
                if len(parts) > 1:
                    # Убеждаемся, что префикс не дублируется при ошибке парсинга
                    safe = safe if safe.startswith('*[Сообщение') else f'*[Сообщение {i+1}/{len(parts)}]*\n' + safe
                sent = await target.answer(safe, parse_mode='Markdown')
                sent_messages.append(sent)
            else:
                raise
    return sent_messages


async def process_single_file(
    bot,
    message: types.Message,
    state: FSMContext,
    code: str,
    file_name: str,
    code_processor,
    context_manager,
    message_splitter: MessageSplitter,
    feedback_logger
):
    main_logger.info(f'📄 Обработка файла: {file_name}, user: {message.from_user.id}')
    user_id = message.from_user.id
    data = await state.get_data()
    mode = data.get('selected_mode', 'Ревью Кода')
    try:
        if isinstance(code, bytes):
            code_text = code.decode('utf-8')
        else:
            code_text = code
    except UnicodeDecodeError:
        await message.answer("❌ Ошибка: Не удалось прочитать файл в кодировке UTF-8.")
        return
    await context_manager.save_context(user_id, code, mode, is_from_file=True)
    status_msg = await message.answer('⏳ Анализирую код файла...')
    # Исправлено: получаем словарь и проверяем успех
    result = await code_processor.process(
        code=code,
        mode=mode,
        user_id=user_id,
        is_from_file=True
    )
    
    await status_msg.delete()

    if not result.get('success'):
        await message.answer(f"❌ Ошибка анализа файла: {result.get('message', 'Неизвестная ошибка')}")
        return

    header = f'**Анализ файла:** `{file_name}`\n\n'
    full_text = header + result['message']
    
    parts = message_splitter.split_message(full_text)
    sent_messages = await _send_parts(message, parts)
    
    if sent_messages:
        last = sent_messages[-1]
        fb_kb = create_feedback_keyboard(last.message_id)
        if fb_kb:
            last.edit_reply_markup(reply_markup=fb_kb)

    quick_kb = create_quick_actions_keyboard(mode)
    if quick_kb:
        await message.answer("🎯 *Что сделать дальше?*", parse_mode='Markdown', reply_markup=quick_kb)
    
    await message.answer('Выберите режим для следующего анализа:', reply_markup=main_kb)
    await state.set_state('waiting_for_mode')


async def process_archive(
    bot,
    message: types.Message,
    state: FSMContext,
    files: List[Tuple[str, str]],
    archive_name: str,
    code_processor,
    context_manager,
    message_splitter: MessageSplitter,
    feedback_logger
):
    if not files:
        raise CodeValidationError('В архиве не найдено поддерживаемых файлов с кодом')

    user_id = message.from_user.id
    data = await state.get_data()
    mode = data.get('selected_mode', 'Ревью Кода')

    # Ограничиваем список файлов в сообщении, если их слишком много
    display_files = files[:10]
    file_list = '\n'.join([f"📄 {name} ({len(code)} симв.)" for name, code in display_files])
    if len(files) > 10:
        file_list += f"\n... и еще {len(files) - 10} файлов"

    status_msg = await message.answer(
        f'📦 Архив: `{archive_name}`\nНайдено подходящих файлов: {len(files)}\n\n{file_list}\n\n⏳ Анализирую первый файл...'
    )

    first_name, first_code = files[0]
    await context_manager.save_context(user_id, first_code, mode, is_from_file=True)

    result = await code_processor.process(code=first_code, mode=mode, user_id=user_id, is_from_file=True)

    await status_msg.delete()

    if not result.get('success'):
        await message.answer(f"❌ Ошибка анализа первого файла ({first_name}): {result.get('message')}")
    else:
        header = f'**Анализ файла из архива:** `{first_name}`\n\n'
        full_text = header + result['message']
        parts = message_splitter.split_message(full_text)
        sent_messages = await _send_parts(message, parts)

        if sent_messages:
            last = sent_messages[-1]
            fb_kb = create_feedback_keyboard(last.message_id)
            if fb_kb:
                await last.edit_reply_markup(reply_markup=fb_kb)

    if len(files) > 1:
        await message.answer(
            "📂 В архиве есть другие файлы. Вы можете отправить их по одному или выбрать новый режим.",
            reply_markup=main_kb
        )

    quick_kb = create_quick_actions_keyboard(mode)
    if quick_kb:
        await message.answer("🎯 *Действия с текущим файлом*", parse_mode='Markdown', reply_markup=quick_kb)

    await message.answer("Выберите режим для следующего анализа:", reply_markup=main_kb)
    await state.set_state('waiting_for_mode')