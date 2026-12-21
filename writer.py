"""Decides today's video type, writes the script, and checks it.

Video types (set per weekday in config.yaml -> content.schedule):
  news     - a real story from this week's tech/AI feeds (OpenAI, Anthropic, DeepMind...)
  science  - a real story from science feeds (de-extinction, space, biotech, sci-fi-come-true)
  story    - an ORIGINAL short sci-fi story (fiction, clearly labelled)
  explainer- an evergreen topic (used for topics.txt lines and as a fallback)
"""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

from llm import ask_json
from news import article_text, fetch_candidates

# ---------------------------------------------------------------- shared bits

JSON_SHAPE = """Return ONLY this JSON:
{
  "topic": "short topic name",
  "title": "YouTube title, max 70 characters, honest, curiosity-driven, no ALL CAPS",
  "segments": [{"text": "...", "visual": "..."}],
  "description": "2-3 sentence YouTube description, plain text",
  "hashtags": ["#tag1", "#tag2", "#tag3"],
  "tags": ["keyword", "keyword"]
}"""

FORMAT_RULES = """FORMAT
- {wmin}-{wmax} spoken words in total, in {language}. Spoken style: short sentences, no emojis,
  no hashtags, no stage directions, no "In this video", no "Did you know".
- Segment 1 is the HOOK: max 12 words that make people stop scrolling.
- 7 to 11 segments, one sentence each (max ~22 words).
- Write numbers and symbols the way they are spoken ("twenty twenty-six", "and" not "&").
- Last segment: {ending}
- For each segment give "visual": a 1-3 word STOCK FOOTAGE search query describing something a
  camera could film (e.g. "server room", "glacier", "robot arm", "night city").
  Never a person's name, brand, logo, movie, or specific event."""

CHANNEL = """CHANNEL: "{name}"
- Niche: {niche}
- Audience: {audience}
- Voice/style: {style}
- Never cover: {avoid}"""

# The pattern of the channel's best performer so far ("Vanish Without Cloaks", Dec 2026):
# an assumption flipped in the first line, one big "how is that possible?" idea, a real use.
HOUSE_STYLE = """HOUSE STYLE (follow closely)
- HOOK: flip something the viewer takes for granted, in max 10 words. Shape (do not copy the
  words): "Real invisibility might not need a cloak after all." Plain words; no names,
  brands or jargon in this line.
- Segment 2: who worked it out and what now seems possible, so the viewer asks "how?".
- Middle: explain ONE mechanism with things the viewer can picture. One step per sentence.
- Near the end: the surprising real-world use (what it is actually good for).
- TITLE: make the viewer picture something impossible, e.g. "How <who> Are <doing X> Without
  <the thing you'd expect>". Use "Could" or "May" if it is theoretical or not built yet.
- The hook and title must be no more certain than the source: keep "might", "could", "on paper".
- Segment 1 "visual": a bright, warm, close-up shot with a hand, face or living thing
  (e.g. "hand touching flower"). Not a dark screen, server room or star field."""

# ---------------------------------------------------------------- prompts

PICK_PROMPT = """You choose today's story for the YouTube Shorts channel "{name}".
{channel}

Pick the ONE story below that would make the most gripping 45-second Short for this audience:
big, surprising, easy to explain, and with a clear "why it matters".
Strongly prefer a story where something that sounds impossible turns out to be possible
(an everyday assumption gets flipped) over product launches, benchmarks or company news.
Skip: funding rounds, stock prices, lawsuits, politics, opinion pieces, tutorials,
minor product updates, anything in the "never cover" list.

STORIES
{listing}

Return ONLY JSON: {{"index": <number>, "angle": "one sentence: the hook and why it matters"}}
If none are good enough, return {{"index": -1, "angle": ""}}."""

NEWS_PROMPT = """You write a script for the YouTube Shorts channel "{name}".
{channel}

TODAY'S REAL STORY
Source: {source}
Published: {published}
Headline: {headline}
Angle: {angle}
Article text:
\"\"\"{article}\"\"\"

CONTENT RULES
- Every fact, number, name and date MUST come from the article text above. Do not add any
  new numbers or claims. If the article doesn't say it, you don't say it.
- You may add simple, widely known background (e.g. what a woolly mammoth was, what an AI
  model is) to help viewers understand.
- Explain it in plain words: what happened (the SIGNAL), then what it really means or what
  most people will miss (the SHADOW).
- Paraphrase completely in your own words. Never copy sentences from the article.
- Don't say "today" or "yesterday"; "this week" or "just" is fine.
- Never present speculation as fact. If you speculate, say "this could" or "experts think".

{house_style}

{format_rules}

{json_shape}"""

STORY_PROMPT = """You write an ORIGINAL sci-fi micro-story for the YouTube Shorts channel "{name}".
{channel}

Past titles (do not reuse their ideas):
{past}

STORY RULES
- 100% original: no existing movies, books, games, characters, franchises or real people.
- One clear idea about technology, AI, space, time, or the future, told in 45-55 seconds.
- Hook in the first line, rising tension, and a twist or chilling final line.
- Narrated in second person ("you") or first person. Vivid, simple words.
- Keep it suitable for all ages: no gore, no graphic violence.
- The first line flips something the listener takes for granted, in max 10 words.
- Segment 1 "visual": a bright, warm, close-up shot with a hand, face or living thing.
- The title must make clear it's a story (e.g. "The last signal from Europa").

{format_rules}

{json_shape}"""

EXPLAINER_PROMPT = """You write a script for the YouTube Shorts channel "{name}".
{channel}

TOPIC: {topic}

Do NOT repeat any of these past videos:
{past}

CONTENT RULES
- Only well-documented facts (encyclopedias, universities, NASA, museums). If you are not sure
  a number is right, don't use a number.
- Explain WHY it is true in one simple sentence.

{house_style}

{format_rules}

{json_shape}"""

CHECK_ARTICLE = """You are a strict fact-checker. Compare the SCRIPT with the ARTICLE.

ARTICLE:
\"\"\"{article}\"\"\"

SCRIPT:
{script}

Flag every claim, number, name or date in the script that the article does not support, and
anything presented as certain that the article presents as uncertain. Common general
background knowledge (e.g. "mammoths went extinct thousands of years ago") is fine.

Return ONLY JSON: {{"ok": true or false, "problems": ["..."], "fixed_segments": null}}
If problems are small, set ok=true and give corrected segments in "fixed_segments"
(same format: [{{"text": "...", "visual": "..."}}]). If the main claim is unsupported, ok=false."""

CHECK_GENERAL = """You are a strict fact-checker for a YouTube Shorts script.

Script:
{script}

Mark a problem if a claim is false, a common myth, exaggerated, disputed, or a number you
cannot confirm. Also flag anything about: {avoid}.

Return ONLY JSON: {{"ok": true or false, "problems": ["..."], "fixed_segments": null}}
If problems are small, set ok=true and give corrected segments in "fixed_segments"
(same format: [{{"text": "...", "visual": "..."}}]). If a main claim is wrong, ok=false."""

CHECK_STORY = """Review this ORIGINAL sci-fi micro-story for a YouTube Short:

{script}

Problems to flag: it copies or closely resembles an existing movie/book/franchise or uses its
characters or names; it names real people; it has gore, graphic violence or adult content;
it could be mistaken for real news. Return ONLY JSON:
{{"ok": true or false, "problems": ["..."], "fixed_segments": null}}"""


# ---------------------------------------------------------------- helpers

def _one_line(s: str) -> str:
    return " ".join(str(s).split())


def _channel_block(cfg: dict) -> str:
    ch = cfg["channel"]
    return CHANNEL.format(name=ch["name"], niche=_one_line(ch["niche"]), audience=ch["audience"],
                          style=_one_line(ch["style"]), avoid=_one_line(ch["avoid"]))


def _format_rules(cfg: dict, kind: str) -> str:
    cta = cfg["channel"].get("cta", "").strip()
    ending = "a twist or haunting final line" if kind == "story" else "a satisfying payoff"
    if cta:
        ending += f', then end with exactly: "{cta}"'
    return FORMAT_RULES.format(wmin=cfg["video"]["words_min"], wmax=cfg["video"]["words_max"],
                               language=cfg["channel"]["language"], ending=ending)


def _validate(script: dict, cfg: dict) -> None:
    segs = script.get("segments") or []
    if not (5 <= len(segs) <= 14):
        raise ValueError(f"bad segment count {len(segs)}")
    for s in segs:
        if not str(s.get("text", "")).strip():
            raise ValueError("empty segment")
        s["text"] = str(s["text"]).replace("&", "and").strip()
        s["visual"] = (s.get("visual") or script.get("topic") or "abstract technology").strip()
    words = sum(len(s["text"].split()) for s in segs)
    if not (cfg["video"]["words_min"] * 0.75 <= words <= cfg["video"]["words_max"] * 1.3):
        raise ValueError(f"script length {words} words is out of range")
    script["title"] = str(script.get("title") or script.get("topic") or "Untitled").strip()[:100]


def _check(cfg: dict, kind: str, script: dict, article: str = "") -> tuple[bool, list, list | None]:
    if not cfg["llm"].get("fact_check", True):
        return True, [], None
    plain = "\n".join(f"{i+1}. {s['text']}" for i, s in enumerate(script["segments"]))
    if kind in ("news", "science") and article:
        prompt = CHECK_ARTICLE.format(article=article, script=plain)
    elif kind == "story":
        prompt = CHECK_STORY.format(script=plain)
    else:
        prompt = CHECK_GENERAL.format(script=plain, avoid=_one_line(cfg["channel"]["avoid"]))
    v = ask_json(prompt, cfg, temperature=0.1)
    return bool(v.get("ok")), v.get("problems") or [], v.get("fixed_segments")


def _next_queued_topic(path: Path) -> str | None:
    if not path.exists():
        return None
    lines = path.read_text(encoding="utf-8").splitlines()
    for i, line in enumerate(lines):
        s = line.strip()
        if s and not s.startswith("#"):
            del lines[i]
            path.write_text("\n".join(lines) + "\n", encoding="utf-8")
            return s
    return None


def todays_kind(cfg: dict) -> str:
    sched = cfg["content"]["schedule"]
    return sched[dt.datetime.now(dt.timezone.utc).weekday() % len(sched)]


# ---------------------------------------------------------------- main entry

def write_script(cfg: dict, history: list[dict], topics_file: Path, kind: str | None = None) -> dict:
    ch = cfg["channel"]
    past = "\n".join(f"- {h['title']}" for h in history[-80:]) or "- (none yet)"
    common = dict(name=ch["name"], channel=_channel_block(cfg), json_shape=JSON_SHAPE,
                  house_style=HOUSE_STYLE)
    errors: list[str] = []

    queued = _next_queued_topic(topics_file)
    if queued:
        # "story: a robot who..." forces a story; anything else becomes an explainer
        if queued.lower().startswith("story:"):
            kind, topic = "story", queued[6:].strip()
        else:
            kind, topic = "explainer", queued
    else:
        kind, topic = kind or todays_kind(cfg), None
    print(f"[writer] today's video type: {kind}" + (f" ({topic})" if topic else ""))

    # ---- real-news types: find a story first
    story = None
    if kind in ("news", "science"):
        seen = {h.get("link") for h in history if h.get("link")}
        cands = fetch_candidates(cfg["feeds"][kind], cfg["content"]["max_story_age_days"], seen)
        if cands:
            listing = "\n".join(
                f"{i}. {c['title']} ({c['source']}) - {c['summary'][:220]}" for i, c in enumerate(cands))
            try:
                pick = ask_json(PICK_PROMPT.format(listing=listing, **common), cfg, temperature=0.3)
                idx = int(pick.get("index", -1))
                if 0 <= idx < len(cands):
                    story = dict(cands[idx], angle=pick.get("angle", ""))
            except Exception as e:  # noqa: BLE001
                errors.append(f"pick: {e}")
        if story:
            story["article"] = article_text(story["link"]) or story["summary"]
            if len(story["article"]) < 300:
                print("[writer] article text is short; using the feed summary only")
            print(f"[writer] story: {story['title']} ({story['source']})")
        else:
            fb = cfg["content"].get("fallback", "story")
            print(f"[writer] no usable {kind} story today -> falling back to '{fb}'")
            kind = fb

    for attempt in range(cfg["llm"]["max_attempts"]):
        fmt = _format_rules(cfg, kind)
        if kind in ("news", "science"):
            published = dt.datetime.fromtimestamp(story["ts"], dt.timezone.utc).strftime("%d %B %Y")
            prompt = NEWS_PROMPT.format(source=story["source"], published=published,
                                        headline=story["title"], angle=story.get("angle", ""),
                                        article=story["article"], format_rules=fmt, **common)
        elif kind == "story":
            prompt = STORY_PROMPT.format(past=past, format_rules=fmt, **common)
            if topic:
                prompt += f"\n\nThe story must be about: {topic}"
        else:
            prompt = EXPLAINER_PROMPT.format(
                topic=topic or "Pick ONE fresh, surprising, specific topic inside the niche.",
                past=past, format_rules=fmt, **common)

        try:
            script = ask_json(prompt, cfg, temperature=1.0)
            _validate(script, cfg)
            ok, problems, fixed = _check(cfg, kind, script, story["article"] if story else "")
        except Exception as e:  # noqa: BLE001
            errors.append(f"attempt {attempt + 1}: {e}")
            continue
        if not ok:
            errors.append(f"check rejected '{script['title']}': {problems}")
            print(f"[writer] check rejected: {problems}")
            continue
        if isinstance(fixed, list) and fixed:
            trial = dict(script, segments=fixed)
            try:
                _validate(trial, cfg)
                script = trial
            except ValueError:
                pass

        script["kind"] = kind
        script["fact_check_notes"] = problems
        script["queued_topic"] = queued
        if story:
            script["sources"] = f"{story['source']}: {story['link']}"
            script["link"] = story["link"]
        elif kind == "story":
            script["sources"] = ""
        print(f"[writer] script ready: {script['title']}")
        return script

    raise RuntimeError("Could not produce an approved script:\n  " + "\n  ".join(errors))
