import unittest, tempfile, json
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock
from musicbot import ynison as y
from musicbot.web.server import WebApp
from musicbot.ui import settings_kb


class Settings(unittest.IsolatedAsyncioTestCase):
    async def test_buttons(self):
        keys = settings_kb({"source":"yt","quality":192},["yt"])
        self.assertIn("yn:status",[b.callback_data for row in keys.inline_keyboard for b in row])
        call = AsyncMock()
        call.message.chat = NS(type="private",id=4)
        call.from_user = NS(id=5)
        call.data = "yn:off"
        await y.callback(call,NS())
        call.message.edit_text.assert_not_awaited()
        call.from_user.id = 4
        call.data = "yn:status"
        await y.callback(call,NS(ynison=NS(cipher=True,tasks={})))
        self.assertEqual(call.message.edit_text.await_args.kwargs["reply_markup"].inline_keyboard[0][0].callback_data,"yn:connect")

    async def test_login(self):
        with tempfile.TemporaryDirectory() as d:
            m=y.Monitor(None,Path(d))
            m.cipher=True
            def start(uid, message):
                m.status[uid]="Подключаюсь…"
                m.tasks[uid]=NS(done=lambda:False)
                m.codes[uid]=dict(url="https://ya.ru/device",code="1234")
            m.start=Mock(side_effect=start)
            app=NS(sharing=NS(ynison=m))
            class Request(dict):
                async def json(self):
                    return {"action":"connect","user_id":99}
            resp=await WebApp.ynison_settings(app,Request(user_id=4))
            self.assertEqual(resp.headers["Cache-Control"],"no-store")
            self.assertEqual(json.loads(resp.body)["code"],"1234")
            self.assertNotIn("code",y.info(m,99))
            await y.change(m,4,"connect")
            m.start.assert_called_once()
            m.codes.clear()
            (m.root/"4.enc").write_bytes(b"fake")
            self.assertEqual(y.info(m,4)["state"],"connected")
            m.stop=AsyncMock()
            await y.change(m,4,"off")
            self.assertFalse((m.root/"4.enc").exists())
