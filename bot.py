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
    get_mode_names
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
from handlers.file_handler import (
    process_single_file,
    process_archive,
    _extract_from_rar,
    _extract_from_tar,
    _extract_from_zip,
    _send_parts,
    CODE_EXTENSIONS,
    MAX_FILE_SIZE
)
from io import BytesIO
from aiogram.types import BufferedInputFile
from services.exeptions import AppError, CodeValidationError
from zipfile import BadZipFile
import redis.asyncio as aioredis
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.utils.chat_action import ChatActionSender
class UserState(StatesGroup):
    waiting_for_code = State()      
    waiting_for_action = State()    
    waiting_for_feedback = State()  
    waiting_for_file = State()      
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
    await state.clear()
    await state.set_state(UserState.waiting_for_code)
    context = await context_manager.get_context(message.from_user.id)
    has_context = context is not None and context.code is not None
    await message.answer(
        prompts.TEXTS['start'].format(username=username), 
        reply_markup=main_menu(has_context=has_context), 
        parse_mode='Markdown'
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

@dp.callback_query(F.data.startswith("mode:") | F.data.startswith("analysis:"))
async def process_mode_selection(c: types.CallbackQuery, state: FSMContext):
    prefix, mode_key = c.data.split(":", 1)
    mode_key = mode_key.strip()
    mode_data = None
    for key, data in prompts.MODES.items():
        if key.strip() == mode_key:
            mode_data = data
            break
    if not mode_data or 'title' not in mode_data:
        await c.answer('Режим не найден', show_alert=True)
        return
    mode_title = mode_data["title"].strip()
    await state.update_data(selected_mode=mode_title)
    await state.set_state(UserState.waiting_for_code)
    context = await context_manager.get_context(c.from_user.id)
    if context and context.code:
        await context_manager.save_context(
            c.from_user.id,
            context.code,
            mode_title,
            language=context.language,
            is_from_file=context.is_from_file
        )
        text = f"Выбран режим: {mode_title}\n\n📁 У вас уже есть сохранённый код.\nОтправьте новый или используйте существующий."
        kb = quick_actions_keyboard(mode_title)
    else:
        text = f"Выбран режим: {mode_title}\n\nТеперь пришлите код (текстом или файлом)"
        kb = cancel_inline_kb()

    try:
        await c.message.edit_text(text, parse_mode='Markdown', reply_markup=kb)
    except:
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
    await state.clear()
    await state.set_state(UserState.waiting_for_code)
    
    user = c.from_user
    username = f"{user.first_name} {user.last_name}" if user.last_name else (f"@{user.username}" if user.username else user.first_name or "Коллега")
    text = prompts.TEXTS['start'].format(username=username)
    context = await context_manager.get_context(c.from_user.id)
    has_context = context is not None and context.code is not None
    try:
        await c.message.edit_text(text, reply_markup=main_menu(has_context=has_context), parse_mode='Markdown')
    except TelegramBadRequest as e:
        if "message is not modified" not in str(e).lower():
            raise

@dp.callback_query(F.data == 'clear_code')
async def clear_code_cb(c: types.CallbackQuery, context_manager: ContextManager, state: FSMContext):
    await context_manager.clear_context(c.from_user.id)
    data = await state.get_data()
    analysis_msg_id = data.get('analysis_msg_id')
    if analysis_msg_id:
        try:
            await bot.delete_message(c.from_user.id, analysis_msg_id)
        except:
            pass
    await state.clear()
    await state.set_state(UserState.waiting_for_code)
    await c.answer('✅ Контекст очищен!', show_alert=False)
    user = c.from_user
    username = f"{user.first_name} {user.last_name}" if user.last_name else (f"@{user.username}" if user.username else user.first_name or "Коллега")
    text = prompts.TEXTS['start'].format(username=username)
    await c.message.edit_text(text, reply_markup=main_menu(has_context=False), parse_mode='Markdown')

@dp.callback_query(F.data == "my_code")
async def show_my_code(c: types.CallbackQuery, context_manager: ContextManager):
    context = await context_manager.get_context(c.from_user.id)
    if not context or not context.code:
        await c.answer("Нет сохранённого кода", show_alert=True)
        return
    preview = context.code[:400] + "..." if len(context.code) > 400 else context.code
    text = (
        f"📁 *Последний код*\n"
        f"**Режим**: *{context.mode}*\n"
        f"**Язык**: *{context.language}*\n"
        f"**Длина**: *{len(context.code)}* симв.\n"
        f"**Сохранен**: *{context.timestamp.strftime('%H:%M:%S')}*\n"
        f"```\n{preview}\n```"
    )
    await c.message.edit_text(text, parse_mode='Markdown', reply_markup=my_code_kb())
    await c.answer()

@dp.message(Command('get_code'))
async def cmd_get_code(message: types.Message, context_manager: ContextManager):
    context = await context_manager.get_context(message.from_user.id)
    if not context or not context.code:
        await message.answer('❌ Нет сохраненного кода для скачивания. Сначала отправьте код.')
        return
    try:
        ext_map = {
            'python': 'py', 'javascript': 'js', 'java': 'java',
            'cpp': 'cpp', 'c/c++': 'cpp', 'php': 'php',
            'html': 'html', 'css': 'css', 'go': 'go', 'rust': 'rs'
        }
        file_ext = ext_map.get(context.language.lower(), 'txt')
        filename = f'source_code_{message.from_user.id}-{int(context.timestamp.timestamp())}.{file_ext}'
        file_bytes = context.code.encode('utf-8')
        input_file = BufferedInputFile(file_bytes, filename=filename)
        await message.answer_document(
            document=input_file, 
            caption=f'📁 Ваш код\nРежим: {context.mode}\nЯзык: {context.language}', 
            parse_mode='Markdown'
        )
    except Exception as e:
        error_logger.error(f"Ошибка при отправке файла пользователю {message.from_user.id}: {e}")
        await message.answer('⚠️ Ошибка при формировании файла.')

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
            mode="🔍 Ревью Кода",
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
            "📊 Выберите направление анализа:",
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

@dp.message(StateFilter(UserState.waiting_for_code))
async def handle_code_and_summary(
    message: types.Message,
    state: FSMContext,
    code_processor: CodeProcessor,
    context_manager: ContextManager,
    message_splitter: MessageSplitter,
):
    user_text = message.text.strip() if message.text else None
    if not user_text or user_text.startswith('/') or len(user_text) < 20:
        return
    if not code_processor.looks_like_code(user_text):
        await message.answer(
            "🤔 Это не похоже на программный код.\n\n"
            "Я понимаю код, который содержит:\n"
            "• def / function / class / public void\n"
            "• переменные, циклы, условия\n"
            "• операторы = += -> : // и т.п.\n\n",
            reply_markup=main_menu()
        )
        return
    language = context_manager._detect_language(user_text)
    await context_manager.save_context(
        message.from_user.id,
        user_text,
        mode="🔍 Ревью Кода",
        language=language
    )
    waiting_msg = await message.answer("⏳ Анализирую код...")
    async with ChatActionSender.typing(bot=bot, chat_id=message.chat.id):
        summary_result = await code_processor.quick_summary(
            code=user_text,
            language=language 
        )
    if not summary_result['success']:
        await waiting_msg.edit_text(f"❌ {summary_result['message']}")
        return
    summary_text = summary_result['message']
    try:
        await waiting_msg.edit_text(summary_text, parse_mode="Markdown")
    except TelegramBadRequest:
        await waiting_msg.edit_text(
            escape_markdown_outside_code_blocks(summary_text),
            parse_mode="Markdown"
        )
    analysis_kb = quick_analysis_keyboard()
    msg = await message.answer(
        "📊 Выберите направление анализа:",
        reply_markup=analysis_kb,
        parse_mode="Markdown"
    )
    await state.update_data(analysis_msg_id=msg.message_id)
    await state.set_state(UserState.waiting_for_action)

@dp.callback_query(F.data.startswith("analysis:"))
async def process_analysis_selection(
    c: types.CallbackQuery,
    state: FSMContext,
    code_processor: CodeProcessor,
    context_manager: ContextManager
):
    _, action_key = c.data.split(":", 1)
    if action_key == "back_main":
        await c.answer()
        await state.clear()
        await state.set_state(UserState.waiting_for_code)
        user = c.from_user
        username = f"{user.first_name} {user.last_name}" if user.last_name else (f"@{user.username}" if user.username else user.first_name or "Коллега")
        text = prompts.TEXTS['start'].format(username=username)
        context = await context_manager.get_context(c.from_user.id)
        has_context = context is not None and context.code is not None
        try:
            await c.message.edit_text(text, reply_markup=main_menu(has_context=has_context), parse_mode='Markdown')
        except TelegramBadRequest:
            await c.message.answer(text, reply_markup=main_menu(has_context=has_context), parse_mode='Markdown')
        return
    context = await context_manager.get_context(c.from_user.id)
    if not context or not context.code:
        await c.answer('❌ Нет сохранённого кода. Сначала отправьте код.', show_alert=True)
        return
    await c.answer()
    status = await c.message.edit_text("⏳ Выполняю анализ... ")
    mode_title = prompts.get_mode_title_by_key(action_key) if action_key in prompts.MODES else action_key
    async with ChatActionSender.typing(bot=bot, chat_id=c.message.chat.id):
        result = await code_processor.process(
            code=context.code,
            mode=mode_title,
            user_id=c.from_user.id,
            action_key=None,
            is_from_file=context.is_from_file
        )
    if result['success']:
        full_text = f"*Направление:* {mode_title}\n\n{result['message']}"
        parts = message_splitter.split_message(full_text)
        for i, part in enumerate(parts):
            text_part = f"*[Часть {i+1}/{len(parts)}]*\n\n{part}" if len(parts) > 1 else part
            if i == 0:
                try:
                    await status.edit_text(text_part, parse_mode="Markdown")
                except TelegramBadRequest:
                    await status.edit_text(
                        escape_markdown_outside_code_blocks(text_part),
                        parse_mode="Markdown"
                    )
            else:
                await c.message.answer(text_part, parse_mode="Markdown")
        actions_kb = quick_actions_keyboard(mode_title)
        await c.message.answer(
            "Что ещё разобрать в этом направлении? ",
            reply_markup=actions_kb,
            parse_mode="Markdown"
        )
    else:
        await status.edit_text(f'Ошибка: {result["message"]}', reply_markup=main_menu(has_context=True))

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
    await c.answer()
    status = await c.message.edit_text("⏳ Выполняю...")
    mode_title = prompts.get_mode_by_action_key(action_key)
    async with ChatActionSender.typing(bot=bot, chat_id=c.message.chat.id):
        result = await code_processor.process(
            code=context.code,
            mode=mode_title,
            user_id=c.from_user.id,
            action_key=action_key,
            is_from_file=context.is_from_file
        )
    if result['success']:
        mode_data = prompts.get_mode_by_key_or_title(mode_title)
        action_data = mode_data.get('actions', {}).get(action_key, {})
        button_text = action_data.get('button_text', action_key)
        header = f"*Режим:* {mode_title}\n*Действие:* {button_text}\n\n"
        full_text = header + result['message']
        parts = message_splitter.split_message(full_text)
        last_msg = None
        for i, part in enumerate(parts):
            text_part = f"*[Часть {i+1}/{len(parts)}]*\n\n{part}" if len(parts) > 1 else part
            try:
                if i == 0:
                    try:
                        sent = await status.edit_text(text_part, parse_mode="Markdown")
                    except TelegramBadRequest:
                        sent = await status.edit_text(
                            escape_markdown_outside_code_blocks(text_part), 
                            parse_mode="Markdown"
                        )
                else:
                    try:
                        sent = await c.message.answer(text_part, parse_mode="Markdown")
                    except:
                        sent = await c.message.answer(
                            escape_markdown_outside_code_blocks(text_part),
                            parse_mode="Markdown"
                        )
                last_msg = sent
            except Exception:
                last_msg = await c.message.answer(
                    escape_markdown_outside_code_blocks(text_part), 
                    parse_mode="Markdown"
                )
        if last_msg:
            try:
                await last_msg.edit_reply_markup(reply_markup=feedback_kb(last_msg.message_id))
            except:
                pass
        actions_kb = quick_actions_keyboard(mode_title)
        await c.message.answer(
            "Что дальше?",
            reply_markup=actions_kb,
            parse_mode="Markdown"
        )
    else:
        await status.edit_text(f'Ошибка: {result["message"]}')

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
    if rating == 'good':
        await callback.answer('Спасибо за 👍!')
        await callback.message.edit_reply_markup(reply_markup=None)
    else:
        await callback.answer('Спасибо за обратную связь!')
        await callback.message.edit_reply_markup(reply_markup=None)
        if quick_action_msg_id:
            try:
                await bot.delete_message(callback.from_user.id, quick_action_msg_id)
            except:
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
        await state.update_data(selected_mode='🔍 Ревью Кода')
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