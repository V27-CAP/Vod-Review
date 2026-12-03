from __future__ import annotations

import asyncio
import importlib.util
import io
import json
import sys
import tempfile
import threading
import time
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from vodcut import server
from vodcut.core import ROOT, identity, save

PACKAGE_PATH = ROOT / "launcher" / "package.py"
_SPEC = importlib.util.spec_from_file_location("vodcut_launcher_package", PACKAGE_PATH)
package = importlib.util.module_from_spec(_SPEC)
assert _SPEC and _SPEC.loader
_SPEC.loader.exec_module(package)


def asgi_request(
    app,
    method: str,
    path: str,
    json_body: dict | None = None,
    headers: dict[str, str] | None = None,
) -> tuple[int, dict[str, str], bytes]:
    raw_body = b""
    req_headers: list[tuple[bytes, bytes]] = [(b"host", b"testserver")]
    if json_body is not None:
        raw_body = json.dumps(json_body).encode("utf-8")
        req_headers.append((b"content-type", b"application/json"))
        req_headers.append((b"content-length", str(len(raw_body)).encode("ascii")))
    for k, v in (headers or {}).items():
        req_headers.append((k.lower().encode("latin-1"), v.encode("latin-1")))

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method.upper(),
        "scheme": "http",
        "path": path,
        "raw_path": path.encode("ascii"),
        "query_string": b"",
        "headers": req_headers,
        "client": ("127.0.0.1", 50000),
        "server": ("testserver", 80),
    }

    body_sent = False
    status_code = 500
    resp_headers: dict[str, str] = {}
    chunks: list[bytes] = []

    async def run():
        nonlocal body_sent, status_code
        response_done = asyncio.Event()

        async def receive():
            nonlocal body_sent
            if not body_sent:
                body_sent = True
                return {"type": "http.request", "body": raw_body, "more_body": False}
            await response_done.wait()
            return {"type": "http.disconnect"}

        async def send(message):
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message["status"]
                for k, v in message.get("headers", []):
                    resp_headers[k.decode("latin-1").lower()] = v.decode("latin-1")
            elif message["type"] == "http.response.body":
                chunks.append(message.get("body", b""))
                if not message.get("more_body", False):
                    response_done.set()

        await app(scope, receive, send)

    asyncio.run(run())
    return status_code, resp_headers, b"".join(chunks)


def _sample_project(cache_root: Path, video_path: Path, output_language: str = "en", selected_track: int = -1) -> dict:
    pid = identity(video_path) if video_path.exists() else "deadbeef0123456789abcdef"
    return {
        "project": pid,
        "run": "run001",
        "meta": {
            "path": str(video_path),
            "duration": 120.0,
            "fps": "30/1",
            "width": 1280,
            "height": 720,
            "video_index": 0,
            "audio": True,
            "channels": 2,
            "audio_rate": 48000,
            "audio_tracks": [
                {"stream_index": 1, "audio_index": 0, "channels": 2, "sample_rate": 48000, "codec": "aac", "title": "Game", "language": ""},
                {"stream_index": 2, "audio_index": 1, "channels": 1, "sample_rate": 48000, "codec": "aac", "title": "Mic", "language": ""},
            ],
            "selected_audio_track": selected_track,
            "output_language": output_language,
            "preset": "funny_moments",
        },
        "clips": [
            {
                "id": "p40",
                "name": "Highlight 01",
                "start": 30.0,
                "end": 50.0,
                "peak": 40.5,
                "score": 0.82,
                "breakdown": {"vocal": 0.9, "facecam": 0.6},
                "signals": ["vocal"],
                "context": True,
                "status": "pending",
                "thumbnail": "p40.jpg",
                "transcript": "No way that actually happened!",
                "reason": {"pt": "Reação vocal", "en": "Spoken reaction"},
                "category": "funny",
                "categories": ["funny"],
                "context_note": "Funny moment",
                "description": "Hilarious fail",
                "hashtags": ["#vtuber", "#clips"],
            }
        ],
        "curve": [0.1, 0.8, 0.2],
        "segments": [{"start": 32.0, "end": 44.0, "text": "No way that actually happened!", "words": []}],
    }


class ServerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmp.name)
        self.cache_dir = self.tmp_path / "cache"
        self.cache_dir.mkdir()
        self.cfg_path = self.tmp_path / "config.toml"
        cfg_text = (ROOT / "config.toml").read_text(encoding="utf-8")
        cfg_text = cfg_text.replace('api_key = ""', 'api_key = "super-secret-key"')
        self.cfg_path.write_text(cfg_text, encoding="utf-8")
        self.cache_patch = mock.patch.object(server, "CACHE", self.cache_dir)
        self.cache_patch.start()

    def tearDown(self):
        self.cache_patch.stop()
        self.tmp.cleanup()

    def test_csrf_header_and_product_and_sanitized_state(self):
        app = server.create_app(self.cfg_path)

        code, _, body = asgi_request(app, "GET", "/api/product")
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(body), {"product": "VODCut Studio"})

        code, _, body = asgi_request(app, "POST", "/api/cancel", {})
        self.assertEqual(code, 403)
        self.assertIn("Local app request required", json.loads(body)["detail"])

        code, _, body = asgi_request(app, "POST", "/api/cancel", {}, {"X-VODCut": "local"})
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(body), {"ok": True})

        code, _, body = asgi_request(app, "GET", "/api/state")
        self.assertEqual(code, 200)
        data = json.loads(body)
        self.assertIn("judge", data)
        self.assertNotIn("api_key", data["judge"])
        self.assertEqual(data["judge"]["provider"], "lmstudio")
        self.assertEqual(set(data["presets"].keys()), {"short_clips", "funny_moments", "best_moments"})
        self.assertEqual(data["presets"]["funny_moments"]["max_seconds"], 55)

    def test_desk_init_resilient_to_corrupt_and_traversal_last_json(self):
        # 1. Corrupt JSON in last.json
        (self.cache_dir / "last.json").write_text("{corrupt json", encoding="utf-8")
        desk = server.Desk(self.cfg_path)
        self.assertIsNone(desk.project)

        # 2. Traversal attempt in project / run
        outside = self.tmp_path / "review-escape.json"
        save(outside, {"project": "..", "run": "escape", "clips": [], "meta": {}})
        for bad_ref in (
            {"project": "..", "run": "escape"},
            {"project": "../escape", "run": "1"},
            {"project": "proj", "run": "../../escape"},
            {"project": "a/b", "run": "c"},
            ["not", "a", "dict"],
        ):
            save(self.cache_dir / "last.json", bad_ref)
            desk = server.Desk(self.cfg_path)
            self.assertIsNone(desk.project)

        # 3. Corrupt review JSON file
        save(self.cache_dir / "last.json", {"project": "proj1", "run": "r1"})
        bad_review = self.cache_dir / "proj1" / "review-r1.json"
        bad_review.parent.mkdir(parents=True, exist_ok=True)
        bad_review.write_text("not valid json", encoding="utf-8")
        desk = server.Desk(self.cfg_path)
        self.assertIsNone(desk.project)

    def test_analyze_validation_and_full_parity(self):
        app = server.create_app(self.cfg_path)
        hdrs = {"X-VODCut": "local"}

        # Empty / whitespace path
        code, _, _ = asgi_request(app, "POST", "/api/analyze", {"path": '  ""  '}, hdrs)
        self.assertEqual(code, 422)

        # No signals and no chat
        code, _, _ = asgi_request(
            app,
            "POST",
            "/api/analyze",
            {"path": "vod.mp4", "audio": False, "transcription": False, "visual": False, "facecam": False, "chat": ""},
            hdrs,
        )
        self.assertEqual(code, 422)

        # Negative audio_track < -1
        code, _, _ = asgi_request(app, "POST", "/api/analyze", {"path": "vod.mp4", "audio_track": -2}, hdrs)
        self.assertEqual(code, 422)

        # Invalid speech_language
        code, _, _ = asgi_request(
            app, "POST", "/api/analyze", {"path": "vod.mp4", "speech_language": "english-invalid"}, hdrs
        )
        self.assertEqual(code, 422)

        # Preset-resolved min_seconds > max_seconds (funny_moments has max_seconds=55)
        code, _, _ = asgi_request(
            app,
            "POST",
            "/api/analyze",
            {"path": "vod.mp4", "preset": "funny_moments", "min_seconds": 80},
            hdrs,
        )
        self.assertEqual(code, 422)

        # Preset-resolved max_seconds < min_seconds (short_clips has min_seconds=15)
        code, _, _ = asgi_request(
            app,
            "POST",
            "/api/analyze",
            {"path": "vod.mp4", "preset": "short_clips", "max_seconds": 5},
            hdrs,
        )
        self.assertEqual(code, 422)

        # Invalid AI field type
        code, _, _ = asgi_request(
            app,
            "POST",
            "/api/analyze",
            {"path": "vod.mp4", "ai": {"provider": ["bad"]}},
            hdrs,
        )
        self.assertEqual(code, 422)

        # Valid full-parity analyze payload
        captured = {}
        done = threading.Event()
        video = self.tmp_path / "stream.mp4"
        video.write_bytes(b"fake-video")
        result_proj = _sample_project(self.cache_dir, video, output_language="en", selected_track=1)

        def fake_detect(path, cfg, chat, progress):
            captured["path"] = path
            captured["cfg"] = cfg
            captured["chat"] = chat
            done.set()
            return result_proj

        with mock.patch.object(server, "detect", side_effect=fake_detect):
            code, _, body = asgi_request(
                app,
                "POST",
                "/api/analyze",
                {
                    "path": f'"{video}"',
                    "preset": "funny_moments",
                    "output_language": "en",
                    "speech_language": "JA",
                    "fast_transcription": True,
                    "audio_track": 1,
                    "voice_isolation": False,
                    "facecam": True,
                    "judge": True,
                    "ai": {
                        "provider": "OpenAI",
                        "endpoint": "https://api.openai.com/v1/chat/completions",
                        "model": "gpt-4o-mini",
                        "vision": "false",
                    },
                },
                hdrs,
            )
            self.assertEqual(code, 200)
            self.assertEqual(json.loads(body), {"started": True})
            self.assertTrue(done.wait(timeout=3.0))
            deadline = time.monotonic() + 3.0
            while time.monotonic() < deadline:
                _, _, state_body = asgi_request(app, "GET", "/api/state")
                if not json.loads(state_body)["job"]["busy"]:
                    break
                time.sleep(0.02)

        cfg = captured["cfg"]
        self.assertEqual(captured["path"], video)
        self.assertEqual(cfg["analysis"]["preset"], "funny_moments")
        self.assertEqual(cfg["analysis"]["language"], "ja")
        self.assertTrue(cfg["analysis"]["fast_transcription"])
        self.assertEqual(cfg["analysis"]["beam_size"], 1)
        self.assertEqual(cfg["analysis"]["audio_track"], 1)
        self.assertFalse(cfg["analysis"]["voice_isolation"])
        self.assertEqual(cfg["judge"]["provider"], "openai")
        self.assertFalse(cfg["judge"]["vision"])

    def test_probe_endpoint(self):
        app = server.create_app(self.cfg_path)
        hdrs = {"X-VODCut": "local"}

        code, _, _ = asgi_request(app, "POST", "/api/probe", {"path": "   "}, hdrs)
        self.assertEqual(code, 422)

        fake_meta = {
            "path": "/tmp/demo.mkv",
            "duration": 60.0,
            "audio_tracks": [
                {"stream_index": 1, "audio_index": 0, "channels": 2, "codec": "aac", "title": "Desktop", "language": ""},
                {"stream_index": 2, "audio_index": 1, "channels": 1, "codec": "aac", "title": "Mic", "language": "en"},
            ],
        }
        with mock.patch.object(server, "probe", return_value=fake_meta):
            code, _, body = asgi_request(app, "POST", "/api/probe", {"path": '"/tmp/demo.mkv"'}, hdrs)
        self.assertEqual(code, 200)
        parsed = json.loads(body)
        self.assertEqual(len(parsed["audio_tracks"]), 2)
        self.assertEqual(parsed["audio_tracks"][1]["title"], "Mic")

        with mock.patch.object(server, "probe", side_effect=ValueError("Select an existing MP4, MKV or MOV file.")):
            code, _, _ = asgi_request(app, "POST", "/api/probe", {"path": "/missing.mp4"}, hdrs)
        self.assertEqual(code, 400)

    def test_clip_edit_english_hashtags_and_metadata(self):
        video = self.tmp_path / "en_vod.mp4"
        video.write_bytes(b"video-data")
        proj = _sample_project(self.cache_dir, video, output_language="en")
        save(self.cache_dir / proj["project"] / f"review-{proj['run']}.json", proj)
        save(self.cache_dir / "last.json", {"project": proj["project"], "run": proj["run"]})

        app = server.create_app(self.cfg_path)
        code, _, body = asgi_request(
            app,
            "POST",
            "/api/clip/p40",
            {
                "project": proj["project"],
                "run": proj["run"],
                "name": "Instant Regret",
                "start": 31.0,
                "end": 49.0,
                "status": "approved",
                "category": "funny",
                "context_note": "Tried to brag and immediately fell",
                "description": "Peak comedy timing",
                "hashtags": "",
            },
            {"X-VODCut": "local"},
        )
        self.assertEqual(code, 200)
        clip = json.loads(body)
        self.assertEqual(clip["status"], "approved")
        self.assertIn("#funny", clip["hashtags"])
        self.assertNotIn("#engracado", clip["hashtags"])
        self.assertEqual(clip["context_note"], "Tried to brag and immediately fell")
        self.assertEqual(clip["description"], "Peak comedy timing")

    def test_media_404_409_selected_audio_track_and_concurrent_lock(self):
        video = self.tmp_path / "obs_multitrack.mkv"
        video.write_bytes(b"obs-video-bytes")
        proj = _sample_project(self.cache_dir, video, output_language="en", selected_track=1)
        save(self.cache_dir / proj["project"] / f"review-{proj['run']}.json", proj)
        save(self.cache_dir / "last.json", {"project": proj["project"], "run": proj["run"]})

        app = server.create_app(self.cfg_path)
        pid = proj["project"]

        # Missing thumbnail -> 404
        code, _, _ = asgi_request(app, "GET", f"/api/media/{pid}/p40/thumb")
        self.assertEqual(code, 404)

        # Existing thumbnail -> 200
        thumb = self.cache_dir / pid / "thumbs" / "p40.jpg"
        thumb.parent.mkdir(parents=True, exist_ok=True)
        thumb.write_bytes(b"\xff\xd8\xff\xd9")
        code, _, body = asgi_request(app, "GET", f"/api/media/{pid}/p40/thumb")
        self.assertEqual(code, 200)
        self.assertEqual(body, b"\xff\xd8\xff\xd9")

        # Concurrent preview transcode: runs ffmpeg ONCE and uses selected audio track 0:a:1?
        calls = []
        entered = threading.Event()
        release = threading.Event()

        def fake_ffmpeg(args, target: Path):
            calls.append(list(args))
            entered.set()
            release.wait(timeout=2.0)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(b"mp4-preview-bytes")

        results = []

        def fetch_preview():
            results.append(asgi_request(app, "GET", f"/api/media/{pid}/p40/preview"))

        with mock.patch.object(server, "ffmpeg", side_effect=fake_ffmpeg):
            t1 = threading.Thread(target=fetch_preview)
            t2 = threading.Thread(target=fetch_preview)
            t1.start()
            self.assertTrue(entered.wait(timeout=2.0))
            t2.start()
            time.sleep(0.08)
            release.set()
            t1.join(timeout=3.0)
            t2.join(timeout=3.0)

        self.assertEqual(len(calls), 1)
        self.assertIn("0:a:1?", calls[0])
        self.assertEqual([r[0] for r in results], [200, 200])
        self.assertEqual([r[2] for r in results], [b"mp4-preview-bytes", b"mp4-preview-bytes"])

        # Missing source video for uncached preview -> 409 "Source video not found"
        for f in (self.cache_dir / pid / "previews").glob("*.mp4"):
            f.unlink()
        video.unlink()
        code, _, body = asgi_request(app, "GET", f"/api/media/{pid}/p40/preview")
        self.assertEqual(code, 409)
        self.assertEqual(json.loads(body)["detail"], "Source video not found")

    def test_notice_dismiss_and_open_export_and_serve_proxy_handler(self):
        app = server.create_app(self.cfg_path)
        hdrs = {"X-VODCut": "local"}

        code, _, _ = asgi_request(app, "POST", "/api/open-export", {}, hdrs)
        self.assertEqual(code, 404)

        code, _, body = asgi_request(app, "POST", "/api/notice-dismiss", {}, hdrs)
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(body), {"ok": True})

        # Verify serve() bypasses system proxy via ProxyHandler({}) on loopback check
        class FakeResponse(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        fake_opener = mock.MagicMock()
        fake_opener.open.return_value = FakeResponse(b'{"product": "VODCut Studio"}')
        with (
            mock.patch.object(server.socket.socket, "bind", side_effect=OSError("in use")),
            mock.patch.object(server.urllib.request, "ProxyHandler") as proxy_cls,
            mock.patch.object(server.urllib.request, "build_opener", return_value=fake_opener) as build_opener,
            mock.patch.dict(server.os.environ, {"VODCUT_NO_BROWSER": "1"}),
        ):
            server.serve(self.cfg_path)
        proxy_cls.assert_called_once_with({})
        build_opener.assert_called_once()


class PackagingAndWebAssetTests(unittest.TestCase):
    def test_rewrite_packaged_config_scoped_to_analysis_section(self):
        sample = (
            "[analysis]\n"
            'chunk_seconds = 180\n'
            'model = "base"  # offline whisper model\n'
            "\n"
            "[judge]\n"
            'provider = "lmstudio"\n'
            'model = "base"\n'
        )
        rewritten = package.rewrite_packaged_config(sample)
        self.assertIn('model = "../models/base"  # offline whisper model', rewritten)
        # [judge].model must remain untouched!
        judge_section = rewritten.split("[judge]", 1)[1]
        self.assertIn('model = "base"', judge_section)
        self.assertNotIn("../models/base", judge_section)

    def test_collect_app_files_excludes_tests_plan_and_examples(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            (repo / "launcher" / "fonts").mkdir(parents=True)
            (repo / "launcher" / "fonts" / "OpenSans-LICENSE.txt").write_text("Apache", encoding="utf-8")
            (repo / "README.md").write_text("# VODCut", encoding="utf-8")
            (repo / "PLAN.md").write_text("# Plan", encoding="utf-8")
            (repo / "requirements.txt").write_text("fastapi\n", encoding="utf-8")
            (repo / "config.toml").write_text(
                '[analysis]\nmodel = "base"\n[judge]\nmodel = "base"\n', encoding="utf-8"
            )
            (repo / "vodcut").mkdir()
            (repo / "vodcut" / "__init__.py").write_text("", encoding="utf-8")
            (repo / "vodcut" / "__pycache__").mkdir()
            (repo / "vodcut" / "__pycache__" / "x.pyc").write_bytes(b"pyc")
            (repo / "tests").mkdir()
            (repo / "tests" / "test_foo.py").write_text("pass\n", encoding="utf-8")
            (repo / "examples").mkdir()
            (repo / "examples" / "demo.json").write_text("[]", encoding="utf-8")

            items = dict(package.collect_app_files(repo))
            self.assertIn("app/vodcut/__init__.py", items)
            self.assertIn("app/README.md", items)
            self.assertIn("app/requirements.txt", items)
            self.assertIn("app/licenses/OpenSans-LICENSE.txt", items)
            self.assertIn("app/config.toml", items)
            self.assertNotIn("app/PLAN.md", items)
            self.assertFalse(any(k.startswith("app/tests/") for k in items))
            self.assertFalse(any(k.startswith("app/examples/") for k in items))
            self.assertFalse(any("__pycache__" in k or k.endswith(".pyc") for k in items))

            cfg_out = items["app/config.toml"].decode("utf-8")
            self.assertIn('[analysis]\nmodel = "../models/base"', cfg_out)
            self.assertIn('[judge]\nmodel = "base"', cfg_out)

    def test_build_runtime_zip_filters_directory_entries(self):
        src_buf = io.BytesIO()
        with zipfile.ZipFile(src_buf, "w") as zf:
            zf.writestr("python/", b"")
            zf.writestr("python/python.exe", b"MZ")
            zf.writestr("app/", b"")
            zf.writestr("app/old.txt", b"old")
        src_buf.seek(0)

        with tempfile.TemporaryDirectory() as tmp:
            dest_zip = Path(tmp) / "runtime.zip"
            with mock.patch.object(package, "collect_app_files", return_value=[("app/vodcut/server.py", b"# new")]):
                package.build_runtime_zip(src_buf, 0, dest_zip, sync_app=True)
            with zipfile.ZipFile(dest_zip, "r") as out:
                infos = out.infolist()
                self.assertFalse(any(i.is_dir() for i in infos))
                names = [i.filename for i in infos]
                self.assertIn("python/python.exe", names)
                self.assertIn("app/vodcut/server.py", names)
                self.assertNotIn("app/old.txt", names)

    def test_player_archive_handles_top_level_and_nested_ffplay(self):
        with tempfile.TemporaryDirectory() as tmp:
            for member in ("bin/ffplay.exe", "ffmpeg-7.0/bin/ffplay.exe"):
                ff_zip = Path(tmp) / (member.replace("/", "_") + ".zip")
                with zipfile.ZipFile(ff_zip, "w") as zf:
                    zf.writestr(member, b"FFPLAY-BIN")
                packed = package.player_archive(None, 0, ff_zip)
                with zipfile.ZipFile(packed, "r") as out:
                    self.assertEqual(out.read("ffplay.exe"), b"FFPLAY-BIN")

            empty_zip = Path(tmp) / "empty.zip"
            with zipfile.ZipFile(empty_zip, "w") as zf:
                zf.writestr("README.txt", b"no player")
            with self.assertRaises(ValueError):
                package.player_archive(None, 0, empty_zip)

    def test_style_css_media_queries_cascade_order(self):
        css = (ROOT / "vodcut" / "web" / "style.css").read_text(encoding="utf-8")
        first_media = css.index("@media")
        # Ensure all @media queries appear at the end in non-increasing max-width order
        import re

        widths = [int(m) for m in re.findall(r"@media\s*\(max-width:\s*(\d+)px\)", css[first_media:])]
        self.assertGreaterEqual(len(widths), 4)
        self.assertEqual(widths, sorted(widths, reverse=True))


if __name__ == "__main__":
    unittest.main()
