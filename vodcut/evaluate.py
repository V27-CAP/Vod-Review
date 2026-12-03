"""Evaluate ranked candidates against editor-selected points or intervals."""

from __future__ import annotations

import argparse
import csv
import json
import logging
from pathlib import Path

from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import maximum_bipartite_matching

from .chat import seconds
from .core import CACHE, PRESETS, ROOT, apply_preset, config
from .detector import detect
from .media import probe


def truth(path: Path, duration: float) -> list[tuple[float, float]]:
    with path.open(encoding="utf-8-sig", newline="") as stream:
        if path.suffix.lower() == ".json":
            rows = json.load(stream)
        else:
            reader = csv.DictReader(stream)
            if reader.fieldnames:
                reader.fieldnames = [
                    name.strip() if isinstance(name, str) else name for name in reader.fieldnames
                ]
            rows = list(reader)
    if not isinstance(rows, list) or not rows:
        raise ValueError("Provide a nonempty list of manual timestamps or ranges")
    result = []
    for entry in rows:
        if isinstance(entry, dict):
            clean = {k.strip(): v for k, v in entry.items() if isinstance(k, str)}
            raw_start = clean.get("start")
            if raw_start is None or (isinstance(raw_start, str) and not raw_start.strip()):
                raw_start = clean.get("time")
            a = seconds(raw_start)
            raw_end = clean.get("end")
            has_end = raw_end is not None and (not isinstance(raw_end, str) or bool(raw_end.strip()))
            b = seconds(raw_end) if has_end else a
        else:
            a = b = seconds(entry)
        if not 0 <= a <= b <= duration or a >= duration:
            raise ValueError(f"Ground truth outside this VOD: {entry}")
        result.append((a, b))
    return result


def metrics(clips: list, manual: list, k: int) -> dict:
    if k <= 0 or not manual:
        raise ValueError("K and number of references must be positive")
    proposals = clips[:k]
    edges = []
    for c in proposals:
        edges.append(
            [
                int(c["start"] <= a < c["end"] if a == b else max(c["start"], a) < min(c["end"], b))
                for a, b in manual
            ]
        )
    hits = 0
    if edges:
        matches = maximum_bipartite_matching(csr_matrix(edges), perm_type="column")
        hits = int(sum(matches >= 0))
    return dict(
        k=k,
        returned=len(proposals),
        manual=len(manual),
        hits=hits,
        precision_at_k=hits / k,
        recall_at_k=hits / len(manual),
    )


def match_details(clips: list, manual: list[tuple[float, float]], k: int) -> dict:
    summary = metrics(clips, manual, k)
    proposals = clips[:k]
    matched_refs: list[dict] = []
    missed_refs: list[dict] = []
    for ref_idx, (a, b) in enumerate(manual):
        overlapping = [
            dict(
                rank=rank_idx,
                start=c["start"],
                end=c["end"],
                score=c.get("score"),
                name=c.get("name", ""),
            )
            for rank_idx, c in enumerate(proposals, 1)
            if (c["start"] <= a < c["end"] if a == b else max(c["start"], a) < min(c["end"], b))
        ]
        entry: dict = dict(index=ref_idx, start=a, end=b)
        if overlapping:
            entry["matched_by"] = overlapping
            matched_refs.append(entry)
        else:
            missed_refs.append(entry)
    return dict(summary, matched=matched_refs, missed=missed_refs)


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("vod", type=Path)
    p.add_argument("ground_truth", type=Path)
    p.add_argument("--config", type=Path, default=ROOT / "config.toml")
    p.add_argument("--chat", type=Path)
    p.add_argument("--k", type=int, nargs="+", default=[5, 10, 20])
    p.add_argument("--no-transcription", action="store_true")
    p.add_argument("--preset", choices=sorted(PRESETS), default=None)
    p.add_argument("--audio-track", type=int, default=None)
    p.add_argument("--details", action="store_true")
    a = p.parse_args(argv)
    if min(a.k) < 1:
        p.error("K must be positive")
    if a.audio_track is not None and a.audio_track < -1:
        p.error("--audio-track must be >= -1")
    logging.basicConfig(level=logging.INFO)
    cfg = config(a.config)
    if a.preset is not None:
        apply_preset(cfg, a.preset)
    if a.audio_track is not None:
        cfg["analysis"]["audio_track"] = a.audio_track
    cfg["clips"]["top_n"] = max(cfg["clips"]["top_n"], max(a.k))
    if a.no_transcription:
        cfg["analysis"]["transcription"] = False
    meta = probe(a.vod, CACHE)
    manual = truth(a.ground_truth, meta["duration"])
    proj = detect(a.vod, cfg, a.chat)
    if a.details:
        report = dict(
            preset=cfg["analysis"]["preset"],
            audio_track=cfg["analysis"]["audio_track"],
            duration=meta["duration"],
            total_clips=len(proj["clips"]),
            results=[match_details(proj["clips"], manual, k) for k in a.k],
        )
        print(json.dumps(report, indent=2))
    else:
        print(json.dumps([metrics(proj["clips"], manual, k) for k in a.k], indent=2))


if __name__ == "__main__":
    main()
