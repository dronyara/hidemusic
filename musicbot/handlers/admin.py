"""/admin: interactive admin panel, user management, cache tools, and broadcasts. Only for ADMIN_IDS."""

import asyncio
import logging
import time
from contextlib import suppress
from html import escape

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError, TelegramRetryAfter
from aiogram.filters import Command, CommandObject
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from ..config import Config
from ..db import Database
from ..middlewares import Users
from ..models import SOURCES
from ..service import Music

log = logging.getLogger(__name__)
router = Router()
STARTED_AT = time.time()
USERS_PER_PAGE = 8
_bg_tasks: set[asyncio.Task] = set()


def _fmt_uptime(seconds: float) -> str:
    s = int(seconds)
    days, s = divmod(s, 86400)
    hours, s = divmod(s, 3600)
    mins, _ = divmod(s, 60)
    parts = []
    if days:
        parts.append(f"{days}д")
    if hours or days:
        parts.append(f"{hours}ч")
    parts.append(f"{mins}м")
    return " ".join(parts)


def _fmt_ago(ts: int | None) -> str:
    if not ts:
        return "—"
    diff = max(0, int(time.time()) - ts)
    if diff < 60:
        return "только что"
    if diff < 3600:
        return f"{diff // 60} мин назад"
    if diff < 86400:
        return f"{diff // 3600} ч назад"
    return f"{diff // 86400} дн назад"


def _admin_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(text="🔄 Обновить", callback_data="adm:home"),
            InlineKeyboardButton(text="👥 Пользователи", callback_data="adm:users:0"),
        ],
        [InlineKeyboardButton(text="💬 Обратная связь", callback_data="fb:list:new:0")],
        [InlineKeyboardButton(text="🎁 Заявки на подарки", callback_data="adm:gifts:0")],
        [
            InlineKeyboardButton(text="🔥 Топ недели", callback_data="adm:top"),
            InlineKeyboardButton(text="⚙️ Система", callback_data="adm:sys"),
        ],
        [
            InlineKeyboardButton(text="🧹 Очистить кэш файлов", callback_data="adm:cache:ask"),
        ],
    ])


async def _dashboard_text(db: Database) -> str:
    s = await db.stats(top_limit=5)
    mb = s["db_bytes"] / (1024 * 1024)
    return (
        "🛠 <b>Админ-панель HideMusic</b>\n\n"
        f"👥 Пользователей: <b>{s['users']}</b> (+{s['new_day']} / 24ч · +{s['new_week']} / 7д)\n"
        f"🔥 Активных: <b>{s['active_day']}</b> за 24ч · <b>{s['active_week']}</b> за 7д\n"
        f"⬇️ Скачиваний: <b>{s['downloads']}</b> · 🃏 Карточек: <b>{s['cards_sent']}</b>\n"
        f"🎧 Прослушиваний: <b>{s['listens_day']}</b> / 24ч · <b>{s['listens_week']}</b> / 7д\n"
        f"🔗 Подключено: stats.fm <b>{s['linked_statsfm']}</b> · LB <b>{s['linked_lb']}</b> · Скробблер <b>{s['linked_push']}</b>\n"
        f"💾 Кэш файлов: <b>{s['files']}</b> · 💿 Плейлистов: <b>{s['playlists']}</b> · БД: <b>{mb:.1f} МБ</b>\n"
        f"🚫 Забанено: <b>{s['banned']}</b> · ⏱ Аптайм: <b>{_fmt_uptime(time.time() - STARTED_AT)}</b>\n\n"
        "<b>Команды:</b>\n"
        "<code>/user id|@ник|имя</code> — карточка юзера\n"
        "<code>/broadcast</code> (ответом на сообщение) — рассылка\n"
        "<code>/ban id</code> · <code>/unban id</code>"
    )


def _user_detail(u: dict) -> tuple[str, InlineKeyboardMarkup]:
    uname = f"@{u['username']}" if u.get("username") else "нет"
    links = []
    if u.get("statsfm"):
        links.append(f"stats.fm: <code>{escape(u['statsfm'])}</code>")
    if u.get("listenbrainz"):
        links.append(f"LB: <code>{escape(u['listenbrainz'])}</code>")
    if u.get("lastfm"):
        links.append(f"Last.fm: <code>{escape(u['lastfm'])}</code>")
    if u.get("push_token"):
        links.append("Скробблер/Shortcut: ✅")
    status = "🚫 Забанен" if u.get("banned") else "✅ Активен"
    text = (
        f"👤 <b>{escape(u.get('name') or 'Без имени')}</b> ({uname})\n"
        f"🆔 <code>{u['id']}</code> · {status}\n"
        f"⬇️ Скачиваний: <b>{u.get('downloads', 0)}</b>\n"
        f"🕒 Был в сети: <b>{_fmt_ago(u.get('last_seen'))}</b>\n"
        f"📱 Платформа: <b>{escape(u.get('platform') or '—')}</b>\n"
        f"🔗 Источники: {', '.join(links) if links else 'нет'}"
    )
    uid = u["id"]
    toggle = InlineKeyboardButton(
        text="✅ Разбанить" if u.get("banned") else "🚫 Забанить",
        callback_data=f"adm:ban:{uid}:{0 if u.get('banned') else 1}",
    )
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [toggle],
        [
            InlineKeyboardButton(text="👥 К списку", callback_data="adm:users:0"),
            InlineKeyboardButton(text="◀️ Главная", callback_data="adm:home"),
        ],
    ])
    return text, kb


async def _users_page(db: Database, page: int) -> tuple[str, InlineKeyboardMarkup]:
    rows, total = await db.admin_users(limit=USERS_PER_PAGE, offset=page * USERS_PER_PAGE)
    pages = max(1, (total + USERS_PER_PAGE - 1) // USERS_PER_PAGE)
    page = max(0, min(page, pages - 1))
    lines = [f"👥 <b>Пользователи</b> ({total}, стр. {page + 1}/{pages})\n"]
    buttons: list[list[InlineKeyboardButton]] = []
    for u in rows:
        flag = "🚫 " if u.get("banned") else ""
        name = u.get("name") or u.get("username") or str(u["id"])
        uname = f" @{u['username']}" if u.get("username") else ""
        lines.append(f"{flag}<b>{escape(name)}</b>{escape(uname)} · <code>{u['id']}</code> · ⬇️{u.get('downloads', 0)} · {_fmt_ago(u.get('last_seen'))}")
        buttons.append([InlineKeyboardButton(text=f"{flag}{name[:26]} (⬇️{u.get('downloads', 0)})", callback_data=f"adm:u:{u['id']}")])
    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton(text="⬅️", callback_data=f"adm:users:{page - 1}"))
    if page + 1 < pages:
        nav.append(InlineKeyboardButton(text="➡️", callback_data=f"adm:users:{page + 1}"))
    if nav:
        buttons.append(nav)
    buttons.append([InlineKeyboardButton(text="◀️ Главная", callback_data="adm:home")])
    return "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=buttons)


async def _edit(call: CallbackQuery, text: str, kb: InlineKeyboardMarkup) -> None:
    with suppress(TelegramBadRequest):
        await call.message.edit_text(text, reply_markup=kb)


@router.message(Command("id"))
async def cmd_id(message: Message) -> None:
    await message.answer(f"Твой id: <code>{message.from_user.id}</code>")


async def _gift_page(db: Database, uid: int, page: int):
    from ..web.gifts import event

    data = await event(db.path, uid, True, {"action": "entries", "page": page})
    page = data["page"]
    status = "Розыгрыш завершён" if data["done"] else f"Порог — {data['goal']} участников"
    lines = [f"🎁 <b>Заявки на подарки · {data['total']}</b>",
             f"Участвуют: {data['count']} · {status}"]
    if not data["items"]:
        lines.append("Пока никто не оставил желание.")
    for row in data["items"]:
        name = escape((row["name"] or "Участник")[:64])
        tag = " @" + escape(row["username"]) if row["username"] else ""
        mark = "🏆 " if row["winner"] else "🚫 " if row["banned"] else ""
        lines.append(f'{mark}<b>{name}</b>{tag} · <code>{row["id"]}</code>\n{escape(row["wish"])}')
    nav = []
    if page:
        nav.append(InlineKeyboardButton(text="←", callback_data=f"adm:gifts:{page-1}"))
    nav.append(InlineKeyboardButton(text=f"🔄 {page+1}/{data['pages']}", callback_data=f"adm:gifts:{page}"))
    if page + 1 < data["pages"]:
        nav.append(InlineKeyboardButton(text="→", callback_data=f"adm:gifts:{page+1}"))
    return "\n\n".join(lines), InlineKeyboardMarkup(inline_keyboard=[
        nav, [InlineKeyboardButton(text="✉️ Письма и розыгрыш", callback_data="mail:home")],
        [InlineKeyboardButton(text="◀️ Главная", callback_data="adm:home")]])


@router.message(Command("gifts"))
async def cmd_gifts(message: Message, cfg: Config, db: Database) -> None:
    if message.chat.type != "private" or message.from_user.id not in cfg.admin_ids:
        return
    text, kb = await _gift_page(db, message.from_user.id, 0)
    await message.answer(text, reply_markup=kb, disable_web_page_preview=True)


@router.message(Command("admin"))
async def cmd_admin(message: Message, cfg: Config, db: Database) -> None:
    if message.from_user.id not in cfg.admin_ids:
        return
    await message.answer(await _dashboard_text(db), reply_markup=_admin_kb())


@router.message(Command("user"))
async def cmd_user(message: Message, command: CommandObject, cfg: Config, db: Database) -> None:
    if message.from_user.id not in cfg.admin_ids:
        return
    q = (command.args or "").strip()
    if not q:
        await message.answer("Напиши id, @username или имя: <code>/user 123456789</code>")
        return
    u = await db.find_user(q)
    if not u:
        await message.answer("😔 Пользователь не найден")
        return
    text, kb = _user_detail(u)
    await message.answer(text, reply_markup=kb)


@router.callback_query(F.data.startswith("adm:"))
async def on_admin_cb(call: CallbackQuery, cfg: Config, db: Database, music: Music, users: Users) -> None:
    if call.from_user.id not in cfg.admin_ids:
        await call.answer()
        return
    parts = call.data.split(":")
    action = parts[1]

    if action == "home":
        await _edit(call, await _dashboard_text(db), _admin_kb())
        await call.answer()
    elif action == "gifts":
        if not call.message or call.message.chat.type != "private" or call.message.chat.id != call.from_user.id:
            await call.answer("Открой /gifts в личном чате с ботом", show_alert=True)
            return
        text, kb = await _gift_page(db, call.from_user.id, int(parts[2]))
        with suppress(TelegramBadRequest):
            await call.message.edit_text(text, reply_markup=kb, disable_web_page_preview=True)
        await call.answer("Список обновлён")
    elif action == "users":
        page = int(parts[2]) if len(parts) > 2 else 0
        text, kb = await _users_page(db, page)
        await _edit(call, text, kb)
        await call.answer()
    elif action == "u":
        uid = int(parts[2])
        u = await db.get_user_if_exists(uid)
        if not u:
            await call.answer("Не найден", show_alert=True)
            return
        text, kb = _user_detail(u)
        await _edit(call, text, kb)
        await call.answer()
    elif action == "ban":
        uid, banned = int(parts[2]), int(parts[3])
        if uid == call.from_user.id and banned:
            await call.answer("Себя банить не надо 🙂", show_alert=True)
            return
        if not await db.get_user_if_exists(uid):
            await call.answer("Пользователь не найден", show_alert=True)
            return
        await db.set_user(uid, banned=banned)
        await users.refresh_bans()
        u = await db.get_user_if_exists(uid)
        if u:
            text, kb = _user_detail(u)
            await _edit(call, text, kb)
        await call.answer("🚫 Забанен" if banned else "✅ Разбанен")
    elif action == "top":
        s = await db.stats(top_limit=10)
        lines = [f"{i}. <b>{escape(t.full_title)}</b> — {n}" for i, (t, n) in enumerate(s["top"], 1)]
        text = "🔥 <b>Топ треков за неделю</b>\n\n" + ("\n".join(lines) if lines else "пока пусто")
        kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="◀️ Главная", callback_data="adm:home")]])
        await _edit(call, text, kb)
        await call.answer()
    elif action == "sys":
        s = await db.stats(top_limit=1)
        mb = s["db_bytes"] / (1024 * 1024)
        srcs = ", ".join(SOURCES[c][0] for c in music.enabled_sources())
        active_dl = sum(music.busy.values())
        text = (
            "⚙️ <b>Система</b>\n\n"
            f"⏱ Аптайм: <b>{_fmt_uptime(time.time() - STARTED_AT)}</b>\n"
            f"🔎 Источники: <b>{escape(srcs)}</b>\n"
            f"⬇️ Активных загрузок: <b>{active_dl}</b>\n"
            f"💾 Файлов в кэше: <b>{s['files']}</b>\n"
            f"🗄 Размер БД: <b>{mb:.2f} МБ</b>\n"
            f"👮 Админов: <b>{len(cfg.admin_ids)}</b>"
        )
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🔄 Обновить", callback_data="adm:sys")],
            [InlineKeyboardButton(text="◀️ Главная", callback_data="adm:home")],
        ])
        await _edit(call, text, kb)
        await call.answer()
    elif action == "cache":
        step = parts[2] if len(parts) > 2 else "ask"
        if step == "ask":
            s = await db.stats(top_limit=1)
            text = f"🧹 Очистить кэш Telegram file_id (<b>{s['files']}</b> записей)?\nТреки при следующем запросе просто скачаются заново."
            kb = InlineKeyboardMarkup(inline_keyboard=[[
                InlineKeyboardButton(text="✅ Очистить", callback_data="adm:cache:go"),
                InlineKeyboardButton(text="Отмена", callback_data="adm:home"),
            ]])
            await _edit(call, text, kb)
            await call.answer()
        elif step == "go":
            removed = await db.clear_files_cache()
            await call.answer(f"Очищено записей: {removed}", show_alert=True)
            await _edit(call, await _dashboard_text(db), _admin_kb())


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
    with suppress(TelegramBadRequest):
        await call.message.edit_text("📣 Рассылаю…")
    task = asyncio.create_task(_broadcast(bot, db, call.message, int(chat_id), int(message_id)))
    _bg_tasks.add(task)
    task.add_done_callback(_bg_tasks.discard)


async def _broadcast(bot: Bot, db: Database, status: Message, chat_id: int, message_id: int) -> None:
    sent = blocked = failed = 0
    try:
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
                with suppress(TelegramBadRequest):
                    await status.edit_text(f"📣 Рассылаю… {i}/{len(users)}")
        with suppress(TelegramBadRequest):
            await status.edit_text(f"📣 Готово: доставлено {sent}, заблокировали бота {blocked}, ошибок {failed}")
    except Exception:
        log.exception("Broadcast failed")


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
