"""Portrait composition shared by the Shorts monitor and MP4 renderer."""
from __future__ import annotations

import shutil
from fractions import Fraction
from pathlib import Path

from .media import ffmpeg, normalize_facecam, select_audio_track
from .transcript import review_segments, snippet


def prepare_short(review: Path, project: dict, item: dict) -> dict:
    source = next((c for c in project["clips"] if c["id"] == item["id"]), None)
    if not source or source.get("status") == "rejected":
        raise ValueError("Destaque indisponível. / Highlight unavailable.")
    start, end = float(item["start"]), float(item["end"])
    if not 0 <= start <= source["peak"] < end <= project["meta"]["duration"] + 0.0001:
        raise ValueError("Mantenha o pico dentro do Short. / Keep the peak inside the Short.")
    if end - start > 180.0001:
        raise ValueError("O limite por Short é de 180 s. / Shorts are limited to 180 s.")
    layout = item["layout"]
    if layout not in ("crop", "fit", "split", "box", "circle"):
        raise ValueError("Invalid layout")
    cam = normalize_facecam(item.get("camera"))
    if layout in ("split", "box", "circle") and not cam:
        raise ValueError("Marque a câmera primeiro. / Select the camera first.")
    style = item["caption"]
    if style not in ("off", "classic", "impact", "neon", "box"):
        raise ValueError("Invalid caption style")
    settings = dict(layout=layout, camera=cam, bottom=bool(item.get("bottom")), caption=style)
    for key, low, high in (("x", 0, 100), ("y", 0, 100), ("zoom", 100, 200), ("size", 15, 50)):
        value = int(item[key])
        if not low <= value <= high:
            raise ValueError("Invalid framing")
        settings[key] = value
    segments = review_segments(review, project, start, end)
    transcript = snippet(segments, start, end)
    if not segments:
        transcript = source.get("transcript", "")
    override = item.get("text")
    if override is not None:
        transcript = override.strip()
    if style != "off":
        settings["cues"] = caption_cues(segments if override is None else [], transcript, start, end)
    return dict(source, start=start, end=end, status="approved", transcript=transcript, portrait=settings)


def caption_cues(segments, transcript, start, end):
    """Keep word timestamps where available. Redistribute manually edited text by length."""
    cues = []
    for segment in segments or [dict(text=transcript, start=start, end=end)]:
        words = [w for w in segment.get("words", []) if w["end"] > start and w["start"] < end]
        if not segment.get("words"):
            tokens = segment["text"].split()
            duration = segment["end"] - segment["start"]
            words = [dict(text=" " + text, start=segment["start"] + duration*i/len(tokens),
                          end=segment["start"] + duration*(i+1)/len(tokens)) for i, text in enumerate(tokens)]
        phrase = ""
        for i, word in enumerate(words):
            if not phrase:
                a = max(0, word["start"] - start)
            phrase += word["text"]
            if i + 1 == len(words) or len(phrase) >= 23 or words[i+1]["start"] - word["end"] > 0.55:
                b = min(end, word["end"]) - start
                if b > a and phrase.strip():
                    cues.append((a, b, phrase.strip()))
                phrase = ""
    return cues


def ass_time(value):
    ticks = round(max(0, value) * 100)
    return f"{ticks//360000}:{ticks//6000%60:02}:{ticks//100%60:02}.{ticks%100:02}"


def write_captions(path, settings, offset):
    style = settings["caption"]
    color = {"classic": "FFFFFF", "impact": "00E7FF", "neon": "FFEE22", "box": "FFFFFF"}[style]
    border = 3 if style == "box" else 1
    margin = 960 if settings["bottom"] and settings["layout"] == "split" else 410
    lines = [
        "[Script Info]", "ScriptType: v4.00+", "PlayResX: 1080", "PlayResY: 1920",
        "ScaledBorderAndShadow: yes", "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, "
        "Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        f"Style: Default,Open Sans,78,&H00{color},&H00FFFFFF,&H00101010,&H60000000,-1,0,0,0,"
        f"100,100,0,0,{border},5,1,2,130,170,{margin},1",
        "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    for a, b, text in settings["cues"]:
        if b <= offset:
            continue
        clean = " ".join(text.split()).translate(str.maketrans({"\\": "＼", "{": "｛", "}": "｝"}))
        if style == "impact":
            clean = clean.upper()
        lines.append(f"Dialogue: 0,{ass_time(a-offset)},{ass_time(b-offset)},Default,,0,0,0,,{clean}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8-sig")


def portrait_filter(settings, folder, width=1080, offset=0, guides=False):
    height = width * 16 // 9
    layout = settings["layout"]
    part = int(height * settings["size"] / 200) * 2
    game_height = height - part if layout == "split" else height

    def cover(w, h, x=50, y=50, zoom=100):
        # Crop in the input resolution before upscaling a narrow portrait region.
        return (f"crop='max(2,min(iw,ih*{w}/{h})*100/{zoom})':"
                f"'max(2,min(ih,iw*{h}/{w})*100/{zoom})':"
                f"(iw-ow)*{x}/100:(ih-oh)*{y}/100,scale={w}:{h},setsar=1")

    game = cover(width, game_height, settings["x"], settings["y"], settings["zoom"])
    if layout == "fit":
        graph = (f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
                 f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1")
    elif layout == "crop":
        graph = game
    else:
        roi = settings["camera"]
        cam = (f"crop='max(2,iw*{roi['w']})':'max(2,ih*{roi['h']})':iw*{roi['x']}:ih*{roi['y']}")
        graph = f"split[scene][roi];[scene]{game}[main];[roi]{cam},"
        if layout == "split":
            order = "[main][cam]" if settings["bottom"] else "[cam][main]"
            graph += cover(width, part) + f"[cam];{order}vstack=inputs=2"
        else:
            size = int(width * settings["size"] / 200) * 2
            graph += cover(size, size)
            if layout == "circle":
                graph += (",format=yuva420p,geq=lum='lum(X,Y)':cb='cb(X,Y)':cr='cr(X,Y)':"
                          "a='if(lte(hypot(X-W/2,Y-H/2),W/2),255,0)'")
            y = "H-h-H*0.21" if settings["bottom"] else "H*0.09"
            graph += f"[cam];[main][cam]overlay=x=W*0.06:y={y}"
    if settings.get("cues"):
        write_captions(folder / "captions.ass", settings, offset)
        font = Path(__file__).resolve().parents[1] / "launcher/fonts/OpenSans-Bold.ttf"
        fonts = folder / "fonts"
        fonts.mkdir(exist_ok=True)
        shutil.copyfile(font, fonts / font.name)
        graph += ",ass=captions.ass:fontsdir=fonts"
    if guides:
        graph += (",drawbox=x=0:y=0:w=iw:h=ih*0.08:c=red@0.24:t=fill,"
                  "drawbox=x=0:y=ih*0.80:w=iw:h=ih*0.20:c=red@0.24:t=fill,"
                  "drawbox=x=iw*0.86:y=ih*0.38:w=iw*0.14:h=ih*0.42:c=red@0.24:t=fill")
    return graph


def preview_short(meta, clip, folder, still, guides, position):
    start = clip["start"]
    if still:
        frame = 1 / max(1, float(Fraction(meta.get("fps") or "30")))
        start = max(start, min(position, clip["end"] - frame))
    vf = portrait_filter(clip["portrait"], folder, 360, start - clip["start"], guides)
    args = ["-ss", start, "-i", meta["path"], "-map", f"0:{meta['video_index']}", "-vf", vf]
    if still:
        args.extend(["-frames:v", 1, "-q:v", 3])
    else:
        track = select_audio_track(meta, int(meta.get("selected_audio_track", -1)))[0]
        args.extend(["-t", clip["end"]-start, "-map", track+"?", "-c:v", "libx264",
                     "-pix_fmt", "yuv420p", "-preset", "ultrafast", "-crf", 23, "-c:a", "aac"])
    path = folder / ("frame.jpg" if still else "preview.mp4")
    ffmpeg(args, path, cwd=folder)
    return str(path)
