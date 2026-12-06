"""Faceless Shorts Bot - one run = one finished vertical video.

    python main.py              # full run (needs API keys in env / .env)
    python main.py --dry-run    # offline test: sample script, fake voice, gradient visuals
    python main.py --no-publish # make the video but don't send/upload it
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import shutil
import sys
import traceback
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from media import build_visuals, probe_duration  # noqa: E402
from publish import (notify_failure, send_telegram, telegram_ready,  # noqa: E402
                     upload_youtube, youtube_ready)
from render import final_mix, write_captions  # noqa: E402
from voice import synthesize  # noqa: E402
from writer import write_script  # noqa: E402

SAMPLE_SCRIPT = {
    "topic": "Octopus brains",
    "title": "An octopus has nine brains (sort of)",
    "segments": [
        {"text": "This animal can think with its arms.", "visual": "octopus"},
        {"text": "An octopus has one central brain wrapped around its throat.", "visual": "octopus underwater"},
        {"text": "But about two thirds of its neurons are not in that brain at all.", "visual": "coral reef"},
        {"text": "They sit in its eight arms, in clusters of nerve cells.", "visual": "tentacles"},
        {"text": "So each arm can taste, touch and react on its own.", "visual": "ocean floor"},
        {"text": "Scientists have seen arms keep reaching for food even when the main brain is busy elsewhere.", "visual": "marine biology lab"},
        {"text": "That's why people say an octopus has nine brains.", "visual": "deep sea"},
        {"text": "One to plan, and eight that do their own thing.", "visual": "octopus swimming"},
        {"text": "Follow for a new one every day.", "visual": "ocean waves"},
    ],
    "description": "Most of an octopus's neurons live in its arms, not its head. Here's why that matters.",
    "hashtags": ["#octopus", "#animalfacts", "#science"],
    "tags": ["octopus", "animal facts", "science facts"],
    "sources": "Smithsonian Ocean; National Geographic",
}


def load_env_file() -> None:
    """Read a local .env file (for running on your own PC)."""
    env = ROOT / ".env"
    if env.exists():
        for line in env.read_text().splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:50] or "short"


def run(args) -> int:
    cfg = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
    hist_path = ROOT / "history.json"
    history = json.loads(hist_path.read_text()) if hist_path.exists() else []
    used_ids = {str(i) if ":" in str(i) else f"px:{i}"
                for h in history for i in h.get("clip_ids", []) + h.get("pexels_ids", [])}

    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d_%H%M")
    work = ROOT / "out" / "work" / stamp
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)

    # 1. script
    script = SAMPLE_SCRIPT if args.dry_run else write_script(cfg, history, ROOT / "topics.txt")
    (work / "script.json").write_text(json.dumps(script, indent=2, ensure_ascii=False))

    # 2. voice
    voice_wav, segments = synthesize(script["segments"], cfg, work / "voice", dry_run=args.dry_run)

    # 3. visuals
    visuals, new_ids, stats = build_visuals(segments, cfg, work / "shots", used_ids, dry_run=args.dry_run)

    # 4. captions + final mix
    subs = write_captions(segments, cfg, work / "captions.ass")
    final = ROOT / "out" / "final" / f"{stamp}_{slug(script['title'])}.mp4"
    final_mix(visuals, voice_wav, subs, final, cfg)
    length = probe_duration(final)
    print(f"[done] {final.name}  ({length:.1f}s, {final.stat().st_size / 1e6:.1f} MB)")
    (final.with_suffix(".json")).write_text(json.dumps(script, indent=2, ensure_ascii=False))

    # 5. publish
    yt_id = None
    if not args.no_publish and not args.dry_run:
        mode = cfg["publish"]["mode"]
        if mode in ("telegram", "both"):
            if telegram_ready():
                send_telegram(final, script, cfg)
            else:
                print("[publish] Telegram not configured - skipping")
        if mode in ("youtube", "both"):
            if youtube_ready():
                yt_id = upload_youtube(final, script, cfg)
            else:
                print("[publish] YouTube not configured - skipping")

    # 6. remember what we made
    if not args.dry_run:
        history.append({
            "date": stamp, "title": script["title"], "topic": script.get("topic"),
            "kind": script.get("kind"), "link": script.get("link"),
            "seconds": round(length, 1), "youtube_id": yt_id, "clip_ids": new_ids,
            "shots": stats,
        })
        hist_path.write_text(json.dumps(history[-400:], indent=1, ensure_ascii=False))
    if not args.keep_work:
        shutil.rmtree(work, ignore_errors=True)
    return 0


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--dry-run", action="store_true", help="offline test with sample data")
    p.add_argument("--no-publish", action="store_true", help="don't send or upload")
    p.add_argument("--keep-work", action="store_true", help="keep temp files in out/work")
    args = p.parse_args()
    load_env_file()
    try:
        return run(args)
    except Exception as e:  # noqa: BLE001
        traceback.print_exc()
        if not args.dry_run:
            notify_failure(f"{type(e).__name__}: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
