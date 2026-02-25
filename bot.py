from aiogram import Bot, Dispatcher, types, F
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, StateFilter
import asyncio
import os
from logger import main_logger, error_logger, request_logger
from keyboard import kb, create_quick_actions_keyboard, create_feedback_keyboard, get_mode_names, upload_kb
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

class UserState(StatesGroup):
    waiting_for_mode = State()
    waiting_for_code = State()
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
async def cmd_start(message: types.Message, state: FSMContext):
    main_logger.info(f'Пользователь {message.from_user.id} запустил бота')
    request_logger.info(f"Command: /start from user_id: {message.from_user.id}")
    await state.set_state(UserState.waiting_for_mode)
    await message.answer(prompts.TEXTS['start'], reply_markup=kb, parse_mode='Markdown')

@dp.message(Command('cancel'), StateFilter('*'))
async def cancel_handler(message: types.Message, state: FSMContext):
    current_state = await state.get_state()
    if current_state is None:
        return
    await state.clear()
    await message.answer("🚫 Действие отменено. Возвращаемся в начало.")
    await state.set_state('waiting_for_mode')

@dp.message(Command('help'))
async def cmd_help(message: types.Message, state: FSMContext):
    await message.answer(prompts.TEXTS['help'], parse_mode='Markdown')

@dp.message(Command('last'))
async def cmd_last(message: types.Message, context_manager: ContextManager):
    context = await context_manager.get_context(message.from_user.id)
    if context:
        code_preview = context.code[:500] + '...' if len(context.code) > 500 else context.code
        await message.answer(
            f"📁 *Последний сохраненный код:*\n"
            f"**Режим:** {context.mode}\n"
            f"**Язык:** {context.language}\n"
            f"**Длина:** {len(context.code)} символов\n"
            f"**Сохранен:** {context.timestamp.strftime('%H:%M:%S')}\n\n"
            f"```{context.language}\n{code_preview}\n```",
            parse_mode='Markdown'
        )
    else:
        await message.answer('❌ Нет сохраненного кода. Сначала отправьте код.')

@dp.message(Command('clear'))
async def cmd_clear(message: types.Message, context_manager: ContextManager, state: FSMContext):
    await context_manager.clear_context(message.from_user.id)
    await state.clear()
    await message.answer('✅ Контекст очищен. Начинаем заново.', reply_markup=kb)
    await state.set_state(UserState.waiting_for_mode)

@dp.message(F.text.in_(['📁 Мой код']))
async def show_my_code(message: types.Message, context_manager: ContextManager, state: FSMContext):
    await cmd_last(message, context_manager)

@dp.message(F.text.in_(['⚙️ Настройки', '❓ Помощь']))
async def show_help_or_settings(message: types.Message):
    if message.text == '❓ Помощь':
        await cmd_help(message, None)
    else:
        await message.answer("⚙️ *Настройки*\n\nНастройки будут доступны в следующей версии.", parse_mode='Markdown')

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
        await message.answer_document(document=input_file, caption=f'📁 *Ваш код*\nРежим: {context.mode}\nЯзык: {context.language}', parse_mode='Markdown')
    except Exception as e:
        error_logger.error(f"Ошибка при отправке файла пользователю {message.from_user.id}: {e}")
        await message.answer('⚠️ Ошибка при формировании файла.')

@dp.message(F.text.in_(['📎 Загрузить файл']))
async def upload_button(message: types.Message, state: FSMContext):
    await state.set_state('waiting_for_file')
    await message.answer(
        "📤 Пришлите файл с кодом или архив.\n\n"
        "Поддерживаемые форматы: .py .js .java .cpp .go .rs .txt .zip .tar.gz\n"
        "Максимум 10 МБ",
        reply_markup=types.ReplyKeyboardRemove()
    )

@dp.message(F.document, StateFilter('waiting_for_file'))
async def handle_document(message: types.Message, state: FSMContext, code_processor, context_manager, message_splitter, feedback_logger):
    document = message.document
    if not document: return

    file_name = document.file_name or 'unnamed'
    ext = os.path.splitext(file_name)[1].lower()

    if document.file_size > MAX_FILE_SIZE:
        await message.answer('❌ Файл слишком большой (>10 MB)')
        await state.set_state('waiting_for_mode')
        return
    
    status = await message.answer('⏳ Загружаю файл...')
    try:
        file_info = await bot.get_file(document.file_id)
        content = await bot.download_file(file_info.file_path)
        file_bytes = content.read()
        
        if ext in CODE_EXTENSIONS:
            try:
                code = file_bytes.decode('utf-8')
                await process_single_file(bot, message, state, code, file_name, code_processor, context_manager, message_splitter, feedback_logger)
            except UnicodeDecodeError:
                await status.edit_text('❌ Не удалось прочитать файл. Используйте кодировку UTF-8.')
                return
        elif ext == '.zip':
            try:
                files = await _extract_from_zip(BytesIO(file_bytes))
                if not files:
                    await status.edit_text("❌ В архиве не найдено подходящих файлов.")
                    return
                await process_archive(bot, message, state, files, file_name, code_processor, context_manager, message_splitter, feedback_logger)
            except BadZipFile:
                await status.edit_text('❌ Файл поврежден или не является ZIP-архивом.')
                return
                
        elif ext in ('.tar', '.gz', '.tar.gz'):
            files = await _extract_from_tar(BytesIO(file_bytes), file_name)
            await process_archive(bot, message, state, files, file_name, code_processor, context_manager, message_splitter, feedback_logger)
        elif ext == '.rar':
            files = await _extract_from_rar(BytesIO(file_bytes))
            await process_archive(bot, message, state, files, file_name, code_processor, context_manager, message_splitter, feedback_logger)
        else:
            await status.edit_text('❌ Неподдерживаемый формат файла')
        
        await status.delete()
    except Exception as e:
        main_logger.error(f"Ошибка загрузки/обработки файла {file_name}", exc_info=True)
        await status.edit_text('⚠️ Не удалось обработать файл')
    finally:
        await state.set_state('waiting_for_mode')

@dp.message(F.text.in_(get_mode_names()))
async def handle_mode_selection(message: types.Message, state: FSMContext, context_manager: ContextManager):
    mode_title = message.text
    user_id = message.from_user.id
    await state.update_data(selected_mode=mode_title)
    await state.set_state(UserState.waiting_for_code)

    context = await context_manager.get_context(user_id)
    if context:
        await context_manager.save_context(user_id, context.code, mode_title, is_from_file=context.is_from_file, language=context.language)
        keyboard = create_quick_actions_keyboard(mode_title)
        await message.answer(
            f"Выбран режим: *{mode_title}*\n\n📁 У вас есть сохраненный код.\nВыберите действие или отправьте новый:",
            parse_mode='Markdown', reply_markup=keyboard or types.ReplyKeyboardRemove()
        )
    else:
        await message.answer(f'Выбран режим: *{mode_title}*\n\nТеперь отправьте ваш код для анализа', parse_mode='Markdown', reply_markup=upload_kb)

@dp.message(StateFilter(UserState.waiting_for_code))
async def generate_message(
    message: types.Message,
    state: FSMContext,
    code_processor: CodeProcessor,
    context_manager: ContextManager,
    message_splitter: MessageSplitter,
):
    user_text = message.text.strip()
    if not user_text or user_text.startswith('/'):
        return

    data = await state.get_data()
    selected_mode = data.get('selected_mode', 'Ревью Кода')

    if not selected_mode:
        await message.answer('❌ Не выбран режим. Выберите из меню.', reply_markup=kb)
        await state.set_state(UserState.waiting_for_mode)
        return

    if not code_processor.looks_like_code(user_text):
        await message.answer(
            "🤔 Это не похоже на программный код.\n\n"
            "Я понимаю код, который содержит:\n"
            "• def / function / class / public void\n"
            "• переменные, циклы, условия\n"
            "• операторы = += -> : // и т.п.\n\n",
            reply_markup=kb
        )
        await state.set_state(UserState.waiting_for_mode)
        return

    try:
        language = context_manager._detect_language(user_text)
        await context_manager.save_context(
            message.from_user.id,
            user_text,
            selected_mode,
            language=language
        )

        waiting_msg = await message.answer("⏳ Анализирую код...")

        result = await code_processor.process(
            code=user_text,
            mode=selected_mode,
            user_id=message.from_user.id,
            is_from_file=False
        )

        await waiting_msg.delete()

        if not result['success']:
            await message.answer(f"❌ {result['message']}")
            return

        # отправка разбитого ответа
        parts = message_splitter.split_message(result['message'])
        sent_messages = []

        for i, part in enumerate(parts):
            text = part
            if len(parts) > 1:
                text = f"*[Часть {i+1}/{len(parts)}]*\n\n{text}"

            try:
                sent = await message.answer(text, parse_mode="Markdown")
            except TelegramBadRequest:
                sent = await message.answer(
                    escape_markdown_outside_code_blocks(text),
                    parse_mode="Markdown"
                )
            sent_messages.append(sent)

        if sent_messages:
            last_msg = sent_messages[-1]
            fb_kb = create_feedback_keyboard(last_msg.message_id)
            if fb_kb:
                await last_msg.edit_reply_markup(reply_markup=fb_kb)

        quick_kb = create_quick_actions_keyboard(selected_mode)
        if quick_kb:
            await message.answer(
                "🎯 *Что сделать дальше?*",
                parse_mode="Markdown",
                reply_markup=quick_kb
            )

    except Exception as e:
        error_logger.error(f"Ошибка в generate_message: {e}", exc_info=True)
        await message.answer("⚠️ Что-то пошло не так при обработке...")

    finally:
        await state.set_state(UserState.waiting_for_mode)
        await message.answer("Выберите режим для следующего анализа:", reply_markup=kb)

@dp.callback_query(F.data.startswith('quick_'))
async def handle_quick_action(callback: types.CallbackQuery, state: FSMContext, code_processor: CodeProcessor, context_manager: ContextManager, feedback_logger: FeedbackLogger):
    user_id = callback.from_user.id
    action_key = callback.data.replace('quick_', '')
    context = await context_manager.get_context(user_id)
    
    if not context:
        await callback.answer('❌ Контекст устарел.', show_alert=True)
        return

    mode_data = prompts.get_mode_by_key_or_title(context.mode)
    action_data = mode_data.get('actions', {}).get(action_key)
    if not action_data: return

    await callback.answer('⏳ Обрабатываю...')
    processing_msg = await callback.message.answer('⏳ Выполняю действие...')

    try:
        result = await code_processor.process(
            code=context.code, mode=f"{context.mode} ({action_key})", 
            user_id=user_id, action_key=action_key, is_from_file=context.is_from_file
        )

        try: await processing_msg.delete()
        except: pass

        if result['success']:
            header = f"**Режим:** {context.mode}\n**Действие:** {action_data.get('button_text')}\n\n"
            full_text = header + result['message']
            message_parts = message_splitter.split_message(full_text)

            sent_messages = []
            for i, part in enumerate(message_parts):
                if len(message_parts) > 1:
                    part = f'*[Сообщение {i+1}/{len(message_parts)}]*\n' + part
                try:
                    sent = await callback.message.answer(part, parse_mode='Markdown')
                except TelegramBadRequest:
                    sent = await callback.message.answer(escape_markdown_outside_code_blocks(part), parse_mode='Markdown')
                sent_messages.append(sent)

            if sent_messages:
                kb_fb = create_feedback_keyboard(sent_messages[-1].message_id)
                if kb_fb: await sent_messages[-1].edit_reply_markup(reply_markup=kb_fb)

            await feedback_logger.log_feedback(user_id, context.code[:200], result['message'][:200], "quick_action")
        else:
            await callback.message.answer(f"❌ Ошибка: {result['message']}")
    except Exception as e:
        error_logger.error(f"Quick action error: {e}")
        await callback.message.answer('⚠️ Ошибка при выполнении действия.')

@dp.callback_query(F.data.startswith('feedback_'))
async def handle_feedback(callback: types.CallbackQuery, feedback_logger: FeedbackLogger, state: FSMContext):
    rating = callback.data.replace('feedback_', '')
    response_text = callback.message.text or callback.message.caption or ''
    await feedback_logger.log_feedback(user_id=callback.from_user.id, query='', response=response_text[:500], rating=rating)
    
    if rating == 'good':
        await callback.answer('Спасибо за 👍!')
        await callback.message.edit_reply_markup(reply_markup=None)
    else:
        await callback.answer('Спасибо!')
        await callback.message.answer('Что можно улучшить? Напишите кратко:')
        await state.set_state(UserState.waiting_for_feedback)
        await state.update_data(feedback_message_id=callback.message.message_id)

@dp.message(UserState.waiting_for_feedback)
async def handle_detalied_feedback(message: types.Message, state: FSMContext, feedback_logger: FeedbackLogger):
    await feedback_logger.log_feedback(user_id=message.from_user.id, query="", response="", rating="bad_detailed", feedback_text=message.text)
    await message.answer('✅ Спасибо за отзыв!')
    await state.set_state(UserState.waiting_for_mode)

@dp.message()
async def handle_any_message(message: types.Message, state: FSMContext, code_processor: CodeProcessor, context_manager: ContextManager):
    user_text = message.text
    if not user_text or user_text.startswith('/'): return
    
    system_buttons = ['📎 Загрузить файл', '📁 Мой код', '❓ Помощь', '⚙️ Настройки'] + get_mode_names()
    if user_text in system_buttons: return
    
    if len(user_text.strip()) > 20 and (' ' in user_text or '\n' in user_text):
        await state.update_data(selected_mode='Ревью Кода')
        await state.set_state(UserState.waiting_for_code)
        await generate_message(message, state, code_processor, context_manager)
    else:
        await message.answer("Пожалуйста, выберите режим из меню или отправьте код.", reply_markup=kb)
        await state.set_state(UserState.waiting_for_mode)

@dp.errors()
async def error_handler(event: types.ErrorEvent):
    exception = event.exception
    message = event.update.message or (event.update.callback_query.message if event.update.callback_query else None)
    if not message: return
    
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