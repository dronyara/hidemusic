from aiogram import F, Router
from aiogram.types import CallbackQuery

from ..db import Database
from ..delivery import safe_edit
from ..models import source_label
from ..service import Music
from ..ui import QUALITIES, settings_kb, settings_text

router = Router()


@router.callback_query(F.data.startswith("set:"))
async def on_setting(call: CallbackQuery, db: Database, music: Music) -> None:
    _, field, value = call.data.split(":", 2)
    if field == "src":
        if not music.source(value):
            await call.answer(f"{source_label(value)} не подключён к боту", show_alert=True)
            return
        await db.set_user(call.from_user.id, source=value)
    elif field == "q" and int(value) in QUALITIES:
        await db.set_user(call.from_user.id, quality=int(value))
    user = await db.get_user(call.from_user.id)
    if call.message:
        await safe_edit(call.message, settings_text(user), settings_kb(user, music.enabled_sources()))
    await call.answer("Сохранено ✅")
