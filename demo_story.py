#!/usr/bin/env python3
"""
Story Short Generator — Local SD images + Ken Burns + narration + subtitles.

Pipeline:
  1. Script defines scenes (narration + image prompts)
  2. Local Stable Diffusion generates illustrations (GTX 1650, 4GB VRAM)
  3. Ken Burns animation (zoom/pan) per scene
  4. Edge TTS generates Russian narration
  5. ASS subtitles (yellow, word-by-word highlight)
  6. FFmpeg assembles with crossfades + background music

Usage:
  cd ~/youtube-shorts-bot
  source venv/bin/activate
  python demo_story.py
  python demo_story.py --topic "история шоколада"  # custom topic
"""

import os
import sys
import json
import asyncio
import subprocess
import random
import math
from pathlib import Path
from dotenv import load_dotenv

load_dotenv(Path(__file__).parent / ".env")

import edge_tts

# ── Config ──────────────────────────────────────────────────────────────
ROOT = Path(__file__).parent
OUTPUT_DIR = ROOT / "output" / "story_latest"
WORK_DIR = OUTPUT_DIR / "tmp"
WIDTH, HEIGHT = 1080, 1920
FPS = 30
FONT_PATH = ROOT / "assets" / "fonts" / "Montserrat-Bold.ttf"
MUSIC_DIR = ROOT / "assets" / "music"

# Image generation via fal.ai API
IMG_WIDTH, IMG_HEIGHT = 768, 1344  # closest 9:16 for Flux

# ── Scenes ──────────────────────────────────────────────────────────────
SCENES = [
    {
        "narration": "Представь что океан стал полностью прозрачным. Что бы ты увидел?",
        "image": "cartoon boy standing on glass-clear ocean surface looking down, entire deep ocean visible below his feet, fish swimming far below, pixar style 3d render, crystal clear turquoise water, stunning depth, masterpiece, best quality",
    },
    {
        "narration": "Сначала рыбы. Тысячи разноцветных рыб прямо под ногами.",
        "image": "view looking straight down through transparent ocean, thousands of colorful tropical fish swimming in schools, coral reef visible below, boy feet visible on surface, pixar style 3d render, vibrant neon fish colors, masterpiece",
    },
    {
        "narration": "Чуть глубже — коралловые рифы. Подводные города из камня.",
        "image": "massive colorful coral reef city seen from above through clear water, branching corals like buildings, sea turtles and rays swimming between them, pixar style 3d render, pink purple orange corals, magical underwater city, masterpiece",
    },
    {
        "narration": "А вот и затонувший корабль! Пиратский! С сокровищами!",
        "image": "old wooden pirate ship wreck lying on ocean floor seen from above through transparent water, treasure chests with gold coins scattered around, fish swimming through broken hull, pixar style 3d render, golden treasure glow, mysterious, masterpiece",
    },
    {
        "narration": "Ещё глубже — полная темнота. Но кто-то светится!",
        "image": "deep ocean darkness with bioluminescent creatures glowing bright blue and green, anglerfish with glowing lure, jellyfish pulsing with light, seen from above through layers of water, pixar style 3d render, neon glow in darkness, masterpiece",
    },
    {
        "narration": "Гигантский кальмар! Его щупальца длиной с автобус!",
        "image": "enormous giant squid with huge eyes in deep dark ocean, massive tentacles stretching out, bioluminescent spots on body, terrifying but beautiful, pixar style 3d render, deep sea red and blue glow, epic scale, masterpiece",
    },
    {
        "narration": "На самом дне — подводные вулканы. Из них идёт горячая вода!",
        "image": "hydrothermal vents on ocean floor shooting hot black smoke upward, strange tube worms and crabs living around them, lava glow visible in cracks, pixar style 3d render, orange lava glow against deep blue, alien landscape, masterpiece",
    },
    {
        "narration": "А рядом — Марианская впадина. Самое глубокое место на Земле.",
        "image": "enormous dark abyss crack in ocean floor going impossibly deep, tiny submarine with searchlight descending into void, walls of the trench stretching down forever, pixar style 3d render, terrifying depth and scale, masterpiece",
    },
    {
        "narration": "Одиннадцать километров вниз. Туда почти никто не спускался.",
        "image": "tiny glowing submarine at the very bottom of dark Mariana trench, flat barren ocean floor, strange flat fish and sea cucumbers, crushing depth atmosphere, pixar style 3d render, single beam of light in total darkness, masterpiece",
    },
    {
        "narration": "Океан скрывает больше тайн чем космос. Мы изучили только пять процентов.",
        "image": "split view showing explored 5 percent of ocean lit up bright and 95 percent in mysterious darkness with question marks, infographic style, pixar style 3d render, blue and dark contrast, mind-blowing scale, masterpiece",
    },
    {
        "narration": "Хочешь узнать что ещё прячется на дне? Подписывайся!",
        "image": "excited cartoon boy in tiny submarine waving at camera, giant mysterious ocean creatures silhouettes in dark background, subscribe button, pixar style 3d render, bright adventurous colors, masterpiece",
    },
]

NEGATIVE_PROMPT = "text, watermark, logo, blurry, low quality, deformed, ugly, bad anatomy, bad hands, extra fingers, missing fingers, cropped, worst quality, jpeg artifacts"


# ── Step 1: Generate Images (fal.ai API) ──────────────────────────────
import fal_client
import urllib.request

os.environ["FAL_KEY"] = os.getenv("FAL_KEY", "")


def generate_image(prompt: str, path: Path, idx: int):
    """Generate image with fal.ai Flux."""
    if path.exists() and path.stat().st_size > 50000:
        print(f"  [{idx+1}/{len(SCENES)}] Cached")
        return

    print(f"  [{idx+1}/{len(SCENES)}] Generating via fal.ai...")
    path.parent.mkdir(parents=True, exist_ok=True)

    result = fal_client.subscribe(
        "fal-ai/flux/schnell",
        arguments={
            "prompt": prompt,
            "image_size": {"width": IMG_WIDTH, "height": IMG_HEIGHT},
            "num_inference_steps": 4,
            "num_images": 1,
        },
    )

    image_url = result["images"][0]["url"]
    urllib.request.urlretrieve(image_url, str(path))
    print(f"    -> {path.name} ({path.stat().st_size // 1024}KB)")


def upscale_image(src: Path, dst: Path):
    """Scale to exactly 1080x1920 with lanczos."""
    if dst.exists() and dst.stat().st_size > 50000:
        return
    subprocess.run([
        "ffmpeg", "-y", "-i", str(src),
        "-vf", f"scale={WIDTH}:{HEIGHT}:flags=lanczos",
        str(dst),
    ], capture_output=True, check=True)


# ── Step 2: Animate scenes (Kling image-to-video via fal.ai) ──────────
def animate_scene(image_path: Path, output_path: Path, duration: float, prompt: str):
    """Animate image using Kling image-to-video, fallback to Ken Burns."""
    if output_path.exists() and output_path.stat().st_size > 50000:
        return

    try:
        # Upload image to fal
        img_url = fal_client.upload_file(str(image_path))

        result = fal_client.subscribe(
            "fal-ai/kling-video/v1/standard/image-to-video",
            arguments={
                "prompt": prompt + ", smooth gentle cinematic motion, high quality animation",
                "image_url": img_url,
                "duration": "5",
                "aspect_ratio": "9:16",
            },
        )

        video_url = result["video"]["url"]
        tmp_vid = output_path.parent / f"kling_{output_path.stem}.mp4"
        urllib.request.urlretrieve(video_url, str(tmp_vid))

        # Upscale to 1080x1920 and trim to needed duration
        subprocess.run([
            "ffmpeg", "-y", "-i", str(tmp_vid),
            "-vf", f"scale={WIDTH}:{HEIGHT}:flags=lanczos",
            "-t", str(duration),
            "-c:v", "libx264", "-preset", "fast", "-crf", "20", "-pix_fmt", "yuv420p",
            "-r", str(FPS), "-an",
            str(output_path),
        ], capture_output=True, check=True)
        tmp_vid.unlink(missing_ok=True)

    except Exception as e:
        print(f"    Kling failed ({e}), fallback to Ken Burns")
        ken_burns_fallback(image_path, output_path, duration)


def ken_burns_fallback(image_path: Path, output_path: Path, duration: float):
    """Simple Ken Burns zoom as fallback."""
    d = int(duration * FPS)
    ow, oh = int(WIDTH * 1.15), int(HEIGHT * 1.15)
    vf = f"scale={ow}:{oh},zoompan=z='min(zoom+0.0005,1.12)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={d}:s={WIDTH}x{HEIGHT}:fps={FPS}"
    subprocess.run([
        "ffmpeg", "-y", "-loop", "1", "-i", str(image_path),
        "-vf", vf, "-t", str(duration),
        "-c:v", "libx264", "-preset", "fast", "-crf", "20", "-pix_fmt", "yuv420p",
        "-r", str(FPS),
        str(output_path),
    ], capture_output=True, check=True)


# Effect sequence (fallback only, Kling handles animation)
EFFECT_SEQUENCE = [
    "zoom_in", "zoom_out", "zoom_in", "zoom_in", "zoom_out",
    "zoom_in", "zoom_out", "zoom_in", "zoom_in", "zoom_out", "zoom_in",
]


# ── Step 3: TTS (Edge TTS) ────────────────────────────────────────────
async def generate_tts(text: str, path: Path) -> list[dict]:
    """Generate narration with Edge TTS + sentence-based word timestamps."""
    voice = "ru-RU-DmitryNeural"
    comm = edge_tts.Communicate(text, voice, rate="+30%")
    sentence_boundaries = []
    path.parent.mkdir(parents=True, exist_ok=True)

    with open(path, "wb") as f:
        async for chunk in comm.stream():
            if chunk["type"] == "audio":
                f.write(chunk["data"])
            elif chunk["type"] in ("WordBoundary", "SentenceBoundary"):
                sentence_boundaries.append({
                    "text": chunk["text"],
                    "offset_ms": chunk["offset"] / 10000,
                    "duration_ms": chunk["duration"] / 10000,
                })

    # Distribute words evenly within each sentence boundary
    word_timestamps = []
    for sb in sentence_boundaries:
        words = sb["text"].split()
        if not words:
            continue
        sent_start = sb["offset_ms"]
        sent_dur = sb["duration_ms"]
        per_word = sent_dur / len(words)
        for i, w in enumerate(words):
            word_timestamps.append({
                "word": w,
                "offset_ms": sent_start + i * per_word,
                "duration_ms": per_word,
            })

    return word_timestamps


def audio_duration(path: Path) -> float:
    r = subprocess.run(
        ["ffprobe", "-v", "quiet", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
        capture_output=True, text=True)
    return float(r.stdout.strip())


# ── Step 4: Subtitles ──────────────────────────────────────────────────
ASS_HEADER = """[Script Info]
Title: Story
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Montserrat,80,&H0000FFFF,&H000000FF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,4,0,5,60,60,500,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def ms_to_ass(ms: float) -> str:
    t = ms / 1000
    return f"{int(t//3600)}:{int((t%3600)//60):02d}:{t%60:05.2f}"


def make_subtitles(timestamps: list[dict], path: Path):
    """Yellow subtitles — fixed center position, 3-5 words per group, no overlap."""
    events = []
    wpg = 4  # words per group

    prev_end = 0
    for i in range(0, len(timestamps), wpg):
        group = timestamps[i:i + wpg]
        g_start = max(group[0]["offset_ms"], prev_end)  # no overlap
        g_end = group[-1]["offset_ms"] + group[-1]["duration_ms"]

        text = " ".join(w["word"].upper() for w in group)
        # \an5 = fixed center position, \pos(540,960) = exact center of 1080x1920
        events.append(
            f"Dialogue: 0,{ms_to_ass(g_start)},{ms_to_ass(g_end)},Default,,0,0,0,,{{\\an5\\pos(540,960)}}{text}"
        )
        prev_end = g_end

    with open(path, "w", encoding="utf-8") as f:
        f.write(ASS_HEADER + "\n".join(events) + "\n")


# ── Step 5: Assembly ────────────────────────────────────────────────────
def get_scene_timings(timestamps: list[dict], scenes: list[dict]) -> list[dict]:
    """Map each scene to its time range from word timestamps."""
    timings = []
    wi = 0
    for sc in scenes:
        wc = len(sc["narration"].split())
        if wi >= len(timestamps):
            break
        start = timestamps[wi]["offset_ms"]
        end_i = min(wi + wc - 1, len(timestamps) - 1)
        end = timestamps[end_i]["offset_ms"] + timestamps[end_i]["duration_ms"] + 400
        timings.append({"start_s": start / 1000, "end_s": end / 1000, "dur_s": (end - start) / 1000})
        wi += wc
    return timings


def assemble(scene_clips: list[Path], audio_path: Path, sub_path: Path, output_path: Path):
    """Concat clips + audio + subtitles + background music -> final."""

    n = len(scene_clips)
    if n == 1:
        concat_vid = scene_clips[0]
    else:
        list_file = WORK_DIR / "list.txt"
        with open(list_file, "w") as f:
            for c in scene_clips:
                f.write(f"file '{c}'\n")
        concat_vid = WORK_DIR / "concat.mp4"
        subprocess.run([
            "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(list_file),
            "-c:v", "libx264", "-preset", "fast", "-crf", "20", "-pix_fmt", "yuv420p",
            "-r", str(FPS),
            str(concat_vid),
        ], capture_output=True, check=True)

    # Pick background music — dark ambient for this theme
    music_files = list(MUSIC_DIR.glob("*.mp3"))
    music_input = []
    music_filter = ""
    dark_music = MUSIC_DIR / "wonder-kids.mp3"
    if music_files:
        music_file = dark_music if dark_music.exists() else random.choice(music_files)
        music_input = ["-i", str(music_file)]
        # Mix: voice at full volume, music at 20% volume, fade out last 3 sec
        voice_dur = audio_duration(audio_path)
        music_filter = f"[2:a]aloop=loop=-1:size=2e+09,atrim=0:{voice_dur},volume=0.20,afade=t=out:st={voice_dur-3}:d=3[bg];[1:a][bg]amix=inputs=2:duration=first:dropout_transition=2[aout]"
        audio_map = ["-map", "[aout]"]
    else:
        music_filter = ""
        audio_map = ["-map", "1:a"]

    # Final: video + voice + music + subtitles
    fontsdir = f":fontsdir={FONT_PATH.parent}" if FONT_PATH.exists() else ""

    if music_filter:
        cmd = [
            "ffmpeg", "-y",
            "-i", str(concat_vid),
            "-i", str(audio_path),
        ] + music_input + [
            "-filter_complex", f"{music_filter}",
            "-vf", f"ass={sub_path}{fontsdir}",
            "-map", "0:v",
        ] + audio_map + [
            "-c:v", "libx264", "-preset", "medium", "-crf", "18",
            "-c:a", "aac", "-b:a", "192k",
            "-shortest", "-movflags", "+faststart",
            str(output_path),
        ]
    else:
        cmd = [
            "ffmpeg", "-y",
            "-i", str(concat_vid), "-i", str(audio_path),
            "-vf", f"ass={sub_path}{fontsdir}",
            "-map", "0:v", "-map", "1:a",
            "-c:v", "libx264", "-preset", "medium", "-crf", "18",
            "-c:a", "aac", "-b:a", "192k",
            "-shortest", "-movflags", "+faststart",
            str(output_path),
        ]

    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        print(f"  Assembly error: {result.stderr[-500:]}")
        # Fallback: no music
        cmd_fallback = [
            "ffmpeg", "-y",
            "-i", str(concat_vid), "-i", str(audio_path),
            "-vf", f"ass={sub_path}{fontsdir}",
            "-map", "0:v", "-map", "1:a",
            "-c:v", "libx264", "-preset", "medium", "-crf", "18",
            "-c:a", "aac", "-b:a", "192k",
            "-shortest", "-movflags", "+faststart",
            str(output_path),
        ]
        subprocess.run(cmd_fallback, capture_output=True, check=True)
        print("  Assembled without music (fallback)")
    else:
        print(f"  Assembled with music: {music_file.name}" if music_files else "  Assembled without music")


# ── Main ────────────────────────────────────────────────────────────────
def main():
    print("=" * 60)
    print("Story Short Generator | Local SDXL + Ken Burns")
    print(f"Scenes: {len(SCENES)} | Output: {WIDTH}x{HEIGHT}")
    print("=" * 60)

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    WORK_DIR.mkdir(parents=True, exist_ok=True)

    # ── 1. Generate Images ──
    print(f"\n[1/5] Generating {len(SCENES)} illustrations (Local SDXL)...")
    images = []
    for i, sc in enumerate(SCENES):
        raw = WORK_DIR / f"img_raw_{i:02d}.png"
        upscaled = WORK_DIR / f"img_{i:02d}.png"
        try:
            generate_image(sc["image"], raw, i)
            upscale_image(raw, upscaled)
        except Exception as e:
            print(f"  [{i+1}] FAILED: {e}")
            # Dark gradient placeholder
            subprocess.run([
                "ffmpeg", "-y", "-f", "lavfi", "-i",
                f"color=c=#0a1628:s={WIDTH}x{HEIGHT}:d=1",
                "-frames:v", "1", str(upscaled),
            ], capture_output=True)
        images.append(upscaled)

    # ── 2. TTS ──
    print("\n[2/5] Generating narration (Edge TTS)...")
    full_text = " ".join(sc["narration"] for sc in SCENES)
    audio_path = WORK_DIR / "voice.mp3"
    timestamps = asyncio.run(generate_tts(full_text, audio_path))
    dur = audio_duration(audio_path)
    print(f"  Audio: {dur:.1f}s, {len(timestamps)} words")

    # Save timestamps for debugging
    with open(WORK_DIR / "timestamps.json", "w") as f:
        json.dump(timestamps, f, ensure_ascii=False, indent=2)

    # ── 3. Subtitles ──
    print("\n[3/5] Generating subtitles...")
    sub_path = WORK_DIR / "subs.ass"
    make_subtitles(timestamps, sub_path)

    # ── 4. Ken Burns Animation ──
    timings = get_scene_timings(timestamps, SCENES)

    if not timings:
        per_scene = dur / len(SCENES)
        timings = [{"start_s": i * per_scene, "end_s": (i+1) * per_scene, "dur_s": per_scene} for i in range(len(SCENES))]

    print(f"\n[4/5] Animating {len(SCENES)} scenes (Kling AI)...")
    clips = []
    for i, (sc, img, tm) in enumerate(zip(SCENES, images, timings)):
        clip_path = WORK_DIR / f"clip_{i:02d}.mp4"
        scene_dur = max(tm["dur_s"], 2.0)

        print(f"  Scene {i+1}/{len(SCENES)}: {scene_dur:.1f}s ...", end=" ", flush=True)
        ken_burns_fallback(img, clip_path, scene_dur)
        clips.append(clip_path)
        print("done")

    # ── 5. Assemble ──
    print("\n[5/5] Assembling final video...")
    final = OUTPUT_DIR / "final.mp4"
    assemble(clips, audio_path, sub_path, final)

    mb = final.stat().st_size / (1024 * 1024)
    dur_final = audio_duration(final)
    print(f"\n{'='*60}")
    print(f"DONE! {final}")
    print(f"Size: {mb:.1f} MB | Duration: {dur_final:.1f}s")
    print(f"{'='*60}")


if __name__ == "__main__":
    main()
