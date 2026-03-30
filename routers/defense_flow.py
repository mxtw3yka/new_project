from __future__ import annotations

import asyncio
import hashlib
import re

from aiogram import F, Router, types
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.utils.chat_action import ChatActionSender

from application.dto.defense_session import DefenseQuestion, DefenseSession
from application.usecase.evaluate_defense_answer_use_case import EvaluateDefenseAnswerUseCase
from context.context_manager import ContextManager
from keyboard import defense_question_keyboard, defense_review_keyboard, main_menu
from routers.typing_helpers import require_callback_message, require_user
from services.defense_session_store import DefenseSessionStore
from services.study_progress_store import StudyProgressStore
from states import UserState

router = Router()


def _current_question(session: DefenseSession) -> DefenseQuestion | None:
    if not session.questions:
        return None

    index = max(0, min(session.active_question_index, len(session.questions) - 1))
    return session.questions[index]


def _progress_text(session: DefenseSession) -> str:
    answered = len(session.answered_question_ids)
    total = len(session.questions)
    return f"Отвечено: {answered}/{total}"


def _question_header(session: DefenseSession) -> str:
    index = session.active_question_index + 1
    total = len(session.questions)
    return f"Вопрос {index} из {total}"


def _render_question(
    session: DefenseSession,
    *,
    hint_text: str | None = None,
    notice_text: str | None = None,
) -> str:
    question = _current_question(session)
    if question is None:
        return "Активных вопросов сейчас нет."

    parts = [
        _question_header(session),
        "",
        question.text,
        "",
        "Напиши ответ следующим сообщением.",
        "",
        _progress_text(session),
    ]

    if notice_text:
        parts.extend(["", notice_text])

    if hint_text:
        parts.extend(["", f"💡 Подсказка\n{hint_text}"])

    return "\n".join(parts)


def _label_copy(label: str) -> tuple[str, str, str]:
    if label == "strong":
        return "🟩", "Можно защищать.", "Ответ звучит по делу и хорошо держится за код."
    if label == "ok":
        return "🟨", "Уже неплохо.", "Мысль верная, но ответ можно сделать чуть точнее."
    return "🟥", "Нужно докрутить.", "Общее понимание есть, но ответ пока не до конца держится за код."


def _build_feedback_text(
    *,
    label: str,
    strengths: list[str],
    missing_points: list[str],
    improved_answer_hint: str,
    was_retry: bool,
    current_streak: int,
) -> str:
    emoji, headline, base_line = _label_copy(label)
    good = (strengths[0] if strengths else "Ты держишься в рамках вопроса").rstrip(".")
    improve = (missing_points[0] if missing_points else improved_answer_hint).rstrip(".")
    retry_line = "\nЭто повторная попытка — хорошо, что докручиваешь ответ." if was_retry else ""

    return (
        f"{emoji} {headline}\n\n"
        f"{base_line}{retry_line}\n"
        f"Что уже хорошо: {good}.\n"
        f"Что можно усилить: {improve}.\n\n"
        f"Подсказка: {improved_answer_hint}\n\n"
        f"🔥 Серия: {current_streak} дн."
    )


def _hint_for_question(question: DefenseQuestion) -> str:
    category = (question.category or "logic").strip()
    category_hints = {
        "logic": "Разбери ход выполнения по шагам и привяжи его к конкретным участкам кода.",
        "purpose": "Коротко скажи, зачем вообще нужен этот фрагмент и какую задачу он решает.",
        "risks": "Подумай, что здесь может пойти не так: некорректный ввод, пустые данные, сбой внешней зависимости или неожиданное состояние.",
        "improvements": "Назови одно практичное улучшение и объясни, зачем оно нужно именно здесь.",
        "structure": "Опиши, как здесь разделены роли и ответственность — но только через то, что реально видно в коде.",
    }
    return category_hints.get(
        category,
        "Сошлись на конкретный участок кода и объясни, почему решение устроено именно так.",
    )


def _question_key(*, code: str, question: DefenseQuestion) -> str:
    code_digest = hashlib.sha1(
        _normalize_code_for_uniqueness(code).encode("utf-8")
    ).hexdigest()

    category = (question.category or "logic").strip().lower() or "logic"
    theme_bucket = _question_theme_bucket(question)

    return f"{code_digest}:{category}:{theme_bucket}"


def _normalize_code_for_uniqueness(code: str) -> str:
    text = (code or "").strip().lower()

    lines: list[str] = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("#") or line.startswith("//"):
            continue
        line = re.sub(r"\s+", " ", line)
        lines.append(line)

    normalized = "\n".join(lines)
    return normalized[:8000]


def _question_theme_bucket(question: DefenseQuestion) -> str:
    category = (question.category or "logic").strip().lower() or "logic"
    text = _normalize_question_text(question.text)

    if category == "structure":
        if _has_any(text, "модул", "компонент", "структур", "архитектур", "layer", "module", "component"):
            return "structure_shape"
        if _has_any(text, "ответствен", "границ", "router", "use case", "usecase", "service", "сервис"):
            return "structure_boundaries"
        return "structure_general"

    if category == "logic":
        if _has_any(text, "поток", "flow", "сценар", "sequence", "шаг", "пошаг"):
            return "logic_flow"
        if _has_any(text, "услов", "ветв", "if", "branch", "case"):
            return "logic_branches"
        if _has_any(text, "данн", "state", "состояни", "изменя", "mutation"):
            return "logic_state"
        return "logic_general"

    if category == "risks":
        if _has_any(text, "ошиб", "error", "exception", "fail", "redis", "недоступ"):
            return "risks_failures"
        if _has_any(text, "пуст", "null", "none", "invalid", "некоррект", "missing"):
            return "risks_invalid_input"
        if _has_any(text, "гонк", "race", "concurr", "parallel", "одноврем"):
            return "risks_concurrency"
        return "risks_general"

    if category == "improvements":
        if _has_any(text, "рефактор", "refactor", "упрост", "simpl", "cleanup"):
            return "improve_refactor"
        if _has_any(text, "тест", "test", "покрыт", "maintain", "support"):
            return "improve_maintainability"
        if _has_any(text, "производ", "performance", "scale", "масштаб", "оптим"):
            return "improve_scaling"
        return "improve_general"

    if category == "purpose":
        if _has_any(text, "зачем", "purpose", "роль", "role", "нужен"):
            return "purpose_goal"
        if _has_any(text, "что делает", "what does", "опис", "summary"):
            return "purpose_summary"
        return "purpose_general"

    fallback = _fallback_question_signature(text)
    return f"{category}:{fallback}"


def _normalize_question_text(text: str) -> str:
    normalized = (text or "").strip().lower()
    normalized = normalized.replace("ё", "е")
    normalized = re.sub(r"[^\w\s\-]", " ", normalized)
    normalized = re.sub(r"\s+", " ", normalized)
    return normalized


def _has_any(text: str, *parts: str) -> bool:
    return any(part in text for part in parts)


def _fallback_question_signature(text: str) -> str:
    stopwords = {
        "здесь", "какова", "какой", "какие", "можно", "ли", "это", "этот",
        "эта", "для", "про", "как", "почему", "зачем", "есть", "или",
        "the", "is", "are", "can", "what", "why", "how", "this",
    }

    tokens = re.findall(r"[a-zа-я0-9_]+", text.lower())
    tokens = [token for token in tokens if len(token) >= 4 and token not in stopwords]

    if not tokens:
        return "general"

    unique_tokens: list[str] = []
    for token in tokens:
        stem = token[:8]
        if stem not in unique_tokens:
            unique_tokens.append(stem)
        if len(unique_tokens) >= 4:
            break

    return "_".join(unique_tokens) or "general"


def _get_hint_used_ids(data: dict) -> set[str]:
    raw = data.get("defense_hint_used_ids") or []
    if not isinstance(raw, list):
        return set()
    return {str(item).strip() for item in raw if str(item).strip()}


async def _is_hint_used_for_current_question(
    *,
    state: FSMContext,
    session: DefenseSession,
) -> bool:
    question = _current_question(session)
    if question is None:
        return False

    data = await state.get_data()
    used_ids = _get_hint_used_ids(data)
    return question.question_id in used_ids


async def _mark_hint_used(
    *,
    state: FSMContext,
    question_id: str,
) -> None:
    data = await state.get_data()
    used_ids = _get_hint_used_ids(data)
    used_ids.add(question_id)
    await state.update_data(defense_hint_used_ids=list(used_ids))


async def _should_show_hint_text_for_current_question(
    *,
    state: FSMContext,
    session: DefenseSession,
) -> bool:
    question = _current_question(session)
    if question is None:
        return False

    data = await state.get_data()
    revealed_ids = _get_hint_used_ids(data)
    return question.question_id in revealed_ids


async def _question_reply_markup(
    *,
    state: FSMContext,
    session: DefenseSession,
):
    show_hint = not await _is_hint_used_for_current_question(state=state, session=session)
    return defense_question_keyboard(show_hint=show_hint)


async def _review_reply_markup(
    *,
    state: FSMContext,
    session: DefenseSession,
):
    show_hint = not await _is_hint_used_for_current_question(state=state, session=session)
    return defense_review_keyboard(show_hint=show_hint)


async def _edit_existing_message(
    *,
    msg: types.Message,
    text: str,
    reply_markup=None,
) -> None:
    try:
        await msg.edit_text(text=text, reply_markup=reply_markup)
    except TelegramBadRequest as e:
        error_text = str(e).lower()
        if "message is not modified" in error_text:
            return
        raise


async def _safe_delete_message(message: types.Message) -> None:
    try:
        await message.delete()
    except Exception:
        pass


async def _render_into_ui_message(
    *,
    message: types.Message,
    state: FSMContext,
    text: str,
    reply_markup,
) -> None:
    data = await state.get_data()
    ui_message_id = data.get("defense_ui_message_id")

    bot = message.bot
    if ui_message_id and bot is not None:
        try:
            await bot.edit_message_text(
                chat_id=message.chat.id,
                message_id=ui_message_id,
                text=text,
                reply_markup=reply_markup,
            )
            return
        except TelegramBadRequest as e:
            error_text = str(e).lower()
            if "message is not modified" in error_text:
                return

    sent = await message.answer(text, reply_markup=reply_markup)
    await state.update_data(defense_ui_message_id=sent.message_id)


async def _show_current_question(
    *,
    msg: types.Message,
    state: FSMContext,
    session: DefenseSession,
    hint_text: str | None = None,
    notice_text: str | None = None,
) -> None:
    question = _current_question(session)

    effective_hint_text = hint_text
    if effective_hint_text is None and question is not None:
        if await _should_show_hint_text_for_current_question(state=state, session=session):
            effective_hint_text = _hint_for_question(question)

    text = _render_question(
        session,
        hint_text=effective_hint_text,
        notice_text=notice_text,
    )
    reply_markup = await _question_reply_markup(state=state, session=session)

    await _edit_existing_message(
        msg=msg,
        text=text,
        reply_markup=reply_markup,
    )

    await state.set_state(UserState.waiting_for_defense_answer)
    await state.update_data(defense_ui_message_id=msg.message_id)


async def _finish_training(
    *,
    msg: types.Message,
    user_id: int,
    state: FSMContext,
    defense_session_store: DefenseSessionStore,
    study_progress_store: StudyProgressStore,
    session: DefenseSession | None,
) -> None:
    progress = await study_progress_store.get_progress(user_id)

    answered = len(session.answered_question_ids) if session else 0
    total = len(session.questions) if session else 0

    text = (
        "Тренировка завершена.\n\n"
        f"Отвечено: {answered} из {total}\n"
        f"🔥 Серия: {progress.current_streak} дн.\n"
        f"🏆 Лучший стрик: {progress.longest_streak} дн."
    )

    if session is not None:
        await defense_session_store.delete(user_id)

    await state.set_state(UserState.waiting_for_action)
    await _edit_existing_message(
        msg=msg,
        text=text,
        reply_markup=main_menu(has_context=True, content_kind="code"),
    )


@router.callback_query(F.data == "defense:start")
async def start_defense_training(
    c: types.CallbackQuery,
    state: FSMContext,
    defense_session_store: DefenseSessionStore,
    study_progress_store: StudyProgressStore,
) -> None:
    msg = require_callback_message(c)
    user = require_user(c.from_user)

    await c.answer()

    session = await defense_session_store.get(user.id)
    if session is None or not session.questions:
        await _edit_existing_message(
            msg=msg,
            text="Сейчас нет активной тренировки. Сначала сгенерируй вопросы для защиты.",
        )
        return

    if not session.training_started:
        session.training_started = True
        await defense_session_store.save(session)
        await study_progress_store.record_session_started(user.id)

    if session.active_question_index >= len(session.questions):
        session.active_question_index = 0

    await state.update_data(defense_hint_used_ids=[])
    await defense_session_store.save(session)
    await _show_current_question(
        msg=msg,
        state=state,
        session=session,
    )


@router.message(StateFilter(UserState.waiting_for_defense_answer), F.text)
async def handle_defense_answer(
    message: types.Message,
    state: FSMContext,
    context_manager: ContextManager,
    defense_session_store: DefenseSessionStore,
    study_progress_store: StudyProgressStore,
    evaluate_defense_answer_use_case: EvaluateDefenseAnswerUseCase,
) -> None:
    user = require_user(message.from_user)
    answer_text = (message.text or "").strip()

    session = await defense_session_store.get(user.id)
    if session is None or not session.questions:
        await state.set_state(UserState.waiting_for_code)
        await _safe_delete_message(message)
        await _render_into_ui_message(
            message=message,
            state=state,
            text="Активная тренировка не найдена. Сначала снова сгенерируй вопросы для защиты.",
            reply_markup=None,
        )
        return

    if len(answer_text) < 8:
        await _safe_delete_message(message)
        await _render_into_ui_message(
            message=message,
            state=state,
            text=_render_question(session, notice_text="Ответ пока слишком короткий. Попробуй чуть конкретнее."),
            reply_markup=await _question_reply_markup(state=state, session=session),
        )
        return

    context = await context_manager.get_context(user.id)
    if context is None or not context.code:
        await state.set_state(UserState.waiting_for_code)
        await _safe_delete_message(message)
        await _render_into_ui_message(
            message=message,
            state=state,
            text="Контекст кода не найден. Сначала снова отправь код.",
            reply_markup=None,
        )
        return

    question = _current_question(session)
    if question is None:
        await _safe_delete_message(message)
        return

    was_retry = question.question_id in session.answered_question_ids
    bot = message.bot
    assert bot is not None
    async with ChatActionSender.typing(bot=bot, chat_id=message.chat.id):
        review = await evaluate_defense_answer_use_case.execute(
            code=context.code,
            language=context.language,
            question_text=question.text,
            category=question.category,
            answer_text=answer_text,
            expected_points=question.expected_points,
        )

    if question.question_id not in session.answered_question_ids:
        session.answered_question_ids.append(question.question_id)

    await defense_session_store.save(session)

    await study_progress_store.record_answer(
        user_id=user.id,
        question_key=_question_key(code=context.code, question=question),
        category=review.category,
        total_score=review.total_score,
        label=review.label,
        weight=getattr(session, "progress_weight", 1.0),
    )

    progress = await study_progress_store.get_progress(user.id)
    review_markup = await _review_reply_markup(state=state, session=session)

    await _safe_delete_message(message)
    await state.set_state(UserState.waiting_for_action)
    await _render_into_ui_message(
        message=message,
        state=state,
        text=_build_feedback_text(
            label=review.label,
            strengths=review.strengths,
            missing_points=review.missing_points,
            improved_answer_hint=review.improved_answer_hint,
            was_retry=was_retry,
            current_streak=progress.current_streak,
        ),
        reply_markup=review_markup,
    )


@router.callback_query(F.data == "defense:prev")
async def previous_defense_question(
    c: types.CallbackQuery,
    state: FSMContext,
    defense_session_store: DefenseSessionStore,
) -> None:
    msg = require_callback_message(c)
    user = require_user(c.from_user)

    await c.answer()

    session = await defense_session_store.get(user.id)
    if session is None or not session.questions:
        await _edit_existing_message(
            msg=msg,
            text="Сейчас нет активной тренировки. Сначала сгенерируй вопросы для защиты.",
        )
        return

    total = len(session.questions)
    session.active_question_index = (session.active_question_index - 1) % total
    await defense_session_store.save(session)

    await _show_current_question(
        msg=msg,
        state=state,
        session=session,
    )


@router.callback_query(F.data == "defense:next")
async def next_defense_question(
    c: types.CallbackQuery,
    state: FSMContext,
    defense_session_store: DefenseSessionStore,
) -> None:
    msg = require_callback_message(c)
    user = require_user(c.from_user)

    await c.answer()

    session = await defense_session_store.get(user.id)
    if session is None or not session.questions:
        await _edit_existing_message(
            msg=msg,
            text="Сейчас нет активной тренировки. Сначала сгенерируй вопросы для защиты.",
        )
        return

    total = len(session.questions)
    session.active_question_index = (session.active_question_index + 1) % total
    await defense_session_store.save(session)

    await _show_current_question(
        msg=msg,
        state=state,
        session=session,
    )


@router.callback_query(F.data == "defense:retry")
async def retry_defense_answer(
    c: types.CallbackQuery,
    state: FSMContext,
    defense_session_store: DefenseSessionStore,
) -> None:
    msg = require_callback_message(c)
    user = require_user(c.from_user)

    await c.answer()

    session = await defense_session_store.get(user.id)
    if session is None or not session.questions:
        await _edit_existing_message(
            msg=msg,
            text="Сейчас нет активной тренировки. Сначала сгенерируй вопросы для защиты.",
        )
        return

    await _show_current_question(
        msg=msg,
        state=state,
        session=session,
        notice_text="Попробуй еще раз — короче, точнее и с привязкой к коду.",
    )


@router.callback_query(F.data == "defense:hint")
async def defense_hint(
    c: types.CallbackQuery,
    state: FSMContext,
    defense_session_store: DefenseSessionStore,
) -> None:
    msg = require_callback_message(c)
    user = require_user(c.from_user)

    await c.answer()

    session = await defense_session_store.get(user.id)
    if session is None or not session.questions:
        await _edit_existing_message(
            msg=msg,
            text="Сейчас нет активной тренировки. Сначала сгенерируй вопросы для защиты.",
        )
        return

    question = _current_question(session)
    if question is None:
        await _edit_existing_message(
            msg=msg,
            text="Не удалось найти активный вопрос.",
        )
        return

    await _mark_hint_used(state=state, question_id=question.question_id)

    bot = msg.bot
    assert bot is not None

    async with ChatActionSender.typing(bot=bot, chat_id=msg.chat.id):
        await asyncio.sleep(0.8)

    await _show_current_question(
        msg=msg,
        state=state,
        session=session,
        hint_text=_hint_for_question(question),
    )


@router.callback_query(F.data == "defense:finish")
async def finish_defense_training(
    c: types.CallbackQuery,
    state: FSMContext,
    defense_session_store: DefenseSessionStore,
    study_progress_store: StudyProgressStore,
) -> None:
    msg = require_callback_message(c)
    user = require_user(c.from_user)

    await c.answer()

    session = await defense_session_store.get(user.id)
    await _finish_training(
        msg=msg,
        user_id=user.id,
        state=state,
        defense_session_store=defense_session_store,
        study_progress_store=study_progress_store,
        session=session,
    )
    await state.set_state(UserState.waiting_for_code)
