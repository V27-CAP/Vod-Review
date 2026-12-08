from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from vodcut.core import identity, read, save

ROOT = Path(__file__).resolve().parents[1]
WORKER_PATH = ROOT / "launcher" / "worker.py"


def load_worker_module():
    spec = importlib.util.spec_from_file_location("vodcut_launcher_worker", WORKER_PATH)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class WorkerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.cache = self.root / "cache"
        self.cache.mkdir(parents=True, exist_ok=True)
        self.cancel = self.root / "cancel"
        self.video = self.root / "vod.mkv"
        self.video.write_bytes(b"fake-vod-bytes")
        self.worker = load_worker_module()

    def tearDown(self):
        self.tmp.cleanup()

    def _seed_review(
        self,
        *,
        output_language: str = "en",
        selected_audio_track: int = -1,
        audio_tracks: list[dict] | None = None,
    ) -> tuple[str, str, Path]:
        project_id = identity(self.video)
        run_id = "run123"
        review_path = self.cache / project_id / f"review-{run_id}.json"
        project = {
            "project": project_id,
            "run": run_id,
            "meta": {
                "path": str(self.video),
                "duration": 120.0,
                "width": 1920,
                "height": 1080,
                "video_index": 0,
                "audio": True,
                "channels": 2,
                "output_language": output_language,
                "selected_audio_track": selected_audio_track,
                "audio_tracks": audio_tracks
                if audio_tracks is not None
                else [
                    {"stream_index": 1, "audio_index": 0, "channels": 2, "codec": "aac", "title": "Mix"},
                    {"stream_index": 2, "audio_index": 1, "channels": 1, "codec": "aac", "title": "Mic"},
                ],
            },
            "segments": [
                {"start": 10.0, "end": 18.0, "text": "No way that actually happened!"},
                {"start": 19.0, "end": 26.0, "text": "Chat are you seeing this?"},
            ],
            "clips": [
                {
                    "id": "clip-1",
                    "name": "Original clip",
                    "start": 10.0,
                    "end": 25.0,
                    "peak": 15.0,
                    "score": 0.9,
                    "status": "pending",
                    "category": "funny",
                    "categories": ["funny"],
                    "transcript": "No way that actually happened!",
                    "context_note": "",
                    "description": "",
                    "hashtags": [],
                },
                {
                    "id": "clip-2",
                    "name": "Second clip",
                    "start": 40.0,
                    "end": 55.0,
                    "peak": 47.0,
                    "score": 0.8,
                    "status": "pending",
                    "category": "intense",
                    "categories": ["intense"],
                    "transcript": "",
                    "context_note": "",
                    "description": "",
                    "hashtags": [],
                },
                {
                    "id": "clip-3",
                    "name": "Already approved",
                    "start": 70.0,
                    "end": 90.0,
                    "peak": 80.0,
                    "score": 0.85,
                    "status": "approved",
                    "category": "cute",
                    "categories": ["cute"],
                    "transcript": "",
                    "context_note": "",
                    "description": "",
                    "hashtags": [],
                },
            ],
        }
        save(review_path, project)
        save(self.cache / "last.json", {"project": project_id, "run": run_id})
        return project_id, run_id, review_path

    def test_large_legacy_review_keeps_words_across_indexed_blocks(self):
        project_id, run_id, review_path = self._seed_review()
        project = read(review_path)
        segments = [
            dict(start=i, end=i+1, text=f"fala {i}", words=[
                dict(start=i, end=i+0.5, text=f" início{i}"),
                dict(start=i+0.5, end=i+1, text=f" fim{i}"),
            ])
            for i in range(260)
        ]
        project["segments"] = segments
        project["meta"]["duration"] = 260
        clip = project["clips"][0]
        clip.update(start=127.5, end=128.5, peak=128)
        save(review_path, project)
        edit = dict(action="edit", project=project_id, run=run_id, cancel=str(self.cancel),
                    id=clip["id"], name="Corte", start=127.5, end=128.5, status="approved")
        with mock.patch.object(self.worker, "CACHE", self.cache):
            self.worker.run(edit)
            migrated = read(review_path)
            self.assertNotIn("segments", migrated)
            index = migrated["transcript_index"]
            self.assertEqual(len(index["blocks"]), 3)
            transcript_file = review_path.parent / f"transcript-{index['sha256']}.jsonl"
            original = transcript_file.stat().st_mtime_ns
            self.worker.run(edit)
            saved = read(review_path)
            self.assertEqual(saved["clips"][0]["transcript"], "fim127 início128")
            self.assertEqual(transcript_file.stat().st_mtime_ns, original)
            self.assertEqual(saved["transcript_index"], index)

    def test_analyze_presets_fast_transcription_and_speech_language(self):
        captured: dict = {}

        def fake_detect(path, cfg, chat_path, progress):
            captured["path"] = path
            captured["cfg"] = cfg
            captured["chat"] = chat_path
            progress("extract", 0.5)
            progress("rank", 1.0)
            return {
                "project": "proj-1",
                "run": "run-a",
                "meta": {"path": str(path), "duration": 60.0},
                "segments": [],
                "clips": [
                    {
                        "id": "c1",
                        "name": "Detected Name",
                        "start": 5.0,
                        "end": 20.0,
                        "peak": 12.0,
                        "status": "pending",
                        "category": "funny",
                        "categories": ["funny"],
                        "transcript": "haha",
                        "context_note": "",
                        "description": "",
                        "hashtags": ["#funny"],
                    }
                ],
            }

        fake_detector_mod = types.ModuleType("vodcut.detector")
        fake_detector_mod.detect = fake_detect

        emitted: list[dict] = []
        with (
            mock.patch.object(self.worker, "CACHE", self.cache),
            mock.patch.object(self.worker, "emit", side_effect=lambda **m: emitted.append(m)),
            mock.patch.dict(sys.modules, {"vodcut.detector": fake_detector_mod}),
        ):
            req = {
                "action": "analyze",
                "cancel": str(self.cancel),
                "options": {
                    "path": str(self.video),
                    "chat": "",
                    "preset": "funny_moments",
                    "output_language": "en",
                    "transcription": True,
                    "speech_language": "ja",
                    "fast_transcription": True,
                    "audio": True,
                    "visual": False,
                    "facecam": True,
                    "voice_isolation": True,
                    "audio_track": 1,
                    "judge": True,
                    "min_seconds": 6,
                    "max_seconds": 48,
                    "top_n": 35,
                    "facecam_roi": {"x": 0.7, "y": 0.65, "w": 0.25, "h": 0.3},
                    "ai": {
                        "provider": "gemini",
                        "endpoint": "https://generativelanguage.googleapis.com/v1beta",
                        "model": "gemini-2.5-flash",
                        "api_key": "secret-key",
                        "vision": True,
                    },
                },
            }
            out = self.worker.run(req)
            self.assertEqual(out, "")

        cfg = captured["cfg"]
        self.assertEqual(cfg["analysis"]["preset"], "funny_moments")
        self.assertEqual(cfg["analysis"]["output_language"], "en")
        self.assertEqual(cfg["analysis"]["language"], "ja")
        self.assertTrue(cfg["analysis"]["fast_transcription"])
        self.assertEqual(cfg["analysis"]["beam_size"], 1)
        self.assertEqual(cfg["analysis"]["audio_track"], 1)
        self.assertEqual(cfg["analysis"]["facecam_roi"], {"x": 0.7, "y": 0.65, "w": 0.25, "h": 0.3})
        self.assertEqual(cfg["judge"]["provider"], "gemini")
        self.assertEqual(cfg["judge"]["api_key"], "secret-key")
        self.assertTrue(cfg["judge"]["vision"])
        self.assertEqual(cfg["clips"]["min_seconds"], 6)
        self.assertEqual(cfg["clips"]["max_seconds"], 48)
        self.assertEqual(cfg["clips"]["top_n"], 35)
        self.assertEqual(read(self.cache / "last.json"), {"project": "proj-1", "run": "run-a"})
        self.assertTrue(any(m.get("stage") == "extract" and m.get("percent") == 50 for m in emitted))

        # Re-running analyze preserves prior manual edits for matching clip IDs.
        review_file = self.cache / "proj-1" / "review-run-a.json"
        saved = read(review_file)
        saved["clips"][0]["name"] = "User Edited Title"
        saved["clips"][0]["status"] = "approved"
        save(review_file, saved)

        with (
            mock.patch.object(self.worker, "CACHE", self.cache),
            mock.patch.object(self.worker, "emit", side_effect=lambda **m: emitted.append(m)),
            mock.patch.dict(sys.modules, {"vodcut.detector": fake_detector_mod}),
        ):
            self.worker.run(req)

        reloaded = read(review_file)
        self.assertEqual(reloaded["clips"][0]["name"], "User Edited Title")
        self.assertEqual(reloaded["clips"][0]["status"], "approved")

    def test_analyze_detailed_transcription_preserves_beam_size(self):
        captured: dict = {}

        def fake_detect(path, cfg, chat_path, progress):
            captured["cfg"] = cfg
            return {"project": "proj-2", "run": "run-b", "meta": {"path": str(path)}, "segments": [], "clips": []}

        fake_detector_mod = types.ModuleType("vodcut.detector")
        fake_detector_mod.detect = fake_detect

        with (
            mock.patch.object(self.worker, "CACHE", self.cache),
            mock.patch.dict(sys.modules, {"vodcut.detector": fake_detector_mod}),
        ):
            self.worker.run(
                {
                    "action": "analyze",
                    "cancel": str(self.cancel),
                    "options": {
                        "path": str(self.video),
                        "chat": "",
                        "preset": "best_moments",
                        "output_language": "pt",
                        "speech_language": "pt",
                        "fast_transcription": False,
                    },
                }
            )

        cfg = captured["cfg"]
        self.assertEqual(cfg["analysis"]["preset"], "best_moments")
        self.assertEqual(cfg["analysis"]["output_language"], "pt")
        self.assertEqual(cfg["analysis"]["language"], "pt")
        self.assertFalse(cfg["analysis"]["fast_transcription"])
        self.assertGreater(cfg["analysis"]["beam_size"], 1)

    def test_edit_english_hashtags_and_metadata(self):
        project_id, run_id, review_path = self._seed_review(output_language="en")
        with mock.patch.object(self.worker, "CACHE", self.cache):
            res = self.worker.run(
                {
                    "action": "edit",
                    "project": project_id,
                    "run": run_id,
                    "cancel": str(self.cancel),
                    "id": "clip-1",
                    "name": "Insane clutch",
                    "start": 10.0,
                    "end": 22.0,
                    "status": "approved",
                    "category": "intense",
                    "context_note": "Final boss phase",
                    "description": "Unbelievable escape!",
                    "hashtags": "",
                }
            )
            self.assertEqual(res, "")

        saved = read(review_path)
        clip = saved["clips"][0]
        self.assertEqual(clip["name"], "Insane clutch")
        self.assertEqual(clip["status"], "approved")
        self.assertEqual(clip["category"], "intense")
        self.assertEqual(clip["categories"][0], "intense")
        self.assertEqual(clip["context_note"], "Final boss phase")
        self.assertEqual(clip["description"], "Unbelievable escape!")
        self.assertIn("#intense", clip["hashtags"])
        self.assertIn("#clips", clip["hashtags"])
        self.assertNotIn("#intenso", clip["hashtags"])
        self.assertIn("No way that actually happened!", clip["transcript"])

    def test_edit_bounds_and_validation(self):
        project_id, run_id, _ = self._seed_review(output_language="en")
        base_req = {
            "action": "edit",
            "project": project_id,
            "run": run_id,
            "cancel": str(self.cancel),
            "id": "clip-1",
            "name": "Valid name",
            "start": 10.0,
            "end": 22.0,
            "status": "approved",
        }
        bad_cases = [
            {"start": 16.0, "end": 22.0},  # start > peak (15.0)
            {"start": 10.0, "end": 15.0},  # end <= peak (15.0)
            {"start": -1.0, "end": 22.0},  # start < 0
            {"start": 10.0, "end": 125.0},  # end > duration (120.0)
            {"name": "   "},  # empty name
            {"status": "bogus"},  # invalid status
        ]
        with mock.patch.object(self.worker, "CACHE", self.cache):
            for patch_fields in bad_cases:
                req = dict(base_req, **patch_fields)
                with self.subTest(patch=patch_fields):
                    with self.assertRaises(ValueError):
                        self.worker.run(req)

    def test_bulk_status_selected_and_all_pending(self):
        project_id, run_id, review_path = self._seed_review()
        with mock.patch.object(self.worker, "CACHE", self.cache):
            self.worker.run(
                {
                    "action": "bulk_status",
                    "project": project_id,
                    "run": run_id,
                    "cancel": str(self.cancel),
                    "ids": ["clip-1"],
                    "status": "rejected",
                }
            )
            saved = read(review_path)
            statuses = {c["id"]: c["status"] for c in saved["clips"]}
            self.assertEqual(statuses, {"clip-1": "rejected", "clip-2": "pending", "clip-3": "approved"})

            # Without explicit ids, only remaining pending clips are updated.
            self.worker.run(
                {
                    "action": "bulk_status",
                    "project": project_id,
                    "run": run_id,
                    "cancel": str(self.cancel),
                    "status": "approved",
                }
            )
            saved = read(review_path)
            statuses = {c["id"]: c["status"] for c in saved["clips"]}
            self.assertEqual(statuses, {"clip-1": "rejected", "clip-2": "approved", "clip-3": "approved"})

            with self.assertRaises(ValueError):
                self.worker.run(
                    {
                        "action": "bulk_status",
                        "project": project_id,
                        "run": run_id,
                        "cancel": str(self.cancel),
                        "status": "invalid",
                    }
                )

    def test_preview_honors_obs_audio_track_and_cache_key(self):
        project_id, run_id, review_path = self._seed_review(selected_audio_track=1)
        ffmpeg_calls: list[tuple[list, Path]] = []

        def fake_ffmpeg(args, dest):
            ffmpeg_calls.append((list(args), Path(dest)))
            Path(dest).parent.mkdir(parents=True, exist_ok=True)
            Path(dest).write_bytes(b"mpg")

        req = {
            "action": "preview",
            "project": project_id,
            "run": run_id,
            "cancel": str(self.cancel),
            "id": "clip-1",
            "start": 10.0,
            "end": 25.0,
            "preview_start": 5.0,
            "preview_end": 30.0,
        }

        with (
            mock.patch.object(self.worker, "CACHE", self.cache),
            mock.patch.object(self.worker, "emit"),
            mock.patch("vodcut.media.ffmpeg", side_effect=fake_ffmpeg),
        ):
            res_track1 = json.loads(self.worker.run(req))
            self.assertEqual(len(ffmpeg_calls), 1)
            args1, dest1 = ffmpeg_calls[0]
            self.assertIn("0:a:1?", args1)
            self.assertNotIn("0:a:0?", args1)
            self.assertEqual(res_track1["path"], str(dest1))
            self.assertEqual(res_track1["preview_start"], 5.0)
            self.assertEqual(res_track1["preview_end"], 30.0)

            # Second call with same track hits cache (no extra ffmpeg call).
            res_cached = json.loads(self.worker.run(req))
            self.assertEqual(len(ffmpeg_calls), 1)
            self.assertEqual(res_cached["path"], str(dest1))

            # Switch selected OBS track to 0 -> cache key changes and ffmpeg maps 0:a:0?.
            proj = read(review_path)
            proj["meta"]["selected_audio_track"] = 0
            save(review_path, proj)

            res_track0 = json.loads(self.worker.run(req))
            self.assertEqual(len(ffmpeg_calls), 2)
            args0, dest0 = ffmpeg_calls[1]
            self.assertIn("0:a:0?", args0)
            self.assertNotEqual(str(dest0), str(dest1))
            self.assertEqual(res_track0["path"], str(dest0))

            # Fallback when audio_tracks is empty and selected_audio_track is -1.
            proj["meta"]["selected_audio_track"] = -1
            proj["meta"]["audio_tracks"] = []
            save(review_path, proj)
            res_default = json.loads(self.worker.run(req))
            # Same audio map 0:a:0? as track 0, so reuses dest0 cleanly.
            self.assertEqual(res_default["path"], str(dest0))

    def test_export_forwards_formats_and_vertical(self):
        project_id, run_id, _ = self._seed_review()
        captured: dict = {}

        def fake_deliver(project, formats, vertical, progress):
            captured["project_id"] = project["project"]
            captured["formats"] = formats
            captured["vertical"] = vertical
            progress("export", 1.0)
            return self.root / "exports" / "out"

        with (
            mock.patch.object(self.worker, "CACHE", self.cache),
            mock.patch.object(self.worker, "emit"),
            mock.patch("vodcut.export.deliver", side_effect=fake_deliver),
        ):
            out = self.worker.run(
                {
                    "action": "export",
                    "project": project_id,
                    "run": run_id,
                    "cancel": str(self.cancel),
                    "formats": ["xml", "posts"],
                    "vertical": True,
                }
            )

        self.assertEqual(out, str(self.root / "exports" / "out"))
        self.assertEqual(captured["project_id"], project_id)
        self.assertEqual(captured["formats"], ["xml", "posts"])
        self.assertTrue(captured["vertical"])

    def test_cancel_file_interrupts_operation(self):
        self.cancel.write_text("", encoding="utf-8")

        def fake_detect(path, cfg, chat_path, progress):
            progress("extract", 0.1)
            return {}

        fake_detector_mod = types.ModuleType("vodcut.detector")
        fake_detector_mod.detect = fake_detect

        with (
            mock.patch.object(self.worker, "CACHE", self.cache),
            mock.patch.dict(sys.modules, {"vodcut.detector": fake_detector_mod}),
        ):
            with self.assertRaises(InterruptedError) as ctx:
                self.worker.run(
                    {
                        "action": "analyze",
                        "cancel": str(self.cancel),
                        "options": {"path": str(self.video), "chat": ""},
                    }
                )
        self.assertIn("Cancelado", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
