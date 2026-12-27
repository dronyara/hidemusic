import asyncio
import io
import json
from pathlib import Path
from musicbot import layout, poster
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

from aiogram.types import Chat, InaccessibleMessage, Message
from PIL import Image

from musicbot.db import Database
from musicbot.friendboard import FriendBoard, Slot, render_page
from musicbot.friends import Friends
from musicbot.handlers.social import friend_answer
from musicbot.nowplaying import Listening


class Requests(unittest.IsolatedAsyncioTestCase):
    async def test_friend_photo_access(self):
        await self.f.request(1, self.add, bot=self.bot)
        link = -(await self.f.request(2, {}))["pending"][0]["id"]
        self.assertEqual(await self.f.avatar_target(2,link),1)
        self.assertIsNone(await self.f.avatar_target(3,link))
        await self.db.conn.execute("DELETE FROM telegram_friends")
        self.assertIsNone(await self.f.avatar_target(2,link))

    async def asyncSetUp(self):
        self.db = Database(":memory:")
        await self.db.connect()
        self.addAsyncCleanup(self.db.close)
        self.bot = SimpleNamespace(send_message=AsyncMock())
        self.sharing = SimpleNamespace(db=self.db)
        self.f = self.sharing.friends = Friends(self.sharing)
        await self.db.touch_user(1, "<Friend>", "nickname")
        await self.db.touch_user(2, "Other", "other")
        self.add = dict(action="add", service="telegram", name="other")

    async def handle(self, data, uid=2):
        message = MagicMock(spec=Message)
        message.chat = SimpleNamespace(type="private", id=uid)
        message.edit_reply_markup = AsyncMock()
        message.edit_text = AsyncMock()
        message.html_text = "Заявка"
        call = SimpleNamespace(data=data, message=message, from_user=SimpleNamespace(id=uid), answer=AsyncMock())
        await friend_answer(call, self.sharing)
        return message

    async def test_buttons_and_replay(self):
        await self.f.request(1, self.add, bot=self.bot)
        await self.f.request(1, self.add, bot=self.bot)
        self.bot.send_message.assert_awaited_once()
        args, kwargs = self.bot.send_message.await_args
        self.assertEqual(args[0], 2)
        self.assertIn("&lt;Friend&gt;", args[1])
        accept, decline = kwargs["reply_markup"].inline_keyboard[0]
        await self.handle(accept.callback_data, 1)
        self.assertFalse(await self.f.profiles(1))
        msg = await self.handle(accept.callback_data)
        msg.edit_text.assert_awaited_once()
        stale = await self.handle(decline.callback_data)
        stale.edit_reply_markup.assert_awaited_once()
        self.assertEqual(len(await self.f.profiles(1)), 1)

    async def test_partial_telegram_callback(self):
        await self.f.request(1, self.add, bot=self.bot)
        accept, decline = self.bot.send_message.await_args.kwargs["reply_markup"].inline_keyboard[0]
        call = SimpleNamespace(data=accept.callback_data, from_user=SimpleNamespace(id=2), answer=AsyncMock(),
                               message=InaccessibleMessage(chat=Chat(id=-10, type="group"), message_id=1, date=0))
        await friend_answer(call, self.sharing)
        self.assertFalse(await self.f.profiles(2))
        call.message = InaccessibleMessage(chat=Chat(id=2, type="private"), message_id=1, date=0)
        call.from_user.id = 1
        await friend_answer(call, self.sharing)
        self.assertFalse(await self.f.profiles(2))
        call.from_user.id = 2
        await friend_answer(call, self.sharing)
        self.assertEqual(len(await self.f.profiles(2)), 1)
        await self.f.request(2, dict(action="remove", id=(await self.f.profiles(2))[0]["id"]))
        await self.f.request(1, self.add, bot=self.bot)
        call.data = self.bot.send_message.await_args.kwargs["reply_markup"].inline_keyboard[0][1].callback_data
        call.message = None
        await friend_answer(call, self.sharing)
        self.assertFalse((await self.f.request(2, {}))["pending"])
        self.assertFalse(await self.f.profiles(2))

    async def test_declined_request(self):
        await self.f.request(1, self.add, bot=self.bot)
        button = self.bot.send_message.await_args.kwargs["reply_markup"].inline_keyboard[0][1]
        await self.handle(button.callback_data)
        self.assertFalse((await self.f.request(1, {}))["pending"])
        self.assertFalse(await self.f.profiles(2))

    async def test_delivery_failure_keeps_request(self):
        self.bot.send_message.side_effect = TimeoutError()
        result = await self.f.request(1, self.add, bot=self.bot)
        self.assertFalse(result["notified"])
        self.assertEqual(len((await self.f.request(2, {}))["pending"]), 1)


class Boards(unittest.IsolatedAsyncioTestCase):
    async def test_faces(self):
        buf=io.BytesIO()
        Image.new("RGB",(50,50),"red").save(buf,"PNG")
        slot = Slot("Илья","Telegram", self.song,avatar=buf.getvalue())
        for mode in ("list","grid"):
            style = dict(friendLayout=mode,theme="night")
            base=render_page([slot],1,1,style)
            photo=render_page([slot],1,1,dict(style,showFriendAvatars=True))
            self.assertNotEqual(base,photo)
            if mode=="grid":
                r,g,b=Image.open(io.BytesIO(photo)).getpixel((190,370))
                self.assertLess(b-r,15)

    async def asyncSetUp(self):
        self.song = Listening("Title", "Artist", None, None, True, 184, 237)
        self.sharing = SimpleNamespace(stash_photo=AsyncMock(side_effect=lambda uid, data: str(len(data))))
        self.sharing.db = Database(":memory:")
        await self.sharing.db.connect()
        self.addAsyncCleanup(self.sharing.db.close)
        await self.sharing.db.touch_user(1, "Дрон", "dron")
        self.sharing.saved_style = lambda user, col: json.loads(user.get(col) or "null")
        self.sharing.background_path = lambda uid: Path("no-such-background")
        self.sharing.icon_version = lambda uid: 0
        self.sharing.avatar = self.sharing.background = self.sharing.badge = AsyncMock(return_value=None)
        self.friends = SimpleNamespace(sharing=self.sharing, profiles=AsyncMock(),
                                       _music_songs=AsyncMock(return_value=[self.song]))
        self.board = FriendBoard(self.friends)

    async def test_inline_thumbnail_and_launch(self):
        from musicbot.handlers.inline import _app_button, _friends_article
        from musicbot.handlers.menu import cmd_start_app
        from musicbot import mediatoken
        from urllib.parse import urlsplit, parse_qs
        self.friends.profiles.return_value = [dict(name="Friend", service="statsfm", id=4)]
        self.friends.board = self.board
        self.sharing.friends = self.friends
        self.sharing.cfg = SimpleNamespace(bot_token="test")
        url = "https://example.org/"
        article = await _friends_article(self.sharing, 1, url)
        link = urlsplit(article.thumbnail_url)
        self.assertEqual(link.path, "/media/friends.jpg")
        self.assertEqual(mediatoken.check("test", parse_qs(link.query)["t"][0]), 1)
        self.assertIsNone((await self.board.article(1)).thumbnail_url)
        self.assertEqual(_app_button(url).start_parameter, "open_app")
        self.assertIsNone(_app_button(url).web_app)
        msg = SimpleNamespace(answer=AsyncMock())
        await cmd_start_app(msg, url)
        self.assertEqual(msg.answer.await_args.kwargs["reply_markup"].inline_keyboard[0][0].web_app.url, url)

    def test_grid_and_service_icons(self):
        slots = [Slot("Друг", "Spotify", self.song)] * 6
        for mode in ("list", "grid"):
            style = {"friendLayout": mode}
            plain = render_page(slots, 1, 1, style)
            self.assertNotEqual(plain, render_page(slots, 1, 1, dict(style, showServiceIcons=True)))
            no_icon = [Slot("Друг", "stats.fm", self.song)]
            self.assertEqual(render_page(no_icon, 1, 1, style),
                             render_page(no_icon, 1, 1, dict(style, showServiceIcons=True)))

    async def test_slides(self):
        for count in (0, 1, 6, 7, 13):
            self.friends.profiles.return_value = [
                dict(name=f"friend{i}", service="statsfm", id=i+1) for i in range(count)]
            self.sharing.stash_photo.reset_mock()
            a, b = await asyncio.gather(self.board.article(1), self.board.article(1))
            self.assertIs(a, b)
            if not count:
                self.assertIsNone(a)
                continue
            self.assertEqual(a.type, "article")
            block, = a.input_message_content.rich_message.blocks
            self.assertEqual(block.type, "photo" if count <= 6 else "slideshow")
            pages = (count + 5)//6
            if count > 6:
                self.assertEqual(len(block.blocks), pages)
            self.assertEqual(self.sharing.stash_photo.await_count, pages)
            self.assertIs(await self.board.article(1), a)

    async def test_removal_during_generation(self):
        self.friends.profiles.side_effect = [[dict(name="Friend",service="statsfm",id=4)], []]
        with self.assertRaises(ValueError):
            await self.board.article(1)
        self.sharing.stash_photo.assert_not_called()

    async def test_saved_design_and_preview(self):
        self.friends.profiles.return_value = [dict(name=f"friend{i}", service="statsfm", id=i+1) for i in range(7)]
        first, paper = await asyncio.gather(self.board.preview(1, None), self.board.preview(1, {"theme": "paper"}))
        self.assertNotEqual(first, paper)
        self.sharing.stash_photo.assert_not_called()
        await self.board.article(1)
        self.assertEqual(self.sharing.stash_photo.await_args_list[0].args[1], first)
        await self.sharing.db.set_user(1, friends_style=json.dumps({"theme": "paper"}))
        await self.board.article(1)
        self.assertEqual(self.sharing.stash_photo.await_count, 4)
        self.assertEqual(self.sharing.stash_photo.await_args_list[2].args[1], paper)
        self.assertEqual(self.sharing.stash_photo.await_args.args[1], await self.board.preview(1, None, 2))
        self.assertEqual(self.friends._music_songs.await_count, 7)
        self.assertFalse((await self.sharing.db.get_user(1)).get("stat_style"))

    def test_free_layout_sixth_friend(self):
        slots = [Slot(str(i), "Spotify", self.song) for i in range(6)]
        style = {"elements": layout.default_poster("friends")}
        self.assertNotEqual(render_page(slots, 1, 1, style),
                            render_page(slots[:-1]+[Slot("Other", "Lane")], 1, 1, style))

    def test_missing_data(self):
        slots = [Slot("Long name "*20, "Spotify", self.song), Slot("Other", "ListenBrainz")]
        data = render_page(slots, 1, 1)
        self.assertEqual(Image.open(io.BytesIO(data)).size, (poster.W, poster.H))
