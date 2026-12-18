# Free Cloud & Local Video Studio

Open-source, zero-license-fee automated video pipeline combining:
- **Piper TTS** — fast local/cloud neural voiceover
- **Auto-Editor** — automatic silence & dead-air removal (with FFmpeg fallback)
- **Faster-Whisper** — word-level transcription & `.srt` / `.json` timestamps
- **HyperFrames + GSAP** — Apache 2.0 HTML/CSS/GSAP motion-graphics rendering
- **FFmpeg** — final MP4 encoding and muxing

---

## Option 1: Free Cloud Rendering on GitHub Actions (Unlimited on Public Repos)

1. Push this `video-studio` folder to a GitHub repository:
   ```bash
   cd /data/user/0/ai.antigem/files/home/projects/video-studio
   git init
   git add .
   git commit -m "Initial free cloud video studio"
   git branch -M main
   git remote add origin https://github.com/<YOUR_USER>/<YOUR_REPO>.git
   git push -u origin main
   ```
2. On GitHub, open **Actions → Free Cloud Video Render → Run workflow**.
3. Enter your **title**, **script text**, **resolution** (`1080p`, `portrait`, or `4k`), **Piper voice**, and **Whisper model**.
4. When the job finishes (~2–3 mins), download **`rendered-video`** from the workflow run's **Artifacts** (`final_video.mp4`, `captions.srt`, `captions.json`).

---

## Option 2: Free Cloud Rendering on Google Colab (with Optional T4 GPU)

1. Push this repo to GitHub (or upload `colab/Free_Cloud_Video_Pipeline.ipynb` + `scripts/cloud_pipeline.py` to Google Colab).
2. In Colab, clone your repo to `/content/video-studio`, open `colab/Free_Cloud_Video_Pipeline.ipynb`, and run all cells to render and download `final_video.mp4`.

---

## Local Usage (Termux)

Local HyperFrames (`hyperframes@0.10.46`) and GSAP (`gsap@3.15.1`) are installed in this directory:
```bash
pnpm exec hyperframes --help
```
To render locally on Termux, you will also need `ffmpeg` and `chromium` installed once the Termux `apt` lock is free.
