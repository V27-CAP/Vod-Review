"""Extract the words inside a clip from timestamped transcript segments."""


import hashlib
import json
import re
import tempfile
from pathlib import Path

from .core import save


def snippet(segments: list, start: float, end: float, offset: int = 0) -> str:
    parts = []
    for i in range(offset, len(segments)):
        s = segments[i]
        if s["start"] >= end:
            break
        if s["end"] <= start:
            continue
        words = s.get("words", [])
        parts.append(
            "".join(w["text"] for w in words if w["end"] > start and w["start"] < end).strip()
            if words
            else s["text"]
        )
    return " ".join(p for p in parts if p)


def save_review(path: Path, project: dict) -> dict:
    """Keep the editable review small and publish its transcript before the index."""
    segments = project.get("segments", [])
    block_size = 128
    if len(segments) <= block_size:
        save(path, project)
        return project

    path.parent.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256()
    blocks = []
    stream = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
    temp = Path(stream.name)
    try:
        with stream:
            for offset in range(0, len(segments), block_size):
                group = segments[offset:offset + block_size]
                blocks.append([min(s["start"] for s in group), max(s["end"] for s in group), stream.tell()])
                line = json.dumps(group, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
                data = (line + "\n").encode("utf-8")
                digest.update(data)
                stream.write(data)
        signature = digest.hexdigest()
        dest = path.parent / f"transcript-{signature}.jsonl"
        if not dest.is_file():
            temp.replace(dest)
        review = {k: v for k, v in project.items() if k != "segments"}
        review["transcript_index"] = {"sha256": signature, "blocks": blocks}
        save(path, review)
        return review
    finally:
        temp.unlink(missing_ok=True)


def review_segments(path: Path, project: dict, start: float, end: float) -> list:
    if "segments" in project:
        return [s for s in project["segments"] if s["end"] > start and s["start"] < end]
    index = project["transcript_index"]
    signature = index["sha256"]
    if not re.fullmatch(r"[0-9a-f]{64}", signature):
        raise ValueError("Invalid transcript index")
    parts = []
    with (path.parent / f"transcript-{signature}.jsonl").open("rb") as stream:
        for first, last, offset in index["blocks"]:
            if first >= end:
                break
            if last > start:
                stream.seek(offset)
                parts.extend(s for s in json.loads(stream.readline()) if s["end"] > start and s["start"] < end)
    return parts


def review_snippet(path: Path, project: dict, start: float, end: float) -> str:
    return snippet(review_segments(path, project, start, end), start, end)
