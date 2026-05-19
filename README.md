# YouTube Shorts Bot

Automated pipeline for generating and uploading kids educational YouTube Shorts (Russian language).

**Pipeline:** Claude Haiku (script) → fal.ai Flux (images) → Edge TTS (voice) → Ken Burns (animation) → FFmpeg (assembly) → YouTube upload

## How It Works

1. **Script** — Claude Haiku generates a topic + 8 scenes (narration in Russian, image prompts in English)
2. **Images** — fal.ai Flux Schnell generates 768x1344 images, upscaled to 1080x1920
3. **TTS** — Edge TTS (ru-RU-DmitryNeural) generates narration with word timestamps
4. **Subtitles** — ASS format, yellow Montserrat 80px, centered
5. **Animation** — Ken Burns effects (zoom in/out, pan left/right/up/down) on each scene
6. **Assembly** — FFmpeg concats clips + voice + random background music + subtitles
7. **Upload** — YouTube Data API v3 (public, category: Education)

Output: `output/YYYY-MM-DD_HH-MM_{slug}/final.mp4`

## Setup

### Prerequisites

- Python 3.12+
- FFmpeg (`apt install ffmpeg`)

### Install Dependencies

```bash
cd youtube-shorts-bot
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

### API Keys (.env file)

Create `.env` in the project root:

```env
ANTHROPIC_API_KEY=sk-ant-...    # Claude API — script generation
FAL_KEY=...                      # fal.ai — image generation (Flux Schnell)
```

| API | What it does | Where to get |
|-----|-------------|--------------|
| **Anthropic (Claude)** | Generates video scripts (topic, scenes, narration, YouTube metadata) | https://console.anthropic.com → API Keys |
| **fal.ai** | Generates images from text prompts (Flux Schnell model) | https://fal.ai → Dashboard → Keys |
| **Edge TTS** | Text-to-speech (Microsoft voices) | Free, no key needed |

### YouTube Upload (Optional)

To enable auto-upload to YouTube:

1. Go to [Google Cloud Console](https://console.cloud.google.com)
2. Create a project (or use existing)
3. Enable **YouTube Data API v3** (APIs & Services → Library → search "YouTube Data API v3")
4. Create OAuth 2.0 credentials:
   - APIs & Services → Credentials → Create Credentials → OAuth client ID
   - Application type: **Desktop app**
   - Download JSON
5. Save the JSON as `data/client_secret.json`
6. On first run, a browser window opens for Google account authorization
7. Token is saved to `data/youtube_token.json` (auto-refreshes after that)

**Limits:** YouTube allows ~6 uploads/day (10,000 quota units, each upload costs ~1,600).

### Telegram Notifications (Optional)

The bot sends upload notifications via Telethon (Telegram). Configure in `src/auto_generate.py`:

- `TG_API_ID` / `TG_API_HASH` — from https://my.telegram.org
- `TG_SESSION` — path to Telethon `.session` file
- `TG_TO_USER` — Telegram username to notify

## Usage

```bash
# Generate 1 video with random topic
python -m src.auto_generate

# Generate 3 videos
python -m src.auto_generate --count 3

# Specific topic
python -m src.auto_generate --topic "что если луна исчезнет"

# Generate without uploading to YouTube
python -m src.auto_generate --no-upload
```

### Docker

```bash
# Build
docker-compose build

# Run (generates 1 video)
docker-compose run --rm shorts-bot

# Run with args
docker-compose run --rm shorts-bot python -m src.auto_generate --count 2 --no-upload
```

### Cron (auto-publish)

Example: 2 videos/day at 08:00 and 20:00 UZT:

```cron
0 3 * * * cd /path/to/youtube-shorts-bot && docker-compose run --rm shorts-bot
0 15 * * * cd /path/to/youtube-shorts-bot && docker-compose run --rm shorts-bot
```

## Changing the Niche / Ideas

### Quick: Change Topics List

Edit `config/settings.yaml` → `niche.topics_ru` (Russian) and `niche.topics_en` (English):

```yaml
niche:
  name: "space"
  topics_ru:
    - "что будет если попасть в черную дыру"
    - "почему Плутон больше не планета"
    - "как астронавты спят в космосе"
  topics_en:
    - "what happens if you fall into a black hole"
    - "why Pluto is no longer a planet"
```

These are fallback topics used by `src/script_gen.py`. The main autopilot (`src/auto_generate.py`) generates topics dynamically via Claude.

### Change Niche Completely

Edit the Claude prompt in `src/auto_generate.py` (line ~218). The category list tells Claude what topics to generate:

```python
topic_instruction = """Придумай НОВУЮ вирусную тему. Выбирай из РАЗНЫХ категорий:
- Космос и планеты
- Человеческое тело
- Динозавры и древние существа
...
```

Change these categories to whatever niche you want (cars, history, cooking, etc.).

### Change Target Audience

In the same prompt (line ~234), modify the audience and rules:

```python
prompt = f"""Ты — сценарист детского YouTube Shorts канала на русском языке.
Аудитория: дети 6-14 лет.
```

### Change Language

- TTS voice: `src/auto_generate.py` line 371 — change `"ru-RU-DmitryNeural"` to any [Edge TTS voice](https://learn.microsoft.com/en-us/azure/ai-services/speech-service/language-support)
- Script prompt: rewrite the Claude prompt in `src/auto_generate.py` to generate narration in your language
- YouTube metadata: update `YT_HASHTAGS` and `YT_TAGS` (line 75-78)

### Change Visual Style

Image prompts include style keywords. Edit the Claude prompt (line 246):

```python
5. Image prompt на АНГЛИЙСКОМ, стиль: pixar 3d render, bright colorful, masterpiece, best quality
```

Change to any style: `realistic photo`, `anime illustration`, `watercolor painting`, etc.

### Change Video Parameters

In `src/auto_generate.py`:

| Parameter | Line | Default | Description |
|-----------|------|---------|-------------|
| `NUM_SCENES` | 63 | 8 | Number of scenes per video |
| `WIDTH/HEIGHT` | 59 | 1080x1920 | Output video resolution |
| `FPS` | 60 | 30 | Frames per second |
| `MAX_DURATION` | 611 | 56s | Max duration (YouTube Shorts limit: 60s) |
| `CLAUDE_MODEL` | 64 | claude-haiku-4-5 | AI model for script generation |

## Project Structure

```
youtube-shorts-bot/
├── src/
│   ├── auto_generate.py   # Main pipeline: script → images → TTS → animation → upload
│   ├── upload.py           # YouTube Data API v3 upload (standalone)
│   ├── config.py           # YAML config loader
│   ├── script_gen.py       # Legacy script generator (separate prompts for EN/RU)
│   ├── subtitles.py        # ASS subtitle generator
│   ├── tts.py              # Edge TTS wrapper
│   ├── video.py            # Video processing utilities
│   ├── db.py               # SQLite tracking
│   └── pipeline.py         # Legacy orchestrator
├── config/
│   └── settings.yaml       # Topics, video settings, API config
├── assets/
│   ├── fonts/              # Montserrat-Bold.ttf (subtitles)
│   └── music/              # Background music tracks (.mp3)
├── data/
│   ├── client_secret.json  # YouTube OAuth credentials (don't commit)
│   ├── youtube_token.json  # YouTube auth token (don't commit)
│   ├── topics_history.json # Used topics (dedup)
│   └── shorts.db           # SQLite database
├── output/                 # Generated videos
├── Dockerfile
├── docker-compose.yml
├── requirements.txt
└── .env                    # API keys (don't commit)
```

## Costs

| Service | Per video | Per month (60 videos) |
|---------|-----------|----------------------|
| Claude Haiku (script) | ~$0.01 | ~$0.60 |
| Flux Schnell (8 images) | ~$0.02 | ~$1.20 |
| Edge TTS (voice) | FREE | FREE |
| **Total** | **~$0.03** | **~$1.80** |

## Topic Dedup

Generated topics are saved to `data/topics_history.json`. Before generating a new video, the bot checks Jaccard similarity (threshold 50%) against all previous topics to avoid repeats. Up to 5 retry attempts if a duplicate is detected.
