import json
import random
import os
from anthropic import Anthropic
from .config import get_config

SYSTEM_PROMPT_EN = """You are a viral YouTube Shorts scriptwriter for an animal facts channel (style: "Viral Vodka", "What would happen if...").

Rules:
- Write exactly 60-90 words (25-40 seconds when spoken)
- Start with a KILLER hook question: "What happens if you give a hippo a grape?", "Ever wondered why...", "You won't believe what happens when..."
- Short punchy sentences. Dramatic pauses between facts.
- Include 2-3 mind-blowing animal facts
- End with: "Follow for more wild facts" or "Subscribe for more"
- Tone: excited, dramatic, storytelling. Like telling a crazy story to a friend.
- Each sentence should make the viewer want to hear the next one

Return ONLY valid JSON:
{
  "text": "the full script text",
  "title": "catchy title under 70 chars with #Shorts",
  "description": "2-3 sentence description with hashtags",
  "tags": ["tag1", "tag2", "tag3", "tag4", "tag5"],
  "pexels_queries": ["search query 1", "search query 2", "search query 3"]
}

pexels_queries should be specific animal/nature stock footage searches (e.g. "hippo underwater", "gorilla closeup", "cheetah running slow motion", "snake eating")"""

SYSTEM_PROMPT_RU = """Ты — сценарист вирусных YouTube Shorts для канала про животных (стиль: "Viral Vodka", "Что будет если...").

Правила:
- Пиши ровно 50-80 слов (25-40 секунд при озвучке)
- Начни с УБОЙНОГО крючка: "Что будет, если дать бегемоту виноградину?", "А ты знал, что...", "Ты не поверишь, что будет если..."
- Короткие рубленые предложения. Драматические паузы между фактами.
- Включи 2-3 невероятных факта о животных
- Закончи: "Подписывайся, чтобы узнать больше" или похоже
- Тон: возбуждённый, драматичный, как будто рассказываешь безумную историю другу
- Каждое предложение должно заставлять зрителя хотеть услышать следующее

Верни ТОЛЬКО валидный JSON:
{
  "text": "полный текст скрипта",
  "title": "цепляющий заголовок до 70 символов с #Shorts",
  "description": "2-3 предложения описания с хэштегами",
  "tags": ["тег1", "тег2", "тег3", "тег4", "тег5"],
  "pexels_queries": ["hippo closeup", "gorilla wild", "snake eating"]
}

pexels_queries пиши НА АНГЛИЙСКОМ — это поисковые запросы для stock footage животных."""


def generate_script(language: str, topic: str | None = None) -> dict:
    cfg = get_config()
    topics = cfg["niche"][f"topics_{language}"]
    topic = topic or random.choice(topics)

    system = SYSTEM_PROMPT_EN if language == "en" else SYSTEM_PROMPT_RU
    user_msg = f"Topic: {topic}"

    api_key = cfg["ai"].get("api_key") or os.environ.get("ANTHROPIC_API_KEY")
    client = Anthropic(api_key=api_key)

    response = client.messages.create(
        model="claude-haiku-4-5-20251001",
        max_tokens=1024,
        system=system,
        messages=[
            {"role": "user", "content": user_msg},
        ],
        temperature=0.9,
    )

    raw = response.content[0].text

    # Extract JSON from response (handle markdown code blocks)
    if "```json" in raw:
        raw = raw.split("```json")[1].split("```")[0]
    elif "```" in raw:
        raw = raw.split("```")[1].split("```")[0]

    data = json.loads(raw.strip())

    # Validate
    required = ["text", "title", "description", "tags", "pexels_queries"]
    for key in required:
        if key not in data:
            raise ValueError(f"Missing key in script: {key}")

    word_count = len(data["text"].split())
    if language == "en" and not (50 <= word_count <= 150):
        raise ValueError(f"EN script word count {word_count} out of range")
    if language == "ru" and not (40 <= word_count <= 130):
        raise ValueError(f"RU script word count {word_count} out of range")

    data["topic"] = topic
    data["language"] = language
    return data
