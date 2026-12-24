"""NEXUSWAVE-TOOLS - follows the clock of a sender by resampling (cubic interpolation).

Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>. GPL-3.0-or-later.

`step` input frames make one output frame: above 1 for a sender whose clock runs fast. Cubic (Catmull-Rom) interpolation
over four frames: good enough to follow a few hundred parts per million, not a studio converter. It changes the samples,
and so it is off unless asked for.
"""

from __future__ import annotations


class Resampler:
    def __init__(self, channels: int, bits: int) -> None:
        self.channels = channels
        self.top = (1 << (bits - 1)) - 1
        self.step = 1.0
        self._kept: list[int] = [0] * channels  # the frame before the first one
        self._at = 1.0  # position, in frames of _kept

    def set_drift(self, ppm: float) -> None:
        self.step = 1.0 + max(-1000.0, min(1000.0, ppm)) * 1.0e-6

    def process(self, samples: list[int]) -> list[int]:
        self._kept += samples
        channels = self.channels
        frames = len(self._kept) // channels
        out: list[int] = []
        while self._at + 2.0 < frames:
            index = int(self._at)
            t = self._at - index
            base = (index - 1) * channels
            for channel in range(channels):
                a, b, c, d = self._kept[base + channel:base + channel + 4 * channels:channels]
                value = b + 0.5 * t * (c - a + t * (2 * a - 5 * b + 4 * c - d + t * (3 * (b - c) + d - a)))
                out.append(max(-self.top - 1, min(self.top, round(value))))
            self._at += self.step
        drop = int(self._at) - 1
        if drop > 0:
            del self._kept[:drop * channels]
            self._at -= drop
        return out

    def flush(self) -> list[int]:
        """The last two frames, held, so that nothing of the end is left inside."""
        return self.process(self._kept[-self.channels:] * 2)
