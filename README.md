# Signal & Shadow: Faceless Shorts Bot (100% free)

Every day, with no one at the computer, this bot:

1. **Picks today's video type** from a weekly schedule:
   - **news**: a real AI/tech story from this week's feeds (OpenAI, Anthropic, DeepMind, TechCrunch, The Verge, MIT Tech Review)
   - **science**: a real sci-fi-come-true story (de-extinction, space, biotech) from ScienceDaily, New Scientist, Phys.org, NASA
   - **story**: an original sci-fi micro-story, clearly labelled as fiction
2. **Writes the script** with a free AI (Google Gemini, backup: Groq). News scripts may **only use facts from the real article**, because free AI models don't know this week's news on their own.
3. **Fact-checks it** with a second AI call (news is checked against the article) and throws it away if anything is unsupported
4. **Records a voice-over** with Microsoft Edge's free neural voices (no key needed)
5. **Finds matching stock footage** on Pixabay (free API, plus Pexels if you already have a key), with a new clip every few seconds
6. **Renders a 1080×1920 Short** with bold word-by-word captions (yellow highlight on the spoken word)
7. **Sends it to your phone on Telegram** with the title, description and source link ready to copy

It runs on **GitHub Actions** (free) on a timer, so your PC doesn't need to be on.
Cost: **$0**. No Claude, no credit card.

---

## The one step that stays human (and why)

You publish each video yourself in about one minute: save it from Telegram, open the YouTube app,
upload it, and paste the title.

Why not fully automatic? YouTube **locks to private every video uploaded through an API app that
Google hasn't audited**, and those locks can't be appealed. Individuals with auto-generated
content rarely pass that audit. Doing the last step yourself also means you look at every video
before it goes out, which helps you stay out of YouTube's "mass-produced content" rules (see below).

(If you ever pass the audit, set `publish.mode: both` and the bot uploads by itself. Setup is at
the end of this guide.)

---

## Fastest setup: one command (about 10 minutes)

**Windows:** install Git (`winget install --id Git.Git -e`) and GitHub CLI
(`winget install --id GitHub.cli -e`). Open the folder that contains `setup.sh` in File Explorer,
right-click an empty space, choose **Open Git Bash here**, and type `./setup.sh`.

**Linux (Arch / Mint):** in this folder, run `chmod +x setup.sh && ./setup.sh`.

It installs missing tools, logs you in to GitHub, asks for your 4 free keys (hidden while you
type) and tests each one, finds your Telegram chat ID by itself, creates a public repo
`signal-and-shadow`, stores the keys as encrypted GitHub secrets, and makes the first video.
Get the keys first: see the table in step 2 below. For Telegram you only need the bot token.

**Never paste keys into chat, code or `config.yaml`.** They live only in `.env` on your PC
(never uploaded) and in GitHub's encrypted secrets.

## Manual setup (if you prefer doing it by hand)

### 1. Put the code on GitHub
1. Create a free account at github.com.
2. Click **New repository**, name it `faceless-shorts`, and choose **Public**.
   - Public = **unlimited free** Actions minutes. Your API keys stay hidden (they're stored as
     encrypted secrets, not in the code).
   - Private also works: you get 2,000 free minutes a month, and one video takes about 4–6 minutes.
3. Upload every file from this folder, **including the hidden `.github` folder**. The easiest way
   is from a terminal:
   ```bash
   cd faceless-shorts
   git init && git add . && git commit -m "first"
   git branch -M main
   git remote add origin https://github.com/YOUR_NAME/faceless-shorts.git
   git push -u origin main
   ```

### 2. Get the free keys
| Key | Where | Notes |
|---|---|---|
| `GEMINI_API_KEY` | aistudio.google.com → **Get API key** | main script writer, free tier |
| `GROQ_API_KEY` | console.groq.com → **API Keys** | backup writer, free, no card |
| `PIXABAY_API_KEY` | sign up at pixabay.com, then open pixabay.com/api/docs: your key is shown in the "Parameters" section | stock videos and photos, free, instant |
| `PEXELS_API_KEY` | *optional*: only if you already have one (Pexels has paused new keys) | extra stock videos |

You only need one of Gemini or Groq, but having both means a bad day for one doesn't stop the bot.

### 3. Make your Telegram delivery bot
1. In Telegram, message **@BotFather** → send `/newbot` → pick a name. It gives you a **token**.
2. Open your new bot and send it any message (e.g. "hi").
3. In a browser, open `https://api.telegram.org/bot<TOKEN>/getUpdates` (replace `<TOKEN>`).
   Find `"chat":{"id":123456789` — that number is your **chat ID**.

### 4. Add the secrets to GitHub
In your repo: **Settings → Secrets and variables → Actions → New repository secret**. Add:

- `GEMINI_API_KEY`
- `GROQ_API_KEY`
- `PIXABAY_API_KEY` (and `PEXELS_API_KEY` if you have one)
- `TELEGRAM_BOT_TOKEN`
- `TELEGRAM_CHAT_ID`

### 5. Test it
**Actions** tab → enable workflows if asked → **Daily Short** → **Run workflow**.
About five minutes later the video arrives on Telegram. If something breaks, the bot sends you the
error on Telegram instead.

From now on it runs every day at **08:43 Sri Lanka time** (change the `cron` line in
`.github/workflows/daily-short.yml`; add a second `cron` line for two videos a day).

### 6. Your daily minute
Telegram → save the video → YouTube app → **+** → upload → paste the title and description from
the bot's second message → publish (or schedule it).

---

## Make it yours: the settings window (Windows)

Double-click **`Open Settings.bat`** (or run `python settings_app.py`). Tabs:
**Topics** (your idea queue), **Schedule** (video type per weekday + daily times in Sri Lanka time),
**Voice** (pick a voice, speed, play a preview), **Niche** (topic, tone, things to avoid, ending line).
Click **Save + upload to GitHub**, then **Make a video now** if you want one straight away.
Needs Python with PyYAML (`pip install pyyaml`); previews install `edge-tts` the first time.

## Make it yours: `config.yaml`

- **`channel.niche`, `style`, `avoid`, `cta`**: what the channel is about and how it sounds.
- **`content.schedule`**: which video type runs on each weekday. For example, set it to
  `[news, news, news, news, news, news, news]` for news only.
- **`feeds`**: the RSS feeds the bot reads. Add any site's RSS URL, and dead feeds are skipped.
- **`voice.name`**: run `edge-tts --list-voices` to see every free voice (many languages,
  including Tamil: `ta-IN-ValluvarNeural`, `ta-LK-KumarNeural`). If you change the language, also
  change `channel.language`.
- **`captions`**: font, size, colours, words per caption chunk.
- **`music`**: off by default. To use it, add royalty-free `.mp3` files to `music/` and set
  `enabled: true`.
- **`topics.txt`**: your own ideas, one per line. The bot uses the top one instead of the schedule.
  Start a line with `story:` for a sci-fi story idea (`story: a lighthouse that hears the future`).
  Any other line becomes a fact/explainer video. **This is the best way to add your own angle.**

Run it on your own PC (Arch): `sudo pacman -S ffmpeg python-pip`, then
`pip install -r requirements.txt`, then `cp .env.example .env` and fill in the keys, then
`python main.py`.
To test the rendering with no keys at all, run `python main.py --dry-run`.

---

## Read this before you expect money

- **Monetization bar.** Until 31 January 2027: 1,000 subscribers plus 10 million Shorts views in
  90 days (or 4,000 long-form watch hours in 12 months). **From 1 February 2027 for new channels:
  1,000 subscribers plus 20 million Shorts views in 90 days** (or 8,000 watch hours). Views on
  private or unlisted Shorts don't count.
- **Shorts pay very little.** Typical Shorts RPM is a few cents per 1,000 views. Treat this as a
  long-term experiment, not quick money.
- **YouTube demonetizes "AI slop".** Its inauthentic-content policy names generic, repetitive,
  template-based videos and AI content "giving the impression of mass production." Reviewers judge
  the **whole channel**. What helps:
  - **1 good video a day beats 5 bad ones.** Don't turn the cron up to 10.
  - Use `topics.txt` for your own ideas, and adjust `style` so the channel has a real voice.
  - Read the fact-check notes the bot sends, and skip any video you're unsure about.
  - Reply to comments, look at what performs, and change the niche or style based on it.
- **Disclosure.** Stock footage with an AI voice reading true facts normally doesn't need YouTube's
  "altered or synthetic" label. If you ever make realistic fake people or events, turn the label on.
- The description credits the stock sites and says the voice is AI. Keep that line.

---

## Optional: automatic YouTube upload

Only worth it if you plan to apply for the YouTube API audit. Until then, uploads are locked private.

1. Go to console.cloud.google.com → create a project → **APIs & Services → Library** → enable
   **YouTube Data API v3**.
2. Open **OAuth consent screen** → External → fill in the basics → add yourself as a test user →
   then **Publish app** ("In production"). In Testing mode, tokens expire after 7 days. When you sign
   in and see the "unverified app" warning, click **Advanced → Continue**.
3. Open **Credentials → Create credentials → OAuth client ID → Desktop app** → download it as
   `client_secret.json`.
4. On your PC: `pip install google-auth-oauthlib`, then
   `python get_youtube_token.py client_secret.json`.
   Sign in with the account that owns the channel and pick the channel.
5. Add the three printed values as secrets: `YT_CLIENT_ID`, `YT_CLIENT_SECRET`, `YT_REFRESH_TOKEN`.
6. In `config.yaml`, set `publish.mode: both`.

---

## Troubleshooting

| Problem | Fix |
|---|---|
| "model not found" / 404 from Gemini or Groq | Model names change often. Update `gemini_model` / `groq_model` in `config.yaml` using the current names at aistudio.google.com and console.groq.com/docs/models |
| "All LLM providers failed … 429" | You hit a free daily limit. Add the other provider's key or wait a day |
| Always falls back to a sci-fi story | No fresh story passed the filters. Raise `content.max_story_age_days`, or check the run log for `[news] feed failed` lines and replace those feed URLs |
| Video has coloured backgrounds instead of footage | Stock key missing, or nothing matched. Check the `PIXABAY_API_KEY` secret |
| `edge-tts failed` | Microsoft's free voice service had a hiccup. Re-run the workflow, or update edge-tts |
| Workflow stopped running | GitHub pauses schedules after 60 days with no commits. The bot commits `history.json` daily, so this only happens if runs keep failing |
| Push error in the "Save history" step | Repo **Settings → Actions → General → Workflow permissions** → **Read and write** |

## Files
```
main.py              runs everything (--dry-run, --no-publish, --keep-work)
writer.py            picks video type, writes + checks the script
news.py              reads RSS feeds and article text
setup.sh             one-command setup
llm.py               Gemini / Groq / any OpenAI-compatible API (OpenRouter, local Ollama)
voice.py             edge-tts voice-over + word timings
media.py             Pixabay/Pexels footage, photo zoom, gradient fallback
render.py            captions + final mix
publish.py           Telegram + YouTube upload
config.yaml          your settings
topics.txt           your topic queue
history.json         what's been made (stops repeats)
.github/workflows/daily-short.yml   the daily timer
```
