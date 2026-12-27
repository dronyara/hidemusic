"""The card background from a chat photo and the monthly recap."""

import io
import json
import logging
from contextlib import suppress

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command
from aiogram.types import (
    BufferedInputFile, CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message,
)

from .. import wrapped
from ..db import Database
from ..sharing import Sharing
from ..statcards import NoData

log = logging.getLogger(__name__)
router = Router()


def _name(user) -> str:
    return user.first_name or (f"@{user.username}" if user.username else "кто-то")


# a photo in the chat → the «Своя» card background (works where the Mini App can't pick files)
_pending_backgrounds: dict[int, str] = {}


@router.message(F.photo, F.chat.type == "private")
async def on_photo(message: Message) -> None:
    _pending_backgrounds[message.from_user.id] = message.photo[-1].file_id
    await message.reply("Сделать это фоном для карточки «сейчас слушаю»?", reply_markup=InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="🖼 Сделать фоном", callback_data="bgset")]]))


@router.callback_query(F.data.regexp(r"^friend:(accept|decline):[0-9]{1,18}$"))
async def friend_answer(call: CallbackQuery, sharing: Sharing) -> None:
    message = call.message
    # Telegram may omit the original message or return InaccessibleMessage.
    # The pending row's recipient and the callback sender authorize the action.
    if message is not None and message.chat.type != "private":
        await call.answer("Ответить можно только в личном чате с ботом", show_alert=True)
        return
    editable = isinstance(message, Message) and message.chat.id == call.from_user.id
    _, action, key = call.data.split(":")
    try:
        await sharing.friends.request(call.from_user.id, {"action": action, "id": -int(key)})
    except ValueError:
        await call.answer("Заявка уже недоступна", show_alert=True)
        if editable:
            with suppress(TelegramBadRequest):
                await message.edit_reply_markup(reply_markup=None)
        return
    status = "✅ Теперь вы друзья" if action == "accept" else "Заявка отклонена"
    await call.answer(status)
    if not editable:
        return
    with suppress(TelegramBadRequest):
        await message.edit_text(f"{message.html_text}\n\n<b>{status}</b>", reply_markup=None)


@router.callback_query(F.data == "bgset")
async def on_set_background(call: CallbackQuery, bot: Bot, db: Database, sharing: Sharing) -> None:
    file_id = _pending_backgrounds.pop(call.from_user.id, None)
    if not file_id:
        await call.answer("Пришли фото ещё раз", show_alert=True)
        return
    buf = io.BytesIO()
    await bot.download(file_id, destination=buf)
    await sharing.save_background(call.from_user.id, buf.getvalue())
    style = await sharing.card_style(call.from_user.id)
    style["bg"] = "image"
    await db.set_user(call.from_user.id, card_theme="custom", card_style=json.dumps(style))
    await call.answer("Готово")
    with suppress(TelegramBadRequest, AttributeError):
        await call.message.edit_text("🖼 Фон карточки обновлён. Размытие и затемнение — в приложении: Настройки → Карточка → «Своя»")


# «Итоги месяца»: from stats.fm, else from what the user downloaded here
@router.message(Command("wrapped", "itogi"))
async def cmd_wrapped(message: Message, bot: Bot, db: Database, sharing: Sharing) -> None:
    await bot.send_chat_action(message.chat.id, "upload_photo")
    db_user = await db.get_user(message.from_user.id)
    try:
        card = await sharing.stats.make(db_user, _name(message.from_user), "month")
        await message.answer_photo(BufferedInputFile(card.jpeg, "recap.jpg"), caption=card.caption)
        return
    except NoData:
        pass
    result = await wrapped.picture(db, sharing, message.from_user.id, _name(message.from_user))
    if not result:
        await message.answer("📊 Для итогов подключи stats.fm в приложении (Настройки) или скачай хотя бы пару треков")
        return
    jpeg, recap = result
    me = await bot.me()
    await message.answer_photo(BufferedInputFile(jpeg, "recap.jpg"), caption=wrapped.caption(recap, me.username))
