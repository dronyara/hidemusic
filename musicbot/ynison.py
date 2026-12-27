"""Opt-in Ynison pilot. Worker has no bot credentials in its environment."""
import asyncio
import json
import os
import sqlite3
import time
from contextlib import closing, suppress
from html import escape
from pathlib import Path
from urllib.parse import urlsplit

from aiogram import Router, F
from aiogram.filters import Command
from aiogram.types import InlineKeyboardButton as Button, InlineKeyboardMarkup


router = Router()
PYTHON = Path("/opt/ynison/bin/python")
KEY = Path("/run/secrets/ynison.key")
WORKER = Path(__file__).with_name("yn_worker.py").resolve()


class Monitor:
    def __init__(self, sharing, root):
        self.sharing, self.root = sharing, root
        self.tasks, self.samples, self.status = {}, {}, {}
        self.codes = {}
        self.cipher = None
        if KEY.is_file() and PYTHON.is_file():
            from cryptography.hazmat.primitives.ciphers.aead import AESGCM
            root.mkdir(mode=0o700, exist_ok=True)
            self.cipher = AESGCM(KEY.read_bytes())

    def resume(self):
        if self.cipher:
            for file in self.root.glob("*.enc"):
                if file.stem.isdecimal():
                    self.start(int(file.stem))

    def start(self, uid, message=None):
        self.status[uid] = "Подключаюсь…"
        self.tasks[uid] = asyncio.create_task(self.run(uid, message))

    async def stop(self, uid):
        task = self.tasks.get(uid)
        if task:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            self.tasks.pop(uid, None)
        self.samples.pop(uid, None)
        self.status.pop(uid, None)

    async def close(self):
        await asyncio.gather(*(self.stop(uid) for uid in list(self.tasks)))

    def latest(self, uid):
        stamp, song = self.samples.get(uid, (0, None))
        return song if 0 <= time.time()-stamp <= 5 else None

    async def sync(self, uid, path):
        if not path.exists():
            return
        with closing(sqlite3.connect(path, timeout=.05)) as db:
            now = time.time()
            row = db.execute("SELECT updated,payload FROM current").fetchone()
            song = json.loads(row[1]) if row and 0 <= now-row[0] <= 5 else None
            if song and song["artist"] and song["title"]:
                self.samples[uid] = (row[0], song)
            else:
                self.samples.pop(uid, None)
            for play, started, payload in db.execute("SELECT play,started,payload FROM history").fetchall():
                await self.sharing.scrobble(uid, json.loads(payload), started)
                with db:
                    db.execute("DELETE FROM history WHERE play=?", (play,))

    async def spawn(self, *args):
        return await asyncio.create_subprocess_exec(
            str(PYTHON), "-I", "-B", str(WORKER), *args, env={"LANG":"C.UTF-8"},
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)

    async def login(self, uid, message):
        proc = await self.spawn("auth")
        try:
            url, code = json.loads(await asyncio.wait_for(proc.stdout.readline(), 25))
            parsed = urlsplit(url)
            if parsed.scheme != "https" or not any(parsed.hostname == d or parsed.hostname.endswith("."+d)
                                                     for d in ("ya.ru","yandex.ru","yandex.com","ya.cc")):
                raise ValueError()
            self.codes[uid] = {"url": url, "code": str(code)}
            if message is not True:
                await message.answer(f"Введи <code>{escape(str(code))}</code> на странице Яндекса в течение 3 минут. "
                                     "Никому не передавай код.", protect_content=True,
                                     reply_markup=keyboard("pending", url))
            token = json.loads(await asyncio.wait_for(proc.stdout.readline(), 190))
            if not isinstance(token, str) or not token:
                raise ValueError()
            return token
        finally:
            self.codes.pop(uid, None)
            await terminate(proc)

    async def run(self, uid, message):
        path = self.root / f"{uid}.db"
        vault = path.with_suffix(".enc")
        aad = str(uid).encode()
        try:
            if message:
                token = await self.login(uid, message)
                nonce = os.urandom(12)
                tmp = path.with_suffix(".tmp")
                tmp.write_bytes(nonce + self.cipher.encrypt(nonce, token.encode(), aad))
                os.replace(tmp, vault)
                if message is not True:
                    with suppress(Exception):
                        await message.answer("Яндекс Музыка подключена. Включи трек и проверь статус.",
                                             reply_markup=keyboard("connected"))
            data = vault.read_bytes()
            token = self.cipher.decrypt(data[:12], data[12:], aad).decode()
        except Exception:
            self.status[uid] = "Не удалось войти в Яндекс. Попробуй ещё раз."
            if message and message is not True:
                with suppress(Exception):
                    await message.answer(self.status[uid], reply_markup=keyboard("failed"))
            return
        delay = 3
        while True:
            proc = None
            try:
                proc = await self.spawn("watch", str(path))
                proc.stdin.write(json.dumps(token).encode()+b"\n")
                await proc.stdin.drain()
                proc.stdin.close()
                started = time.monotonic()
                while proc.returncode is None:
                    await asyncio.sleep(1)
                    await self.sync(uid, path)
                    if time.monotonic()-started > 30:
                        delay = 3
                        self.status[uid] = "Нет активного трека. Если музыка играет, проверь подключение Яндекса."
            except Exception:
                pass  # never log OAuth / SDK exceptions
            finally:
                self.samples.pop(uid, None)
                if proc:
                    await terminate(proc)
            self.status[uid] = "Восстанавливаю соединение. Для смены аккаунта — /ynison off."
            await asyncio.sleep(delay)
            delay = min(delay*2, 180)


async def terminate(proc):
    if proc.returncode is None:
        with suppress(ProcessLookupError):
            proc.kill()
    await proc.wait()


def info(m, uid):
    if not m or not m.cipher:
        return dict(state="unavailable", text="Сервис временно недоступен.")
    task = m.tasks.get(uid)
    if task and task.done():
        return dict(state="failed", text=m.status[uid])
    if not task:
        return dict(state="off", text="Показывать текущий трек и сохранять прослушивания в HideMusic. Токен хранится в зашифрованном виде.")
    if not (m.root / f"{uid}.enc").exists():
        return dict(state="pending", text="Жду подтверждения входа" if uid in m.codes else "Получаю код…",
                    **m.codes.get(uid, {}))
    song = m.latest(uid)
    text = "Подключено · жду трек"
    if m.status[uid].startswith("Восстанавливаю"):
        text = "Восстанавливаю соединение…"
    if song:
        text = ("Играет" if song["playing"] else "Пауза") + " · " + song["artist"] + " — " + song["title"]
        text += "\n" + (song.get("album") or "") + f" · {int(song['position'])} / {song['duration']} с"
    return dict(state="connected", text=text)


async def change(m, uid, action, message=True):
    data = info(m, uid)
    if data["state"] == "unavailable":
        return data
    if action == "off":
        await m.stop(uid)
        for suffix in ("enc","tmp","db","db-journal","db-wal","db-shm"):
            (m.root / f"{uid}.{suffix}").unlink(missing_ok=True)
        return dict(state="off", text="Отключено. Токен удалён, история сохранена.")
    if action == "connect" and data["state"] in ("off","failed"):
        if sum(not t.done() for t in m.tasks.values()) >= 6:
            return dict(state="off", text="Все места в тесте заняты.")
        m.start(uid, message)
    return info(m, uid)


def keyboard(state, url=None):
    rows = []
    def add(text, action):
        rows.append([Button(text=text, callback_data="yn:"+action)])
    if url:
        rows.append([Button(text="Открыть Яндекс", url=url)])
    if state in ("off","failed"):
        add("Подключить Яндекс Музыку", "connect")
    elif state == "confirm":
        add("Да, отключить", "off")
        add("Отмена", "status")
    elif state in ("connected","pending"):
        add("Проверить статус", "status")
        add("Отменить вход" if state == "pending" else "Отключить", "confirm")
    rows.append([Button(text="Назад в настройки", callback_data="menu:settings")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def panel(message, sharing, action, edit=False):
    data = await change(getattr(sharing, "ynison", None), message.chat.id, action, message)
    state = data["state"]
    text = escape(data["text"])
    if action == "confirm":
        state = "confirm"
        text = "Отключить Яндекс Музыку и удалить токен? История останется."
    content = "<b>Яндекс Музыка</b>\n\n"+text
    keys = keyboard(state)
    if edit:
        from .delivery import safe_edit
        return await safe_edit(message, content, keys)
    await message.answer(content, reply_markup=keys)


@router.callback_query(F.data.startswith("yn:"))
async def callback(call, sharing):
    msg = call.message
    if not msg or msg.chat.type != "private" or msg.chat.id != call.from_user.id:
        return await call.answer("Открой настройки в личке с ботом", show_alert=True)
    await call.answer()
    await panel(msg, sharing, call.data[3:], True)


@router.message(Command("ynison"), F.chat.type == "private")
async def command(message, sharing):
    if message.chat.id == message.from_user.id:
        await panel(message, sharing, message.text.partition(" ")[2].strip().lower())
