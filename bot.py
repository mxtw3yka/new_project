from aiogram import Bot, Dispatcher, types
import logging
import asyncio
from aiogram.filters import Command
from generate import generate

API_TOKEN = '8335068367:AAHJGlLlNfRe7WI-mqgrALlZhB8cDWveP3E'


logging.basicConfig(level=logging.INFO)

bot = Bot(token=API_TOKEN)
dp = Dispatcher()

@dp.message(Command('start'))
async def cmd_start(message: types.Message):
    await message.answer('Привут лох')

@dp.message()
async def generate_message(message: types.Message):
    user_text = message.text
    logging.info(f'Получено сообщение: {user_text}. Генерируется ответ')
    response = generate(user_text)
    await message.answer(response)
    logging.info('Ответ отправлен.')м

async def main():
    await dp.start_polling(bot)

if __name__ == '__main__':
    asyncio.run(main())