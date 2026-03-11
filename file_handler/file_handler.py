import os
import zipfile
import tarfile
import tempfile
from io import BytesIO
from typing import List, Tuple
from zipfile import BadZipFile
from aiogram import types
from aiogram.exceptions import TelegramBadRequest
from aiogram.fsm.context import FSMContext
from logger import main_logger
from utils.markdown import escape_markdown_outside_code_blocks
from utils.splitter import MessageSplitter
from keyboard import feedback_kb, quick_actions_keyboard, main_menu as main_kb
import prompts
import asyncio
from services.exeptions import CodeValidationError, RarNotSupportedError
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.utils.chat_action import ChatActionSender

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
        raise RarNotSupportedError(
            'RAR не поддерживается: библиотека rarfile не установлена. '
            'Установите: pip install rarfile (и UnRAR в PATH). Или отправьте архив в формате ZIP.'
        )

    rar_content.seek(0)
    temp_path = None
    codes = []
    try:
        with tempfile.NamedTemporaryFile(suffix='.rar', delete=False) as tmp:
            tmp.write(rar_content.read())
            temp_path = tmp.name
            main_logger.debug(f'Временный RAR создан: {temp_path}')

        with rarfile.RarFile(temp_path) as rf:
            for name in rf.namelist():
                if os.path.splitext(name)[1].lower() in CODE_EXTENSIONS:
                    try:
                        content = rf.read(name).decode('utf-8')
                        codes.append((name, content))
                    except UnicodeDecodeError:
                        try:
                            content = rf.read(name).decode('cp1251')
                            codes.append((name, content))
                        except Exception as e:
                            main_logger.warning(f'⚠️ Не удалось декодировать {name}: {e}')
                            continue
                    except Exception as e:
                        main_logger.warning(f'⚠️ Ошибка чтения файла {name}: {e}')
                        continue
    except Exception as e:
        main_logger.error(f'❌ Ошибка открытия RAR архива: {e}')
        return []
    finally:
        if temp_path and os.path.exists(temp_path):
            try:
                os.remove(temp_path)
                main_logger.debug(f'Временный файл удален: {temp_path}')
            except Exception as e:
                main_logger.warning(f'⚠️ Не удалось удалить временный файл: {e}')
    return codes

async def _send_parts(target: types.Message, parts: List[str]) -> List[types.Message]:
    sent_messages = []
    for i, part in enumerate(parts):
        header = ''
        if len(parts) > 1:
            header = f'[Сообщение {i+1}/{len(parts)}]\n'
        raw_text = header + part
        try:
            sent = await target.answer(raw_text, parse_mode='Markdown')
            sent_messages.append(sent)
        except TelegramBadRequest as e:
            if 'parse entities' in str(e).lower():
                safe_text = escape_markdown_outside_code_blocks(raw_text)
                sent = await target.answer(safe_text, parse_mode='Markdown')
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
    feedback_logger,
    status: types.Message = None
):
    main_logger.info(f'📄 Обработка файла: {file_name}, user: {message.from_user.id}')
    user_id = message.from_user.id
    data = await state.get_data()
    mode_key = data.get('selected_mode', 'code_review')

    if mode_key in ['Ревью Кода', 'Оптимизация', 'Объяснить код', 'Добавление комментариев']:
        mode_key = prompts.get_mode_key_by_title(mode_key)

    mode_title = prompts.get_mode_title_by_key(mode_key)
    await state.update_data(selected_mode=mode_key)

    try:
        if isinstance(code, bytes):
            code_text = code.decode('utf-8')
        else:
            code_text = code
    except UnicodeDecodeError:
        await message.answer("❌ Ошибка: Не удалось прочитать файл в кодировке UTF-8.")
        return

    await context_manager.save_context(
        user_id,
        code_text,
        mode_key,
        is_from_file=True,
        metadata={'source_file': file_name}
    )

    result = await code_processor.process(
        code=code_text,
        mode=mode_key,
        user_id=user_id,
        is_from_file=True,
        action_key=None
    )

    if not result.get('success'):
        await message.answer(f"❌ Ошибка анализа файла: {result.get('message', 'Неизвестная ошибка')}")
        return

    header = f"*Режим:* {mode_title}\n**Анализ файла:** `{file_name}`\n\n"
    full_text = header + result['message']
    parts = message_splitter.split_message(full_text)
    sent_messages = await _send_parts(message, parts)

    if sent_messages:
        last = sent_messages[-1]
        fb_kb = feedback_kb(last.message_id)
        if fb_kb:
            try:
                await bot.edit_message_reply_markup(
                    chat_id=last.chat.id,
                    message_id=last.message_id,
                    reply_markup=fb_kb
                )
            except TelegramBadRequest:
                pass

    quick_kb = quick_actions_keyboard(mode_title)
    if quick_kb:
        await message.answer("🎯 *Что сделать дальше?* ", parse_mode='Markdown', reply_markup=quick_kb)

    from bot import UserState
    await state.set_state(UserState.waiting_for_action)

async def process_archive(
    bot,
    message: types.Message,
    state: FSMContext,
    files: List[Tuple[str, str]],
    archive_name: str,
    code_processor,
    context_manager,
    message_splitter: MessageSplitter,
    feedback_logger,
    user_id: int
):
    if not files:
        raise CodeValidationError('В архиве не найдено поддерживаемых файлов с кодом')

    await state.update_data(
        archive_file=files[:20],
        archive_name=archive_name,
        archive_summaries={}
    )

    status_msg = await message.answer(f'📦 Обрабатываю архив: `{archive_name}`\nФайлов: {len(files)}\n\nВыполняю суммаризацию...', parse_mode='Markdown')

    data = await state.get_data()
    mode_key = data.get('selected_mode', 'code_review')

    if mode_key in ['Ревью Кода', 'Оптимизация', 'Объяснить код', 'Добавление комментариев']:
        mode_key = prompts.get_mode_key_by_title(mode_key)

    summaries = {}
    for idx, (name, code) in enumerate(files):
        await status_msg.edit_text(
            f'📦 Обрабатываю архив: `{archive_name}`\n'
            f'Файл {idx+1}/{len(files)}: `{name}`\n\n'
            f'Выполняю суммаризацию...', parse_mode='Markdown'
        )

        language = context_manager._detect_language(code)
        summary_result = await code_processor.quick_summary(code=code, language=language)

        if summary_result['success']:
            summaries[name] = {
                'summary': summary_result['message'],
                'language': language,
                'code_len': len(code)
            }
        else:
            summaries[name] = {
                'summary': f'⚠️ Не удалось проанализировать: {summary_result.get("message", "Ошибка")}',
                'language': language,
                'code_len': len(code)
            }

        await asyncio.sleep(0.3)

    await state.update_data(archive_summaries=summaries)

    first_name, first_code = files[0]
    await context_manager.save_context(
        user_id=user_id,
        code=first_code,
        mode=mode_key,
        language=summaries[first_name]['language'],
        is_from_file=True,
        metadata={'source_file': first_name}
    )

    summary_text = summaries[first_name]['summary']
    await status_msg.edit_text(
        f'✅ Архив обработан!\n\n'
        f'📁 Активный файл: `{first_name}`\n'
        f'📊 Суммаризация:\n\n{summary_text}',
        parse_mode='Markdown'
    )

    mode_title = prompts.get_mode_title_by_key(mode_key)
    analysis_kb = quick_actions_keyboard(mode_title)
    await message.answer(
        "📊 Выберите направление анализа: ",
        reply_markup=analysis_kb,
        parse_mode="Markdown"
    )

    from bot import UserState
    await state.set_state(UserState.waiting_for_action)

async def _load_and_analyze_file(
    bot,
    message: types.Message,
    code_processor,
    state: FSMContext,
    context_manager,
    message_splitter,
    feedback_logger,
    file_name: str,
    code: str,
    is_from_file: bool,
    user_id: int
):
    data = await state.get_data()
    mode_key = data.get('selected_mode', 'code_review')

    if mode_key in ['Ревью Кода', 'Оптимизация', 'Объяснить код', 'Добавление комментариев']:
        mode_key = prompts.get_mode_key_by_title(mode_key)

    mode_title = prompts.get_mode_title_by_key(mode_key)

    main_logger.info(f"[LOAD & ANALYZE] user={user_id} | file={file_name} | mode={mode_key} | code_len={len(code)}")

    await context_manager.save_context(
        user_id, code, mode_key, is_from_file=is_from_file, metadata={'source_file': file_name}
    )

    saved = await context_manager.get_context(user_id)
    if saved:
        main_logger.info(f"[SAVE OK] user={user_id} | saved_mode={saved.mode!r} | saved_len={len(saved.code)}")
    else:
        main_logger.error(f"[SAVE FAILED] user={user_id}")

    status = await message.answer(f'Анализирую файл: `{file_name}`...')

    async with ChatActionSender.typing(bot=bot, chat_id=message.chat.id):
        summary_result = await code_processor.quick_summary(
            code=code,
            language=context_manager._detect_language(code)
        )
        if not summary_result['success']:
            await status.edit_text(f"❌ {summary_result['message']}")
            await state.set_state(UserState.waiting_for_code)
            return

        summary_text = summary_result['message']
        parts = message_splitter.split_message(summary_text)

        for i, part in enumerate(parts):
            text_part = f"*[Часть {i+1}/{len(parts)}]*\n\n{part}" if len(parts) > 1 else part
            try:
                if i == 0:
                    await status.edit_text(text_part, parse_mode='Markdown')
                else:
                    await message.answer(text_part, parse_mode='Markdown')
            except TelegramBadRequest:
                safe_text = escape_markdown_outside_code_blocks(text_part)
                if i == 0:
                    await status.edit_text(safe_text, parse_mode='Markdown')
                else:
                    await message.answer(safe_text, parse_mode='Markdown')

    analysis_kb = quick_actions_keyboard(mode_title)
    msg = await message.answer(
        "📊 Выберите направление анализа:  ",
        reply_markup=analysis_kb,
        parse_mode="Markdown"
    )

    from bot import UserState
    await state.update_data(analysis_msg_id=msg.message_id)
    await state.set_state(UserState.waiting_for_action)

async def switch_file_context_only(
    bot,
    message: types.Message,
    state: FSMContext,
    file_name: str,
    file_code: str,
    file_summary: str,
    language: str,
    context_manager,
    user_id: int
):
    data = await state.get_data()
    current_mode = data.get('selected_mode', 'code_review')

    await context_manager.save_context(
        user_id=user_id,
        code=file_code,
        mode=current_mode,
        language=language,
        is_from_file=True,
        metadata={'source_file': file_name}
    )

    main_logger.info(f"[SWITCH_CONTEXT] user={user_id} | file={file_name} | mode={current_mode} | code_len={len(file_code)}")

    return file_summary