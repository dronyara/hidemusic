import asyncio
import json
import time
import unittest
from unittest.mock import AsyncMock
from musicbot.db import Database
from musicbot.sharing import Sharing
from musicbot.web.server import WebApp
from types import SimpleNamespace


class Delivery(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.db = Database(":memory:")
        await self.db.connect()
        self.addAsyncCleanup(self.db.close)
        await self.db.get_user(5)
        await self.db.set_user(5,push_token="test")
        self.s = Sharing.__new__(Sharing)
        self.s.db = self.db
        self.s.matched = AsyncMock(side_effect=TimeoutError())
        self.s.apple_cover = AsyncMock(return_value=None)
        self.app = SimpleNamespace(sharing=self.s, db=self.db)
        self.at = int(time.time())

    async def send(self, kind, device="pc"):
        listen = dict(track_metadata=dict(track_name="Песня",artist_name="Группа",
            additional_info=dict(duration=190,position=45.4)),listened_at=self.at)
        body=dict(device=device,listen_type=kind,payload=[] if kind=="paused" else [listen])
        req=SimpleNamespace(match_info={"tail":"1/submit-listens"},headers={"Authorization":"Token test"},
                            method="POST",text=AsyncMock(return_value=json.dumps(body)))
        return await WebApp.listenbrainz_api(self.app,req)

    async def test_confirmation_after_write(self):
        response = await self.send("single")
        self.assertEqual(response.status,200)
        self.assertEqual(len(await self.db.listens_since(5,0)),1)
        self.s.matched.assert_not_called()
        await asyncio.gather(self.send("single"),self.send("single"))
        self.assertEqual(len(await self.db.listens_since(5,0)),1)
        self.at += 60
        await self.send("single")
        self.assertEqual(len(await self.db.listens_since(5,0)),2)

    async def test_pause_only_own_session(self):
        await self.send("playing_now")
        await self.send("playing_now","android")
        await self.send("paused")
        user = await self.db.get_user(5)
        self.assertEqual(json.loads(user["pushed"])["device"],"android")
        now=await self.s._pushed_listening(user)
        self.assertTrue(now.playing)
        self.assertEqual(now.track.title,"Песня")
        self.assertEqual(now.track.source,"lf")
        await self.send("paused","android")
        self.assertIsNone((await self.db.get_user(5))["pushed"])

    async def test_stale_session_not_live(self):
        now=await self.s._pushed_listening(dict(pushed=json.dumps(
            dict(device="pc",title="Song",artist="A",duration=300,position=20,ts=time.time()-61))))
        self.assertFalse(now.playing)
