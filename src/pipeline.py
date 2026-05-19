import argparse
import random
import sys
import traceback
from pathlib import Path

from .config import load_config
from .db import (get_db, create_video, update_status, script_exists,
                 get_pending_uploads, check_quota, increment_quota)
from .script_gen import generate_script
from .tts import generate_speech_sync, get_audio_duration
from .subtitles import generate_subtitles
from .video import get_stock_clips, prepare_clip, concat_clips, assemble_final, get_random_music
from .upload import upload_video


def generate_one(language: str, topic: str | None = None, upload: bool = True):
    """Full pipeline: script -> tts -> video -> upload."""
    cfg = load_config()
    conn = get_db(cfg["db"]["path"])

    print(f"\n{'='*50}")
    print(f"Generating {language.upper()} short...")
    print(f"{'='*50}")

    # 1. Generate script
    print("[1/6] Generating script...")
    for attempt in range(3):
        try:
            script = generate_script(language, topic)
            if script_exists(conn, script["text"]):
                print(f"  Duplicate script, retrying... ({attempt+1}/3)")
                continue
            break
        except Exception as e:
            print(f"  Script gen error: {e}, retrying... ({attempt+1}/3)")
            if attempt == 2:
                raise
    else:
        print("  Failed to generate unique script after 3 attempts")
        return None

    print(f"  Title: {script['title']}")
    print(f"  Words: {len(script['text'].split())}")

    # 2. Save to DB
    video_id = create_video(
        conn, language, script["topic"], script["text"],
        script["title"], script["description"], script["tags"]
    )
    work_dir = f"output/{video_id}"
    Path(work_dir).mkdir(parents=True, exist_ok=True)

    try:
        # 3. TTS
        print("[2/6] Generating speech...")
        audio_path = f"{work_dir}/voice.mp3"
        timestamps = generate_speech_sync(script["text"], language, audio_path)
        audio_duration = get_audio_duration(audio_path)
        print(f"  Audio: {audio_duration:.1f}s, {len(timestamps)} words")

        if audio_duration > 58:
            print("  WARNING: Audio too long, may be trimmed")

        update_status(conn, video_id, "audio_done", audio_path=audio_path)

        # 4. Subtitles
        print("[3/6] Generating subtitles...")
        subtitle_path = f"{work_dir}/subs.ass"
        generate_subtitles(timestamps, subtitle_path)
        update_status(conn, video_id, "subs_done", subtitle_path=subtitle_path)

        # 5. Video assembly
        print("[4/6] Downloading stock footage...")
        raw_clips = get_stock_clips(script["pexels_queries"], conn, video_id, audio_duration)

        if not raw_clips:
            raise RuntimeError("No stock clips found. Check Pexels API key and queries.")

        print(f"  Downloaded {len(raw_clips)} clips")

        print("[5/6] Assembling video...")
        # Prepare clips (crop to vertical)
        prepared = []
        for i, clip in enumerate(raw_clips):
            prepared_path = f"{work_dir}/prep_{i}.mp4"
            try:
                prepare_clip(clip, prepared_path)
                prepared.append(prepared_path)
            except Exception:
                continue  # skip broken clips

        if not prepared:
            raise RuntimeError("No clips could be prepared")

        # Concat
        concat_path = f"{work_dir}/concat.mp4"
        concat_clips(prepared, concat_path, max_duration=audio_duration + 1)

        # Final assembly
        final_path = f"{work_dir}/final.mp4"
        music = get_random_music()
        assemble_final(concat_path, audio_path, subtitle_path, final_path, music)

        update_status(conn, video_id, "rendered", final_path=final_path,
                      video_path=final_path)
        print(f"  Video ready: {final_path}")

        # 6. Upload
        if upload and check_quota(conn) > 0:
            print("[6/6] Uploading to YouTube...")
            try:
                result = upload_video(
                    final_path, script["title"], script["description"],
                    script["tags"], language
                )
                update_status(conn, video_id, "uploaded",
                              youtube_id=result["id"], youtube_url=result["url"],
                              uploaded_at="datetime('now')")
                increment_quota(conn)
                print(f"  Uploaded: {result['url']}")
            except Exception as e:
                print(f"  Upload failed: {e}")
                update_status(conn, video_id, "rendered", error_msg=str(e))
        elif not upload:
            print("[6/6] Skipping upload (--no-upload)")
        else:
            print("[6/6] Daily quota reached, video saved for later upload")

        return video_id

    except Exception as e:
        update_status(conn, video_id, "failed", error_msg=str(e))
        print(f"  FAILED: {e}")
        traceback.print_exc()
        return None


def upload_pending():
    """Upload all rendered videos that haven't been uploaded yet."""
    cfg = load_config()
    conn = get_db(cfg["db"]["path"])

    pending = get_pending_uploads(conn)
    remaining = check_quota(conn)

    print(f"Pending videos: {len(pending)}, Quota remaining: {remaining}")

    for video in pending[:remaining]:
        try:
            tags = video["tags"].split(",") if video["tags"] else []
            result = upload_video(
                video["final_path"], video["title"], video["description"],
                tags, video["language"]
            )
            update_status(conn, video["id"], "uploaded",
                          youtube_id=result["id"], youtube_url=result["url"])
            increment_quota(conn)
            print(f"  Uploaded: {result['url']}")
        except Exception as e:
            print(f"  Failed #{video['id']}: {e}")


def main():
    parser = argparse.ArgumentParser(description="YouTube Shorts Bot")
    parser.add_argument("--lang", choices=["en", "ru"], help="Language")
    parser.add_argument("--count", type=int, default=3, help="Number of videos")
    parser.add_argument("--topic", type=str, help="Specific topic")
    parser.add_argument("--batch", action="store_true", help="Generate 3 EN + 3 RU")
    parser.add_argument("--upload-pending", action="store_true", help="Upload rendered videos")
    parser.add_argument("--no-upload", action="store_true", help="Skip upload step")
    parser.add_argument("--dry-run", action="store_true", help="Only generate script, no video")
    args = parser.parse_args()

    load_config()

    if args.upload_pending:
        upload_pending()
        return

    if args.dry_run:
        lang = args.lang or "en"
        script = generate_script(lang, args.topic)
        print(f"\nTitle: {script['title']}")
        print(f"Text: {script['text']}")
        print(f"Tags: {script['tags']}")
        print(f"Pexels queries: {script['pexels_queries']}")
        return

    if args.batch:
        for lang in ["en", "ru"]:
            for i in range(3):
                generate_one(lang, upload=not args.no_upload)
    elif args.lang:
        for i in range(args.count):
            generate_one(args.lang, args.topic, upload=not args.no_upload)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
