import asyncio
import json
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock
from musicbot.db import Database
from musicbot.sharing import Sharing, NowPlaying
from musicbot.friends import Friends


class Consistency(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        db = self.db = Database(":memory:")
        await db.connect()
        self.addAsyncCleanup(db.close)
        await db.get_user(5)
        await db.set_user(5, friends_style=json.dumps({"showSelf": True}))
        s = self.s = Sharing.__new__(Sharing)
        s.db = db
        s.friends = Friends(s)
        s.stats = SimpleNamespace(artwork=AsyncMock(return_value=None))
        s._statsfm_listening = s._lastfm_listening = AsyncMock(return_value=None)
        self.old = dict(title="sleep mode", artist="ONDA ANDAR", duration=172)
        self.new = dict(title="freak out!", artist="chopper!", duration=137, device="pc")
        self.at = int(time.time()) - 197
        s._listenbrainz_listening = AsyncMock(return_value=NowPlaying(
            s.metadata_track(self.old),False,None,"ListenBrainz",self.at))
        await s.scrobble(5,self.old,self.at)

    async def test_pause_no_extra_listen(self):
        await self.s.push_now(5,self.new)
        await self.s.stop_now(5,"pc")
        user = await self.db.get_user(5)
        now = await self.s.listening(user)
        self.assertEqual(now.track.title,"freak out!")
        self.assertFalse(now.playing)
        self.assertEqual((await self.s.friends._user_songs(user,False))[0].title,now.track.title)
        self.assertEqual(len(await self.s.local_scrobbles(5)),1)
        await self.db.set_user(5,last_device_song=json.dumps(dict(self.new,ts=self.at-1)))
        self.assertEqual((await self.s.listening(await self.db.get_user(5))).track.title,"sleep mode")

    async def test_article_cache(self):
        s=self.s
        s.saved_style=lambda user,col: json.loads(user[col])
        s.background_path=lambda uid:Path('no-such-background')
        s.icon_version=lambda uid:0
        s.friends.profiles=AsyncMock(return_value=[dict(name="A",service="statsfm",id=4)])
        s.friends._music_songs=AsyncMock(return_value=[])
        board=s.friends.board
        async def build(uid,user,rows,pages):
            return rows[0].song.title
        board._build=build
        self.assertEqual(await board.article(5),"sleep mode")
        await s.push_now(5,self.new)
        await s.stop_now(5,"pc")
        task=asyncio.create_task(s.listening(await self.db.get_user(5)))
        self.assertEqual(await board.article(5,quick=True,listening=task),"freak out!")
        self.assertEqual(s._listenbrainz_listening.await_count,2)

    async def test_live_and_local_only(self):
        self.s._listenbrainz_listening.return_value=None
        self.assertEqual((await self.s.listening(await self.db.get_user(5))).track.title,"sleep mode")
        await self.s.push_now(5,self.new)
        self.s.matched=AsyncMock(return_value=None)
        now=await self.s.listening(await self.db.get_user(5))
        self.assertTrue(now.playing)
        self.assertEqual(now.track.title,"freak out!")
