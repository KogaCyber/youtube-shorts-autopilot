#!/usr/bin/env python3
"""
Demo D: Free-to-use clips ASMR compilation.

Since Pexels API key is expired/invalid, this generates satisfying
procedural animations via FFmpeg (color flows, gradients, mandalas)
and overlays ambient ASMR audio to create a vertical short.

All content is 100% original — no external downloads needed for video.
Audio: downloads free ambient sounds from Pixabay CDN (public domain).
"""

import os
import sys
import json
import subprocess
import urllib.request
from pathlib import Path

# ── Config ──────────────────────────────────────────────────────────────
ROOT = Path(__file__).parent
OUTPUT_DIR = ROOT / "output" / "demo_d"
TEMP_DIR = ROOT / "output" / "demo_d" / "tmp"
FONT_PATH = ROOT / "assets" / "fonts" / "Montserrat-Bold.ttf"

CLIP_DURATION = 12  # seconds per clip
FPS = 30
WIDTH, HEIGHT = 1080, 1920


def download_file(url: str, dest: Path) -> bool:
    """Download a file."""
    print(f"  Downloading: {url[:80]}...")
    req = urllib.request.Request(url)
    req.add_header("User-Agent", "Mozilla/5.0")
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(resp.read())
        print(f"  -> Saved ({dest.stat().st_size / 1024:.0f} KB)")
        return True
    except Exception as e:
        print(f"  -> FAILED: {e}")
        return False


def get_duration(path: Path) -> float:
    r = subprocess.run(
        ["ffprobe", "-v", "quiet", "-print_format", "json", "-show_format", str(path)],
        capture_output=True, text=True
    )
    return float(json.loads(r.stdout).get("format", {}).get("duration", 0))


def generate_clip_1() -> Path:
    """Psychedelic color plasma — satisfying swirling colors."""
    out = TEMP_DIR / "clip_plasma.mp4"
    # Generates a mesmerizing plasma/lava-lamp effect
    subprocess.run([
        "ffmpeg", "-y",
        "-f", "lavfi", "-i",
        (
            f"cellauto=s={WIDTH}x{HEIGHT}:rate={FPS}:rule=110,"
            f"hue=H=2*PI*t/6:s=3,"
            f"gblur=sigma=20,"
            f"curves=vintage,"
            f"eq=brightness=0.1:saturation=2"
        ),
        "-t", str(CLIP_DURATION),
        "-c:v", "libx264", "-preset", "fast", "-crf", "23",
        "-pix_fmt", "yuv420p",
        str(out)
    ], capture_output=True, check=True)
    print(f"  Generated: plasma clip ({CLIP_DURATION}s)")
    return out


def generate_clip_2() -> Path:
    """Smooth gradient color rotation — calming color wash."""
    out = TEMP_DIR / "clip_gradient.mp4"
    # Creates smooth rotating gradients
    subprocess.run([
        "ffmpeg", "-y",
        "-f", "lavfi", "-i",
        (
            f"gradients=s={WIDTH}x{HEIGHT}:rate={FPS}:"
            f"c0=#1a0533:c1=#0d3b66:c2=#ee6c4d:c3=#3d1c56:"
            f"x0=540:y0=0:x1=540:y1=1920:"
            f"duration={CLIP_DURATION}:speed=0.01,"
            f"gblur=sigma=8"
        ),
        "-t", str(CLIP_DURATION),
        "-c:v", "libx264", "-preset", "fast", "-crf", "23",
        "-pix_fmt", "yuv420p",
        str(out)
    ], capture_output=True, check=True)
    print(f"  Generated: gradient clip ({CLIP_DURATION}s)")
    return out


def generate_clip_2_fallback() -> Path:
    """Fallback: mandelbrot zoom — infinitely satisfying fractal."""
    out = TEMP_DIR / "clip_fractal.mp4"
    subprocess.run([
        "ffmpeg", "-y",
        "-f", "lavfi", "-i",
        (
            f"mandelbrot=s={WIDTH}x{HEIGHT}:rate={FPS}:"
            f"maxiter=256:inner=period:"
            f"start_scale=3.0:end_scale=0.0001"
        ),
        "-t", str(CLIP_DURATION),
        "-vf", "hue=H=t*30:s=2,eq=brightness=0.05:saturation=1.8",
        "-c:v", "libx264", "-preset", "fast", "-crf", "23",
        "-pix_fmt", "yuv420p",
        str(out)
    ], capture_output=True, check=True)
    print(f"  Generated: fractal zoom clip ({CLIP_DURATION}s)")
    return out


def generate_clip_3() -> Path:
    """Hypnotic sine-wave pattern — water ripple effect."""
    out = TEMP_DIR / "clip_ripple.mp4"
    subprocess.run([
        "ffmpeg", "-y",
        "-f", "lavfi", "-i",
        (
            f"mandelbrot=s={WIDTH}x{HEIGHT}:rate={FPS}:"
            f"maxiter=128:start_x=-0.7435669:start_y=0.1314023:"
            f"start_scale=0.01:end_scale=0.000001"
        ),
        "-t", str(CLIP_DURATION),
        "-vf", (
            "hue=H=t*60:s=3,"
            "eq=brightness=0.1:saturation=2.5:contrast=1.2,"
            "gblur=sigma=3"
        ),
        "-c:v", "libx264", "-preset", "fast", "-crf", "23",
        "-pix_fmt", "yuv420p",
        str(out)
    ], capture_output=True, check=True)
    print(f"  Generated: deep zoom ripple clip ({CLIP_DURATION}s)")
    return out


def download_ambient_sound() -> Path | None:
    """Download ambient ASMR sound from Pixabay (public domain)."""
    urls = [
        # Rain ambient
        "https://cdn.pixabay.com/audio/2022/10/30/audio_1b0c826e61.mp3",
        # Soft ambient
        "https://cdn.pixabay.com/audio/2024/11/04/audio_6e5d7ed8c3.mp3",
        # Water stream
        "https://cdn.pixabay.com/audio/2022/03/24/audio_e8ff498cf2.mp3",
    ]
    for i, url in enumerate(urls):
        dest = TEMP_DIR / f"ambient_{i}.mp3"
        if download_file(url, dest):
            # Verify it's valid audio
            dur = get_duration(dest)
            if dur > 1:
                return dest
    return None


def use_existing_music() -> Path | None:
    """Fall back to existing project music if download fails."""
    music_dir = ROOT / "assets" / "music"
    for f in sorted(music_dir.glob("*.mp3")):
        return f
    return None


def build_final(clips: list[Path], audio: Path | None, output: Path):
    """Concatenate clips, overlay text and audio."""
    # 1. Concat list
    concat_file = TEMP_DIR / "concat.txt"
    with open(concat_file, "w") as f:
        for c in clips:
            f.write(f"file '{c}'\n")

    # 2. Concatenate
    concat_out = TEMP_DIR / "concat.mp4"
    subprocess.run([
        "ffmpeg", "-y", "-f", "concat", "-safe", "0",
        "-i", str(concat_file), "-c", "copy", str(concat_out)
    ], capture_output=True, check=True)

    video_dur = get_duration(concat_out)
    print(f"  Concatenated: {video_dur:.1f}s")

    # 3. Add text overlay + fade
    font_esc = str(FONT_PATH).replace(":", "\\:").replace("'", "\\'")
    vf = (
        f"fade=t=in:st=0:d=1.0,fade=t=out:st={video_dur - 1.0}:d=1.0,"
        # Main title — centered, upper area
        f"drawtext=fontfile='{font_esc}':"
        "text='ASMR Compilation':"
        "fontsize=58:fontcolor=white:"
        "borderw=3:bordercolor=black@0.7:"
        "shadowcolor=black@0.5:shadowx=3:shadowy=3:"
        "x=(w-text_w)/2:y=140,"
        # Subtitle line
        f"drawtext=fontfile='{font_esc}':"
        "text='oddly satisfying':"
        "fontsize=36:fontcolor=white@0.8:"
        "borderw=2:bordercolor=black@0.5:"
        "x=(w-text_w)/2:y=210,"
        # Hashtag at bottom
        f"drawtext=fontfile='{font_esc}':"
        "text='\\#satisfying  \\#asmr  \\#relaxing':"
        "fontsize=34:fontcolor=white@0.75:"
        "borderw=2:bordercolor=black@0.4:"
        "shadowcolor=black@0.3:shadowx=1:shadowy=1:"
        "x=(w-text_w)/2:y=h-180"
    )

    step1 = TEMP_DIR / "step1.mp4"
    subprocess.run([
        "ffmpeg", "-y", "-i", str(concat_out),
        "-vf", vf,
        "-c:v", "libx264", "-preset", "fast", "-crf", "22",
        "-an", "-r", str(FPS),
        str(step1)
    ], capture_output=True, check=True)
    print("  Text overlay: done")

    # 4. Add audio
    video_dur = get_duration(step1)
    if audio and audio.exists():
        result = subprocess.run([
            "ffmpeg", "-y",
            "-i", str(step1),
            "-stream_loop", "-1", "-i", str(audio),
            "-t", str(video_dur),
            "-filter_complex",
            f"[1:a]volume=0.30,afade=t=in:st=0:d=1.5,afade=t=out:st={video_dur - 2.0}:d=2.0[aout]",
            "-map", "0:v", "-map", "[aout]",
            "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
            "-shortest",
            str(output)
        ], capture_output=True, text=True)
        if result.returncode != 0:
            print(f"  Audio mix warning: {result.stderr[-200:]}")
            # Fallback: just copy video with silence
            subprocess.run([
                "ffmpeg", "-y", "-i", str(step1),
                "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo",
                "-t", str(video_dur),
                "-c:v", "copy", "-c:a", "aac", "-shortest",
                str(output)
            ], capture_output=True, check=True)
        print("  Audio overlay: done")
    else:
        subprocess.run([
            "ffmpeg", "-y", "-i", str(step1),
            "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo",
            "-t", str(video_dur),
            "-c:v", "copy", "-c:a", "aac", "-shortest",
            str(output)
        ], capture_output=True, check=True)
        print("  Silent audio track: done")

    print(f"\n  FINAL: {output}")
    print(f"  Duration: {get_duration(output):.1f}s")
    print(f"  Size: {output.stat().st_size / (1024*1024):.1f} MB")


def main():
    print("=" * 60)
    print("Demo D: ASMR Satisfying Clips Compilation")
    print("=" * 60)

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    TEMP_DIR.mkdir(parents=True, exist_ok=True)

    # 1. Generate satisfying procedural clips
    print("\n[1/4] Generating satisfying visual clips...")
    clips = []

    generators = [
        ("plasma", generate_clip_1),
        ("gradient/fractal", generate_clip_2, generate_clip_2_fallback),
        ("deep zoom", generate_clip_3),
    ]

    for gen_info in generators:
        name = gen_info[0]
        for gen_fn in gen_info[1:]:
            try:
                clips.append(gen_fn())
                break
            except subprocess.CalledProcessError as e:
                stderr = e.stderr.decode() if isinstance(e.stderr, bytes) else str(e.stderr)
                print(f"  {name} failed, trying fallback... ({stderr[-120:]})")

    if not clips:
        sys.exit("ERROR: Could not generate any clips")
    print(f"  Total clips: {len(clips)}")

    # 2. Get ambient audio
    print("\n[2/4] Getting ambient ASMR audio...")
    audio = download_ambient_sound()
    if not audio:
        print("  CDN download failed, using existing music...")
        audio = use_existing_music()
    if audio:
        print(f"  Audio: {audio.name}")
    else:
        print("  No audio available, will use silence")

    # 3. Already processed (generated at target resolution)
    print("\n[3/4] Clips already at 1080x1920, skipping processing")

    # 4. Build final
    print("\n[4/4] Building final compilation...")
    final = OUTPUT_DIR / "final.mp4"
    build_final(clips, audio, final)

    print("\n" + "=" * 60)
    print("DONE!")
    print("=" * 60)


if __name__ == "__main__":
    main()
