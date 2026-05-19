"""
TTS for EN channel — fal.ai ElevenLabs Multilingual v2, voice: Bill.

Drop-in replacement for the Edge TTS path in auto_generate.py when
generating English content. Requires fal.ai balance.

Cost: ~$0.08 per video (833 chars × $0.0001), retry +$0.08 if audio >56s.

Usage:
    from src.tts_en import generate_tts_en
    timestamps = generate_tts_en(text, audio_path, rate="+10%")

Voice tuning (validated by Max 2026-05-19 from A/B/C/D/E/F/G test):
    voice="Bill", stability=0.25, style=0.85, speed=1.08, similarity_boost=0.75
"""
import os
import urllib.request
from pathlib import Path

import fal_client


def generate_tts_en(text: str, path: Path, rate: str = "+10%") -> list[dict]:
    """Generate EN narration via fal.ai ElevenLabs (Bill voice) + word timestamps.

    Args:
        text: Full narration text.
        path: Output mp3 path.
        rate: Edge-style rate string ("+10%" default, "+20%" for retry when audio >56s).

    Returns:
        List of {"word": str, "offset_ms": float, "duration_ms": float}
    """
    speed = 1.20 if rate == "+20%" else 1.08

    path.parent.mkdir(parents=True, exist_ok=True)
    result = fal_client.subscribe(
        "fal-ai/elevenlabs/tts/multilingual-v2",
        arguments={
            "text": text,
            "voice": "Bill",
            "stability": 0.25,
            "similarity_boost": 0.75,
            "style": 0.85,
            "speed": speed,
            "language_code": "en",
        },
    )
    urllib.request.urlretrieve(result["audio"]["url"], str(path))

    # Distribute words evenly across actual audio duration.
    # ElevenLabs Multilingual v2 doesn't expose word boundaries via fal,
    # but even distribution is accurate enough for 4-word subtitle groups.
    import subprocess
    r = subprocess.run(
        ["ffprobe", "-v", "quiet", "-show_entries", "format=duration",
         "-of", "csv=p=0", str(path)],
        capture_output=True, text=True,
    )
    total_dur_ms = float(r.stdout.strip()) * 1000
    words = text.split()
    per_word = total_dur_ms / max(len(words), 1)
    return [
        {"word": w, "offset_ms": i * per_word, "duration_ms": per_word}
        for i, w in enumerate(words)
    ]
