from aiogram import Bot, Dispatcher, types, F
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, StateFilter
import asyncio
import os
from logger import main_logger, error_logger, request_logger
from keyboard import (
    main_menu,
    quick_analysis_keyboard,
    quick_actions_keyboard,
    cancel_inline_kb,
    feedback_kb,
    my_code_kb,
    get_mode_names,
    my_code_with_archive_kb
)
from config import config
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.redis import RedisStorage
from services.code_processor import CodeProcessor
from utils.markdown import escape_markdown_outside_code_blocks
from context.context_manager import ContextManager
from feedback.log_feedback import FeedbackLogger
import prompts
from utils.splitter import MessageSplitter
from file_handler.file_handler import (
    process_single_file,
    process_archive,
    _extract_from_rar,
    _extract_from_tar,
    _extract_from_zip,
    _send_parts,
    _load_and_analyze_file,
    CODE_EXTENSIONS,
    MAX_FILE_SIZE,
    switch_file_context_only
)
from io import BytesIO
from aiogram.types import BufferedInputFile
from services.exeptions import AppError, CodeValidationError
from services.analysis_service import AnalysisService
from zipfile import BadZipFile
import redis.asyncio as aioredis
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.utils.chat_action import ChatActionSender
from utils.download import (
    build_full_response_download_kb,
    store_full_response_download,
    handle_full_response_download_callback,
)
import re
import uuid
class UserState(StatesGroup):
    waiting_for_code = State()
    waiting_for_action = State()
    waiting_for_feedback = State()
    waiting_for_file = State()
def merge_inline_keyboards(*keyboards: InlineKeyboardMarkup | None) -> InlineKeyboardMarkup | None:
    rows = []
    for kb in keyboards:
        if not kb or not kb.inline_keyboard:
            continue
        rows.extend(kb.inline_keyboard)
    return InlineKeyboardMarkup(inline_keyboard=rows) if rows else None


def remove_feedback_buttons(
    markup: InlineKeyboardMarkup | None,
) -> InlineKeyboardMarkup | None:
    if not markup or not markup.inline_keyboard:
        return None

    filtered_rows = []

    for row in markup.inline_keyboard:
        filtered_row = [
            button for button in row
            if not (button.callback_data and button.callback_data.startswith("feedback_"))
        ]
        if filtered_row:
            filtered_rows.append(filtered_row)

    return InlineKeyboardMarkup(inline_keyboard=filtered_rows) if filtered_rows else None


def should_offer_full_response_download(mode_key: str, action_key: str, button_text: str) -> bool:
    downloadable_action_keys = {
        "add_comments",
        "detailed_comments",
        "documentation",
        "refactor",
        "fix_bugs",
        "rewrite",
        "generate_tests",
    }

    downloadable_mode_keys = {
        "commenting",
        "refactor",
        "code_generation",
    }

    if action_key in downloadable_action_keys:
        return True

    if mode_key in downloadable_mode_keys:
        return True

    return False


def escape_markdown_text(text: str) -> str:
    if not text:
        return ""
    return re.sub(r"([_*\[\]()`>#+\-=|{}.!])", r"\\\1", text)


def build_response_preview(text: str, max_len: int = 700, max_code_lines: int = 20) -> str:
    if not text:
        return "Превью недоступно."

    text = text.strip()
    code_block_re = re.compile(r"```(\w*)\n([\s\S]*?)\n```")
    match = code_block_re.search(text)

    if match:
        language = (match.group(1) or "").strip() or "text"
        code = match.group(2).strip()
    else:
        language = "text"
        code = text

    code_lines = code.splitlines()
    preview_lines = code_lines[:max_code_lines]
    preview_code = "\n".join(preview_lines)

    if len(code_lines) > max_code_lines:
        preview_code += "\n..."

    if len(preview_code) > max_len:
        preview_code = preview_code[:max_len].rstrip()
        last_break = max(preview_code.rfind("\n"), preview_code.rfind(" "))
        if last_break > max_len // 2:
            preview_code = preview_code[:last_break].rstrip()
        preview_code += "\n..."

    # Чтобы не сломать fenced block, если в коде вдруг встретятся ```
    preview_code = preview_code.replace("```", "``\u200b`")

    return f"```{language}\n{preview_code}\n```"


def get_extension_by_language(language: str | None) -> str:
    if not language:
        return "txt"

    mapping = {
        "python": "py",
        "py": "py",
        "javascript": "js",
        "js": "js",
        "typescript": "ts",
        "ts": "ts",
        "java": "java",
        "c": "c",
        "cpp": "cpp",
        "c++": "cpp",
        "csharp": "cs",
        "cs": "cs",
        "go": "go",
        "golang": "go",
        "rust": "rs",
        "php": "php",
        "ruby": "rb",
        "kotlin": "kt",
        "swift": "swift",
        "scala": "scala",
        "r": "r",
        "sql": "sql",
        "html": "html",
        "css": "css",
        "xml": "xml",
        "json": "json",
        "yaml": "yml",
        "yml": "yml",
        "bash": "sh",
        "shell": "sh",
        "sh": "sh",
    }

    return mapping.get(language.lower(), "txt")


def extract_pure_code_from_response(text: str) -> tuple[str | None, str | None]:
    match = re.fullmatch(r"\s*```(\w*)\n([\s\S]*?)\n```\s*", text.strip())
    if not match:
        return None, None

    language = (match.group(1) or "").strip() or None
    code = match.group(2)
    return language, code


async def deactivate_previous_response_markup(
    *,
    state: FSMContext,
    chat_id: int,
) -> None:
    data = await state.get_data()
    old_preview_message_id = data.get("last_preview_message_id")

    if old_preview_message_id:
        try:
            await bot.edit_message_reply_markup(
                chat_id=chat_id,
                message_id=old_preview_message_id,
                reply_markup=None,
            )
        except Exception:
            pass

    await state.update_data(
        active_response_id=None,
        last_preview_message_id=None,
    )


async def start_callback_status(
    c: types.CallbackQuery,
    state: FSMContext,
    text: str,
) -> types.Message:
    data = await state.get_data()
    last_download_message_id = data.get("last_download_message_id")

    if last_download_message_id and c.message.message_id < last_download_message_id:
        try:
            await c.message.edit_reply_markup(reply_markup=None)
        except Exception:
            pass
        return await c.message.answer(text, parse_mode="Markdown")

    return await c.message.edit_text(text, parse_mode="Markdown")

redis_url = f"redis://{config.redis_host}:{config.redis_port}/{config.redis_db}"
if config.redis_password:
    redis_url = f"redis://:{config.redis_password}@{config.redis_host}:{config.redis_port}/{config.redis_db}"

redis_client = aioredis.from_url(redis_url, decode_responses=True)
bot = Bot(token=config.token)
storage = RedisStorage.from_url(redis_url)
dp = Dispatcher(storage=storage)
code_processor = CodeProcessor(logger=main_logger, redis_client=redis_client)
context_manager = ContextManager(redis_client)
feedback_logger = FeedbackLogger()
message_splitter = MessageSplitter(max_len=4000)

dp['code_processor'] = code_processor
dp['context_manager'] = context_manager
dp['feedback_logger'] = feedback_logger
dp['message_splitter'] = message_splitter

@dp.update.outer_middleware()
async def services_middleware(handler, event, data):
    data['code_processor'] = code_processor
    data['context_manager'] = context_manager
    data['feedback_logger'] = feedback_logger
    data['message_splitter'] = message_splitter
    return await handler(event, data)

@dp.message(Command('start'))
async def cmd_start(message: types.Message, state: FSMContext, context_manager: ContextManager):
    main_logger.info(f'Пользователь {message.from_user.id} запустил бота')
    request_logger.info(f"Command: /start from user_id: {message.from_user.id}")
    user = message.from_user
    if user.last_name:
        username = f"{user.first_name} {user.last_name}"
    elif user.username:
        username = f"@{user.username}"
    else:
        username = user.first_name or "Коллега"
    data = await state.get_data()
    archive_file = data.get('archive_file')
    archive_name = data.get('archive_name')
    await state.clear()
    await state.set_state(UserState.waiting_for_code)
    if archive_file and archive_name:
        await state.update_data(
            archive_file=archive_file,
            archive_name=archive_name
        )
    context = await context_manager.get_context(message.from_user.id)
    has_context = context is not None and context.code is not None
    
    await message.answer(
        prompts.TEXTS['start'].format(username=username),
        reply_markup=main_menu(has_context=has_context),
        parse_mode="Markdown"
    )

@dp.callback_query(F.data == "help")
async def show_help_inline(c: types.CallbackQuery, context_manager: ContextManager):
    text = prompts.TEXTS['help']
    context = await context_manager.get_context(c.from_user.id)
    has_context = context is not None and context.code is not None
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🔙 Назад", callback_data="back_main")]
    ])
    try:
        await c.message.edit_text(text, parse_mode="Markdown", reply_markup=kb)
    except:
        await c.message.answer(text, parse_mode="Markdown", reply_markup=kb)
    await c.answer()

@dp.callback_query(F.data.startswith("mode:"))
async def process_mode_selection(c: types.CallbackQuery, state: FSMContext):
    _, mode_key = c.data.split(":", 1)
    mode_key = mode_key.strip()

    await deactivate_previous_response_markup(
        state=state,
        chat_id=c.from_user.id,
    )

    mode_data = None
    for key, data in prompts.MODES.items():
        if key.strip() == mode_key:
            mode_data = data
            break

    if not mode_data or 'title' not in mode_data:
        await c.answer('Режим не найден', show_alert=True)
        return

    mode_title = mode_data["title"].strip()
    await state.update_data(selected_mode=mode_key)
    await state.set_state(UserState.waiting_for_code)

    context = await context_manager.get_context(c.from_user.id)
    if context and context.code:
        await context_manager.save_context(
            c.from_user.id,
            context.code,
            mode_key,
            language=context.language,
            is_from_file=context.is_from_file
        )
        text = f"Выбран режим: {mode_title}\n\n📁 У вас уже есть сохранённый код.\nОтправьте новый или используйте существующий."
        kb = quick_actions_keyboard(mode_title)
    else:
        text = f"Выбран режим: {mode_title}\n\nТеперь пришлите код (текстом или файлом)"
        kb = cancel_inline_kb()

    data = await state.get_data()
    last_download_message_id = data.get("last_download_message_id")

    try:
        if last_download_message_id and c.message.message_id < last_download_message_id:
            try:
                await c.message.edit_reply_markup(reply_markup=None)
            except Exception:
                pass
            await c.message.answer(text, parse_mode="Markdown", reply_markup=kb)
        else:
            await c.message.edit_text(text, parse_mode="Markdown", reply_markup=kb)
    except Exception:
        await c.message.answer(text, parse_mode="Markdown", reply_markup=kb)

    await c.answer()

@dp.callback_query(F.data == "upload_file")
async def start_file_upload(c: types.CallbackQuery, state: FSMContext):
    await c.answer()
    await state.set_state(UserState.waiting_for_file)
    main_logger.info(f'Текущее состояние: {await state.get_state()}')
    text = (
        "📤 Пришлите файл с кодом или архив.\n\n"
        "Поддерживаемые форматы: .py .js .java .cpp .go .rs .txt .zip .tar.gz .rar\n"
        "Максимум 10 МБ"
    )
    try:
        await c.message.edit_text(text, reply_markup=cancel_inline_kb())
    except:
        await c.message.answer(text, reply_markup=cancel_inline_kb())

@dp.callback_query(F.data.in_(['back_main', 'cancel']))
async def back_or_cancel(c: types.CallbackQuery, state: FSMContext, context_manager: ContextManager):
    await c.answer()
    data = await state.get_data()

    await deactivate_previous_response_markup(
        state=state,
        chat_id=c.from_user.id,
    )

    archive_file = data.get('archive_file')
    archive_name = data.get('archive_name')
    last_download_message_id = data.get('last_download_message_id')

    await state.clear()
    await state.set_state(UserState.waiting_for_code)

    if archive_file and archive_name:
        await state.update_data(
            archive_file=archive_file,
            archive_name=archive_name,
            last_download_message_id=last_download_message_id,
        )
    elif last_download_message_id:
        await state.update_data(last_download_message_id=last_download_message_id)

    user = c.from_user
    username = f"{user.first_name} {user.last_name}" if user.last_name else (f"@{user.username}" if user.username else user.first_name or "Коллега")
    text = prompts.TEXTS['start'].format(username=username)
    context = await context_manager.get_context(c.from_user.id)
    has_context = context is not None and context.code is not None

    try:
        if last_download_message_id and c.message.message_id < last_download_message_id:
            try:
                await c.message.edit_reply_markup(reply_markup=None)
            except Exception:
                pass
            await c.message.answer(
                text,
                reply_markup=main_menu(has_context=has_context),
                parse_mode="Markdown"
            )
        else:
            await c.message.edit_text(
                text,
                reply_markup=main_menu(has_context=has_context),
                parse_mode="Markdown"
            )
    except TelegramBadRequest as e:
        if "message is not modified" not in str(e).lower():
            raise

@dp.callback_query(F.data == 'clear_code')
async def clear_code_cb(c: types.CallbackQuery, context_manager: ContextManager, state: FSMContext):
    data = await state.get_data()
    analysis_msg_id = data.get('analysis_msg_id')
    last_download_message_id = data.get('last_download_message_id')

    await context_manager.clear_context(c.from_user.id)
    await deactivate_previous_response_markup(
        state=state,
        chat_id=c.from_user.id,
    )

    if analysis_msg_id:
        try:
            await bot.delete_message(c.from_user.id, analysis_msg_id)
        except Exception:
            pass

    await state.clear()
    await state.set_state(UserState.waiting_for_code)
    if last_download_message_id:
        await state.update_data(last_download_message_id=last_download_message_id)

    await c.answer('✅ Контекст очищен!', show_alert=False)

    user = c.from_user
    username = f"{user.first_name} {user.last_name}" if user.last_name else (f"@{user.username}" if user.username else user.first_name or "Коллега")
    text = prompts.TEXTS['start'].format(username=username)

    try:
        if last_download_message_id and c.message.message_id < last_download_message_id:
            try:
                await c.message.edit_reply_markup(reply_markup=None)
            except Exception:
                pass
            await c.message.answer(text, reply_markup=main_menu(has_context=False), parse_mode="Markdown")
        else:
            await c.message.edit_text(text, reply_markup=main_menu(has_context=False), parse_mode="Markdown")
    except Exception:
        await c.message.answer(text, reply_markup=main_menu(has_context=False), parse_mode="Markdown")

@dp.callback_query(F.data == "my_code")
async def show_my_code(c: types.CallbackQuery, context_manager: ContextManager, state: FSMContext):
    context = await context_manager.get_context(c.from_user.id)
    if not context or not context.code:
        await c.answer("Нет сохранённого кода", show_alert=True)
        return
    mode_title = prompts.get_mode_title_by_key(context.mode)
    preview = context.code[:400] + "..." if len(context.code) > 400 else context.code
    text_parts = [
        "📁 Последний код",
        f"*Режим*: {mode_title}",
        f"*Язык*: {context.language}",
        f"*Длина*: {len(context.code)} симв.",
        f"*Сохранен*: {context.timestamp.strftime('%H:%M:%S')}"
    ]
    if context.is_from_file:
        source_file_name = context.metadata.get('source_file')
        if source_file_name:
            text_parts.append(f"Файл: {source_file_name}")
        else:
            text_parts.append('Тип: Из файла')
    escaped_preview = preview.replace('`', '\\`')
    text_parts.append(f"```\n{escaped_preview}\n```")
    
    text = "\n".join(text_parts)

    data = await state.get_data()
    archive_files = data.get('archive_file')
    archive_name = data.get('archive_name')

    if archive_files and archive_name:
        current_filename = context.metadata.get('source_file')
        reply_markup = my_code_with_archive_kb(
            current_filename=current_filename,
            archive_files=archive_files,
            archive_name=archive_name
        )
    else:
        reply_markup = my_code_kb()
    try:
        msg = await c.message.edit_text(text, parse_mode='Markdown', reply_markup=reply_markup)
    except TelegramBadRequest as e:
        main_logger.warning(f"Markdown error in show_my_code: {e}")
        safe_text = escape_markdown_outside_code_blocks(text)
        msg = await c.message.edit_text(safe_text, parse_mode='Markdown', reply_markup=reply_markup)
    
    await state.update_data(my_code_msg_id=msg.message_id)
    await c.answer()

@dp.message(F.document, StateFilter(UserState.waiting_for_file))
async def handle_document(
    message: types.Message,
    state: FSMContext,
    code_processor: CodeProcessor,
    context_manager: ContextManager,
    message_splitter: MessageSplitter,
    feedback_logger: FeedbackLogger
):
    document = message.document
    if not document:
        return

    file_name = document.file_name or 'unnamed'
    ext = os.path.splitext(file_name)[1].lower()

    if document.file_size > MAX_FILE_SIZE:
        await message.answer('❌ Файл слишком большой (>10 MB)')
        await state.set_state(UserState.waiting_for_code)
        return

    status = await message.answer(f'⏳ Загружаю файл: {file_name}')
    code = None
    files = []

    try:
        file_info = await bot.get_file(document.file_id)
        content = await bot.download_file(file_info.file_path)
        file_bytes = content.read()

        if ext in CODE_EXTENSIONS:
            try:
                code = file_bytes.decode('utf-8')
            except UnicodeDecodeError:
                await status.edit_text('❌ Не удалось прочитать файл. Используйте кодировку UTF-8.')
                await state.set_state(UserState.waiting_for_code)
                return

        elif ext == '.zip':
            files = await _extract_from_zip(BytesIO(file_bytes))
            if not files:
                await status.edit_text("❌ В архиве не найдено подходящих файлов.")
                await state.set_state(UserState.waiting_for_code)
                return
            file_name, code = files[0]

        elif ext in ('.tar', '.gz', '.tar.gz'):
            files = await _extract_from_tar(BytesIO(file_bytes), file_name)
            if not files:
                await status.edit_text("❌ В архиве не найдено подходящих файлов.")
                await state.set_state(UserState.waiting_for_code)
                return
            file_name, code = files[0]

        elif ext == '.rar':
            files = await _extract_from_rar(BytesIO(file_bytes))
            if not files:
                await status.edit_text("❌ В архиве не найдено подходящих файлов.")
                await state.set_state(UserState.waiting_for_code)
                return
            file_name, code = files[0]

        else:
            await status.edit_text('❌ Неподдерживаемый формат файла')
            await state.set_state(UserState.waiting_for_code)
            return

        if files:
            if not files:
                await status.edit_text('❌ В архиве не найдено подходящих файлов.')
                await state.set_state(UserState.waiting_for_code)
                return

            await process_archive(
                bot=bot,
                message=message,
                state=state,
                files=files,
                archive_name=file_name,
                code_processor=code_processor,
                context_manager=context_manager,
                message_splitter=message_splitter,
                feedback_logger=feedback_logger,
                user_id=message.from_user.id
            )
            await status.delete()
            return

        if not code or len(code) < 20:
            await status.edit_text('❌ Файл пустой или слишком маленький')
            await state.set_state(UserState.waiting_for_code)
            return

        if not code_processor.looks_like_code(code):
            await status.edit_text("🤔 Содержимое файла не похоже на программный код.")
            await state.set_state(UserState.waiting_for_code)
            return

        language = context_manager._detect_language(code)
        await context_manager.save_context(
            message.from_user.id,
            code,
            mode="code_review",
            language=language,
            is_from_file=True
        )

        await status.edit_text("⏳ Анализирую код...")
        async with ChatActionSender.typing(bot=bot, chat_id=message.chat.id):
            summary_result = await code_processor.quick_summary(
                code=code,
                language=language
            )
            if not summary_result['success']:
                await status.edit_text(f"❌ {summary_result['message']}")
                await state.set_state(UserState.waiting_for_code)
                return

            summary_text = summary_result['message']
            try:
                await status.edit_text(summary_text, parse_mode="Markdown")
            except TelegramBadRequest:
                await status.edit_text(
                    escape_markdown_outside_code_blocks(summary_text),
                    parse_mode="Markdown"
                )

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
    except Exception as e:
        main_logger.error(f"Ошибка загрузки/обработки файла {file_name}", exc_info=True)
        await status.edit_text('⚠️ Не удалось обработать файл')
        await state.set_state(UserState.waiting_for_code)

@dp.callback_query(F.data == 'choose_file_from_archive')
async def choose_file_from_archive(c: types.CallbackQuery, state: FSMContext):
    await c.answer()
    try:
        data = await state.get_data()
        files = data.get('archive_file')
        archive_name = data.get('archive_name')
        if not files:
            await c.message.answer('❌ Список файлов устарел. Пожалуйста, загрузите архив заново.')
            return

        keyboard = []
        for index, (name, content) in enumerate(files):
            button = InlineKeyboardButton(text=f"📄 {name}", callback_data=f"load_file_idx:{index}")
            keyboard.append([button])

        reply_markup = InlineKeyboardMarkup(inline_keyboard=keyboard)
        await c.message.edit_text(
            f"📦 *Файлы из архива:* `{archive_name}`\n\nВыберите файл для загрузки в контекст:",
            parse_mode="Markdown",
            reply_markup=reply_markup
        )
    except Exception as e:
        main_logger.error(f'Критическая ошибка: {e}', exc_info=True)
        await c.message.answer(f'Ошибка при загрузке: {e}')

@dp.callback_query(F.data.startswith('load_file_idx:'))
async def load_selected_file_callback(c: types.CallbackQuery, state: FSMContext, code_processor: CodeProcessor, message_splitter: MessageSplitter, feedback_logger: FeedbackLogger, context_manager: ContextManager):
    await c.answer()
    try:
        file_index = int(c.data.split(':')[1])
    except (ValueError, IndexError):
        await c.message.answer('❌ Неверный формат запроса.')
        return

    data = await state.get_data()
    files = data.get('archive_file')
    archive_name = data.get('archive_name')

    if not files or file_index < 0 or file_index >= len(files):
        await c.message.answer("❌ Файл не найден.")
        return

    selected_name, selected_code = files[file_index]
    await c.message.answer(f"✅ Загружен файл: `{selected_name}` в контекст.", parse_mode="Markdown")

    context_before_save = await context_manager.get_context(c.from_user.id)
    current_metadata = context_before_save.metadata if context_before_save else {}
    updated_metadata = {**current_metadata, 'source_file': selected_name}

    await _load_and_analyze_file(
        bot=bot,
        message=c.message,
        state=state,
        code_processor=code_processor,
        context_manager=context_manager,
        message_splitter=message_splitter,
        feedback_logger=feedback_logger,
        file_name=selected_name,
        code=selected_code,
        is_from_file=True,
        user_id=c.from_user.id
    )

@dp.callback_query(F.data.startswith('switch_file_idx:'))
async def switch_file_from_archive(
    c: types.CallbackQuery,
    state: FSMContext,
    context_manager: ContextManager
):
    await c.answer()
    try:
        file_index = int(c.data.split(':')[1])
    except (ValueError, IndexError):
        await c.message.answer('❌ Неверный формат запроса.')
        return

    data = await state.get_data()
    files = data.get('archive_file')
    archive_name = data.get('archive_name')

    if not files or file_index < 0 or file_index >= len(files):
        await c.message.answer("❌ Файл не найден.")
        return

    selected_name, selected_code = files[file_index]
    current_mode = data.get('selected_mode', 'code_review')
    mode_title = prompts.get_mode_title_by_key(current_mode)
    await context_manager.save_context(
        user_id=c.from_user.id,
        code=selected_code,
        mode=current_mode,
        language=context_manager._detect_language(selected_code),
        is_from_file=True,
        metadata={'source_file': selected_name}
    )
    
    preview = selected_code[:400] + "..." if len(selected_code) > 400 else selected_code
    text_parts = [
        "📁 Последний код",
        f"Режим: {mode_title}",
        f"Язык: {context_manager._detect_language(selected_code)}",
        f"Длина: {len(selected_code)} симв.",
        f"Файл: {selected_name}",
        f"```\n{preview}\n```"
    ]
    text = "\n".join(text_parts)

    reply_markup = my_code_with_archive_kb(
        current_filename=selected_name,
        archive_files=files,
        archive_name=archive_name
    )

    my_code_msg_id = data.get('my_code_msg_id')

    if my_code_msg_id:
        try:
            await bot.edit_message_text(
                chat_id=c.from_user.id,
                message_id=my_code_msg_id,
                text=text,
                parse_mode="Markdown",
                reply_markup=reply_markup
            )
            main_logger.info(f"[SWITCH_FILE] Updated 'My Code' message for user {c.from_user.id} to file {selected_name}")
        except TelegramBadRequest as e:
            if "message is not modified" not in str(e).lower():
                main_logger.warning(f"TelegramBadRequest: {e}")
    else:
        main_logger.warning(f"[SWITCH_FILE] 'my_code_msg_id' not found in state")

@dp.message(StateFilter(UserState.waiting_for_code))
async def handle_code_and_summary(
    message: types.Message,
    state: FSMContext,
    code_processor: CodeProcessor,
    context_manager: ContextManager
):
    analysis_service = AnalysisService(code_processor, context_manager)
    user_text = message.text
    user_id = message.from_user.id
    waiting_msg = await message.answer("⏳ Анализирую код...")
    if not user_text:
        await waiting_msg.edit_text('Отправьте текст, а не стикер/видео/фото')
        return
    async with ChatActionSender.typing(bot=bot, chat_id=message.chat.id):
        summary_result = await analysis_service.submit_text_code(user_text, user_id)
    if not summary_result['ok']:
        if summary_result['kind'] == 'invalid_input':
            await waiting_msg.edit_text(summary_result['message'])
            return
        elif summary_result['kind'] == 'short_input':
            await waiting_msg.edit_text(summary_result['message'])
            return
        elif summary_result['kind'] == 'command_input':
            await waiting_msg.edit_text(summary_result['message'])
            return
        elif summary_result['kind'] == 'summary_error':
            await waiting_msg.edit_text(summary_result["message"])
            return
        elif summary_result["kind"] == 'not_code':
            await waiting_msg.edit_text(summary_result["message"])
            return
        else:
            await waiting_msg.edit_text('Неизвестная ошибка')
            return

    try:
        await waiting_msg.edit_text(summary_result['summary_text'], parse_mode="Markdown")
    except TelegramBadRequest:
        await waiting_msg.edit_text(
            escape_markdown_outside_code_blocks(summary_result['summary_text']),
            parse_mode="Markdown"
        )

    msg = await message.answer(
        "📊 Выберите направление анализа: ",
        reply_markup=quick_analysis_keyboard()
    )
    await state.update_data(analysis_msg_id=msg.message_id)
    await state.set_state(UserState.waiting_for_action)

@dp.callback_query(F.data.startswith("analysis:"))
async def process_analysis_selection(
    c: types.CallbackQuery,
    state: FSMContext,
    context_manager: ContextManager
):
    _, mode_key = c.data.split(":", 1)
    mode_key = mode_key.strip()

    if mode_key == "back_main":
        await c.answer()
        data = await state.get_data()
        last_download_message_id = data.get("last_download_message_id")

        await state.clear()
        await state.set_state(UserState.waiting_for_code)

        if last_download_message_id:
            await state.update_data(last_download_message_id=last_download_message_id)

        user = c.from_user
        username = (
            f"{user.first_name} {user.last_name}"
            if user.last_name
            else (f"@{user.username}" if user.username else user.first_name or "Коллега")
        )

        text = prompts.TEXTS["start"].format(username=username)
        context = await context_manager.get_context(c.from_user.id)
        has_context = context is not None and context.code is not None

        try:
            if last_download_message_id and c.message.message_id < last_download_message_id:
                try:
                    await c.message.edit_reply_markup(reply_markup=None)
                except Exception:
                    pass
                await c.message.answer(
                    text,
                    reply_markup=main_menu(has_context=has_context),
                    parse_mode="Markdown"
                )
            else:
                await c.message.edit_text(
                    text,
                    reply_markup=main_menu(has_context=has_context),
                    parse_mode="Markdown"
                )
        except TelegramBadRequest:
            await c.message.answer(
                text,
                reply_markup=main_menu(has_context=has_context),
                parse_mode="Markdown"
            )
        return

    if mode_key not in prompts.MODES:
        await c.answer("Направление не найдено", show_alert=True)
        return

    await deactivate_previous_response_markup(
        state=state,
        chat_id=c.from_user.id,
    )

    context = await context_manager.get_context(c.from_user.id)
    if not context or not context.code:
        await c.answer("❌ Нет сохранённого кода. Сначала отправьте код.", show_alert=True)
        return

    await state.update_data(selected_mode=mode_key)

    await context_manager.save_context(
        c.from_user.id,
        context.code,
        mode_key,
        language=context.language,
        is_from_file=context.is_from_file
    )

    mode_title = prompts.get_mode_title_by_key(mode_key)
    text = (
        f"Выбрано направление: {mode_title}\n\n"
        "Теперь выберите быстрое действие."
    )
    kb = quick_actions_keyboard(mode_title)

    data = await state.get_data()
    last_download_message_id = data.get("last_download_message_id")

    try:
        if last_download_message_id and c.message.message_id < last_download_message_id:
            try:
                await c.message.edit_reply_markup(reply_markup=None)
            except Exception:
                pass
            await c.message.answer(
                text,
                parse_mode="Markdown",
                reply_markup=kb
            )
        else:
            await c.message.edit_text(
                text,
                parse_mode="Markdown",
                reply_markup=kb
            )
    except Exception:
        await c.message.answer(
            text,
            parse_mode="Markdown",
            reply_markup=kb
        )

    await c.answer()

@dp.callback_query(F.data.startswith("action:"))
async def process_quick_action(
    c: types.CallbackQuery,
    state: FSMContext,
    code_processor: CodeProcessor,
    context_manager: ContextManager
):
    _, action_key = c.data.split(":", 1)
    context = await context_manager.get_context(c.from_user.id)
    if not context or not context.code:
        await c.answer('Нет кода для анализа', show_alert=True)
        return

    await deactivate_previous_response_markup(
        state=state,
        chat_id=c.from_user.id,
    )

    await c.answer()
    status = await start_callback_status(c, state, "⏳ Выполняю...")
    mode_key = prompts.get_mode_by_action_key(action_key)

    async with ChatActionSender.typing(bot=bot, chat_id=c.message.chat.id):
        result = await code_processor.process(
            code=context.code,
            mode=mode_key,
            user_id=c.from_user.id,
            action_key=action_key,
            is_from_file=context.is_from_file
        )

    if not result['success']:
        await status.edit_text(f'Ошибка: {result["message"]}')
        return

    mode_data = prompts.get_mode_by_key_or_title(mode_key) or {}
    action_data = mode_data.get('actions', {}).get(action_key, {})
    button_text = action_data.get('button_text', action_key)
    mode_title = prompts.get_mode_title_by_key(mode_key)

    safe_mode = mode_title.replace('*', '').replace('_', '')
    safe_action = button_text.replace('*', '').replace('_', '')

    if should_offer_full_response_download(mode_key, action_key, button_text):
        pure_language, pure_code = extract_pure_code_from_response(result['message'])

        if pure_code is not None:
            ext = get_extension_by_language(pure_language or context.language)
            filename = f"{action_key}_response.{ext}"
            file_content = pure_code
        else:
            filename = f"{action_key}_response.md"
            file_content = result['message']

        request_id = uuid.uuid4().hex[:8]
        download_id = await store_full_response_download(
            state=state,
            request_id=request_id,
            filename=filename,
            content=file_content,
            mode_title=safe_mode,
            action_title=safe_action,
        )

        preview = build_response_preview(result["message"])

        safe_mode_md = escape_markdown_text(safe_mode)
        safe_action_md = escape_markdown_text(safe_action)

        preview_text = (
            f"✅ *Ответ готов*\n\n"
            f"*Режим:* {safe_mode_md}\n"
            f"*Действие:* {safe_action_md}\n\n"
            f"*Короткое превью:*\n"
            f"{preview}\n\n"
            f"Полную версию удобнее скачать файлом."
        )

        final_markup = merge_inline_keyboards(
            build_full_response_download_kb(download_id),
            feedback_kb(status.message_id),
        )

        try:
            await status.edit_text(
                preview_text,
                parse_mode="Markdown",
                reply_markup=final_markup,
            )
        except TelegramBadRequest:
            await status.edit_text(
                escape_markdown_outside_code_blocks(preview_text),
                parse_mode="Markdown",
                reply_markup=final_markup,
            )

        await state.update_data(
            last_preview_message_id=status.message_id,
            active_response_id=download_id,
        )

        actions_kb = quick_actions_keyboard(prompts.get_mode_title_by_key(mode_key))
        await c.message.answer(
            "Что дальше? ",
            reply_markup=actions_kb,
            parse_mode="Markdown"
        )
        return

    header = f"*Режим*: {safe_mode}\n*Действие*: {safe_action}\n\n"
    full_text = header + result['message']
    parts = message_splitter.split_message(full_text)
    last_msg = None

    for i, part in enumerate(parts):
        text_part = f"[Часть {i+1}/{len(parts)}]\n\n{part}" if len(parts) > 1 else part
        try:
            if i == 0:
                try:
                    sent = await status.edit_text(
                        text_part,
                        parse_mode="Markdown",
                    )
                except TelegramBadRequest:
                    sent = await status.edit_text(
                        escape_markdown_outside_code_blocks(text_part),
                        parse_mode="Markdown",
                    )
            else:
                try:
                    sent = await c.message.answer(
                        text_part,
                        parse_mode="Markdown",
                    )
                except TelegramBadRequest:
                    sent = await c.message.answer(
                        escape_markdown_outside_code_blocks(text_part),
                        parse_mode="Markdown",
                    )

            last_msg = sent
        except Exception:
            last_msg = await c.message.answer(
                escape_markdown_outside_code_blocks(text_part),
                parse_mode="Markdown",
            )

    if last_msg:
        try:
            await last_msg.edit_reply_markup(
                reply_markup=feedback_kb(last_msg.message_id)
            )
        except Exception:
            pass

    actions_kb = quick_actions_keyboard(prompts.get_mode_title_by_key(mode_key))
    await c.message.answer(
        "Что дальше? ",
        reply_markup=actions_kb,
        parse_mode="Markdown"
    )

@dp.callback_query(F.data.startswith("download_full_response:"))
async def download_full_response_handler(c: types.CallbackQuery, state: FSMContext):
    await handle_full_response_download_callback(c, state)


@dp.callback_query(F.data.startswith('feedback_'))
async def handle_feedback(
    callback: types.CallbackQuery,
    feedback_logger: FeedbackLogger,
    state: FSMContext
):
    rating = callback.data.replace('feedback_', '').split('_')[0]
    response_text = callback.message.text or callback.message.caption or ''
    await feedback_logger.log_feedback(
        user_id=callback.from_user.id,
        query='',
        response=response_text[:500],
        rating=rating
    )
    data = await state.get_data()
    quick_action_msg_id = data.get('quick_action_msg_id')

    new_markup = remove_feedback_buttons(callback.message.reply_markup)

    if rating == 'good':
        await callback.answer('Спасибо за 👍!')
        await callback.message.edit_reply_markup(reply_markup=new_markup)
    else:
        await callback.answer('Спасибо за обратную связь!')
        await callback.message.edit_reply_markup(reply_markup=new_markup)
        if quick_action_msg_id:
            try:
                await bot.delete_message(callback.from_user.id, quick_action_msg_id)
            except Exception:
                pass
        await callback.message.answer('Что можно улучшить? Напишите кратко:')
        await state.set_state(UserState.waiting_for_feedback)
        await state.update_data(quick_action_msg_id=None)

@dp.message(UserState.waiting_for_feedback)
async def handle_detailed_feedback(
    message: types.Message,
    state: FSMContext,
    feedback_logger: FeedbackLogger
):
    await feedback_logger.log_feedback(
        user_id=message.from_user.id,
        query="",
        response="",
        rating="bad_detailed",
        feedback_text=message.text
    )
    await message.answer(
        '✅ Спасибо за отзыв!',
        reply_markup=main_menu()
    )
    await state.clear()
    await state.set_state(UserState.waiting_for_code)

@dp.message()
async def handle_any_message(
    message: types.Message,
    state: FSMContext,
    code_processor: CodeProcessor,
    context_manager: ContextManager
):
    if not message.text:
        return

    user_text = message.text.strip()
    if not user_text or user_text.startswith('/'):
        return

    if len(user_text.strip()) > 20 and (' ' in user_text or '\n' in user_text):
        await state.set_state(UserState.waiting_for_code)
        await handle_code_and_summary(
            message, state, code_processor, context_manager, message_splitter
        )
    else:
        await message.answer(
            "Пожалуйста, отправьте код или выберите действие в меню.",
            reply_markup=main_menu()
        )
        await state.set_state(UserState.waiting_for_code)

@dp.errors()
async def error_handler(event: types.ErrorEvent):
    exception = event.exception
    message = event.update.message or (
        event.update.callback_query.message if event.update.callback_query else None
    )
    if not message:
        return

    if isinstance(exception, AppError):
        await message.answer(f'⚠️ {exception.message}')
    else:
        error_logger.critical(f"Критическая ошибка: {exception}", exc_info=True)
        await message.answer("❌ Произошла внутренняя ошибка.")

async def main():
    try:
        bot_info = await bot.get_me()
        main_logger.info(f'Бот {bot_info.username} запущен')
        await dp.start_polling(bot)
    except Exception as e:
        error_logger.critical(f'Критическая ошибка: {e}')
    finally:
        await bot.session.close()

if __name__ == '__main__':
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        main_logger.info('Бот остановлен')