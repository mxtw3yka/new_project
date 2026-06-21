from pathlib import PurePosixPath
from typing import Any

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from application.dto.profile_history import HistoryEntry
from feedback.log_feedback import BAD_FEEDBACK_REASONS
from prompts import MODES, get_mode_by_key_or_title


def get_mode_names():
    return [mode_data.get("title", mode_key).strip() for mode_key, mode_data in MODES.items()]


def _build_action_rows(
    mode_key_or_title: str, row_width: int = 2
) -> list[list[InlineKeyboardButton]]:
    mode_data = get_mode_by_key_or_title(mode_key_or_title)
    actions = mode_data.get("actions", {})

    rows = []
    row = []

    for key, data in actions.items():
        text = data.get("button_text", key).strip()
        row.append(InlineKeyboardButton(text=text, callback_data=f"action:{key.strip()}"))

        if len(row) == row_width:
            rows.append(row)
            row = []

    if row:
        rows.append(row)

    return rows


def main_menu(
    has_context: bool = False,
    content_kind: str | None = None,
) -> InlineKeyboardMarkup:
    keyboard = [
        [
            InlineKeyboardButton(text="📎 Загрузить файл", callback_data="upload_file"),
            InlineKeyboardButton(text="📂 Текущий код", callback_data="my_code"),
        ],
        [
            InlineKeyboardButton(text="❓ Помощь", callback_data="help"),
        ],
        [
            InlineKeyboardButton(text="👤 Профиль", callback_data="profile")
        ]
    ]

    if has_context:
        normalized_kind = (content_kind or "code").strip().lower()

        if normalized_kind == "code":
            analysis_rows = [
                [
                    InlineKeyboardButton(
                        text="🔍 Анализ проблем", callback_data="analysis:code_review"
                    ),
                    InlineKeyboardButton(
                        text="⚡ Оптимизировать", callback_data="analysis:optimization"
                    ),
                ],
                [
                    InlineKeyboardButton(
                        text="🤔 Как это работает?",
                        callback_data="analysis:explain",
                    ),
                    InlineKeyboardButton(
                        text="📝 Прокомментировать",
                        callback_data="analysis:comments",
                    ),
                ],
                [
                    InlineKeyboardButton(
                        text="🎓 Подготовка к защите",
                        callback_data="action:defense_questions",
                    ),
                ],
            ]
        else:
            kind_to_mode = {
                "diff": "diff_review",
                "log": "log_analysis",
                "config": "config_review",
                "json_data": "json_analysis",
            }
            mode_key = kind_to_mode.get(normalized_kind, "code_review")
            analysis_rows = _build_action_rows(mode_key)

        keyboard = analysis_rows + keyboard

    return InlineKeyboardMarkup(inline_keyboard=keyboard)


def quick_analysis_keyboard(show_defense_button: bool = False) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(text="🔍 Анализ проблем", callback_data="analysis:code_review"),
            InlineKeyboardButton(text="⚡ Оптимизировать", callback_data="analysis:optimization"),
        ],
        [
            InlineKeyboardButton(text="🤔 Как это работает?", callback_data="analysis:explain"),
            InlineKeyboardButton(text="📝 Прокомментировать", callback_data="analysis:comments"),
        ],
    ]

    if show_defense_button:
        rows.append(
            [
                InlineKeyboardButton(
                    text="🎓 Вопросы для защиты",
                    callback_data="action:defense_questions",
                )
            ]
        )

    rows.append(
        [InlineKeyboardButton(text="🔙 В главное меню", callback_data="back_main")]
    )

    return InlineKeyboardMarkup(inline_keyboard=rows)


def quick_actions_keyboard(
    mode_key_or_title: str,
    show_defense_button: bool = False,
) -> InlineKeyboardMarkup:
    buttons = _build_action_rows(mode_key_or_title)

    if show_defense_button:
        buttons.append(
            [
                InlineKeyboardButton(
                    text="🎓 Вопросы для защиты",
                    callback_data="action:defense_questions",
                )
            ]
        )

    buttons.append([InlineKeyboardButton(text="🏠 В меню", callback_data="back_main")])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def defense_start_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="▶️ Начать", callback_data="defense:start")],
            [InlineKeyboardButton(text="🏠 В меню", callback_data="back_main")],
        ]
    )


def defense_question_keyboard(*, show_hint: bool = True) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(text="◀️", callback_data="defense:prev"),
            InlineKeyboardButton(text="▶️", callback_data="defense:next"),
        ],
    ]

    if show_hint:
        rows.append(
            [InlineKeyboardButton(text="💡 Подсказка", callback_data="defense:hint")]
        )

    rows.append(
        [InlineKeyboardButton(text="🏁 Закончить", callback_data="defense:finish")]
    )

    return InlineKeyboardMarkup(inline_keyboard=rows)


def defense_review_keyboard(*, show_hint: bool = True) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(text="◀️", callback_data="defense:prev"),
            InlineKeyboardButton(text="🔁 Ответить еще раз", callback_data="defense:retry"),
            InlineKeyboardButton(text="▶️", callback_data="defense:next"),
        ],
    ]

    if show_hint:
        rows.append(
            [InlineKeyboardButton(text="💡 Подсказка", callback_data="defense:hint")]
        )

    rows.append(
        [InlineKeyboardButton(text="🏁 Закончить", callback_data="defense:finish")]
    )

    return InlineKeyboardMarkup(inline_keyboard=rows)


def cancel_inline_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="❌ Отмена", callback_data="cancel")]]
    )


def feedback_kb(message_id: int | None = None) -> InlineKeyboardMarkup:
    if message_id:
        return InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    InlineKeyboardButton(text="👍", callback_data=f"feedback_good_{message_id}"),
                    InlineKeyboardButton(text="👎", callback_data=f"feedback_bad_{message_id}"),
                ]
            ]
        )
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="👍", callback_data="feedback_good"),
                InlineKeyboardButton(text="👎", callback_data="feedback_bad"),
            ]
        ]
    )


def my_code_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🗑 Очистить контекст", callback_data="clear_code")],
            [InlineKeyboardButton(text="🏠 В меню", callback_data="back_main")],
        ]
    )


def _short_archive_name(name: str, limit: int = 28) -> str:
    base = PurePosixPath(name).name or name
    if len(base) <= limit:
        return base
    return base[: limit - 3] + "..."


def my_code_with_archive_kb(
    current_filename: str | None = None,
    archive_files: list[Any] | None = None,
    archive_name: str | None = None,
) -> InlineKeyboardMarkup:
    keyboard = []

    if archive_files:
        items = list(enumerate(archive_files))

        if current_filename is not None:
            items.sort(key=lambda item: item[1][0] != current_filename)

        file_buttons = []
        for idx, (name, content) in items:
            short_name = _short_archive_name(name)
            button_text = f"📄 {short_name}"
            if current_filename is not None and name == current_filename:
                button_text = f"✅ {short_name}"

            file_buttons.append(
                InlineKeyboardButton(
                    text=button_text,
                    callback_data=f"switch_file_idx:{idx}",
                )
            )

        if len(file_buttons) <= 8:
            for i in range(0, len(file_buttons), 2):
                keyboard.append(file_buttons[i:i + 2])
        else:
            for button in file_buttons[:12]:
                keyboard.append([button])

            if len(file_buttons) > 12:
                keyboard.append(
                    [
                        InlineKeyboardButton(
                            text=f"📦 Ещё файлов: {len(file_buttons) - 12}",
                            callback_data="choose_file_from_archive",
                        )
                    ]
                )

    keyboard.append([InlineKeyboardButton(text="🗑 Очистить контекст", callback_data="clear_code")])
    keyboard.append([InlineKeyboardButton(text="🏠 В меню", callback_data="back_main")])
    return InlineKeyboardMarkup(inline_keyboard=keyboard)


def feedback_reasons_kb(message_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=BAD_FEEDBACK_REASONS["wrong_intent"],
                    callback_data=f"feedback_reason:{message_id}:wrong_intent",
                ),
                InlineKeyboardButton(
                    text=BAD_FEEDBACK_REASONS["too_shallow"],
                    callback_data=f"feedback_reason:{message_id}:too_shallow",
                ),
            ],
            [
                InlineKeyboardButton(
                    text=BAD_FEEDBACK_REASONS["hallucination"],
                    callback_data=f"feedback_reason:{message_id}:hallucination",
                ),
                InlineKeyboardButton(
                    text=BAD_FEEDBACK_REASONS["too_long"],
                    callback_data=f"feedback_reason:{message_id}:too_long",
                ),
            ],
            [
                InlineKeyboardButton(
                    text=BAD_FEEDBACK_REASONS["bad_format"],
                    callback_data=f"feedback_reason:{message_id}:bad_format",
                ),
            ],
            [
                InlineKeyboardButton(
                    text=BAD_FEEDBACK_REASONS["other"],
                    callback_data=f"feedback_reason:{message_id}:other",
                ),
            ],
        ]
    )


def feedback_thanks_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="↩️ В главное меню", callback_data="feedback_back_to_menu")]
        ]
    )


def profile_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🕘 История", callback_data="profile_history")],
            [InlineKeyboardButton(text="💳 Лимиты", callback_data="profile_limits")],
            [InlineKeyboardButton(text="⭐ Подписка", callback_data="profile_subscription")],
            [InlineKeyboardButton(text="🏠 В меню", callback_data="back_main")],
            [InlineKeyboardButton(text="📈 Прогресс", callback_data="profile_progress")]
        ]
    )


def profile_history_kb(entries: list[HistoryEntry]) -> InlineKeyboardMarkup:
    rows = []

    for entry in entries[:10]:
        rows.append([
            InlineKeyboardButton(
                text=f"📄 {entry.action_title}",
                callback_data=f"history_open:{entry.entry_id}",
            )
        ])

    rows.append([InlineKeyboardButton(text="🔙 Назад", callback_data="profile")])

    return InlineKeyboardMarkup(inline_keyboard=rows)


def profile_secondary_kb(back_to: str = "profile") -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🔙 Назад", callback_data=back_to)],
        ]
    )
