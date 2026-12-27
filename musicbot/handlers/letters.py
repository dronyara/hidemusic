"""Telegram editor and opt-in delivery of New Year letters."""
import asyncio
import logging
import time
from html import escape

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError, TelegramRetryAfter
from aiogram.filters import Command
from aiogram.types import (BufferedInputFile, CallbackQuery, ForceReply, InlineKeyboardButton,
                           InlineKeyboardMarkup, InputMediaPhoto, Message)

from .. import postoffice as post
from ..web.gifts import event
from ..web.winter import notify, track_once
from aiogram.types import WebAppInfo

router = Router()
log = logging.getLogger(__name__)
LABELS = {"greeting": "Поздравление", "reply": "Личный ответ", "audio": "Трек", "prize": "О подарке"}


def kb(*lines):
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=t, callback_data="mail:" + a) for t, a in row]
        for row in lines if row])


def admin_private(m, cfg):
    return m.chat.type == "private" and m.chat.id in cfg.admin_ids


async def group_for(db):
    async with post.transaction(db.path) as c:
        return await post.rows(c)


def name(r):
    n = r["design"]
    return post.DESIGNS[n]["name"] if n is not None else r["name"] or "Участник"


def state(r):
    if r["banned"]:
        return "Заблокирован"
    return {"sent": "Отправлено", "failed": "Не доставлено", "sending": "Проверить доставку",
            "queued": "В очереди"}.get(r["status"], "Готово" if post.ready(r) else "Черновик")


async def home(db, admin):
    g = await event(db.path, admin, True, {})
    if not g["done"]:
        lines = []
        if g["count"] >= g["goal"]:
            lines.append([("Выбрать 7 победителей", "draw")])
        lines.append([("К заявкам", "entries")])
        return (f"<b>Зимняя почта</b>\nУчастников {g['count']} из {g['goal']}.\n"
                "После жеребьёвки откроется редактор. Участники получат уведомление без результатов. Письма отправишь отдельно.", kb(*lines))
    group = await group_for(db)
    buttons = []
    pending = []
    for r in group:
        n = r["design"]
        tag = f"{n+1:02}" if n is not None else "—"
        mark = "🎁 " if r["winner"] else ""
        buttons.append([(f"{tag} · {mark}{name(r)[:25]} · {state(r)}", f"edit:{r['uid']}")])
        if not r["banned"] and r["status"] in ("draft", "failed"):
            pending.append(r)
    ready = sum(post.ready(r) for r in pending)
    if pending and ready == len(pending):
        buttons.append([(f"Отправить письма · {ready}", "confirm")])
    buttons.append([("Обновить", "home"), ("К заявкам", "entries")])
    sent = sum(r["status"] == "sent" for r in group)
    return (f"<b>Зимняя почта</b> · {len(group)} писем\nУже отправлено {sent} · готовы {ready} из {len(pending)}"
            "\n🎁 — победитель. Для отправки каждому нужен ответ и аудиотрек."
            "\nПроверь имена на конвертах перед отправкой.", kb(*buttons))


def preview_button(keys, uid, webapp):
    if webapp:
        keys.inline_keyboard.insert(0,[InlineKeyboardButton(text="Открыть в Mini App",
            web_app=WebAppInfo(url=webapp.rstrip("/") + f"/?letter=1&preview={uid}"))])


def editor(r, webapp=None):
    uid = r["uid"]
    lines = [f"<b>{escape(name(r))}</b> · {state(r)}",
             f"{escape(r['name'] or '')} · <code>{uid}</code>",
             "🎁 Победитель" if r["winner"] else "Участник",
             "<b>Просьба</b>\n" + escape(r["wish"])]
    if r["winner"] and r["pickup"]:
        lines.append("<b>ПВЗ</b> · " + escape(r["pickup"]))
    fields = [k for k in LABELS if k != "prize" or r["winner"]]
    for k in fields:
        lines.append(f"<b>{LABELS[k]}</b>\n" + escape(r["track" if k == "audio" else k] or "—"))
    buttons = []
    if r["status"] in ("draft", "failed"):
        buttons += [[(LABELS[k], f"{k}:{uid}")] for k in fields]
        buttons.append([("Выбрать конверт", f"design:{uid}")])
        if r["winner"] and r["status"] == "draft":
            buttons.append([("Заменить · дороже 1 000 ₽", f"swap:{uid}")])
        if r["design"] is None:
            lines.append("Без выбранного конверта придёт текстовое письмо с треком.")
    elif r["status"] in ("sending", "queued") and time.time() - r["touched"] > 600:
        buttons.append([("Проверить зависшую отправку", f"recover:{uid}")])
    buttons += [[("Предпросмотр", f"preview:{uid}")], [("Все письма", "home")]]
    keys = kb(*buttons)
    preview_button(keys, uid, webapp)
    return "\n\n".join(lines), keys


@router.message(Command("letters"))
async def letters(message: Message, db, cfg):
    if admin_private(message, cfg):
        parts = (message.text or "").split(maxsplit=1)
        if len(parts) == 2:
            number = parts[1].strip()
            rows = await group_for(db)
            row = next((r for r in rows if r["design"] is not None
                        and number in (str(r["design"]+1), f'{r["design"]+1:02}')), None)
            if row is None:
                return await message.answer("Открой /letters и укажи номер из списка, например /letters 10")
            text, keys = editor(row, getattr(cfg,"webapp_url",None))
        else:
            text, keys = await home(db, message.chat.id)
        await message.answer(text, reply_markup=keys)


async def prompt_for(message: Message, db, cfg):
    if not admin_private(message, cfg) or not message.reply_to_message:
        return False
    if not message.reply_to_message.from_user or message.reply_to_message.from_user.id != message.bot.id:
        return False
    if not (message.reply_to_message.text or "").startswith("✉️ Зимняя почта"):
        return False
    return True


async def embedded_cover(bot, file_id):
    """Read only the ID3 header of the admin's attached file."""
    try:
        f = await bot.get_file(file_id, request_timeout=5)
        if not isinstance(f.file_path,str):
            return None
        url = bot.session.api.file_url(bot.token, f.file_path)
        raw = bytearray()
        async for chunk in bot.session.stream_content(url,timeout=6,chunk_size=8192,raise_for_status=True):
            raw.extend(chunk)
            if len(raw)<10:
                continue
            if raw[:3]!=b"ID3":
                break
            size=10+sum((v & 127) << (7*i) for i,v in enumerate(reversed(raw[6:10])))
            if size>4*1024*1024:
                break
            if len(raw)>=size:
                return await asyncio.to_thread(post.thumbnail, bytes(raw[:size]), True)
    except Exception:
        log.info("Winter mail embedded art unavailable")
    return None


@router.message(prompt_for)
async def accept(message: Message, db, cfg):
    try:
        art = None
        audio = getattr(message,"audio",None)
        thumb = getattr(audio, "thumbnail", None)
        if thumb:
            try:
                data = await message.bot.download(thumb, timeout=5)
                art = await asyncio.to_thread(post.thumbnail, data.getvalue())
            except Exception:
                log.info("Winter mail thumbnail unavailable")
        if not art and audio and getattr(message,"bot",None):
            art = await embedded_cover(message.bot, audio.file_id)
        async with post.transaction(db.path) as c:
            key = (message.chat.id, message.reply_to_message.message_id)
            found = await c.execute_fetchall(
                "SELECT * FROM prompts27 WHERE admin=? AND msg=?", key)
            if not found or found[0]["created"] < time.time() - 86400:
                raise ValueError("Запрос устарел. Открой /letters.")
            uid, field = found[0]["uid"], found[0]["field"]
            r = post.find(await post.rows(c), uid)
            if r["status"] not in ("draft", "failed"):
                raise ValueError("Это письмо уже отправлено или в очереди.")
            if field == "audio":
                a = message.audio
                if not a:
                    raise ValueError("Ответь на запрос аудиофайлом Telegram, можно переслать трек.")
                label = " — ".join(filter(None, [a.performer, a.title or a.file_name])) or "Трек"
                await c.execute("UPDATE letters27 SET audio=?,track=? WHERE uid=?",
                                (a.file_id, " ".join(label.split())[:130], uid))
                await c.execute("INSERT OR REPLACE INTO letter_art27 VALUES(?,?,?)",(uid,a.file_id,art))
            else:
                limit = post.FIELDS[field]
                value = (message.text or "").strip()
                if not 1 <= len(value.encode("utf-16-le")) // 2 <= limit:
                    raise ValueError(f"Ответь на запрос текстом от 1 до {limit} символов.")
                await c.execute(f"UPDATE letters27 SET {field}=? WHERE uid=?", (value, uid))
            await c.execute("DELETE FROM prompts27 WHERE admin=? AND msg=?", key)
            result = editor(post.find(await post.rows(c), uid),getattr(cfg,"webapp_url",None))
        await message.answer(result[0], reply_markup=result[1], disable_web_page_preview=True)
    except ValueError as exc:
        await message.answer(str(exc))


async def show(bot, chat, r, stage=0, preview=False, replace=None, webapp=None):
    """The recipient ID is taken from the private chat, never from a public callback."""
    prefix = f"test{stage+1}:{r['uid']}" if preview else f"open{stage+1}"
    if r["design"] is None:
        stage = 2
    if stage == 2:
        caption = post.body(r)
        if r["design"] is None:
            caption = f"{name(r)[:60]}, с Новым годом!\n\n" + caption
        keys = kb([("♫ Получить трек", f"listen:{r['uid']}" if preview else "listen")] if r["audio"] else [])
    else:
        caption = "Письмо от Дрона Мороза" if stage == 0 else "Зимняя почта"
        keys = kb([("Перевернуть" if stage == 0 else "Открыть письмо", prefix)])
    if preview:
        preview_button(keys, r["uid"], webapp)
    elif webapp:
        keys.inline_keyboard.insert(0, [InlineKeyboardButton(
            text="Открыть письмо" if stage == 0 else "Читать письмо" if stage == 1 else "Читать и поделиться",
            web_app=WebAppInfo(url=webapp.rstrip("/") + "/?letter=1"))])
        if stage == 1:
            keys.inline_keyboard[1][0] = InlineKeyboardButton(text="Открыть в чате", callback_data=prefix)
    data = await asyncio.to_thread(post.picture, r, stage)
    if not data:
        return await bot.send_message(chat, escape(caption), reply_markup=keys if r["audio"] else None,
                                      disable_web_page_preview=True)
    photo = BufferedInputFile(data, filename="letter.jpg" if stage == 2 else "post.png")
    if replace:
        return await bot.edit_message_media(chat_id=chat, message_id=replace,
            media=InputMediaPhoto(media=photo, caption=escape(caption)), reply_markup=keys)
    return await bot.send_photo(chat, photo, caption=escape(caption), reply_markup=keys)


async def deliver(bot, path, pending, webapp=None):
    for r in pending:
        async with post.transaction(path) as c:
            changed = await c.execute(
                "UPDATE letters27 SET status='sending',touched=? WHERE uid=? AND status='queued' "
                "AND uid IN (SELECT id FROM users WHERE banned=0)", (int(time.time()), r["uid"]))
            if not changed.rowcount:
                continue
        try:
            sent = await show(bot, r["uid"], r, webapp=webapp)
            status, mid = "sent", sent.message_id
        except (TelegramBadRequest, TelegramForbiddenError, TelegramRetryAfter):
            status, mid = "failed", None
        except Exception:
            log.exception("Winter mail delivery unconfirmed")
            continue  # ambiguous network outcome: never automatically send twice
        async with post.transaction(path) as c:
            await c.execute("UPDATE letters27 SET status=?,message_id=? WHERE uid=? AND status='sending'",
                            (status, mid, r["uid"]))
        await asyncio.sleep(.1)


@router.callback_query(F.data.startswith("mail:"))
async def mail_cb(call: CallbackQuery, db, cfg, bot):
    m, actor = call.message, call.from_user.id
    _, op, *args = call.data.split(":")
    public = op in ("open1", "open2", "listen") and not args
    if not public and actor not in cfg.admin_ids:
        return await call.answer("Нет доступа", show_alert=True)
    # Only edit a verified private message. Navigation and ForceReply may
    # instead start a fresh DM to the authenticated admin, never to the source.
    inline = bool(getattr(call, "inline_message_id", None))
    own = not inline and m is not None and m.chat.type == "private" and m.chat.id == actor
    editable = own and isinstance(m, Message)
    if not own and (inline or m is not None):
        if op not in LABELS and op not in {"home", "edit", "preview", "test1", "test2", "design", "entries"}:
            return await call.answer("Открой /letters в личке с ботом" if not public else "Открой письмо в личке с ботом", show_alert=True)
        log.info("Winter mail DM fallback: type=%s same=%s inline=%s",
                 m.chat.type if m else None, bool(m and m.chat.id == actor), inline)

    async def private_text(text, **kwargs):
        return await bot.send_message(actor, text, **kwargs)

    async def display(text, **kwargs):
        if editable:
            try:
                return await m.edit_text(text, **kwargs)
            except TelegramBadRequest as exc:
                reason = str(exc).lower()
                if "message is not modified" in reason:
                    return
                if "message to edit not found" not in reason and "message can't be edited" not in reason:
                    raise
        return await private_text(text, **kwargs)

    try:
        if op in ("home", "entries", "draw", "drawnow"):
            if op == "entries":
                from .admin import _gift_page
                result = await _gift_page(db, actor, 0)
            elif op == "draw":
                result = ("Закрыть приём заявок и случайно выбрать семерых? Повторить выбор нельзя. "
                          "Всем участникам придёт уведомление без имён победителей. Письма отправишь позже.", kb([("Выбрать семерых", "drawnow")], [("Назад", "home")]))
            else:
                if op == "drawnow":
                    await event(db.path, actor, True, {"action": "draw"})
                    await call.answer("Победители выбраны")
                    failed = await notify(bot, db.path)
                    text, keys = await home(db, actor)
                    return await display(text + f"\nНе доставлено уведомлений: {failed}", reply_markup=keys)
                result = await home(db, actor)
        elif op == "swap" and len(args) == 1:
            uid = int(args[0])
            old, token, left = await post.replacement(db.path, actor, uid)
            result = (f"<b>{escape(name(old))}</b>\n{escape(old['wish'])}\n\n"
                      f"Подарок дороже 1 000 ₽? Новый победитель будет выбран случайно. "
                      f"Осталось замен: {left} из 2. Отменить замену нельзя. Уведомления не отправятся.",
                      kb([("Подтвердить замену", f"swapok:{uid}:{token}")], [("Отмена", f"edit:{uid}")]))
        elif op == "swapok" and len(args) == 2:
            new = await post.replacement(db.path, actor, int(args[0]), args[1])
            text, keys = editor(new)
            result = ("Новый победитель выбран. Проверь оба личных ответа.\n\n" + text, keys)
        elif op == "send" and len(args) == 1:
            pending = await post.claim(db.path, args[0])
            await call.answer("Отправляю письма")
            await deliver(bot, db.path, pending, getattr(cfg, "webapp_url", None))
            text, keys = await home(db, actor)
            return await private_text(text, reply_markup=keys)
        elif op == "confirm":
            group = await group_for(db)
            recipients = [r for r in group if not r["banned"] and r["status"] in ("draft", "failed")]
            if not recipients or not all(map(post.ready, recipients)):
                raise ValueError("Сначала заполни все письма")
            result = ("<b>Отправить личные письма?</b>\n\n" +
                      "\n".join(escape(name(r)[:45]) + " → " + escape((r["name"] or str(r["uid"]))[:45])
                                for r in recipients) +
                      "\n\nПосле отправки участники смогут открыть письма и получить свои треки.",
                      kb([(f"Отправить · {len(recipients)}", "send:" + post.digest(group))], [("Назад", "home")]))
        else:
            uid = actor if public else int(args[0])
            group = await group_for(db)
            r = post.find(group, uid)
            if public and (r["status"] != "sent" or r["banned"] or not r["message_id"]
                           or (m is not None and m.message_id != r["message_id"])):
                raise ValueError("Письмо недоступно")
            if op == "listen":
                if not r["audio"]:
                    raise ValueError("Трек ещё не выбран")
                await call.answer()
                return await bot.send_audio(actor, r["audio"])
            if op in ("open1", "open2", "test1", "test2", "preview"):
                await call.answer()
                replace = r["message_id"] if public else (m.message_id if editable and op != "preview" else None)
                result = await show(bot, actor, r, 0 if op == "preview" else int(op[-1]),
                                    not public, replace,
                                    getattr(cfg, "webapp_url", None))
                if public and op == "open2":
                    try:
                        await track_once(bot, db.path, r)
                    except ValueError:
                        log.warning("Automatic track delivery failed")
                return result
            if op == "edit":
                result = editor(r, getattr(cfg,"webapp_url",None))
            elif op in LABELS and r["status"] in ("draft", "failed"):
                if op == "prize" and not r["winner"]:
                    raise ValueError("Строка только для победителей")
                hint = ("Прикрепи или перешли трек как аудио в ответ на это сообщение." if op == "audio"
                        else f"Ответь на это сообщение текстом до {post.FIELDS[op]} символов.")
                await call.answer()
                prompt = await private_text(f"✉️ Зимняя почта · {escape(name(r))}\n{LABELS[op]}\n{hint}",
                                        reply_markup=ForceReply())
                async with post.transaction(db.path) as c:
                    await c.execute("DELETE FROM prompts27 WHERE admin=? AND uid=? AND field=?", (actor, uid, op))
                    await c.execute("INSERT INTO prompts27 VALUES(?,?,?,?,?)",
                                    (actor, prompt.message_id, uid, op, int(time.time())))
                return
            elif op == "design":
                used = {x["design"] for x in group if x["uid"] != uid}
                options = [[(f"{i+1:02} · {t['name']}", f"pick:{uid}:{i}")]
                           for i, t in enumerate(post.DESIGNS) if i not in used and i != r["design"]]
                result = ("Выбери свободный конверт. Поздравление заменится текстом этого макета.",
                          kb(*options, [("Без макета", f"pick:{uid}:-1")], [("Назад", f"edit:{uid}")]))
            elif op == "pick":
                n = int(args[1])
                async with post.transaction(db.path) as c:
                    current = await post.rows(c)
                    if n < -1 or n >= len(post.DESIGNS) or any(t["design"] == n for t in current):
                        raise ValueError("Этот макет уже выбран")
                    greeting = post.DESIGNS[n]["greeting"] if n >= 0 else "Счастья и хорошей музыки в новом году!"
                    await c.execute("UPDATE letters27 SET design=?,greeting=? WHERE uid=? AND status IN ('draft','failed')",
                                    (n if n >= 0 else None, greeting, uid))
                    result = editor(post.find(await post.rows(c), uid))
            elif op in ("recover", "reset") and r["status"] in ("sending", "queued") and time.time()-r["touched"] > 600:
                if op == "recover":
                    result = ("Бот не получил подтверждение. Повтор может создать дубликат. Вернуть в черновики?",
                              kb([("Вернуть", f"reset:{uid}")], [("Назад", "home")]))
                else:
                    async with post.transaction(db.path) as c:
                        await c.execute("UPDATE letters27 SET status='draft' WHERE uid=? AND status IN ('sending','queued') "
                                        "AND touched<?", (uid, int(time.time()) - 600))
                    result = await home(db, actor)
            else:
                raise ValueError("Обнови список через /letters")
        await call.answer()
        if not editable or m.html_text != result[0] or m.reply_markup != result[1]:
            await display(result[0], reply_markup=result[1], disable_web_page_preview=True)
    except (ValueError, IndexError) as exc:
        await call.answer(str(exc)[:180], show_alert=True)

