"""Signal & Shadow - settings window (Windows/Linux/Mac, needs only Python + PyYAML).

Edits config.yaml, topics.txt and the daily timer, then uploads the change to GitHub
and can start a video right away. Your API keys are never touched.

Start it with "Open Settings.bat" (Windows) or:  python settings_app.py
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk

import yaml

ROOT = Path(__file__).resolve().parent
CONFIG = ROOT / "config.yaml"
TOPICS = ROOT / "topics.txt"
WORKFLOW = ROOT / ".github" / "workflows" / "daily-short.yml"

DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
TYPES = ["news", "science", "story", "explainer"]
LOCAL_OFFSET_MIN = 330  # Sri Lanka = UTC+5:30
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

# A starter list. "Load all voices" fetches the full list (400+ voices, many languages).
VOICES = [
    "en-US-ChristopherNeural", "en-US-GuyNeural", "en-US-AndrewNeural", "en-US-BrianNeural",
    "en-US-EricNeural", "en-US-RogerNeural", "en-US-SteffanNeural", "en-US-AriaNeural",
    "en-US-JennyNeural", "en-US-AvaNeural", "en-US-EmmaNeural", "en-US-MichelleNeural",
    "en-GB-RyanNeural", "en-GB-ThomasNeural", "en-GB-SoniaNeural", "en-GB-LibbyNeural",
    "en-AU-WilliamMultilingualNeural", "en-AU-NatashaNeural", "en-IN-PrabhatNeural",
    "en-IN-NeerjaNeural", "ta-LK-KumarNeural", "ta-LK-SaranyaNeural", "ta-IN-ValluvarNeural",
    "ta-IN-PallaviNeural", "si-LK-SameeraNeural", "si-LK-ThiliniNeural",
]


# ---------------------------------------------------------------- file editing
def _write(path: Path, text: str) -> None:
    with open(path, "w", encoding="utf-8", newline="\n") as f:  # keep Linux line endings
        f.write(text)


def _yaml_str(s: str) -> str:
    return json.dumps(" ".join(s.split()), ensure_ascii=False)  # JSON strings are valid YAML


def set_key(text: str, section: str, key: str, value: str) -> str:
    """Replace `key:` inside top-level `section:` (including folded > lines), keeping comments."""
    lines = text.splitlines(keepends=True)
    in_sec, i = False, 0
    while i < len(lines):
        line = lines[i]
        if re.match(r"^\S", line) and not line.startswith("#"):
            in_sec = line.startswith(f"{section}:")
        m = re.match(rf"^(\s+){re.escape(key)}:", line) if in_sec else None
        if m:
            indent = len(m.group(1))
            j = i + 1
            while j < len(lines) and (lines[j].strip() == "" or
                                      len(lines[j]) - len(lines[j].lstrip()) > indent) \
                    and not lines[j].lstrip().startswith("#"):
                if lines[j].strip() == "" and (j + 1 >= len(lines) or
                                               len(lines[j + 1]) - len(lines[j + 1].lstrip()) <= indent):
                    break
                j += 1
            comment = ""
            cm = re.search(r"\s+#.*$", line.rstrip("\n")) if not re.search(r":\s*[>|]", line) else None
            if cm and value.count('"') % 2 == 0:
                comment = cm.group(0)
            lines[i:j] = [f"{m.group(1)}{key}: {value}{comment}\n"]
            return "".join(lines)
        i += 1
    raise KeyError(f"{section}.{key} not found in config.yaml")


def read_crons() -> list[str]:
    return re.findall(r'-\s*cron:\s*"([^"]+)"', WORKFLOW.read_text(encoding="utf-8"))


def cron_to_local(cron: str) -> str:
    m, h = cron.split()[:2]
    t = (int(h) * 60 + int(m) + LOCAL_OFFSET_MIN) % 1440
    return f"{t // 60:02d}:{t % 60:02d}"


def local_to_cron(hhmm: str) -> str:
    h, m = (int(x) for x in hhmm.strip().split(":"))
    if not (0 <= h < 24 and 0 <= m < 60):
        raise ValueError(hhmm)
    t = (h * 60 + m - LOCAL_OFFSET_MIN) % 1440
    return f"{t % 60} {t // 60} * * *"


def write_crons(crons: list[str]) -> None:
    text = WORKFLOW.read_text(encoding="utf-8")
    lines = text.splitlines(keepends=True)
    idx = [i for i, l in enumerate(lines) if re.match(r'^\s*-\s*cron:', l)]
    indent = re.match(r"^(\s*)", lines[idx[0]]).group(1)
    new = [f'{indent}- cron: "{c}"\n' for c in crons]
    lines[idx[0]:idx[-1] + 1] = new
    _write(WORKFLOW, "".join(lines))


# ---------------------------------------------------------------- the window
class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Signal & Shadow - Settings")
        self.geometry("820x640")
        self.minsize(720, 560)
        cfg = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))
        self.cfg = cfg

        nb = ttk.Notebook(self)
        nb.pack(fill="both", expand=True, padx=8, pady=(8, 0))
        nb.add(self._topics_tab(nb), text="  Topics  ")
        nb.add(self._schedule_tab(nb), text="  Schedule  ")
        nb.add(self._voice_tab(nb), text="  Voice  ")
        nb.add(self._niche_tab(nb), text="  Niche  ")

        bar = ttk.Frame(self)
        bar.pack(fill="x", padx=8, pady=8)
        ttk.Button(bar, text="Save", command=self.save).pack(side="left")
        ttk.Button(bar, text="Save + upload to GitHub", command=self.save_and_upload).pack(side="left", padx=6)
        ttk.Button(bar, text="Make a video now", command=self.run_now).pack(side="left")
        self.status = tk.StringVar(value="Ready. Changes take effect on GitHub after 'upload'.")
        ttk.Label(self, textvariable=self.status, foreground="#555").pack(fill="x", padx=10)
        self.log = tk.Text(self, height=7, state="disabled", bg="#111", fg="#ddd", font=("Consolas", 9))
        self.log.pack(fill="x", padx=8, pady=(2, 8))

    # ---- Topics
    def _topics_tab(self, nb):
        f = ttk.Frame(nb, padding=10)
        ttk.Label(f, text="Your topic queue. The bot makes the TOP topic next, then removes it.\n"
                          "When the queue is empty, it follows the weekly schedule.").pack(anchor="w")
        row = ttk.Frame(f)
        row.pack(fill="x", pady=8)
        self.topic_kind = ttk.Combobox(row, values=["fact / explainer", "sci-fi story"], width=16, state="readonly")
        self.topic_kind.current(0)
        self.topic_kind.pack(side="left")
        self.topic_entry = ttk.Entry(row)
        self.topic_entry.pack(side="left", fill="x", expand=True, padx=6)
        self.topic_entry.bind("<Return>", lambda e: self.add_topic())
        ttk.Button(row, text="Add", command=self.add_topic).pack(side="left")

        self.topic_list = tk.Listbox(f, height=14, font=("Segoe UI", 10))
        self.topic_list.pack(fill="both", expand=True)
        btns = ttk.Frame(f)
        btns.pack(fill="x", pady=6)
        ttk.Button(btns, text="Move up", command=lambda: self.move_topic(-1)).pack(side="left")
        ttk.Button(btns, text="Move down", command=lambda: self.move_topic(1)).pack(side="left", padx=6)
        ttk.Button(btns, text="Remove", command=self.remove_topic).pack(side="left")

        self.topic_header = []
        for line in TOPICS.read_text(encoding="utf-8").splitlines():
            if line.strip().startswith("#") or not line.strip():
                self.topic_header.append(line)
            else:
                self.topic_list.insert("end", line.strip())
        return f

    def add_topic(self):
        t = self.topic_entry.get().strip()
        if not t:
            return
        if self.topic_kind.get() == "sci-fi story" and not t.lower().startswith("story:"):
            t = "story: " + t
        self.topic_list.insert("end", t)
        self.topic_entry.delete(0, "end")

    def move_topic(self, d):
        sel = self.topic_list.curselection()
        if not sel:
            return
        i, j = sel[0], sel[0] + d
        if 0 <= j < self.topic_list.size():
            t = self.topic_list.get(i)
            self.topic_list.delete(i)
            self.topic_list.insert(j, t)
            self.topic_list.selection_set(j)

    def remove_topic(self):
        for i in reversed(self.topic_list.curselection()):
            self.topic_list.delete(i)

    # ---- Schedule
    def _schedule_tab(self, nb):
        f = ttk.Frame(nb, padding=10)
        ttk.Label(f, text="Which kind of video to make on each day", font=("Segoe UI", 10, "bold")).grid(
            row=0, column=0, columnspan=2, sticky="w")
        sched = self.cfg["content"]["schedule"]
        self.day_vars = []
        for i, d in enumerate(DAYS):
            ttk.Label(f, text=d).grid(row=i + 1, column=0, sticky="w", pady=2)
            v = tk.StringVar(value=sched[i] if i < len(sched) else "news")
            ttk.Combobox(f, textvariable=v, values=TYPES, width=14, state="readonly").grid(
                row=i + 1, column=1, sticky="w", padx=8)
            self.day_vars.append(v)
        ttk.Label(f, text="news = real AI/tech story   science = real science story\n"
                          "story = original sci-fi (fiction)   explainer = evergreen fact video",
                  foreground="#666").grid(row=8, column=0, columnspan=3, sticky="w", pady=(6, 14))

        ttk.Label(f, text="Daily video times (Sri Lanka time, 24-hour HH:MM)",
                  font=("Segoe UI", 10, "bold")).grid(row=9, column=0, columnspan=3, sticky="w")
        times = [cron_to_local(c) for c in read_crons()]
        self.time_vars = []
        for k in range(3):
            v = tk.StringVar(value=times[k] if k < len(times) else "")
            ttk.Label(f, text=f"Video {k + 1}").grid(row=10 + k, column=0, sticky="w", pady=2)
            ttk.Entry(f, textvariable=v, width=8).grid(row=10 + k, column=1, sticky="w", padx=8)
            self.time_vars.append(v)
        ttk.Label(f, text="Leave a box empty for fewer videos. 1 good video a day is best.\n"
                          "GitHub may start scheduled runs 5 to 30 minutes late.",
                  foreground="#666").grid(row=13, column=0, columnspan=3, sticky="w", pady=6)
        return f

    # ---- Voice
    def _voice_tab(self, nb):
        f = ttk.Frame(nb, padding=10)
        ttk.Label(f, text="Narrator voice (free Microsoft Edge voices, no key needed)").pack(anchor="w")
        row = ttk.Frame(f)
        row.pack(fill="x", pady=6)
        cur = self.cfg["voice"]["name"]
        self.voice_var = tk.StringVar(value=cur)
        vals = VOICES if cur in VOICES else [cur] + VOICES
        self.voice_box = ttk.Combobox(row, textvariable=self.voice_var, values=vals, width=40)
        self.voice_box.pack(side="left")
        ttk.Button(row, text="Load all voices", command=self.load_voices).pack(side="left", padx=6)

        rate = int(str(self.cfg["voice"].get("rate", "+0%")).strip("%+") or 0)
        self.rate_var = tk.IntVar(value=rate)
        r2 = ttk.Frame(f)
        r2.pack(fill="x", pady=8)
        ttk.Label(r2, text="Speed").pack(side="left")
        ttk.Scale(r2, from_=-20, to=20, variable=self.rate_var, length=260,
                  command=lambda v: self.rate_lbl.config(text=f"{int(float(v)):+d}%")).pack(side="left", padx=8)
        self.rate_lbl = ttk.Label(r2, text=f"{rate:+d}%")
        self.rate_lbl.pack(side="left")

        ttk.Label(f, text="Preview text").pack(anchor="w", pady=(10, 0))
        self.preview_text = tk.Text(f, height=4, wrap="word", font=("Segoe UI", 10))
        self.preview_text.insert("1.0", "Somewhere tonight, a signal is arriving from the future. "
                                        "Most people will never notice it. You just did.")
        self.preview_text.pack(fill="x")
        ttk.Button(f, text="Play preview", command=self.preview).pack(anchor="w", pady=8)
        ttk.Label(f, text="If you pick a voice in another language, also set Language on the Niche tab.",
                  foreground="#666").pack(anchor="w")
        return f

    def _need_edge_tts(self):
        try:
            import edge_tts  # noqa: F401
            return True
        except ImportError:
            if messagebox.askyesno("Voice preview", "Previews need the free 'edge-tts' Python package.\n"
                                                    "Install it now? (about 10 seconds)"):
                self.run_bg([sys.executable, "-m", "pip", "install", "--user", "edge-tts"],
                            "Installing edge-tts... try again when it says done.")
            return False

    def load_voices(self):
        if not self._need_edge_tts():
            return

        def work():
            import edge_tts
            vs = asyncio.run(edge_tts.list_voices())
            names = sorted(v["ShortName"] for v in vs)
            self.after(0, lambda: (self.voice_box.config(values=names),
                                   self.say(f"Loaded {len(names)} voices. Type a language code like 'ta-' to find one.")))
        threading.Thread(target=work, daemon=True).start()

    def preview(self):
        if not self._need_edge_tts():
            return
        voice, rate = self.voice_var.get().strip(), f"{self.rate_var.get():+d}%"
        text = self.preview_text.get("1.0", "end").strip()

        def work():
            import edge_tts
            out = Path(tempfile.gettempdir()) / "signal_shadow_preview.mp3"
            try:
                asyncio.run(edge_tts.Communicate(text, voice, rate=rate).save(str(out)))
                if sys.platform == "win32":
                    os.startfile(out)  # opens in your default audio player
                else:
                    subprocess.Popen(["xdg-open" if shutil.which("xdg-open") else "open", str(out)])
                self.after(0, lambda: self.say(f"Playing {voice} at {rate}"))
            except Exception as e:  # noqa: BLE001
                self.after(0, lambda: self.say(f"Preview failed: {e}"))
        threading.Thread(target=work, daemon=True).start()

    # ---- Niche
    def _niche_tab(self, nb):
        f = ttk.Frame(nb, padding=10)
        ch = self.cfg["channel"]
        self.niche_fields = {}
        spec = [("niche", "What the channel is about", 4), ("audience", "Who it's for", 1),
                ("style", "How it sounds (tone, personality)", 4), ("avoid", "Never talk about", 2),
                ("cta", "Spoken at the end of every video (write 'and', not '&')", 1),
                ("language", "Language", 1)]
        for r, (key, label, h) in enumerate(spec):
            ttk.Label(f, text=label).grid(row=2 * r, column=0, sticky="w", pady=(6, 0))
            t = tk.Text(f, height=h, wrap="word", font=("Segoe UI", 10))
            t.insert("1.0", " ".join(str(ch.get(key, "")).split()))
            t.grid(row=2 * r + 1, column=0, sticky="ew")
            self.niche_fields[key] = t
        f.columnconfigure(0, weight=1)
        ttk.Label(f, text="Changing to a very different niche? Also replace the news/science feed URLs in "
                          "config.yaml.", foreground="#666").grid(row=20, column=0, sticky="w", pady=6)
        return f

    # ---- actions
    def say(self, msg):
        self.status.set(msg)
        self.log.config(state="normal")
        self.log.insert("end", msg + "\n")
        self.log.see("end")
        self.log.config(state="disabled")

    def save(self) -> bool:
        try:
            times = [t.get().strip() for t in self.time_vars if t.get().strip()]
            if not times:
                raise ValueError("Enter at least one daily video time.")
            crons = []
            for t in times:
                try:
                    crons.append(local_to_cron(t))
                except Exception:  # noqa: BLE001
                    raise ValueError(f"'{t}' is not a time like 08:43")
            text = CONFIG.read_text(encoding="utf-8")
            text = set_key(text, "content", "schedule", "[" + ", ".join(v.get() for v in self.day_vars) + "]")
            text = set_key(text, "voice", "name", json.dumps(self.voice_var.get().strip()))
            text = set_key(text, "voice", "rate", json.dumps(f"{self.rate_var.get():+d}%"))
            for key, w in self.niche_fields.items():
                val = w.get("1.0", "end").strip()
                if not val and key not in ("avoid",):
                    raise ValueError(f"'{key}' can't be empty.")
                if key == "cta" and "&" in val:
                    val = val.replace("&", "and")
                text = set_key(text, "channel", key, _yaml_str(val))
            yaml.safe_load(text)  # never write a broken file
            _write(CONFIG, text)
            topics = list(self.topic_list.get(0, "end"))
            _write(TOPICS, "\n".join(self.topic_header + topics) + "\n")
            write_crons(crons)
        except Exception as e:  # noqa: BLE001
            messagebox.showerror("Not saved", str(e))
            return False
        self.say("Saved on this PC.")
        return True

    def run_bg(self, cmd_or_cmds, start_msg, done_msg="Done."):
        cmds = cmd_or_cmds if isinstance(cmd_or_cmds[0], list) else [cmd_or_cmds]
        self.say(start_msg)

        def work():
            for cmd in cmds:
                r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, creationflags=NO_WINDOW)
                out = (r.stdout + r.stderr).strip()
                if out:
                    self.after(0, lambda o=out: self.say(o[-800:]))
                if r.returncode != 0 and "nothing to commit" not in out:
                    self.after(0, lambda c=cmd: self.say(f"FAILED: {' '.join(c[:3])}"))
                    return
            self.after(0, lambda: self.say(done_msg))
        threading.Thread(target=work, daemon=True).start()

    def save_and_upload(self):
        if not self.save():
            return
        files = ["config.yaml", "topics.txt", ".github/workflows/daily-short.yml"]
        self.run_bg([
            ["git", "add", *files],
            ["git", "commit", "-m", "Update settings from settings app"],
            ["git", "pull", "--rebase", "--autostash"],
            ["git", "push"],
        ], "Uploading to GitHub...", "Uploaded. The next video will use these settings.")

    def run_now(self):
        gh = shutil.which("gh") or r"C:\Program Files\GitHub CLI\gh.exe"
        self.run_bg([gh, "workflow", "run", "daily-short.yml"],
                    "Starting a video on GitHub (uses the settings already uploaded)...",
                    "Started. The video arrives on Telegram in about 5 minutes.")


if __name__ == "__main__":
    App().mainloop()
