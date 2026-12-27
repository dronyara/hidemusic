import asyncio
import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch
from types import SimpleNamespace as NS

from aiogram.exceptions import TelegramForbiddenError
from aiogram.methods import SendPhoto
from aiogram.types import Message
from musicbot import postoffice as post
from musicbot.db import Database
from musicbot.handlers import letters
from musicbot.web.gifts import event


class WinterMail(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Database(Path(tmp.name) / "test.sqlite")
        await self.db.connect()
        self.addAsyncCleanup(self.db.close)
        self.path = self.db.path
        from PIL import Image
        import shutil
        art = self.path.parent
        shutil.copyfile(post.ART / "MarckScript.ttf", art / "MarckScript.ttf")
        Image.new("RGB", (390, 844), "white").save(art / "00.png")
        for i in range(1, 39):
            shutil.copyfile(art / "00.png", art / f"{i:02}.png")
        self.enterContext(patch.object(post, "ART", art))
        self.bot = AsyncMock()
        self.bot.send_photo.return_value.message_id = 99
        designs = [dict(name=f"user {n}", original=f"user {n}", greeting="С Новым годом!",
                        match=hashlib.sha256(f"wish {n}".encode()).hexdigest()) for n in range(13)]
        fake = patch.object(post, "DESIGNS", designs)
        fake.start()
        self.addCleanup(fake.stop)
        for i in range(13):
            await self.db.conn.execute(
                "INSERT INTO users(id,name,created_at) VALUES(?,?,0)", (100+i, f"user {i}"))
            await self.db.conn.execute(
                "INSERT INTO wishes_2027(user_id,wish) VALUES(?,?)", (100+i, f"wish {i}"))
        await self.db.conn.commit()

    async def draw(self):
        return await event(self.path, 1, True, {"action": "draw"})

    async def test_replace_two(self):
        winners = [r["id"] for r in (await self.draw())["winners"]]
        for i in range(2):
            uid = winners[i]
            _, token, left = await post.replacement(self.path, 1, uid)
            self.assertEqual(left, 2-i)
            new = await post.replacement(self.path, 1, uid, token)
            self.assertNotIn(new["uid"], winners)
            winners.append(new["uid"])
            with self.assertRaises(ValueError):
                await post.replacement(self.path, 1, uid, token)
            self.assertEqual(sum(r["winner"] for r in await letters.group_for(self.db)),7)
            self.assertFalse((await event(self.path,new["uid"],False,{}))["won"])
        with self.assertRaises(ValueError):
            await post.replacement(self.path,1,winners[2])

    async def test_replace_locked(self):
        uid=(await self.draw())["winners"][0]["id"]
        _,token,_=await post.replacement(self.path,1,uid)
        async with post.transaction(self.path) as c:
            await c.execute("UPDATE letters27 SET status='queued'")
        with self.assertRaises(ValueError):
            await post.replacement(self.path,1,uid,token)

    async def test_draw_not_public(self):
        with self.assertRaises(ValueError):
            await event(self.path, 100, False, {"action": "draw"})
        d = await self.draw()
        self.assertEqual(len(d["winners"]), 7)
        uid = d["winners"][0]["id"]
        public = await event(self.path, uid, False, {})
        self.assertFalse(public["published"] or public["won"])
        self.assertNotIn("winners", public)
        self.assertEqual(len((await letters.home(self.db, 1))[1].inline_keyboard), 14)
        with self.assertRaises(ValueError):
            await self.draw()
        with self.assertRaises(ValueError):
            await event(self.path, 100, False, {"action": "withdraw"})
        group = await letters.group_for(self.db)
        self.assertEqual([r["design"] for r in group], list(range(13)))
        with self.assertRaises(ValueError):
            await post.claim(self.path, post.digest(group))
        for r in group:
            self.assertEqual(post.PRIZE in post.body(r), bool(r["winner"]))

    async def test_prompts(self):
        await self.draw()
        async with post.transaction(self.path) as c:
            for mid,uid,key in [(1,100,"reply"), (2,101,"audio")]:
                await c.execute("INSERT INTO prompts27 VALUES(1,?,?,?,strftime('%s','now'))", (mid,uid,key))
        m = NS(chat=NS(id=1), reply_to_message=NS(message_id=2), answer=AsyncMock(),
               audio=NS(file_id="uploaded", title="Title", performer="Artist"), text="Привет")
        await letters.accept(m,self.db,None)
        m.reply_to_message.message_id=1
        await letters.accept(m,self.db,None)
        one,two = (await letters.group_for(self.db))[:2]
        self.assertEqual((one["reply"],two["reply"],one["audio"],two["audio"]),("Привет","","","uploaded"))
        self.assertEqual(two["track"],"Artist — Title")
        self.assertFalse(await letters.prompt_for(NS(chat=NS(type="private",id=3)),self.db,NS(admin_ids={1})))

    async def test_send_once(self):
        await self.draw()
        original = post.digest(await letters.group_for(self.db))
        async with post.transaction(self.path) as c:
            await c.execute("UPDATE letters27 SET audio='track',reply='test'")
            await c.execute("INSERT INTO letter_art27 VALUES(100,'track',?)",(b'cover',))
        snapshot = await letters.group_for(self.db)
        changed = [dict(r, art=b'changed') for r in snapshot]
        self.assertNotEqual(post.digest(snapshot),post.digest(changed))
        with self.assertRaises(ValueError):
            await post.claim(self.path,original)
        token = post.digest(await letters.group_for(self.db))
        batches = await asyncio.gather(post.claim(self.path,token),post.claim(self.path,token),return_exceptions=True)
        self.assertEqual(sum(isinstance(x,ValueError) for x in batches),1)
        batch = next(x for x in batches if isinstance(x,list))
        err = TelegramForbiddenError(method=SendPhoto(chat_id=100,photo="test"),message="blocked")
        self.bot.send_photo.side_effect=[err]+[NS(message_id=i) for i in range(12)]
        with patch.object(letters.asyncio,"sleep",AsyncMock()):
            await letters.deliver(self.bot,self.path,batch)
            await letters.deliver(self.bot,self.path,batch)
        self.assertEqual(self.bot.send_photo.await_count,13)
        group=await letters.group_for(self.db)
        self.assertEqual([r["uid"] for r in await post.claim(self.path,post.digest(group))],[100])
        for r in group:
            public=await event(self.path,r["uid"],False,{})
            self.assertEqual(public["published"],r["uid"]!=100)
            self.assertEqual(public["won"],bool(r["winner"] and r["uid"]!=100))

    async def test_all_artboards(self):
        await self.draw()
        for row in await letters.group_for(self.db):
            row.update(reply="Рад твоему письму! " * 18, track="Артист — Трек")
            for stage in range(3):
                self.assertGreater(len(post.picture(row,stage)),1000)
        await letters.show(self.bot,1,row,2,True,55)
        self.bot.edit_message_media.assert_awaited_once()
        self.assertFalse(self.bot.send_audio.called)

    async def test_no_guess(self):
        await self.db.conn.execute("UPDATE wishes_2027 SET wish='wish 1' WHERE user_id=100")
        await self.db.conn.commit()
        await self.draw()
        group=await letters.group_for(self.db)
        for uid in (100,101):
            self.assertIsNone(post.find(group,uid)["design"])

    async def test_account_binding_survives_edited_wish(self):
        post.DESIGNS[0]["account"] = hashlib.sha256(b"winter27:100").hexdigest()
        await self.db.conn.execute("UPDATE wishes_2027 SET wish='edited' WHERE user_id=100")
        await self.db.conn.execute("UPDATE wishes_2027 SET wish='wish 0' WHERE user_id=101")
        await self.db.conn.commit()
        await self.draw()
        group = await letters.group_for(self.db)
        self.assertEqual(post.find(group,100)["design"],0)
        self.assertIsNone(post.find(group,101)["design"])

    async def test_missing_callback(self):
        await self.draw()
        cfg = NS(admin_ids={1})
        q = NS(message=None, from_user=NS(id=1), answer=AsyncMock(), data="mail:edit:100")
        await letters.mail_cb(q,self.db,cfg,self.bot)
        dest, body = self.bot.send_message.await_args.args
        self.assertEqual(dest,1)
        self.assertIn("wish 0",body)
        self.bot.send_message.return_value.message_id = 55
        q.data = "mail:reply:100"
        await letters.mail_cb(q,self.db,cfg,self.bot)
        async with post.transaction(self.path) as c:
            self.assertEqual((await (await c.execute("SELECT uid FROM prompts27 WHERE admin=1")).fetchone())[0],100)
        self.bot.send_message.reset_mock()
        for actor, message in [(100,None),(1,NS(chat=NS(type="group",id=-2))),(1,NS(chat=NS(type="private",id=2)))]:
            q.data = "mail:send:invalid" if actor == 1 else "mail:edit:100"
            q.from_user.id, q.message = actor, message
            await letters.mail_cb(q,self.db,cfg,self.bot)
            self.assertTrue(q.answer.await_args.kwargs["show_alert"])
        self.bot.send_message.assert_not_awaited()

        for kind, uid, inline in [("private",2,None),("group",-4,None),("private",1,"inline")]:
            q.message = AsyncMock(spec=Message)
            q.message.chat = NS(type=kind,id=uid)
            q.inline_message_id = inline
            q.data = "mail:edit:100"
            self.bot.send_message.reset_mock()
            await letters.mail_cb(q,self.db,cfg,self.bot)
            q.message.edit_text.assert_not_called()
            dest, body = self.bot.send_message.await_args.args
            self.assertEqual(dest,1)
            self.assertIn("wish 0",body)
        msg = NS(chat=NS(type="private",id=1),text="/letters 10",answer=AsyncMock())
        await letters.letters(msg,self.db,cfg)
        self.assertIn("Просьба",msg.answer.await_args.args[0])

    async def test_private_flow(self):
        cfg = NS(admin_ids={1})
        async def click(actor, op, mid=25):
            message = AsyncMock(spec=Message)
            message.edit_text = AsyncMock()
            message.chat = NS(id=actor, type="private")
            message.message_id = mid
            message.html_text = ""
            message.reply_markup = None
            q = NS(message=message, from_user=NS(id=actor), answer=AsyncMock(), data="mail:"+op)
            await letters.mail_cb(q,self.db,cfg,self.bot)
            return q
        denied = await click(100,"drawnow")
        self.assertTrue(denied.answer.await_args.kwargs["show_alert"])
        await click(1,"drawnow")
        self.assertEqual(self.bot.send_message.await_count, 13)
        menu = await click(1,"edit:100")
        self.assertIn("wish 0", menu.message.edit_text.await_args.args[0])
        await click(1,"preview:100")
        self.bot.send_photo.assert_awaited_once()
        self.assertEqual(self.bot.send_photo.await_args.args[0],1)
        await click(100,"open1")
        self.bot.edit_message_media.assert_not_awaited()
        async with post.transaction(self.path) as c:
            await c.execute("UPDATE letters27 SET audio='mine',status='sent',message_id=25 WHERE uid=100")
        await click(100,"open1")
        await click(100,"open2")
        self.assertEqual(self.bot.edit_message_media.await_count,2)
        await click(101,"listen:100")
        await click(100,"listen",mid=12)
        self.bot.send_audio.assert_awaited_once_with(100,"mine")
        self.bot.send_audio.reset_mock()
        await click(100,"listen")
        self.bot.send_audio.assert_awaited_once_with(100,"mine")

    async def test_animated_preview(self):
        from musicbot.web.winter import reader
        import io,base64
        from PIL import Image
        await self.draw()
        buf=io.BytesIO()
        Image.new("RGB",(150,200),"lime").save(buf,"PNG")
        async with post.transaction(self.path) as c:
            await c.execute("UPDATE letters27 SET audio='song' WHERE uid=100")
            await c.execute("INSERT INTO letter_art27 VALUES(100,'song',?)",(post.thumbnail(buf.getvalue()),))
        view=await reader(self.bot,self.path,1,"read",preview_uid=100)
        self.assertTrue(view["preview"])
        self.assertEqual(len(view["sides"]),2)
        img=Image.open(io.BytesIO(base64.b64decode(view["image"])))
        self.assertGreater(img.getpixel((128,1228))[1],245)
        self.assertLess(img.getpixel((128,1228))[0],10)
        for action in ("share","finish"):
            with self.assertRaises(ValueError):
                await reader(self.bot,self.path,1,action,preview_uid=100)
        with self.assertRaises(ValueError):
            await reader(self.bot,self.path,100,"read")
        self.bot.send_audio.assert_not_called()
        async with post.transaction(self.path) as c:
            await c.execute("UPDATE letters27 SET audio='other' WHERE uid=100")
            self.assertIsNone(post.find(await post.rows(c),100)["art"])

    async def test_reader(self):
        from musicbot.web.winter import reader
        await self.draw()
        with self.assertRaises(ValueError):
            await reader(self.bot,self.path,100,"read")
        async with post.transaction(self.path) as c:
            await c.execute("UPDATE letters27 SET audio='track',status='sent',reply='Привет' WHERE uid=100")
        view = await reader(self.bot,self.path,100,"read")
        self.assertIn("Привет",view['body'])
        self.assertNotIn("pickup",view)
        self.assertNotIn("wish",view)
        await asyncio.gather(*(reader(self.bot,self.path,100,'finish') for _ in range(2)))
        self.bot.send_audio.assert_awaited_once_with(100,"track")
        self.bot.send_photo.return_value = NS(photo=[NS(file_id="photo")])
        self.bot.save_prepared_inline_message.return_value = NS(id="prepared")
        for _ in range(2):
            self.assertEqual((await reader(self.bot,self.path,100,"share"))['id'],"prepared")
        self.bot.send_photo.assert_awaited_once()
        self.assertEqual(self.bot.save_prepared_inline_message.await_args.kwargs["user_id"],100)


    async def test_draw_notices_and_web_button(self):
        from musicbot.web.winter import notify, received
        await self.draw()
        self.assertEqual(await notify(self.bot,self.path),0)
        self.assertEqual(self.bot.send_message.await_count,13)
        async with post.transaction(self.path) as c:
            await c.execute("UPDATE letters27 SET audio='track',status='sent' WHERE uid=100")
        await letters.show(self.bot,100,await received(self.path,100),stage=1,webapp='https://example.org')
        keys = self.bot.send_photo.await_args.kwargs['reply_markup'].inline_keyboard
        self.assertEqual(keys[0][0].web_app.url,'https://example.org/?letter=1')
        self.assertEqual(keys[1][0].callback_data,'open2')

    def test_xp(self):
        import io
        from PIL import Image
        from musicbot import cards,poster
        for lines in (None,['строка']*4):
            card=cards.CardData('Я','Песня','Группа',lyrics=lines)
            self.assertEqual(Image.open(io.BytesIO(cards.render(card,'xp'))).size,(1200,600))
        self.assertEqual(poster.normalize({'theme':'xp'})['theme'],'xp')
