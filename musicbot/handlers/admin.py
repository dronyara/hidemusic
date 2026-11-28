"""/admin: stats, broadcasts and bans. Only for ids in ADMIN_IDS."""

import asyncio
import logging
from html import escape

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramForbiddenError, TelegramRetryAfter
from aiogram.filters import Command, CommandObject
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from ..config import Config
from ..db import Database
from ..middlewares import Users

log = logging.getLogger(__name__)
router = Router()

ADMIN_HELP = (
    "\n\n<b>Команды</b>\n"
    "/broadcast — ответь им на сообщение, чтобы разослать его всем\n"
    "/ban <code>id</code> · /unban <code>id</code>"
)


@router.message(Command("id"))
async def cmd_id(message: Message) -> None:
    await message.answer(f"Твой id: <code>{message.from_user.id}</code>")


@router.message(Command("admin"))
async def cmd_admin(message: Message, cfg: Config, db: Database) -> None:
    if message.from_user.id not in cfg.admin_ids:
        return
    s = await db.stats()
    top = "\n".join(f"{i}. {escape(t.full_title)} — {n}" for i, (t, n) in enumerate(s["top"], 1)) or "пока пусто"
    await message.answer(
        "🛠 <b>Админка</b>\n\n"
        f"👥 Пользователей: <b>{s['users']}</b> (новых: {s['new_day']} за сутки, {s['new_week']} за неделю)\n"
        f"🔥 Активных: {s['active_day']} за сутки, {s['active_week']} за неделю\n"
        f"⬇️ Скачиваний всего: {s['downloads']}\n"
        f"🎧 Прослушиваний за сутки: {s['listens_day']}\n"
        f"💾 Файлов в кэше: {s['files']} · 💿 плейлистов: {s['playlists']}\n"
        f"🚫 Забанено: {s['banned']}\n\n"
        f"<b>Топ недели</b>\n{top}" + ADMIN_HELP
    )


@router.message(Command("broadcast"))
async def cmd_broadcast(message: Message, cfg: Config, db: Database) -> None:
    if message.from_user.id not in cfg.admin_ids:
        return
    if not message.reply_to_message:
        await message.answer("Ответь командой /broadcast на сообщение, которое нужно разослать (текст, фото, что угодно)")
        return
    count = len(await db.all_user_ids())
    source = message.reply_to_message
    await message.answer(
        f"Разослать это сообщение {count} пользователям?",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="✅ Разослать", callback_data=f"bc:go:{source.chat.id}:{source.message_id}"),
            InlineKeyboardButton(text="Отмена", callback_data="bc:no"),
        ]]),
    )


@router.callback_query(F.data.startswith("bc:"))
async def on_broadcast(call: CallbackQuery, bot: Bot, cfg: Config, db: Database) -> None:
    if call.from_user.id not in cfg.admin_ids:
        await call.answer()
        return
    if call.data == "bc:no":
        await call.message.edit_text("Рассылка отменена")
        return
    _, _, chat_id, message_id = call.data.split(":")
    await call.answer("Поехали")
    await call.message.edit_text("📣 Рассылаю…")
    asyncio.create_task(_broadcast(bot, db, call.message, int(chat_id), int(message_id)))


async def _broadcast(bot: Bot, db: Database, status: Message, chat_id: int, message_id: int) -> None:
    sent = blocked = failed = 0
    users = await db.all_user_ids()
    for i, user_id in enumerate(users, 1):
        while True:
            try:
                await bot.copy_message(user_id, chat_id, message_id)
                sent += 1
            except TelegramRetryAfter as e:
                await asyncio.sleep(e.retry_after)
                continue
            except TelegramForbiddenError:
                blocked += 1
            except Exception:
                failed += 1
            break
        await asyncio.sleep(0.05)  # ~20 messages a second, under Telegram's limit
        if i % 200 == 0:
            await status.edit_text(f"📣 Рассылаю… {i}/{len(users)}")
    await status.edit_text(f"📣 Готово: доставлено {sent}, заблокировали бота {blocked}, ошибок {failed}")


@router.message(Command("ban", "unban"))
async def cmd_ban(message: Message, command: CommandObject, cfg: Config, db: Database, users: Users) -> None:
    if message.from_user.id not in cfg.admin_ids:
        return
    if not (command.args or "").strip().isdigit():
        await message.answer(f"Напиши id: <code>/{command.command} 123456789</code>")
        return
    user_id = int(command.args.strip())
    banned = command.command == "ban"
    await db.get_user(user_id)
    await db.set_user(user_id, banned=int(banned))
    await users.refresh_bans()
    await message.answer(f"{'🚫 Забанен' if banned else '✅ Разбанен'}: <code>{user_id}</code>")
