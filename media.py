"""Free stock footage and per-shot rendering.

Sources, tried in order: Pixabay (free key, instant signup) and Pexels (only if you
already have a key - Pexels paused new keys). If no clip is found it uses a stock photo
with a slow zoom, and finally an animated gradient, so a run never dies over visuals.
Clip IDs are stored as "pb:123" / "px:123" so the same clip is never reused.
"""
from __future__ import annotations

import math
import os
import random
import subprocess
from pathlib import Path

import requests

PEXELS = "https://api.pexels.com"
PIXABAY = "https://pixabay.com/api"


def probe_duration(path: Path) -> float:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
        capture_output=True, text=True, check=True,
    ).stdout.strip()
    return float(out)


def _ff(args: list[str]) -> None:
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *args], check=True)


def _download(url: str, dst: Path) -> Path:
    with requests.get(url, stream=True, timeout=120) as r:
        r.raise_for_status()
        with open(dst, "wb") as f:
            for block in r.iter_content(1 << 16):
                f.write(block)
    return dst


def _get(url: str, params: dict, headers: dict | None = None, name: str = "") -> dict | None:
    try:
        r = requests.get(url, params=params, headers=headers or {}, timeout=30)
        if r.status_code == 200:
            return r.json()
        print(f"[media] {name} {r.status_code} for {params.get('q') or params.get('query')}")
    except (requests.RequestException, ValueError) as e:
        print(f"[media] {name} error: {type(e).__name__}")
    return None


# ---------------- Pixabay ----------------

def _pixabay_videos(query: str, used: set) -> list[tuple[str, str]]:
    key = os.getenv("PIXABAY_API_KEY")
    if not key:
        return []
    data = _get(PIXABAY + "/videos/", {"key": key, "q": query[:100], "per_page": 20,
                                         "safesearch": "true"}, name="pixabay")
    out = []
    for h in (data or {}).get("hits", []):
        vid = f"pb:{h.get('id')}"
        if vid in used or h.get("duration", 0) < 3:
            continue
        files = [f for f in (h.get("videos") or {}).values() if f.get("url") and f.get("height")]
        files = [f for f in files if f["height"] >= 720] or files
        if not files:
            continue
        # prefer ~1080p (crisp after cropping to vertical) and skip 4K to save time
        files.sort(key=lambda f: (f["height"] > 2200, abs(f["height"] - 1080)))
        out.append((vid, files[0]["url"]))
    return out


def _pixabay_photo(query: str) -> str | None:
    key = os.getenv("PIXABAY_API_KEY")
    if not key:
        return None
    data = _get(PIXABAY + "/", {"key": key, "q": query[:100], "image_type": "photo",
                                "orientation": "vertical", "per_page": 20, "safesearch": "true"},
                name="pixabay")
    hits = (data or {}).get("hits", [])
    return random.choice(hits)["largeImageURL"] if hits else None


# ---------------- Pexels (existing keys only) ----------------

def _pexels_videos(query: str, used: set) -> list[tuple[str, str]]:
    key = os.getenv("PEXELS_API_KEY")
    if not key:
        return []
    out = []
    for orientation in ("portrait", None):
        params = {"query": query, "per_page": 15, "size": "medium"}
        if orientation:
            params["orientation"] = orientation
        data = _get(PEXELS + "/videos/search", params, {"Authorization": key}, "pexels")
        for v in (data or {}).get("videos", []):
            vid = f"px:{v['id']}"
            if vid in used or v.get("duration", 0) < 3 or any(vid == o[0] for o in out):
                continue
            files = [f for f in v.get("video_files", []) if f.get("height") and f.get("width")]
            portrait = [f for f in files if f["height"] >= f["width"] and f["height"] >= 1280]
            pool = portrait or [f for f in files if f["height"] >= 720]
            if pool:
                pool.sort(key=lambda f: (f["height"] > 2200, abs(f["height"] - 1920)))
                out.append((vid, pool[0]["link"]))
    return out


def _pexels_photo(query: str) -> str | None:
    key = os.getenv("PEXELS_API_KEY")
    if not key:
        return None
    data = _get(PEXELS + "/v1/search", {"query": query, "per_page": 10, "orientation": "portrait"},
                {"Authorization": key}, "pexels")
    photos = (data or {}).get("photos", [])
    return random.choice(photos)["src"]["large2x"] if photos else None


VIDEO_SOURCES = {"pixabay": _pixabay_videos, "pexels": _pexels_videos}
PHOTO_SOURCES = {"pixabay": _pixabay_photo, "pexels": _pexels_photo}
ORDER = ["pixabay", "pexels"]


def find_videos(query: str, need: int, used: set) -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    for name in ORDER:
        clips = VIDEO_SOURCES[name](query, used)
        random.shuffle(clips)
        for c in clips:
            if all(c[0] != f[0] for f in found):
                found.append(c)
            if len(found) >= need:
                return found
    return found


def find_photo(query: str) -> str | None:
    for name in ORDER:
        url = PHOTO_SOURCES[name](query)
        if url:
            return url
    return None


def render_shot(kind: str, src: str | None, dur: float, out: Path, cfg: dict, work: Path, idx: int) -> None:
    W, H, fps = cfg["video"]["width"], cfg["video"]["height"], cfg["video"]["fps"]
    enc = ["-an", "-r", str(fps), "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
           "-pix_fmt", "yuv420p", "-t", f"{dur:.3f}", str(out)]
    cover = f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1"

    if kind == "video":
        raw = _download(src, work / f"raw{idx:02d}.mp4")
        _ff(["-stream_loop", "-1", "-i", str(raw), "-vf", f"{cover},fps={fps}", *enc])
    elif kind == "photo":
        raw = _download(src, work / f"raw{idx:02d}.jpg")
        frames = max(1, int(dur * fps))
        zoom = (f"scale={W*2}:{H*2}:force_original_aspect_ratio=increase,crop={W*2}:{H*2},"
                f"zoompan=z='1+0.18*on/{frames}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
                f":d={frames}:s={W}x{H}:fps={fps},setsar=1")
        _ff(["-i", str(raw), "-vf", zoom, *enc])
    else:  # gradient fallback
        palette = random.choice([("0x0f2027", "0x2c5364"), ("0x232526", "0x414345"),
                                 ("0x1a2a6c", "0xb21f1f"), ("0x0b486b", "0xf56217"),
                                 ("0x141e30", "0x243b55")])
        _ff(["-f", "lavfi", "-i",
             f"gradients=s={W}x{H}:c0={palette[0]}:c1={palette[1]}:speed=0.02:r={fps}:d={dur + 0.5}",
             "-vf", "setsar=1", *enc])


def build_visuals(segments: list[dict], cfg: dict, work: Path, used_ids: set,
                  dry_run: bool = False) -> tuple[Path, list[int], dict]:
    """Render every shot and join them. Returns (silent_video, new_clip_ids, stats)."""
    global ORDER
    ORDER = cfg.get("stock", {}).get("providers", ORDER)
    work.mkdir(parents=True, exist_ok=True)
    max_shot = cfg["video"]["max_shot_seconds"]
    shots, new_ids, stats, idx = [], [], {"video": 0, "photo": 0, "gradient": 0}, 0

    for si, seg in enumerate(segments):
        dur_total = seg["end"] - seg["start"]
        n = max(1, math.ceil(dur_total / max_shot))
        clips = [] if dry_run else find_videos(seg["visual"], n, used_ids | set(new_ids))
        for k in range(n):
            dur = dur_total / n
            if si == len(segments) - 1 and k == n - 1:
                dur += 0.4  # small tail so the video never ends before the voice
            out = work / f"shot{idx:03d}.mp4"
            kind, src = "gradient", None
            if k < len(clips):
                kind, src = "video", clips[k][1]
                new_ids.append(clips[k][0])
            elif not dry_run:
                photo = find_photo(seg["visual"])
                if photo:
                    kind, src = "photo", photo
            try:
                render_shot(kind, src, dur, out, cfg, work, idx)
            except Exception as e:  # noqa: BLE001  - never die on one bad clip
                print(f"[media] {kind} shot failed ({e}); using gradient")
                kind = "gradient"
                render_shot(kind, None, dur, out, cfg, work, idx)
            stats[kind] += 1
            shots.append(out)
            idx += 1

    lst = work / "shots.txt"
    lst.write_text("".join(f"file '{s.resolve()}'\n" for s in shots))
    joined = work / "visuals.mp4"
    _ff(["-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(joined)])
    print(f"[media] shots: {stats}")
    return joined, new_ids, stats
