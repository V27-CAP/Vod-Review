import base64
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import av

from vodcut.scrub import FrameReader


@unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg required for video fixtures")
class ScrubTests(unittest.TestCase):
    def test_seek_and_step_through_variable_frame_times(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "vfr.mp4"
            # The middle frame lasts 240 ms. The final two frames form another GOP.
            subprocess.run([
                "ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=80x48:r=25",
                "-frames:v", "5", "-vf", "setpts=PTS+if(gte(N\\,3)\\,5\\,0)",
                "-fps_mode", "vfr", "-c:v", "libx264", "-g", "3", "-bf", "0",
                "-output_ts_offset", "2", str(path),
            ], check=True)
            with av.open(str(path)) as c:
                reader = FrameReader(c, c.streams.video[0])
                def read(mode, seconds, anchor=None):
                    result = reader.render(dict(mode=mode, seconds=seconds, anchor=anchor))
                    self.assertTrue(base64.b64decode(result["image"]).startswith(b"\xff\xd8"))
                    return result
                held = read("exact", 0.2)
                self.assertEqual((held["seconds"], held["end"]), (0.08, 0.32))
                next_frame = read("next", 0.2, held["pts"])
                self.assertEqual(next_frame["seconds"], 0.32)
                before = read("prev", 0.32, next_frame["pts"])
                self.assertEqual(before["pts"], held["pts"])
                first = read("exact", 0)
                self.assertEqual(read("prev", 0, first["pts"])["seconds"], 0)
                last = read("exact", 0.40)
                self.assertEqual(read("next", 0.40, last["pts"])["pts"], last["pts"])
                self.assertLessEqual(read("fast", 0.2)["seconds"], 0.2)
