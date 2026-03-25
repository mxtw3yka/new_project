from aiogram import types
from aiogram.fsm.context import FSMContext
from aiogram.types import BufferedInputFile, InlineKeyboardButton, InlineKeyboardMarkup

DOWNLOAD_STATE_KEY = "downloadable_full_responses"


def build_full_response_download_kb(download_id: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="⬇️ Скачать ответ",
                    callback_data=f"download_full_response:{download_id}",
                )
            ]
        ]
    )


async def store_full_response_download(
    state: FSMContext,
    request_id: str,
    filename: str,
    content: str,
    mode_title: str | None = None,
    action_title: str | None = None,
) -> str:
    data = await state.get_data()
    stored = data.get(DOWNLOAD_STATE_KEY, {})

    stored[request_id] = {
        "filename": filename,
        "content": content,
        "mode_title": mode_title,
        "action_title": action_title,
    }

    await state.update_data(
        **{
            DOWNLOAD_STATE_KEY: stored,
            "active_response_id": request_id,
        }
    )
    return request_id


async def handle_full_response_download_callback(
    callback: types.CallbackQuery,
    state: FSMContext,
) -> None:
    if not callback.data:
        await callback.answer("Некорректный запрос", show_alert=True)
        return

    download_id = callback.data.split(":", 1)[1]

    data = await state.get_data()
    active_response_id = data.get("active_response_id")

    if download_id != active_response_id:
        await callback.answer(
            "Это файл от предыдущего ответа. Он уже неактуален.",
            show_alert=True,
        )
        return

    stored = data.get(DOWNLOAD_STATE_KEY, {})
    item = stored.get(download_id)

    if not item:
        await callback.answer("Файл больше недоступен", show_alert=True)
        return

    if callback.message is None:
        await callback.answer("Не удалось отправить файл", show_alert=True)
        return

    document = BufferedInputFile(
        file=item["content"].encode("utf-8"),
        filename=item["filename"],
    )

    sent = await callback.message.answer_document(
        document=document,
        caption=(
            f"📄 `{item['filename']}`\n"
            f"*Режим:* {item.get('mode_title') or 'Неизвестно'}\n"
            f"*Действие:* {item.get('action_title') or 'Неизвестно'}"
        ),
        parse_mode="Markdown",
    )

    await state.update_data(last_download_message_id=sent.message_id)
    await callback.answer("Файл отправлен")