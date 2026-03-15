from aiogram import Bot, Dispatcher, types
import asyncio
from logger import main_logger, error_logger
from config import config
from aiogram.fsm.storage.redis import RedisStorage
from services.code_processor import CodeProcessor
from context.context_manager import ContextManager
from feedback.log_feedback import FeedbackLogger
from utils.splitter import MessageSplitter
from services.exeptions import AppError
import redis.asyncio as aioredis
from aiogram.client.session.aiohttp import AiohttpSession
from routers import start_menu, my_code, file_flow, analysis_flow, mode_flow, feedback_flow
redis_url = f"redis://{config.redis_host}:{config.redis_port}/{config.redis_db}"
if config.redis_password:
    redis_url = f"redis://:{config.redis_password}@{config.redis_host}:{config.redis_port}/{config.redis_db}"
redis_client = aioredis.from_url(redis_url, decode_responses=True)
session = AiohttpSession(proxy=config.proxy_url)
bot = Bot(token=config.token, session=session)
storage = RedisStorage.from_url(redis_url)
dp = Dispatcher(storage=storage)
dp.include_router(start_menu.router)
dp.include_router(mode_flow.router)
dp.include_router(my_code.router)
dp.include_router(file_flow.router)
dp.include_router(analysis_flow.router)
dp.include_router(feedback_flow.router)
code_processor = CodeProcessor(logger=main_logger, redis_client=redis_client)
context_manager = ContextManager(redis_client)
feedback_logger = FeedbackLogger()
message_splitter = MessageSplitter(max_len=4000)
@dp.update.outer_middleware()
async def services_middleware(handler, event, data):
    data['code_processor'] = code_processor
    data['context_manager'] = context_manager
    data['feedback_logger'] = feedback_logger
    data['message_splitter'] = message_splitter
    return await handler(event, data)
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
        error_logger.critical(f'Критическая ошибка: {e}', exc_info=True)
    finally:
        await bot.session.close()
        await redis_client.aclose()

if __name__ == '__main__':
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        main_logger.info('Бот остановлен')