from aiogram import Bot, Dispatcher, types, F
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, StateFilter
import asyncio
import os
from logger import main_logger, error_logger, request_logger
from keyboard import kb, create_quick_actions_keyboard, create_feedback_keyboard, get_mode_names
from config import config
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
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

class UserState(StatesGroup):
    waiting_for_mode = State()
    waiting_for_code = State()
    waiting_for_feedback = State()
    waiting_for_file = State()

bot = Bot(token=config.token)
storage = MemoryStorage()
dp = Dispatcher(storage=storage)
@dp.update.outer_middleware()
async def log_all_updates(handler, event, data):
    user_id = None
    text_or_type = "—"

    if event.message:
        user_id = event.message.from_user.id
        if event.message.text:
            text_or_type = repr(event.message.text)
        elif event.message.document:
            text_or_type = f"document: {event.message.document.file_name or 'без имени'}"
        elif event.message.photo:
            text_or_type = "photo"
        # можно добавить voice, video, sticker и т.д.
        else:
            text_or_type = "другое сообщение"

    elif event.callback_query:
        user_id = event.callback_query.from_user.id
        text_or_type = f"callback: {event.callback_query.data}"

    print(f"📨 Получено: {text_or_type} от {user_id}")
    return await handler(event, data)

code_processor = CodeProcessor(logger=main_logger)
context_manager = ContextManager()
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

@dp.message(Command('help'))
async def cmd_help(message: types.Message, state: FSMContext):
    await message.answer(prompts.TEXTS['help'], parse_mode='Markdown')


@dp.message(Command('last'))
async def cmd_last(message: types.Message, context_manager: ContextManager):
    context = await context_manager.get_context(message.from_user.id)
    if context:
        code_preview = context.code[:500] +'...' if len(context.code) > 500 else context.code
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
    """Обработка кнопок помощи и настроек"""
    if message.text == '❓ Помощь':
        await cmd_help(message, None)
    else:
        await message.answer("⚙️ *Настройки*\n\nНастройки будут доступны в следующей версии.", parse_mode='Markdown')

@dp.message(Command('get_code'))
async def cmd_get_code(message: types.Message, context_manager: ContextManager):
    try:
        parts = message.text.split()
        if len(parts) < 2:
            await message.answer("Использование: `/get_code <номер_блока>`", parse_mode='Markdown')
            return
        block_id = int(parts[1]) - 1
        await message.answer(
            "📁 *Загрузка кода*\n\n"
            "Эта функция находится в разработке.\n"
            "В следующем обновлении появится возможность:\n"
            "1. Хранение больших файлов\n"
            "2. Скачивание по ссылке\n"
            "3. Пофайловый анализ",
            parse_mode='Markdown'
        )
    except ValueError:
        await message.answer('❌ Неверный номер блока. Используйте цифры.')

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
async def handle_document(
    message: types.Message,
    state: FSMContext,
    code_processor,
    context_manager,
    message_splitter,
    feedback_logger
):
    document = message.document
    if not document:
        return

    file_name = document.file_name or 'unnamed'
    ext = os.path.splitext(file_name)[1].lower()

    main_logger.info(f'📥 Получен документ: {file_name} (size={document.file_size}) от user_{message.from_user.id}')
    print(f"📥 Документ: {file_name}, размер: {document.file_size} байт, расширение: {ext}")
    if document.file_size > MAX_FILE_SIZE:
        main_logger.warning(f'Файл {file_name} слишком большой: {document.file_size} > {MAX_FILE_SIZE}')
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
            except UnicodeDecodeError:
                await status.edit_text("❌ Не удалось прочитать файл (не UTF-8)")
                return
            await process_single_file(
                bot=bot,
                message=message,
                state=state,
                code=code,
                file_name=file_name,
                code_processor=code_processor,
                context_manager=context_manager,
                message_splitter=message_splitter,
                feedback_logger=feedback_logger
            )
        elif ext == '.zip':
            files = await _extract_from_zip(BytesIO(file_bytes))
            await process_archive(
                bot=bot,
                message=message,
                state=state,
                files=files,
                archive_name=file_name,
                code_processor=code_processor,
                context_manager=context_manager,
                message_splitter=message_splitter,
                feedback_logger=feedback_logger
            )
        elif ext in ('.tar', '.gz', '.tar.gz'):
            files = await _extract_from_tar(BytesIO(file_bytes), file_name)
            await process_archive(
                bot=bot,
                message=message,
                state=state,
                files=files,
                archive_name=file_name,
                code_processor=code_processor,
                context_manager=context_manager,
                message_splitter=message_splitter,
                feedback_logger=feedback_logger
            )
        elif ext == '.rar':
            files = await _extract_from_rar(BytesIO(file_bytes))
            await process_archive(
                bot=bot,
                message=message,
                state=state,
                files=files,
                archive_name=file_name,
                code_processor=code_processor,
                context_manager=context_manager,
                message_splitter=message_splitter,
                feedback_logger=feedback_logger
            )
        else:
            await status.edit_text('❌ Неподдерживаемый формат файла')
        await status.delete()
    except Exception as e:
        main_logger.error(f"Ошибка загрузки/обработки файла {file_name}", exc_info=True)
        await status.edit_text('⚠️ Не удалось обработать файл')
    finally:
        current_state = await state.get_state()
        if current_state == 'waiting_for_file':
            await state.set_state('waiting_for_mode')
@dp.message(F.text.in_(get_mode_names()))  # Используем функцию get_mode_names()
async def handle_mode_selection(message: types.Message, state: FSMContext, context_manager: ContextManager):
    mode_title = message.text
    user_id = message.from_user.id
    username = message.from_user.username

    await state.update_data(selected_mode=mode_title)
    await state.set_state(UserState.waiting_for_code)

    main_logger.info(f'Пользователь {username} выбрал режим: {mode_title}')

    context = await context_manager.get_context(user_id)

    if context:
        await context_manager.save_context(user_id, context.code, mode_title)
        keyboard = create_quick_actions_keyboard(mode_title)
        if keyboard:
            await message.answer(
                f"Выбран режим: *{mode_title}*\n\n"
                f"📁 У вас есть сохраненный код ({len(context.code)} символов).\n"
                f"Выберите действие или отправьте новый код:",
                parse_mode='Markdown',
                reply_markup=keyboard
            )
        else:
            await message.answer(
                f"Выбран режим: *{mode_title}*\n\n"
                f"📁 У вас есть сохраненный код.\n"
                f"Отправьте новый код или используйте команду /last",
                parse_mode='Markdown',
                reply_markup=types.ReplyKeyboardRemove()
            )
    else:
        await message.answer(
            f'Выбран режим: *{mode_title}*\n\nТеперь отправьте ваш код для анализа',
            parse_mode='Markdown',
            reply_markup=types.ReplyKeyboardRemove()
        )


@dp.message(StateFilter(UserState.waiting_for_code))
async def generate_message(
    message: types.Message,
    state: FSMContext,
    code_processor: CodeProcessor,
    context_manager: ContextManager
):
    user_text = message.text
    user_id = message.from_user.id
    username = message.from_user.username
    
    if user_text.startswith('/'):
        return
    
    data = await state.get_data()
    selected_mode = data.get('selected_mode', 'Ревью Кода')

    main_logger.info(f'Получен код от {username} в режиме {selected_mode}')
    
    try:
        await context_manager.save_context(user_id, user_text, selected_mode)
        await bot.send_chat_action(message.chat.id, 'typing')
        await asyncio.sleep(0.1)
        
        waiting_response = await message.answer('⏳ Анализирую код...')
        
        result = await code_processor.process(
            code=user_text,
            mode=selected_mode,
            user_id=user_id,
            is_from_file=False
        )
        
        if not result['success']:
            await waiting_response.edit_text(f'❌ {result["message"]}')
            return
        
        response = result['message']
        
        # Удаляем сообщение "Анализирую код..."
        try:
            await waiting_response.delete()
        except:
            pass
        
        # Используем умный сплиттер
        message_parts = message_splitter.split_message(response)
        
        # Отправляем все части
        sent_messages = []
        for i, part in enumerate(message_parts):
            try:
                # Добавляем номер части, если частей больше одной
                if len(message_parts) > 1:
                    prefix = f'*[Сообщение {i+1}/{len(message_parts)}]*\n'
                    part = prefix + part
                
                sent_message = await message.answer(part, parse_mode='Markdown')
                sent_messages.append(sent_message)
                
            except TelegramBadRequest as e:
                if 'parse entities' in str(e).lower():
                    safe = escape_markdown_outside_code_blocks(part)
                    if len(message_parts) > 1:
                        prefix = f'*[Сообщение {i+1}/{len(message_parts)}]*\n'
                        safe = prefix + safe
                    
                    sent_message = await message.answer(safe, parse_mode='Markdown')
                    sent_messages.append(sent_message)
                else:
                    raise
        
        if sent_messages:
            last_message = sent_messages[-1]
            feedback_kb = create_feedback_keyboard(last_message.message_id)
            if feedback_kb:
                try:
                    await last_message.edit_reply_markup(reply_markup=feedback_kb)
                except Exception as e:
                    main_logger.error(f"Ошибка добавления кнопок к сообщению {last_message.message_id}: {e}")
        
        main_logger.info(f'Ответ для {username} отправлен успешно, частей: {len(message_parts)}')
        request_logger.info(f'response to {username}: {response[:100]}...')

        # Показываем быстрые действия для дальнейшей работы
        keyboard = create_quick_actions_keyboard(selected_mode)
        if keyboard:
            await message.answer(
                "🎯 *Что сделать дальше?:*",
                parse_mode='Markdown',
                reply_markup=keyboard
            )
        
        await message.answer("Выберите режим для следующего анализа:", reply_markup=kb)
        await state.set_state(UserState.waiting_for_mode)
        
    except Exception as e:
        error_msg = f'Ошибка при обработке запроса от {username}: {e}'
        main_logger.error(error_msg, exc_info=True)
        error_logger.error(error_msg, exc_info=True)
        await message.answer('⚠️ При генерации произошла ошибка. Попробуйте еще раз.')

@dp.callback_query(F.data.startswith('quick_'))
async def handle_quick_action(
    callback: types.CallbackQuery,
    state: FSMContext,
    code_processor: CodeProcessor,
    context_manager: ContextManager,
    feedback_logger: FeedbackLogger
):
    user_id = callback.from_user.id
    action_key = callback.data.replace('quick_', '')

    # Получаем сохраненный контекст
    context = await context_manager.get_context(user_id)
    if not context:
        await callback.answer('❌ Контекст устарел. Отправьте код заново.', show_alert=True)
        return

    mode = context.mode
    code = context.code

    # Получаем информацию о действии из prompts
    mode_data = prompts.get_mode_by_key_or_title(mode)
    actions = mode_data.get('actions', {})
    action_data = actions.get(action_key)

    if not action_data:
        await callback.answer('⚠️ Действие не найдено')
        return

    button_text = action_data.get('button_text', action_key)

    await callback.answer('⏳ Обрабатываю...')

    try:
        # Создаем сообщение о обработке
        processing_msg = await callback.message.answer('⏳ Выполняю выбранное действие...')

        result = await code_processor.process(
            code=code,
            mode=f"{mode} ({action_key})",
            user_id=user_id
        )

        main_logger.info(f'Quick action result: success={result.get("success")}, message_length={len(result.get("message", ""))}')

        # Удаляем сообщение "Выполняю выбранное действие..."
        try:
            await processing_msg.delete()
        except:
            pass

        if result['success']:
            response = result['message']

            # Подготавливаем заголовок
            header = f"**Режим:** {mode}\n**Действие:** {button_text}\n\n"
            full_text = header + response

            # Используем умный сплиттер для всего сообщения (включая заголовок)
            message_parts = message_splitter.split_message(full_text)

            # Отправляем все части
            sent_messages = []
            for i, part in enumerate(message_parts):
                try:
                    # Добавляем номер части, если частей больше одной
                    if len(message_parts) > 1:
                        prefix = f'*[Сообщение {i+1}/{len(message_parts)}]*\n'
                        part = prefix + part

                    sent_message = await callback.message.answer(part, parse_mode='Markdown')
                    sent_messages.append(sent_message)

                except TelegramBadRequest as e:
                    if 'parse entities' in str(e).lower():
                        safe = escape_markdown_outside_code_blocks(part)
                        if len(message_parts) > 1:
                            prefix = f'*[Сообщение {i+1}/{len(message_parts)}]*\n'
                            safe = prefix + safe

                        sent_message = await callback.message.answer(safe, parse_mode='Markdown')
                        sent_messages.append(sent_message)
                    else:
                        raise

            # Добавляем кнопки обратной связи к последнему сообщению
            if sent_messages:
                last_message = sent_messages[-1]
                feedback_kb = create_feedback_keyboard(last_message.message_id)
                if feedback_kb:
                    try:
                        await last_message.edit_reply_markup(reply_markup=feedback_kb)
                    except Exception as e:
                        main_logger.error(f"Ошибка добавления кнопок к сообщению {last_message.message_id}: {e}")

            # Отправляем новое сообщение с быстрыми действиями для текущего режима
            keyboard = create_quick_actions_keyboard(mode)
            if keyboard:
                await callback.message.answer(
                    f"🎯 *Другие действия с этим кодом (режим: {mode}):*",
                    parse_mode='Markdown',
                    reply_markup=keyboard
                )

            # Логируем использование быстрого действия
            await feedback_logger.log_feedback(
                user_id=user_id,
                query=code[:500],
                response=result['message'][:500],
                rating="auto_quick_action",
                feedback_text=f"Quick action: {action_key}",
                metadata={
                    "action": action_key,
                    "mode": mode,
                    "code_length": len(code)
                }
            )
        else:
            # Если ошибка обработки, показываем ее
            await callback.message.answer(f"❌ Ошибка: {result['message']}")

    except Exception as e:
        error_msg = f'Ошибка при обработке быстрого действия {action_key} от пользователя {user_id}: {e}'
        main_logger.error(error_msg, exc_info=True)
        error_logger.error(error_msg, exc_info=True)

        # Пытаемся отправить сообщение об ошибке
        try:
            await callback.message.answer(f'⚠️ При обработке быстрого действия произошла ошибка')
        except:
            pass


@dp.callback_query(F.data.startswith('feedback_'))
async def handle_feedback(
    callback: types.CallbackQuery,
    feedback_logger: FeedbackLogger,
    state: FSMContext
):
    rating = callback.data.replace('feedback_','')
    message_id = callback.message.message_id

    response_text = callback.message.text or callback.message.caption or ''

    await feedback_logger.log_feedback(
        user_id=callback.from_user.id,
        query='',
        response=response_text[:500],
        rating=rating,
        feedback_text='',
        metadata={
            'message_id': message_id,
            'chat_id': callback.message.chat.id,
            'from_callback': True

        }
    )
    if rating =='good':
        await callback.answer('Спасибо за 👍!')
        try:
            await callback.message.edit_reply_markup(reply_markup=None)
        except:
            pass
    else:
        await callback.answer('Спасибо за обратную связь!')
        await callback.message.answer('Что можно улучшить? Напишите кратко:')
        await state.set_state(UserState.waiting_for_feedback)
        await state.update_data(feedback_message_id=message_id)

@dp.message(UserState.waiting_for_feedback)
async def handle_detalied_feedback(
    message: types.Message,
    state: FSMContext,
    feedback_logger: FeedbackLogger
):
    feedback_text = message.text
    data = await state.get_data()
    message_id = data.get('feedback_message_id', 'unknown')

    await feedback_logger.log_feedback(
        user_id=message.from_user.id,
        query="",
        response="",
        rating="bad_detailed",
        feedback_text=feedback_text,
        metadata={
            "original_message_id": message_id,
            "detailed_feedback": True
        }
    )

    await message.answer('✅ Спасибо за развернутый отзыв! Это поможет улучшить бота.')
    
@dp.message()
async def handle_any_message(
    message: types.Message,
    state: FSMContext,
    code_processor: CodeProcessor,
    context_manager: ContextManager
):
    user_text = message.text
    if not user_text:
        return
    if user_text.startswith('/'):
        return
    system_buttons = ['📎 Загрузить файл', '📁 Мой код', '❓ Помощь', '⚙️ Настройки', 'Ревью Кода', 'Добавление комментариев', 'Объяснить код']
    if user_text in system_buttons:
        return
    if len(user_text.strip()) > 20 and ' ' in user_text:
        await state.update_data(selected_mode='Ревью Кода')
        await state.set_state(UserState.waiting_for_code)
        await generate_message(message, state, code_processor, context_manager)
    else:
        await message.answer(
            "Пожалуйста, выберите режим из меню ниже или отправьте код для анализа",
            reply_markup=kb
        )
        await state.set_state(UserState.waiting_for_mode)

@dp.errors()
async def error_handler(event: types.ErrorEvent):
    user_id = 'N/A'
    if event.update.message:
        user_id = event.update.message.from_user.id
    elif event.update.callback_query:
        user_id = event.update.callback_query.from_user.id
        
    error_logger.error(
        f'Ошибка при обработке update {event.update.update_id} '
        f'от пользователя {user_id}: {event.exception}',
        exc_info=True
    )

async def main():
    try:
        bot_info = await bot.get_me()
        main_logger.info(f'Бот {bot_info.username} запущен')
        main_logger.info(f'Конфиг загружен. Администраторов: {len(config.admin_ids)}')
        await dp.start_polling(bot)

    except Exception as e:
        error_logger.critical(f'критическая ошибка при запуске бота: {e}', exc_info=True)
        main_logger.critical(f'Бот остановлен из-за ошибки: {e}')
    finally:
        main_logger.info('Бот остановлен')


if __name__ == '__main__':
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        main_logger.info('Бот остановлен пользователем')
    except Exception as e:
        error_logger.critical(f'Ошибка в event loop: {e}', exc_info=True)
    finally:
        main_logger.info('Event loop закрыт')