import asyncio,unittest
from unittest.mock import AsyncMock,MagicMock
from musicbot.models import Track
from musicbot.sharing import Sharing
from musicbot.nowplaying import Listening
from musicbot.sources.youtube import YouTubeSource
from musicbot.downloader import Downloader
from musicbot.handlers.inline import on_inline

class NewRelease(unittest.IsolatedAsyncioTestCase):
    async def test_podcast(self):
        yt=YouTubeSource.__new__(YouTubeSource)
        yt._ytm=MagicMock()
        yt._ytm.search.return_value=[dict(resultType=t,title=t,videoId=str(i),podcast=dict(name='Podcast')) for i,t in enumerate(['video','song','episode','episode'])]
        yt._ytm.get_song.return_value={'videoDetails':{'lengthSeconds':'5200'}}
        hits=await yt.episodes('show')
        self.assertEqual(len(hits),2)
        self.assertTrue(all(x.source=='pod' and x.duration==5200 for x in hits))
        self.assertEqual(await Downloader.source_url(None,hits[0]),'https://www.youtube.com/watch?v=2')
    async def test_inline(self):
        bot=AsyncMock()
        db=AsyncMock()
        db.get_user.return_value={'quality':320}
        db.get_file.return_value=None
        music=AsyncMock()
        music.youtube.episodes.return_value=[Track('pod','abc','test','Podcast',3000)]
        q=AsyncMock(query='(Подкаст) Test',chat_type='private')
        q.from_user.id=123
        await on_inline(q,bot,MagicMock(),db,music,MagicMock(),None)
        music.youtube.episodes.assert_awaited_once_with('Test')
        music.search_all.assert_not_called()
        self.assertEqual(q.answer.await_args.args[0][0].id,'pod:abc')
    async def test_sc(self):
        obj=Sharing.__new__(Sharing)
        obj.music=AsyncMock()
        obj.db=AsyncMock()
        for title,artist in [('awake w/ deet','nicopatty'),('couldnt be anyone demo','nico')]:
            now=Listening(title,artist,None,None,True,duration=117,platform='SoundCloud')
            obj.music.soundcloud.search.return_value=[Track('sc','a',title,'Other',117,'wrong','wrong')]
            self.assertIsNone(await obj.matched(now))
            obj.music.soundcloud.search.return_value=[Track('sc','b',title,artist,117,'right','wrong')]
            t=await obj.matched(now)
            self.assertEqual((t.title,t.artist,t.album,t.cover),(title,artist,None,'right'))
        obj.music.youtube.match.assert_not_called()
    def test_explicit(self):
        self.assertEqual(Sharing.clean_metadata(dict(title='Test E',album='E'),'vk'),dict(title='Test',album=None))
        self.assertEqual(Sharing.clean_metadata(dict(title='Test E'),'soundcloud')['title'],'Test E')
        self.assertEqual(Sharing.clean_metadata(dict(title='E'),'vk')['title'],'E')

