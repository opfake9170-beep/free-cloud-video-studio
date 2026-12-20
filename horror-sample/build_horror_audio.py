#!/usr/bin/env python3
"""
Builds the 30-second Hindi Horror Sample audio mix (deep pitch-shifted voiceover,
dark room EQ/reverb, procedural horror drone/wind/stingers/heartbeat SFX) and
generates exact 30fps voice-only lip-sync frame data (assets/lipsync.js).
"""

import json
import math
import os
import random
import struct
import subprocess
import wave
from pathlib import Path

SAMPLE_RATE = 44100
FPS = 30
TOTAL_DURATION = 30.2

PART1_TEXT = (
    "आज की ये कहानी सुनकर शायद आप रात को लाइट बंद करने से भी डरें। "
    "एक सुनसान घाटी में, दो दोस्तों का सामना हुआ एक ऐसे साये से, जो रूह निगल सकता था। "
    "ऐसी कहानियों के लिए अभी सब्सक्राइब करें!"
)
PART2_TEXT = (
    "साल दो हज़ार उन्नीस। कोहरे से ढके इस गाँव के बुज़ुर्गों की एक ही चेतावनी थी — "
    "रात होने पर, पत्थर के घेरे के पास, कभी मत जाना।"
)

PART2_OFFSET = 19.30


def run(cmd: list[str]) -> None:
    print("+", " ".join(cmd), flush=True)
    subprocess.run(cmd, check=True)


def clamp16(v: float) -> int:
    return max(-32767, min(32767, int(v * 32767.0)))


def write_mono_wav(path: Path, samples: list[float]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        frames = bytearray()
        for s in samples:
            frames.extend(struct.pack("<h", clamp16(s)))
        wf.writeframes(bytes(frames))


def read_mono_wav(path: Path) -> list[float]:
    with wave.open(str(path), "rb") as wf:
        assert wf.getnchannels() == 1
        assert wf.getsampwidth() == 2
        raw = wf.readframes(wf.getnframes())
        count = len(raw) // 2
        vals = struct.unpack(f"<{count}h", raw)
        return [v / 32768.0 for v in vals]


def synth_horror_bgm(out_wav: Path, duration: float) -> None:
    """Pure-Python cinematic horror ambience: sub-bass drone, cold wind, chimes, boom, heartbeat."""
    rng = random.Random(42)
    n = int(duration * SAMPLE_RATE)
    buf = [0.0] * n

    # State for low-pass wind noise
    lp1 = 0.0
    lp2 = 0.0
    wind_mod_phase = 0.0

    for i in range(n):
        t = i / SAMPLE_RATE

        # 1. Deep eerie sub-bass drone (55Hz + dissonant 58.2Hz + octave 110Hz shimmer)
        drone_env = min(1.0, t / 1.2)
        # Dip slightly during blood-moon boom impact so impact hits harder
        drone = (
            0.22 * math.sin(2 * math.pi * 55.0 * t)
            + 0.14 * math.sin(2 * math.pi * 58.2 * t + 0.4)
            + 0.07 * math.sin(2 * math.pi * 110.0 * t + 0.8 * math.sin(2 * math.pi * 0.23 * t))
        ) * drone_env

        # 2. Cold haunted Himalayan wind (filtered white noise with slow LFO gust)
        white = rng.uniform(-1.0, 1.0)
        lp1 += 0.035 * (white - lp1)
        lp2 += 0.018 * (lp1 - lp2)
        gust = 0.55 + 0.45 * math.sin(2 * math.pi * 0.16 * t + 0.7)
        wind_boost = 1.45 if t >= 19.0 else 0.9
        wind = lp2 * 0.48 * gust * wind_boost

        # 3. Eerie metallic horror chimes at t=0.45s and t=10.0s (entity reveal)
        chime = 0.0
        for c_t, f0 in ((0.45, 587.33), (10.0, 622.25), (26.5, 466.16)):
            if t >= c_t:
                dt = t - c_t
                if dt < 3.6:
                    env = math.exp(-dt * 1.45) * min(1.0, dt / 0.015)
                    chime += env * 0.18 * (
                        math.sin(2 * math.pi * f0 * dt)
                        + 0.5 * math.sin(2 * math.pi * (f0 * 1.498) * dt)
                        + 0.35 * math.sin(2 * math.pi * (f0 * 2.71) * dt)
                    )

        # 4. Subscribe UI bell ding at t=12.65s
        ding = 0.0
        if 12.65 <= t < 13.8:
            dt = t - 12.65
            ding = math.exp(-dt * 5.2) * 0.22 * (
                math.sin(2 * math.pi * 1318.5 * dt) + 0.4 * math.sin(2 * math.pi * 2637.0 * dt)
            )

        # 5. Blood-moon horror riser (15.2s -> 16.2s) & massive sub boom (16.2s -> 19.2s)
        bumper = 0.0
        if 15.1 <= t < 16.25:
            dt = t - 15.1
            prog = dt / 1.15
            freq = 90.0 + 380.0 * (prog ** 2)
            bumper += (prog ** 1.8) * 0.28 * math.sin(2 * math.pi * freq * dt)
        if 16.20 <= t < 19.5:
            dt = t - 16.20
            # Pitch-dropping cinematic sub-boom
            f_boom = 95.0 * math.exp(-dt * 2.6) + 34.0
            boom_env = math.exp(-dt * 1.55) * min(1.0, dt / 0.008)
            bumper += boom_env * 0.65 * math.sin(2 * math.pi * f_boom * dt)
            # Dark thunder crackle
            bumper += math.exp(-dt * 2.4) * 0.25 * lp1

        # 6. Double heartbeat thumps during bumper & ritual stone reveal
        hb = 0.0
        for beat_t in (17.2, 17.52, 18.2, 18.52, 27.0, 27.32, 28.2, 28.52):
            if beat_t <= t < beat_t + 0.28:
                dt = t - beat_t
                f_hb = 68.0 * math.exp(-dt * 10.0) + 36.0
                hb += math.exp(-dt * 14.0) * 0.42 * math.sin(2 * math.pi * f_hb * dt)

        # Fade out cleanly at 30.0s
        tail = 1.0
        if t > duration - 0.8:
            tail = max(0.0, (duration - t) / 0.8)

        val = (drone + wind + chime + ding + bumper + hb) * tail
        buf[i] = max(-0.95, min(0.95, val))

    write_mono_wav(out_wav, buf)


def build_lipsync_js(voice_wav: Path, out_js: Path, duration: float) -> None:
    samples = read_mono_wav(voice_wav)
    total_frames = int(round(duration * FPS))
    spf = SAMPLE_RATE // FPS

    energies: list[float] = []
    for f in range(total_frames):
        s0 = f * spf
        s1 = min(len(samples), s0 + spf)
        if s0 >= len(samples):
            energies.append(0.0)
        else:
            chunk = samples[s0:s1]
            rms = math.sqrt(sum(x * x for x in chunk) / max(1, len(chunk)))
            energies.append(rms)

    peak = max(energies) if energies else 1.0
    norm = [e / max(1e-6, peak) for e in energies]

    # Convert normalized energy to natural 0 (closed) / 1 (open) mouth cadence
    states: list[int] = []
    for i, val in enumerate(norm):
        # Add syllable articulation flutter during sustained speech
        if val > 0.085:
            # Close briefly every few frames if energy dips locally
            if i > 0 and i < len(norm) - 1 and val < norm[i - 1] * 0.72 and val < norm[i + 1] * 0.72:
                states.append(0)
            else:
                states.append(1)
        else:
            states.append(0)

    out_js.parent.mkdir(parents=True, exist_ok=True)
    out_js.write_text(f"window.LIPSYNC_OPEN = {json.dumps(states)};\n", encoding="utf-8")
    print(f"Wrote {len(states)} lip-sync frames to {out_js}")


def main() -> None:
    project_dir = Path(__file__).resolve().parent
    assets_dir = project_dir / "assets"
    assets_dir.mkdir(parents=True, exist_ok=True)

    p1_mp3 = assets_dir / "tmp_p1.mp3"
    p2_mp3 = assets_dir / "tmp_p2.mp3"
    p1_wav = assets_dir / "tmp_p1.wav"
    p2_wav = assets_dir / "tmp_p2.wav"
    voice_only_wav = assets_dir / "voice_only.wav"
    bgm_wav = assets_dir / "bgm_sfx.wav"
    final_wav = assets_dir / "horror_mix.wav"
    lipsync_js = assets_dir / "lipsync.js"

    # 1. Generate Hindi TTS base with crisp natural cadence
    for text, mp3_path in ((PART1_TEXT, p1_mp3), (PART2_TEXT, p2_mp3)):
        run([
            "edge-tts",
            "--voice", "hi-IN-MadhurNeural",
            "--pitch=-4Hz",
            "--rate=+12%",
            "--text", text,
            "--write-media", str(mp3_path),
        ])

    # 2. Formant + pitch shift (0.84x vocal tract) + dark horror chest/room sculpting
    #    atempo=1.13 keeps exact 16.18s + 10.77s alignment with index.html timeline
    voice_filter = (
        "aresample=44100,"
        "asetrate=44100*0.84,"
        "aresample=44100,"
        "atempo=1.13,"
        "highpass=f=70,"
        "equalizer=f=125:t=q:w=1.1:g=5.5,"
        "equalizer=f=420:t=q:w=1.3:g=-3.2,"
        "equalizer=f=2900:t=q:w=1.3:g=3.4,"
        "equalizer=f=5600:t=q:w=1.5:g=2.0,"
        "asplit=2[vmain][vwet];"
        "[vwet]highpass=f=1600,aecho=0.75:0.82:24|48:0.24|0.15,volume=0.22[wout];"
        "[vmain][wout]amix=inputs=2:duration=first:normalize=0,"
        "aecho=0.8:0.88:34:0.14,"
        "acompressor=threshold=-18dB:ratio=3.2:attack=8:release=110,"
        "volume=1.22"
    )
    run(["ffmpeg", "-y", "-i", str(p1_mp3), "-af", voice_filter, "-ac", "1", "-ar", "44100", str(p1_wav)])
    run(["ffmpeg", "-y", "-i", str(p2_mp3), "-af", voice_filter, "-ac", "1", "-ar", "44100", str(p2_wav)])

    # 3. Assemble dry voiceover track on exact 30.2s timeline (Part1 @ 0s, Part2 @ 19.30s)
    delay_ms = int(round(PART2_OFFSET * 1000))
    run([
        "ffmpeg", "-y",
        "-i", str(p1_wav),
        "-i", str(p2_wav),
        "-filter_complex",
        f"[1:a]adelay={delay_ms}|{delay_ms}[p2d];"
        f"[0:a][p2d]amix=inputs=2:duration=longest:normalize=0,"
        f"apad=whole_dur={TOTAL_DURATION}[vout]",
        "-map", "[vout]",
        "-t", str(TOTAL_DURATION),
        "-ar", "44100", "-ac", "1",
        str(voice_only_wav),
    ])

    # 4. Extract true audio-driven lip-sync frames from voice-only WAV
    build_lipsync_js(voice_only_wav, lipsync_js, TOTAL_DURATION)

    # 5. Synthesize procedural horror BGM & SFX
    synth_horror_bgm(bgm_wav, TOTAL_DURATION)

    # 6. Mix voice + ducked horror BGM/SFX cleanly
    run([
        "ffmpeg", "-y",
        "-i", str(voice_only_wav),
        "-i", str(bgm_wav),
        "-filter_complex",
        "[1:a]volume=0.58[bgm];"
        "[bgm][0:a]sidechaincompress=threshold=0.04:ratio=4:attack=25:release=350[ducked];"
        "[0:a][ducked]amix=inputs=2:duration=first:normalize=0,"
        "alimiter=limit=0.95[mix]",
        "-map", "[mix]",
        "-t", str(TOTAL_DURATION),
        "-ar", "44100", "-ac", "2",
        str(final_wav),
    ])

    # Cleanup temp files
    for tmp in (p1_mp3, p2_mp3, p1_wav, p2_wav, voice_only_wav, bgm_wav):
        if tmp.exists():
            tmp.unlink()

    print("Done! Built", final_wav)


if __name__ == "__main__":
    main()
