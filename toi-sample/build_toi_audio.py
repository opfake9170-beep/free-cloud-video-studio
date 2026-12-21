#!/usr/bin/env python3
"""Synthesizes a 31s cinematic suspense BGM + SFX WAV bed for the Crimson-Red 'What If' Short."""

import math
import random
import struct
import wave
from pathlib import Path

SAMPLE_RATE = 44100
DURATION = 31.2


def clamp16(val: float) -> int:
    return max(-32767, min(32767, int(val * 32767.0)))


def build_bgm_sfx(out_wav: Path) -> None:
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    rng = random.Random(42)
    n = int(DURATION * SAMPLE_RATE)
    buf = [0.0] * n

    lp1 = 0.0
    lp2 = 0.0

    # Key story hit timestamps (matching 30.6s voiceover beats)
    drain_hits = (0.15, 5.0, 9.3, 13.2, 19.05, 24.8)
    tick_interval = 0.50

    for i in range(n):
        t = i / SAMPLE_RATE

        # 1. Cinematic minor sub-pad (A1 = 55 Hz, E2 = 82.4 Hz, C3 = 130.8 Hz)
        swell = 0.65 + 0.35 * math.sin(2 * math.pi * 0.14 * t)
        fade_in = min(1.0, t / 0.6)
        fade_out = min(1.0, max(0.0, (DURATION - t) / 1.0))
        env = fade_in * fade_out

        # Slight pitch drop after 19s for darker twist
        root = 55.0 if t < 19.0 else 51.91
        pad = (
            0.22 * math.sin(2 * math.pi * root * t)
            + 0.14 * math.sin(2 * math.pi * (root * 1.5) * t + 0.4)
            + 0.07 * math.sin(2 * math.pi * (root * 2.38) * t + 1.1)
        ) * swell

        # 2. Filtered atmospheric wind / ash texture
        white = rng.uniform(-1.0, 1.0)
        lp1 += 0.045 * (white - lp1)
        lp2 += 0.018 * (lp1 - lp2)
        wind = lp2 * (0.18 if t < 13.2 else 0.28)

        # 3. Subtle rhythmic suspense pulse (every 0.5s, intensifies after 13s)
        pulse_t = t % tick_interval
        pulse = 0.0
        if pulse_t < 0.07:
            tick_amp = 0.10 if t < 13.0 else 0.16
            pulse = (
                tick_amp
                * math.exp(-pulse_t * 55.0)
                * math.sin(2 * math.pi * (920.0 if int(t / tick_interval) % 2 == 0 else 720.0) * pulse_t)
            )

        # 4. Dramatic sub-bass impacts + shimmer sweeps at scene transitions
        hit = 0.0
        for ht in drain_hits:
            if ht <= t < ht + 0.85:
                dt = t - ht
                f_drop = 115.0 * math.exp(-dt * 7.5) + 36.0
                sub = 0.42 * math.exp(-dt * 4.8) * math.sin(2 * math.pi * f_drop * dt)
                shimmer = (
                    0.12
                    * math.exp(-dt * 9.0)
                    * math.sin(2 * math.pi * (620.0 + 480.0 * dt) * dt)
                )
                hit += sub + shimmer

        # 5. Crack / glass sting at mirror twist (19.05s)
        crack = 0.0
        if 19.05 <= t < 19.55:
            dt = t - 19.05
            crack = 0.24 * math.exp(-dt * 12.0) * (
                math.sin(2 * math.pi * 1480.0 * dt)
                + 0.6 * math.sin(2 * math.pi * 2310.0 * dt)
            )

        sample = (pad + wind + pulse + hit + crack) * env * 0.65
        buf[i] = max(-0.95, min(0.95, sample))

    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        raw = bytearray()
        for s in buf:
            raw.extend(struct.pack("<h", clamp16(s)))
        wf.writeframes(bytes(raw))


if __name__ == "__main__":
    dest = Path(__file__).resolve().parent / "assets" / "bgm_sfx.wav"
    build_bgm_sfx(dest)
    print(f"Generated {dest} ({DURATION}s)")
