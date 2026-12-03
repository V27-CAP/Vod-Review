"""Extract the words inside a clip from timestamped transcript segments."""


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
