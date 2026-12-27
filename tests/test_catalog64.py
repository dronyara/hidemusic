import unittest
from unittest.mock import AsyncMock, patch
from types import SimpleNamespace as NS
from musicbot.catalog_links import alternatives
from musicbot.models import Track
from musicbot.handlers import inline,search


class Catalog(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.t=Track("sc","0","Song","Band",180)
        self.sources={code:NS(search=AsyncMock(return_value=[Track(code,"1","Song","Band",180)])) for code in ("dz","bc","yt")}
        self.m=NS(source=self.sources.get,search=AsyncMock(return_value=[]),enabled_sources=lambda:["sc","yt"],remember=lambda *_:None)

    async def test_links(self):
        self.sources['bc'].search.return_value[0].url='https://band.bandcamp.com/track/song'
        kb=await alternatives(self.m,"Band Song",self.t)
        self.assertEqual([r[0].url for r in kb.inline_keyboard],['https://www.deezer.com/track/1','https://music.youtube.com/watch?v=1','https://band.bandcamp.com/track/song'])

    async def test_partial(self):
        self.sources['dz'].search.side_effect=TimeoutError
        self.sources['yt'].search.return_value[0].artist="Other"
        self.sources['bc'].can_search=False
        kb=await alternatives(self.m,"A & B",self.t)
        for row in kb.inline_keyboard:
            self.assertIn("A%20%26%20B",row[0].url)
        self.sources['bc'].search.assert_not_called()

    async def test_empty_chat(self):
        with patch.object(search,'safe_edit',new_callable=AsyncMock) as edit:
            await search.run_search(None,self.m,"sc","Band Song")
            self.assertIn("deezer.com",edit.await_args.args[2].inline_keyboard[0][0].url)

    async def test_inline_failure(self):
        bot=NS(edit_message_text=AsyncMock())
        with patch.object(inline,'safe_upload',AsyncMock(return_value=None)):
            await inline._swap_placeholder(bot,None,NS(music=self.m,audio_file=lambda *_:None),self.t,1,192,is_card=False,inline_message_id='abc')
        self.assertEqual(len(bot.edit_message_text.await_args.kwargs['reply_markup'].inline_keyboard),3)

