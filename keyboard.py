from typing import Any

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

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
            InlineKeyboardButton(text="📁 Мой код", callback_data="my_code"),
        ],
        [
            InlineKeyboardButton(text="❓ Помощь", callback_data="help"),
        ],
    ]

    if has_context:
        normalized_kind = (content_kind or "code").strip().lower()

        if normalized_kind == "code":
            analysis_rows = [
                [
                    InlineKeyboardButton(
                        text="🔍 Ревью кода", callback_data="analysis:code_review"
                    ),
                    InlineKeyboardButton(
                        text="⚡ Оптимизация", callback_data="analysis:optimization"
                    ),
                ],
                [
                    InlineKeyboardButton(text="🧠 Объяснить код", callback_data="analysis:explain"),
                    InlineKeyboardButton(text="📝 Комментарии", callback_data="analysis:comments"),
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


def quick_analysis_keyboard() -> InlineKeyboardMarkup:
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="🔍 Ревью", callback_data="analysis:code_review"),
                InlineKeyboardButton(text="⚡ Оптимизация", callback_data="analysis:optimization"),
            ],
            [
                InlineKeyboardButton(text="🧠 Объяснить", callback_data="analysis:explain"),
                InlineKeyboardButton(text="📝 Комментарии", callback_data="analysis:comments"),
            ],
            [
                InlineKeyboardButton(text="🔙 В главное меню", callback_data="back_main"),
            ],
        ]
    )
    return kb


def quick_actions_keyboard(mode_key_or_title: str) -> InlineKeyboardMarkup:
    buttons = _build_action_rows(mode_key_or_title)
    buttons.append([InlineKeyboardButton(text="🔙 В главное меню", callback_data="back_main")])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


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
            [InlineKeyboardButton(text="🔄 Очистить", callback_data="clear_code")],
            [InlineKeyboardButton(text="🔙 Назад", callback_data="back_main")],
        ]
    )

def my_code_with_archive_kb(
    current_filename: str | None = None,
    archive_files: list[Any] | None = None,
    archive_name: str | None = None,
) -> InlineKeyboardMarkup:
    keyboard = []
    if archive_files:
        for idx, (name, content) in enumerate(archive_files):
            button_text = f"📄 {name}"
            if current_filename is not None and name == current_filename:
                button_text = f"✅ {name}"
            keyboard.append(
                [InlineKeyboardButton(text=button_text, callback_data=f"switch_file_idx:{idx}")]
            )

    keyboard.append([InlineKeyboardButton(text="🔄 Очистить", callback_data="clear_code")])
    keyboard.append([InlineKeyboardButton(text="🔙 Назад", callback_data="back_main")])

    return InlineKeyboardMarkup(inline_keyboard=keyboard)


def _build_code_download_kb(download_id: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="⬇️ Скачать код", callback_data=f"download_code_block:{download_id}"
                )
            ]
        ]
    )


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
