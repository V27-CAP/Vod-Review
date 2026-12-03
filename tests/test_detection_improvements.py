import io
import json
import subprocess
import tempfile
import unittest
import wave
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import numpy as np

from vodcut import detector, media, signals
from vodcut.chat import chat_features, seconds, unpack
from vodcut.core import apply_preset, config
from vodcut.detector import bounds, normalize, rank
from vodcut.media import chunks, ffmpeg, prepare, select_audio_track
from vodcut.signals import audio_features, facecam_features, speech_features, visual_features


def _write_pcm(path: Path, samples: np.ndarray, sr: int = 16000) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as stream:
        stream.setparams((1, 2, sr, 0, "NONE", "not compressed"))
        stream.writeframes(samples.astype("<i2").tobytes())


class SignalsImprovementTests(unittest.TestCase):
    def test_audio_noise_gate_silence_floor_does_not_invert_screams(self):
        cfg = config()["features"]
        sr = cfg["sample_rate"]
        t = np.arange(sr) / sr
        tone = np.sin(2 * np.pi * 440 * t)
        # 20s silence (-85 dB OBS noise gate), 20s calm speech (~-22 dB),
        # 2s mid-sentence scream (~-6 dB), 18s calm speech (~-22 dB).
        silence = np.zeros(sr * 20)
        calm_a = np.tile(tone * (0.11 * 32768), 20)
        scream = np.tile(tone * (0.70 * 32768), 2)
        calm_b = np.tile(tone * (0.11 * 32768), 18)
        pcm = np.concatenate([silence, calm_a, scream, calm_b])

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            wav = root / "chunk.wav"
            _write_pcm(wav, pcm, sr=sr)
            feats, starts, ends = audio_features([(0, wav)], 60, root, cfg, lambda *_: None)
            # Voice boundary detection must still detect speech start at t=20 on raw db >= silence_db.
            self.assertIn(20, starts)
            self.assertEqual(ends, [])
            # Mid-sentence scream at t=40 must decisively outscore resuming calm speech at t=20.
            self.assertGreater(feats["change"][40], feats["change"][20] * 2.0)
            self.assertGreater(feats["loudness"][40], feats["loudness"][20] * 2.0)

    def test_visual_features_baseline_shift_and_nokey_fallback(self):
        # 40 frames (step=2, duration=80s): constant alternating motion (~40 diff every frame),
        # plus a sudden bright flash at frame 20 (t=40s -> diff between frame 19 and 20 placed at [38:40]).
        frame_bytes = 64 * 36
        frames = []
        for idx in range(40):
            if idx == 20:
                val = 240
            else:
                val = 40 if idx % 2 == 0 else 80
            frames.append(bytes([val]) * frame_bytes)
        stream_data = b"".join(frames)

        calls = []

        class FakeProc:
            def __init__(self, cmd):
                calls.append(cmd)
                # Simulate 0 frames on first -skip_frame nokey call to verify fallback!
                if "-skip_frame" in cmd:
                    self.stdout = io.BytesIO(b"")
                else:
                    self.stdout = io.BytesIO(stream_data)

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def wait(self):
                return 0

        meta = dict(path="fake.mkv", video_index=0, duration=80.0)
        with mock.patch.object(signals.subprocess, "Popen", side_effect=lambda cmd, **kw: FakeProc(cmd)):
            vals = visual_features(meta, step=2, progress=lambda *_: None, baseline_seconds=25)

        self.assertEqual(len(calls), 2)
        self.assertIn("-skip_frame", calls[0])
        self.assertIn("nokey", calls[0])
        self.assertNotIn("-skip_frame", calls[1])

        # Local median baseline subtraction suppresses constant 40-diff gameplay motion to ~0.
        self.assertEqual(vals[10], 0.0)
        self.assertEqual(vals[60], 0.0)
        # 1-step forward shift fix: diff between frame 19 and 20 is placed at [38:40] (and 20->21 at [40:42]),
        # NOT shifted to [42:44].
        self.assertGreater(vals[38], 100.0)
        self.assertEqual(vals[44], 0.0)

    def test_facecam_features_unit_scale_clipped_and_shift_fixed(self):
        # 10 frames (step=1, duration=10s): uniform grey except bright patterned face at frame 5.
        frame_size = 64 * 64
        base = np.full((64, 64), 40, dtype=np.uint8)
        smile = base.copy()
        smile[20:48, 20:44] = 220
        smile[36:44, 24:40] = 30
        raw = b"".join(
            (smile if idx == 5 else base).tobytes()
            for idx in range(10)
        )

        class FakeProc:
            def __init__(self):
                self.stdout = io.BytesIO(raw)

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def wait(self):
                return 0

        meta = dict(path="fake.mkv", video_index=0, duration=10.0, width=320, height=180)
        roi = dict(x=0.6, y=0.6, w=0.3, h=0.3)
        with mock.patch.object(signals.subprocess, "Popen", return_value=FakeProc()):
            vals = facecam_features(meta, roi, step=1, cfg={"baseline_seconds": 9}, progress=lambda *_: None)

        self.assertEqual(len(vals), 10)
        # unit_scale must be clipped to [0, 1] so combined score never exceeds 1.0.
        self.assertTrue(all(0.0 <= v <= 1.0 for v in vals))
        # Motion between frame 4 and 5 lands at index 4 (and 5->6 at index 5), so index 4 is non-zero
        # while index 6 (after return to neutral) has zero motion shift.
        self.assertGreater(vals[4], 0.0)
        self.assertGreater(vals[5], vals[6])

    def test_speech_features_multi_beat_comedy_lookback(self):
        cfg = config()["features"]
        # 3-beat comic setup within 12s should trigger comedy_response on the reversal.
        segments = [
            dict(start=10.0, end=12.0, text="Watch this."),
            dict(start=13.0, end=15.0, text="Holding steady on approach."),
            dict(start=16.0, end=18.0, text="Almost touching the runway."),
            dict(start=20.0, end=22.0, text="I take that back."),
        ]
        vals = speech_features(segments, 40, cfg)
        self.assertGreaterEqual(vals[20], 1.0)

        # More than 12s gap between setup end (12.0) and reversal start (25.0) should not trigger.
        too_far = [
            dict(start=10.0, end=12.0, text="Watch this."),
            dict(start=25.0, end=27.0, text="I take that back."),
        ]
        self.assertEqual(speech_features(too_far, 40, cfg).max(), 0.0)


class DetectorImprovementTests(unittest.TestCase):
    def test_normalize_long_vod_adaptive_ceiling_preserves_short_behavior(self):
        feat = config()["features"]
        # Short array (<= 1800) uses exact ceiling_percentile (97).
        short = np.arange(1000, dtype=float)
        short_norm = normalize(short, feat)
        self.assertEqual(int(np.count_nonzero(short_norm == 1.0)), 30)  # top 3% of 1000

        # Long 5h VOD (18000s) raises effective ceiling to 99.5% (~90s clipped instead of 540s).
        long_vod = np.arange(18000, dtype=float)
        long_norm = normalize(long_vod, feat)
        clipped = int(np.count_nonzero(long_norm == 1.0))
        self.assertLessEqual(clipped, 100)
        self.assertGreaterEqual(clipped, 80)

    def test_rank_excludes_all_zero_signals_from_denom(self):
        cfg = config()
        loud = np.zeros(120)
        loud[60] = 1.0
        zero_transcript = np.zeros(120)

        clips_only_loud, _ = rank({"loudness": loud}, [], [], [], 120, cfg)
        clips_with_zero, _ = rank(
            {"loudness": loud, "transcript": zero_transcript}, [], [], [], 120, cfg
        )
        self.assertEqual(len(clips_with_zero), 1)
        self.assertEqual(clips_with_zero[0]["score"], clips_only_loud[0]["score"])
        self.assertEqual(clips_with_zero[0]["breakdown"]["transcript"], 0.0)

        # All-flat signals still return no clips.
        self.assertEqual(
            rank({"loudness": np.ones(60), "transcript": np.zeros(60)}, [], [], [], 60, cfg)[0],
            [],
        )

    def test_rank_prevents_flat_plateau_self_inflation_and_names_after_sort(self):
        cfg = config()
        apply_preset(cfg, "best_moments")
        # Clip A at t=50..54 is a 5-second flat plateau of score ~0.85 (should NOT self-inflate!).
        # Clip B has 3 genuinely separated peaks at t=150, 170, 190 of score ~0.82 (should merge and
        # gain +0.05 to ~0.87, surpassing Clip A after sorting!).
        sig = np.zeros(300)
        sig[50:55] = 0.85
        sig[[150, 170, 190]] = 0.82
        # Add a weak nearby peak at t=70 (0.25 < 0.85 * 0.45) that should NOT merge into Clip A.
        sig[70] = 0.25
        # Use max=1.0 anchor far away at t=260 so 0.85 and 0.82 aren't both clipped to 1.0.
        sig[260] = 1.0
        cfg["features"]["ceiling_percentile"] = 100

        clips, _ = rank({"loudness": sig}, [], [], [], 300, cfg)
        # Sequential names must strictly follow final sorted order!
        self.assertEqual([c["name"] for c in clips], [f"Highlight {i:02d}" for i in range(1, len(clips) + 1)])

        plateau_clip = next(c for c in clips if c["start"] <= 50.5 <= c["end"])
        self.assertEqual(plateau_clip.get("merged_peaks", 1), 1)
        self.assertAlmostEqual(plateau_clip["score"], 0.85, places=3)

        merged_clip = next(c for c in clips if c["start"] <= 150.5 <= c["end"])
        self.assertEqual(merged_clip.get("merged_peaks", 1), 3)
        self.assertGreater(merged_clip["score"], plateau_clip["score"])
        # Because merged_clip outscored plateau_clip after merging, it must appear before it in clips.
        self.assertLess(clips.index(merged_clip), clips.index(plateau_clip))

    def test_bounds_prefers_transcript_sentence_boundaries_over_audio_dips(self):
        c = config()["clips"]
        # Peak at 35 -> raw start=21, raw end=45 (snap_seconds=6).
        # Noisy audio dips are closer to raw start/end (20.8 and 45.2),
        # while transcript sentence boundaries are at 18.0 and 48.0 (within snap_seconds).
        a, b = bounds(
            35.0,
            100.0,
            starts=[20.8],
            ends=[45.2],
            c=c,
            preferred_starts=[18.0],
            preferred_ends=[48.0],
        )
        self.assertEqual((a, b), (18.0, 48.0))
        # When no preferred boundary is within snap_seconds, fall back to audio boundaries.
        a2, b2 = bounds(
            35.0,
            100.0,
            starts=[20.8],
            ends=[45.2],
            c=c,
            preferred_starts=[5.0],
            preferred_ends=[90.0],
        )
        self.assertEqual((a2, b2), (20.8, 45.2))

    def test_detect_parallel_thumbnails_noaccurate_seek_and_fault_tolerance(self):
        cfg = config()
        cfg["analysis"].update(judge=False, visual=False, facecam=False, audio=False)
        segments = [
            {"start": 10.0, "end": 13.0, "text": "OH MY GOD [screaming]!"},
            {"start": 60.0, "end": 63.0, "text": "OH MY GOD [screaming]!"},
        ]
        captured_args = []

        def fake_ffmpeg(args, target):
            captured_args.append(list(args))
            if target.name.endswith("60.jpg"):
                raise ValueError("EOF seeking thumbnail")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(b"fake-jpg")

        with tempfile.TemporaryDirectory() as tmp:
            video = Path(tmp) / "vod.mkv"
            video.touch()
            with (
                mock.patch.object(detector, "CACHE", Path(tmp)),
                mock.patch.object(detector, "probe", return_value={"duration": 90.0, "video_index": 0}),
                mock.patch.object(detector, "prepare", return_value=([], segments)),
                mock.patch.object(detector, "ffmpeg", side_effect=fake_ffmpeg),
            ):
                result = detector.detect(video, cfg)

        self.assertEqual(len(result["clips"]), 2)
        self.assertEqual(len(captured_args), 2)
        for args in captured_args:
            self.assertEqual(args[0], "-noaccurate_seek")
            self.assertEqual(args[1], "-ss")


class MediaImprovementTests(unittest.TestCase):
    def test_ffmpeg_raises_value_error_on_missing_or_empty_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "thumb.jpg"
            ok_empty = subprocess.CompletedProcess(["ffmpeg"], 0, b"", b"")
            with mock.patch.object(media.subprocess, "run", return_value=ok_empty):
                with self.assertRaises(ValueError):
                    ffmpeg(["-i", "in.mp4"], target)
            self.assertFalse(target.exists())

    def test_probe_metadata_mkv_duration_fallbacks_and_zero_fps_guard(self):
        # Unfinalized MKV: no format.duration, no stream.duration, only tags.DURATION, and 0/0 fps.
        payload = {
            "format": {"tags": {"DURATION": "00:02:30.500000000"}},
            "streams": [
                {
                    "index": 0,
                    "codec_type": "video",
                    "width": 1920,
                    "height": 1080,
                    "avg_frame_rate": "0/0",
                    "r_frame_rate": "0/0",
                }
            ],
        }
        fake_run = subprocess.CompletedProcess(["ffprobe"], 0, json.dumps(payload).encode(), b"")
        with tempfile.TemporaryDirectory() as tmp:
            video = Path(tmp) / "unfinalized.mkv"
            video.touch()
            with mock.patch.object(media.subprocess, "run", return_value=fake_run):
                meta = media._probe_metadata(video)
        self.assertAlmostEqual(meta["duration"], 150.5)
        self.assertEqual(meta["fps"], "30")

        # Stream duration fallback when format.duration is missing.
        payload2 = {
            "format": {},
            "streams": [
                {
                    "index": 0,
                    "codec_type": "video",
                    "width": 1280,
                    "height": 720,
                    "duration": "42.25",
                    "avg_frame_rate": "60/1",
                }
            ],
        }
        fake_run2 = subprocess.CompletedProcess(["ffprobe"], 0, json.dumps(payload2).encode(), b"")
        with tempfile.TemporaryDirectory() as tmp:
            video = Path(tmp) / "streamdur.mkv"
            video.touch()
            with mock.patch.object(media.subprocess, "run", return_value=fake_run2):
                meta2 = media._probe_metadata(video)
        self.assertAlmostEqual(meta2["duration"], 42.25)
        self.assertEqual(meta2["fps"], "60/1")

    def test_select_audio_track_zero_channels_defaults_to_two(self):
        meta = {
            "channels": 0,
            "audio_tracks": [
                {"audio_index": 0, "channels": 0},
                {"audio_index": 1, "channels": 0},
            ],
        }
        self.assertEqual(select_audio_track(meta, -1), ("0:a:0", 2, False))
        self.assertEqual(select_audio_track(meta, 1), ("0:a:1", 2, True))

    def test_chunks_skips_degenerate_trailing_chunk(self):
        self.assertEqual(list(chunks(180.02, 180)), [(0, 180)])
        got = list(chunks(180.10, 180))
        self.assertEqual(len(got), 2)
        self.assertEqual(got[0], (0, 180))
        self.assertEqual(got[1][0], 180)
        self.assertAlmostEqual(got[1][1], 0.1, places=6)
        self.assertEqual(list(chunks(1.0, 180)), [(0, 1.0)])

    def test_prepare_transcription_disables_conditioning_clamps_and_sorts(self):
        cfg = config()
        cfg["analysis"].update(chunk_seconds=10, transcription=True, audio=True)
        meta = dict(audio=True, duration=15.0, channels=1, path="vod.mp4", audio_tracks=[])

        transcribe_kwargs = []

        class FakeWhisperModel:
            def __init__(self, *args, **kwargs):
                pass

            def transcribe(self, samples, **kwargs):
                transcribe_kwargs.append(kwargs)
                # Return out-of-order segments and an end timestamp exceeding chunk length!
                segs = [
                    SimpleNamespace(
                        start=5.0,
                        end=14.0,  # exceeds 10s chunk length -> must clamp!
                        text="second",
                        words=[SimpleNamespace(start=5.0, end=14.0, word="second")],
                    ),
                    SimpleNamespace(
                        start=1.0,
                        end=2.5,
                        text="first",
                        words=[SimpleNamespace(start=1.0, end=2.5, word="first")],
                    ),
                ]
                return segs, SimpleNamespace(language="en")

        fake_fw = SimpleNamespace(WhisperModel=FakeWhisperModel)
        fake_fw_utils = SimpleNamespace(download_model=lambda *a, **k: "")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            model_dir = root / "model"
            model_dir.mkdir()
            (model_dir / "tokenizer.json").write_text("{}")
            cfg["analysis"]["model"] = str(model_dir)

            sr = 16000
            tone = (np.sin(2 * np.pi * 440 * np.arange(sr) / sr) * 10000).astype("<i2")

            with (
                mock.patch.object(media, "ffmpeg", side_effect=lambda args, path: _write_pcm(path, tone, sr)),
                mock.patch.dict("sys.modules", {"faster_whisper": fake_fw, "faster_whisper.utils": fake_fw_utils}),
            ):
                waves, transcript = prepare(meta, root / "cache", cfg, lambda *_: None)

        self.assertEqual(len(waves), 2)
        self.assertEqual(len(transcribe_kwargs), 2)
        for kw in transcribe_kwargs:
            self.assertIs(kw["condition_on_previous_text"], False)

        # Clamped to chunk end: chunk 0 max_end=10.0, chunk 1 max_end=min(15.0, 10+5)=15.0.
        self.assertEqual([(s["start"], s["end"]) for s in transcript], sorted((s["start"], s["end"]) for s in transcript))
        chunk0_segs = [s for s in transcript if s["start"] < 10.0]
        self.assertTrue(all(s["end"] <= 10.0 for s in chunk0_segs))
        self.assertTrue(all(s["end"] <= 15.0 for s in transcript))


class ChatImprovementTests(unittest.TestCase):
    def test_negative_hms_seconds_parsing(self):
        self.assertEqual(seconds("-0:30"), -30.0)
        self.assertEqual(seconds("-01:23"), -83.0)
        self.assertEqual(seconds("-1:02:03.5"), -3723.5)
        self.assertEqual(seconds("00:00:18"), 18.0)

    def test_unpack_handles_none_fragments(self):
        ts, author, msg = unpack(
            {
                "content_offset_seconds": 12.5,
                "commenter": {"name": "viewer1"},
                "message": {"body": None, "fragments": None},
            }
        )
        self.assertEqual((ts, author, msg), (12.5, "viewer1", ""))

    def test_chat_features_smoothed_and_dampens_single_laugh(self):
        cfg = config()["features"]
        with tempfile.TemporaryDirectory() as tmp:
            # One lone "lol" at t=18 (stamp=15) vs 10 viewers laughing among 50 messages at t=58 (stamp=55).
            rows = [{"time": 18, "user": "solo", "message": "lol"}]
            for i in range(10):
                rows.append({"time": 58, "user": f"laugher_{i}", "message": "KEKW"})
            for i in range(40):
                rows.append({"time": 58, "user": f"chatter_{i}", "message": "nice play"})
            path = Path(tmp) / "chat.json"
            path.write_text(json.dumps(rows))

            feats = chat_features(path, 90, cfg)
            # 10 people laughing (even in busy chat) must outscore 1 lone "lol"!
            self.assertGreater(feats["chat_laugh"][55], feats["chat_laugh"][15])
            self.assertGreater(feats["chat_laugh"][15], 0.0)

            # Smoothed curve around t=15 should form a smooth unimodal peak rather than a flat 5s plateau.
            rate = feats["chat_rate"]
            self.assertGreater(rate[15], rate[14])
            self.assertGreater(rate[15], rate[16])
            self.assertGreater(rate[14], rate[13])
            self.assertEqual(rate[10], 0.0)


if __name__ == "__main__":
    unittest.main()
