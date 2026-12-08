"""Build a chronological edit around the strongest eligible moments of a VOD."""
from __future__ import annotations

import math
import re
import tempfile
from pathlib import Path

from .media import ffmpeg, select_audio_track


def plan(clips, duration, minutes, fps):
    if type(minutes) is not int or minutes < 1:
        raise ValueError("Informe a duração em minutos inteiros. / Enter a positive whole number of minutes.")
    total = max(1, math.ceil(duration * fps))
    budget = min(total, round(minutes * 60 * fps))
    blocked = sorted((max(0, math.floor(c["start"] * fps)), min(total, math.ceil(c["end"] * fps)))
                     for c in clips if c.get("status") == "rejected")
    available = []
    cursor = 0
    for a, b in blocked + [(total, total)]:
        if cursor < a:
            available.append((cursor, a))
        cursor = max(cursor, b)

    # Give each peak its own non-overlapping piece of the source timeline.
    peaks = {}
    for c in clips:
        if c.get("status") != "rejected" and 0 <= c["peak"] < duration:
            peak = min(total - 1, max(0, math.floor(c["peak"] * fps)))
            if peak not in peaks or c["score"] > peaks[peak]["score"]:
                peaks[peak] = c
    scenes = []
    for left, right in available:
        anchors = sorted(p for p in peaks if left <= p < right)
        for i, peak in enumerate(anchors):
            stop = (peak + anchors[i + 1] + 1) // 2 if i + 1 < len(anchors) else right
            scenes.append(dict(clip=peaks[peak], peak=peak, left=left, right=stop, length=0))
            left = stop

    if not scenes:
        raise ValueError("Nenhum destaque disponível para a compilação. / No eligible highlights for the compilation.")
    ranked = sorted(scenes, key=lambda s: -s["clip"]["score"])
    # Select by score, counting fractional frames cumulatively: an NTSC
    # minute is not a whole number of frames.
    selected = []
    nominal_frames = 0.0
    for scene in ranked:
        selected.append(scene)
        nominal_frames += min(scene["right"] - scene["left"], 60 * fps)
        if round(nominal_frames) >= budget:
            break

    # Share the context across the chosen moments. Fill short source ranges
    # first, then redistribute their unused share among the remaining scenes.
    by_capacity = sorted(selected, key=lambda s: s["right"] - s["left"])
    for i, scene in enumerate(by_capacity):
        remaining = len(by_capacity) - i
        share, extra = divmod(budget, remaining)
        capacity = scene["right"] - scene["left"]
        if capacity <= share:
            scene["length"] = capacity
            budget -= capacity
        else:
            for rank, item in enumerate(sorted(by_capacity[i:], key=lambda s: -s["clip"]["score"])):
                item["length"] = share + int(rank < extra)
            break

    edit = []
    for s in scenes:
        length = s["length"]
        if length:
            start = max(s["left"], min(s["right"] - length, s["peak"] - min(length-1, round(length * 0.55))))
            end = start + length
            edit.append(dict(s["clip"], start=start/fps, end=min(duration, end/fps),
                             source_in_frame=start, source_out_frame=end))
    return edit


def stamp(seconds):
    ms = max(0, round(seconds * 1000))
    return f"{ms//3600000:02d}:{ms//60000%60:02d}:{ms//1000%60:02d}.{ms%1000:03d}"


def title(clip):
    name = " ".join(clip["name"].split())
    if not name or re.fullmatch(r"Highlight \d+", name, re.I):
        words = clip.get("transcript", "").split()
        if words:
            return " ".join(words[:10]) + ("…" if len(words) > 10 else "")
    return name or "Highlight"


def clip_frames(clip, fps):
    if "source_out_frame" in clip:
        return clip["source_out_frame"] - clip["source_in_frame"]
    return max(1, round(clip["end"] * fps) - round(clip["start"] * fps))


def marker_sheet(clips, lang, compilation=False, fps=None):
    en = lang == "en"
    heading = ("Compilation" if en else "Compilação") if compilation else "Shorts"
    lines = [heading, ""]
    offset = 0
    for i, c in enumerate(clips, 1):
        unit = ("Chapter" if en else "Capítulo") if compilation else "Short"
        lines.append(f"{unit} {i:02d} — {title(c)}")
        local = offset if compilation else 0
        for key, label in (("start", "Start" if en else "Início"), ("peak", "Peak" if en else "Pico"),
                           ("end", "End" if en else "Fim")):
            pos = c[key] - c["start"]
            if compilation and fps is not None:
                length = clip_frames(c, fps)
                frame = min(length - 1, max(0, round(c[key] * fps) - round(c["start"] * fps)))
                pos = (length if key == "end" else frame) / fps
            lines.append(f"  {label:<7} {stamp(local + pos)}   ·   VOD {stamp(c[key])}")
        lines.append("")
        offset += clip_frames(c, fps) / fps if compilation and fps is not None else c["end"] - c["start"]
    return "\n".join(lines) + "\n"


def chapters_file(path, chapters):
    lines = [";FFMETADATA1"]
    for start, end, name in chapters:
        a, b = round(start * 1000), round(end * 1000)
        if b <= a:
            continue
        safe = re.sub(r"([\\=;#])", r"\\\1", " ".join(name.split()))
        lines.extend(("[CHAPTER]", "TIMEBASE=1/1000", f"START={a}", f"END={b}", f"title={safe}"))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def render_movie(folder, meta, edit, fps, progress):
    audio = bool(meta.get("audio_tracks") or meta.get("channels"))
    audio_map = select_audio_track(meta, int(meta.get("selected_audio_track", -1)))[0]
    chapters = []
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        tmp = Path(tmp)
        manifest = []
        cursor = 0
        for i, clip in enumerate(edit):
            progress("render", i / (len(edit) + 1))
            frames = clip_frames(clip, fps)
            length = frames / fps
            # Encode video once. Joining PCM first avoids AAC padding at every cut.
            name = f"part-{i}.mkv"
            args = ["-ss", clip["start"], "-i", meta["path"], "-t", f"{length:.9f}",
                    "-map", f"0:{meta['video_index']}", "-vf",
                    f"fps={fps:.10f},pad=ceil(iw/2)*2:ceil(ih/2)*2,tpad=stop_mode=clone:stop_duration=1",
                    "-c:v", "libx264", "-crf", 18, "-preset", "veryfast", "-pix_fmt", "yuv420p"]
            if audio:
                args.extend(["-map", audio_map, "-af", "apad", "-c:a", "pcm_s16le"])
            ffmpeg(args, tmp/name)
            manifest.extend((f"file {name}", f"duration {length:.9f}"))
            chapters.append((cursor/fps, (cursor+frames)/fps, title(clip)))
            cursor += frames
        listing, metadata = tmp/"parts.ffconcat", tmp/"chapters.txt"
        listing.write_text("\n".join(manifest) + "\n", encoding="utf-8")
        chapters_file(metadata, chapters)
        progress("render", len(edit) / (len(edit) + 1))
        ffmpeg(["-f", "concat", "-safe", 1, "-i", listing, "-f", "ffmetadata", "-i", metadata,
                "-map", "0:v:0", "-map", "0:a:0?", "-map_chapters", 1, "-c:v", "copy",
                "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart"], folder/"compilation.mp4")
    progress("render", 1)
