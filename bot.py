from aiogram import Bot, Dispatcher, types
import asyncio
from aiogram.filters import Command
from generate import generate
from logger import main_logger, error_logger, request_logger

API_TOKEN = '8335068367:AAHJGlLlNfRe7WI-mqgrALlZhB8cDWveP3E'




bot = Bot(token=API_TOKEN)
dp = Dispatcher()

@dp.message(Command('start'))
async def cmd_start(message: types.Message):
    main_logger.info(f'Пользователь {message.from_user.id} запустил бота')
    request_logger.info(f"Command: /start from user_id: {message.from_user.id}")
    
    await message.answer('Привут лох')

@dp.message()
async def generate_message(message: types.Message):
    user_text = message.text
    main_logger.info(f'Получено сообщение: {user_text}. Генерируется ответ')
    response = generate(user_text)
    await message.answer(response)
    main_logger.info('Ответ отправлен.')

async def main():
    await dp.start_polling(bot)

if __name__ == '__main__':
    asyncio.run(main())