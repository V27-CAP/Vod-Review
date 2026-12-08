"""Read original presentation timestamps and serve on-demand frames to the desktop editor."""
from __future__ import annotations

import base64
import json
import sys
from fractions import Fraction
from pathlib import Path

import av

from .core import identity


class FrameReader:
    def __init__(self, container, stream):
        self.container = container
        self.stream = stream
        self.origin = Fraction(container.start_time or 0, av.time_base)
        self.encoder = None
        self.serial = 0
        self.continuation = None

    def locate(self, seconds, mode, anchor=None):
        tb = self.stream.time_base
        target = int((self.origin + Fraction(str(seconds))) / tb) if anchor is None else anchor
        if mode == "next" and self.continuation is not None:
            current_pts, frame, decoder = self.continuation
            if current_pts == anchor:
                following = next((f for f in decoder if f.pts is not None and f.pts > frame.pts), None)
                self.continuation = (frame.pts, following, decoder) if following is not None else None
                return frame, following.pts if following is not None else None
        self.continuation = None
        first = self.stream.start_time or 0
        # For the predecessor at a GOP boundary, start before the anchor.
        seek = max(first, target - (1 if mode == "prev" else 0))
        backoff = max(1, int(1 / tb))
        while True:
            self.container.seek(seek, stream=self.stream, backward=True)
            last = None
            decoder = self.container.decode(self.stream)
            for frame in decoder:
                if frame.pts is None:
                    continue
                if mode == "fast":
                    return frame, None
                if last is None and seek > first and (
                    frame.pts > target or (mode == "prev" and frame.pts == target)
                ):
                    break
                if last is not None:
                    if ((mode == "prev" and frame.pts >= target)
                            or (mode == "next" and last.pts > target)
                            or (mode == "exact" and frame.pts > target)):
                        self.continuation = (last.pts, frame, decoder)
                        return last, frame.pts
                last = frame
            else:
                if last is not None:
                    return last, None
                if seek == first:
                    raise ValueError("No decodable video frame")
            # Some demuxers round a backward seek to a later keyframe.
            seek = max(first, seek - backoff)
            backoff *= 2

    def render(self, req):
        mode = req["mode"]
        frame, following = self.locate(req["seconds"], mode, req.get("anchor"))
        pts, duration = frame.pts, frame.duration
        sar = float(self.stream.sample_aspect_ratio or 1)
        display_width = frame.width * (sar if sar > 0 else 1)
        scale = min(1, 640 / display_width, 360 / frame.height)
        width = max(2, int(display_width * scale) // 2 * 2)
        height = max(2, int(frame.height * scale) // 2 * 2)
        rotation = round(getattr(frame, "rotation", 0) / 90) % 4
        if rotation:
            import numpy as np

            rgb = frame.reformat(width=width, height=height, format="rgb24").to_ndarray()
            frame = av.VideoFrame.from_ndarray(np.ascontiguousarray(np.rot90(rgb, rotation)), format="rgb24")
            height, width = frame.height, frame.width
        if self.encoder is None or (width, height) != (self.encoder.width, self.encoder.height):
            self.encoder = av.CodecContext.create("mjpeg", "w")
            self.encoder.width, self.encoder.height = width, height
            self.encoder.pix_fmt = "yuvj420p"
            self.encoder.time_base = Fraction(1, 25)
        picture = frame.reformat(width=width, height=height, format="yuvj420p")
        picture.time_base = self.encoder.time_base
        picture.pts = self.serial
        self.serial += 1
        picture.pict_type = av.video.frame.PictureType.I
        packet, = self.encoder.encode(picture)
        tb = self.stream.time_base
        if not duration and following is None and self.stream.average_rate:
            duration = max(1, round(1 / (self.stream.average_rate * tb)))
        end = following if following is not None else pts + (duration or 0)
        return dict(pts=pts, seconds=float(pts * tb - self.origin),
                    end=float(end * tb - self.origin), image=base64.b64encode(bytes(packet)).decode("ascii"))


def main():
    path = Path(sys.argv[1])
    if identity(path) != sys.argv[2]:
        raise ValueError("O vídeo de origem mudou. / Source video changed.")
    with av.open(str(path)) as container:
        reader = FrameReader(container, container.streams[int(sys.argv[3])])
        for line in sys.stdin:
            try:
                result = reader.render(json.loads(line))
            except Exception as exc:
                result = {"error": str(exc)}
            print(json.dumps(result), flush=True)


if __name__ == "__main__":
    main()
