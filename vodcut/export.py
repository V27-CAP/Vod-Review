from __future__ import annotations

import csv
import os
import re
import shutil
import tempfile
import uuid
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from fractions import Fraction
from pathlib import Path
from typing import Any

from . import compilation
from .core import CACHE, Progress, identity, save
from .media import ffmpeg, select_audio_track


def tag(parent: ET.Element, name: str, value=None, **attrs: str) -> ET.Element:
    element = ET.SubElement(parent, name, attrs)
    if value is not None:
        element.text = str(value)
    return element


def rate(parent: ET.Element, base: int, ntsc: bool) -> None:
    node = tag(parent, "rate")
    tag(node, "timebase", base)
    tag(node, "ntsc", str(ntsc).upper())


def exchange_rate(fps: str) -> tuple[int, bool, float]:
    actual = float(Fraction(fps))
    base = max(1, round(actual))
    ntsc = abs(actual - base * 1000 / 1001) < abs(actual - base)
    effective = base * 1000 / 1001 if ntsc else base
    return base, ntsc, effective


def timecode(parent: ET.Element, m: dict, base: int, ntsc: bool, source: bool) -> None:
    code = m.get("timecode", "") if source else ""
    if not re.fullmatch(r"\d\d:\d\d:\d\d[:;]\d\d", code):
        code = "00:00:00:00"
    h, minute, s, fr = map(int, re.split("[:;]", code))
    minutes = h * 60 + minute
    drop = ";" in code and ntsc and base in (30, 60)
    frame = ((minutes * 60 + s) * base + fr) - (
        round(base * 0.066667) * (minutes - minutes // 10) if drop else 0
    )
    tc = tag(parent, "timecode")
    rate(tc, base, ntsc)
    tag(tc, "string", code)
    tag(tc, "frame", frame)
    tag(tc, "displayformat", "DF" if drop else "NDF")


def video_format(parent: ET.Element, m: dict, base: int, ntsc: bool, vertical: bool) -> None:
    sample = tag(parent, "samplecharacteristics")
    rate(sample, base, ntsc)
    tag(sample, "width", 1080 if vertical else m["width"])
    tag(sample, "height", 1920 if vertical else m["height"])
    sar = m.get("sar", "1:1")
    pixels = {
        "1:1": "square",
        "8:9": "NTSC-601",
        "32:27": "NTSC-601 (16:9)",
        "16:15": "PAL-601",
        "64:45": "PAL-601 (16:9)",
    }
    tag(sample, "pixelaspectratio", "square" if vertical else pixels.get(sar, "square"))
    tag(
        sample,
        "fielddominance",
        {"tt": "upper", "tb": "upper", "bb": "lower", "bt": "lower"}.get(m.get("field"), "none"),
    )


def _marker_comment(c: dict, lang: str) -> str:
    from .classify import category_label

    parts: list[str] = []
    if c.get("category"):
        parts.append(category_label(c["category"], lang))
    score = c.get("score")
    if isinstance(score, (int, float)) and not isinstance(score, bool):
        parts.append(f"Score {score:.2f}")
    detail = ""
    reason = c.get("reason")
    if isinstance(reason, dict):
        detail = (reason.get(lang) or reason.get("en") or reason.get("pt") or "").strip()
    elif isinstance(reason, str):
        detail = reason.strip()
    if not detail:
        detail = (c.get("context_note") or "").strip()
    if detail:
        detail = re.sub(r"\s+", " ", detail)
        if len(detail) > 160:
            detail = detail[:157].rstrip() + "..."
        parts.append(detail)
    return " | ".join(parts) if parts else "Highlight peak"


def xml_document(m: dict, clips: list, vertical: bool) -> ET.Element:
    path = Path(m["path"]).resolve()
    base, ntsc, fps = exchange_rate(m["fps"])
    duration = max(1, round(m["duration"] * fps), max((c.get("source_out_frame", 0) for c in clips), default=0))
    lang = "en" if m.get("output_language") == "en" else "pt"
    root = ET.Element("xmeml", version="4")
    seq = tag(root, "sequence", id="sequence-1")
    tag(seq, "name", m.get("sequence_name") or path.stem + " — VODCut")
    total = tag(seq, "duration")
    rate(seq, base, ntsc)
    timecode(seq, m, base, ntsc, False)
    media = tag(seq, "media")
    video = tag(media, "video")
    video_format(tag(video, "format"), m, base, ntsc, vertical)
    tracks = [tag(video, "track")]
    audio_tracks = m.get("audio_tracks") or []
    selected = int(m.get("selected_audio_track", -1))
    if not 0 <= selected < len(audio_tracks):
        selected = 0
    channel_counts = [int(track.get("channels") or m["channels"] or 2) for track in audio_tracks]
    channels = channel_counts[selected] if channel_counts else m["channels"]
    first_channel = sum(channel_counts[:selected])
    source_channels = sum(channel_counts) if channel_counts else channels
    if channels:
        audio_rate = (audio_tracks[selected].get("sample_rate") if audio_tracks else None) or m["audio_rate"]
        audio = tag(media, "audio")
        tag(audio, "numOutputChannels", max(2, channels))
        sample = tag(tag(audio, "format"), "samplecharacteristics")
        tag(sample, "depth", 16)
        tag(sample, "samplerate", audio_rate)
        tracks.extend(tag(audio, "track") for _ in range(channels))
    cursor = 0
    for i, c in enumerate(clips, 1):
        a = min(duration - 1, max(0, c.get("source_in_frame", round(c["start"] * fps))))
        b = min(duration, max(a + 1, c.get("source_out_frame", round(c["end"] * fps))))
        length = b - a
        ids = [f"clip-{i}-{j}" for j in range(len(tracks))]
        for j, track in enumerate(tracks):
            item = tag(track, "clipitem", id=ids[j])
            tag(item, "name", c["name"])
            tag(item, "enabled", "TRUE")
            tag(item, "duration", duration)
            rate(item, base, ntsc)
            for name, val in (("start", cursor), ("end", cursor + length), ("in", a), ("out", b)):
                tag(item, name, val)
            file = tag(item, "file", id="source-1")
            if i == 1 and j == 0:
                tag(file, "name", path.name)
                tag(file, "pathurl", path.as_uri())
                rate(file, base, ntsc)
                tag(file, "duration", duration)
                timecode(file, m, base, ntsc, True)
                fmedia = tag(file, "media")
                video_format(tag(fmedia, "video"), m, base, ntsc, False)
                if channels:
                    fa = tag(fmedia, "audio")
                    fs = tag(fa, "samplecharacteristics")
                    tag(fs, "depth", 16)
                    tag(fs, "samplerate", m["audio_rate"])
                    tag(fa, "channelcount", source_channels)
            if j:
                st = tag(item, "sourcetrack")
                tag(st, "mediatype", "audio")
                tag(st, "trackindex", first_channel + j)
            for k, linked in enumerate(ids):
                link = tag(item, "link")
                tag(link, "linkclipref", linked)
                tag(link, "mediatype", "audio" if k else "video")
                tag(link, "trackindex", max(1, k))
                tag(link, "clipindex", i)
        marker = tag(seq, "marker")
        kind = m.get("marker_kind", "Short")
        tag(marker, "name", f"{kind} {i:02d} — {compilation.title(c)}")
        source_range = f"VOD {compilation.stamp(c['start'])} – {compilation.stamp(c['end'])}"
        tag(marker, "comment", source_range + " | " + _marker_comment(c, lang))
        tag(marker, "in", cursor + min(length - 1, max(0, round(c["peak"] * fps) - a)))
        tag(marker, "out", -1)
        cursor += length
    total.text = str(cursor)
    return root


def validate_xml(path: Path) -> None:
    root = ET.parse(path).getroot()
    seq = root.find("sequence")
    if root.tag != "xmeml" or root.get("version") != "4" or seq is None:
        raise ValueError("Invalid FCP 7 document")
    items = seq.findall(".//clipitem")
    ids = {x.get("id") for x in items}
    if (
        len(ids) != len(items)
        or not items
        or not seq.findtext(".//file/pathurl", "").startswith("file:")
    ):
        raise ValueError("Invalid media references")
    for track in seq.findall("./media/*/track"):
        cursor = 0
        for item in track.findall("clipitem"):
            a, b, start, end, duration = (
                int(item.findtext(k)) for k in ("in", "out", "start", "end", "duration")
            )
            if not (0 <= a < b <= duration and start == cursor and end - start == b - a):
                raise ValueError("Invalid source or sequence frame range")
            if any(link.text not in ids for link in item.findall("./link/linkclipref")):
                raise ValueError("Broken clip link")
            cursor = end
        if cursor != int(seq.findtext("duration")):
            raise ValueError("Sequence duration mismatch")
    markers = seq.findall("marker")
    video = seq.findall("./media/video/track/clipitem")
    if len(markers) != len(video) or any(
        not int(c.findtext("start")) <= int(m.findtext("in")) < int(c.findtext("end"))
        for c, m in zip(video, markers)
    ):
        raise ValueError("Invalid peak markers")


def write_xml(path: Path, meta: dict, clips: list, vertical: bool) -> None:
    root = xml_document(meta, clips, vertical)
    ET.indent(root)
    path.write_bytes(
        b'<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE xmeml>\n'
        + ET.tostring(root, encoding="utf-8")
    )
    validate_xml(path)


def _clock(seconds: float) -> str:
    total = max(0, int(round(seconds)))
    return f"{total // 3600:02d}:{(total // 60) % 60:02d}:{total % 60:02d}"


def _chapter_time(seconds: float, use_hours: bool = False) -> str:
    total = max(0, int(round(seconds)))
    if use_hours or total >= 3600:
        return f"{total // 3600:02d}:{(total // 60) % 60:02d}:{total % 60:02d}"
    return f"{total // 60:02d}:{total % 60:02d}"


def _csv_safe(value: Any) -> Any:
    if not isinstance(value, str):
        return value
    stripped = value.lstrip(" \t\r\n")
    if stripped and stripped[0] in ("=", "+", "-", "@"):
        return "'" + value
    return value


def build_posts_text(clips: list, lang: str = "pt") -> str:
    from .classify import category_label, format_post

    if not clips:
        return ""
    total_duration = sum(max(0.0, float(c["end"]) - float(c["start"])) for c in clips)
    use_hours = total_duration >= 3600
    chapter_lines = ["=== YouTube Chapters ==="]
    offset = 0.0
    for i, c in enumerate(clips, 1):
        title = re.sub(r"\s+", " ", str(c.get("name") or f"Clip {i}").strip())
        chapter_lines.append(f"{_chapter_time(offset, use_hours=use_hours)} {title}")
        offset += max(0.0, float(c["end"]) - float(c["start"]))

    sections: list[str] = ["\n".join(chapter_lines)]
    for i, c in enumerate(clips, 1):
        cat = category_label(c.get("category", "funny"), lang)
        header = f"=== {i:02d}. {c['name']} [{cat}] ({_clock(c['start'])} - {_clock(c['end'])}) ==="
        sections.append(header + "\n" + format_post(c, lang))
    return "\n\n\n".join(sections) + "\n"


def deliver(project: dict, formats: list, vertical: bool, progress: Progress, *, long_minutes: int | None = None) -> Path:
    from .classify import category_label, format_post, normalize_category, normalize_hashtags

    clips = [c for c in project["clips"] if c["status"] == "approved"]
    if not project.get("shorts_order"):
        clips.sort(key=lambda c: c["start"])
    if not clips and (formats or long_minutes is None):
        raise ValueError("No approved clips")
    if not formats and long_minutes is not None:
        clips = []
    meta = project["meta"]
    lang = "en" if meta.get("output_language") == "en" else "pt"
    if identity(Path(meta["path"])) != project["project"]:
        raise ValueError("Source changed. Analyze the VOD again.")
    shelf = CACHE / "exports"
    shelf.mkdir(parents=True, exist_ok=True)
    temp = Path(tempfile.mkdtemp(dir=shelf, prefix=".partial-"))
    dest = shelf / (datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6])
    try:
        progress("export", 0)
        if long_minutes is not None:
            _, _, fps = exchange_rate(meta["fps"])
            edit = compilation.plan(project["clips"], meta["duration"], long_minutes, fps)
            folder = temp / "compilation"
            folder.mkdir()
            actual = sum(compilation.clip_frames(c, fps) for c in edit) / fps
            label = "Compilation" if lang == "en" else "Compilação"
            long_meta = dict(meta, sequence_name=f"{label} — {Path(meta['path']).stem}",
                             marker_kind="Chapter" if lang == "en" else "Capítulo")
            write_xml(folder / "compilation.xml", long_meta, edit, False)
            requested = "Requested" if lang == "en" else "Solicitado"
            summary = f"{requested}: {long_minutes} min  ·  Total: {compilation.stamp(actual)}"
            (folder / "markers.txt").write_text(
                summary + "\n\n" + compilation.marker_sheet(edit, lang, compilation=True, fps=fps), encoding="utf-8-sig")
            compilation.render_movie(folder, meta, edit, fps, progress)
        if clips:
            (temp / "shorts-markers.txt").write_text(compilation.marker_sheet(clips, lang), encoding="utf-8-sig")
        if "xml" in formats:
            write_xml(temp / "sequence.xml", meta, clips, vertical)
        json_rows = []
        csv_rows = []
        for c in clips:
            cat = normalize_category(c.get("category", "funny"))
            cats = [normalize_category(x) for x in (c.get("categories") or [cat])]
            tags = normalize_hashtags(c.get("hashtags"), cat, lang=lang)
            post = format_post(c, lang)
            clip_duration = round(max(0.0, float(c["end"]) - float(c["start"])), 3)
            base_row = dict(
                start=c["start"],
                end=c["end"],
                name=c["name"],
                score=c["score"],
                peak=c["peak"],
                category=cat,
                category_label=category_label(cat, lang),
                context_note=c.get("context_note", ""),
                description=c.get("description", ""),
            )
            json_rows.append(dict(base_row, categories=cats, hashtags=tags, post=post))
            raw_csv_row = dict(
                start=c["start"],
                end=c["end"],
                start_tc=_clock(c["start"]),
                end_tc=_clock(c["end"]),
                duration=clip_duration,
                name=c["name"],
                score=c["score"],
                peak=c["peak"],
                category=cat,
                category_label=category_label(cat, lang),
                context_note=c.get("context_note", ""),
                description=c.get("description", ""),
                categories=", ".join(category_label(x, lang) for x in cats),
                hashtags=" ".join(tags),
                post=post,
            )
            csv_rows.append({k: _csv_safe(v) for k, v in raw_csv_row.items()})
        if "posts" in formats:
            (temp / "posts.txt").write_text(build_posts_text(clips, lang=lang), encoding="utf-8")
        if "json" in formats:
            save(temp / "clips.json", json_rows)
        if "csv" in formats:
            with (temp / "clips.csv").open("w", encoding="utf-8-sig", newline="") as out:
                writer = csv.DictWriter(out, fieldnames=list(csv_rows[0]))
                writer.writeheader()
                writer.writerows(csv_rows)
        if "mp4" in formats:
            vf = (
                "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1"
                if vertical
                else "pad=ceil(iw/2)*2:ceil(ih/2)*2"
            )
            if meta.get("audio_tracks"):
                track_idx = int(meta.get("selected_audio_track", -1))
                audio_map = select_audio_track(meta, track_idx)[0]
                if not audio_map.endswith("?"):
                    audio_map += "?"
            else:
                audio_map = "0:a:0?"

            def _render_clip(i: int, c: dict) -> None:
                name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", c["name"])[:70].strip(". ") or "clip"
                length = c["end"] - c["start"]
                peak = c["peak"] - c["start"]
                chapter_meta = temp / f".short-{i}.ffmeta"
                compilation.chapters_file(chapter_meta, [
                    (0, peak, "Setup" if lang == "en" else "Preparação"),
                    (peak, length, ("Peak" if lang == "en" else "Pico") + " — " + compilation.title(c)),
                ])
                filters = vf
                work = None
                if "portrait" in c:
                    from .shorts import portrait_filter

                    work = temp / f".render-{i}"
                    work.mkdir()
                    filters = portrait_filter(c["portrait"], work)
                ffmpeg(
                    [
                        "-ss",
                        c["start"],
                        "-i",
                        meta["path"],
                        "-f", "ffmetadata", "-i", chapter_meta, "-map_chapters", "1",
                        "-t",
                        c["end"] - c["start"],
                        "-map",
                        f"0:{meta['video_index']}",
                        "-map",
                        audio_map,
                        "-vf",
                        filters,
                        "-c:v",
                        "libx264",
                        "-crf",
                        18,
                        "-preset",
                        "veryfast",
                        "-pix_fmt",
                        "yuv420p",
                        "-c:a",
                        "aac",
                        "-aac_coder",
                        "fast",
                        "-b:a",
                        "192k",
                        # MP4 edit lists keep presentation time zero despite encoder delay.
                        "-avoid_negative_ts",
                        "disabled",
                        "-movflags",
                        "+faststart",
                    ],
                    temp / f"{i:03d}-{name}.mp4",
                    **({"cwd": work} if work else {}),
                )
                if work:
                    shutil.rmtree(work)
                chapter_meta.unlink()

            progress("render", 0)
            workers = min(4, max(1, (os.cpu_count() or 2) // 2))
            completed = 0
            with ThreadPoolExecutor(max_workers=workers) as pool:
                futures = [pool.submit(_render_clip, i, c) for i, c in enumerate(clips, 1)]
                try:
                    for fut in as_completed(futures):
                        fut.result()
                        completed += 1
                        progress("render", completed / len(clips))
                except BaseException:
                    for fut in futures:
                        fut.cancel()
                    raise
            progress("render", 1)
        progress("export", 1)
        temp.rename(dest)
        return dest
    except BaseException:
        shutil.rmtree(temp, ignore_errors=True)
        raise
