"""Word-by-word captions (ASS) and the final mix."""
from __future__ import annotations

import random
import re
import subprocess
from pathlib import Path

TARGET_LUFS = -14.0   # YouTube's playback loudness
PEAK_LIMIT = 0.79     # about -2 dBFS (AAC encoding adds a little)


def _lufs(path: Path, seconds: float | None = None, start: float = 0.0) -> float | None:
    """Integrated loudness of a file (optionally only N seconds from `start`)."""
    cmd = ["ffmpeg", "-hide_banner", "-nostats"]
    if start:
        cmd += ["-ss", f"{start:.2f}"]
    if seconds:
        cmd += ["-t", str(seconds)]
    cmd += ["-i", str(path), "-af", "ebur128", "-f", "null", "-"]
    r = subprocess.run(cmd, capture_output=True, text=True)
    found = re.findall(r"I:\s+(-?[\d.]+) LUFS", r.stderr)
    return float(found[-1]) if found else None


def _voice_gain_db(voice: Path) -> float:
    """Measure the voice's integrated loudness once, return the steady gain to reach the target.
    (Single-pass loudnorm keeps changing the gain, which pumps up hiss in the pauses.)"""
    lufs = _lufs(voice)
    if lufs is None:
        return 0.0
    return max(-20.0, min(20.0, TARGET_LUFS - lufs))


def _music_start(track: Path, need: float) -> float:
    """Skip the quiet fade-in: start somewhere in the body of the track (random, so videos differ)."""
    try:
        from media import probe_duration
        length = probe_duration(track)
    except Exception:  # noqa: BLE001
        return 0.0
    lo, hi = min(25.0, length * 0.15), length - need - 5
    return random.uniform(lo, hi) if hi > lo else 0.0


def _music_gain_db(track: Path, music_cfg: dict, start: float, need: float) -> float:
    """Bring the part of the track we use to the same level under the voice, however loud or
    soft it was made. target_lufs -30 sits about 16 dB under the voice."""
    target = music_cfg.get("target_lufs")
    if target is None:  # old setting: a fixed cut
        return float(music_cfg.get("volume_db", -22))
    lufs = _lufs(track, seconds=need, start=start)
    if lufs is None:
        return float(music_cfg.get("volume_db", -22))
    return max(-40.0, min(10.0, float(target) - lufs))


def _ts(t: float) -> str:
    t = max(0.0, t)
    h, rem = divmod(t, 3600)
    m, s = divmod(rem, 60)
    return f"{int(h)}:{int(m):02d}:{s:05.2f}"


def _clean(w: str) -> str:
    return w.replace("{", "").replace("}", "").replace("\\", "").strip()


def write_captions(segments: list[dict], cfg: dict, path: Path) -> Path:
    c, v = cfg["captions"], cfg["video"]
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {v['width']}
PlayResY: {v['height']}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,{c['font']},{c['size']},{c['text_color']},&H000000FF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,{c['outline']},3,2,70,70,{c['position_from_bottom']},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    events = []  # [start, end, text]
    n = max(1, int(c["words_per_chunk"]))
    for seg in segments:
        words = [w for w in seg["words"] if _clean(w["word"])]
        for i in range(0, len(words), n):
            chunk = words[i : i + n]
            chunk_end = chunk[-1]["end"]
            for j, w in enumerate(chunk):
                start = w["start"]
                end = chunk[j + 1]["start"] if j + 1 < len(chunk) else chunk_end + 0.08
                parts = []
                for k, x in enumerate(chunk):
                    txt = _clean(x["word"])
                    if c.get("uppercase", True):
                        txt = txt.upper()
                    if k == j:
                        parts.append(f"{{\\c{c['highlight_color']}}}{txt}{{\\c{c['text_color']}}}")
                    else:
                        parts.append(txt)
                pop = "{\\fscx108\\fscy108\\t(0,90,\\fscx100\\fscy100)}" if j == 0 else ""
                events.append([start, end, f"{pop}{' '.join(parts)}"])
    # Never let two captions be on screen at once: end each one when the next begins.
    for cur, nxt in zip(events, events[1:]):
        cur[1] = max(cur[0], min(cur[1], nxt[0]))
    lines = [f"Dialogue: 0,{_ts(s)},{_ts(e)},Cap,,0,0,0,,{t}" for s, e, t in events]
    path.write_text(header + "\n".join(lines) + "\n", encoding="utf-8")
    return path


def final_mix(visuals: Path, voice: Path, captions: Path, out: Path, cfg: dict) -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    music_cfg = cfg.get("music", {})
    tracks = sorted(Path(music_cfg.get("folder", "music")).glob("*.mp3")) if music_cfg.get("enabled") else []
    sub = str(captions.resolve()).replace("\\", "/").replace(":", "\\:").replace("'", "\\'")
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", str(visuals), "-i", str(voice)]
    gain = _voice_gain_db(voice)
    level = f"volume={gain:.2f}dB,alimiter=limit={PEAK_LIMIT}:attack=5:release=50:level=false"
    if tracks:
        track = random.choice(tracks)
        try:
            from media import probe_duration
            need = probe_duration(voice) + 1
        except Exception:  # noqa: BLE001
            need = 60.0
        start = _music_start(track, need)
        mgain = _music_gain_db(track, music_cfg, start, need)
        print(f"[render] music: {track.name} from {start:.0f}s at {mgain:+.1f} dB")
        cmd += ["-stream_loop", "-1", "-ss", f"{start:.2f}", "-i", str(track)]
        afilter = (f"[1:a]{level}[vo];"
                   f"[2:a]volume={mgain:.2f}dB[m];"
                   f"[vo][m]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[a]")
    else:
        afilter = f"[1:a]{level}[a]"
    cmd += [
        "-filter_complex", f"[0:v]ass='{sub}'[v];{afilter}",
        "-map", "[v]", "-map", "[a]",
        "-c:v", "libx264", "-preset", "medium", "-crf", str(cfg["video"]["crf"]), "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "160k", "-ar", "44100",
        "-shortest", "-movflags", "+faststart", str(out),
    ]
    subprocess.run(cmd, check=True)
    return out
