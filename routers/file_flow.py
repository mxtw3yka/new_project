import os
from zipfile import BadZipFile

from aiogram import Bot, F, Router, types
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.utils.chat_action import ChatActionSender

from application.dto.archive_ingestion import ArchiveIngestionCommand
from application.dto.single_file_ingestion import FileIngestionCommand
from application.usecase.archive_ingestion_use_case import ArchiveIngestionUseCase
from application.usecase.file_ingestion_use_case import FileIngestionUseCase
from context.context_manager import ContextManager
from keyboard import quick_actions_keyboard, quick_analysis_keyboard
from logger import main_logger
from prompts import MODE_HEADERS
from services.archive_policy import (
    MAX_FILE_SIZE,
    SUPPORTED_ARCHIVE_EXTENSIONS,
    is_supported_single_file,
)
from services.code_processor import CodeProcessor
from states import UserState
from utils.markdown import escape_markdown_outside_code_blocks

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
) -> None:
    del code_processor, context_manager

    document = message.document
    if not document:
        return

    if message.from_user is None:
        await message.answer("❌ Не удалось определить пользователя")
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
        if not file_info.file_path:
            await status.edit_text("❌ Не удалось получить путь к файлу")
            await state.set_state(UserState.waiting_for_file)
            return

        content = await bot.download_file(file_info.file_path)
        if content is None:
            await status.edit_text("❌ Не удалось скачать файл")
            await state.set_state(UserState.waiting_for_file)
            return

        file_bytes = content.read()

        if is_supported_single_file(file_name):
            file_cmd = FileIngestionCommand(
                user_id=user_id,
                filename=file_name,
                file_bytes=file_bytes,
            )

            await status.edit_text("⏳ Анализирую файл...")

            async with ChatActionSender.typing(bot=bot, chat_id=message.chat.id):
                file_result = await file_ingestion_use_case.execute(file_cmd)

            if file_result.kind == "unsupported_file":
                await status.edit_text(
                    file_result.error_message or "❌ Неподдерживаемый формат файла."
                )
                await state.set_state(UserState.waiting_for_file)
                return

            if file_result.kind == "unsupported_file_content":
                await status.edit_text(
                    file_result.error_message or "❌ Файл не подходит для текстового анализа."
                )
                await state.set_state(UserState.waiting_for_file)
                return

            if file_result.kind == "decode_error":
                await status.edit_text(
                    file_result.error_message or "❌ Не удалось прочитать содержимое файла."
                )
                await state.set_state(UserState.waiting_for_file)
                return

            if file_result.kind == "empty_file":
                await status.edit_text(file_result.error_message or "❌ Файл пустой.")
                await state.set_state(UserState.waiting_for_file)
                return

            if file_result.kind == "short_file":
                await status.edit_text(
                    file_result.error_message or "❌ Файл слишком короткий для анализа."
                )
                await state.set_state(UserState.waiting_for_file)
                return

            if file_result.kind == "not_code":
                await status.edit_text(
                    file_result.error_message or "🤔 Файл не похож на технический контент."
                )
                await state.set_state(UserState.waiting_for_file)
                return

            if file_result.kind == "summary_error":
                await status.edit_text(
                    file_result.error_message
                    or "❌ Не удалось подготовить краткий обзор файла."
                )
                await state.set_state(UserState.waiting_for_file)
                return

            try:
                await status.edit_text(
                    f"✅ Файл получен\n\n📊 Краткая сводка:\n{file_result.summary_text}",
                    parse_mode="Markdown",
                )
            except TelegramBadRequest:
                await status.edit_text(
                    escape_markdown_outside_code_blocks(file_result.summary_text or ""),
                    parse_mode="Markdown",
                )

            await state.update_data(
                archive_file=None,
                archive_name=None,
                archive_summaries=None,
                active_file_name=None,
            )

            mode_key = file_result.mode or "code_review"
            text = MODE_HEADERS.get(mode_key, "👇 Что делаем дальше?")
            msg = await message.answer(
                text,
                reply_markup=quick_actions_keyboard(mode_key, show_defense_button=((file_result.detected_kind or 'code') == 'code')),
            )

            await state.update_data(
                analysis_msg_id=msg.message_id,
                selected_mode=mode_key,
                detected_kind=file_result.detected_kind or "code",
            )
            await state.set_state(UserState.waiting_for_action)
            return

        if ext in SUPPORTED_ARCHIVE_EXTENSIONS:
            archive_cmd = ArchiveIngestionCommand(
                file_name=file_name,
                user_id=user_id,
                file_bytes=file_bytes,
            )

            await status.edit_text("⏳ Анализирую архив...")

            async with ChatActionSender.typing(bot=bot, chat_id=message.chat.id):
                archive_result = await archive_ingestion_use_case.execute(archive_cmd)

            if archive_result.kind == "unsupported_archive":
                await status.edit_text(
                    archive_result.error_message or "Неподдерживаемый формат архивов"
                )
                await state.set_state(UserState.waiting_for_file)
                return

            if archive_result.kind == "empty_archive":
                await status.edit_text(
                    archive_result.error_message or "Архив пуст"
                )
                await state.set_state(UserState.waiting_for_file)
                return

            if archive_result.kind == "no_valid_code_files":
                await status.edit_text(
                    archive_result.error_message
                    or "В архиве не найдено подходящих технических файлов"
                )
                await state.set_state(UserState.waiting_for_file)
                return

            if archive_result.kind == "too_many_files":
                await status.edit_text(
                    archive_result.error_message
                    or "В архиве слишком много файлов."
                )
                await state.set_state(UserState.waiting_for_file)
                return

            if archive_result.kind == "too_many_accepted_files":
                await status.edit_text(
                    archive_result.error_message
                    or "После фильтрации осталось слишком много файлов для анализа."
                )
                await state.set_state(UserState.waiting_for_file)
                return

            if archive_result.kind == "archive_too_large":
                await status.edit_text(
                    archive_result.error_message
                    or "Суммарный объем текста в архиве слишком большой."
                )
                await state.set_state(UserState.waiting_for_file)
                return

            await state.update_data(
                archive_file=archive_result.files,
                archive_name=file_name,
                archive_summaries=archive_result.summaries,
                active_file_name=archive_result.active_file_name,
            )

            try:
                total_files = archive_result.file_count or 0
                summaries = archive_result.summaries or {}
                skipped_files = sum(1 for item in summaries.values() if item.get("is_skipped"))
                ready_files = total_files - skipped_files
                await status.edit_text((
                    "✅ Архив загружен\n\n"
                    f"📦 Архив: {file_name}\n"
                    f"📁 Найдено файлов: {total_files}\n"
                    f"✅ Подошло для разбора: {ready_files}\n"
                    f"⚪ Пропущено: {skipped_files}\n\n"
                    f"📂 Сейчас открыт: {archive_result.active_file_name}\n\n"
                    f"📊 Быстрая сводка:\n{archive_result.active_summary}"
                ),
                    parse_mode="Markdown",
                )
            except TelegramBadRequest:
                safe_text = escape_markdown_outside_code_blocks(
                    "✅ Архив загружен\n\n"
                    f"📦 Архив: {file_name}\n"
                    f"📁 Найдено файлов: {total_files}\n"
                    f"✅ Подошло для разбора: {ready_files}\n"
                    f"⚪ Пропущено: {skipped_files}\n\n"
                    f"📂 Сейчас открыт: {archive_result.active_file_name}\n\n"
                    f"📊 Быстрая сводка:\n{archive_result.active_summary}"
                )
                await status.edit_text(
                    safe_text,
                    parse_mode="Markdown",
                )

            msg = await message.answer(
                "🔎 Куда копнём дальше? ",
                reply_markup=quick_analysis_keyboard(),
                parse_mode="Markdown",
            )
            await state.update_data(analysis_msg_id=msg.message_id)
            await state.set_state(UserState.waiting_for_action)
            return

        await status.edit_text("Неподдерживаемый формат файла")
        await state.set_state(UserState.waiting_for_file)

    except BadZipFile:
        await status.edit_text("❌ Файл поврежден или не является ZIP-архивом.")
        await state.set_state(UserState.waiting_for_code)
    except Exception:
        main_logger.error(f"Ошибка загрузки/обработки файла {file_name}", exc_info=True)
        await status.edit_text("⚠️ Не удалось обработать файл")
        await state.set_state(UserState.waiting_for_code)


@router.message(StateFilter(UserState.waiting_for_file), ~F.document)
async def handle_non_document_in_file_state(message: types.Message) -> None:
    await message.answer("Отправьте файл с кодом или архив.")