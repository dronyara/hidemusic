import unittest
from unittest.mock import patch
from hidemusic_scrobbler import Playback, last_send, Bot

class Tests(unittest.TestCase):
    def setUp(self):
        self.p = Playback()
        self.s = dict(title="test", artist="artist", app="test", duration=100, album="", position=0, playing=True)

    def sample(self, t, pos, on=True):
        self.s.update(position=pos, playing=on)
        return self.p.tick(self.s, t, 1000+t)

    def test_seek_pause(self):
        self.assertEqual(self.sample(1,0),["playing_now"])
        self.assertEqual(self.sample(2,70),["sync"])
        self.assertEqual(self.sample(3,71,False),["paused"])
        self.assertEqual(self.sample(70,71),["playing_now"])
        self.assertEqual(self.p.heard,1)
        self.assertEqual(self.sample(71,5),["sync"])

    def test_repeat(self):
        actions = [kind for i in range(100) for kind in self.sample(i,i)]
        self.assertEqual(actions.count("single"),1)
        self.assertEqual(self.sample(100,0),["playing_now"])
        self.assertFalse(self.p.done)

    def test_short(self):
        self.s["duration"]=30
        self.assertFalse(any("single" in self.sample(i,i) for i in range(35)))

    def test_last(self):
        with patch("hidemusic_scrobbler.last_api") as api:
            last_send({"session":"k"},self.s,1234)
            self.assertEqual(api.call_args.args[1],"track.scrobble")
            self.assertEqual(api.call_args.kwargs["timestamp"],1234)

    def test_submission(self):
        with patch.object(Bot,"_call") as call:
            self.s["position"]=21.54
            Bot("https://example.com","t").submit("playing_now",self.s)
            meta=call.call_args.args[2]["payload"][0]["track_metadata"]
            self.assertEqual(meta["additional_info"]["position"],21.54)

    def test_outbox(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import Mock
        import hidemusic_scrobbler as app
        with tempfile.TemporaryDirectory() as d, patch.object(app,"CONFIG",Path(d)/"config.json"):
            cfg=dict(token="one",server="https://example.com")
            h=app.History(cfg)
            at=int(app.time.time())
            h.add(self.s,at)
            bot=Mock()
            bot.submit.side_effect=[TimeoutError(),None]
            with self.assertRaises(TimeoutError):
                h.flush(bot)
            self.assertFalse(app.History(dict(cfg,token="two")).flush(bot))
            reopened=app.History(cfg)
            self.assertTrue(reopened.flush(bot))
            self.assertFalse(reopened.flush(bot))
            self.assertEqual(bot.submit.call_count,2)

    def test_brief_player_loss(self):
        self.sample(0,0)
        self.sample(1,1)
        self.assertEqual(self.p.tick(None,2,1002),["paused"])
        self.sample(3,3)
        self.assertEqual(self.p.heard,1)

    def test_endpoints(self):
        with patch.object(Bot,"_call") as call:
            pc=Bot("https://example.com","t")
            pc.device="windows"
            pc.submit("paused")
            self.assertEqual(call.call_args.args[2]["device"],"windows")
            Bot("https://api.listenbrainz.org","t").submit("single",self.s,1000)
            self.assertEqual(call.call_args.args[1],"/1/submit-listens")
            self.assertNotIn("device",call.call_args.args[2])

if __name__=="__main__":
    unittest.main()
