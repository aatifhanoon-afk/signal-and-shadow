"""Free voice-over with Microsoft Edge TTS (no API key), with word timings for captions."""
from __future__ import annotations

import asyncio
import subprocess
from pathlib import Path

import edge_tts

from media import probe_duration


async def _speak(text: str, voice: str, rate: str, mp3: Path) -> list[dict]:
    words = []
    comm = edge_tts.Communicate(text, voice, rate=rate, boundary="WordBoundary")
    with open(mp3, "wb") as f:
        async for chunk in comm.stream():
            if chunk["type"] == "audio":
                f.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                words.append({
                    "word": chunk["text"],
                    "start": chunk["offset"] / 1e7,
                    "end": (chunk["offset"] + chunk["duration"]) / 1e7,
                })
    return words


LEAD_IN = 0.04   # keep a hair of silence before the first word
TAIL = 0.12      # and after the last word, so endings don't sound clipped


def _to_wav(src: Path, dst: Path, pad: float, words: list[dict]) -> list[dict]:
    """Convert to wav, cutting edge-tts's own silence at both ends (about 0.5 s each)
    so the pause between sentences is exactly `pad`. Returns shifted word timings."""
    af = []
    shift = 0.0
    if words:
        shift = max(0.0, words[0]["start"] - LEAD_IN)
        end = words[-1]["end"] + TAIL
        af.append(f"atrim=start={shift:.3f}:end={end:.3f},asetpts=PTS-STARTPTS")
    af.append(f"apad=pad_dur={pad}")
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-i", str(src),
         "-af", ",".join(af), "-ar", "44100", "-ac", "1", str(dst)],
        check=True,
    )
    return [{**w, "start": w["start"] - shift, "end": w["end"] - shift} for w in words]


def synthesize(segments: list[dict], cfg: dict, work: Path, dry_run: bool = False) -> tuple[Path, list[dict]]:
    """Make one voice track. Returns (wav_path, segments with start/end/words filled in)."""
    work.mkdir(parents=True, exist_ok=True)
    voice, rate = cfg["voice"]["name"], cfg["voice"]["rate"]
    wavs, t = [], 0.0
    for i, seg in enumerate(segments):
        mp3, wav = work / f"v{i:02d}.mp3", work / f"v{i:02d}.wav"
        pad = 0.28  # natural breath between sentences
        if dry_run:
            words = _fake_speech(seg["text"], wav, pad)
        else:
            for attempt in range(3):
                try:
                    words = asyncio.run(_speak(seg["text"], voice, rate, mp3))
                    break
                except Exception as e:  # noqa: BLE001
                    if attempt == 2:
                        raise RuntimeError(f"edge-tts failed: {e}") from e
            words = _to_wav(mp3, wav, pad, words)
        dur = probe_duration(wav)
        seg["start"], seg["end"] = t, t + dur
        seg["words"] = [{"word": w["word"], "start": t + w["start"], "end": t + w["end"]} for w in words]
        wavs.append(wav)
        t += dur

    lst = work / "voice_list.txt"
    lst.write_text("".join(f"file '{w.resolve()}'\n" for w in wavs))
    out = work / "voice.wav"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0",
                    "-i", str(lst), "-c", "copy", str(out)], check=True)
    print(f"[voice] {t:.1f}s of narration")
    return out, segments


def _fake_speech(text: str, wav: Path, pad: float) -> list[dict]:
    """Offline stand-in for testing: a quiet tone with estimated word timings."""
    words, t = [], 0.0
    for w in text.split():
        d = 0.12 + 0.055 * len(w)
        words.append({"word": w.strip(".,!?;:\"'"), "start": t, "end": t + d})
        t += d + 0.04
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi",
                    "-i", f"sine=frequency=220:duration={t + pad}", "-af", "volume=0.05",
                    "-ar", "44100", "-ac", "1", str(wav)], check=True)
    return words
