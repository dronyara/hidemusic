import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock

from musicbot.db import Database
from musicbot.friends import Friends, parse_profile
from musicbot.nowplaying import Listening


class FriendsTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.db = Database(":memory:")
        await self.db.connect()
        self.addAsyncCleanup(self.db.close)
        self.user = await self.db.get_user(5)
        await self.db.get_user(6)
        song = Listening("First", "Artist", None, None, True, 184, 237, "test")
        other = Listening("Second", "Artist", None, None, False)
        self.provider = SimpleNamespace(
            profile=AsyncMock(return_value={"name":"Test"}), check=AsyncMock(return_value=None),
            listening=AsyncMock(return_value=song), recent=AsyncMock(return_value=[song, other]))
        self.sharing = SimpleNamespace(db=self.db, statsfm=self.provider, listenbrainz=self.provider,
                                       card_file=AsyncMock(return_value="friend-photo"), card_posts={})
        self.f = self.sharing.friends = Friends(self.sharing)

    async def add(self):
        data = await self.f.request(5, dict(action="add", name="@test", service="statsfm"))
        return data["profiles"][0]["id"]

    async def test_statsfm_nickname(self):
        add = dict(action="add", name="https://stats.fm/user/123", nickname="  Мой друг  ")
        p, = (await self.f.request(5, add))["profiles"]
        self.assertEqual((p["name"], p["display"]), ("123", "Мой друг"))
        slot = await self.f.board._slot(5, p)
        self.assertEqual(slot.name, "Мой друг")
        self.provider.listening.assert_awaited_with("123")
        rename = dict(action="rename", id=p["id"], nickname="Дрон")
        with self.assertRaises(ValueError):
            await self.f.request(6, rename)
        with self.assertRaises(ValueError):
            await self.f.request(5, dict(rename, nickname="а"*33))
        await self.f.request(5, rename)
        self.assertEqual((await self.f.profiles(5))[0]["display"], "Дрон")
        await self.f.request(5, dict(rename, nickname=" "))
        self.assertEqual((await self.f.board._slot(5, (await self.f.profiles(5))[0])).name, "123")

    async def test_links(self):
        self.assertEqual(parse_profile("https://listenbrainz.org/user/abc/"), ("listenbrainz", "abc"))
        self.assertEqual(parse_profile("stats.fm/user/abc"), ("statsfm", "abc"))
        for bad in ["..", "https://example.com/user/x", "a/b", ""]:
            with self.assertRaises(ValueError):
                parse_profile(bad)

    async def test_search(self):
        data = await self.f.request(5, dict(action="search", name="@test"))
        self.assertEqual({x["service"] for x in data["matches"]}, {"statsfm","listenbrainz"})
        self.provider.profile.side_effect = TimeoutError
        data = await self.f.request(5, dict(action="search", name="@test"))
        self.assertEqual(data["matches"], [dict(service="listenbrainz",name="test")])

    async def test_private(self):
        self.provider.profile.return_value = {"privacySettings":{"currentlyPlaying":False}}
        with self.assertRaises(ValueError):
            await self.add()

    async def test_history_and_access(self):
        fid = await self.add()
        self.assertEqual(fid, await self.add())
        self.assertEqual(len(await self.f.profiles(5)), 1)
        self.assertFalse(await self.f.profiles(6))
        with self.assertRaises(ValueError):
            await self.f.request(6, dict(action="remove", id=fid))
        songs = (await self.f.request(5,dict(action="history",id=fid)))["songs"]
        self.assertEqual([x["title"] for x in songs], ["First","Second"])
        token = songs[1]["token"]
        self.assertIsNone(await self.f.resolve(6, token))
        self.assertEqual((await self.f.resolve(5,token))[1].title, "Second")
        await self.f.request(5,dict(action="remove",id=fid))
        self.assertIsNone(await self.f.resolve(5,token))

    async def test_inline(self):
        from musicbot.handlers.inline import _friend_results
        fid = await self.add()
        q = SimpleNamespace(from_user=SimpleNamespace(id=5), chat_type="private")
        prefs = dict(self.user, card_attach=0, second_enabled=1, second_card_attach=0)
        songs = (await self.f.request(5,dict(action="now",id=fid)))["songs"]
        for query in ["друзья tes", "friend:"+songs[0]["token"]]:
            results = await _friend_results(q,query,prefs,self.sharing,lambda t:t.title)
            self.assertEqual(len(results),3)
            self.assertEqual(len({r.id for r in results}),3)
            self.assertIn("test · stats.fm",results[0].title)
        await self.f.request(5, dict(action="rename", id=fid, nickname="Мой друг"))
        for query in ("друзья мой ДРУГ", "друзья test"):
            results = await _friend_results(q, query, prefs, self.sharing, lambda t: t.title)
            self.assertIn("Мой друг · stats.fm", results[0].title)
            self.assertEqual(results[2].id,"sp:test")
        self.assertEqual(self.sharing.card_posts,{})

    async def test_telegram_search(self):
        await self.db.touch_user(6, "Friend", "Example")
        for value in ("@example", "https://t.me/Example", "6"):
            data = await self.f.request(5, dict(action="search", name=value, service="telegram"))
            result, = data["matches"]
            self.assertEqual(result["username"], "Example")
            self.assertNotIn("id", result)
        for value in ("5", "999999"):
            with self.assertRaises(ValueError):
                await self.f.request(5, dict(action="add", name=value, service="telegram"))
        self.assertIsNone(await self.db.get_user_if_exists(999999))
        await self.db.set_user(6, banned=1)
        with self.assertRaises(ValueError):
            await self.f.request(5, dict(action="search", name="6", service="telegram"))

    async def test_telegram_consent(self):
        from musicbot.models import Track
        await self.db.touch_user(6, "Friend", "Example")
        await self.db.get_user(7)
        await self.add()
        data = await self.f.request(5, dict(action="add", name="t.me/Example"))
        key = data["pending"][0]["id"]
        self.assertLess(key, 0)
        self.assertFalse(data["pending"][0]["incoming"])
        self.assertTrue((await self.f.request(6, {}))["pending"][0]["incoming"])
        for uid in (5, 7):
            for action in ("accept","now","history"):
                with self.assertRaises(ValueError):
                    await self.f.request(uid, dict(action=action, id=key))
        with self.assertRaises(ValueError):
            await self.f.request(7, dict(action="remove", id=key))
        reverse = await self.f.request(6, dict(action="add", name="5", service="telegram"))
        self.assertEqual(len(reverse["pending"]), 1)
        await self.f.request(6, dict(action="accept",id=key))
        self.assertEqual(len(await self.f.profiles(5)), 2)
        await self.db.touch_user(6, "Friend", "Updated")
        self.assertEqual((await self.f.profiles(5))[0]["name"], "Updated")
        self.sharing.listening = AsyncMock(return_value=None)
        t = Track("yt","test","Title","Artist",180)
        await self.db.save_tracks([t])
        await self.db.add_listen(6,t.key)
        songs = (await self.f.request(5,dict(action="history",id=key)))["songs"]
        self.assertEqual(songs[0]["title"],"Title")
        self.sharing.listening.return_value = SimpleNamespace(track=t,playing=True,position=10)
        self.assertTrue((await self.f.request(5,dict(action="now",id=key)))["songs"][0]["playing"])
        token = songs[0]["token"]
        self.assertIsNotNone(await self.f.resolve(5,token))
        await self.f.request(6, dict(action="remove",id=key))
        self.assertIsNone(await self.f.resolve(5,token))
        self.assertEqual(len(await self.f.profiles(5)),1)
        self.assertEqual(await self.f.profiles(6),[])

    async def test_decline(self):
        data = await self.f.request(5, dict(action="add",name="6",service="telegram"))
        key = data["pending"][0]["id"]
        await self.f.request(6, dict(action="remove",id=key))
        self.assertFalse((await self.f.request(5,{}))["pending"])
        with self.assertRaises(ValueError):
            await self.f.request(6,dict(action="accept",id=key))
