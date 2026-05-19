#!/usr/bin/env python3
"""
Auto-generate YouTube Shorts — kids educational content in Russian.

Uses Claude Haiku for script generation, fal.ai Flux for images,
Edge TTS for narration, Ken Burns animation, FFmpeg assembly.

Usage:
  python -m src.auto_generate                          # 1 random topic
  python -m src.auto_generate --count 3                # 3 videos
  python -m src.auto_generate --topic "что если луна исчезнет"
"""

import os
import sys
import json
import asyncio
import subprocess
import random
import re
import urllib.request
import traceback
from datetime import datetime
from pathlib import Path
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

import anthropic
import edge_tts
import fal_client

os.environ["FAL_KEY"] = os.getenv("FAL_KEY", "")

# ── Telegram Notification (optional, via Telethon) ─────────────────────
# Set TG_API_ID, TG_API_HASH, TG_SESSION, TG_TO_USER in env to enable.
TG_API_ID = int(os.getenv("TG_API_ID", "0") or "0")
TG_API_HASH = os.getenv("TG_API_HASH", "")
TG_SESSION = os.getenv("TG_SESSION", "")
TG_TO_USER = os.getenv("TG_TO_USER", "")


def notify_telegram(message: str):
    """Send notification via Telethon. No-op if env vars are not set."""
    if not (TG_API_ID and TG_API_HASH and TG_SESSION and TG_TO_USER):
        return
    try:
        from telethon.sync import TelegramClient
        client = TelegramClient(TG_SESSION, TG_API_ID, TG_API_HASH)
        client.start()
        client.send_message(TG_TO_USER, message)
        client.disconnect()
        print("  [TG] Notification sent")
    except Exception as e:
        print(f"  [TG] Failed to send: {e}")

# ── Config ──────────────────────────────────────────────────────────────
ROOT = Path(__file__).resolve().parent.parent
FONT_PATH = ROOT / "assets" / "fonts" / "Montserrat-Bold.ttf"
MUSIC_DIR = ROOT / "assets" / "music"
TOPICS_HISTORY = ROOT / "data" / "topics_history.json"
WIDTH, HEIGHT = 1080, 1920
IMG_WIDTH, IMG_HEIGHT = 768, 1344
FPS = 30
NUM_SCENES = 8

CLAUDE_MODEL = "claude-haiku-4-5-20251001"

EFFECT_SEQUENCE = [
    "zoom_in", "zoom_out", "pan_left", "zoom_in", "pan_right",
    "zoom_out", "pan_up", "zoom_in",
]

# ── YouTube Upload Config ─────────────────────────────────────────────
YT_CLIENT_SECRETS = ROOT / "data" / "client_secret.json"
YT_TOKEN_FILE = ROOT / "data" / "youtube_token.json"
YT_SCOPES = ["https://www.googleapis.com/auth/youtube"]
YT_HASHTAGS = "#shorts #факты #дети #наука #интересно"
YT_TAGS = ["shorts", "facts", "kids", "science", "education", "russian",
           "факты", "дети", "наука", "интересно", "образование"]
YT_CATEGORY_ID = "27"  # Education


def upload_to_youtube(video_path: Path, topic: str, metadata: dict | None = None) -> dict | None:
    """Upload video to YouTube. Returns {"id": ..., "url": ...} or None on failure."""
    try:
        from google.oauth2.credentials import Credentials
        from google_auth_oauthlib.flow import InstalledAppFlow
        from google.auth.transport.requests import Request
        from googleapiclient.discovery import build
        from googleapiclient.http import MediaFileUpload
    except ImportError:
        print("  [UPLOAD] google-api-python-client not installed, skipping upload")
        return None

    # Auth
    creds = None
    if YT_TOKEN_FILE.exists():
        creds = Credentials.from_authorized_user_file(str(YT_TOKEN_FILE), YT_SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            print("  [UPLOAD] Refreshing YouTube token...")
            creds.refresh(Request())
            YT_TOKEN_FILE.write_text(creds.to_json())
        else:
            if not YT_CLIENT_SECRETS.exists():
                print(f"  [UPLOAD] Missing {YT_CLIENT_SECRETS}. Download from Google Cloud Console.")
                print("  [UPLOAD] Skipping upload.")
                return None
            print("  [UPLOAD] First-time auth — opening browser...")
            flow = InstalledAppFlow.from_client_secrets_file(str(YT_CLIENT_SECRETS), YT_SCOPES)
            creds = flow.run_local_server(port=0)
            YT_TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
            YT_TOKEN_FILE.write_text(creds.to_json())
            print("  [UPLOAD] Token saved.")

    youtube = build("youtube", "v3", credentials=creds)

    if metadata:
        title = metadata.get("youtube_title", topic)[:100]
        description = metadata.get("youtube_description", f"{topic}\n\n{YT_HASHTAGS}")
        tags = metadata.get("youtube_tags", YT_TAGS)
    else:
        title = topic[:100]
        description = f"{topic}\n\n{YT_HASHTAGS}"
        tags = YT_TAGS

    body = {
        "snippet": {
            "title": title,
            "description": description,
            "tags": tags,
            "categoryId": YT_CATEGORY_ID,
            "defaultLanguage": "ru",
        },
        "status": {
            "privacyStatus": "public",
            "selfDeclaredMadeForKids": False,
        },
    }

    media = MediaFileUpload(str(video_path), mimetype="video/mp4",
                            resumable=True, chunksize=1024 * 1024)

    request = youtube.videos().insert(
        part="snippet,status",
        body=body,
        media_body=media,
    )

    print(f"  [UPLOAD] Uploading '{title}'...")
    response = None
    while response is None:
        status, response = request.next_chunk()
        if status:
            pct = int(status.progress() * 100)
            print(f"  [UPLOAD] {pct}%...", end="\r", flush=True)

    video_id = response["id"]
    url = f"https://youtube.com/shorts/{video_id}"
    print(f"  [UPLOAD] Done! {url}")
    return {"id": video_id, "url": url}


# ── Topics History ──────────────────────────────────────────────────────
def load_topics_history() -> list[str]:
    if TOPICS_HISTORY.exists():
        return json.loads(TOPICS_HISTORY.read_text(encoding="utf-8"))
    return []


def save_topic(topic: str):
    TOPICS_HISTORY.parent.mkdir(parents=True, exist_ok=True)
    history = load_topics_history()
    history.append(topic)
    TOPICS_HISTORY.write_text(json.dumps(history, ensure_ascii=False, indent=2), encoding="utf-8")


def _normalize(text: str) -> set[str]:
    """Extract meaningful words (3+ chars) from topic for similarity check."""
    text = text.lower()
    text = re.sub(r"[^a-zа-яё0-9\s]", " ", text)
    return {w for w in text.split() if len(w) >= 3}


def is_topic_duplicate(new_topic: str, history: list[str], threshold: float = 0.5) -> bool:
    """Check if new topic is too similar to any existing topic (Jaccard similarity)."""
    new_words = _normalize(new_topic)
    if not new_words:
        return False
    for old_topic in history:
        old_words = _normalize(old_topic)
        if not old_words:
            continue
        intersection = new_words & old_words
        union = new_words | old_words
        similarity = len(intersection) / len(union)
        if similarity >= threshold:
            print(f"  [DEDUP] '{new_topic}' too similar to '{old_topic}' ({similarity:.0%})")
            return True
    return False


MAX_GENERATE_ATTEMPTS = 5


# ── Claude Script Generation ───────────────────────────────────────────
def generate_script(topic: str | None = None) -> dict:
    """Ask Claude to generate a viral kids short script.

    Returns: {"topic": str, "scenes": [{"narration": str, "image": str}, ...]}
    """
    client = anthropic.Anthropic()
    history = load_topics_history()
    history_text = ", ".join(history[-50:]) if history else "пока нет"

    if topic:
        topic_instruction = f'Тема видео: "{topic}". Используй именно эту тему.'
    else:
        topic_instruction = """Придумай НОВУЮ вирусную тему. Выбирай из РАЗНЫХ категорий:
- Космос и планеты
- Человеческое тело
- Динозавры и древние существа
- Погода и стихии
- Изобретения и технологии
- Океан и подводный мир
- Еда и кулинария (интересные факты)
- Мировые рекорды
- Оптические иллюзии и мозг
- История и древние цивилизации
- Роботы и ИИ
- Математика и числа (необычные факты)

НЕ НАЧИНАЙ тему с "Животные, которые..." — эта формулировка ЗАПРЕЩЕНА."""

    prompt = f"""Ты — сценарист детского YouTube Shorts канала на русском языке.
Аудитория: дети 6-14 лет.

{topic_instruction}

Уже использованные темы (НЕ повторяй и НЕ делай похожие): {history_text}

ПРАВИЛА:
1. Ровно 8 сцен. Суммарно 100-120 слов на все 8 сцен. Это даст ~45-55 секунд озвучки.
2. Каждая сцена: 2 коротких предложения. 12-16 слов на сцену.
3. Narration на РУССКОМ языке
4. Image prompt на АНГЛИЙСКОМ, стиль: pixar 3d render, bright colorful, masterpiece, best quality
5. Image prompts должны быть подробными (15-30 слов), описывать конкретную сцену
6. Контент должен быть ОБРАЗОВАТЕЛЬНЫМ и БЕЗОПАСНЫМ для детей

СТРУКТУРА — 7-битная эмоциональная дуга (сцены 1-7), сцена 8 = CTA:
- Сцена 1 = КРЮЧОК. Вопрос или шок-факт. Зритель должен остаться.
- Сцена 2 = ЗАМЕШАТЕЛЬСТВО. Неожиданная установка: "звучит дико, но...", "никто такого не ожидал".
- Сцена 3 = НАПРЯЖЕНИЕ. Повышай ставки: "и это ещё не всё", "дальше — страннее".
- Сцена 4 = ЛЮБОПЫТСТВО. Пообещай развязку: "вот почему так происходит", "причина — безумная".
- Сцена 5 = РАСКРЫТИЕ. Сам факт, конкретно, без воды.
- Сцена 6 = ХАОС. Драматичное последствие, сенсорное и визуальное.
- Сцена 7 = ПРИНЯТИЕ. Короткое заключение или рефлексия: "и это реально работает", "так природа решила".
- Сцена 8 = CTA. Призыв подписаться: "Подписывайся, чтобы узнать больше".

СУБЪЕКТ: даже если тема звучит как список ("изобретения", "числа", "явления"), выбери ОДИН конкретный субъект и расскажи ОДНУ историю про него от начала до конца. НЕ перечисляй несколько примеров — это убьёт arc.

ПРИМЕР (тема: "Изобретения, которые работают вопреки логике"):
Сцена 1: "Что будет, если обычная ткань сделает тебя невидимым для тепловизора? Звучит как магия."
Сцена 2: "Учёные создали такой материал — невидимый плащ. И он реально работает в лаборатории."
Сцена 3: "Но это не волшебство. Внутри ткани — кристаллы, тоньше человеческого волоса в сотни раз."
Сцена 4: "Как же он прячет тепло и свет от камер? Разворачивает лучи в обход тела."
Сцена 5: "Кристаллы заставляют излучение огибать предмет — словно вода обтекает гладкий камень в реке."
Сцена 6: "Камера видит только пустоту там, где стоит живой человек. Тепловизор тоже полностью бессилен."
Сцена 7: "Военные уже шьют из этого форму. Гарри Поттер оказался ближе к правде, чем мы думали."
Сцена 8: "Подписывайся на канал, чтобы узнать больше научных чудес!"
(113 слов, ОДИН субъект — метаматериал-плащ — от начала до конца. 7 битов arc + CTA.)

Также сгенерируй метадату для YouTube:
- youtube_title: цепляющий заголовок до 70 символов, с эмодзи, вопрос или шок-факт
- youtube_description: 3-5 строк описания, хештеги внизу, призыв подписаться
- youtube_tags: 10-15 тегов релевантных теме (русский + английский)

Ответь ТОЛЬКО JSON без markdown:
{{
  "topic": "краткая тема на русском",
  "youtube_title": "заголовок с эмодзи до 70 символов",
  "youtube_description": "описание\\n\\nхештеги",
  "youtube_tags": ["тег1", "тег2", "..."],
  "scenes": [
    {{"narration": "текст на русском", "image": "english flux prompt, pixar style 3d render, bright colorful, masterpiece"}},
    ... (ровно 8 сцен)
  ]
}}"""

    response = client.messages.create(
        model=CLAUDE_MODEL,
        max_tokens=2000,
        messages=[{"role": "user", "content": prompt}],
    )

    text = response.content[0].text.strip()
    # Strip markdown code fences if present
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)

    data = json.loads(text)

    # Validate
    assert "topic" in data, "Missing 'topic' in response"
    assert "scenes" in data, "Missing 'scenes' in response"
    assert len(data["scenes"]) == NUM_SCENES, f"Expected {NUM_SCENES} scenes, got {len(data['scenes'])}"
    for i, sc in enumerate(data["scenes"]):
        assert "narration" in sc, f"Scene {i} missing 'narration'"
        assert "image" in sc, f"Scene {i} missing 'image'"

    return data


# ── Image Generation (fal.ai Flux Schnell) ─────────────────────────────
def generate_image(prompt: str, path: Path, idx: int, total: int):
    """Generate image with fal.ai Flux Schnell."""
    if path.exists() and path.stat().st_size > 50000:
        print(f"  [{idx+1}/{total}] Cached")
        return

    print(f"  [{idx+1}/{total}] Generating via fal.ai...")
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


# ── Ken Burns Animation ────────────────────────────────────────────────
def ken_burns(image_path: Path, output_path: Path, duration: float, effect: str = "zoom_in"):
    """Ken Burns animation with various effects. Uses trunc() to avoid subpixel jitter."""
    if output_path.exists() and output_path.stat().st_size > 50000:
        return

    d = int(duration * FPS)
    # Scale source 2x for smooth zoompan (more pixel headroom = less jitter)
    ow, oh = WIDTH * 2, HEIGHT * 2
    # Center expressions with trunc() to snap to integer pixels
    cx = "trunc(iw/2-(iw/zoom/2))"
    cy = "trunc(ih/2-(ih/zoom/2))"

    if effect == "zoom_in":
        zp = f"zoompan=z='min(zoom+0.0008,1.15)':x='{cx}':y='{cy}':d={d}:s={WIDTH}x{HEIGHT}:fps={FPS}"
    elif effect == "zoom_out":
        zp = f"zoompan=z='if(eq(on,1),1.15,max(zoom-0.0008,1.0))':x='{cx}':y='{cy}':d={d}:s={WIDTH}x{HEIGHT}:fps={FPS}"
    elif effect == "pan_left":
        zp = f"zoompan=z='1.08':x='trunc(if(eq(on,1),0,min(x+2,iw-iw/zoom)))':y='{cy}':d={d}:s={WIDTH}x{HEIGHT}:fps={FPS}"
    elif effect == "pan_right":
        zp = f"zoompan=z='1.08':x='trunc(if(eq(on,1),iw-iw/zoom,max(x-2,0)))':y='{cy}':d={d}:s={WIDTH}x{HEIGHT}:fps={FPS}"
    elif effect == "pan_up":
        zp = f"zoompan=z='1.08':x='{cx}':y='trunc(if(eq(on,1),ih-ih/zoom,max(y-2,0)))':d={d}:s={WIDTH}x{HEIGHT}:fps={FPS}"
    elif effect == "pan_down":
        zp = f"zoompan=z='1.08':x='{cx}':y='trunc(if(eq(on,1),0,min(y+2,ih-ih/zoom)))':d={d}:s={WIDTH}x{HEIGHT}:fps={FPS}"
    else:
        zp = f"zoompan=z='min(zoom+0.0008,1.15)':x='{cx}':y='{cy}':d={d}:s={WIDTH}x{HEIGHT}:fps={FPS}"

    vf = f"scale={ow}:{oh}:flags=lanczos,{zp}"

    subprocess.run([
        "ffmpeg", "-y", "-loop", "1", "-i", str(image_path),
        "-vf", vf, "-t", str(duration),
        "-c:v", "libx264", "-preset", "fast", "-crf", "20", "-pix_fmt", "yuv420p",
        "-r", str(FPS),
        str(output_path),
    ], capture_output=True, check=True)


# ── TTS (Edge TTS) ────────────────────────────────────────────────────
async def generate_tts(text: str, path: Path, rate: str = "+10%") -> list[dict]:
    """Generate narration with Edge TTS + word timestamps.

    RU channel uses Edge TTS Dmitry (free). For EN channel use
    generate_tts_en() in src/tts_en.py — ElevenLabs Bill via fal.ai.
    """
    voice = "ru-RU-DmitryNeural"
    comm = edge_tts.Communicate(text, voice, rate=rate)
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


# ── Subtitles ──────────────────────────────────────────────────────────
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
    """Yellow subtitles — fixed center position, 4 words per group."""
    events = []
    wpg = 4

    prev_end = 0
    for i in range(0, len(timestamps), wpg):
        group = timestamps[i:i + wpg]
        g_start = max(group[0]["offset_ms"], prev_end)
        g_end = group[-1]["offset_ms"] + group[-1]["duration_ms"]

        text = " ".join(w["word"].upper() for w in group)
        events.append(
            f"Dialogue: 0,{ms_to_ass(g_start)},{ms_to_ass(g_end)},Default,,0,0,0,,{{\\an5\\pos(540,960)}}{text}"
        )
        prev_end = g_end

    with open(path, "w", encoding="utf-8") as f:
        f.write(ASS_HEADER + "\n".join(events) + "\n")


# ── Scene Timings ──────────────────────────────────────────────────────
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


# ── Assembly ───────────────────────────────────────────────────────────
def assemble(scene_clips: list[Path], audio_path: Path, sub_path: Path, output_path: Path, work_dir: Path):
    """Concat clips + audio + subtitles + background music -> final."""
    n = len(scene_clips)
    if n == 1:
        concat_vid = scene_clips[0]
    else:
        list_file = work_dir / "list.txt"
        with open(list_file, "w") as f:
            for c in scene_clips:
                f.write(f"file '{c}'\n")
        concat_vid = work_dir / "concat.mp4"
        subprocess.run([
            "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(list_file),
            "-c:v", "libx264", "-preset", "fast", "-crf", "20", "-pix_fmt", "yuv420p",
            "-r", str(FPS),
            str(concat_vid),
        ], capture_output=True, check=True)

    # Background music (royalty-free from Mixkit)
    music_files = list(MUSIC_DIR.glob("*.mp3"))
    fontsdir = f":fontsdir={FONT_PATH.parent}" if FONT_PATH.exists() else ""

    if music_files:
        music_file = random.choice(music_files)
        voice_dur = audio_duration(audio_path)
        cmd = [
            "ffmpeg", "-y",
            "-i", str(concat_vid),
            "-i", str(audio_path),
            "-i", str(music_file),
            "-filter_complex",
            f"[2:a]aloop=loop=-1:size=2e+09,atrim=0:{voice_dur},"
            f"volume=0.12,afade=t=out:st={voice_dur-2}:d=2[bg];"
            f"[1:a][bg]amix=inputs=2:duration=first:dropout_transition=2[aout]",
            "-vf", f"ass={sub_path}{fontsdir}",
            "-map", "0:v", "-map", "[aout]",
            "-c:v", "libx264", "-preset", "medium", "-crf", "18",
            "-c:a", "aac", "-b:a", "192k",
            "-shortest", "-movflags", "+faststart",
            str(output_path),
        ]
        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode != 0:
            print(f"  Music mix failed, assembling without music...")
            music_files = []  # fallback below
        else:
            print(f"  Assembled with music: {music_file.name}")

    if not music_files:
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
            raise RuntimeError("FFmpeg assembly failed")
        print("  Assembled (voice only)")


# ── Main Pipeline ──────────────────────────────────────────────────────
def generate_video(topic: str | None = None, no_upload: bool = False) -> Path:
    """Generate one complete YouTube Short. Returns path to final.mp4."""
    now = datetime.now()
    print("=" * 60)
    print("Auto Generate | Kids Educational Short (RU)")
    print(f"Time: {now.strftime('%Y-%m-%d %H:%M')}")
    print("=" * 60)

    # ── 1. Script Generation (with dedup) ──
    print("\n[1/6] Generating script with Claude...")
    history = load_topics_history()
    script = None
    for attempt in range(1, MAX_GENERATE_ATTEMPTS + 1):
        candidate = generate_script(topic)
        chosen_topic = candidate["topic"]
        if topic or not is_topic_duplicate(chosen_topic, history):
            script = candidate
            break
        print(f"  [DEDUP] Attempt {attempt}/{MAX_GENERATE_ATTEMPTS}, retrying...")
    if script is None:
        raise RuntimeError(f"Could not generate unique topic after {MAX_GENERATE_ATTEMPTS} attempts")

    scenes = script["scenes"]
    chosen_topic = script["topic"]
    print(f"  Topic: {chosen_topic}")
    print(f"  Scenes: {len(scenes)}")
    for i, sc in enumerate(scenes):
        print(f"    {i+1}. {sc['narration'][:60]}...")

    # Save topic
    save_topic(chosen_topic)

    # Output directory
    slug = re.sub(r"[^a-zA-Zа-яА-Я0-9]", "_", chosen_topic)[:40].strip("_").lower()
    out_dir = ROOT / "output" / f"{now.strftime('%Y-%m-%d_%H-%M')}_{slug}"
    work_dir = out_dir / "tmp"
    out_dir.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)

    # Save script
    with open(out_dir / "script.json", "w", encoding="utf-8") as f:
        json.dump(script, f, ensure_ascii=False, indent=2)

    # ── 2. Generate Images ──
    print(f"\n[2/6] Generating {len(scenes)} images (fal.ai Flux Schnell)...")
    images = []
    for i, sc in enumerate(scenes):
        raw = work_dir / f"img_raw_{i:02d}.png"
        upscaled = work_dir / f"img_{i:02d}.png"
        try:
            generate_image(sc["image"], raw, i, len(scenes))
            upscale_image(raw, upscaled)
        except Exception as e:
            print(f"  [{i+1}] FAILED: {e}")
            subprocess.run([
                "ffmpeg", "-y", "-f", "lavfi", "-i",
                f"color=c=#0a1628:s={WIDTH}x{HEIGHT}:d=1",
                "-frames:v", "1", str(upscaled),
            ], capture_output=True)
        images.append(upscaled)

    # ── 3. TTS ──
    print("\n[3/6] Generating narration (Edge TTS, ru-RU-DmitryNeural)...")
    full_text = " ".join(sc["narration"] for sc in scenes)
    audio_path = work_dir / "voice.mp3"
    timestamps = asyncio.run(generate_tts(full_text, audio_path))
    dur = audio_duration(audio_path)
    print(f"  Audio: {dur:.1f}s, {len(timestamps)} words")

    # YouTube Shorts must be under 60s — re-generate TTS faster if needed
    MAX_DURATION = 56.0
    if dur > MAX_DURATION:
        new_rate = f"+{min(int((dur / MAX_DURATION - 1) * 100) + 15, 50)}%"
        print(f"  Audio {dur:.1f}s > {MAX_DURATION}s, re-generating TTS at {new_rate}...")
        timestamps = asyncio.run(generate_tts(full_text, audio_path, rate=new_rate))
        dur = audio_duration(audio_path)
        print(f"  New audio: {dur:.1f}s")

    with open(work_dir / "timestamps.json", "w") as f:
        json.dump(timestamps, f, ensure_ascii=False, indent=2)

    # ── 4. Subtitles ──
    print("\n[4/6] Generating subtitles (ASS)...")
    sub_path = work_dir / "subs.ass"
    make_subtitles(timestamps, sub_path)

    # ── 5. Ken Burns Animation ──
    timings = get_scene_timings(timestamps, scenes)
    if not timings:
        per_scene = dur / len(scenes)
        timings = [{"start_s": i * per_scene, "end_s": (i+1) * per_scene, "dur_s": per_scene} for i in range(len(scenes))]

    print(f"\n[5/6] Animating {len(scenes)} scenes (Ken Burns)...")
    clips = []
    for i, (sc, img, tm) in enumerate(zip(scenes, images, timings)):
        clip_path = work_dir / f"clip_{i:02d}.mp4"
        scene_dur = max(tm["dur_s"], 2.0)
        effect = EFFECT_SEQUENCE[i % len(EFFECT_SEQUENCE)]

        print(f"  Scene {i+1}/{len(scenes)}: {scene_dur:.1f}s ({effect}) ...", end=" ", flush=True)
        ken_burns(img, clip_path, scene_dur, effect)
        clips.append(clip_path)
        print("done")

    # ── 6. Assemble ──
    print("\n[6/6] Assembling final video...")
    final = out_dir / "final.mp4"
    assemble(clips, audio_path, sub_path, final, work_dir)

    mb = final.stat().st_size / (1024 * 1024)
    dur_final = audio_duration(final)
    print(f"\n{'='*60}")
    print(f"DONE! {final}")
    print(f"Size: {mb:.1f} MB | Duration: {dur_final:.1f}s")
    print(f"Topic: {chosen_topic}")
    print(f"{'='*60}")

    # ── 7. YouTube Upload ──
    if no_upload:
        print("\n[7/7] Upload skipped (--no-upload)")
    else:
        print("\n[7/7] Uploading to YouTube...")
        try:
            result = upload_to_youtube(final, chosen_topic, metadata=script)
            if result:
                # Save upload info alongside video
                upload_info = {
                    "video_id": result["id"],
                    "url": result["url"],
                    "topic": chosen_topic,
                    "uploaded_at": datetime.now().isoformat(),
                }
                with open(out_dir / "upload.json", "w", encoding="utf-8") as f:
                    json.dump(upload_info, f, ensure_ascii=False, indent=2)
                print(f"  YouTube URL: {result['url']}")
                notify_telegram(
                    f"<b>YT Shorts uploaded</b>\n\n"
                    f"{chosen_topic}\n"
                    f"{result['url']}\n\n"
                    f"Size: {mb:.1f} MB | Duration: {dur_final:.1f}s"
                )
            else:
                print("  Upload skipped (no credentials or missing deps)")
        except Exception as e:
            print(f"  [UPLOAD ERROR] {e}")
            traceback.print_exc()
            print("  Video saved locally, upload failed.")
            notify_telegram(f"<b>YT Shorts upload FAILED</b>\n\n{chosen_topic}\n\nError: {e}")

    return final


# ── CLI ────────────────────────────────────────────────────────────────
def main():
    import argparse
    parser = argparse.ArgumentParser(description="Auto-generate YouTube Shorts for kids (RU)")
    parser.add_argument("--topic", type=str, default=None, help="Specific topic (Russian)")
    parser.add_argument("--count", type=int, default=1, help="Number of videos to generate")
    parser.add_argument("--no-upload", action="store_true", help="Skip YouTube upload")
    args = parser.parse_args()

    results = []
    for i in range(args.count):
        if args.count > 1:
            print(f"\n{'#'*60}")
            print(f"# Video {i+1}/{args.count}")
            print(f"{'#'*60}")

        # Only pass topic for first video if generating multiple
        t = args.topic if (args.topic and i == 0) else None
        path = generate_video(t, no_upload=args.no_upload)
        results.append(path)

    if len(results) > 1:
        print(f"\n{'='*60}")
        print(f"Generated {len(results)} videos:")
        for p in results:
            print(f"  - {p}")
        print(f"{'='*60}")


if __name__ == "__main__":
    main()
