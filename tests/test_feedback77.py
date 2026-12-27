import unittest, tempfile
from pathlib import Path
from unittest.mock import AsyncMock
from types import SimpleNamespace as NS
from musicbot.db import Database
from musicbot.handlers import feedback as f


class Feedback(unittest.IsolatedAsyncioTestCase):
    async def test_flow(self):
        with tempfile.TemporaryDirectory() as tmp:
            db=Database(Path(tmp)/'test.db')
            await db.connect()
            try:
                await db.touch_user(7,'Alice','user')
                msg=NS(chat=NS(type='private',id=7),from_user=NS(id=7),message_id=14,answer=AsyncMock(),photo=None)
                await f.submit(msg,NS(args=None),db)
                self.assertIn(f.PROMPT,msg.answer.await_args.args[0])
                msg.reply_to_message=NS(from_user=NS(id=1),text=f.PROMPT)
                msg.bot=NS(id=1)
                msg.caption='<bug>'
                msg.text=None
                msg.photo=[NS(file_id='photo')]
                self.assertTrue(await f.is_reply(msg))
                await f.receive(msg,db)
                await f.receive(msg,db)
                await db.close()
                await db.connect()
                text,kb=await f.inbox(db)
                self.assertIn('Новые 1',kb.inline_keyboard[0][0].text)
                msg.edit_text=AsyncMock()
                msg.answer_photo=AsyncMock()
                call=NS(message=msg,from_user=msg.from_user,data=kb.inline_keyboard[1][0].callback_data,answer=AsyncMock())
                await f.navigate(call,NS(admin_ids=[]),db)
                msg.edit_text.assert_not_called()
                cfg=NS(admin_ids=[7])
                await f.navigate(call,cfg,db)
                self.assertIn('&lt;bug&gt;',msg.edit_text.await_args.args[0])
                keys=msg.edit_text.await_args.kwargs['reply_markup'].inline_keyboard
                call.data=keys[0][0].callback_data
                await f.navigate(call,cfg,db)
                msg.answer_photo.assert_awaited_once()
                call.data=keys[1][1].callback_data
                await f.navigate(call,cfg,db)
                self.assertIn('Разобраны 1',(await f.inbox(db))[1].inline_keyboard[0][2].text)
                msg.photo=None
                for n in range(7):
                    msg.message_id=21+n
                    await f.submit(msg,NS(args='new'),db)
                self.assertIn('2 из 2',(await f.inbox(db,'new',1))[0])
            finally:
                await db.close()
