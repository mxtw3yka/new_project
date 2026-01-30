from aiogram import Bot, Dispatcher, types
import asyncio
from aiogram.filters import Command
from generate import generate
from logger import main_logger, error_logger, request_logger
from keyboard import kb
from config import config

bot = Bot(token=config.token)
dp = Dispatcher()

@dp.message(Command('start'))
async def cmd_start(message: types.Message):
    main_logger.info(f'Пользователь {message.from_user.id} запустил бота')
    request_logger.info(f"Command: /start from user_id: {message.from_user.id}")
    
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
    ''', reply_markup=kb, parse_mode='Markdown')

@dp.message()
async def generate_message(message: types.Message):
    user_text = message.text
    user_id = message.from_user.id
    username = message.from_user.username
    main_logger.info(f'Получено сообщение: {user_text} от {username}. Генерируется ответ')
    request_logger.info(f'message from {user_id}: {user_text}')
    if not user_text or user_text.strip() == '':
        await message.answer('пожалуйста, отправьте текстовое сообщение')
        return
    if len(user_text) > config.max_message_len:
        await message.answer('Слишком длинное сообщение')
    try:
        await bot.send_chat_action(message.chat.id, 'typing')
        main_logger.debug(f'Генерация ответа для пользователя {user_id}')
        waiting_response = await message.answer('Подождите генерируется ответ...')
        response = await generate(user_text)
        if len(response) > 4000:
            chunks = [response[i:i+4000] for i in range(0,len(response), 4000)]
            await waiting_response.delete()
            for i, chunk in enumerate(chunks, 1):
                if i == 1:
                    await message.answer(chunk)
                else:
                    await message.answer(f'*[Часть {i}/{len(chunks)}]*\n{chunk}', parse_mode='Markdown')
        else:
            await waiting_response.edit_text(response)
        main_logger.info(f'Ответ для {username}: {response[:50]}')
        request_logger.info(f'response to {username}: {response[:100]}...')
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
        # Современный способ запуска asyncio приложения
        asyncio.run(main())
    except KeyboardInterrupt:
        main_logger.info('Бот остановлен пользователем')
    except Exception as e:
        error_logger.critical(f'Ошибка в event loop: {e}', exc_info=True)
    finally:
        main_logger.info('Event loop закрыт')