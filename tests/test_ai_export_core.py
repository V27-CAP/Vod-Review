import csv
import email.message
import http.server
import io
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

from vodcut import core as core_mod
from vodcut import evaluate as evaluate_mod
from vodcut import export as export_mod
from vodcut import judge as judge_mod
from vodcut.classify import _PATTERNS, classify_clip, format_post, normalize_category
from vodcut.core import apply_preset, cache, config, identity, save
from vodcut.evaluate import match_details, truth
from vodcut.export import build_posts_text, validate_xml, write_xml
from vodcut.judge import (
    AIJudge,
    JudgeUnavailable,
    LocalJudge,
    _extract_json,
    _resolve_endpoint,
    _validate_response,
    rerank,
)


class CoreHardeningTests(unittest.TestCase):
    def test_empty_vodcut_cache_env_uses_home_not_cwd(self):
        env = os.environ.copy()
        env["VODCUT_CACHE"] = ""
        out = subprocess.check_output(
            [sys.executable, "-c", "import vodcut.core as c; print(c.CACHE)"],
            env=env,
            text=True,
        ).strip()
        self.assertEqual(Path(out), (Path.home() / "VODCut-data").resolve())

        env["VODCUT_CACHE"] = "   "
        out_ws = subprocess.check_output(
            [sys.executable, "-c", "import vodcut.core as c; print(c.CACHE)"],
            env=env,
            text=True,
        ).strip()
        self.assertEqual(Path(out_ws), (Path.home() / "VODCut-data").resolve())

    def test_short_clips_preset_resets_weights(self):
        cfg = config()
        default_weights = dict(cfg["weights"])
        apply_preset(cfg, "funny_moments")
        self.assertNotEqual(cfg["weights"], default_weights)
        apply_preset(cfg, "best_moments")
        self.assertNotEqual(cfg["weights"], default_weights)
        apply_preset(cfg, "short_clips")
        self.assertEqual(cfg["weights"], default_weights)

    def test_cache_recovers_from_corrupt_json_and_save_cleans_temp_on_replace_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "entry.json"
            p.write_text("{truncated json", encoding="utf-8")
            rebuilt = cache(p, lambda: {"ok": True})
            self.assertEqual(rebuilt, {"ok": True})
            self.assertEqual(json.loads(p.read_text(encoding="utf-8")), {"ok": True})

            target = Path(tmp) / "atomic.json"
            with mock.patch.object(Path, "replace", side_effect=OSError("disk full")):
                with self.assertRaises(OSError):
                    save(target, {"x": 1})
            # Ensure no leftover temp files remain in tmp besides entry.json
            remaining = [f.name for f in Path(tmp).iterdir()]
            self.assertEqual(remaining, ["entry.json"])

    def test_config_validates_judge_provider_and_voice_denoise_nf(self):
        base_toml = (core_mod.ROOT / "config.toml").read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory() as tmp:
            bad_provider = Path(tmp) / "bad_provider.toml"
            bad_provider.write_text(
                base_toml.replace('provider = "lmstudio"', 'provider = "invalid_cloud"'),
                encoding="utf-8",
            )
            with self.assertRaises(ValueError):
                config(bad_provider)

            for good_prov in ("local", "lmstudio", "ollama", "openai", "gemini"):
                ok_path = Path(tmp) / f"prov_{good_prov}.toml"
                ok_path.write_text(
                    base_toml.replace('provider = "lmstudio"', f'provider = "{good_prov}"'),
                    encoding="utf-8",
                )
                self.assertEqual(config(ok_path)["judge"]["provider"], good_prov)

            for bad_nf in (-81, -19, 0):
                bad_nf_path = Path(tmp) / f"bad_nf_{bad_nf}.toml"
                bad_nf_path.write_text(
                    base_toml.replace("voice_denoise_nf = -25", f"voice_denoise_nf = {bad_nf}"),
                    encoding="utf-8",
                )
                with self.assertRaises(ValueError):
                    config(bad_nf_path)

            for ok_nf in (-80, -25, -20):
                ok_nf_path = Path(tmp) / f"ok_nf_{ok_nf}.toml"
                ok_nf_path.write_text(
                    base_toml.replace("voice_denoise_nf = -25", f"voice_denoise_nf = {ok_nf}"),
                    encoding="utf-8",
                )
                self.assertEqual(config(ok_nf_path)["features"]["voice_denoise_nf"], ok_nf)


class ClassifyImprovementsTests(unittest.TestCase):
    def test_long_funny_and_intense_clips_not_mislabeled_story(self):
        long_funny = classify_clip(
            dict(
                start=0,
                end=35,
                context=True,
                transcript=(
                    "Bro I literally walked straight into the trap after bragging for twenty seconds "
                    "and then the entire squad started laughing because my parachute never even opened "
                    "while the boss stood right next to me doing absolutely nothing lol"
                ),
                breakdown={"chat_laugh": 0.65, "vocal": 0.5, "loudness": 0.4},
                signals=["chat_laugh", "vocal"],
            ),
            lang="en",
        )
        self.assertEqual(long_funny["category"], "funny")

        long_intense = classify_clip(
            dict(
                start=0,
                end=30,
                context=True,
                transcript=(
                    "Hold on hold on cover the left flank right now he is pushing up the stairs "
                    "with a shotgun and we only have three seconds left on the bomb timer "
                    "clutch it right here oh my god!"
                ),
                breakdown={"loudness": 0.85, "change": 0.75, "motion": 0.6},
                signals=["loudness", "change"],
            ),
            lang="en",
        )
        self.assertEqual(long_intense["category"], "intense")

    def test_normalize_category_whole_word_and_new_aliases(self):
        self.assertEqual(normalize_category("reação engraçada"), "funny")
        self.assertEqual(normalize_category("reacao engracada"), "funny")
        self.assertEqual(normalize_category("intensa"), "intense")
        self.assertEqual(normalize_category("hilarious moment"), "funny")
        self.assertEqual(normalize_category("emotional"), "story")
        self.assertEqual(normalize_category("ending"), "story")

    def test_funny_pattern_word_boundaries_for_aww_and_urls(self):
        self.assertIsNone(_PATTERNS["funny"].search("awww that kitten is so precious"))
        self.assertIsNone(_PATTERNS["funny"].search("visit www.example.com right now"))
        self.assertIsNone(_PATTERNS["funny"].search("https://www.youtube.com/watch?v=123"))
        self.assertIsNotNone(_PATTERNS["funny"].search("kkkkk"))
        self.assertIsNotNone(_PATTERNS["funny"].search("hahaha"))
        self.assertIsNotNone(_PATTERNS["funny"].search("rsrs"))
        self.assertIsNotNone(_PATTERNS["funny"].search("jajaja"))
        self.assertIsNotNone(_PATTERNS["funny"].search("草 www"))

        cute = classify_clip(
            dict(
                start=0,
                end=12,
                transcript="awww so cute!",
                breakdown={"loudness": 0.2},
            ),
            lang="en",
        )
        self.assertEqual(cute["category"], "cute")

    def test_format_post_passes_lang_to_hashtags(self):
        post_en = format_post(dict(name="Test", category="funny", hashtags=[]), lang="en")
        self.assertIn("#vtuber", post_en)
        self.assertNotIn("#engracado", post_en)

        post_pt = format_post(dict(name="Teste", category="funny", hashtags=[]))
        self.assertIn("#engracado", post_pt)


class JudgeHardeningTests(unittest.TestCase):
    def test_extract_json_think_blocks_and_raw_decode_and_none(self):
        with self.assertRaises(ValueError):
            _extract_json(None)
        with self.assertRaises(ValueError):
            _extract_json("   ")

        raw = (
            "<think>Let me analyze {some: brace} carefully.</think>\n"
            'Here is the evaluation: {"funny": 0.8, "surprising": 0.4, "understandable": 0.9, '
            '"reason_en": "Great punchline."} Hope that helps {extra}!'
        )
        parsed = _extract_json(raw)
        self.assertEqual(parsed["funny"], 0.8)
        self.assertEqual(parsed["reason_en"], "Great punchline.")

    def test_validate_response_bool_rejection_single_reason_and_lang_tags(self):
        with self.assertRaises(ValueError):
            _validate_response(
                {"funny": True, "surprising": 0.5, "understandable": 0.5, "reason_en": "ok"}
            )
        with self.assertRaises(ValueError):
            _validate_response(
                {"funny": 0.5, "surprising": False, "understandable": 0.5, "reason_en": "ok"}
            )

        en_only = _validate_response(
            {
                "funny": 0.7,
                "surprising": 0.6,
                "understandable": 0.8,
                "reason_en": "Funny reversal.",
                "category": "funny",
                "hashtags": ["   "],
            },
            output_language="en",
        )
        self.assertEqual(en_only["reason_pt"], "Funny reversal.")
        self.assertEqual(en_only["reason_en"], "Funny reversal.")
        self.assertIn("#vtuber", en_only["hashtags"])

        pt_only = _validate_response(
            {
                "funny": 0.7,
                "surprising": 0.6,
                "understandable": 0.8,
                "reason_pt": "Virada engraçada.",
                "category": "funny",
                "hashtags": ["   "],
            },
            output_language="pt",
        )
        self.assertEqual(pt_only["reason_en"], "Virada engraçada.")
        self.assertIn("#engracado", pt_only["hashtags"])

    def test_endpoint_normalization_and_local_judge_localhost_default(self):
        self.assertEqual(
            _resolve_endpoint("lmstudio", "http://127.0.0.1:1234", "m"),
            "http://127.0.0.1:1234/v1/chat/completions",
        )
        self.assertEqual(
            _resolve_endpoint("lmstudio", "http://127.0.0.1:1234/v1", "m"),
            "http://127.0.0.1:1234/v1/chat/completions",
        )
        self.assertEqual(
            _resolve_endpoint("ollama", "http://localhost:11434/", "m"),
            "http://localhost:11434/v1/chat/completions",
        )
        self.assertEqual(
            _resolve_endpoint("openai", "https://api.openai.com/v1/", "gpt-4o-mini"),
            "https://api.openai.com/v1/chat/completions",
        )
        self.assertEqual(
            _resolve_endpoint("openai", "https://api.openai.com", "gpt-4o-mini"),
            "https://api.openai.com/v1/chat/completions",
        )

        lj_default = LocalJudge({})
        self.assertEqual(lj_default.endpoint, "http://127.0.0.1:1234/v1/chat/completions")

        lj_localhost = LocalJudge({"endpoint": "http://localhost:1234/v1"})
        self.assertEqual(lj_localhost.endpoint, "http://localhost:1234/v1/chat/completions")

    def test_gemini_25_thinking_config_thought_filtering_and_openai_json_mode(self):
        captured = []
        mode = {"response": "gemini_thought"}

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", "0"))))
                captured.append((self.path, body))
                ai_json = json.dumps(
                    {
                        "funny": 0.85,
                        "surprising": 0.6,
                        "understandable": 0.9,
                        "reason_en": "Great timing.",
                        "category": "funny",
                    }
                )
                if mode["response"] == "gemini_thought":
                    resp = {
                        "candidates": [
                            {
                                "content": {
                                    "parts": [
                                        {"thought": True, "text": "internal thought {broken"},
                                        {"text": ai_json},
                                    ]
                                }
                            }
                        ]
                    }
                elif mode["response"] == "gemini_empty":
                    resp = {"candidates": []}
                elif mode["response"] == "openai_none":
                    resp = {"choices": [{"message": {"content": None}}]}
                else:
                    resp = {"choices": [{"message": {"content": ai_json}}]}
                data = json.dumps(resp).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *args):
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        port = server.server_address[1]
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            g25 = AIJudge(
                {
                    "provider": "gemini",
                    "endpoint": f"http://127.0.0.1:{port}/v1beta",
                    "model": "gemini-2.5-flash",
                    "api_key": "k",
                }
            )
            out = g25.rate("What a fail!")
            self.assertEqual(out["funny"], 0.85)
            gen_cfg = captured[-1][1]["generationConfig"]
            self.assertEqual(gen_cfg["maxOutputTokens"], 1024)
            self.assertEqual(gen_cfg["thinkingConfig"], {"thinkingBudget": 0})

            mode["response"] = "gemini_empty"
            with self.assertRaises(ValueError):
                g25.rate("What a fail!")

            oai = AIJudge(
                {
                    "provider": "openai",
                    "endpoint": f"http://127.0.0.1:{port}/v1",
                    "model": "gpt-4o-mini",
                    "api_key": "sk-test",
                }
            )
            mode["response"] = "openai_ok"
            out_oai = oai.rate("Hilarious!")
            self.assertEqual(out_oai["funny"], 0.85)
            self.assertEqual(captured[-1][1]["response_format"], {"type": "json_object"})

            mode["response"] = "openai_none"
            with self.assertRaises(ValueError):
                oai.rate("Hilarious!")
        finally:
            server.shutdown()
            server.server_close()

    def test_retry_backoff_and_retry_after_and_timeout(self):
        judge = AIJudge(
            {
                "provider": "openai",
                "endpoint": "https://api.openai.com/v1/chat/completions",
                "api_key": "sk-test",
                "retry_backoff": 0.5,
            }
        )
        hdrs = email.message.Message()
        hdrs["Retry-After"] = "2"
        err_429 = urllib.error.HTTPError(judge.endpoint, 429, "Too Many Requests", hdrs, io.BytesIO(b""))
        err_503 = urllib.error.HTTPError(judge.endpoint, 503, "Unavailable", email.message.Message(), io.BytesIO(b""))

        ok_payload = json.dumps(
            {
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "funny": 0.8,
                                    "surprising": 0.7,
                                    "understandable": 0.9,
                                    "reason_en": "Retry worked.",
                                }
                            )
                        }
                    }
                ]
            }
        ).encode()

        class FakeResp:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self, n=-1):
                return ok_payload

        sleeps = []
        with (
            mock.patch.object(judge.opener, "open", side_effect=[err_429, err_503, FakeResp()]) as m_open,
            mock.patch.object(judge_mod.time, "sleep", side_effect=sleeps.append),
        ):
            res = judge.rate("hello")
        self.assertEqual(res["reason_en"], "Retry worked.")
        self.assertEqual(m_open.call_count, 3)
        self.assertEqual(sleeps, [2.0, 1.0])

        # Timeout retries
        sleeps_to = []
        with (
            mock.patch.object(judge.opener, "open", side_effect=[socket.timeout("t1"), FakeResp()]) as m_open2,
            mock.patch.object(judge_mod.time, "sleep", side_effect=sleeps_to.append),
        ):
            res2 = judge.rate("hello")
        self.assertEqual(res2["reason_en"], "Retry worked.")
        self.assertEqual(m_open2.call_count, 2)
        self.assertEqual(sleeps_to, [0.5])

        # 401 is NOT retried
        err_401 = urllib.error.HTTPError(judge.endpoint, 401, "Unauthorized", email.message.Message(), io.BytesIO(b""))
        with (
            mock.patch.object(judge.opener, "open", side_effect=err_401) as m_open3,
            mock.patch.object(judge_mod.time, "sleep") as m_sleep,
        ):
            with self.assertRaises(urllib.error.HTTPError):
                judge.rate("hello")
        self.assertEqual(m_open3.call_count, 1)
        m_sleep.assert_not_called()

    def test_rerank_fault_isolation_cache_key_and_cloud_parallelism(self):
        cfg = config()["judge"] | {"provider": "lmstudio", "shortlist": 5}

        # 1. Single bad clip skipped; healthy clips preserved
        class FlakyProvider:
            provider = "lmstudio"
            model = "m1"
            endpoint = "http://127.0.0.1:1234/v1/chat/completions"

            def rate(self, text, clip_info=None):
                if "bad" in text:
                    raise ValueError("Invalid JSON from model")
                return dict(
                    funny=0.9, surprising=0.8, understandable=0.9, reason_pt="Bom", reason_en="Good"
                )

        clips = [
            dict(id="c1", name="Highlight 01", score=0.4, transcript="bad clip", breakdown={}, signals=["vocal"], category="funny"),
            dict(id="c2", name="Highlight 02", score=0.4, transcript="good clip", breakdown={}, signals=["vocal"], category="funny"),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            ranked = rerank(clips, cfg, Path(tmp), lambda *_: None, FlakyProvider())
            by_id = {c["id"]: c for c in ranked}
            self.assertNotIn("judge", by_id["c1"]["breakdown"])
            self.assertIn("judge", by_id["c2"]["breakdown"])

        # 2. Fatal errors raise JudgeUnavailable
        for fatal in (
            urllib.error.HTTPError("https://x", 401, "Unauthorized", email.message.Message(), io.BytesIO(b"")),
            urllib.error.HTTPError("https://x", 403, "Forbidden", email.message.Message(), io.BytesIO(b"")),
            ConnectionRefusedError("refused"),
            socket.gaierror("dns fail"),
        ):
            class FatalProvider:
                provider = "openai"
                model = "gpt-4o-mini"
                endpoint = "https://api.openai.com/v1/chat/completions"

                def rate(self, text):
                    raise fatal

            with tempfile.TemporaryDirectory() as tmp:
                with self.assertRaises(JudgeUnavailable):
                    rerank(
                        [dict(id="c1", score=0.5, transcript="hi", breakdown={})],
                        cfg | {"provider": "openai"},
                        Path(tmp),
                        lambda *_: None,
                        FatalProvider(),
                    )

        # 3. Cache key includes resolved provider.model, provider.endpoint, signals, and offline category
        class CountingProvider:
            def __init__(self, model: str, endpoint: str):
                self.provider = "lmstudio"
                self.model = model
                self.endpoint = endpoint
                self.calls = 0

            def rate(self, text):
                self.calls += 1
                return dict(funny=0.5, surprising=0.5, understandable=0.5, reason_pt="ok", reason_en="ok")

        with tempfile.TemporaryDirectory() as tmp:
            p1 = CountingProvider("model-a", "http://127.0.0.1:1234/v1/chat/completions")

            def base_clip(**kw):
                return {
                    "score": 0.3,
                    "transcript": "same",
                    "breakdown": {},
                    "signals": ["loudness"],
                    "category": "funny",
                    **kw,
                }

            rerank([base_clip()], cfg, Path(tmp), lambda *_: None, p1)
            rerank([base_clip()], cfg, Path(tmp), lambda *_: None, p1)
            self.assertEqual(p1.calls, 1)
            # Different signals -> cache miss
            rerank([base_clip(signals=["chat_laugh"])], cfg, Path(tmp), lambda *_: None, p1)
            self.assertEqual(p1.calls, 2)
            # Different offline category -> cache miss
            rerank([base_clip(category="intense")], cfg, Path(tmp), lambda *_: None, p1)
            self.assertEqual(p1.calls, 3)
            # Different resolved model -> cache miss
            p2 = CountingProvider("model-b", "http://127.0.0.1:1234/v1/chat/completions")
            rerank([base_clip()], cfg, Path(tmp), lambda *_: None, p2)
            self.assertEqual(p2.calls, 1)
            # Different resolved endpoint -> cache miss
            p3 = CountingProvider("model-a", "http://127.0.0.1:5678/v1/chat/completions")
            rerank([base_clip()], cfg, Path(tmp), lambda *_: None, p3)
            self.assertEqual(p3.calls, 1)

        # 4. Cloud judging parallelizes; local judging stays sequential
        def run_concurrency_test(provider_name: str) -> int:
            lock = threading.Lock()
            active = {"cur": 0, "max": 0}

            class SlowProvider:
                provider = provider_name
                model = "m"
                endpoint = "https://api.example/v1/chat/completions"

                def rate(self, text):
                    with lock:
                        active["cur"] += 1
                        active["max"] = max(active["max"], active["cur"])
                    time.sleep(0.06)
                    with lock:
                        active["cur"] -= 1
                    return dict(funny=0.7, surprising=0.6, understandable=0.8, reason_pt="ok", reason_en="ok")

            batch = [
                dict(id=f"c{i}", score=0.3, transcript=f"clip {i}", breakdown={})
                for i in range(4)
            ]
            with tempfile.TemporaryDirectory() as tmp:
                rerank(batch, cfg | {"provider": provider_name}, Path(tmp), lambda *_: None, SlowProvider())
            return active["max"]

        self.assertGreaterEqual(run_concurrency_test("openai"), 2)
        self.assertEqual(run_concurrency_test("lmstudio"), 1)


class ExportImprovementsTests(unittest.TestCase):
    def test_xml_enriched_marker_comment(self):
        with tempfile.TemporaryDirectory() as tmp:
            xml_path = Path(tmp) / "seq.xml"
            meta = dict(
                path=str(Path(tmp) / "vod.mp4"),
                duration=100,
                fps="30",
                width=1920,
                height=1080,
                channels=2,
                audio_rate=48000,
                output_language="en",
            )
            clips = [
                dict(
                    name="Clutch play",
                    start=10,
                    end=25,
                    peak=18,
                    category="intense",
                    score=0.92,
                    reason={"en": "Survived with 1 HP.", "pt": "Sobreviveu com 1 HP."},
                )
            ]
            write_xml(xml_path, meta, clips, False)
            validate_xml(xml_path)
            root = ET.parse(xml_path).getroot()
            comment = root.findtext(".//marker/comment")
            self.assertIn("Intense", comment)
            self.assertIn("0.92", comment)
            self.assertIn("Survived with 1 HP.", comment)

    def test_youtube_chapters_in_posts_text(self):
        clips = [
            dict(name="Opening joke", start=10.0, end=35.0, category="funny"),
            dict(name="Boss clutch", start=120.0, end=165.0, category="intense"),
        ]
        txt = build_posts_text(clips, lang="en")
        self.assertTrue(txt.startswith("=== YouTube Chapters ===\n00:00 Opening joke\n00:25 Boss clutch"))

    def test_csv_formula_injection_guard_and_timecode_columns(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            source = tmp_path / "vod.mp4"
            source.write_bytes(b"video-bytes")
            project = dict(
                project=identity(source),
                run="r1",
                meta=dict(
                    path=str(source),
                    duration=120,
                    fps="30",
                    width=1920,
                    height=1080,
                    channels=2,
                    audio_rate=48000,
                    video_index=0,
                    output_language="en",
                ),
                clips=[
                    dict(
                        id="c1",
                        name="=CMD('calc')",
                        start=10.0,
                        end=35.5,
                        peak=20.0,
                        score=0.88,
                        status="approved",
                        category="funny",
                        context_note="+1+1",
                        description="-dangerous",
                        hashtags=["@mention", "#ok"],
                    )
                ],
            )
            with mock.patch.object(export_mod, "CACHE", tmp_path / "cache"):
                dest = export_mod.deliver(project, ["csv"], False, lambda *_: None)
                with (dest / "clips.csv").open(encoding="utf-8-sig") as f:
                    rows = list(csv.DictReader(f))
            row = rows[0]
            self.assertEqual(row["start_tc"], "00:00:10")
            self.assertEqual(row["end_tc"], "00:00:36")
            self.assertEqual(row["duration"], "25.5")
            self.assertTrue(row["name"].startswith("'="))
            self.assertTrue(row["context_note"].startswith("'+"))
            self.assertTrue(row["description"].startswith("'-"))
            self.assertTrue(row["post"].startswith("'="))

    def test_mp4_vertical_crop_audio_track_avoid_negative_ts_and_safe_filename(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            source = tmp_path / "vod.mp4"
            source.write_bytes(b"video-bytes")
            project = dict(
                project=identity(source),
                run="r2",
                meta=dict(
                    path=str(source),
                    duration=120,
                    fps="30",
                    width=1920,
                    height=1080,
                    channels=2,
                    audio_rate=48000,
                    video_index=0,
                    selected_audio_track=1,
                    audio_tracks=[
                        {"stream_index": 1, "audio_index": 0, "channels": 2},
                        {"stream_index": 2, "audio_index": 1, "channels": 1},
                    ],
                ),
                clips=[
                    dict(id="c1", name="...", start=5.0, end=15.0, peak=10.0, score=0.9, status="approved"),
                    dict(id="c2", name="Good clip", start=30.0, end=40.0, peak=35.0, score=0.8, status="approved"),
                ],
            )
            calls = []

            def fake_ffmpeg(args, target):
                calls.append((list(args), Path(target)))
                Path(target).write_bytes(b"mp4")

            with (
                mock.patch.object(export_mod, "CACHE", tmp_path / "cache"),
                mock.patch.object(export_mod, "ffmpeg", side_effect=fake_ffmpeg),
            ):
                dest = export_mod.deliver(project, ["mp4"], True, lambda *_: None)
            self.assertEqual(len(calls), 2)
            filenames = sorted(p.name for _, p in calls)
            self.assertEqual(filenames, ["001-clip.mp4", "002-Good clip.mp4"])
            for args, _ in calls:
                vf_idx = args.index("-vf")
                self.assertEqual(
                    args[vf_idx + 1],
                    "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1",
                )
                self.assertIn("0:a:1?", args)
                neg_idx = args.index("-avoid_negative_ts")
                self.assertEqual(args[neg_idx + 1], "make_zero")
            self.assertTrue((dest / "001-clip.mp4").is_file())


class EvaluateImprovementsTests(unittest.TestCase):
    def test_truth_strips_csv_headers_and_falls_back_from_empty_start(self):
        with tempfile.TemporaryDirectory() as tmp:
            csv_path = Path(tmp) / "gt.csv"
            csv_path.write_text(
                " start , time , end \n"
                ", 00:00:20 , \n"
                "0 , 99 , 10\n"
                "30, , 45\n",
                encoding="utf-8",
            )
            rows = truth(csv_path, 120.0)
            self.assertEqual(rows, [(20.0, 20.0), (0.0, 10.0), (30.0, 45.0)])

    def test_main_validates_ground_truth_before_detect_and_supports_new_flags(self):
        with tempfile.TemporaryDirectory() as tmp:
            vod = Path(tmp) / "vod.mp4"
            vod.write_bytes(b"v")
            bad_gt = Path(tmp) / "bad.json"
            bad_gt.write_text(json.dumps([999.0]), encoding="utf-8")

            with (
                mock.patch.object(evaluate_mod, "probe", return_value={"duration": 100.0}),
                mock.patch.object(evaluate_mod, "detect") as m_detect,
            ):
                with self.assertRaises(ValueError):
                    evaluate_mod.main([str(vod), str(bad_gt), "--k", "5"])
            m_detect.assert_not_called()

            good_gt = Path(tmp) / "good.json"
            good_gt.write_text(json.dumps([{"start": 10, "end": 20}, {"start": 70, "end": 80}]), encoding="utf-8")
            seen_cfg = {}

            def fake_detect(v, cfg, chat):
                seen_cfg["preset"] = cfg["analysis"]["preset"]
                seen_cfg["audio_track"] = cfg["analysis"]["audio_track"]
                return {
                    "meta": {"duration": 100.0},
                    "clips": [
                        {"start": 8.0, "end": 22.0, "score": 0.9, "name": "Hit"},
                    ],
                }

            buf = io.StringIO()
            with (
                mock.patch.object(evaluate_mod, "probe", return_value={"duration": 100.0}),
                mock.patch.object(evaluate_mod, "detect", side_effect=fake_detect),
                mock.patch("sys.stdout", buf),
            ):
                evaluate_mod.main(
                    [
                        str(vod),
                        str(good_gt),
                        "--k",
                        "5",
                        "--preset",
                        "funny_moments",
                        "--audio-track",
                        "2",
                        "--details",
                    ]
                )
            self.assertEqual(seen_cfg, {"preset": "funny_moments", "audio_track": 2})
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload["preset"], "funny_moments")
            self.assertEqual(payload["audio_track"], 2)
            self.assertEqual(len(payload["results"][0]["matched"]), 1)
            self.assertEqual(len(payload["results"][0]["missed"]), 1)
            self.assertEqual(match_details([{"start": 8, "end": 22}], [(10, 20)], 1)["hits"], 1)


if __name__ == "__main__":
    unittest.main()
