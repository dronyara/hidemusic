import unittest, tempfile, time
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch
from types import SimpleNamespace as NS
from musicbot.yn_worker import Journal, Sample
from musicbot.ynison import Monitor
from musicbot.models import Track
from musicbot.sharing import Sharing
from musicbot.downloader import Downloader, Progress, DownloadError
from musicbot.handlers.search import open_link, on_text


class Pilot(unittest.IsolatedAsyncioTestCase):
    async def test_history(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            sharing = Mock(scrobble=AsyncMock())
            monitor = Monitor(sharing, root)
            path = root / "1.db"
            j = Journal(path)
            for i in range(20):
                j.feed(Sample("t","title","a","b",None,32,i,False,"dev",0), i, time.time())
            j.db.close()
            await monitor.sync(1,path)
            await monitor.sync(1,path)
            sharing.scrobble.assert_awaited_once()
            self.assertIsNone(monitor.latest(2))
            now = await Sharing._listening_snapshot(NS(ynison=monitor,metadata_track=Sharing.metadata_track), {"id":1})
            self.assertTrue(now.playing)
            self.assertEqual(now.track.album,"b")

    async def test_podcast(self):
        with tempfile.TemporaryDirectory() as d:
            dl = Downloader(NS(data_dir=Path(d), max_parallel=1,max_file_mb=50,max_duration=1800),None,None)
            dl._fetch = AsyncMock()
            dl._decorate = AsyncMock(return_value=None)
            async def convert(src,path,quality):
                self.assertLessEqual(quality*duration*125,49000000)
                path.touch()
            dl._convert = convert
            for duration in (1801,3600,7200,14400,14401):
                t = Track("pod","abc","episode","author",duration)
                if duration <= 14400:
                    async with dl.download(t,320,Progress()) as result:
                        self.assertTrue(result.path.exists())
                else:
                    with self.assertRaises(DownloadError):
                        async with dl.download(t,320,Progress()):
                            self.fail()

    async def test_link_and_search(self):
        track = Track("yt","abc","episode","author",3600)
        music = Mock(cfg=NS(max_duration=1800), open_link=AsyncMock(return_value=(None,[track],None)))
        db = AsyncMock()
        message = AsyncMock()
        with patch("musicbot.handlers.search.safe_edit",new_callable=AsyncMock) as edit:
            await open_link(message,"yt_track","abc",bot=None,db=db,music=music)
            self.assertEqual(edit.await_args.args[2].inline_keyboard[0][0].callback_data,"dl:pod:abc")
            message.text = "(подкаст) name"
            music.parse = AsyncMock(return_value=None)
            music.youtube.episodes = AsyncMock(return_value=db.save_tracks.await_args.args[0])
            await on_text(message,None,db,music,None)
            self.assertEqual(music.remember.call_args.args[1].source,"pod")

    async def test_vault(self):
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        from cryptography.exceptions import InvalidTag
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            m = Monitor(Mock(), root)
            m.cipher = AESGCM(bytes(32))
            m.login = AsyncMock(return_value="test_only")
            import asyncio
            m.spawn = AsyncMock(side_effect=asyncio.CancelledError)
            with self.assertRaises(asyncio.CancelledError):
                await m.run(1, AsyncMock())
            data = (root/"1.enc").read_bytes()
            self.assertNotIn(b"test_only",data)
            self.assertEqual(m.cipher.decrypt(data[:12],data[12:],b"1"),b"test_only")
            with self.assertRaises(InvalidTag):
                m.cipher.decrypt(data[:12],data[12:],b"2")
