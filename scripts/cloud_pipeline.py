#!/usr/bin/env python3
"""
Free Cloud Video Pipeline:
  Piper TTS -> Auto-Editor -> Faster-Whisper -> HyperFrames + GSAP -> FFmpeg MP4
"""

import argparse
import html
import json
import os
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path


PIPER_VOICES = {
    "en_US-lessac-medium": (
        "https://huggingface.co/rhasspy/piper-voices/resolve/main/"
        "en/en_US/lessac/medium/en_US-lessac-medium.onnx"
    ),
    "en_US-amy-medium": (
        "https://huggingface.co/rhasspy/piper-voices/resolve/main/"
        "en/en_US/amy/medium/en_US-amy-medium.onnx"
    ),
    "en_GB-alan-medium": (
        "https://huggingface.co/rhasspy/piper-voices/resolve/main/"
        "en/en_GB/alan/medium/en_GB-alan-medium.onnx"
    ),
    "hi_IN-rohan-medium": (
        "https://huggingface.co/rhasspy/piper-voices/resolve/main/"
        "hi/hi_IN/rohan/medium/hi_IN-rohan-medium.onnx"
    ),
    "hi_IN-pratham-medium": (
        "https://huggingface.co/rhasspy/piper-voices/resolve/main/"
        "hi/hi_IN/pratham/medium/hi_IN-pratham-medium.onnx"
    ),
    "hi_IN-priyamvada-medium": (
        "https://huggingface.co/rhasspy/piper-voices/resolve/main/"
        "hi/hi_IN/priyamvada/medium/hi_IN-priyamvada-medium.onnx"
    ),
}


def run(cmd: list[str], cwd: Path | None = None, input_text: str | None = None) -> None:
    print(f"+ {' '.join(cmd)}", flush=True)
    subprocess.run(
        cmd,
        cwd=str(cwd) if cwd else None,
        input=input_text,
        text=input_text is not None,
        check=True,
    )


def download_piper_voice(voice_name: str, models_dir: Path) -> Path:
    models_dir.mkdir(parents=True, exist_ok=True)
    if voice_name not in PIPER_VOICES:
        raise ValueError(f"Unknown voice '{voice_name}'. Choose from: {list(PIPER_VOICES)}")

    onnx_url = PIPER_VOICES[voice_name]
    json_url = f"{onnx_url}.json"
    onnx_path = models_dir / f"{voice_name}.onnx"
    json_path = models_dir / f"{voice_name}.onnx.json"

    for url, dest in ((onnx_url, onnx_path), (json_url, json_path)):
        if not dest.exists():
            print(f"Downloading {dest.name}...", flush=True)
            urllib.request.urlretrieve(url, dest)
    return onnx_path


def generate_edge_voiceover(text: str, voice_name: str, rate: str, out_wav: Path) -> None:
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    tmp_mp3 = out_wav.with_suffix(".edge.mp3")
    edge_bin = shutil.which("edge-tts")
    base_cmd = [edge_bin] if edge_bin else [sys.executable, "-m", "edge_tts"]
    cmd = base_cmd + [
        "--voice",
        voice_name,
        f"--rate={rate}",
        "--text",
        text.strip(),
        "--write-media",
        str(tmp_mp3),
    ]
    run(cmd)
    run([
        "ffmpeg",
        "-y",
        "-i",
        str(tmp_mp3),
        "-ar",
        "44100",
        "-ac",
        "1",
        str(out_wav),
    ])


def generate_voiceover(
    text: str,
    tts_engine: str,
    voice_name: str,
    rate: str,
    models_dir: Path,
    out_wav: Path,
) -> None:
    if tts_engine == "edge":
        try:
            generate_edge_voiceover(text, voice_name, rate, out_wav)
            return
        except Exception as exc:
            print(f"edge-tts failed ({exc}); falling back to Piper...", flush=True)
            if voice_name not in PIPER_VOICES:
                voice_name = "hi_IN-rohan-medium"

    out_wav.parent.mkdir(parents=True, exist_ok=True)
    onnx_path = download_piper_voice(voice_name, models_dir)
    piper_bin = shutil.which("piper")
    if piper_bin:
        cmd = [piper_bin, "--model", str(onnx_path), "--output_file", str(out_wav)]
    else:
        cmd = [sys.executable, "-m", "piper", "--model", str(onnx_path), "--output_file", str(out_wav)]
    run(cmd, input_text=text.strip() + "\n")


def trim_silence(raw_wav: Path, clean_wav: Path) -> None:
    clean_wav.parent.mkdir(parents=True, exist_ok=True)
    auto_editor = shutil.which("auto-editor")
    if auto_editor:
        try:
            run([
                auto_editor,
                str(raw_wav),
                "--margin",
                "0.12s",
                "--silent-speed",
                "99999",
                "--video-speed",
                "1",
                "--output",
                str(clean_wav),
            ])
            if clean_wav.exists() and clean_wav.stat().st_size > 0:
                return
        except subprocess.CalledProcessError as exc:
            print(f"auto-editor fallback to FFmpeg silenceremove ({exc})", flush=True)

    run([
        "ffmpeg",
        "-y",
        "-i",
        str(raw_wav),
        "-af",
        "silenceremove=start_periods=1:start_silence=0.1:start_threshold=-45dB:"
        "stop_periods=-1:stop_duration=0.25:stop_threshold=-45dB",
        str(clean_wav),
    ])


def probe_duration(media_path: Path) -> float:
    out = subprocess.check_output(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(media_path),
        ],
        text=True,
    ).strip()
    return float(out)


def fmt_srt_time(seconds: float) -> str:
    ms = max(0, int(round(seconds * 1000)))
    hrs, ms = divmod(ms, 3_600_000)
    mins, ms = divmod(ms, 60_000)
    secs, ms = divmod(ms, 1_000)
    return f"{hrs:02d}:{mins:02d}:{secs:02d},{ms:03d}"


def transcribe_words(audio_path: Path, model_size: str, out_json: Path, out_srt: Path) -> list[dict]:
    from faster_whisper import WhisperModel

    device = "cuda" if os.environ.get("USE_CUDA") == "1" else "cpu"
    compute_type = "float16" if device == "cuda" else "int8"
    model = WhisperModel(model_size, device=device, compute_type=compute_type)
    segments, _ = model.transcribe(str(audio_path), word_timestamps=True)

    words: list[dict] = []
    srt_lines: list[str] = []
    idx = 1

    for seg in segments:
        seg_text = seg.text.strip()
        if seg_text:
            srt_lines.append(
                f"{idx}\n{fmt_srt_time(seg.start)} --> {fmt_srt_time(seg.end)}\n{seg_text}\n"
            )
            idx += 1
        if seg.words:
            for w in seg.words:
                token = w.word.strip()
                if token:
                    words.append({
                        "word": token,
                        "start": round(float(w.start), 3),
                        "end": round(float(w.end), 3),
                    })

    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(words, indent=2), encoding="utf-8")
    out_srt.write_text("\n".join(srt_lines), encoding="utf-8")
    return words


def group_captions(words: list[dict], max_words: int = 5) -> list[dict]:
    phrases: list[dict] = []
    for i in range(0, len(words), max_words):
        chunk = words[i : i + max_words]
        if not chunk:
            continue
        phrases.append({
            "start": chunk[0]["start"],
            "end": chunk[-1]["end"],
            "words": chunk,
        })
    return phrases


def write_composition(
    project_dir: Path,
    title: str,
    audio_rel_path: str,
    duration: float,
    words: list[dict],
    width: int,
    height: int,
) -> Path:
    phrases = group_captions(words, max_words=4 if width < height else 6)
    phrases_json = json.dumps(phrases)
    safe_title = html.escape(title)
    total_duration = round(duration + 0.6, 2)
    is_portrait = height > width
    title_size = 64 if is_portrait else 76
    caption_size = 54 if is_portrait else 58

    html_content = f"""<!doctype html>
<html lang="en">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width={width}, height={height}" />
    <script src="https://cdn.jsdelivr.net/npm/gsap@3.15.0/dist/gsap.min.js"></script>
    <style>
      :root {{
        --bg-1: #070b14;
        --bg-2: #121c36;
        --accent: #38bdf8;
        --highlight: #facc15;
        --ink: #f8fafc;
      }}
      * {{
        margin: 0;
        padding: 0;
        box-sizing: border-box;
      }}
      html, body {{
        width: {width}px;
        height: {height}px;
        overflow: hidden;
        background: var(--bg-1);
        font-family: Inter, system-ui, -apple-system, sans-serif;
        color: var(--ink);
      }}
      #root {{
        position: relative;
        width: 100%;
        height: 100%;
        background: radial-gradient(circle at 25% 20%, var(--bg-2), var(--bg-1) 70%);
        display: flex;
        flex-direction: column;
        align-items: center;
        justify-content: space-between;
        padding: {140 if is_portrait else 96}px {72 if is_portrait else 120}px;
      }}
      .glow {{
        position: absolute;
        width: 720px;
        height: 720px;
        border-radius: 50%;
        background: radial-gradient(circle, rgba(56, 189, 248, 0.25), transparent 70%);
        top: -180px;
        right: -140px;
        pointer-events: none;
      }}
      .badge {{
        font-size: 24px;
        font-weight: 600;
        letter-spacing: 0.14em;
        text-transform: uppercase;
        color: var(--accent);
        padding: 12px 24px;
        border: 1px solid rgba(56, 189, 248, 0.35);
        border-radius: 999px;
        background: rgba(15, 23, 42, 0.7);
      }}
      .title-wrap {{
        text-align: center;
        max-width: 92%;
        z-index: 2;
      }}
      #title {{
        font-size: {title_size}px;
        font-weight: 800;
        line-height: 1.12;
        letter-spacing: -0.03em;
      }}
      .caption-box {{
        width: 100%;
        min-height: 180px;
        display: flex;
        align-items: center;
        justify-content: center;
        text-align: center;
        z-index: 2;
      }}
      .phrase {{
        position: absolute;
        max-width: {width - 140}px;
        display: flex;
        flex-wrap: wrap;
        justify-content: center;
        gap: 14px;
        font-size: {caption_size}px;
        font-weight: 800;
        line-height: 1.25;
        opacity: 0;
        text-shadow: 0 8px 28px rgba(0, 0, 0, 0.75);
      }}
      .word {{
        color: rgba(248, 250, 252, 0.6);
        display: inline-block;
      }}
      .progress-track {{
        position: absolute;
        left: 0;
        bottom: 0;
        width: 100%;
        height: 10px;
        background: rgba(255, 255, 255, 0.12);
      }}
      #progress-bar {{
        width: 100%;
        height: 100%;
        background: linear-gradient(90deg, var(--accent), var(--highlight));
        transform-origin: left center;
      }}
    </style>
  </head>
  <body>
    <div
      id="root"
      data-composition-id="main"
      data-start="0"
      data-duration="{total_duration}"
      data-width="{width}"
      data-height="{height}"
    >
      <div class="glow" id="glow"></div>
      <div class="badge clip" id="badge" data-start="0" data-duration="{total_duration}">HyperFrames + GSAP</div>
      <div class="title-wrap">
        <h1 id="title" class="clip" data-start="0" data-duration="{total_duration}">{safe_title}</h1>
      </div>
      <div class="caption-box" id="captions"></div>
      <div class="progress-track"><div id="progress-bar"></div></div>
      <audio
        id="voiceover"
        src="{audio_rel_path}"
        data-start="0"
        data-duration="{round(duration, 3)}"
      ></audio>
    </div>

    <script>
      const phrases = {phrases_json};
      const captionsEl = document.getElementById("captions");
      const tl = gsap.timeline({{ paused: true }});

      tl.fromTo("#badge", {{ opacity: 0, y: -24 }}, {{ opacity: 1, y: 0, duration: 0.45, ease: "power3.out" }}, 0);
      tl.fromTo("#title", {{ opacity: 0, y: 30 }}, {{ opacity: 1, y: 0, duration: 0.65, ease: "power3.out" }}, 0.1);
      tl.to("#glow", {{ x: -120, y: 80, duration: {total_duration}, ease: "none" }}, 0);
      tl.fromTo("#progress-bar", {{ scaleX: 0 }}, {{ scaleX: 1, duration: {total_duration}, ease: "none" }}, 0);

      phrases.forEach((phrase, pIdx) => {{
        const pEl = document.createElement("div");
        pEl.className = "phrase";
        pEl.id = `phrase-${{pIdx}}`;

        const wordEls = phrase.words.map((w, wIdx) => {{
          const span = document.createElement("span");
          span.className = "word";
          span.id = `word-${{pIdx}}-${{wIdx}}`;
          span.textContent = w.word;
          pEl.appendChild(span);
          return {{ el: span, data: w }};
        }});

        captionsEl.appendChild(pEl);

        const enterAt = Math.max(0, phrase.start - 0.06);
        const exitAt = phrase.end + 0.12;

        tl.fromTo(pEl, {{ opacity: 0, y: 18 }}, {{ opacity: 1, y: 0, duration: 0.14, ease: "power2.out" }}, enterAt);
        wordEls.forEach(({{ el, data }}) => {{
          const wDur = Math.max(0.08, data.end - data.start);
          tl.to(el, {{ color: "#facc15", scale: 1.08, duration: 0.08, ease: "power1.out" }}, data.start);
          tl.to(el, {{ color: "#f8fafc", scale: 1.0, duration: 0.12 }}, data.start + wDur);
        }});
        tl.to(pEl, {{ opacity: 0, y: -14, duration: 0.12 }}, exitAt);
      }});

      window.__timelines = window.__timelines || {{}};
      window.__timelines["main"] = tl;
      tl.seek(0);
    </script>
  </body>
</html>
"""
    index_path = project_dir / "index.html"
    index_path.write_text(html_content, encoding="utf-8")
    return index_path


def render_hyperframes(project_dir: Path, output_mp4: Path, resolution: str, fps: int) -> None:
    output_mp4.parent.mkdir(parents=True, exist_ok=True)
    hf_bin = shutil.which("hyperframes")
    if hf_bin:
        cmd = [hf_bin]
    else:
        cmd = ["npx", "--yes", "hyperframes"]

    cmd += [
        "render",
        "--fps",
        str(fps),
        "--output",
        str(output_mp4),
    ]
    if resolution in ("portrait", "landscape", "1080p", "4k", "portrait-4k", "landscape-4k"):
        cmd += ["--resolution", resolution]

    browser_path = os.environ.get("HYPERFRAMES_BROWSER_PATH")
    if browser_path:
        cmd += ["--browser-path", browser_path]

    run(cmd, cwd=project_dir)


def inject_audio_into_existing_html(index_path: Path, audio_rel_path: str, duration: float) -> None:
    import re

    content = index_path.read_text(encoding="utf-8")
    target_dur = round(max(30.0, duration + 0.5), 2)
    content = re.sub(
        r'data-duration="[0-9.]+"',
        f'data-duration="{target_dur}"',
        content,
        count=1,
    )
    audio_tag = (
        f'<audio id="voiceover" src="{audio_rel_path}" '
        f'data-start="0" data-duration="{round(duration, 3)}"></audio>'
    )
    if 'id="voiceover"' in content:
        content = re.sub(
            r'<audio[^>]*id="voiceover"[^>]*>.*?</audio>',
            audio_tag,
            content,
            flags=re.DOTALL,
        )
    else:
        content = content.replace("</body>", f"  {audio_tag}\n  </body>")
    index_path.write_text(content, encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Free Cloud Video Pipeline")
    parser.add_argument("--script-file", type=Path, default=Path("script.txt"))
    parser.add_argument("--text", type=str, default=None)
    parser.add_argument("--audio-file", type=Path, default=None, help="Optional custom voiceover file (skips TTS)")
    parser.add_argument("--title", type=str, default="Automated Cloud Video")
    parser.add_argument("--tts-engine", type=str, default="edge", choices=["edge", "piper"])
    parser.add_argument("--voice", type=str, default="hi-IN-MadhurNeural")
    parser.add_argument("--rate", type=str, default="+10%", help="Edge TTS speaking rate, e.g. +10%% or -5%%")
    parser.add_argument("--whisper-model", type=str, default="base")
    parser.add_argument("--resolution", type=str, default="portrait", choices=["1080p", "portrait", "4k", "landscape", "portrait-4k", "landscape-4k"])
    parser.add_argument("--fps", type=int, default=30)
    parser.add_argument("--preserve-html", action="store_true", help="Keep custom index.html scenes and only attach audio")
    parser.add_argument("--project-dir", type=Path, default=Path("demo"))
    parser.add_argument("--output", type=Path, default=Path("output/final_video.mp4"))
    args = parser.parse_args()

    project_dir = args.project_dir.resolve()
    assets_dir = project_dir / "assets"
    models_dir = Path("models").resolve()

    raw_wav = assets_dir / "voiceover_raw.wav"
    clean_wav = assets_dir / "voiceover_clean.wav"
    captions_json = assets_dir / "captions.json"
    captions_srt = assets_dir / "captions.srt"

    if args.audio_file:
        print(f"1/5 Using custom audio file: {args.audio_file}...")
        assets_dir.mkdir(parents=True, exist_ok=True)
        run(["ffmpeg", "-y", "-i", str(args.audio_file.resolve()), "-ar", "44100", "-ac", "1", str(raw_wav)])
    else:
        text = args.text if args.text else args.script_file.read_text(encoding="utf-8")
        if not text.strip():
            raise ValueError("Script text is empty.")
        print(f"1/5 Generating {args.tts_engine.upper()} TTS voiceover ({args.voice})...")
        generate_voiceover(text, args.tts_engine, args.voice, args.rate, models_dir, raw_wav)

    print("2/5 Removing dead air with Auto-Editor / FFmpeg...")
    trim_silence(raw_wav, clean_wav)

    duration = probe_duration(clean_wav)
    print(f"Audio duration: {duration:.2f}s")

    print("3/5 Transcribing word-level timestamps with Faster-Whisper...")
    words = transcribe_words(clean_wav, args.whisper_model, captions_json, captions_srt)

    width, height = (1080, 1920) if args.resolution == "portrait" else (1920, 1080)
    index_path = project_dir / "index.html"
    if args.preserve_html and index_path.exists():
        print("4/5 Attaching voiceover to existing custom HyperFrames + GSAP scenes...")
        inject_audio_into_existing_html(index_path, "assets/voiceover_clean.wav", duration)
    else:
        print("4/5 Building HyperFrames + GSAP composition...")
        write_composition(
            project_dir=project_dir,
            title=args.title,
            audio_rel_path="assets/voiceover_clean.wav",
            duration=duration,
            words=words,
            width=width,
            height=height,
        )

    print("5/5 Rendering MP4 with HyperFrames + FFmpeg...")
    render_hyperframes(project_dir, args.output.resolve(), args.resolution, args.fps)
    print(f"Done! Output written to: {args.output.resolve()}")


if __name__ == "__main__":
    main()
