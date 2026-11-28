import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

import numpy as np

from vodcut.core import config
from vodcut.media import prepare
from vodcut.signals import audio_chunk


def write_pcm(path, samples):
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as stream:
        stream.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
        stream.writeframes(samples.astype("<i2").tobytes())


class AudioSpeedTests(unittest.TestCase):
    def test_partial_second_and_frame_crossings(self):
        with tempfile.TemporaryDirectory() as tmp:
            wav = Path(tmp) / "levels.wav"
            # Every frame has a constant sign. Boundaries between frames must
            # not count as zero crossings, even when their signs differ.
            full = np.repeat([16384, -16384] * 20, 400)
            write_pcm(wav, np.r_[full, np.tile([8192, -8192], 4000)])
            out = audio_chunk(wav, config()["features"])
            np.testing.assert_allclose(out["db"], [-6.0206, -15.0515], atol=0.0001)
            self.assertEqual(out["vocal"][0], 0)
            self.assertGreater(out["vocal"][1], 0)

    def test_silent_chunk_skips_model_loading(self):
        cfg = config()
        cfg["analysis"]["model"] = "missing-local-model"
        meta = dict(audio=True, duration=1, channels=1, path="silence.mp4", audio_index=1)
        with tempfile.TemporaryDirectory() as tmp, patch("vodcut.media.ffmpeg") as extract:
            extract.side_effect = lambda args, path: write_pcm(path, np.zeros(16000))
            waves, transcript = prepare(meta, Path(tmp), cfg, lambda *_: None)
            self.assertEqual(len(waves), 1)
            self.assertEqual(transcript, [])
