#!/usr/bin/env python3
"""
Demo C: Satisfying stock footage + ASMR sounds
Downloads satisfying clips from Pexels, generates ASMR ambient audio,
assembles into a vertical YouTube Short with text overlay.
"""

import os
import subprocess
import requests
from pathlib import Path
from dotenv import load_dotenv

load_dotenv("/home/max/youtube-shorts-bot/.env")

PEXELS_API_KEY = os.environ["PEXELS_API_KEY"]
PEXELS_API = "https://api.pexels.com/videos/search"

OUTPUT_DIR = Path("/home/max/youtube-shorts-bot/output/demo_c")
CLIPS_DIR = OUTPUT_DIR / "clips"
PREPARED_DIR = OUTPUT_DIR / "prepared"
FINAL_PATH = OUTPUT_DIR / "final.mp4"

# Queries for satisfying footage
QUERIES = [
    "satisfying",
    "soap bubbles",
    "water drops closeup",
    "colorful paint mixing",
]

TARGET_CLIPS = 4
CLIP_DURATION = 8  # seconds per clip
TOTAL_DURATION = 35  # total video duration


def search_pexels(query: str, per_page: int = 5) -> list[dict]:
    """Search Pexels for vertical stock videos."""
    resp = requests.get(
        PEXELS_API,
        headers={"Authorization": PEXELS_API_KEY},
        params={
            "query": query,
            "orientation": "portrait",
            "per_page": per_page,
            "size": "medium",
        },
    )
    resp.raise_for_status()
    data = resp.json()

    results = []
    for video in data.get("videos", []):
        best = None
        for vf in video.get("video_files", []):
            w = vf.get("width", 0)
            h = vf.get("height", 0)
            # Prefer vertical or square, at least 720p
            if h >= 720:
                if best is None or h > best.get("height", 0):
                    best = {
                        "url": vf["link"],
                        "width": w,
                        "height": h,
                        "duration": video.get("duration", 0),
                        "pexels_id": video["id"],
                    }
        if best:
            results.append(best)
    return results


def download_file(url: str, output_path: str) -> str:
    """Download a file from URL."""
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    print(f"  Downloading: {url[:80]}...")
    resp = requests.get(url, stream=True, timeout=60)
    resp.raise_for_status()
    with open(output_path, "wb") as f:
        for chunk in resp.iter_content(chunk_size=8192):
            f.write(chunk)
    size_mb = os.path.getsize(output_path) / (1024 * 1024)
    print(f"  Saved: {output_path} ({size_mb:.1f} MB)")
    return output_path


def prepare_clip(input_path: str, output_path: str, duration: int = 8) -> str:
    """Crop and scale a clip to 1080x1920 vertical."""
    cmd = [
        "ffmpeg", "-y", "-i", input_path,
        "-vf", (
            "scale=1080:1920:force_original_aspect_ratio=increase,"
            "crop=1080:1920,"
            "setsar=1"
        ),
        "-an",
        "-c:v", "libx264", "-preset", "fast", "-crf", "23",
        "-r", "30",
        "-t", str(duration),
        output_path,
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        print(f"  FFmpeg error: {result.stderr[-300:]}")
        raise RuntimeError(f"FFmpeg failed for {input_path}")
    print(f"  Prepared: {output_path}")
    return output_path


def generate_asmr_audio(output_path: str, duration: int = 40):
    """
    Generate ASMR-like ambient audio using FFmpeg:
    - Pink noise (warmer than white noise)
    - Low-pass filtered for that soft ASMR feel
    - Gentle volume envelope with fade in/out
    """
    cmd = [
        "ffmpeg", "-y",
        "-f", "lavfi", "-i", (
            f"anoisesrc=d={duration}:c=pink:r=44100:a=0.03,"
            "lowpass=f=800,"
            "highpass=f=60,"
            "aecho=0.8:0.88:60:0.4,"
            "afade=t=in:st=0:d=3,"
            f"afade=t=out:st={duration-3}:d=3"
        ),
        "-c:a", "aac", "-b:a", "128k",
        output_path,
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        print(f"  FFmpeg error: {result.stderr[-500:]}")
        raise RuntimeError("Failed to generate ASMR audio")
    print(f"  Generated ASMR audio: {output_path}")


def generate_water_drops_audio(output_path: str, duration: int = 40):
    """Generate subtle water-drop-like ambient sound."""
    cmd = [
        "ffmpeg", "-y",
        "-f", "lavfi", "-i", (
            f"anoisesrc=d={duration}:c=brown:r=44100:a=0.02,"
            "lowpass=f=500,"
            "highpass=f=80,"
            "aecho=0.6:0.6:40:0.3,"
            "aecho=0.5:0.5:100:0.2,"
            "atempo=0.95,"
            "afade=t=in:st=0:d=2,"
            f"afade=t=out:st={duration-2}:d=2"
        ),
        "-c:a", "aac", "-b:a", "128k",
        output_path,
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        print(f"  FFmpeg error: {result.stderr[-500:]}")
        raise RuntimeError("Failed to generate water drops audio")
    print(f"  Generated water drops audio: {output_path}")


def concat_clips(clip_paths: list[str], output_path: str) -> str:
    """Concatenate prepared clips."""
    list_file = str(output_path) + ".txt"
    with open(list_file, "w") as f:
        for p in clip_paths:
            f.write(f"file '{os.path.abspath(p)}'\n")

    cmd = [
        "ffmpeg", "-y",
        "-f", "concat", "-safe", "0", "-i", list_file,
        "-c:v", "libx264", "-preset", "fast", "-crf", "23",
        "-t", str(TOTAL_DURATION),
        output_path,
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        print(f"  FFmpeg error: {result.stderr[-300:]}")
        raise RuntimeError("Concat failed")

    os.remove(list_file)
    print(f"  Concatenated: {output_path}")
    return output_path


def assemble_final(video_path: str, audio1_path: str, audio2_path: str, output_path: str) -> str:
    """
    Combine video + two audio layers + text overlay with fade in.
    Text: "Oddly Satisfying..." centered, stylish font, fade in at start.
    """
    # Text overlay with drawtext filter — fade in over 2 seconds, stay for 4 seconds, fade out
    text_filter = (
        "drawtext="
        "text='Oddly Satisfying...':"
        "fontsize=64:"
        "fontcolor=white:"
        "font=sans-serif:"
        "x=(w-text_w)/2:"
        "y=(h-text_h)/2:"
        "shadowcolor=black@0.7:"
        "shadowx=3:shadowy=3:"
        "alpha='if(lt(t,2),t/2,if(lt(t,5),1,if(lt(t,7),(7-t)/2,0)))'"
    )

    # Second text at bottom
    text2_filter = (
        "drawtext="
        "text='#asmr #satisfying #relaxing':"
        "fontsize=36:"
        "fontcolor=white@0.8:"
        "font=sans-serif:"
        "x=(w-text_w)/2:"
        "y=h-100:"
        "shadowcolor=black@0.5:"
        "shadowx=2:shadowy=2:"
        "alpha='if(lt(t,3),0,if(lt(t,5),(t-3)/2,if(lt(t,30),1,if(lt(t,33),(33-t)/3,0))))'"
    )

    cmd = [
        "ffmpeg", "-y",
        "-i", video_path,
        "-i", audio1_path,
        "-i", audio2_path,
        "-filter_complex", (
            "[1:a]volume=1.0[a1];"
            "[2:a]volume=0.6[a2];"
            "[a1][a2]amix=inputs=2:duration=first[aout]"
        ),
        "-vf", f"{text_filter},{text2_filter}",
        "-map", "0:v",
        "-map", "[aout]",
        "-c:v", "libx264", "-preset", "medium", "-crf", "22",
        "-c:a", "aac", "-b:a", "192k",
        "-shortest",
        "-t", str(TOTAL_DURATION),
        "-movflags", "+faststart",
        output_path,
    ]

    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        print(f"  FFmpeg error: {result.stderr[-500:]}")
        raise RuntimeError("Final assembly failed")

    print(f"  Final video: {output_path}")
    return output_path


def main():
    print("=" * 60)
    print("Demo C: Satisfying Stock Footage + ASMR Sounds")
    print("=" * 60)

    # Create directories
    for d in [OUTPUT_DIR, CLIPS_DIR, PREPARED_DIR]:
        d.mkdir(parents=True, exist_ok=True)

    # Step 1: Download stock clips from Pexels
    print("\n[1/5] Searching & downloading stock clips from Pexels...")
    downloaded_clips = []

    for i, query in enumerate(QUERIES):
        if len(downloaded_clips) >= TARGET_CLIPS:
            break
        print(f"\n  Query: '{query}'")
        try:
            results = search_pexels(query, per_page=3)
            if not results:
                print(f"  No results for '{query}', skipping")
                continue

            # Pick the first good result
            vid = results[0]
            clip_path = str(CLIPS_DIR / f"clip_{i}_{query.replace(' ', '_')}.mp4")
            download_file(vid["url"], clip_path)
            downloaded_clips.append(clip_path)
            print(f"  Got clip: {vid['width']}x{vid['height']}, {vid['duration']}s")

        except Exception as e:
            print(f"  Error for '{query}': {e}")
            continue

    if len(downloaded_clips) < 2:
        print("ERROR: Need at least 2 clips. Aborting.")
        return

    print(f"\n  Downloaded {len(downloaded_clips)} clips total")

    # Step 2: Prepare clips (crop/scale to 1080x1920)
    print("\n[2/5] Preparing clips (crop/scale to 1080x1920)...")
    prepared_clips = []
    for i, clip in enumerate(downloaded_clips):
        out = str(PREPARED_DIR / f"prepared_{i}.mp4")
        try:
            prepare_clip(clip, out, duration=CLIP_DURATION)
            prepared_clips.append(out)
        except Exception as e:
            print(f"  Failed to prepare {clip}: {e}")

    if len(prepared_clips) < 2:
        print("ERROR: Not enough prepared clips. Aborting.")
        return

    # Step 3: Generate ASMR audio
    print("\n[3/5] Generating ASMR ambient audio...")
    asmr_path = str(OUTPUT_DIR / "asmr_ambient.m4a")
    water_path = str(OUTPUT_DIR / "water_drops.m4a")
    generate_asmr_audio(asmr_path, duration=TOTAL_DURATION + 5)
    generate_water_drops_audio(water_path, duration=TOTAL_DURATION + 5)

    # Step 4: Concatenate clips
    print("\n[4/5] Concatenating clips...")
    concat_path = str(OUTPUT_DIR / "concat.mp4")
    concat_clips(prepared_clips, concat_path)

    # Step 5: Final assembly with audio + text overlay
    print("\n[5/5] Final assembly (video + ASMR audio + text overlay)...")
    assemble_final(concat_path, asmr_path, water_path, str(FINAL_PATH))

    # Report
    size_mb = os.path.getsize(FINAL_PATH) / (1024 * 1024)
    print("\n" + "=" * 60)
    print(f"DONE! Final video: {FINAL_PATH}")
    print(f"Size: {size_mb:.1f} MB")

    # Get duration
    probe = subprocess.run(
        ["ffprobe", "-v", "quiet", "-show_entries", "format=duration",
         "-of", "csv=p=0", str(FINAL_PATH)],
        capture_output=True, text=True,
    )
    if probe.returncode == 0:
        dur = float(probe.stdout.strip())
        print(f"Duration: {dur:.1f}s")
    print("=" * 60)


if __name__ == "__main__":
    main()
