import tempfile
import unittest
from pathlib import Path

from vodcut.shorts import caption_cues, portrait_filter, prepare_short
from vodcut.transcript import save_review


class ShortsTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.review = self.root / "review-a.json"
        self.source = dict(id="c1", start=1, end=8, peak=4, status="pending", name="Example")
        self.project = dict(meta={"duration": 500}, clips=[self.source], segments=[])
        self.item = dict(id="c1", start=2, end=6, layout="crop", caption="classic",
                         x=50, y=50, size=30, zoom=100)

    def prepare(self, **overrides):
        return prepare_short(self.review, self.project, dict(self.item, **overrides))

    def test_drafts_do_not_change_review_or_include_rejected_clips(self):
        result = self.prepare(text="Teste")
        self.assertEqual((result["start"], result["status"]), (2, "approved"))
        self.assertEqual((self.source["start"], self.source["status"]), (1, "pending"))
        self.assertNotIn("portrait", self.source)
        self.source["status"] = "rejected"
        with self.assertRaises(ValueError):
            self.prepare()

    def test_invalid_cuts_and_missing_camera(self):
        for change in [dict(id="missing"), dict(start=-1), dict(end=4), dict(start=4.01),
                       dict(end=183), dict(zoom=300), dict(layout="circle"), dict(layout="split")]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.prepare(**change)
        self.assertEqual(self.prepare(end=182)["end"], 182)

    def test_indexed_transcript_uses_words_inside_cut(self):
        self.project["segments"] = [
            dict(start=i, end=i+1, text=str(i), words=[dict(start=i, end=i+.8, text=f" {i}")])
            for i in range(180)]
        self.project = save_review(self.review, self.project)
        self.assertIn("transcript_index", self.project)
        result = self.prepare()
        self.assertEqual(result["transcript"], "2 3 4 5")
        cues = result["portrait"]["cues"]
        self.assertEqual(cues[0][0], 0)
        self.assertAlmostEqual(cues[-1][1], 3.8)
        self.assertEqual(self.prepare(text="Olá mundo")["portrait"]["cues"], [(0, 4, "Olá mundo")])
        self.assertFalse(self.prepare(text="")["portrait"]["cues"])

    def test_caption_gaps_and_safe_zones(self):
        segment = dict(words=[dict(text=" Olá", start=1, end=2.25), dict(text=" mundo", start=4, end=7)])
        self.assertEqual(caption_cues([segment], "", 2, 6), [(0, .25, "Olá"), (2, 4, "mundo")])
        look = self.prepare(caption="impact", text=r"Olá {\pos(1,2)}")["portrait"]
        self.assertIn("drawbox", portrait_filter(look, self.root, 360, offset=1, guides=True))
        self.assertNotIn("drawbox", portrait_filter(look, self.root))
        ass = (self.root / "captions.ass").read_text(encoding="utf-8-sig")
        self.assertIn("OLÁ", ass)
        self.assertNotIn("{", ass)
        self.assertTrue((self.root / "fonts/OpenSans-Bold.ttf").is_file())

    def test_camera_layouts_and_no_caption_mode(self):
        roi = dict(x=.6, y=.3, w=.3, h=.5)
        for layout, token in [("fit", "pad="), ("crop", "crop="), ("split", "vstack"),
                              ("circle", "hypot"), ("box", "overlay")]:
            look = self.prepare(layout=layout, camera=roi, caption="off", text="Ignored")["portrait"]
            graph = portrait_filter(look, self.root)
            self.assertIn(token, graph)
            self.assertNotIn("ass=", graph)
