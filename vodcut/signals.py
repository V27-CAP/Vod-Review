from __future__ import annotations

import math
import re
import subprocess
import wave
from pathlib import Path

import numpy as np
from scipy.ndimage import maximum_filter1d, median_filter

from .core import Progress, cache, key
from .reactions import comedy_response


def audio_chunk(path: Path, cfg: dict) -> dict:
    """Use 25 ms frames, then retain only two measurements per second."""
    sr = cfg["sample_rate"]

    result = {"db": [], "vocal": []}
    with wave.open(str(path), "rb") as stream:
        while data := stream.readframes(10 * sr):
            pcm = np.frombuffer(data, "<i2")
            count = math.ceil(len(pcm) / sr)
            if len(pcm) < count * sr:
                pcm = np.pad(pcm, (0, count * sr - len(pcm)))
            frames = pcm.reshape(count, 40, sr // 40)
            # Count sign changes before reusing the float buffer for squared amplitude.
            negative = frames < 0
            crossings = np.count_nonzero(negative[:, :, 1:] != negative[:, :, :-1], axis=(1, 2))
            squared = frames.astype(np.float32)
            squared *= 1 / 32768
            np.square(squared, out=squared)
            levels = np.sqrt(np.mean(squared, axis=2))
            db = 20 * np.log10(np.maximum(0.000056, np.sqrt(np.mean(levels**2, axis=1))))
            brightness = crossings / sr
            above = levels > np.median(levels, axis=1, keepdims=True)
            pulses = np.count_nonzero(above[:, 1:] & ~above[:, :-1], axis=1)
            voice = np.minimum(1, brightness * cfg["vocal_zcr_scale"]) * np.clip(
                (db - cfg["vocal_floor_db"]) / cfg["vocal_range_db"], 0, 1
            )
            strength = np.maximum(pulses / cfg["vocal_pulses"], levels.max(axis=1) * cfg["vocal_peak_scale"])
            result["vocal"].extend((voice * np.minimum(1, strength)).tolist())
            result["db"].extend(db.tolist())
    return result


def audio_features(
    waves: list, n: int, root: Path, cfg: dict, progress: Progress
) -> tuple[dict, list, list]:
    db = np.full(n, -85.0)
    vocal = np.zeros(n)
    for i, (start, wav) in enumerate(waves):
        progress("audio", i / len(waves))
        result = cache(
            root
            / ("acoustics-" + key("v3", {k: v for k, v in cfg.items() if k.startswith("vocal_")}))
            / wav.parent.name
            / (wav.stem + ".json"),
            lambda: audio_chunk(wav, cfg),
        )
        count = min(len(result["db"]), n - start)
        for values, name in ((db, "db"), (vocal, "vocal")):
            values[start : start + count] = result[name][:count]
    voice = db >= cfg["silence_db"]
    voiced = db[voice]
    ref_floor = (float(np.percentile(voiced, 10)) - 3.0) if voiced.size else (cfg["silence_db"] - 6.0)
    floor = min(-25.0, max(cfg["silence_db"] - 6.0, ref_floor))
    clamped = np.maximum(db, floor)
    onset = np.maximum(0, np.diff(clamped, prepend=clamped[0])) if clamped.size else np.zeros_like(clamped)
    local = median_filter(clamped, size=int(cfg["baseline_seconds"]), mode="nearest") if clamped.size else clamped
    loud = np.maximum(clamped - local, 0)
    starts = np.flatnonzero(voice & ~np.r_[False, voice[:-1]]).tolist() if n else []
    ends = np.flatnonzero(~voice & np.r_[False, voice[:-1]]).tolist() if n else []
    progress("audio", 1)
    return {"loudness": loud, "change": onset, "vocal": vocal}, starts, ends


def visual_features(
    meta: dict, step: int, progress: Progress, baseline_seconds: int = 45
) -> list:
    step = max(1, int(step))
    n = math.ceil(meta["duration"])

    def _run(extra_args: list[str]) -> tuple[np.ndarray, int]:
        cmd = [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            *extra_args,
            "-i",
            meta["path"],
            "-map",
            f"0:{meta['video_index']}",
            "-vf",
            f"fps=1/{step},scale=64:36,format=gray",
            "-f",
            "rawvideo",
            "-",
        ]
        vals = np.zeros(n)
        frames = 0
        with subprocess.Popen(cmd, stdout=subprocess.PIPE) as proc:
            prev = None
            i = 0
            while True:
                frame = proc.stdout.read(64 * 36)
                if len(frame) < 64 * 36:
                    break
                frames += 1
                arr = np.frombuffer(frame, np.uint8).astype(float)
                if prev is not None and arr.size == prev.size:
                    vals[max(0, i - step) : i] = np.mean(np.abs(arr - prev))
                prev = arr
                i += step
                progress("visual", min(1, i / max(1, n)))
            if proc.wait():
                raise ValueError("FFmpeg visual analysis failed")
        return vals, frames

    if step >= 2:
        try:
            values, frames = _run(["-skip_frame", "nokey"])
        except ValueError:
            frames = 0
            values = np.zeros(n)
        if frames == 0 or (frames < 2 and n > step):
            values, _ = _run([])
    else:
        values, _ = _run([])

    if values.size:
        win = max(3, int(baseline_seconds))
        local = median_filter(values, size=win, mode="nearest")
        values = np.maximum(values - local, 0.0)
    return values.tolist()


def facecam_features(meta: dict, roi: dict, step: int, cfg: dict, progress: Progress) -> list:
    """Measure facial movement and expression shifts inside a selected facecam region."""
    from .media import facecam_crop_expr, normalize_facecam

    box = normalize_facecam(roi)
    if not box:
        raise ValueError("Invalid facecam region")
    step = max(1, int(step))
    crop = facecam_crop_expr(meta, box)
    cmd = [
        "ffmpeg",
        "-nostdin",
        "-v",
        "error",
        "-i",
        meta["path"],
        "-map",
        f"0:{meta['video_index']}",
        "-vf",
        f"{crop},fps=1/{step},scale=64:64,format=gray",
        "-f",
        "rawvideo",
        "-",
    ]
    n = math.ceil(meta["duration"])
    motion = np.zeros(n)
    deviation = np.zeros(n)
    gradient = np.zeros(n)

    yy, xx = np.mgrid[0:64, 0:64]
    center_weight = np.exp(-(((yy - 30.0) ** 2) / (2 * 18.0**2) + ((xx - 32.0) ** 2) / (2 * 18.0**2)))
    center_weight /= np.mean(center_weight)

    with subprocess.Popen(cmd, stdout=subprocess.PIPE) as proc:
        prev = None
        neutral = None
        i = 0
        while True:
            frame = proc.stdout.read(64 * 64)
            if not frame:
                break
            if len(frame) < 64 * 64:
                break
            arr = np.frombuffer(frame, np.uint8).astype(np.float32).reshape(64, 64)
            # Normalize per-frame brightness lightly so game screen glare doesn't dominate facecam.
            mean = float(np.mean(arr))
            std = float(np.std(arr)) + 1.0
            norm = (arr - mean) / std

            if prev is not None:
                m = float(np.mean(np.abs(norm - prev) * center_weight))
                motion[max(0, i - step) : i] = m
            if neutral is None:
                neutral = norm.copy()
            else:
                # Upper face (eyes/brows) + lower face (mouth/jaw) expression deviation from neutral.
                eyes = np.abs(norm[12:34, 10:54] - neutral[12:34, 10:54])
                mouth = np.abs(norm[34:56, 14:50] - neutral[34:56, 14:50])
                dev = 0.45 * float(np.mean(eyes)) + 0.55 * float(np.mean(mouth))
                deviation[i : i + step] = dev
                neutral = 0.92 * neutral + 0.08 * norm

            # Spatial edge/gradient energy in mouth & eye zones spikes on smiles, laughs, gasps.
            gy = np.abs(np.diff(norm[12:56, 10:54], axis=0))
            gx = np.abs(np.diff(norm[12:56, 10:54], axis=1))
            gradient[i : i + step] = 0.5 * (float(np.mean(gy)) + float(np.mean(gx)))

            prev = norm
            i += step
            progress("facecam", min(1, i / max(1, n)))
        if proc.wait():
            raise ValueError("FFmpeg facecam analysis failed")

    baseline = max(3, int(cfg.get("baseline_seconds", 45)))
    grad_excess = np.maximum(0.0, gradient - median_filter(gradient, size=baseline, mode="nearest"))
    dev_excess = np.maximum(0.0, deviation - median_filter(deviation, size=baseline, mode="nearest"))

    def unit_scale(x: np.ndarray) -> np.ndarray:
        peak = float(np.percentile(x, 98)) if x.size else 0.0
        if peak <= 1e-6:
            peak = float(np.max(x)) if x.size else 0.0
        return np.clip(x / peak, 0.0, 1.0) if peak > 1e-6 else np.zeros_like(x)

    combined = 0.40 * unit_scale(motion) + 0.35 * unit_scale(dev_excess) + 0.25 * unit_scale(grad_excess)
    return combined.tolist()


def speech_features(segments: list, n: int, cfg: dict) -> np.ndarray:
    values = np.zeros(n)
    if n <= 0:
        return values
    pattern = re.compile(cfg["reaction_pattern"], re.IGNORECASE)
    for i, s in enumerate(segments):
        text = s["text"]
        start = s.get("start", s["end"])
        prior = []
        for j in range(i - 1, max(-1, i - 4), -1):
            gap = start - segments[j]["end"]
            if -1.0 <= gap <= 12:
                prior.append(segments[j]["text"])
            elif gap > 12:
                break
        previous = " ".join(reversed(prior))
        hits = len(pattern.findall(text))
        if comedy_response(text, previous):
            hits = max(hits, cfg["reaction_hits"])
        if not hits:
            continue
        score = min(1.0, hits / cfg["reaction_hits"])
        a = min(n - 1, max(0, int(s.get("start", s["end"]))))
        b = min(n, max(a + 1, math.ceil(float(s["end"]))))
        values[a:b] = np.maximum(values[a:b], score)
    return maximum_filter1d(values, size=3)
