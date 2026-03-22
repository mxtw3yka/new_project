from aiogram import F, types, Bot, Router
from states import UserState
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
import os
from services.code_processor import CodeProcessor
from context.context_manager import ContextManager
from utils.splitter import MessageSplitter
from utils.markdown import escape_markdown_outside_code_blocks
from feedback.log_feedback import FeedbackLogger
from aiogram.utils.chat_action import ChatActionSender
from aiogram.exceptions import TelegramBadRequest
from zipfile import BadZipFile
from logger import main_logger
from application.dto.single_file_ingestion import FileIngestionCommand
from application.usecase.file_ingestion_use_case import FileIngestionUseCase
from keyboard import quick_analysis_keyboard, quick_actions_keyboard
from prompts import MODE_HEADERS
from services.archive_policy import (
    MAX_FILE_SIZE,
    SUPPORTED_ARCHIVE_EXTENSIONS,
    is_supported_single_file,
)
from application.dto.archive_ingestion import ArchiveIngestionCommand
from application.usecase.archive_ingestion_use_case import ArchiveIngestionUseCase
router = Router()


@router.message(F.document, StateFilter(UserState.waiting_for_file))
async def handle_document(
    message: types.Message,
    state: FSMContext,
    code_processor: CodeProcessor,
    context_manager: ContextManager,
    bot: Bot,
    file_ingestion_use_case: FileIngestionUseCase,
    archive_ingestion_use_case: ArchiveIngestionUseCase,
):
    document = message.document
    if not document:
        return

    user_id = message.from_user.id
    file_name = document.file_name or "unnamed"

    if document.file_size and document.file_size > MAX_FILE_SIZE:
        await message.answer("❌ Файл слишком большой (>10 MB)")
        await state.set_state(UserState.waiting_for_code)
        return

    ext = os.path.splitext(file_name)[1].lower()
    status = await message.answer(f"⏳ Загружаю файл: {file_name}")

    try:
        file_info = await bot.get_file(document.file_id)
        content = await bot.download_file(file_info.file_path)
        file_bytes = content.read()

        if is_supported_single_file(file_name):
            cmd = FileIngestionCommand(
                user_id=user_id,
                filename=file_name,
                file_bytes=file_bytes,
            )

            await status.edit_text("⏳ Анализирую файл...")

            async with ChatActionSender.typing(bot=bot, chat_id=message.chat.id):
                result = await file_ingestion_use_case.execute(cmd)

            if result.kind == "unsupported_file":
                await status.edit_text(
                    result.error_message or "❌ Неподдерживаемый формат файла."
                )
                await state.set_state(UserState.waiting_for_file)
                return

            if result.kind == "unsupported_file_content":
                await status.edit_text(
                    result.error_message or "❌ Файл не подходит для текстового анализа."
                )
                await state.set_state(UserState.waiting_for_file)
                return

            if result.kind == "decode_error":
                await status.edit_text(
                    result.error_message or "❌ Не удалось прочитать содержимое файла."
                )
                await state.set_state(UserState.waiting_for_file)
                return

            if result.kind == "empty_file":
                await status.edit_text(
                    result.error_message or "❌ Файл пустой."
                )
                await state.set_state(UserState.waiting_for_file)
                return

            if result.kind == "short_file":
                await status.edit_text(
                    result.error_message or "❌ Файл слишком короткий для анализа."
                )
                await state.set_state(UserState.waiting_for_file)
                return

            if result.kind == "not_code":
                await status.edit_text(
                    result.error_message or "🤔 Файл не похож на технический контент."
                )
                await state.set_state(UserState.waiting_for_file)
                return

            if result.kind == "summary_error":
                await status.edit_text(
                    result.error_message or "❌ Не удалось подготовить краткий обзор файла."
                )
                await state.set_state(UserState.waiting_for_file)
                return

            try:
                await status.edit_text(
                    f"✅ Файл получен\n\n📊 Краткая сводка:\n{result.summary_text}",
                    parse_mode="Markdown",
                )
            except TelegramBadRequest:
                await status.edit_text(
                    escape_markdown_outside_code_blocks(result.summary_text or ""),
                    parse_mode="Markdown",
                )

            await state.update_data(
                archive_file=None,
                archive_name=None,
                archive_summaries=None,
                active_file_name=None,
            )

            mode_key = result.mode or "code_review"
            text = MODE_HEADERS.get(mode_key, "👇 Что делаем дальше?")
            msg = await message.answer(
                text,
                reply_markup=quick_actions_keyboard(mode_key),
            )

            await state.update_data(
                analysis_msg_id=msg.message_id,
                selected_mode=mode_key,
                detected_kind=result.detected_kind or "code",
            )
            await state.set_state(UserState.waiting_for_action)
            return

        elif ext in SUPPORTED_ARCHIVE_EXTENSIONS:
            cmd = ArchiveIngestionCommand(
                file_name=file_name,
                user_id=user_id,
                file_bytes=file_bytes,
            )

            await status.edit_text("⏳ Анализирую архив...")

            async with ChatActionSender.typing(bot=bot, chat_id=message.chat.id):
                result = await archive_ingestion_use_case.execute(cmd)

            if result.kind == "unsupported_archive":
                await status.edit_text(
                    result.error_message or "Неподдерживаемый формат архивов"
                )
                await state.set_state(UserState.waiting_for_file)
                return

            if result.kind == "empty_archive":
                await status.edit_text(
                    result.error_message or "Архив пуст"
                )
                await state.set_state(UserState.waiting_for_file)
                return

            if result.kind == "no_valid_code_files":
                await status.edit_text(
                    result.error_message or "В архиве не найдено подходящих технических файлов"
                )
                await state.set_state(UserState.waiting_for_file)
                return

            await state.update_data(
                archive_file=result.files,
                archive_name=file_name,
                archive_summaries=result.summaries,
                active_file_name=result.active_file_name,
            )

            try:
                await status.edit_text(
                    f"✅️ Архив обработан!\n\n📂 Активный файл: {result.active_file_name}\n\n📊 Краткая сводка:\n{result.active_summary}",
                    parse_mode="Markdown",
                )
            except TelegramBadRequest:
                safe_text = escape_markdown_outside_code_blocks(
                    f"✅️ Архив обработан!\n\n📂 Активный файл: {result.active_file_name}\n\n📊 Краткая сводка:\n{result.active_summary or ''}"
                )
                await status.edit_text(
                    safe_text,
                    parse_mode="Markdown",
                )

            msg = await message.answer(
                "📊 Выберите направление анализа: ",
                reply_markup=quick_analysis_keyboard(),
                parse_mode="Markdown",
            )
            await state.update_data(analysis_msg_id=msg.message_id)
            await state.set_state(UserState.waiting_for_action)
            return

        else:
            await status.edit_text("Неподдерживаемый формат файла")
            await state.set_state(UserState.waiting_for_file)
            return

    except BadZipFile:
        await status.edit_text("❌ Файл поврежден или не является ZIP-архивом.")
        await state.set_state(UserState.waiting_for_code)
    except Exception:
        main_logger.error(f"Ошибка загрузки/обработки файла {file_name}", exc_info=True)
        await status.edit_text("⚠️ Не удалось обработать файл")
        await state.set_state(UserState.waiting_for_code)

@router.message(StateFilter(UserState.waiting_for_file), ~F.document)
async def handle_non_document_in_file_state(message: types.Message):
    await message.answer("Отправьте файл с кодом или архив.")