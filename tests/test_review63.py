import unittest
from unittest.mock import AsyncMock, patch
from collections import Counter, OrderedDict
from types import SimpleNamespace as NS
from musicbot.models import Track
from musicbot.sources.ranking import rank, Candidate
from musicbot.sources.youtube import YouTubeSource
from musicbot.service import Session, Music
from musicbot.ui import session_text, session_kb
from musicbot.handlers import tracks,search,menu

class Review(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.items=[Track("yt",str(i),"A & B","Band, Guest "+str(i),175) for i in range(10)]
        self.s=Session("search","test","yt",self.items)
        self.m=Music.__new__(Music)
        self.m._sessions=OrderedDict()
        self.m.busy=Counter()
        self.m.cfg=NS(max_per_user=1)
        self.m.enabled_sources=lambda:["yt","sc"]
        self.m.remember(NS(chat=NS(id=15),message_id=7),self.s)
        self.c=NS(from_user=NS(id=15),message=None,bot=None,answer=AsyncMock(),data='dl:yt:2')

    async def test_names(self):
        a,b=self.items[:2]
        remix=Track("yt","r","A & B (Live)",a.artist,175)
        same=Track("yt","d",a.title,a.artist,176)
        self.assertEqual(len(rank('Band',[Candidate(x) for x in (a,b,remix,same)])),3)
        yt=YouTubeSource.__new__(YouTubeSource)
        yt._matches={}
        yt.search=AsyncMock(return_value=[b,remix,same])
        self.assertEqual(await yt.matches(a),[same])

    async def test_missing(self):
        self.m.track=AsyncMock(return_value=self.items[2])
        with patch.object(tracks,'deliver',new_callable=AsyncMock) as send:
            await tracks.on_pick(self.c,None,NS(get_user=AsyncMock(return_value={"quality":192})),self.m)
            self.assertEqual(send.await_args.args[1:4],(15,15,self.items[2]))

    async def test_nav(self):
        kb=session_kb(self.s,['yt','sc']).inline_keyboard
        self.assertEqual(kb[1][3].callback_data,'dl:yt:7')
        self.assertIn('A &amp; B',session_text(self.s))
        self.c.data=kb[2][2].callback_data
        with patch.object(search,'safe_edit',new_callable=AsyncMock) as edit:
            await search.on_page(self.c,self.m)
            self.assertEqual(edit.await_args.args[0].message_id,7)
            self.assertIn('9. ',edit.await_args.args[1])
            self.assertEqual(edit.await_args.args[2].inline_keyboard[0][0].callback_data,'dl:yt:8')
        self.c.from_user.id=16
        self.assertEqual(self.m.resolve_list(self.c),(None,None))

    async def test_source(self):
        self.c.data='src:sc:'+self.s.token
        self.m.source=lambda c:True
        self.m.search=AsyncMock(return_value=self.items)
        with patch.object(search,'safe_edit',new_callable=AsyncMock):
            await search.on_source(self.c,self.m)
        self.assertEqual(self.m._sessions[15,7].source,'sc')
        self.assertEqual(self.m.resolve_list(self.c),(None,None))

    async def test_expired(self):
        self.c.data='pg:1'
        await search.on_page(self.c,self.m)
        self.assertTrue(self.c.answer.await_args.kwargs['show_alert'])
        self.items[0].id='ю'*60
        self.assertLessEqual(len(session_kb(self.s,[]).inline_keyboard[0][0].callback_data.encode()),64)

