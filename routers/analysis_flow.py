import json
import re
import uuid
from datetime import datetime, timezone

from aiogram import Bot, F, Router, types
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.utils.chat_action import ChatActionSender

import prompts
from application.dto.defense_session import (
    DefenseQuestion,
    DefenseSession,
    normalize_defense_category,
)
from application.dto.profile_history import HistoryEntry
from application.usecase.run_action_use_case import RunActionCommand, RunActionUseCase
from application.usecase.text_submit_usecase import SubmitTextCommand, SubmitTextUseCase
from config import BotConfig
from context.context_manager import ContextManager
from keyboard import (
    defense_start_keyboard,
    feedback_kb,
    main_menu,
    quick_actions_keyboard,
)
from prompts import FOLLOWUP_HEADERS, MODE_HEADERS
from routers.analysis_helper import (
    build_response_preview,
    escape_markdown_text,
    extract_pure_code_from_response,
    get_extension_by_language,
    should_offer_full_response_download,
)
from routers.feedback_support import cleanup_feedback_before_new_action
from routers.typing_helpers import (
    context_metadata,
    require_callback_data,
    require_callback_message,
    require_user,
    valid_message_ids,
)
from routers.ui_flow_helpers import (
    deactivate_previous_response_markup,
    merge_inline_keyboards,
    start_callback_status,
)
from services.defense_session_store import DefenseSessionStore
from services.profile_history_store import ProfileHistoryStore
from services.request_limits_store import RequestLimitsStore
from services.study_progress_store import StudyProgressStore
from states import UserState
from utils.download import (
    build_full_response_download_kb,
    handle_full_response_download_callback,
    store_full_response_download,
)
from utils.markdown import escape_markdown_outside_code_blocks
from utils.splitter import MessageSplitter

router = Router()

ALLOWED_DEFENSE_KINDS = {"logic", "purpose", "risks", "improvements", "structure"}


def parse_defense_questions(response_text: str) -> list[dict[str, str]]:
    questions = _parse_defense_questions_json(response_text)
    if questions:
        return questions[:5]
    return _parse_defense_questions_fallback(response_text)[:5]


def _parse_defense_questions_json(response_text: str) -> list[dict[str, str]]:
    try:
        data = json.loads((response_text or "").strip())
    except Exception:
        return []

    raw_questions = data.get("questions", [])
    if not isinstance(raw_questions, list):
        return []

    result: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()

    for item in raw_questions:
        if not isinstance(item, dict):
            continue

        kind = str(item.get("kind") or "").strip().lower()
        text = str(item.get("text") or "").strip()

        if kind not in ALLOWED_DEFENSE_KINDS or not text:
            continue

        dedupe_key = (kind, text.lower())
        if dedupe_key in seen:
            continue
        seen.add(dedupe_key)

        result.append({"kind": kind, "text": text})

    if not any(q["kind"] == "logic" for q in result):
        return []

    return result


def _parse_defense_questions_fallback(response_text: str) -> list[dict[str, str]]:
    questions: list[str] = []
    current: list[str] = []

    for raw_line in (response_text or "").splitlines():
        line = raw_line.strip()
        if not line:
            continue

        match = re.match(r"^\d+[\.\)]\s*(.+)$", line)
        if match:
            if current:
                questions.append(" ".join(current).strip())
            current = [match.group(1).strip()]
        elif current:
            current.append(line)

    if current:
        questions.append(" ".join(current).strip())

    result: list[dict[str, str]] = []
    for idx, item_text in enumerate(questions, start=1):
        result.append({
            "kind": _infer_defense_kind(item_text, idx),
            "text": item_text,
        })

    if result and not any(q["kind"] == "logic" for q in result):
        result.insert(0, {"kind": "logic", "text": "Как здесь работает логика по шагам?"})

    return result


def _infer_defense_kind(text: str, index: int) -> str:
    normalized = (text or "").strip().lower().replace("ё", "е")

    if any(part in normalized for part in ("логик", "по шаг", "что происходит", "как работает", "поток")):
        return "logic"
    if any(part in normalized for part in ("зачем", "для чего", "смысл", "назначен", "нужен")):
        return "purpose"
    if any(part in normalized for part in ("ошиб", "может пойти не так", "слаб", "риск", "падает", "недоступ")):
        return "risks"
    if any(part in normalized for part in ("улучш", "улучшить", "рефактор", "что бы ты изменил")):
        return "improvements"
    if any(part in normalized for part in ("структур", "архитект", "модул", "компонент", "ответствен")):
        return "structure"

    fallback_order = ("logic", "purpose", "risks", "improvements")
    return fallback_order[min(index - 1, len(fallback_order) - 1)]


def is_trivial_code(code: str) -> bool:
    text = (code or "").strip()

    lines = [line for line in text.splitlines() if line.strip()]
    if len(lines) <= 3 and not any(
        keyword in text for keyword in ["def ", "class ", "if ", "for ", "while ", "try:", "except", "with "]
    ):
        return True

    return False


def classify_defense_complexity(code: str) -> tuple[str, float]:
    text = (code or "").strip()

    if is_trivial_code(text):
        return "trivial", 0.0

    lines = [line for line in text.splitlines() if line.strip()]

    score = 0

    if len(lines) >= 5:
        score += 1
    if len(lines) >= 15:
        score += 1

    if "def " in text:
        score += 1
    if text.count("def ") >= 2:
        score += 1

    if "class " in text:
        score += 2
    if text.count("class ") >= 2:
        score += 1

    if any(keyword in text for keyword in ["if ", "elif ", "else:", "match "]):
        score += 1

    if any(keyword in text for keyword in ["for ", "while "]):
        score += 1

    if any(keyword in text for keyword in ["try:", "except", "finally:"]):
        score += 1

    if any(keyword in text for keyword in ["with ", "async ", "await "]):
        score += 1

    if score <= 2:
        return "simple", 0.5

    if score >= 7:
        return "hard", 1.5

    return "normal", 1.0


def render_defense_questions_for_user(session: DefenseSession) -> str:
    lines = ["🎓 *Вопросы для защиты*", ""]
    for idx, question in enumerate(session.questions, start=1):
        lines.append(f"{idx}. {question.text}")

    lines.extend([
        "",
        "Можем начать подготовку к защите: я задам эти вопросы по одному.",
    ])
    return "\n".join(lines)


def build_defense_session(
    *,
    user_id: int,
    language: str | None,
    detected_kind: str | None,
    response_text: str,
    code: str,
) -> DefenseSession:
    parsed_questions = parse_defense_questions(response_text)

    questions = [
        DefenseQuestion(
            question_id=str(idx),
            text=item["text"],
            category=normalize_defense_category(item["kind"]),
            expected_points=[],
        )
        for idx, item in enumerate(parsed_questions, start=1)
    ]

    complexity_level, progress_weight = classify_defense_complexity(code)

    return DefenseSession(
        session_id=uuid.uuid4().hex[:12],
        user_id=user_id,
        language=language,
        detected_kind=detected_kind,
        created_at_iso=datetime.now(timezone.utc).isoformat(),
        questions=questions,
        complexity_level=complexity_level,
        progress_weight=progress_weight,
    )


def build_history_source_label(
    *,
    archive_name: str | None,
    active_file_name: str | None,
    source_file: str | None,
    is_from_file: bool,
) -> tuple[str, str]:
    if archive_name and active_file_name:
        return "archive", f"{archive_name} → {active_file_name}"

    if is_from_file and source_file:
        return "file", source_file

    if is_from_file:
        return "file", "Файл"

    return "text", "Сообщение"

async def save_history_entry(
    *,
    user_id: int,
    state: FSMContext,
    context_manager: ContextManager,
    profile_history_store: ProfileHistoryStore,
    mode_key: str,
    action_key: str,
    action_title: str,
    preview_text: str,
    response_text: str,
) -> None:
    try:
        data = await state.get_data()
        context = await context_manager.get_context(user_id)

        source_file = None
        is_from_file = False
        if context is not None:
            metadata = context.metadata or {}
            source_file = metadata.get("source_file")
            is_from_file = context.is_from_file

        source_kind, source_label = build_history_source_label(
            archive_name=data.get("archive_name"),
            active_file_name=data.get("active_file_name"),
            source_file=source_file,
            is_from_file=is_from_file,
        )

        entry = HistoryEntry(
            entry_id=uuid.uuid4().hex[:12],
            created_at=datetime.now(),
            mode_key=mode_key,
            action_key=action_key,
            action_title=action_title,
            source_kind=source_kind,
            source_label=source_label,
            preview_text=(preview_text or "").strip(),
            response_text=response_text or "",
        )

        await profile_history_store.append(user_id, entry)
    except Exception:
        pass


@router.message(StateFilter(UserState.waiting_for_code), F.text, ~F.text.startswith("/"))
async def handle_code_and_summary(
    message: types.Message,
    state: FSMContext,
    bot: Bot,
    submit_text_use_case: SubmitTextUseCase,
):
    user = require_user(message.from_user)

    await cleanup_feedback_before_new_action(
        bot,
        user.id,
        state,
    )

    user_text = message.text or ""
    data = await state.get_data()
    selected_mode_raw = data.get("selected_mode")
    selected_mode = (
        selected_mode_raw
        if isinstance(selected_mode_raw, str) and selected_mode_raw.strip()
        else "code_review"
    )

    cmd = SubmitTextCommand(
        user_id=user.id,
        text=user_text,
        selected_mode=selected_mode,
    )

    waiting_msg = await message.answer("⏳ Анализирую код...")

    async with ChatActionSender.typing(bot=bot, chat_id=message.chat.id):
        result = await submit_text_use_case.execute(cmd)

    if result.kind == "invalid_input":
        await waiting_msg.edit_text("Пустой ввод. Отправь код или технический фрагмент.")
        return

    if result.kind == "short_input":
        await waiting_msg.edit_text("Слишком короткий фрагмент. Отправь больше контекста.")
        return

    if result.kind == "command_input":
        await waiting_msg.edit_text("Это похоже на команду, а не на код для анализа.")
        return

    if result.kind == "not_code":
        await waiting_msg.edit_text("Это не похоже на технический контент или код.")
        return

    if result.kind == "summary_error":
        await waiting_msg.edit_text(
            result.error_message or "Не удалось подготовить краткий обзор."
        )
        return

    try:
        await waiting_msg.edit_text(
            f"✅ Код получен\n\n📊 Краткая сводка:\n{result.summary_text}",
            parse_mode="Markdown",
        )
    except TelegramBadRequest:
        await waiting_msg.edit_text(
            escape_markdown_outside_code_blocks(result.summary_text or ""),
            parse_mode="Markdown",
        )

    await state.update_data(
        archive_file=None,
        archive_name=None,
        archive_summaries=None,
        active_file_name=None,
    )

    mode_key = result.mode or selected_mode or "code_review"
    text = MODE_HEADERS.get(mode_key, "👇 Что делаем дальше?")
    menu_msg = await message.answer(
        text,
        reply_markup=quick_actions_keyboard(
            mode_key,
            show_defense_button=((result.detected_kind or "code") == "code"),
        ),
    )
    await state.update_data(
        analysis_msg_id=menu_msg.message_id,
        selected_mode=mode_key,
        detected_kind=result.detected_kind or "code",
    )
    await state.set_state(UserState.waiting_for_action)


@router.callback_query(F.data.startswith("analysis:"))
async def process_analysis_selection(
    c: types.CallbackQuery,
    state: FSMContext,
    context_manager: ContextManager,
    bot: Bot,
):
    msg = require_callback_message(c)
    user = require_user(c.from_user)
    callback_data = require_callback_data(c)

    _, mode_key = callback_data.split(":", 1)
    mode_key = mode_key.strip()

    data = await state.get_data()
    await cleanup_feedback_before_new_action(
        bot,
        user.id,
        state,
        preserve_ids=valid_message_ids(
            data.get("main_menu_msg_id"),
            msg.message_id,
        ),
    )

    if mode_key == "back_main":
        await c.answer()
        data = await state.get_data()
        last_download_message_id = data.get("last_download_message_id")

        await state.clear()
        await state.set_state(UserState.waiting_for_code)

        if last_download_message_id:
            await state.update_data(last_download_message_id=last_download_message_id)

        username = (
            f"{user.first_name} {user.last_name}"
            if user.last_name
            else (f"@{user.username}" if user.username else user.first_name or "Коллега")
        )

        text = prompts.TEXTS["start"].format(username=username)
        context = await context_manager.get_context(user.id)
        has_context = context is not None and context.code is not None
        content_kind = (
            context_metadata(context).get("detected_kind", "code")
            if has_context
            else None
        )

        try:
            if last_download_message_id and msg.message_id < last_download_message_id:
                try:
                    await msg.edit_reply_markup(reply_markup=None)
                except Exception:
                    pass
                await msg.answer(
                    text,
                    reply_markup=main_menu(has_context=has_context, content_kind=content_kind),
                    parse_mode="Markdown",
                )
            else:
                edited = await msg.edit_text(
                    text,
                    reply_markup=main_menu(has_context=has_context, content_kind=content_kind),
                    parse_mode="Markdown",
                )
                if not isinstance(edited, types.Message):
                    await msg.answer(
                        text,
                        reply_markup=main_menu(has_context=has_context, content_kind=content_kind),
                        parse_mode="Markdown",
                    )
        except TelegramBadRequest:
            await msg.answer(
                text,
                reply_markup=main_menu(has_context=has_context, content_kind=content_kind),
                parse_mode="Markdown",
            )
        return

    if mode_key not in prompts.MODES:
        await c.answer("Направление не найдено", show_alert=True)
        return

    await deactivate_previous_response_markup(
        state=state,
        chat_id=user.id,
        bot=bot,
    )

    context = await context_manager.get_context(user.id)
    if not context or not context.code:
        await c.answer("❌ Нет сохранённого кода. Сначала отправьте код.", show_alert=True)
        return

    await state.update_data(selected_mode=mode_key)

    await context_manager.save_context(
        user.id,
        context.code,
        mode_key,
        language=context.language,
        is_from_file=context.is_from_file,
        metadata=context.metadata,
    )

    text = MODE_HEADERS.get(mode_key, "👇 Что делаем дальше?")
    kb = quick_actions_keyboard(
        mode_key,
        show_defense_button=((context_metadata(context).get("detected_kind", "code")) == "code"),
    )

    data = await state.get_data()
    last_download_message_id = data.get("last_download_message_id")

    try:
        if last_download_message_id and msg.message_id < last_download_message_id:
            try:
                await msg.edit_reply_markup(reply_markup=None)
            except Exception:
                pass
            await msg.answer(
                text,
                parse_mode="Markdown",
                reply_markup=kb,
            )
        else:
            edited = await msg.edit_text(
                text,
                parse_mode="Markdown",
                reply_markup=kb,
            )
            if not isinstance(edited, types.Message):
                await msg.answer(
                    text,
                    parse_mode="Markdown",
                    reply_markup=kb,
                )
    except Exception:
        await msg.answer(
            text,
            parse_mode="Markdown",
            reply_markup=kb,
        )

    await c.answer()


@router.callback_query(F.data.startswith("action:"))
async def process_quick_action(
    c: types.CallbackQuery,
    state: FSMContext,
    bot: Bot,
    run_action_use_case: RunActionUseCase,
    message_splitter: MessageSplitter,
    context_manager: ContextManager,
    profile_history_store: ProfileHistoryStore,
    request_limits_store: RequestLimitsStore,
    defense_session_store: DefenseSessionStore,
    study_progress_store: StudyProgressStore,
    config: BotConfig,
):
    msg = require_callback_message(c)
    user = require_user(c.from_user)
    callback_data = require_callback_data(c)
    is_admin = user.id in config.admin_ids
    limits_active = config.limits_enabled and not is_admin

    data = await state.get_data()

    await cleanup_feedback_before_new_action(
        bot,
        user.id,
        state,
        preserve_ids=valid_message_ids(
            data.get("main_menu_msg_id"),
            msg.message_id,
        ),
    )

    await deactivate_previous_response_markup(
        state=state,
        chat_id=user.id,
        bot=bot,
    )

    await c.answer()

    _, action_key = callback_data.split(":", 1)

    status = await start_callback_status(c, state, "⏳ Выполняю...")

    if limits_active:
        limit_info = await request_limits_store.get_info(user.id)
        if limit_info.remaining <= 0:
            reset_time = limit_info.reset_at.strftime("%d.%m %H:%M")
            await status.edit_text(
                "💳 Лимит запросов на сегодня исчерпан.\n\n"
                "Тариф: Free\n"
                f"Использовано: {limit_info.used} / {limit_info.limit}\n"
                f"Сброс: {reset_time}\n\n"
                "Попробуйте позже или загляните в раздел подписки в профиле."
            )
            return

    cmd = RunActionCommand(
        user_id=user.id,
        action_key=action_key,
    )

    async with ChatActionSender.typing(bot=bot, chat_id=msg.chat.id):
        result = await run_action_use_case.execute(cmd)

    if result.kind == "missing_context":
        await status.edit_text(
            result.error_message or "Сначала отправь код или технический контент для анализа."
        )
        return

    if result.kind == "unknown_action":
        await status.edit_text(result.error_message or "Неизвестное действие.")
        return

    if result.kind == "process_error":
        await status.edit_text(result.error_message or "Ошибка при выполнении действия.")
        return

    if result.kind == "action_error":
        await status.edit_text(result.error_message or "Не удалось получить ответ.")
        return

    mode_key = result.mode or "code_review"
    mode_data = prompts.get_mode_by_key_or_title(mode_key) or {}

    title_raw = mode_data.get("title")
    mode_title = title_raw if isinstance(title_raw, str) else mode_key

    actions_raw = mode_data.get("actions")
    actions_map = actions_raw if isinstance(actions_raw, dict) else {}

    action_raw = actions_map.get(action_key, {})
    action_data = action_raw if isinstance(action_raw, dict) else {}

    button_raw = action_data.get("button_text")
    button_text = button_raw if isinstance(button_raw, str) else action_key

    safe_mode = mode_title.replace("*", "").replace("_", "")
    safe_action = button_text.replace("*", "").replace("_", "")
    response_text = result.response_text or ""
    is_defense = result.action_key == "defense_questions"

    if is_defense:
        context = await context_manager.get_context(user.id)
        code_text = context.code if context and context.code else ""

        session = build_defense_session(
            user_id=user.id,
            language=result.language,
            detected_kind=result.detected_kind,
            response_text=response_text,
            code=code_text,
        )
        if getattr(session, "questions", None):
            await defense_session_store.save(session)

    if (not is_defense) and should_offer_full_response_download(mode_key, action_key, button_text):
        pure_language, pure_code = extract_pure_code_from_response(response_text)

        if pure_code is not None:
            ext = get_extension_by_language(pure_language or result.language)
            filename = f"{action_key}_response.{ext}"
            file_content = pure_code
        else:
            filename = f"{action_key}_response.md"
            file_content = response_text

        request_id = uuid.uuid4().hex[:8]
        download_id = await store_full_response_download(
            state=state,
            request_id=request_id,
            filename=filename,
            content=file_content,
            mode_title=safe_mode,
            action_title=safe_action,
        )

        preview = build_response_preview(response_text)

        await save_history_entry(
            user_id=user.id,
            state=state,
            context_manager=context_manager,
            profile_history_store=profile_history_store,
            mode_key=mode_key,
            action_key=action_key,
            action_title=button_text,
            preview_text=preview,
            response_text=response_text,
        )
        if limits_active:
            await request_limits_store.consume(user.id)

        safe_mode_md = escape_markdown_text(safe_mode)
        safe_action_md = escape_markdown_text(safe_action)

        preview_text = (
            f"✅ *Ответ готов*\n\n"
            f"*Режим:* {safe_mode_md}\n"
            f"*Действие:* {safe_action_md}\n\n"
            f"*Короткое превью:*\n"
            f"{preview}\n\n"
            f"Полную версию удобнее скачать файлом."
        )

        final_markup = merge_inline_keyboards(
            build_full_response_download_kb(download_id),
            feedback_kb(status.message_id),
        )

        try:
            await status.edit_text(
                preview_text,
                parse_mode="Markdown",
                reply_markup=final_markup,
            )
        except TelegramBadRequest:
            await status.edit_text(
                escape_markdown_outside_code_blocks(preview_text),
                parse_mode="Markdown",
                reply_markup=final_markup,
            )

        followup_text = FOLLOWUP_HEADERS.get(mode_key, "👇 Что делаем дальше?")
        quick_msg = await msg.answer(
            followup_text,
            reply_markup=quick_actions_keyboard(
                mode_key,
                show_defense_button=((result.detected_kind or "code") == "code"),
            ),
            parse_mode="Markdown",
        )

        await state.update_data(
            last_preview_message_id=status.message_id,
            active_response_id=download_id,
            last_mode_key=mode_key,
            last_action_key=action_key,
            last_button_text=button_text,
            last_content_kind=result.detected_kind,
            last_is_download_preview=True,
            feedback_query_preview=result.query_preview or "",
            quick_action_msg_id=quick_msg.message_id,
            defense_ui_message_id=quick_msg.message_id if is_defense else None,
        )
        return

    if is_defense:
        full_text = (
            "🎓 *Вопросы для защиты*\n\n"
            f"{response_text}"
        )
    else:
        full_text = (
            "✅ Анализ выполнен!\n\n"
            f"*Режим*: {safe_mode}\n"
            f"*Действие*: {safe_action}\n\n"
            f"{response_text}"
        )

    parts = message_splitter.split_message(full_text)
    last_msg = None

    for i, part in enumerate(parts):
        text_part = f"[Часть {i + 1}/{len(parts)}]\n\n{part}" if len(parts) > 1 else part

        try:
            if i == 0:
                try:
                    edited = await status.edit_text(text_part, parse_mode="Markdown")
                except TelegramBadRequest:
                    edited = await status.edit_text(
                        escape_markdown_outside_code_blocks(text_part),
                        parse_mode="Markdown",
                    )

                last_msg = edited if hasattr(edited, "edit_reply_markup") else status
            else:
                try:
                    sent = await msg.answer(text_part, parse_mode="Markdown")
                except TelegramBadRequest:
                    sent = await msg.answer(
                        escape_markdown_outside_code_blocks(text_part),
                        parse_mode="Markdown",
                    )
                last_msg = sent
        except Exception:
            last_msg = await msg.answer(
                escape_markdown_outside_code_blocks(text_part),
                parse_mode="Markdown",
            )

    preview = build_response_preview(response_text)

    await save_history_entry(
        user_id=user.id,
        state=state,
        context_manager=context_manager,
        profile_history_store=profile_history_store,
        mode_key=mode_key,
        action_key=action_key,
        action_title=button_text,
        preview_text=preview,
        response_text=response_text,
    )
    if limits_active:
        await request_limits_store.consume(user.id)

    if (
        not is_defense
        and last_msg is not None
        and hasattr(last_msg, "message_id")
        and hasattr(last_msg, "edit_reply_markup")
    ):
        try:
            await last_msg.edit_reply_markup(reply_markup=feedback_kb(last_msg.message_id))
        except Exception:
            pass

    if is_defense:
        followup_text = (
            "Готово, я собрал вопросы для защиты. Можем пройти их по одному, как мини-собеседование."
        )
        followup_markup = defense_start_keyboard()
    else:
        followup_text = FOLLOWUP_HEADERS.get(mode_key, "👇 Что делаем дальше?")
        followup_markup = quick_actions_keyboard(
            mode_key,
            show_defense_button=((result.detected_kind or "code") == "code"),
        )

    quick_msg = await msg.answer(
        followup_text,
        reply_markup=followup_markup,
        parse_mode="Markdown",
    )

    await state.update_data(
        last_mode_key=mode_key,
        last_action_key=action_key,
        last_button_text=button_text,
        last_content_kind=result.detected_kind,
        last_is_download_preview=False,
        feedback_query_preview=result.query_preview or "",
        quick_action_msg_id=quick_msg.message_id,
        defense_ui_message_id=quick_msg.message_id if is_defense else None,
    )


@router.callback_query(F.data.startswith("download_full_response:"))
async def download_full_response_handler(c: types.CallbackQuery, state: FSMContext):
    await handle_full_response_download_callback(c, state)


@router.message(StateFilter(UserState.waiting_for_code), ~F.text)
async def handle_non_text_in_code_state(message: types.Message):
    await message.answer(
        "Отправьте текстовый код. Если хотите загрузить файл, сначала выберите загрузку файла в меню."
    )