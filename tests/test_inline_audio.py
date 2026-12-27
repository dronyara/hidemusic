import asyncio
import unittest
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock

from musicbot.db import Database
from musicbot.handlers import inline
from musicbot.models import Track, MATCHED_ON_YOUTUBE
from musicbot.sharing import NowPlaying


class InlineAudio(unittest.IsolatedAsyncioTestCase):
    async def test_remaster(self):
        from musicbot.sources.youtube import YouTubeSource
        from musicbot.statcards import matched_cover
        from dataclasses import replace
        plain = Track("yt","plain","Heaven Knows I'm Miserable Now","The Smiths",215,"cover")
        requested = replace(plain,source="lf",title=plain.title+" - 2011 Remaster",cover=None)
        exact = replace(plain,id="2011",title=plain.title+" (Remastered 2011)")
        wrong = [replace(plain,title=plain.title+suffix) for suffix in
                 (" (2008 Remaster)"," (Live)"," (Cover)"," (Instrumental)")]
        wrong += [replace(plain,duration=218),replace(plain,artist="Another band"),replace(plain,duration=0)]
        yt=YouTubeSource.__new__(YouTubeSource)
        for hits, expected in [(wrong,[]),(wrong+[plain],[plain]),([plain,exact],[exact])]:
            yt._matches={}
            yt.search=AsyncMock(return_value=hits)
            self.assertEqual(await yt.matches(requested),expected)
        self.assertEqual(matched_cover(requested,plain),"cover")
        for other in wrong:
            self.assertIsNone(matched_cover(requested,other))

    async def asyncSetUp(self):
        self.db = Database(":memory:")
        await self.db.connect()
        self.addAsyncCleanup(self.db.close)
        self.user = {"card_theme":"winamp", "quality":192, "card_attach":1}
        self.db.get_user = AsyncMock(return_value=self.user)
        self.sharing = NS(db=self.db, card_file=AsyncMock(return_value="card"),
                          audio_file=Mock(), card_posts={})
        self.query = NS(from_user=NS(id=17))
        self.song = Track("lf","abc","Rabies","Aesop Rock",185)
        self.now = NowPlaying(self.song,False,None,"Apple Music")

    async def test_auto_retry(self):
        self.assertIn(self.song.source,MATCHED_ON_YOUTUBE)
        failure = asyncio.get_running_loop().create_future()
        failure.set_result(None)
        self.sharing.audio_file.return_value = failure
        item = await inline._card_result(self.query,self.now,self.user,self.sharing,friend="friend")
        bot = AsyncMock()
        music = NS(track=self.db.get_track)
        await inline.on_chosen(NS(result_id=item.id,from_user=self.query.from_user,
                                  inline_message_id="post"),bot,self.db,music,self.sharing)
        bot.edit_message_reply_markup.assert_not_called()
        button = item.reply_markup.inline_keyboard[0][0]
        inline._card_tokens.pop(item.id[7:])
        success = asyncio.get_running_loop().create_future()
        success.set_result("audio")
        self.sharing.audio_file.return_value = success
        self.db.add_card_track = AsyncMock()
        call = NS(data=button.callback_data,from_user=NS(id=88),message=None,
                  inline_message_id="post",answer=AsyncMock())
        await inline.on_load_placeholder(call,bot,self.db,music,self.sharing)
        blocks = bot.edit_message_text.await_args.kwargs["rich_message"].blocks
        self.assertEqual((blocks[0].photo.media,blocks[1].audio.media),("card","audio"))
        self.sharing.audio_file.assert_called_with(self.song,192,17)

    async def test_modes(self):
        for mode in (0,2):
            self.user["card_attach"] = mode
            item = await inline._card_result(self.query,self.now,self.user,self.sharing)
            self.assertEqual(bool(item.reply_markup),mode==2)
        self.sharing.audio_file.assert_not_called()
        await self.db.set_file(self.song.key,192,"cached")
        self.user["card_attach"] = 1
        item = await inline._card_result(self.query,self.now,self.user,self.sharing)
        self.assertEqual(item.input_message_content.rich_message.blocks[1].audio.media,"cached")
        self.sharing.audio_file.assert_not_called()
