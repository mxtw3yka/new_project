from aiogram import F, types, Bot, Router
from states import UserState
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
import os
from services.file_ingestion_service import FileIngestionService
from services.archive_ingestion_service import ArchiveIngestionService, MAX_FILE_SIZE, CODE_EXTENSIONS, ARCHIVE_EXTENSION
from services.code_processor import CodeProcessor
from context.context_manager import ContextManager
from utils.splitter import MessageSplitter
from utils.markdown import escape_markdown_outside_code_blocks
from feedback.log_feedback import FeedbackLogger
from aiogram.utils.chat_action import ChatActionSender
from aiogram.exceptions import TelegramBadRequest
from zipfile import BadZipFile
from logger import main_logger
from keyboard import quick_analysis_keyboard


router = Router()


@router.message(F.document, StateFilter(UserState.waiting_for_file))
async def handle_document(
    message: types.Message,
    state: FSMContext,
    code_processor: CodeProcessor,
    context_manager: ContextManager,
    bot: Bot
):  
    archive_ingestion = ArchiveIngestionService(code_processor, context_manager)
    file_ingestion = FileIngestionService(context_manager, code_processor)
    document = message.document
    if not document:
        return
    user_id = message.from_user.id
    file_name = document.file_name or 'unnamed'
    if document.file_size > MAX_FILE_SIZE:
        await message.answer('❌ Файл слишком большой (>10 MB)')
        await state.set_state(UserState.waiting_for_code)
        return
    ext = os.path.splitext(file_name)[1].lower()
    status = await message.answer(f'⏳ Загружаю файл: {file_name}')
    try:
        file_info = await bot.get_file(document.file_id)
        content = await bot.download_file(file_info.file_path)
        file_bytes = content.read()
        if ext in CODE_EXTENSIONS:
            await status.edit_text("⏳ Анализирую код...")
            async with ChatActionSender.typing(bot=bot, chat_id=message.chat.id):
                summary_result = await file_ingestion.process_single_file(
                    user_id=user_id,
                    file_name=file_name,
                    file_bytes=file_bytes
                )
                if not summary_result['ok']:
                    await status.edit_text(summary_result['message'])
                    await state.set_state(UserState.waiting_for_file)
                    return
                try:
                    await status.edit_text(f"✅ Код получен\n\n📊 Краткая сводка:\n{summary_result['summary_text']}", parse_mode="Markdown")
                except TelegramBadRequest:
                    await status.edit_text(
                        escape_markdown_outside_code_blocks(summary_result['summary_text']),
                        parse_mode="Markdown"
                    )
                await state.update_data(
                    archive_file=None,
                    archive_name=None,
                    archive_summaries=None,
                    active_file_name=None,
                    )
        elif ext in ARCHIVE_EXTENSION:
            async with ChatActionSender.typing(bot=bot,chat_id=message.chat.id):
                result = await archive_ingestion.process_archive(file_name, user_id, file_bytes)
                if not result["ok"]:
                    await status.edit_text(result['message'])
                    await state.set_state(UserState.waiting_for_code)
                    return
                await state.update_data(
                archive_file=result['files'],
                archive_name=file_name,
                archive_summaries=result['summaries'],
                archive_file_name=result['active_file_name']
                )
                await status.edit_text(
                    f"✅️ Архив обработан!\n\n📂 Активный файл: {result['active_file_name']}\n\n📊 Краткая сводка:\n{result['active_summary']}",
                    parse_mode='Markdown'
                )
        else:
            await status.edit_text('Неподдерживаемый формат файла')
            await state.set_state(UserState.waiting_for_file)
            return
        analysis_kb = quick_analysis_keyboard()
        msg = await message.answer(
            "📊 Выберите направление анализа: ",
            reply_markup=analysis_kb,
            parse_mode="Markdown"
        )
        await state.update_data(analysis_msg_id=msg.message_id)
        await state.set_state(UserState.waiting_for_action)

    except BadZipFile:
        await status.edit_text('❌ Файл поврежден или не является ZIP-архивом.')
        await state.set_state(UserState.waiting_for_code)
    except Exception:
        main_logger.error(f"Ошибка загрузки/обработки файла {file_name}", exc_info=True)
        await status.edit_text('⚠️ Не удалось обработать файл')
        await state.set_state(UserState.waiting_for_code)

@router.message(StateFilter(UserState.waiting_for_file), ~F.document)
async def handle_non_document_in_file_state(message: types.Message):
    await message.answer("Отправьте файл с кодом или архив.")