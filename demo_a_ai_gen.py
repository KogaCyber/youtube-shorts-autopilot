"""
Demo A: AI-generated ASMR video using Fal AI (LTX-2.3 text-to-video).

Requires:
  - FAL_KEY env var (get from https://fal.ai/dashboard/keys)
  - fal-client, httpx, ffmpeg

Cost: ~$0.36 per run (6 sec video at 1080p, $0.06/sec)

Usage:
  export FAL_KEY="your-key-here"
  python demo_a_ai_gen.py
"""

import os
import sys
import subprocess
import tempfile
from pathlib import Path

import fal_client
import httpx

# --- Config ---
MODEL = "fal-ai/ltx-2.3/text-to-video"
PROMPT = (
    "Closeup slow motion satisfying soap cutting ASMR, "
    "colorful soap bar being sliced with knife, soft lighting, "
    "4K quality, vertical format 9:16"
)
DURATION = 6          # seconds (6, 8, or 10)
ASPECT_RATIO = "9:16" # vertical for Shorts
RESOLUTION = "1080p"
FPS = 25

OUTPUT_DIR = Path(__file__).parent / "output" / "demo_a"
RAW_VIDEO = OUTPUT_DIR / "raw_generated.mp4"
FINAL_VIDEO = OUTPUT_DIR / "final.mp4"

# --- Text overlay config ---
OVERLAY_TEXT = "So Satisfying..."
FONT_SIZE = 56
FONT_COLOR = "white"
SHADOW_COLOR = "black@0.6"


def check_api_key():
    key = os.environ.get("FAL_KEY")
    if not key:
        print("ERROR: FAL_KEY env var not set.")
        print("Get your key at: https://fal.ai/dashboard/keys")
        print("Then: export FAL_KEY='your-key-here'")
        sys.exit(1)
    return key


def generate_video():
    """Generate video via Fal AI LTX-2.3."""
    print(f"[1/3] Generating video with {MODEL}...")
    print(f"  Prompt: {PROMPT[:80]}...")
    print(f"  Duration: {DURATION}s, Aspect: {ASPECT_RATIO}, Resolution: {RESOLUTION}")

    def on_queue_update(update):
        if isinstance(update, fal_client.InProgress):
            if update.logs:
                for log in update.logs:
                    print(f"  ... {log['message']}")

    result = fal_client.subscribe(
        MODEL,
        arguments={
            "prompt": PROMPT,
            "duration": DURATION,
            "aspect_ratio": ASPECT_RATIO,
            "resolution": RESOLUTION,
            "fps": FPS,
            "generate_audio": False,
        },
        with_logs=True,
        on_queue_update=on_queue_update,
    )

    video_url = result["video"]["url"]
    print(f"  Video URL: {video_url}")
    return video_url


def download_video(url: str, dest: Path):
    """Download generated video."""
    print(f"[2/3] Downloading video to {dest}...")
    dest.parent.mkdir(parents=True, exist_ok=True)

    with httpx.stream("GET", url, follow_redirects=True, timeout=120.0) as resp:
        resp.raise_for_status()
        total = int(resp.headers.get("content-length", 0))
        downloaded = 0
        with open(dest, "wb") as f:
            for chunk in resp.iter_bytes(chunk_size=65536):
                f.write(chunk)
                downloaded += len(chunk)
                if total:
                    pct = downloaded * 100 // total
                    print(f"\r  {downloaded // 1024}KB / {total // 1024}KB ({pct}%)", end="", flush=True)
    print(f"\n  Saved: {dest} ({dest.stat().st_size // 1024}KB)")


def postprocess_video(src: Path, dst: Path):
    """
    FFmpeg post-processing:
    - Scale to exactly 1080x1920 (vertical)
    - Add "So Satisfying..." text overlay with shadow
    - Output as H.264 MP4
    """
    print(f"[3/3] Post-processing with FFmpeg...")

    # drawtext filter with shadow for ASMR-style text
    drawtext = (
        f"drawtext="
        f"text='{OVERLAY_TEXT}':"
        f"fontsize={FONT_SIZE}:"
        f"fontcolor={FONT_COLOR}:"
        f"shadowcolor={SHADOW_COLOR}:"
        f"shadowx=2:shadowy=2:"
        f"x=(w-text_w)/2:"
        f"y=h*0.82:"
        f"font=sans"
    )

    cmd = [
        "ffmpeg", "-y",
        "-i", str(src),
        "-vf", f"scale=1080:1920:force_original_aspect_ratio=decrease,"
               f"pad=1080:1920:(ow-iw)/2:(oh-ih)/2:black,"
               f"{drawtext}",
        "-c:v", "libx264",
        "-preset", "medium",
        "-crf", "23",
        "-an",  # no audio (ASMR visual only for demo)
        "-movflags", "+faststart",
        str(dst),
    ]

    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        print(f"  FFmpeg error:\n{result.stderr}")
        sys.exit(1)

    print(f"  Final video: {dst} ({dst.stat().st_size // 1024}KB)")
    print(f"  Done!")


def main():
    check_api_key()

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    # Step 1: Generate
    video_url = generate_video()

    # Step 2: Download
    download_video(video_url, RAW_VIDEO)

    # Step 3: Post-process
    postprocess_video(RAW_VIDEO, FINAL_VIDEO)

    print(f"\n=== Result ===")
    print(f"Raw:   {RAW_VIDEO}")
    print(f"Final: {FINAL_VIDEO}")
    print(f"Ready for YouTube Shorts upload!")


if __name__ == "__main__":
    main()
