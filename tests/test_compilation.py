import unittest

from vodcut.compilation import marker_sheet, plan


def moment(peak, score, status="pending"):
    return dict(start=peak-5, end=peak+5, peak=peak, score=score, name=f"Peak {peak}", status=status)


class CompilationTests(unittest.TestCase):
    def test_custom_length_chronology_and_rejections(self):
        clips = [moment(t, 1/(i+1)) for i, t in enumerate(range(80, 3500, 140))]
        clips.append(dict(start=0, end=150, peak=80, score=1, name="Excluded", status="rejected"))
        for minutes in [10, 13, 20]:
            edit = plan(clips, 3600, minutes, 25)
            self.assertEqual(sum(s["end"]-s["start"] for s in edit), minutes*60)
            end = 150
            for s in edit:
                self.assertLessEqual(end, s["start"])
                self.assertTrue(s["start"] <= s["peak"] < s["end"] <= 3600)
                end = s["end"]
            self.assertNotIn("Peak 80", [s["name"] for s in edit])

    def test_short_source_and_empty_selection(self):
        self.assertEqual(plan([moment(10, 1)], 27, 15, 25)[0]["end"], 27)
        with self.assertRaises(ValueError):
            plan([moment(10, 1, "rejected")], 27, 15, 25)
        with self.assertRaises(ValueError):
            plan([moment(10, 1)], 27, 0, 25)

    def test_sheet_has_local_and_source_times(self):
        clips = [moment(45, 1), moment(105, 1)]
        self.assertIn("Pico    00:00:05.000   ·   VOD 00:01:45.000", marker_sheet(clips, "pt"))
        self.assertIn("Pico    00:00:15.000   ·   VOD 00:01:45.000", marker_sheet(clips, "pt", True))
