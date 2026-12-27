import unittest
from unittest.mock import AsyncMock, MagicMock

from musicbot import cards
from musicbot.lyrics import Lyrics

SONG = dict(artistName="Ёлка", trackName="Песня", duration=180, plainLyrics="Верный текст")
HIT = dict(title="Песня", artists=[{"name":"Ёлка"}], duration_seconds=180, videoId="v")


class TestLyrics(unittest.IsolatedAsyncioTestCase):
    def source(self, direct=None, search=None, hits=None):
        self.lyrics = Lyrics()
        http = MagicMock()
        def get(url, params):
            result = direct if url.endswith("/get") else search
            response = MagicMock(status=200 if result is not None else 404)
            response.json = AsyncMock(return_value=result)
            response.__aenter__.return_value = response
            return response
        http.get.side_effect = get
        self.lyrics._session = AsyncMock(return_value=http)
        yt = self.lyrics._yt = MagicMock()
        yt.search.return_value = hits or []
        yt.get_watch_playlist.return_value = {"lyrics":"id", "tracks":[{"videoId":"v"}]}
        yt.get_lyrics.return_value = {"lyrics":"Текст с YouTube"}
        return yt

    async def lookup(self, **kw):
        return await self.lyrics.for_track(**dict({"artist":"Елка", "title":"Песня", "duration":180}, **kw))

    async def test_exact_synced(self):
        self.source(dict(SONG, syncedLyrics="[00:01]Раз\n[00:08]Два"))
        self.assertEqual(await self.lookup(position=9, title="Песня (Official Video)"), (["Раз","Два"],1))

    async def test_wrong_artist_and_remix(self):
        self.source(dict(SONG, artistName="Другой"), [dict(SONG, trackName="Песня (Remix)")])
        self.assertIsNone(await self.lookup())

    async def test_exact_plain_over_similar_synced(self):
        self.source(search=[dict(SONG, trackName="Песня 2", syncedLyrics="[00:00]Чужой"), SONG])
        self.assertEqual(await self.lookup(), (["Верный текст"],-1))

    async def test_duration_and_album_cache(self):
        self.source(SONG)
        self.assertTrue(await self.lookup(duration=183))
        self.assertIsNone(await self.lookup(duration=184))
        self.assertIsNone(await self.lookup(duration=200,album="Другое издание"))
        self.assertEqual(len(self.lyrics._cache),3)

    async def test_instrumental(self):
        yt = self.source(dict(SONG, instrumental=True), [SONG], [HIT])
        self.assertIsNone(await self.lookup())
        self.assertIsNone(await self.lookup(title="Песня (Instrumental)"))
        yt.search.assert_not_called()

    async def test_placeholders(self):
        for text in ("[Instrumental]", "♪ ♫", "...", "Lyrics not available", "Lyrics are unavailable", "This song has no lyrics", "Текст песни недоступен"):
            self.source(dict(SONG, syncedLyrics="[00:01]"+text, plainLyrics=text), hits=[HIT])
            self.assertIsNone(await self.lookup())

    async def test_youtube_wrong(self):
        yt = self.source(hits=[dict(HIT,title="Песня live"),dict(HIT,artists=[]),dict(HIT,duration_seconds=300)])
        self.assertIsNone(await self.lookup())
        yt.get_lyrics.assert_not_called()

    async def test_youtube_valid(self):
        yt = self.source(hits=[dict(HIT,title="Песня 2"),HIT])
        yt.get_lyrics.return_value = {"lyrics":[{"text":"♪","start_time":0},{"text":"Раз","start_time":2000}]}
        self.assertEqual(await self.lookup(position=3),(["Раз"],0))

    async def test_youtube_placeholder(self):
        yt = self.source(hits=[HIT])
        yt.get_lyrics.return_value = {"lyrics":"[Instrumental]"}
        self.assertIsNone(await self.lookup())

    async def test_wrong_queue(self):
        yt = self.source(hits=[HIT])
        yt.get_watch_playlist.return_value = {"lyrics":"id","tracks":[{"videoId":"other"}]}
        self.assertIsNone(await self.lookup())

    async def test_render_without_unverified_text(self):
        self.source(search=[dict(SONG,artistName="Другой")])
        answer = await self.lookup()
        card = cards.CardData("Ты","Песня","Елка")
        expected = cards.render(card)
        card.lyrics = answer[0] if answer else None
        self.assertEqual(cards.render(card), expected)
        card.lyrics = ["Верный текст"]
        self.assertNotEqual(cards.render(card), expected)

    async def test_timed_card_never_starts_plain_text(self):
        self.source(SONG, [SONG])
        self.assertIsNone(await self.lookup(position=140))
        self.assertEqual(await self.lookup(), (["Верный текст"], -1))

    async def test_timed_youtube_fallback(self):
        yt = self.source(SONG, [SONG], [HIT])
        yt.get_lyrics.return_value = {"lyrics":[{"text":"Конец","start_time":140000}]}
        self.assertEqual(await self.lookup(position=150), (["Конец"], 0))

    async def test_transliterated_credits(self):
        plain = dict(SONG, artistName="Mikhail Boyarskiy, Фестиваль", trackName="Всё пройдёт", duration=236)
        synced = dict(plain, artistName="Михаил Боярский, Фестиваль", duration=238,
                      syncedLyrics="[00:01]Начало\n[03:00]Конец")
        wrong = dict(synced, artistName="Михаил Боярский", duration=237, syncedLyrics="[00:01]Другая запись")
        self.source(plain, [wrong, plain, synced])
        answer = await self.lyrics.for_track(plain["artistName"], "Всё пройдёт", duration=237, position=184)
        self.assertEqual(answer, (["Начало","Конец"], 1))
