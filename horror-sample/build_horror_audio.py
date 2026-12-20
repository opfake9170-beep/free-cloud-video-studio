#!/usr/bin/env python3
"""
Builds the 30-second Scary-Pumpkin-style multi-character Hindi horror audio mix:
  - Open-source GitHub voice tool: rhasspy/piper (hi_IN-rohan-medium + hi_IN-pratham-medium)
    with distinct character formant profiles (Rohan, Narrator, Old Elder)
  - Open-source GitHub 2D animation tool: DanielSWolf/rhubarb-lip-sync (phonetic mouth cues)
  - Procedural horror SFX & ambience: heartbeat, creaking cabin door, hollow footsteps,
    bumper chime, Himalayan wind, thunder rumble, rising horror screech & jumpscare boom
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

PIPER_VOICES = {
    "pratham": (
        "https://huggingface.co/rhasspy/piper-voices/resolve/main/"
        "hi/hi_IN/pratham/medium/hi_IN-pratham-medium.onnx"
    ),
    "rohan": (
        "https://huggingface.co/rhasspy/piper-voices/resolve/main/"
        "hi/hi_IN/rohan/medium/hi_IN-rohan-medium.onnx"
    ),
}

# Multi-character dramatic lines timed to exact Scary Pumpkin shot cuts
SEGMENTS = [
    {
        "id": "rohan_cold_open",
        "voice": "rohan",
        "text": "रुको! दरवाज़े के बाहर... कोई खड़ा है!",
        "start": 2.75,
        "max_dur": 2.70,
        "formant": 0.96,
        "reverb": "aecho=0.75:0.85:28:0.18",
    },
    {
        "id": "narrator_intro",
        "voice": "pratham",
        "text": "दो हज़ार उन्नीस की एक शाम। रोहन और कबीर, इस सुनसान पहाड़ी गाँव पहुँचे।",
        "start": 10.30,
        "max_dur": 5.70,
        "formant": 0.85,
        "reverb": "aecho=0.8:0.88:36:0.15",
    },
    {
        "id": "elder_warning",
        "voice": "pratham",
        "text": "सूरज डूबने के बाद... उस पत्थर के घेरे के पास, कभी मत जाना!",
        "start": 16.35,
        "max_dur": 4.10,
        "formant": 0.77,
        "reverb": "aecho=0.8:0.88:42:0.20",
    },
    {
        "id": "narrator_climax",
        "voice": "pratham",
        "text": "मगर दोनों ने बात अनसुनी कर दी। और अंधेरे से... वो साया बाहर निकल आया!",
        "start": 20.80,
        "max_dur": 5.80,
        "formant": 0.84,
        "reverb": "aecho=0.8:0.88:38:0.18",
    },
]


def run(cmd: list[str], input_text: str | None = None) -> None:
    print("+", " ".join(cmd), flush=True)
    subprocess.run(cmd, input=input_text, text=input_text is not None, check=True)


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
        sr = wf.getframerate()
        raw = wf.readframes(wf.getnframes())
        count = len(raw) // 2
        vals = struct.unpack(f"<{count}h", raw)
        return [v / 32768.0 for v in vals], sr


def ensure_piper_models(models_dir: Path) -> dict[str, Path]:
    models_dir.mkdir(parents=True, exist_ok=True)
    paths: dict[str, Path] = {}
    for key, onnx_url in PIPER_VOICES.items():
        onnx_path = models_dir / f"hi_IN-{key}-medium.onnx"
        json_path = models_dir / f"hi_IN-{key}-medium.onnx.json"
        for url, dest in ((onnx_url, onnx_path), (f"{onnx_url}.json", json_path)):
            if not dest.exists():
                print(f"Downloading {dest.name}...", flush=True)
                urllib.request.urlretrieve(url, dest)
        paths[key] = onnx_path
    return paths


def synth_segment(seg: dict, onnx_path: Path, out_wav: Path) -> None:
    raw_wav = out_wav.with_suffix(".raw.wav")
    piper_bin = shutil.which("piper")
    used_piper = False
    try:
        cmd = [piper_bin] if piper_bin else [sys.executable, "-m", "piper"]
        cmd += ["--model", str(onnx_path), "--length_scale", "1.06", "--output_file", str(raw_wav)]
        run(cmd, input_text=seg["text"].strip() + "\n")
        if raw_wav.exists() and raw_wav.stat().st_size > 2000:
            used_piper = True
    except Exception as exc:
        print(f"Piper failed for {seg['id']} ({exc}); falling back to edge-tts...", flush=True)

    if not used_piper:
        tmp_mp3 = out_wav.with_suffix(".edge.mp3")
        run([
            "edge-tts",
            "--voice", "hi-IN-MadhurNeural",
            "--pitch=-4Hz",
            "--rate=+4%",
            "--text", seg["text"],
            "--write-media", str(tmp_mp3),
        ])
        run(["ffmpeg", "-y", "-i", str(tmp_mp3), "-ar", "22050", "-ac", "1", str(raw_wav)])
        if tmp_mp3.exists():
            tmp_mp3.unlink()

    with wave.open(str(raw_wav), "rb") as wf:
        src_sr = wf.getframerate()
        raw_dur = wf.getnframes() / float(src_sr)

    ff = seg["formant"]
    shifted_dur = raw_dur / ff
    tempo = max(0.96, min(1.38, round(shifted_dur / seg["max_dur"], 3)))
    print(f"[{seg['id']}] raw={raw_dur:.2f}s formant={ff} tempo={tempo} -> ~{shifted_dur/tempo:.2f}s")

    flt = (
        f"asetrate={src_sr}*{ff},"
        "aresample=44100,"
        f"atempo={tempo},"
        "highpass=f=75,"
        "equalizer=f=135:t=q:w=1.1:g=5.0,"
        "equalizer=f=430:t=q:w=1.3:g=-3.0,"
        "equalizer=f=2800:t=q:w=1.3:g=3.5,"
        f"{seg['reverb']},"
        "acompressor=threshold=-18dB:ratio=3.0:attack=8:release=110,"
        "volume=1.28"
    )
    run(["ffmpeg", "-y", "-i", str(raw_wav), "-af", flt, "-ac", "1", "-ar", "44100", str(out_wav)])
    if raw_wav.exists():
        raw_wav.unlink()


def synth_horror_sfx_bgm(out_wav: Path, duration: float) -> None:
    """
    Rich Scary-Pumpkin style procedural soundscape:
    - Heartbeats during Content Warning (0-2.5s)
    - Wooden door creak & creeping footsteps in Cold Open (4.5-7.4s)
    - Haunted Lantern bumper chime & sub-boom (7.5-10.2s)
    - Cold Himalayan wind + eerie minor drone (10.2-24.5s)
    - Thunder rumble + rising horror screech + jumpscare boom (24.5-30.2s)
    """
    rng = random.Random(101)
    n = int(duration * SAMPLE_RATE)
    buf = [0.0] * n
    lp1 = 0.0
    lp2 = 0.0

    for i in range(n):
        t = i / SAMPLE_RATE

        # 1. Sub-bass tension drone
        drone = (
            0.18 * math.sin(2 * math.pi * 52.0 * t)
            + 0.13 * math.sin(2 * math.pi * 55.1 * t + 0.3)
            + 0.06 * math.sin(2 * math.pi * 104.0 * t)
        ) * min(1.0, t / 0.8)

        # 2. Filtered wind / dark room tone
        white = rng.uniform(-1.0, 1.0)
        lp1 += 0.038 * (white - lp1)
        lp2 += 0.016 * (lp1 - lp2)
        gust = 0.55 + 0.45 * math.sin(2 * math.pi * 0.22 * t + 0.5)
        wind = lp2 * 0.44 * gust * (1.4 if t >= 10.2 else 0.75)

        # 3. Heartbeat pulses (Content Warning 0.4/1.4s + Climax 24.8/25.8s)
        hb = 0.0
        for bt in (0.45, 0.76, 1.45, 1.76, 24.8, 25.12, 25.8, 26.12):
            if bt <= t < bt + 0.26:
                dt = t - bt
                f_hb = 72.0 * math.exp(-dt * 11.0) + 34.0
                hb += math.exp(-dt * 13.0) * 0.48 * math.sin(2 * math.pi * f_hb * dt)

        # 4. Creaking wooden door groan (4.9s - 6.0s)
        creak = 0.0
        if 4.9 <= t < 6.05:
            dt = t - 4.9
            f_cr = 185.0 + 95.0 * math.sin(dt * 3.8) + 12.0 * math.sin(dt * 42.0)
            env = math.sin(math.pi * dt / 1.15)
            creak = env * 0.20 * (
                math.sin(2 * math.pi * f_cr * dt)
                + 0.45 * math.sin(2 * math.pi * f_cr * 2.02 * dt)
            )

        # 5. Creeping footsteps (5.8s, 6.4s, 7.0s)
        steps = 0.0
        for st in (5.8, 6.4, 7.0):
            if st <= t < st + 0.18:
                dt = t - st
                steps += math.exp(-dt * 22.0) * 0.36 * (
                    math.sin(2 * math.pi * 88.0 * dt) + 0.4 * lp1
                )

        # 6. Night Lantern Bumper Impact Boom + Spooky Chime (7.5s - 10.2s)
        bumper = 0.0
        if 7.50 <= t < 10.2:
            dt = t - 7.50
            f_boom = 96.0 * math.exp(-dt * 2.7) + 34.0
            bumper += math.exp(-dt * 1.6) * min(1.0, dt / 0.01) * 0.62 * math.sin(2 * math.pi * f_boom * dt)
            # Ghostly bell chime
            bumper += math.exp(-dt * 1.3) * 0.22 * (
                math.sin(2 * math.pi * 523.25 * dt) + 0.5 * math.sin(2 * math.pi * 783.99 * dt)
            )

        # 7. Distant Thunder Rumble (20.6s - 23.2s)
        thunder = 0.0
        if 20.6 <= t < 23.4:
            dt = t - 20.6
            thunder = math.exp(-dt * 1.1) * min(1.0, dt / 0.12) * 0.42 * lp1

        # 8. Jumpscare Riser (26.2s -> 27.15s) & Kaali Daayan Scream/Boom (27.15s -> 29.6s)
        scare = 0.0
        if 26.2 <= t < 27.15:
            dt = t - 26.2
            p = dt / 0.95
            scare += (p ** 1.7) * 0.30 * math.sin(2 * math.pi * (140.0 + 720.0 * p * p) * dt)
        if 27.15 <= t < 29.7:
            dt = t - 27.15
            f_j = 110.0 * math.exp(-dt * 3.0) + 32.0
            scare += math.exp(-dt * 1.4) * min(1.0, dt / 0.006) * 0.72 * math.sin(2 * math.pi * f_j * dt)
            # Dissonant metallic horror sting
            scare += math.exp(-dt * 1.8) * 0.22 * (
                math.sin(2 * math.pi * 622.25 * dt) + math.sin(2 * math.pi * 659.25 * dt)
            )

        tail = max(0.0, (duration - t) / 0.55) if t > duration - 0.55 else 1.0
        val = (drone + wind + hb + creak + steps + bumper + thunder + scare) * tail
        buf[i] = max(-0.95, min(0.95, val))

    write_mono_wav(out_wav, buf)


def build_rhubarb_lipsync_js(voice_wav: Path, out_js: Path, duration: float) -> None:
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
            shape_map = {"X": 0, "A": 0, "B": 1, "E": 1, "F": 1, "H": 1, "C": 2, "D": 2, "G": 2}
            for cue in data.get("mouthCues", []):
                f0 = max(0, int(round(cue["start"] * FPS)))
                f1 = min(total_frames, int(round(cue["end"] * FPS)))
                val = shape_map.get(cue["value"], 1)
                for f in range(f0, f1):
                    frames[f] = val
            out_js.write_text(f"window.LIPSYNC_FRAMES = {json.dumps(frames)};\n", encoding="utf-8")
            print(f"Wrote {len(frames)} Rhubarb cues to {out_js}")
            return
        except Exception as exc:
            print(f"Rhubarb failed ({exc}); RMS fallback...", flush=True)

    samples, sr = read_mono_wav(voice_wav)
    spf = sr // FPS
    energies = [
        math.sqrt(sum(x * x for x in samples[f * spf : (f + 1) * spf]) / max(1, len(samples[f * spf : (f + 1) * spf])))
        for f in range(total_frames)
    ]
    peak = max(energies) if energies else 1.0
    for i, e in enumerate(energies):
        norm = e / max(1e-6, peak)
        frames[i] = 2 if norm > 0.35 else (1 if norm > 0.09 else 0)
    out_js.write_text(f"window.LIPSYNC_FRAMES = {json.dumps(frames)};\n", encoding="utf-8")


def main() -> None:
    project_dir = Path(__file__).resolve().parent
    assets_dir = project_dir / "assets"
    models_dir = project_dir.parent / "models"
    assets_dir.mkdir(parents=True, exist_ok=True)

    models = ensure_piper_models(models_dir)
    seg_wavs: list[tuple[dict, Path]] = []
    for seg in SEGMENTS:
        wav_path = assets_dir / f"tmp_{seg['id']}.wav"
        synth_segment(seg, models[seg["voice"]], wav_path)
        seg_wavs.append((seg, wav_path))

    # Mix all character & narrator speech tracks onto exact 30.2s timeline
    voice_only_wav = assets_dir / "voice_only.wav"
    inputs: list[str] = []
    filters: list[str] = []
    labels: list[str] = []
    for idx, (seg, wpath) in enumerate(seg_wavs):
        inputs += ["-i", str(wpath)]
        delay_ms = int(round(seg["start"] * 1000))
        lbl = f"s{idx}"
        filters.append(f"[{idx}:a]adelay={delay_ms}|{delay_ms}[{lbl}]")
        labels.append(f"[{lbl}]")

    fc = (
        ";".join(filters)
        + f";{''.join(labels)}amix=inputs={len(seg_wavs)}:duration=longest:normalize=0,"
        + f"apad=whole_dur={TOTAL_DURATION}[vout]"
    )
    run([
        "ffmpeg", "-y",
        *inputs,
        "-filter_complex", fc,
        "-map", "[vout]",
        "-t", str(TOTAL_DURATION),
        "-ar", "44100", "-ac", "1",
        str(voice_only_wav),
    ])

    lipsync_js = assets_dir / "lipsync.js"
    build_rhubarb_lipsync_js(voice_only_wav, lipsync_js, TOTAL_DURATION)

    bgm_wav = assets_dir / "bgm_sfx.wav"
    synth_horror_sfx_bgm(bgm_wav, TOTAL_DURATION)

    final_wav = assets_dir / "horror_mix.wav"
    run([
        "ffmpeg", "-y",
        "-i", str(voice_only_wav),
        "-i", str(bgm_wav),
        "-filter_complex",
        "[1:a]volume=0.65[bgm];"
        "[bgm][0:a]sidechaincompress=threshold=0.04:ratio=4:attack=25:release=320[ducked];"
        "[0:a][ducked]amix=inputs=2:duration=first:normalize=0,"
        "alimiter=limit=0.95[mix]",
        "-map", "[mix]",
        "-t", str(TOTAL_DURATION),
        "-ar", "44100", "-ac", "2",
        str(final_wav),
    ])

    for _, wpath in seg_wavs:
        if wpath.exists():
            wpath.unlink()
    for tmp in (voice_only_wav, bgm_wav, voice_only_wav.with_suffix(".rhubarb.json")):
        if tmp.exists():
            tmp.unlink()

    print("Done! Built", final_wav)


if __name__ == "__main__":
    main()
