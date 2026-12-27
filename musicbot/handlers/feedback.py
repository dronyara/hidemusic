"""Private feedback inbox. Do not copy incoming content into logs."""
import time
from datetime import datetime, timezone, timedelta
from html import escape

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import ForceReply, InlineKeyboardButton, InlineKeyboardMarkup

from ..delivery import safe_edit

router = Router()
PROMPT = "💬 Обратная связь HideMusic"
STATES = {"new":"Новые", "work":"В работе", "done":"Разобраны"}
PAGE = 6


def button(text, data):
    return InlineKeyboardButton(text=text, callback_data="fb:"+data)


async def prompt(message):
    await message.answer(PROMPT + "\n\nОтветь на это сообщение текстом или скриншотом с подписью. "
                         "Если что-то сломалось, напиши, где это произошло и что ты нажал.\n\n"
                         "Администратор увидит твоё имя и отзыв. Не отправляй пароли и коды входа.",
                         reply_markup=ForceReply(input_field_placeholder="Опиши проблему или идею"))


async def save(message, db, body):
    photo = message.photo[-1].file_id if message.photo else None
    if not body and not photo:
        return await prompt(message)
    if len(body) > 3200:
        await message.answer("Сократи отзыв до 3200 символов и ответь ещё раз.")
        return await prompt(message)
    uid = message.from_user.id
    async with db.conn.execute(
        "INSERT INTO feedback(user_id,message_id,created_at,body,photo) VALUES(?,?,?,?,?) "
        "ON CONFLICT(user_id,message_id) DO NOTHING",
        (uid, message.message_id, int(time.time()), body, photo)
    ) as cur:
        number = cur.lastrowid if cur.rowcount else None
    await db.conn.commit()
    if number:
        await message.answer(f"Спасибо! Отзыв №{number} в очереди на разбор.")


@router.message(Command("feedback"))
async def submit(message, command, db):
    if message.chat.type != "private" or message.chat.id != message.from_user.id:
        return await message.answer("Напиши /feedback в личке с ботом.")
    await save(message, db, (command.args or "").strip())


async def is_reply(message):
    parent = message.reply_to_message
    return bool(message.chat.type == "private" and message.from_user and message.chat.id == message.from_user.id
                and parent and parent.from_user and parent.from_user.id == message.bot.id
                and (parent.text or "").startswith(PROMPT)
                and not (message.text or message.caption or "").startswith("/"))


@router.message(is_reply)
async def receive(message, db):
    await save(message, db, (message.text or message.caption or "").strip())


async def inbox(db, status="new", page=0):
    counts = dict(await db.conn.execute_fetchall("SELECT status,count(*) FROM feedback GROUP BY status"))
    pages = max(1, (counts.get(status,0)+PAGE-1)//PAGE)
    page = min(page, pages-1)
    rows = await db.conn.execute_fetchall(
        "SELECT id,body,photo FROM feedback WHERE status=? ORDER BY id DESC LIMIT ? OFFSET ?",
        (status,PAGE,page*PAGE))
    text = f"<b>Обратная связь · {STATES[status]}</b>\n"
    text += f"Страница {page+1} из {pages}" if rows else "Здесь пока нет отзывов."
    keys = [[button(f"{name} {counts.get(key,0)}", f"list:{key}:0") for key,name in STATES.items()]]
    for r in rows:
        title = " ".join(r["body"].split()) or "Скриншот"
        icon = "📷 " if r["photo"] else ""
        keys.append([button(f"№{r['id']} · {icon}{title[:46]}", f"view:{status}:{page}:{r['id']}")])
    nav = []
    if page:
        nav.append(button("‹ Назад", f"list:{status}:{page-1}"))
    if page+1 < pages:
        nav.append(button("Далее ›", f"list:{status}:{page+1}"))
    if nav:
        keys.append(nav)
    keys.append([InlineKeyboardButton(text="В админку", callback_data="adm:home")])
    return text, InlineKeyboardMarkup(inline_keyboard=keys)


@router.message(Command("feedbacks"))
async def review(message, cfg, db):
    if message.chat.type == "private" and message.chat.id == message.from_user.id in cfg.admin_ids:
        text, keys = await inbox(db)
        await message.answer(text, reply_markup=keys)


@router.callback_query(F.data.startswith("fb:"))
async def navigate(call, cfg, db):
    msg = call.message
    if not msg or msg.chat.type != "private" or not (msg.chat.id == call.from_user.id in cfg.admin_ids):
        return await call.answer("Только для администратора в личке", show_alert=True)
    _, op, status, page, *args = call.data.split(":")
    if status not in STATES or not page.isdecimal() or len(page)>9:
        return await call.answer("Открой очередь заново")
    page = int(page)
    if op == "list":
        await call.answer()
        return await safe_edit(msg, *await inbox(db,status,page))
    if not args or not args[0].isdecimal() or len(args[0])>15:
        return await call.answer("Отзыв не найден")
    number = int(args[0])
    rows = await db.conn.execute_fetchall(
        "SELECT f.*,u.username,u.name FROM feedback f LEFT JOIN users u ON u.id=f.user_id WHERE f.id=?", (number,))
    if not rows:
        return await call.answer("Отзыв не найден")
    item = rows[0]
    if op == "photo" and item["photo"]:
        await call.answer()
        return await msg.answer_photo(item["photo"], caption=f"Отзыв №{number}", protect_content=True)
    if op == "set" and len(args)==3 and args[2] in STATES:
        async with db.conn.execute("UPDATE feedback SET status=? WHERE id=? AND status=?",
                                   (args[2],number,args[1])) as cur:
            changed = cur.rowcount
        await db.conn.commit()
        await call.answer("Статус изменён" if changed else "Статус уже изменился")
        return await safe_edit(msg, *await inbox(db,status,page))
    await call.answer()
    author = "@"+item["username"] if item["username"] else item["name"] or "Пользователь"
    stamp = datetime.fromtimestamp(item["created_at"],timezone(timedelta(hours=3))).strftime("%d.%m.%Y %H:%M")
    text = (f"<b>Отзыв №{number} · {STATES[item['status']]}</b>\n"
            f"{escape(author[:80])} · <code>{item['user_id']}</code>\n{stamp} МСК\n\n"
            + escape(item["body"] or "Без подписи"))
    keys = []
    if item["photo"]:
        keys.append([button("Открыть скриншот",f"photo:{status}:{page}:{number}")])
    keys.append([button(label, f"set:{status}:{page}:{number}:{item['status']}:{key}")
                 for key,label in (("new","В новые"),("work","В работу"),("done","Разобрано"))
                 if key != item["status"]])
    keys.append([button("К списку", f"list:{status}:{page}")])
    await safe_edit(msg,text,InlineKeyboardMarkup(inline_keyboard=keys))
