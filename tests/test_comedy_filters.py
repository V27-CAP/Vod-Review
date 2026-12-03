import json
from pathlib import Path
import tempfile
import unittest

from vodcut.chat import chat_features
from vodcut.classify import classify_clip
from vodcut.core import apply_preset, config
from vodcut.detector import rank
from vodcut.signals import speech_features


class ComedyFilterTests(unittest.TestCase):
    def highlights(self, lines):
        cfg = config()
        apply_preset(cfg, "funny_moments")
        segments = [dict(start=a, end=b, text=t) for a, b, t in lines]
        signal = speech_features(segments, 90, cfg["features"])
        return rank({"transcript": signal}, segments, [], [], 90, cfg)[0]

    def test_quiet_reversal_pt_and_en(self):
        for setup, reply in [("Deixa comigo.", "Retiro o que disse."),
                             ("Watch this.", "I take that back.")]:
            clips = self.highlights([(20, 22, setup), (23, 25, reply)])
            self.assertEqual(len(clips), 1)
            self.assertIn(setup, clips[0]["transcript"])
            self.assertIn(reply, clips[0]["transcript"])
            self.assertEqual(classify_clip(clips[0])["category"], "funny")
            self.assertFalse(self.highlights([(10, 12, setup), (40, 42, reply)]))

    def test_dry_pun_reply(self):
        for reply in ["Was that a pun?", "Essa foi de tiozão."]:
            self.assertTrue(self.highlights([(26, 28, reply)]))

    def test_neutral_stream_chatter(self):
        for phrase in ["I forgot to check whether the music is too high.",
                       "This is so much easier to read!", "O volume está alto!"]:
            self.assertFalse(self.highlights([(20, 24, phrase)]))

    def test_chat_reactions_from_separate_viewers(self):
        def score(messages):
            rows = [dict(time=18, user=user, message=msg) for user, msg in messages]
            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "chat.json"
                path.write_text(json.dumps(rows))
                return max(chat_features(path, 90, config()["features"])["chat_laugh"])
        self.assertEqual(score([("a", "absolutely"), ("b", "www.example.com/lol")]), 0)
        self.assertGreater(score([("a", "rsrs"), ("b", "🤣")]), score([("a", "rsrs")] * 2))
