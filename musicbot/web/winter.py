"""Only an authenticated recipient may open, claim audio or prepare a share."""
import asyncio
import base64
import logging
from html import escape

from aiogram.types import (BufferedInputFile, InlineQueryResultCachedPhoto,
                           InlineQueryResultArticle, InputTextMessageContent)
from .. import postoffice as post

log = logging.getLogger(__name__)


async def notify(bot, path):
    async with post.transaction(path) as c:
        people = [r for r in await post.rows(c) if not r["banned"]]
    failed = 0
    for r in people:
        try:
            await bot.send_message(r["uid"], "🎄 Дрон Мороз подвёл итоги розыгрыша!\n\n"
                "Я готовлю тебе личное письмо с музыкой. Результат узнаешь из письма, оно придёт в этот чат.",
                request_timeout=5)
        except Exception:
            failed += 1
            log.warning("Draw notification failed", exc_info=True)
    return failed


async def received(path, uid):
    async with post.transaction(path) as c:
        r = post.find(await post.rows(c), uid)
        if r["status"] != "sent" or r["banned"]:
            raise ValueError("Письмо пока недоступно")
        return r


async def track_once(bot, path, r):
    uid = r["uid"]
    async with post.transaction(path) as c:
        await c.execute("CREATE TABLE IF NOT EXISTS mail_audio27(uid INTEGER PRIMARY KEY)")
        claimed = await c.execute("INSERT OR IGNORE INTO mail_audio27 SELECT uid FROM letters27 "
                                  "WHERE uid=? AND status='sent' AND audio!=''", (uid,))
        if not claimed.rowcount:
            return False
    try:
        await bot.send_audio(uid, r["audio"])
    except Exception as exc:
        async with post.transaction(path) as c:
            await c.execute("DELETE FROM mail_audio27 WHERE uid=?", (uid,))
        raise ValueError("Не удалось отправить трек. Попробуй ещё раз.") from exc
    return True


async def reader(bot, path, uid, op, *, preview_uid=None):
    if preview_uid is not None:
        if op != "read":
            raise ValueError("Только предпросмотр")
        async with post.transaction(path) as c:
            r = post.find(await post.rows(c), preview_uid)
    else:
        r = await received(path, uid)
    if op == "finish":
        return {"sent": await track_once(bot, path, r)}
    data = await asyncio.to_thread(post.picture, r, 2)
    if op == "read":
        sides = [base64.b64encode(await asyncio.to_thread(post.picture,r,i)).decode()
                 for i in (0,1)] if data else []
        return dict(image=base64.b64encode(data).decode() if data else None,
                    sides=sides, preview=preview_uid is not None,
                    name=post.DESIGNS[r["design"]]["name"] if data else r["name"],
                    body=post.body(r), track=r["track"])
    if op != "share":
        raise ValueError("Неизвестное действие")
    caption = escape(post.body(r))
    if data:
        # File IDs are private to the bot. Never publish a URL for a letter.
        async with post.transaction(path) as c:
            await c.execute("CREATE TABLE IF NOT EXISTS mail_share27(uid INTEGER PRIMARY KEY, photo TEXT)")
            found = await c.execute_fetchall("SELECT photo FROM mail_share27 WHERE uid=?", (uid,))
        if not found:
            msg = await bot.send_photo(uid, BufferedInputFile(data, filename="letter.jpg"), caption=caption)
            photo = msg.photo[-1].file_id
            async with post.transaction(path) as c:
                await c.execute("INSERT OR REPLACE INTO mail_share27 VALUES(?,?)", (uid, photo))
        else:
            photo = found[0][0]
        result = InlineQueryResultCachedPhoto(id="winter27", photo_file_id=photo, caption=caption)
    else:
        result = InlineQueryResultArticle(id="winter27", title="Письмо Дрона Мороза",
            input_message_content=InputTextMessageContent(message_text=caption))
    prepared = await bot.save_prepared_inline_message(user_id=uid, result=result, allow_user_chats=True,
        allow_bot_chats=False, allow_group_chats=True, allow_channel_chats=True)
    return {"id": prepared.id}

