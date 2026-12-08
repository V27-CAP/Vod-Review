from __future__ import annotations

import copy
import logging
import os
import re
import socket
import subprocess
import sys
import threading
import urllib.request
import webbrowser
from pathlib import Path
from typing import Literal

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .core import CACHE, PRESETS, ROOT, apply_preset, config, identity, key, read, save
from .detector import detect
from .media import ffmpeg, probe, select_audio_track
from .transcript import review_snippet, save_review

WEB = Path(__file__).parent / "web"
_SPEECH_LANG_RE = re.compile(r"^(?:auto|[a-z]{2,3})$")


class Analyze(BaseModel):
    path: str
    chat: str = ""
    preset: Literal["short_clips", "funny_moments", "best_moments"] = "short_clips"
    output_language: Literal["en", "pt"] = "en"
    speech_language: str = "auto"
    fast_transcription: bool = False
    transcription: bool = True
    audio: bool = True
    visual: bool = False
    facecam: bool = False
    facecam_roi: dict | None = None
    audio_track: int = Field(default=-1, ge=-1)
    voice_isolation: bool = True
    judge: bool = False
    ai: dict | None = None
    top_n: int | None = Field(default=None, ge=1, le=250)
    min_seconds: int | None = Field(default=None, ge=1, le=900)
    max_seconds: int | None = Field(default=None, ge=1, le=900)


class ProbeRequest(BaseModel):
    path: str


class Edit(BaseModel):
    project: str
    run: str
    name: str = Field(min_length=1, max_length=160)
    start: float
    end: float
    status: Literal["approved", "pending", "rejected"]
    category: str | None = None
    context_note: str | None = None
    description: str | None = None
    hashtags: list[str] | str | None = None


class Export(BaseModel):
    project: str
    run: str
    formats: list[Literal["xml", "csv", "json", "mp4", "posts"]]
    vertical: bool = False


def _clean_path_str(raw: str) -> str:
    return (raw or "").strip().strip('"').strip()


def _coerce_bool(value) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "on"}
    if isinstance(value, (int, float)):
        return bool(value)
    raise ValueError("Invalid boolean value")


def _safe_review_path(cache_root: Path, ref: dict) -> Path:
    if not isinstance(ref, dict):
        raise ValueError("Invalid project reference")
    proj = ref.get("project")
    run = ref.get("run")
    if not isinstance(proj, str) or not isinstance(run, str) or not proj or not run:
        raise ValueError("Invalid project reference")
    if (
        any(ch in proj or ch in run for ch in ("/", "\\", "\x00"))
        or proj in {".", ".."}
        or run in {".", ".."}
    ):
        raise ValueError("Invalid project reference")
    base = cache_root.resolve()
    candidate = (base / proj / f"review-{run}.json").resolve()
    if not candidate.is_relative_to(base) or candidate.parent.parent != base:
        raise ValueError("Review path escapes cache directory")
    return candidate


class Desk:
    def __init__(self, cfg_path: Path):
        self.cfg_path = cfg_path
        self.lock = threading.RLock()
        self._media_locks_guard = threading.Lock()
        self._media_locks: dict[str, threading.Lock] = {}
        self.project = None
        self.job = {"busy": False, "steps": {}, "error": "", "result": ""}
        self.cancelled = False
        self.current = CACHE / "last.json"
        if self.current.exists():
            try:
                p = read(self.current)
                review_file = self.file(p)
                if review_file.is_file():
                    loaded = read(review_file)
                    if (
                        isinstance(loaded, dict)
                        and isinstance(loaded.get("project"), str)
                        and isinstance(loaded.get("run"), str)
                        and isinstance(loaded.get("clips"), list)
                        and isinstance(loaded.get("meta"), dict)
                    ):
                        self.project = loaded
            except (OSError, ValueError, KeyError, TypeError) as exc:
                logging.getLogger("vodcut").warning("Ignoring invalid cached project state: %s", exc)
                self.project = None

    @staticmethod
    def file(p: dict) -> Path:
        return _safe_review_path(CACHE, p)

    def media_lock(self, key_str: str) -> threading.Lock:
        with self._media_locks_guard:
            lock = self._media_locks.get(key_str)
            if lock is None:
                lock = threading.Lock()
                self._media_locks[key_str] = lock
            return lock

    def persist(self) -> None:
        self.project = save_review(self.file(self.project), self.project)
        save(self.current, {k: self.project[k] for k in ("project", "run")})

    def begin(self, work) -> None:
        with self.lock:
            if self.job["busy"]:
                raise HTTPException(409, "A job is already running")
            self.job = {"busy": True, "steps": {}, "error": "", "result": ""}
            self.cancelled = False

        def worker():
            try:
                work()
            except Exception as exc:
                logging.exception("Job stopped")
                with self.lock:
                    self.job["error"] = str(exc)
            finally:
                with self.lock:
                    self.job["busy"] = False

        threading.Thread(target=worker, daemon=True).start()

    def progress(self, stage: str, part: float) -> None:
        with self.lock:
            if self.cancelled:
                raise ValueError("Cancelled / Cancelado")
            if stage not in self.job["steps"]:
                logging.getLogger("vodcut").info("Starting %s", stage)
            self.job["steps"][stage] = part

    def build_analyze_config(self, form: Analyze) -> tuple[Path, Path | None, dict]:
        video_str = _clean_path_str(form.path)
        if not video_str:
            raise HTTPException(422, "Video file path is required")
        chat_str = _clean_path_str(form.chat)
        if not any((form.audio, form.transcription, form.visual, form.facecam, bool(chat_str))):
            raise HTTPException(
                422,
                "Enable at least one detection signal or provide a chat log / Ative ao menos um sinal ou informe o chat",
            )
        speech_lang = (form.speech_language or "auto").strip().lower()
        if not _SPEECH_LANG_RE.match(speech_lang):
            raise HTTPException(422, "Invalid speech language")

        cfg = config(self.cfg_path)
        apply_preset(cfg, form.preset)
        cfg["analysis"]["output_language"] = form.output_language
        cfg["analysis"]["language"] = speech_lang
        cfg["analysis"]["fast_transcription"] = bool(form.fast_transcription)
        if form.fast_transcription:
            cfg["analysis"]["beam_size"] = 1
        cfg["analysis"].update(
            {
                k: getattr(form, k)
                for k in (
                    "transcription",
                    "audio",
                    "visual",
                    "facecam",
                    "facecam_roi",
                    "audio_track",
                    "voice_isolation",
                    "judge",
                )
            }
        )
        if form.ai is not None:
            if not isinstance(form.ai, dict):
                raise HTTPException(422, "Invalid AI settings")
            for k in ("provider", "endpoint", "model", "api_key"):
                if k in form.ai and form.ai[k] is not None:
                    val = form.ai[k]
                    if isinstance(val, (dict, list)):
                        raise HTTPException(422, f"Invalid AI setting: {k}")
                    text = str(val).strip()
                    if k == "provider":
                        if text:
                            cfg["judge"][k] = text.lower()
                    elif k == "api_key":
                        if text:
                            cfg["judge"][k] = text
                    else:
                        if text:
                            cfg["judge"][k] = text
            if "vision" in form.ai and form.ai["vision"] is not None:
                try:
                    cfg["judge"]["vision"] = _coerce_bool(form.ai["vision"])
                except ValueError:
                    raise HTTPException(422, "Invalid AI setting: vision")
        for k in ("top_n", "min_seconds", "max_seconds"):
            val = getattr(form, k)
            if val is not None:
                cfg["clips"][k] = val
        if cfg["clips"]["min_seconds"] > cfg["clips"]["max_seconds"]:
            raise HTTPException(422, "Invalid clip duration")
        return Path(video_str), Path(chat_str) if chat_str else None, cfg

    def analyze(self, form: Analyze, prepared: tuple[Path, Path | None, dict] | None = None) -> None:
        video_path, chat_path, cfg = prepared if prepared is not None else self.build_analyze_config(form)
        p = detect(video_path, cfg, chat_path, self.progress)
        with self.lock:
            old = self.file(p)
            if old.exists():
                try:
                    edits = {c["id"]: c for c in read(old)["clips"]}
                except (OSError, ValueError, KeyError, TypeError):
                    edits = {}
                for c in p["clips"]:
                    previous = edits.get(c["id"])
                    if previous:
                        for k in (
                            "name",
                            "start",
                            "end",
                            "status",
                            "transcript",
                            "category",
                            "categories",
                            "context_note",
                            "description",
                            "hashtags",
                        ):
                            if k in previous:
                                c[k] = previous[k]
            self.project = p
            self.persist()

    def require(self) -> dict:
        if not self.project:
            raise HTTPException(404, "No active VOD")
        return self.project

    def clip(self, cid: str) -> dict:
        for c in self.require()["clips"]:
            if c["id"] == cid:
                return c
        raise HTTPException(404, "Clip not found")


def create_app(cfg_path: Path = ROOT / "config.toml") -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"])
    desk = Desk(cfg_path)

    @app.middleware("http")
    async def local_api(request: Request, call_next):
        if request.method not in {"HEAD", "GET"} and request.headers.get("x-vodcut") != "local":
            return JSONResponse({"detail": "Local app request required"}, status_code=403)
        return await call_next(request)

    @app.get("/api/product")
    def product():
        return {"product": "VODCut Studio"}

    @app.get("/api/state")
    def state():
        with desk.lock:
            p = {k: v for k, v in desk.project.items() if k not in ("segments", "transcript_index")} if desk.project else None
            cfg = config(cfg_path)
            judge_defaults = {
                k: v for k, v in cfg.get("judge", {}).items() if k != "api_key"
            }
            presets_summary = {
                name: {
                    "top_n": spec["clips"]["top_n"],
                    "min_seconds": spec["clips"]["min_seconds"],
                    "max_seconds": spec["clips"]["max_seconds"],
                }
                for name, spec in PRESETS.items()
            }
            return copy.deepcopy(
                dict(
                    job=desk.job,
                    project=p,
                    defaults=cfg["analysis"] | cfg["clips"],
                    judge=judge_defaults,
                    presets=presets_summary,
                )
            )

    @app.post("/api/probe")
    def probe_video(form: ProbeRequest):
        raw = _clean_path_str(form.path)
        if not raw:
            raise HTTPException(422, "Video file path is required")
        try:
            meta = probe(Path(raw), CACHE)
        except (ValueError, OSError, subprocess.CalledProcessError) as exc:
            raise HTTPException(400, str(exc) or "Could not probe video file")
        return dict(meta)

    @app.post("/api/pick/{kind}")
    def pick(kind: Literal["video", "chat"]):
        if sys.platform == "win32":
            from .winpicker import pick_file
            return {"path": pick_file(kind)}
        extensions = "*.mp4 *.mkv *.mov" if kind == "video" else "*.csv *.json"
        code = (
            "import json,tkinter as tk; from tkinter import filedialog; "
            "r=tk.Tk(); r.withdraw(); r.attributes('-topmost',True); "
            f"print(json.dumps(filedialog.askopenfilename(parent=r,filetypes=[('Files','{extensions}')])))"
        )
        run = subprocess.run([sys.executable, "-c", code], capture_output=True)
        if run.returncode:
            raise HTTPException(400, "Use the file path field / Use o campo de caminho do arquivo")
        import json

        return {"path": json.loads(run.stdout)}

    @app.post("/api/analyze")
    def analyze(form: Analyze):
        prepared = desk.build_analyze_config(form)
        desk.begin(lambda: desk.analyze(form, prepared))
        return {"started": True}

    @app.post("/api/cancel")
    def cancel():
        with desk.lock:
            desk.cancelled = True
        return {"ok": True}

    @app.post("/api/notice-dismiss")
    def notice_dismiss():
        with desk.lock:
            if not desk.job["busy"]:
                desk.job["error"] = ""
                desk.job["result"] = ""
        return {"ok": True}

    @app.post("/api/clip/{cid}")
    def edit(cid: str, form: Edit):
        from .classify import normalize_category, normalize_hashtags

        with desk.lock:
            p = desk.require()
            if desk.job["busy"] or form.project != p["project"] or form.run != p["run"]:
                raise HTTPException(409, "Refresh this project")
            c = desk.clip(cid)
            if (
                not 0 <= form.start <= c["peak"] < form.end <= p["meta"]["duration"] + 0.0001
                or not form.name.strip()
            ):
                raise HTTPException(
                    422, "Keep the peak inside the clip / Mantenha o pico dentro do corte"
                )
            updates = dict(
                name=form.name.strip(),
                start=form.start,
                end=form.end,
                status=form.status,
                transcript=review_snippet(desk.file(p), p, form.start, form.end),
            )
            if form.category is not None:
                cat = normalize_category(form.category)
                updates["category"] = cat
                cats = [cat] + [x for x in c.get("categories", []) if x != cat]
                updates["categories"] = cats
            if form.context_note is not None:
                updates["context_note"] = form.context_note.strip()
            if form.description is not None:
                updates["description"] = form.description.strip()
            if form.hashtags is not None:
                updates["hashtags"] = normalize_hashtags(
                    form.hashtags,
                    updates.get("category", c.get("category", "funny")),
                    lang=p["meta"].get("output_language", "pt"),
                )
            c.update(updates)
            desk.persist()
            return dict(c)

    @app.get("/api/media/{pid}/{cid}/{kind}")
    def media(pid: str, cid: str, kind: Literal["thumb", "preview"]):
        with desk.lock:
            p = desk.require()
            if p["project"] != pid:
                raise HTTPException(404, "Inactive project")
            c = dict(desk.clip(cid))
            meta = dict(p["meta"])
        root = (CACHE / pid).resolve()
        if not root.is_relative_to(CACHE.resolve()):
            raise HTTPException(404, "Inactive project")
        if kind == "thumb":
            thumb = (root / "thumbs" / c["thumbnail"]).resolve()
            if not thumb.is_relative_to(root) or not thumb.is_file():
                raise HTTPException(404, "Thumbnail not found")
            return FileResponse(thumb)
        selected_track = int(meta.get("selected_audio_track", -1))
        audio_map = "0:a:0?"
        if meta.get("audio") or meta.get("audio_tracks"):
            mapped, _, _ = select_audio_track(meta, selected_track)
            audio_map = f"{mapped}?"
        cache_key = (
            key(c["start"], c["end"])
            if selected_track < 0
            else key(c["start"], c["end"], audio_map)
        )
        target = root / "previews" / (cache_key + ".mp4")
        if not target.exists():
            with desk.media_lock(str(target)):
                if not target.exists():
                    try:
                        current_id = identity(Path(meta["path"]))
                    except (FileNotFoundError, OSError):
                        raise HTTPException(409, "Source video not found")
                    if current_id != pid:
                        raise HTTPException(409, "Source changed. Analyze the VOD again.")
                    ffmpeg(
                        [
                            "-ss",
                            c["start"],
                            "-i",
                            meta["path"],
                            "-t",
                            c["end"] - c["start"],
                            "-map",
                            f"0:{meta['video_index']}",
                            "-map",
                            audio_map,
                            "-vf",
                            "scale=-2:min(720\\,trunc(ih/2)*2)",
                            "-c:v",
                            "libx264",
                            "-preset",
                            "ultrafast",
                            "-pix_fmt",
                            "yuv420p",
                            "-c:a",
                            "aac",
                            "-aac_coder",
                            "fast",
                            "-movflags",
                            "+faststart",
                        ],
                        target,
                    )
        return FileResponse(target, media_type="video/mp4")

    @app.post("/api/export")
    def export(form: Export):
        from .export import deliver

        with desk.lock:
            p = desk.require()
            if form.project != p["project"] or form.run != p["run"]:
                raise HTTPException(409, "Refresh this project")
            if not form.formats or not any(c["status"] == "approved" for c in p["clips"]):
                raise HTTPException(422, "Select at least one approved clip and format")

            def work():
                dest = deliver(p, form.formats, form.vertical, desk.progress)
                with desk.lock:
                    desk.job["result"] = str(dest)

            desk.begin(work)
        return {"started": True}

    @app.post("/api/open-export")
    def open_export():
        with desk.lock:
            path = desk.job["result"]
        if not path or not Path(path).is_dir():
            raise HTTPException(404, "No export")
        if sys.platform == "win32":
            os.startfile(path)
        else:
            subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", path])
        return {"ok": True}

    app.mount("/", StaticFiles(directory=WEB, html=True), name="desk")
    return app


def serve(path: Path) -> None:
    import json

    port = int(os.environ.get("VODCUT_PORT", "8765"))
    url = f"http://127.0.0.1:{port}"
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        if sys.platform == "win32":
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            listener.bind(("127.0.0.1", port))
        except OSError as bind_error:
            try:
                opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
                with opener.open(url + "/api/product", timeout=2) as response:
                    running = json.load(response).get("product") == "VODCut Studio"
            except (OSError, ValueError):
                running = False
            if running:
                if not os.environ.get("VODCUT_NO_BROWSER"):
                    webbrowser.open(url)
                return
            raise RuntimeError(f"A porta local {port} está ocupada por outro programa.") from bind_error
        server = uvicorn.Server(uvicorn.Config(create_app(path), host="127.0.0.1", port=port))
        if not os.environ.get("VODCUT_NO_BROWSER"):
            threading.Timer(1.4, lambda: webbrowser.open(url)).start()
        print(url, flush=True)
        server.run(sockets=[listener])
