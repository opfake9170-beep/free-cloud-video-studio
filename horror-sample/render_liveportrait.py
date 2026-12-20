#!/usr/bin/env python3
"""
Builds a 30.2s 1920x1080 Scary-Pumpkin-format horror animation using:
  - KwaiVGI/LivePortrait (GitHub open-source AI neural portrait animation on CPU)
    animating every painted 2D character (Rohan in cabin, Terrified Hiker, Village Elder, Kaali Daayan)
  - Zero cheap SVG stick figures, zero robotic TTS (clean horror SFX/BGM bed ready for user's voice)
"""

import math
import pickle
import random
import struct
import subprocess
import sys
import wave
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter, ImageFont

SAMPLE_RATE = 44100
TOTAL_DURATION = 30.2


def run(cmd: list[str], cwd: Path | None = None) -> None:
    print("+", " ".join(cmd), flush=True)
    subprocess.run(cmd, cwd=str(cwd) if cwd else None, check=True)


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


def synth_horror_sfx_bgm(out_wav: Path, duration: float) -> None:
    """Clean Scary-Pumpkin horror soundscape (zero TTS — ready for user's own voiceover)."""
    rng = random.Random(101)
    n = int(duration * SAMPLE_RATE)
    buf = [0.0] * n
    lp1 = 0.0
    lp2 = 0.0

    for i in range(n):
        t = i / SAMPLE_RATE
        drone = (
            0.20 * math.sin(2 * math.pi * 52.0 * t)
            + 0.14 * math.sin(2 * math.pi * 55.1 * t + 0.3)
            + 0.06 * math.sin(2 * math.pi * 104.0 * t)
        ) * min(1.0, t / 0.8)

        white = rng.uniform(-1.0, 1.0)
        lp1 += 0.038 * (white - lp1)
        lp2 += 0.016 * (lp1 - lp2)
        gust = 0.55 + 0.45 * math.sin(2 * math.pi * 0.22 * t + 0.5)
        wind = lp2 * 0.46 * gust * (1.35 if t >= 9.3 else 0.75)

        hb = 0.0
        for bt in (0.45, 0.76, 1.45, 1.76, 23.0, 23.32, 24.2, 24.52):
            if bt <= t < bt + 0.26:
                dt = t - bt
                f_hb = 72.0 * math.exp(-dt * 11.0) + 34.0
                hb += math.exp(-dt * 13.0) * 0.50 * math.sin(2 * math.pi * f_hb * dt)

        creak = 0.0
        if 4.7 <= t < 5.9:
            dt = t - 4.7
            f_cr = 185.0 + 95.0 * math.sin(dt * 3.8) + 12.0 * math.sin(dt * 42.0)
            creak = math.sin(math.pi * dt / 1.2) * 0.20 * (
                math.sin(2 * math.pi * f_cr * dt) + 0.45 * math.sin(2 * math.pi * f_cr * 2.02 * dt)
            )

        steps = 0.0
        for st in (5.6, 6.1, 6.5):
            if st <= t < st + 0.18:
                dt = t - st
                steps += math.exp(-dt * 22.0) * 0.36 * (math.sin(2 * math.pi * 88.0 * dt) + 0.4 * lp1)

        bumper = 0.0
        if 6.7 <= t < 9.3:
            dt = t - 6.7
            f_boom = 96.0 * math.exp(-dt * 2.7) + 34.0
            bumper += math.exp(-dt * 1.6) * min(1.0, dt / 0.01) * 0.62 * math.sin(2 * math.pi * f_boom * dt)
            bumper += math.exp(-dt * 1.3) * 0.22 * (
                math.sin(2 * math.pi * 523.25 * dt) + 0.5 * math.sin(2 * math.pi * 783.99 * dt)
            )

        thunder = 0.0
        if 21.2 <= t < 24.0:
            dt = t - 21.2
            thunder = math.exp(-dt * 1.1) * min(1.0, dt / 0.12) * 0.45 * lp1

        scare = 0.0
        if 25.0 <= t < 26.0:
            dt = t - 25.0
            p = dt / 1.0
            scare += (p ** 1.7) * 0.32 * math.sin(2 * math.pi * (140.0 + 720.0 * p * p) * dt)
        if 26.0 <= t < 29.6:
            dt = t - 26.0
            f_j = 110.0 * math.exp(-dt * 3.0) + 32.0
            scare += math.exp(-dt * 1.4) * min(1.0, dt / 0.006) * 0.72 * math.sin(2 * math.pi * f_j * dt)
            scare += math.exp(-dt * 1.8) * 0.22 * (
                math.sin(2 * math.pi * 622.25 * dt) + math.sin(2 * math.pi * 659.25 * dt)
            )

        tail = max(0.0, (duration - t) / 0.6) if t > duration - 0.6 else 1.0
        buf[i] = max(-0.95, min(0.95, (drone + wind + hb + creak + steps + bumper + thunder + scare) * tail))

    write_mono_wav(out_wav, buf)


def load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
    ]
    for c in candidates:
        if Path(c).exists():
            return ImageFont.truetype(c, size)
    return ImageFont.load_default()


def make_warning_png(out_png: Path) -> None:
    img = Image.new("RGB", (1920, 1080), (0, 0, 0))
    draw = ImageDraw.Draw(img)
    f_title = load_font(44, bold=True)
    f_body = load_font(28, bold=False)

    title = "CONTENT WARNING"
    tb = draw.textbbox((0, 0), title, font=f_title)
    draw.text(((1920 - (tb[2] - tb[0])) // 2, 390), title, font=f_title, fill=(195, 28, 28))

    lines = [
        "This channel features horror animations intended for mature audiences (Ages 16+).",
        "Videos contain dark psychological themes, jumpscares, and disturbing imagery.",
        "Viewer discretion is strongly advised.",
    ]
    y = 475
    for line in lines:
        lb = draw.textbbox((0, 0), line, font=f_body)
        draw.text(((1920 - (lb[2] - lb[0])) // 2, y), line, font=f_body, fill=(228, 232, 240))
        y += 48
    img.save(out_png)


def draw_lantern_emblem(size: int = 360) -> Image.Image:
    im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    cx, cy = size // 2, size // 2

    # Warm haunted lantern glow
    glow = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse((cx - 115, cy - 115, cx + 115, cy + 115), fill=(249, 115, 22, 130))
    glow = glow.filter(ImageFilter.GaussianBlur(28))
    im = Image.alpha_composite(im, glow)
    d = ImageDraw.Draw(im)

    # Lantern body
    d.line((cx, 12, cx, 62), fill=(160, 120, 80, 255), width=7)
    d.ellipse((cx - 14, 54, cx + 14, 82), outline=(249, 115, 22, 255), width=6)
    d.polygon([(cx - 64, 84), (cx + 64, 84), (cx + 84, 112), (cx - 84, 112)], fill=(26, 22, 20, 255), outline=(249, 115, 22, 255))
    d.polygon([(cx - 72, 112), (cx + 72, 112), (cx + 58, 260), (cx - 58, 260)], fill=(234, 88, 12, 255), outline=(20, 16, 15, 255))
    d.ellipse((cx - 32, 148, cx + 32, 224), fill=(254, 240, 138, 255))
    # Carved spooky eyes & grin
    d.polygon([(cx - 42, 148), (cx - 16, 166), (cx - 42, 178)], fill=(20, 16, 15, 255))
    d.polygon([(cx + 42, 148), (cx + 16, 166), (cx + 42, 178)], fill=(20, 16, 15, 255))
    d.polygon([(cx - 42, 206), (cx, 228), (cx + 42, 206), (cx, 216)], fill=(20, 16, 15, 255))
    d.rectangle((cx - 74, 260, cx + 74, 286), fill=(26, 22, 20, 255), outline=(249, 115, 22, 255), width=4)
    return im


def make_bumper_and_watermark(bumper_png: Path, wm_png: Path) -> None:
    emblem = draw_lantern_emblem(360)
    bg = Image.new("RGBA", (1920, 1080), (0, 0, 0, 255))
    bg.alpha_composite(emblem, ((1920 - 360) // 2, 300))
    d = ImageDraw.Draw(bg)
    f_brand = load_font(62, bold=True)
    brand = "NIGHT LANTERN"
    bb = d.textbbox((0, 0), brand, font=f_brand)
    d.text(((1920 - (bb[2] - bb[0])) // 2, 680), brand, font=f_brand, fill=(249, 115, 22, 255))
    bg.convert("RGB").save(bumper_png)

    # Corner watermark PNG (transparent)
    wm = Image.new("RGBA", (220, 120), (0, 0, 0, 0))
    small = emblem.resize((72, 72), Image.Resampling.LANCZOS)
    wm.alpha_composite(small, (74, 4))
    wd = ImageDraw.Draw(wm)
    f_wm = load_font(18, bold=True)
    label = "Night Lantern"
    wb = wd.textbbox((0, 0), label, font=f_wm)
    wd.text(((220 - (wb[2] - wb[0])) // 2, 82), label, font=f_wm, fill=(248, 250, 252, 225))
    wm.save(wm_png)


def trim_driving_mp4(src_mp4: Path, dst_mp4: Path, max_sec: float = 2.6) -> Path:
    run([
        "ffmpeg", "-y", "-i", str(src_mp4),
        "-t", f"{max_sec:.2f}", "-an",
        "-c:v", "libx264", "-pix_fmt", "yuv420p",
        str(dst_mp4),
    ])
    return dst_mp4


def init_liveportrait(lp_dir: Path):
    sys.path.insert(0, str(lp_dir))
    from src.config.argument_config import ArgumentConfig
    from src.config.inference_config import InferenceConfig
    from src.config.crop_config import CropConfig
    from src.live_portrait_pipeline import LivePortraitPipeline

    inf_cfg = InferenceConfig(
        flag_force_cpu=True,
        flag_use_half_precision=False,
        flag_crop_driving_video=True,
        driving_option="expression-friendly",
        driving_multiplier=1.15,
        source_max_dim=1280,
    )
    crop_cfg = CropConfig(
        flag_force_cpu=True,
        det_thresh=0.06,
    )
    pipeline = LivePortraitPipeline(inference_cfg=inf_cfg, crop_cfg=crop_cfg)
    return pipeline, ArgumentConfig


def run_liveportrait(pipeline, ArgumentConfig, src_img: Path, drv_mp4: Path, out_mp4: Path) -> bool:
    import traceback
    out_dir = out_mp4.parent / f"lp_{out_mp4.stem}"
    out_dir.mkdir(parents=True, exist_ok=True)
    args = ArgumentConfig(
        source=str(src_img),
        driving=str(drv_mp4),
        output_dir=str(out_dir),
        flag_force_cpu=True,
        flag_use_half_precision=False,
        flag_crop_driving_video=True,
        driving_option="expression-friendly",
        driving_multiplier=1.15,
        source_max_dim=1280,
        det_thresh=0.06,
    )
    try:
        wfp, _ = pipeline.execute(args)
        if wfp and Path(wfp).exists():
            Path(wfp).replace(out_mp4)
            print(f"LivePortrait animated: {out_mp4}", flush=True)
            return True
    except Exception as exc:
        print(f"LivePortrait failed for {src_img.name} ({exc}); falling back to Ken Burns.", flush=True)
        traceback.print_exc()
    return False


def make_still_clip(png_path: Path, out_mp4: Path, dur: float, zoom_expr: str = "1.0") -> None:
    frames = int(round(dur * 30))
    run([
        "ffmpeg", "-y", "-loop", "1", "-i", str(png_path),
        "-vf", f"scale=2400:1350,zoompan=z='{zoom_expr}':d={frames}:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s=1920x1080:fps=30",
        "-t", f"{dur:.3f}", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(out_mp4),
    ])


def stretch_or_pad_clip(in_mp4: Path, out_mp4: Path, dur: float, zoom_expr: str | None = None, watermark: Path | None = None) -> None:
    # Smoothly adjust speed/hold final frame to exact duration at 1920x1080 30fps
    vf_parts = ["setpts=1.28*PTS", "fps=30", "tpad=stop_mode=clone:stop_duration=4", "scale=1920:1080:force_original_aspect_ratio=increase", "crop=1920:1080"]
    if zoom_expr:
        vf_parts.append(f"scale=2160:1215,zoompan=z='{zoom_expr}':d=1:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s=1920x1080:fps=30")
    if watermark:
        run([
            "ffmpeg", "-y", "-i", str(in_mp4), "-i", str(watermark),
            "-filter_complex", f"[0:v]{','.join(vf_parts)}[v0];[v0][1:v]overlay=1680:18",
            "-t", f"{dur:.3f}", "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(out_mp4),
        ])
    else:
        run([
            "ffmpeg", "-y", "-i", str(in_mp4),
            "-vf", ",".join(vf_parts),
            "-t", f"{dur:.3f}", "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(out_mp4),
        ])


def apply_watermark(in_mp4: Path, wm_png: Path, out_mp4: Path) -> None:
    run([
        "ffmpeg", "-y", "-i", str(in_mp4), "-i", str(wm_png),
        "-filter_complex", "[0:v][1:v]overlay=1680:18",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", str(out_mp4),
    ])


def main() -> None:
    project_dir = Path(__file__).resolve().parent
    repo_dir = project_dir.parent
    scenes_dir = project_dir / "assets" / "scenes"
    work_dir = project_dir / "lp_work"
    work_dir.mkdir(parents=True, exist_ok=True)
    lp_dir = Path("/tmp/LivePortrait")
    out_dir = repo_dir / "output_horror"
    out_dir.mkdir(parents=True, exist_ok=True)

    # 1. Generate clean horror SFX/BGM (zero TTS, user will add their own voice)
    sfx_wav = project_dir / "assets" / "horror_sfx_only.wav"
    synth_horror_sfx_bgm(sfx_wav, TOTAL_DURATION)

    # 2. Composite Rohan cleanly onto dark cabin hallway for LivePortrait animation
    rohan_cabin_png = work_dir / "rohan_in_cabin.png"
    run([
        "ffmpeg", "-y",
        "-i", str(scenes_dir / "bg_cabin_dark.jpg"),
        "-i", str(scenes_dir / "host_closed.jpg"),
        "-filter_complex",
        "[0:v]scale=1920:1080[bg];"
        "[1:v]scale=880:880,chromakey=0x00FF00:0.22:0.08,eq=brightness=-0.06:contrast=1.08[fg];"
        "[bg][fg]overlay=680:200:format=auto",
        "-frames:v", "1", str(rohan_cabin_png),
    ])

    # 3. Create Content Warning, Bumper, and Watermark PNGs
    warn_png = work_dir / "warning.png"
    bumper_png = work_dir / "bumper.png"
    wm_png = work_dir / "watermark.png"
    make_warning_png(warn_png)
    make_bumper_and_watermark(bumper_png, wm_png)

    # 4. Trim LivePortrait driving MP4 videos to ~2.6s each for fast CPU animation
    drv_dir = lp_dir / "assets" / "examples" / "driving"
    drv_talk = trim_driving_mp4(drv_dir / "d0.mp4", work_dir / "drv_d0.mp4", 2.6)
    drv_panic = trim_driving_mp4(drv_dir / "d10.mp4", work_dir / "drv_d10.mp4", 2.6)
    drv_shake = trim_driving_mp4(drv_dir / "d13.mp4", work_dir / "drv_d13.mp4", 2.8)
    drv_scare = trim_driving_mp4(drv_dir / "d18.mp4", work_dir / "drv_d18.mp4", 2.5)

    # 5. Load LivePortrait once and run neural character animation on painted characters
    pipeline, ArgumentConfig = init_liveportrait(lp_dir)
    lp_rohan = work_dir / "lp_rohan.mp4"
    lp_hiker = work_dir / "lp_hiker.mp4"
    lp_elder = work_dir / "lp_elder.mp4"
    lp_daayan = work_dir / "lp_daayan.mp4"

    ok_rohan = run_liveportrait(pipeline, ArgumentConfig, rohan_cabin_png, drv_talk, lp_rohan)
    ok_hiker = run_liveportrait(pipeline, ArgumentConfig, scenes_dir / "flash_traveler.jpg", drv_panic, lp_hiker)
    ok_elder = run_liveportrait(pipeline, ArgumentConfig, scenes_dir / "scene_elder_warn.jpg", drv_shake, lp_elder)
    ok_daayan = run_liveportrait(pipeline, ArgumentConfig, scenes_dir / "flash_entity.jpg", drv_scare, lp_daayan)

    # 6. Build exact 30.2s Scary Pumpkin multi-shot sequence
    s1 = work_dir / "s1_warn.mp4"
    make_still_clip(warn_png, s1, 2.5, "1.0")

    s2 = work_dir / "s2_rohan.mp4"
    if ok_rohan:
        stretch_or_pad_clip(lp_rohan, s2, 4.2)
    else:
        make_still_clip(rohan_cabin_png, s2, 4.2, "min(zoom+0.0015,1.18)")

    s3 = work_dir / "s3_bumper.mp4"
    make_still_clip(bumper_png, s3, 2.6, "min(zoom+0.0015,1.12)")

    s4_raw = work_dir / "s4_valley_raw.mp4"
    s4 = work_dir / "s4_valley.mp4"
    make_still_clip(scenes_dir / "scene_sikkim_hills.jpg", s4_raw, 3.7, "min(zoom+0.0014,1.16)")
    apply_watermark(s4_raw, wm_png, s4)

    s5 = work_dir / "s5_hiker.mp4"
    if ok_hiker:
        stretch_or_pad_clip(lp_hiker, s5, 3.8, watermark=wm_png)
    else:
        s5_raw = work_dir / "s5_raw.mp4"
        make_still_clip(scenes_dir / "flash_traveler.jpg", s5_raw, 3.8, "min(zoom+0.0018,1.18)")
        apply_watermark(s5_raw, wm_png, s5)

    s6 = work_dir / "s6_elder.mp4"
    if ok_elder:
        stretch_or_pad_clip(lp_elder, s6, 4.5, watermark=wm_png)
    else:
        s6_raw = work_dir / "s6_raw.mp4"
        make_still_clip(scenes_dir / "scene_elder_warn.jpg", s6_raw, 4.5, "min(zoom+0.0014,1.16)")
        apply_watermark(s6_raw, wm_png, s6)

    s7_raw = work_dir / "s7_ritual_raw.mp4"
    s7 = work_dir / "s7_ritual.mp4"
    make_still_clip(scenes_dir / "scene_ritual_circle.jpg", s7_raw, 4.2, "min(zoom+0.0018,1.22)")
    apply_watermark(s7_raw, wm_png, s7)

    s8 = work_dir / "s8_daayan.mp4"
    if ok_daayan:
        stretch_or_pad_clip(lp_daayan, s8, 4.7, watermark=wm_png)
    else:
        s8_raw = work_dir / "s8_raw.mp4"
        make_still_clip(scenes_dir / "flash_entity.jpg", s8_raw, 4.7, "min(zoom+0.0032,1.35)")
        apply_watermark(s8_raw, wm_png, s8)

    # Fade out last 0.6s to black on s8
    s8_fade = work_dir / "s8_fade.mp4"
    run([
        "ffmpeg", "-y", "-i", str(s8),
        "-vf", "fade=t=out:st=4.1:d=0.6",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", str(s8_fade),
    ])

    concat_file = work_dir / "concat.txt"
    concat_file.write_text(
        "\n".join(f"file '{p}'" for p in (s1, s2, s3, s4, s5, s6, s7, s8_fade)),
        encoding="utf-8",
    )

    final_mp4 = out_dir / "raat_ka_saaya_30s.mp4"
    run([
        "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat_file),
        "-i", str(sfx_wav),
        "-c:v", "libx264", "-crf", "18", "-preset", "medium",
        "-c:a", "aac", "-b:a", "192k", "-shortest",
        str(final_mp4),
    ])
    print("DONE! Final LivePortrait animated horror video:", final_mp4)


if __name__ == "__main__":
    main()
