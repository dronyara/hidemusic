"""Keeps users' names fresh (friends and the feed show them) and drops everything from banned users."""

import time

from aiogram import BaseMiddleware

from .db import Database

TOUCH_EVERY = 300  # seconds between name/last_seen updates for one user


class Users(BaseMiddleware):
    def __init__(self, db: Database) -> None:
        self.db = db
        self.banned: set[int] = set()
        self._touched: dict[int, float] = {}

    async def refresh_bans(self) -> None:
        self.banned = await self.db.banned_ids()

    async def __call__(self, handler, event, data):
        user = data.get("event_from_user")
        if user:
            if user.id in self.banned:
                return None
            if time.monotonic() - self._touched.get(user.id, 0) > TOUCH_EVERY:
                self._touched[user.id] = time.monotonic()
                await self.db.touch_user(user.id, user.first_name, user.username)
        data["users"] = self
        return await handler(event, data)
