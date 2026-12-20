#!/usr/bin/env python3
"""
Builds the 30-second Hindi Horror Sample audio mix using:
  - Open-source GitHub voice tool: rhasspy/piper (hi_IN-pratham-medium) + formant/chest horror chain
  - Open-source GitHub 2D animation tool: DanielSWolf/rhubarb-lip-sync (phonetic mouth cues)
  - Procedural cinematic horror soundtrack (sub-bass drone, wind, chimes, thunder boom, heartbeat)
"""

import json
import math
import random
import shutil
import struct
import subprocess
import sys
import urllib.request
import wave
from pathlib import Path

SAMPLE_RATE = 44100
FPS = 30
TOTAL_DURATION = 30.2

PIPER_PRATHAM_ONNX = (
    "https://huggingface.co/rhasspy/piper-voices/resolve/main/"
    "hi/hi_IN/pratham/medium/hi_IN-pratham-medium.onnx"
)

PART1_TEXT = (
    "आज की ये कहानी सुनकर शायद आप रात को लाइट बंद करने से भी डरें। "
    "एक सुनसान घाटी में, दो दोस्तों का सामना हुआ एक ऐसे साये से, जो रूह निगल सकता था। "
    "ऐसी कहानियों के लिए अभी सब्सक्राइब करें!"
)
PART2_TEXT = (
    "साल दो हज़ार उन्नीस। कोहरे से ढके इस गाँव के बुज़ुर्गों की एक ही चेतावनी थी। "
    "रात होने पर, पत्थर के घेरे के पास, कभी मत जाना।"
)

PART1_TARGET_MAX = 15.85
PART2_TARGET_MAX = 10.65
PART2_OFFSET = 19.30


def run(cmd: list[str], input_text: str | None = None) -> None:
    print("+", " ".join(cmd), flush=True)
    subprocess.run(
        cmd,
        input=input_text,
        text=input_text is not None,
        check=True,
    )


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


def read_mono_wav(path: Path) -> tuple[list[float], int]:
    with wave.open(str(path), "rb") as wf:
        assert wf.getnchannels() == 1
        assert wf.getsampwidth() == 2
        sr = wf.getframerate()
        raw = wf.readframes(wf.getnframes())
        count = len(raw) // 2
        vals = struct.unpack(f"<{count}h", raw)
        return [v / 32768.0 for v in vals], sr


def wav_duration(path: Path) -> float:
    with wave.open(str(path), "rb") as wf:
        return wf.getnframes() / float(wf.getframerate())


def ensure_piper_pratham(models_dir: Path) -> Path:
    models_dir.mkdir(parents=True, exist_ok=True)
    onnx_path = models_dir / "hi_IN-pratham-medium.onnx"
    json_path = models_dir / "hi_IN-pratham-medium.onnx.json"
    for url, dest in ((PIPER_PRATHAM_ONNX, onnx_path), (f"{PIPER_PRATHAM_ONNX}.json", json_path)):
        if not dest.exists():
            print(f"Downloading {dest.name}...", flush=True)
            urllib.request.urlretrieve(url, dest)
    return onnx_path


def synth_piper_or_edge(text: str, onnx_path: Path, raw_wav: Path) -> None:
    piper_bin = shutil.which("piper")
    try:
        cmd = [piper_bin] if piper_bin else [sys.executable, "-m", "piper"]
        cmd += ["--model", str(onnx_path), "--output_file", str(raw_wav)]
        run(cmd, input_text=text.strip() + "\n")
        if raw_wav.exists() and raw_wav.stat().st_size > 2000:
            return
    except Exception as exc:
        print(f"Piper failed ({exc}), falling back to edge-tts...", flush=True)

    tmp_mp3 = raw_wav.with_suffix(".edge.mp3")
    run([
        "edge-tts",
        "--voice", "hi-IN-MadhurNeural",
        "--pitch=-4Hz",
        "--rate=+10%",
        "--text", text,
        "--write-media", str(tmp_mp3),
    ])
    run(["ffmpeg", "-y", "-i", str(tmp_mp3), "-ar", "22050", "-ac", "1", str(raw_wav)])


def sculpt_unique_horror_voice(raw_wav: Path, out_wav: Path, max_dur: float) -> None:
    """Apply 0.87x vocal-tract formant shift + chest EQ + whisper layer, fitting inside max_dur."""
    with wave.open(str(raw_wav), "rb") as wf:
        src_sr = wf.getframerate()
        raw_dur = wf.getnframes() / float(src_sr)

    formant_factor = 0.87
    shifted_dur = raw_dur / formant_factor
    # Ensure speech comfortably fits inside target slot without rushing
    tempo = max(1.0, shifted_dur / max_dur)
    tempo = min(1.35, round(tempo, 3))
    print(f"Voice timing: raw={raw_dur:.2f}s, formant={formant_factor}, tempo={tempo:.3f} -> ~{shifted_dur/tempo:.2f}s")

    voice_filter = (
        f"asetrate={src_sr}*{formant_factor},"
        "aresample=44100,"
        f"atempo={tempo},"
        "highpass=f=75,"
        "equalizer=f=130:t=q:w=1.1:g=5.5,"
        "equalizer=f=430:t=q:w=1.3:g=-3.0,"
        "equalizer=f=2800:t=q:w=1.3:g=3.6,"
        "equalizer=f=5600:t=q:w=1.5:g=2.2,"
        "asplit=2[vmain][vwet];"
        "[vwet]highpass=f=1600,aecho=0.75:0.82:24|48:0.22|0.14,volume=0.20[wout];"
        "[vmain][wout]amix=inputs=2:duration=first:normalize=0,"
        "aecho=0.8:0.88:34:0.14,"
        "acompressor=threshold=-18dB:ratio=3.2:attack=8:release=110,"
        "volume=1.25"
    )
    run(["ffmpeg", "-y", "-i", str(raw_wav), "-af", voice_filter, "-ac", "1", "-ar", "44100", str(out_wav)])


def synth_horror_bgm(out_wav: Path, duration: float) -> None:
    """Pure-Python cinematic horror ambience: sub-bass drone, cold wind, chimes, boom, heartbeat."""
    rng = random.Random(42)
    n = int(duration * SAMPLE_RATE)
    buf = [0.0] * n
    lp1 = 0.0
    lp2 = 0.0

    for i in range(n):
        t = i / SAMPLE_RATE
        drone_env = min(1.0, t / 1.2)
        drone = (
            0.22 * math.sin(2 * math.pi * 55.0 * t)
            + 0.14 * math.sin(2 * math.pi * 58.2 * t + 0.4)
            + 0.07 * math.sin(2 * math.pi * 110.0 * t + 0.8 * math.sin(2 * math.pi * 0.23 * t))
        ) * drone_env

        white = rng.uniform(-1.0, 1.0)
        lp1 += 0.035 * (white - lp1)
        lp2 += 0.018 * (lp1 - lp2)
        gust = 0.55 + 0.45 * math.sin(2 * math.pi * 0.16 * t + 0.7)
        wind_boost = 1.45 if t >= 19.0 else 0.9
        wind = lp2 * 0.48 * gust * wind_boost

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

        ding = 0.0
        if 12.65 <= t < 13.8:
            dt = t - 12.65
            ding = math.exp(-dt * 5.2) * 0.22 * (
                math.sin(2 * math.pi * 1318.5 * dt) + 0.4 * math.sin(2 * math.pi * 2637.0 * dt)
            )

        bumper = 0.0
        if 15.1 <= t < 16.25:
            dt = t - 15.1
            prog = dt / 1.15
            freq = 90.0 + 380.0 * (prog ** 2)
            bumper += (prog ** 1.8) * 0.28 * math.sin(2 * math.pi * freq * dt)
        if 16.20 <= t < 19.5:
            dt = t - 16.20
            f_boom = 95.0 * math.exp(-dt * 2.6) + 34.0
            boom_env = math.exp(-dt * 1.55) * min(1.0, dt / 0.008)
            bumper += boom_env * 0.65 * math.sin(2 * math.pi * f_boom * dt)
            bumper += math.exp(-dt * 2.4) * 0.25 * lp1

        hb = 0.0
        for beat_t in (17.2, 17.52, 18.2, 18.52, 27.0, 27.32, 28.2, 28.52):
            if beat_t <= t < beat_t + 0.28:
                dt = t - beat_t
                f_hb = 68.0 * math.exp(-dt * 10.0) + 36.0
                hb += math.exp(-dt * 14.0) * 0.42 * math.sin(2 * math.pi * f_hb * dt)

        tail = max(0.0, (duration - t) / 0.8) if t > duration - 0.8 else 1.0
        val = (drone + wind + chime + ding + bumper + hb) * tail
        buf[i] = max(-0.95, min(0.95, val))

    write_mono_wav(out_wav, buf)


def build_rhubarb_lipsync_js(voice_wav: Path, out_js: Path, duration: float) -> None:
    """
    Runs DanielSWolf/rhubarb-lip-sync (--recognizer phonetic) to get 3-stage
    cartoon mouth cues: 0=closed (X/A/B), 1=mid-open (E/F/H), 2=wide (C/D/G).
    Falls back to RMS energy if rhubarb binary is absent.
    """
    total_frames = int(round(duration * FPS))
    frames = [0] * total_frames

    rhubarb_bin = shutil.which("rhubarb")
    rhubarb_json = voice_wav.with_suffix(".rhubarb.json")
    if rhubarb_bin:
        try:
            run([
                rhubarb_bin,
                "-f", "json",
                "--recognizer", "phonetic",
                "-o", str(rhubarb_json),
                str(voice_wav),
            ])
            data = json.loads(rhubarb_json.read_text(encoding="utf-8"))
            shape_map = {
                "X": 0, "A": 0, "B": 1,
                "E": 1, "F": 1, "H": 1,
                "C": 2, "D": 2, "G": 2,
            }
            for cue in data.get("mouthCues", []):
                f0 = max(0, int(round(cue["start"] * FPS)))
                f1 = min(total_frames, int(round(cue["end"] * FPS)))
                val = shape_map.get(cue["value"], 1)
                for f in range(f0, f1):
                    frames[f] = val
            out_js.write_text(f"window.LIPSYNC_FRAMES = {json.dumps(frames)};\n", encoding="utf-8")
            print(f"Wrote {len(frames)} Rhubarb phonetic lip-sync frames to {out_js}")
            return
        except Exception as exc:
            print(f"Rhubarb failed ({exc}); using RMS fallback...", flush=True)

    samples, sr = read_mono_wav(voice_wav)
    spf = sr // FPS
    energies = []
    for f in range(total_frames):
        chunk = samples[f * spf : (f + 1) * spf]
        rms = math.sqrt(sum(x * x for x in chunk) / max(1, len(chunk))) if chunk else 0.0
        energies.append(rms)
    peak = max(energies) if energies else 1.0
    for i, e in enumerate(energies):
        norm = e / max(1e-6, peak)
        frames[i] = 2 if norm > 0.35 else (1 if norm > 0.09 else 0)
    out_js.write_text(f"window.LIPSYNC_FRAMES = {json.dumps(frames)};\n", encoding="utf-8")
    print(f"Wrote {len(frames)} RMS lip-sync frames to {out_js}")


def main() -> None:
    project_dir = Path(__file__).resolve().parent
    assets_dir = project_dir / "assets"
    models_dir = project_dir.parent / "models"
    assets_dir.mkdir(parents=True, exist_ok=True)

    onnx_path = ensure_piper_pratham(models_dir)

    raw_p1 = assets_dir / "tmp_raw_p1.wav"
    raw_p2 = assets_dir / "tmp_raw_p2.wav"
    p1_wav = assets_dir / "tmp_p1.wav"
    p2_wav = assets_dir / "tmp_p2.wav"
    voice_only_wav = assets_dir / "voice_only.wav"
    bgm_wav = assets_dir / "bgm_sfx.wav"
    final_wav = assets_dir / "horror_mix.wav"
    lipsync_js = assets_dir / "lipsync.js"

    synth_piper_or_edge(PART1_TEXT, onnx_path, raw_p1)
    synth_piper_or_edge(PART2_TEXT, onnx_path, raw_p2)

    sculpt_unique_horror_voice(raw_p1, p1_wav, PART1_TARGET_MAX)
    sculpt_unique_horror_voice(raw_p2, p2_wav, PART2_TARGET_MAX)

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

    build_rhubarb_lipsync_js(voice_only_wav, lipsync_js, TOTAL_DURATION)
    synth_horror_bgm(bgm_wav, TOTAL_DURATION)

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

    for tmp in (raw_p1, raw_p2, p1_wav, p2_wav, voice_only_wav, bgm_wav):
        if tmp.exists():
            tmp.unlink()
    rhubarb_json = voice_only_wav.with_suffix(".rhubarb.json")
    if rhubarb_json.exists():
        rhubarb_json.unlink()

    print("Done! Built", final_wav)


if __name__ == "__main__":
    main()
