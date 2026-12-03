"""Streaming adapters for CSV, chat-downloader arrays, and TwitchDownloader envelopes."""

from __future__ import annotations

import csv
import math
import re
from collections.abc import Iterator
from pathlib import Path

import numpy as np
from scipy.ndimage import median_filter


def seconds(value: object) -> float:
    raw = str(value).strip()
    sign = -1.0 if raw.startswith("-") else 1.0
    if raw.startswith(("+", "-")):
        raw = raw[1:].strip()
    fields = raw.split(":")
    if len(fields) > 3 or not fields or any(not f for f in fields):
        raise ValueError("Expected seconds or HH:MM:SS")
    total = 0.0
    for field in fields:
        part = float(field)
        if part < 0:
            raise ValueError("Invalid timestamp")
        total = 60 * total + part
    total *= sign
    if not math.isfinite(total):
        raise ValueError("Invalid timestamp")
    return total


def records(path: Path) -> Iterator[dict]:
    if path.suffix.lower() == ".csv":
        with path.open(encoding="utf-8-sig", newline="") as stream:
            yield from csv.DictReader(stream)
    elif path.suffix.lower() == ".json":
        import ijson

        with path.open("rb") as stream:
            if stream.read(3) != b"\xef\xbb\xbf":
                stream.seek(0)
            offset = stream.tell()
            # Probe just the structure, then stream each message without loading the entire log.
            prefix = None
            for name, event, _ in ijson.parse(stream):
                if event == "start_array" and name in ("", "comments", "messages", "chat"):
                    prefix = (name + "." if name else "") + "item"
                    break
            if prefix is None:
                raise ValueError("Expected a message array or comments/messages/chat array in JSON")
            stream.seek(offset)
            yield from ijson.items(stream, prefix)
    else:
        raise ValueError("Chat must be a CSV or JSON file")


def unpack(row: dict) -> tuple[float, str, str]:
    stamp = next(
        (
            row[k]
            for k in (
                "content_offset_seconds",
                "time_in_seconds",
                "time_text",
                "seconds",
                "time",
                "offset",
                "timestamp",
            )
            if row.get(k) not in (None, "")
        ),
        None,
    )
    author = (
        row.get("commenter")
        or row.get("author")
        or row.get("username")
        or row.get("user")
        or row.get("chatter")
        or ""
    )
    if isinstance(author, dict):
        author = author.get("id") or author.get("name") or author.get("display_name", "")
    message = row.get("message") or row.get("text") or row.get("body") or ""
    if isinstance(message, dict):
        message = message.get("body") or " ".join(
            f.get("text", "") for f in (message.get("fragments") or []) if isinstance(f, dict)
        )
    return seconds(stamp), str(author), str(message)


def _sliding_unique(per_sec: list[set], size: int) -> np.ndarray:
    n = len(per_sec)
    out = np.zeros(n, dtype=float)
    if not n:
        return out
    left = size // 2
    right = size - 1 - left
    counts: dict[str, int] = {}
    for idx in range(0, min(n, right + 1)):
        for u in per_sec[idx]:
            counts[u] = counts.get(u, 0) + 1
    out[0] = len(counts)
    for t in range(1, n):
        add_idx = t + right
        if add_idx < n:
            for u in per_sec[add_idx]:
                counts[u] = counts.get(u, 0) + 1
        rem_idx = t - left - 1
        if rem_idx >= 0:
            for u in per_sec[rem_idx]:
                rem = counts[u] - 1
                if rem:
                    counts[u] = rem
                else:
                    del counts[u]
        out[t] = len(counts)
    return out


def chat_features(path: Path, n: int, cfg: dict) -> dict:
    if n <= 0:
        return dict(chat_rate=[], chat_users=[], chat_laugh=[])
    size = max(1, int(cfg["chat_bin_seconds"]))
    win_size = min(size, n)
    rate_s = np.zeros(n, dtype=float)
    anon_laugh_s = np.zeros(n, dtype=float)
    users_s = [set() for _ in range(n)]
    laugh_users_s = [set() for _ in range(n)]
    pattern = re.compile(cfg["laughter_pattern"], re.IGNORECASE)
    valid = 0
    total = 0
    for row in records(path):
        total += 1
        if not isinstance(row, dict):
            continue
        try:
            stamp, author, message = unpack(row)
        except (ValueError, TypeError):
            continue
        stamp -= cfg["chat_delay_seconds"]
        if 0 <= stamp < n:
            valid += 1
            sec = int(stamp)
            rate_s[sec] += 1
            # One named chatter can contribute one laugh per sliding window. Preserve
            # message activity separately, including emotes and reposts.
            visible_text = re.sub(r"(?:https?://|www\.)\S+", "", message, flags=re.I)
            if pattern.search(visible_text):
                if author:
                    laugh_users_s[sec].add(author)
                else:
                    anon_laugh_s[sec] += 1
            if author:
                users_s[sec].add(author)
    if total and not valid:
        raise ValueError("Chat has no readable VOD-relative timestamps inside this recording")

    sum_kernel = np.ones(win_size, dtype=float)
    smooth_kernel = sum_kernel / win_size
    rate_w = np.convolve(rate_s, sum_kernel, mode="same")[:n]
    users_w = _sliding_unique(users_s, win_size)
    laugh_w = _sliding_unique(laugh_users_s, win_size) + np.convolve(
        anon_laugh_s, sum_kernel, mode="same"
    )[:n]
    baseline = max(3, int(cfg["baseline_seconds"]))

    def excess(x: np.ndarray) -> list:
        above = np.maximum(0.0, x - median_filter(x, size=baseline, mode="nearest"))
        return np.convolve(above, smooth_kernel, mode="same")[:n].tolist()

    raw_laugh = laugh_w / np.maximum(1.0, rate_w) * np.log1p(laugh_w) * (laugh_w / (laugh_w + 1.0))
    chat_laugh = np.convolve(raw_laugh, smooth_kernel, mode="same")[:n].tolist()
    return dict(
        chat_rate=excess(rate_w),
        chat_users=excess(users_w),
        chat_laugh=chat_laugh,
    )
