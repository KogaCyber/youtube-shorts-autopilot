import os
import random
import subprocess
import requests
from pathlib import Path
from .config import get_config
from .db import cache_pexels, get_cached_pexels


PEXELS_API = "https://api.pexels.com/videos/search"

# Fallback queries when specific ones fail
FALLBACK_QUERIES = ["wild animals nature", "lion savanna", "ocean underwater fish", "elephant walking",
                    "bird flying slow motion", "wolf forest", "tropical jungle", "bear wild"]


def search_pexels(query: str, orientation: str = "portrait", per_page: int = 10) -> list[dict]:
    """Search Pexels for vertical stock videos."""
    cfg = get_config()
    api_key = cfg["pexels"]["api_key"]
    if not api_key:
        raise ValueError("Pexels API key not set. Get free key at https://www.pexels.com/api/")

    resp = requests.get(PEXELS_API, headers={"Authorization": api_key}, params={
        "query": query,
        "orientation": orientation,
        "per_page": per_page,
        "size": "medium",
    })
    resp.raise_for_status()
    data = resp.json()

    results = []
    for video in data.get("videos", []):
        # Find best quality file that's vertical-ish
        for vf in video.get("video_files", []):
            w = vf.get("width", 0)
            h = vf.get("height", 0)
            if h >= w and h >= 720:  # vertical and at least 720p
                results.append({
                    "url": vf["link"],
                    "width": w,
                    "height": h,
                    "duration": video.get("duration", 0),
                    "pexels_id": video["id"],
                })
                break
    return results


def download_video(url: str, output_path: str) -> str:
    """Download a video file."""
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    resp = requests.get(url, stream=True)
    resp.raise_for_status()
    with open(output_path, "wb") as f:
        for chunk in resp.iter_content(chunk_size=8192):
            f.write(chunk)
    return output_path


def get_stock_clips(queries: list[str], conn, video_id: int, target_duration: float) -> list[str]:
    """Download stock clips from Pexels matching queries. Returns list of local paths."""
    clips_dir = f"output/{video_id}/clips"
    Path(clips_dir).mkdir(parents=True, exist_ok=True)

    all_clips = []
    total_duration = 0

    for query in queries + random.sample(FALLBACK_QUERIES, 2):
        if total_duration >= target_duration + 10:
            break

        # Check cache first
        cached = get_cached_pexels(conn, query)
        if cached:
            for c in cached[:2]:
                if c["local_path"] and os.path.exists(c["local_path"]):
                    all_clips.append(c["local_path"])
                    total_duration += c.get("duration", 5)
            continue

        try:
            results = search_pexels(query)
        except Exception:
            continue

        for i, vid in enumerate(results[:3]):
            if total_duration >= target_duration + 10:
                break
            clip_path = f"{clips_dir}/{query.replace(' ', '_')}_{i}.mp4"
            try:
                download_video(vid["url"], clip_path)
                cache_pexels(conn, query, vid["url"], clip_path,
                             vid["width"], vid["height"], vid["duration"])
                all_clips.append(clip_path)
                total_duration += vid["duration"]
            except Exception:
                continue

    return all_clips


def prepare_clip(input_path: str, output_path: str, width: int = 1080, height: int = 1920) -> str:
    """Crop and scale a clip to vertical format."""
    subprocess.run([
        "ffmpeg", "-y", "-i", input_path,
        "-vf", f"scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},setsar=1",
        "-an",  # remove audio from stock clips
        "-c:v", "libx264", "-preset", "fast", "-crf", "23",
        "-r", "30",
        "-t", "10",  # max 10 sec per clip
        output_path
    ], capture_output=True, check=True)
    return output_path


def concat_clips(clip_paths: list[str], output_path: str, max_duration: float = 59) -> str:
    """Concatenate prepared clips into one video."""
    list_file = output_path + ".txt"
    with open(list_file, "w") as f:
        for p in clip_paths:
            f.write(f"file '{os.path.abspath(p)}'\n")

    subprocess.run([
        "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", list_file,
        "-c:v", "libx264", "-preset", "fast", "-crf", "23",
        "-t", str(max_duration),
        output_path
    ], capture_output=True, check=True)

    os.remove(list_file)
    return output_path


def assemble_final(video_path: str, audio_path: str, subtitle_path: str,
                   output_path: str, music_path: str | None = None) -> str:
    """Combine video, audio, subtitles, and optional background music."""
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)

    inputs = ["-i", video_path, "-i", audio_path]
    filter_parts = []

    if music_path and os.path.exists(music_path):
        inputs += ["-i", music_path]
        filter_parts.append("[2:a]volume=0.06[bg]")
        filter_parts.append("[1:a][bg]amix=inputs=2:duration=first[aout]")
        audio_map = "[aout]"
    else:
        audio_map = "1:a"

    filter_complex = ";".join(filter_parts) if filter_parts else None

    cmd = ["ffmpeg", "-y"] + inputs
    if filter_complex:
        cmd += ["-filter_complex", filter_complex]

    cmd += [
        "-vf", f"ass={subtitle_path}",
        "-map", "0:v",
        "-map", audio_map,
        "-c:v", "libx264", "-preset", "medium", "-crf", "23",
        "-c:a", "aac", "-b:a", "128k",
        "-shortest",
        "-t", "59",
        "-movflags", "+faststart",
        output_path
    ]

    subprocess.run(cmd, capture_output=True, check=True)
    return output_path


def get_random_music() -> str | None:
    """Pick a random background music file from assets/music/."""
    music_dir = Path("assets/music")
    if not music_dir.exists():
        return None
    tracks = list(music_dir.glob("*.mp3")) + list(music_dir.glob("*.wav"))
    return str(random.choice(tracks)) if tracks else None
