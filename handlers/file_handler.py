# file_handler.py
import os
import zipfile
import tarfile
from io import BytesIO
from typing import List, Tuple

from aiogram import types
from aiogram.exceptions import TelegramBadRequest
from aiogram.fsm.context import FSMContext

from logger import main_logger
from utils.markdown import escape_markdown_outside_code_blocks
from utils.splitter import MessageSplitter
from keyboard import create_feedback_keyboard, create_quick_actions_keyboard, kb as main_kb
import prompts
import asyncio

CODE_EXTENSIONS = {'.py', '.js', '.java', '.cpp', '.c', '.go', '.rs', '.php', '.rb', '.txt'}
MAX_FILE_SIZE = 10 * 1024 * 1024


async def _extract_from_zip(zip_content: BytesIO) -> List[Tuple[str, str]]:
    codes = []
    with zipfile.ZipFile(zip_content) as zf:
        for name in zf.namelist():
            if os.path.splitext(name)[1].lower() in CODE_EXTENSIONS:
                try:
                    content = zf.read(name).decode('utf-8')
                    codes.append((name, content))
                except:
                    continue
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
                    safe = f'*[Сообщение {i+1}/{len(parts)}]*\n' + safe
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
    main_logger.info(f'📄 Обработка файла: {file_name}, размер: {len(code)} символов, is_from_file=True')
    user_id = message.from_user.id
    data = await state.get_data()
    mode = data.get('selected_mode', 'Ревью Кода')

    await context_manager.save_context(user_id, code, mode)

    status_msg = await message.answer('⏳ Анализирую код...')

    try:
        main_logger.debug(f"Вызов code_processor.process с параметрами: mode={mode}, user_id={user_id}, is_from_file=True")
        result = await code_processor.process(code=code, mode=mode, user_id=user_id, is_from_file=True)

        await status_msg.delete()

        if not result['success']:
            await message.answer(f"❌ {result['message']}")
            return

        response = result['message']
        main_logger.info(f"Результат обработки: success={result.get('success')}, message_length={len(result.get('message', '')) if result.get('success') else 0}")
        if not result.get('success'):
            main_logger.warning(f"Ошибка при обработке файла {file_name}: {result.get('message')}")
        parts = message_splitter.split_message(response)
        sent_messages = await _send_parts(message, parts)

        if sent_messages:
            last = sent_messages[-1]
            kb = create_feedback_keyboard(last.message_id)
            if kb:
                await last.edit_reply_markup(reply_markup=kb)

        quick_kb = create_quick_actions_keyboard(mode)
        if quick_kb:
            await message.answer("🎯 *Что сделать дальше?*", parse_mode='Markdown', reply_markup=quick_kb)

        await message.answer('Выберите режим для следующего анализа:', reply_markup=main_kb)
        await state.set_state('waiting_for_mode')

    except Exception as e:
        main_logger.error(f"Ошибка обработки одиночного файла {file_name}", exc_info=True)
        await status_msg.edit_text("⚠️ Произошла ошибка при анализе файла")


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
        await message.answer('❌ В архиве не найдено поддерживаемых файлов с кодом.')
        return

    user_id = message.from_user.id
    data = await state.get_data()
    mode = data.get('selected_mode', 'Ревью Кода')

    file_list = '\n'.join([f"📄 {name} ({len(code)} симв.)" for name, code in files])
    status_msg = await message.answer(
        f'📦 Архив {archive_name}\nНайдено файлов: {len(files)}\n\n{file_list}\n\n⏳ Анализирую первый файл...'
    )

    first_name, first_code = files[0]
    await context_manager.save_context(user_id, first_code, mode)

    result = await code_processor.process(code=first_code, mode=mode, user_id=user_id, is_from_file=True)

    await status_msg.delete()

    if not result['success']:
        await message.answer(f"❌ Ошибка анализа {first_name}: {result['message']}")
        return

    header = f'**Анализ файла:** `{first_name}`\n\n'
    full_text = header + result['message']
    parts = message_splitter.split_message(full_text)
    sent_messages = await _send_parts(message, parts)

    if sent_messages:
        last = sent_messages[-1]
        kb = create_feedback_keyboard(last.message_id)
        if kb:
            await last.edit_reply_markup(reply_markup=kb)

    # Если файлов больше одного — предлагаем выбрать следующий
    if len(files) > 1:
        await message.answer(
            "📂 Выберите следующий файл для анализа (пока эта функция в разработке)",
            reply_markup=main_kb
        )

    quick_kb = create_quick_actions_keyboard(mode)
    if quick_kb:
        await message.answer("🎯 *Действия с текущим файлом*", parse_mode='Markdown', reply_markup=quick_kb)

    await message.answer("Выберите режим для следующего анализа:", reply_markup=main_kb)
    await state.set_state('waiting_for_mode')