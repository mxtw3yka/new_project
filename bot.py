from aiogram import Bot, Dispatcher, types
import asyncio
from aiogram.filters import Command
from generate import generate
from logger import main_logger, error_logger, request_logger
from keyboard import kb

API_TOKEN = '8335068367:AAHJGlLlNfRe7WI-mqgrALlZhB8cDWveP3E'




bot = Bot(token=API_TOKEN)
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

    Для начала работы отправьте любой код или используйте /help для подробностей.''', reply_markup=kb, parse_mode='Markdown')

@dp.message()
async def generate_message(message: types.Message):
    user_text = message.text
    user_id = message.from_user.id
    username = message.from_user.username
    main_logger.info(f'Получено сообщение: {user_text} от {username}. Генерируется ответ')
    request_logger.info(f'message from {user_id}: {user_text}')
    if not user_text:
        await message.answer('пожалуйста, отправьте текстовое сообщение')
        return
    try:
        await bot.send_chat_action(message.chat.id, 'typing')
        main_logger.debug(f'Генерация ответа для пользователя {user_id}')
        response = generate(user_text)
        main_logger.info(f'Ответ для {username}: {response[:50]}')
        request_logger.info(f'response to {username}: {response[:100]}...')
        await message.answer(response)
    except Exception as e:
        error_msg = f'Ошибка при обработке запроса от {username}: {e}'
        main_logger.error(error_msg, exc_info=True)
        error_logger.error(error_msg, exc_info=True)
        await message.answer('При генерации произошла ошибка')

@dp.errors()
async def error_handler(update, exception):
    error_logger.error(
        f'Ошибка при обработке update: {update}',
        exc_info=exception
    )
    return True

async def main():
    try:
        bot_info = await bot.get_me()
        main_logger.info(f'Бот {bot_info.username} запущен')
        await dp.start_polling(bot)

    except Exception as e:
        error_logger.critical(f'критическая ошибка при запуске бота: {e}', exc_info=True)
        main_logger.critical(f'Бот остановлен из-за ошибки: {e}')
    finally:
        main_logger.info('Бот остановлен')


if __name__ == '__main__':
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        loop.run_until_complete(main())
    except KeyboardInterrupt:
        main_logger.info('Бот остановлен')
    except Exception as e:
        error_logger.critical(f'ошибка в event loop: {e}', exc_info=True)
    finally:
        loop.close()
        main_logger.info('Event loop закрыт')