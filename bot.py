# bot.py

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any

import redis.asyncio as aioredis
from aiogram import BaseMiddleware, Bot, Dispatcher, types
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.fsm.storage.redis import RedisStorage
from aiogram.types import TelegramObject

from application.usecase.archive_ingestion_use_case import ArchiveIngestionUseCase
from application.usecase.evaluate_defense_answer_use_case import EvaluateDefenseAnswerUseCase
from application.usecase.file_ingestion_use_case import FileIngestionUseCase
from application.usecase.run_action_use_case import RunActionUseCase
from application.usecase.text_submit_usecase import SubmitTextUseCase
from config import config
from context.context_manager import ContextManager
from feedback.log_feedback import FeedbackLogger
from logger import error_logger, main_logger
from routers import (
    analysis_flow,
    defense_flow,
    feedback_flow,
    file_flow,
    mode_flow,
    my_code,
    profile,
    start_menu,
)
from services.archive_ingestion_policy_service import ArchiveIngestionPolicyService
from services.code_processor import CodeProcessor
from services.content_detector import ContentDetector
from services.defense_session_store import DefenseSessionStore
from services.exeptions import AppError
from services.profile_history_store import ProfileHistoryStore
from services.request_limits_store import RequestLimitsStore
from services.study_progress_store import StudyProgressStore
from services.summary_cache_service import SummaryCacheService
from utils.splitter import MessageSplitter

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
dp.include_router(defense_flow.router)
dp.include_router(feedback_flow.router)
dp.include_router(profile.router)
request_limits_store = RequestLimitsStore(redis_client=redis_client, daily_limit=10)
profile_history_store = ProfileHistoryStore(redis_client=redis_client, limit=20)
archive_ingestion_policy_service = ArchiveIngestionPolicyService()
summary_cache_service = SummaryCacheService(
    redis_client=redis_client,
    cache_prefix=config.cache_prefix,
    cache_ttl=config.cache_ttl,
)
code_processor = CodeProcessor(logger=main_logger, redis_client=redis_client)
context_manager = ContextManager(redis_client)
feedback_logger = FeedbackLogger()
message_splitter = MessageSplitter(max_len=4000)
content_detector = ContentDetector()
submit_text_use_case = SubmitTextUseCase(
    code_processor=code_processor,
    context_manager=context_manager,
    content_detector=content_detector,
)
run_action_use_case = RunActionUseCase(
    code_processor=code_processor, context_manager=context_manager
)
file_ingestion_use_case = FileIngestionUseCase(
    code_processor=code_processor,
    context_manager=context_manager,
    content_detector=content_detector,
)
archive_ingestion_use_case = ArchiveIngestionUseCase(
    code_processor=code_processor,
    context_manager=context_manager,
    content_detector=content_detector,
    archive_ingestion_policy_service=archive_ingestion_policy_service,
    summary_cache_service=summary_cache_service,
)
defense_session_store = DefenseSessionStore(redis_client=redis_client)
study_progress_store = StudyProgressStore(redis_client=redis_client)
evaluate_defense_answer_use_case = EvaluateDefenseAnswerUseCase()


class ServicesMiddleware(BaseMiddleware):
    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        data["code_processor"] = code_processor
        data["context_manager"] = context_manager
        data["feedback_logger"] = feedback_logger
        data["message_splitter"] = message_splitter
        data["submit_text_use_case"] = submit_text_use_case
        data["run_action_use_case"] = run_action_use_case
        data["file_ingestion_use_case"] = file_ingestion_use_case
        data["archive_ingestion_use_case"] = archive_ingestion_use_case
        data["profile_history_store"] = profile_history_store
        data["request_limits_store"] = request_limits_store
        data["config"] = config
        data["defense_session_store"] = defense_session_store
        data["study_progress_store"] = study_progress_store
        data["evaluate_defense_answer_use_case"] = evaluate_defense_answer_use_case
        return await handler(event, data)


dp.update.outer_middleware(ServicesMiddleware())


@dp.errors()
async def error_handler(event: types.ErrorEvent):
    exception = event.exception
    message = event.update.message or (
        event.update.callback_query.message if event.update.callback_query else None
    )
    if not message:
        return

    if isinstance(exception, AppError):
        await message.answer(f"⚠️ {exception.message}")
    else:
        error_logger.critical(f"Критическая ошибка: {exception}", exc_info=True)
        await message.answer("❌ Произошла внутренняя ошибка.")


async def main():
    try:
        bot_info = await bot.get_me()
        main_logger.info(f"Бот {bot_info.username} запущен")
        await dp.start_polling(bot)
    except Exception as e:
        error_logger.critical(f"Критическая ошибка: {e}", exc_info=True)
    finally:
        await bot.session.close()
        await redis_client.aclose()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        main_logger.info("Бот остановлен")