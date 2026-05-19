import asyncio
import edge_tts
from pathlib import Path
from .config import get_config


async def generate_speech(text: str, language: str, output_path: str) -> list[dict]:
    """Generate speech from text and return word-level timestamps."""
    cfg = get_config()
    voice = cfg["tts"]["en_voice"] if language == "en" else cfg["tts"]["ru_voice"]

    Path(output_path).parent.mkdir(parents=True, exist_ok=True)

    communicate = edge_tts.Communicate(text, voice)
    timestamps = []
    sentence_boundaries = []

    with open(output_path, "wb") as f:
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                f.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                timestamps.append({
                    "word": chunk["text"],
                    "offset_ms": chunk["offset"] / 10000,
                    "duration_ms": chunk["duration"] / 10000,
                })
            elif chunk["type"] == "SentenceBoundary":
                sentence_boundaries.append({
                    "text": chunk["text"],
                    "offset_ms": chunk["offset"] / 10000,
                    "duration_ms": chunk["duration"] / 10000,
                })

    # If no word-level timestamps, estimate from sentence boundaries
    if not timestamps and sentence_boundaries:
        timestamps = _estimate_word_timestamps(sentence_boundaries)

    return timestamps


def _estimate_word_timestamps(sentence_boundaries: list[dict]) -> list[dict]:
    """Estimate word-level timestamps from sentence boundaries."""
    timestamps = []
    for sb in sentence_boundaries:
        words = sb["text"].split()
        if not words:
            continue
        total_chars = sum(len(w) for w in words)
        if total_chars == 0:
            continue
        offset = sb["offset_ms"]
        duration = sb["duration_ms"]
        for word in words:
            word_duration = duration * (len(word) / total_chars)
            timestamps.append({
                "word": word,
                "offset_ms": offset,
                "duration_ms": word_duration,
            })
            offset += word_duration
    return timestamps


def generate_speech_sync(text: str, language: str, output_path: str) -> list[dict]:
    """Sync wrapper for generate_speech."""
    return asyncio.run(generate_speech(text, language, output_path))


def get_audio_duration(audio_path: str) -> float:
    """Get audio duration in seconds using ffprobe."""
    import subprocess
    result = subprocess.run(
        ["ffprobe", "-v", "quiet", "-show_entries", "format=duration",
         "-of", "csv=p=0", audio_path],
        capture_output=True, text=True
    )
    return float(result.stdout.strip())
