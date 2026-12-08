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

    def test_ntsc_minutes_do_not_create_a_three_frame_chapter(self):
        fps = 30000 / 1001
        clips = [moment(i*100+50, 20-i) for i in range(20)]
        edit = plan(clips, 2100, 15, fps)
        frames = [c["source_out_frame"] - c["source_in_frame"] for c in edit]
        self.assertEqual(len(frames), 15)
        self.assertEqual(sum(frames), round(900*fps))
        self.assertLessEqual(max(frames) - min(frames), 1)

    def test_large_context_is_shared_when_peaks_are_sparse(self):
        edit = plan([moment(500, 1), moment(1500, 0.9)], 2000, 15, 25)
        self.assertEqual([c["end"]-c["start"] for c in edit], [450, 450])

    def test_no_candidate_from_rejected_subframe_interval(self):
        rejected = dict(moment(10.035, 1, "rejected"), start=10.032, end=10.039)
        with self.assertRaises(ValueError):
            plan([moment(10.036, 1), rejected], 40, 1, 25)

    def test_final_partial_frame_keeps_actual_source_time(self):
        edit = plan([moment(10.008, 1)], 10.012, 1, 25)
        text = marker_sheet(edit, "pt", compilation=True, fps=25)
        self.assertIn("Fim     00:00:10.040   ·   VOD 00:00:10.012", text)
        self.assertEqual(edit[0]["peak"], 10.008)
