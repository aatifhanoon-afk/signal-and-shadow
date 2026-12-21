"""Send the finished video to Telegram and/or upload it with the YouTube Data API."""
from __future__ import annotations

import os
from pathlib import Path

import requests


def metadata_text(script: dict, cfg: dict) -> tuple[str, str, list[str]]:
    tags = list(dict.fromkeys(
        [h if h.startswith("#") else f"#{h}" for h in script.get("hashtags", [])]
        + cfg["publish"].get("default_hashtags", [])
    ))[:6]
    desc = script.get("description", "").strip()
    if script.get("kind") == "story":
        desc += "\n\nAn original sci-fi micro-story. Fiction, not real events."
    if script.get("sources"):
        desc += f"\n\nSource: {script['sources']}"
    desc += "\n\nFootage: Pixabay / Pexels. Voice: AI text-to-speech. Script: AI-assisted."
    desc += "\n\n" + " ".join(tags)
    return script["title"], desc, tags


# ---------------- Telegram (free, recommended) ----------------

def _tg(method: str, **kw):
    token = os.getenv("TELEGRAM_BOT_TOKEN")
    r = requests.post(f"https://api.telegram.org/bot{token}/{method}", timeout=180, **kw)
    if r.status_code != 200:
        raise RuntimeError(f"Telegram {method} {r.status_code}: {r.text[:300]}")
    return r.json()


def telegram_ready() -> bool:
    return bool(os.getenv("TELEGRAM_BOT_TOKEN") and os.getenv("TELEGRAM_CHAT_ID"))


def send_telegram(video: Path, script: dict, cfg: dict) -> None:
    chat = os.getenv("TELEGRAM_CHAT_ID")
    title, desc, _ = metadata_text(script, cfg)
    size_mb = video.stat().st_size / 1e6
    if size_mb < 49:
        with open(video, "rb") as f:
            _tg("sendVideo", data={"chat_id": chat, "caption": f"🎬 {title}"[:1000],
                                   "supports_streaming": "true", "width": cfg["video"]["width"],
                                   "height": cfg["video"]["height"]},
                files={"video": (video.name, f, "video/mp4")})
    else:
        _tg("sendMessage", data={"chat_id": chat, "text":
            f"Video is {size_mb:.0f} MB (Telegram bots max 50 MB). Download it from the "
            f"GitHub Actions run 'Artifacts' section instead."})
    notes = script.get("fact_check_notes") or []
    _tg("sendMessage", data={"chat_id": chat, "text":
        f"TITLE (copy):\n{title}\n\nDESCRIPTION (copy):\n{desc}"[:4000]})
    if notes:  # separate message, so it never gets pasted into the public description
        _tg("sendMessage", data={"chat_id": chat, "text":
            ("⚠️ PRIVATE - do not paste into YouTube. Fact-check notes:\n- "
             + "\n- ".join(notes))[:4000]})
    print("[publish] sent to Telegram")


def notify_failure(msg: str) -> None:
    if telegram_ready():
        try:
            _tg("sendMessage", data={"chat_id": os.getenv("TELEGRAM_CHAT_ID"),
                                     "text": f"❌ Shorts bot failed today:\n{msg[:3500]}"})
        except Exception:  # noqa: BLE001
            pass


# ---------------- YouTube Data API ----------------

def youtube_ready() -> bool:
    return all(os.getenv(k) for k in ("YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN"))


def upload_youtube(video: Path, script: dict, cfg: dict) -> str:
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload

    creds = Credentials(
        None,
        refresh_token=os.getenv("YT_REFRESH_TOKEN"),
        client_id=os.getenv("YT_CLIENT_ID"),
        client_secret=os.getenv("YT_CLIENT_SECRET"),
        token_uri="https://oauth2.googleapis.com/token",
        scopes=["https://www.googleapis.com/auth/youtube.upload"],
    )
    yt = build("youtube", "v3", credentials=creds, cache_discovery=False)
    title, desc, _ = metadata_text(script, cfg)
    body = {
        "snippet": {
            "title": title[:100],
            "description": desc[:4900],
            "tags": [t.lstrip("#") for t in script.get("tags", [])][:15],
            "categoryId": str(cfg["publish"]["youtube_category_id"]),
        },
        "status": {
            "privacyStatus": cfg["publish"]["youtube_privacy"],
            "selfDeclaredMadeForKids": bool(cfg["publish"]["made_for_kids"]),
        },
    }
    req = yt.videos().insert(part="snippet,status", body=body,
                             media_body=MediaFileUpload(str(video), chunksize=-1, resumable=True,
                                                        mimetype="video/mp4"))
    resp = None
    while resp is None:
        _, resp = req.next_chunk()
    vid = resp["id"]
    print(f"[publish] uploaded to YouTube: https://youtu.be/{vid}")
    return vid
