"""Keeps users' names fresh (friends and the feed show them) and drops everything from banned users."""

from collections import OrderedDict
import time

from aiogram import BaseMiddleware

from .db import Database

TOUCH_EVERY = 300  # seconds between name/last_seen updates for one user
TOUCH_LIMIT = 5000


class Users(BaseMiddleware):
    def __init__(self, db: Database) -> None:
        self.db = db
        self.banned: set[int] = set()
        self._touched: OrderedDict[int, float] = OrderedDict()

    async def refresh_bans(self) -> None:
        self.banned = await self.db.banned_ids()

    async def __call__(self, handler, event, data):
        user = data.get("event_from_user")
        if user:
            if user.id in self.banned:
                return None
            now = time.monotonic()
            if now - self._touched.get(user.id, 0) > TOUCH_EVERY:
                self._touched[user.id] = now
                self._touched.move_to_end(user.id)
                while len(self._touched) > TOUCH_LIMIT:
                    self._touched.popitem(last=False)
                await self.db.touch_user(user.id, user.first_name, user.username)
        data["users"] = self
        return await handler(event, data)
