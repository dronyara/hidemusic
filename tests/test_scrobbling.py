import asyncio
import json
import unittest
from unittest.mock import AsyncMock, MagicMock, patch
from types import SimpleNamespace
from musicbot.sources.ranking import prioritize, source_query
from musicbot.models import Track
from musicbot.service import Music
from musicbot.lyrics import Lyrics, pick_window
from musicbot.sharing import Sharing
from musicbot.friends import Friends
from musicbot.web.server import WebApp


class Regression(unittest.IsolatedAsyncioTestCase):
    def test_prefix(self):
        for prefix, code in [("ютуб","yt"),("YouTube","yt"),("Sound Cloud","sc"),("Саундклауд","sc"),
                             ("ВК","vk"),("Deezer","dz"),("Bandcamp","bc"),("Спотифай","sp")]:
            self.assertEqual(source_query(f"({prefix})  Перемены"), (code,"Перемены"))
        self.assertEqual(source_query("(live) Песня"), (None,"(live) Песня"))
        music = Music.__new__(Music)
        music.enabled_sources = lambda: ["yt", "sc"]
        self.assertEqual(music.search_input("yt","(SC) test"),("sc","test",True))
        self.assertEqual(music.search_input("yt","test"),("yt","test",False))
        with self.assertRaises(ValueError):
            music.search_input("yt","(vk) test")

    def test_original(self):
        hits = [Track("yt",str(i),t,"Кино") for i,t in enumerate(
            ["Перемен (кавер)","Перемен cover","Перемен remix","Перемен"])]
        self.assertEqual(prioritize("кино перемен",hits)[0], hits[3])
        self.assertEqual(prioritize("перемен кавер",hits)[0], hits[0])

    def test_artist_and_title_over_reupload(self):
        repost = Track("sc", "1", "Burial-Archangel", "Uploader")
        original = Track("sc", "2", "Archangel", "Burial Uk")
        self.assertEqual(prioritize("Burial Archangel", [repost, original])[0], original)

    async def test_names(self):
        provider=SimpleNamespace(search_users=AsyncMock(return_value=[
            dict(customId="alex",displayName="Alex Kolya"),dict(customId="alex"),
            dict(id="invalid/path"),dict(id="hidden",privacySettings={"currentlyPlaying":False})]))
        f=Friends(SimpleNamespace(statsfm=provider,db=SimpleNamespace(conn=None)))
        results=await f.request(1,dict(action="search", name="Alex K", discover=True))
        self.assertEqual(results["matches"], [dict(service="statsfm",name="alex",display="Alex Kolya")])

    async def test_shared_lyrics(self):
        obj=Lyrics()
        obj._fetch=AsyncMock(return_value=([(4,"A"),(7,"B")],[]))
        answers=await asyncio.gather(*(obj.for_track("a","b",position=p) for p in (1,5,8)))
        self.assertEqual([a[1] for a in answers],[-1,0,1])
        obj._fetch.assert_awaited_once()

    async def test_lyrics_timeout(self):
        obj=Lyrics()
        response=MagicMock(status=200)
        response.__aenter__.return_value=response
        response.json=AsyncMock(return_value=[dict(artistName="A",trackName="B",duration=100,syncedLyrics="[00:01]Line")])
        client=MagicMock()
        client.get.side_effect=[TimeoutError(),response]
        obj._session=AsyncMock(return_value=client)
        self.assertEqual(await obj.for_track("A","B",duration=100,position=10),(["Line"],0))

    async def test_fractional_time(self):
        app=SimpleNamespace(db=SimpleNamespace(user_by_push_token=AsyncMock(return_value={"id":42})),
                            sharing=SimpleNamespace(push_now=AsyncMock()))
        info=dict(position=12.78,duration_ms="200000")
        body=dict(listen_type="playing_now",payload=[dict(track_metadata=dict(track_name="A",additional_info=info))])
        req=SimpleNamespace(match_info={"tail":"1/submit-listens"},headers={"Authorization":"Token t"},
                            method="POST",text=AsyncMock(return_value=json.dumps(body)))
        await WebApp.listenbrainz_api(app,req)
        self.assertEqual(app.sharing.push_now.await_args.args[2],12.78)
        self.assertEqual(app.sharing.push_now.await_args.args[1]["duration"],200)

    async def test_lookup_delay(self):
        obj=SimpleNamespace(matched=AsyncMock(return_value=Track("yt","v","song","artist",200,"art")))
        user={"pushed":json.dumps(dict(title="song",position=10.4,duration=200,ts=100))}
        with patch("musicbot.sharing.time") as clock:
            clock.time.side_effect=[101,103]
            now=await Sharing._pushed_listening(obj,user)
        self.assertAlmostEqual(now.position,13.4)
