from aiogram import Bot, Dispatcher, types, F
from aiogram.exceptions import TelegramBadRequest
import asyncio
from aiogram.filters import Command
from generate import generate
from logger import main_logger, error_logger, request_logger
from keyboard import kb
from config import config
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from services.code_processor import CodeProcessor
from utils.markdown import escape_markdown_outside_code_blocks

bot = Bot(token=config.token)
dp = Dispatcher()
code_processor = CodeProcessor(logger=main_logger)
dp['code_processor'] = code_processor

class UserState(StatesGroup):
    waiting_for_mode = State()
    waiting_for_code = State()

@dp.message(Command('start'))
async def cmd_start(message: types.Message, state: FSMContext):
    main_logger.info(f'Пользователь {message.from_user.id} запустил бота')
    request_logger.info(f"Command: /start from user_id: {message.from_user.id}")
    await state.set_state(UserState.waiting_for_mode)
    await message.answer('''🤖 *Code Review Assistant*
    Готов помочь с анализом вашего кода!

    *Что умею:*
    ✓ Проверять синтаксис и логику
    ✓ Находить ошибки и антипаттерны
    ✓ Предлагать улучшения
    ✓ Проверять соответствие стандартам

    *Просто отправьте код* — я автоматически определю язык и сделаю разбор.
    *Пример:*
    ```python
def f(a, b):
   return a+b```      
    Выберите один из 3 режимов:  
    ''', reply_markup=kb, parse_mode='Markdown')

@dp.message(UserState.waiting_for_mode)
async def handle_mode_selection(message: types.Message, state: FSMContext):
    user_text = message.text
    user_id = message.from_user.id
    username = message.from_user.username

    await state.update_data(selected_mode = user_text)
    await state.set_state(UserState.waiting_for_code)
    main_logger.info(f'Пользователь {username} выбрал режим: {user_text}')
    await message.answer(f'Выбран режим: *{user_text}*\n\nТеперь отправьте ваш код для анализа', parse_mode='Markdown', reply_markup=types.ReplyKeyboardRemove())


@dp.message(UserState.waiting_for_code)
async def generate_message(message: types.Message, state: FSMContext, code_processor: CodeProcessor):
    user_text = message.text
    user_id = message.from_user.id
    username = message.from_user.username
    data = await state.get_data()
    selected_mode = data.get('selected_mode', 'Ревью Кода')
    main_logger.info(f'Получено сообщение: {user_text} от {username} в режиме {selected_mode}. Генерируется ответ')
    request_logger.info(f'message from {user_id} in mode {selected_mode}: {user_text}')
    try:
        await bot.send_chat_action(message.chat.id, 'typing')
        main_logger.debug(f'Генерация ответа для пользователя {user_id}')
        request_with_mode = f'Режим: {selected_mode}\n\nКод:\n{user_text}'
        waiting_response = await message.answer('Подождите генерируется ответ...')
        result = await code_processor.process(
            code=user_text,
            mode=selected_mode,
            user_id=user_id
        )
        if not result['success']:
            await waiting_response.edit_text(f'{result['message']}')
            return
        response = result['message']
        if len(response) > 4000:
            chunks = [response[i:i+4000] for i in range(0,len(response), 4000)]
            await waiting_response.delete()
            for i, chunk in enumerate(chunks, 1):
                prefix = f'*[Часть {i}/{len(chunks)}]*\n' if i > 1 else ''
                text = prefix + chunk
                try:
                    await message.answer(text, parse_mode='Markdown')
                except TelegramBadRequest as e:
                    if 'parse entities' in str(e).lower():
                        safe = escape_markdown_outside_code_blocks(text)
                        await message.answer(safe, parse_mode='Markdown')
                    else:
                        raise
        else:
            try:
                await waiting_response.edit_text(response, parse_mode='Markdown')
            except TelegramBadRequest as e:
                if 'parse entities' in str(e).lower():
                    safe = escape_markdown_outside_code_blocks(response)
                    await waiting_response.edit_text(safe, parse_mode='Markdown')
                else:
                    raise
        main_logger.info(f'Ответ для {username}: {response[:50]}')
        request_logger.info(f'response to {username}: {response[:100]}...')
        await state.set_state(UserState.waiting_for_mode)
        await message.answer('Выберите режим для следующего анализа:', reply_markup=kb)
    except Exception as e:
        error_msg = f'Ошибка при обработке запроса от {username}: {e}'
        main_logger.error(error_msg, exc_info=True)
        error_logger.error(error_msg, exc_info=True)
        await message.answer('При генерации произошла ошибка')

@dp.errors()
async def error_handler(event: types.ErrorEvent):
    user_id = 'N/A'
    if event.update.message:
        user_id = event.update.message.from_user.id
    error_logger.error(
        f'Ошибка при обработке update {event.update.update_id}'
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