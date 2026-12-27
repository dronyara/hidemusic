import base64,hashlib,io,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch,AsyncMock
from types import SimpleNamespace as NS
from PIL import Image
from aiohttp import web
from musicbot import cards,amp,postoffice,poster
from musicbot.db import Database
from musicbot.web.server import WebApp

class AmpTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db=Database(Path(tmp.name)/"test.db")
        await self.db.connect()
        self.addAsyncCleanup(self.db.close)
        for i in [51,52,53]:await self.db.get_user(i)
        await self.db.conn.execute("INSERT INTO wishes_2027(user_id,wish) VALUES(51,'a')")
        await self.db.conn.commit()
        self.app=WebApp.__new__(WebApp)
        self.app.db=self.db
        self.app.cfg=NS(admin_ids={52})
        self.app.music=NS(enabled_sources=lambda:[])
        self.app.me=AsyncMock(return_value="OK")

    async def save(self,uid,data):
        self.app._json=AsyncMock(return_value=data)
        return await self.app.settings({"user_id":uid})

    async def test_roles(self):
        for obj in ({"cardTheme":"amp01"},{"cardTheme":"amp01","variant":2},{"statStyle":{"theme":"amp01"}},{"friendsStyle":{"theme":"amp01"}},{"profileStyle":{"theme":"amp01"}}):
            self.assertEqual((await self.save(51,obj)).status,403)
        self.assertEqual(await self.save(52,{"cardTheme":"amp14"}),"OK")
        await self.db.conn.execute("UPDATE new_year_2027 SET drawn_at=123")
        await self.db.conn.commit()
        with patch.object(postoffice,"DESIGNS",[{"account":hashlib.sha256(b'winter27:51').hexdigest()}]):
            self.assertEqual(await self.save(51,{"statStyle":{"theme":"amp01"},"cardTheme":"amp01"}),"OK")
            self.assertEqual((await self.db.get_user(51))["card_theme"],"amp01")
            for uid,theme in [(51,"amp02"),(51,"amp14"),(53,"amp01")]:
                self.assertEqual((await self.save(uid,{"cardTheme":theme})).status,403)

    async def test_preview(self):
        class Req(dict):pass
        r=Req(user_id=51)
        r.query={"style":base64.urlsafe_b64encode(b'{"theme":"amp14"}').decode(),"theme":"amp14"}
        with self.assertRaises(web.HTTPForbidden):self.app._query_style(r)
        with self.assertRaises(web.HTTPForbidden):await self.app.card_preview(r)

    def test_spectrum(self):
        def bars(t,pos):
            return amp.spectrum("X",t,pos,"3:54")
        self.assertEqual(bars("A","0:01"),bars("A","0:01"))
        self.assertNotEqual(bars("A","0:01"),bars("A","0:02"))
        self.assertNotEqual(bars("A","0:01"),bars("B","0:01"))
        c=cards.CardData("Test","Проверка","Имя",elapsed="0:02")
        for code in amp.THEMES:
            self.assertEqual(poster.normalize({"theme":code})["theme"],code)
            self.assertEqual(Image.open(io.BytesIO(cards.render(c,code))).size,(1100,928))

