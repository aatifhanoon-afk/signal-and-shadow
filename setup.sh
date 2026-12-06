#!/usr/bin/env bash
# ============================================================
#  Signal & Shadow bot - one-command setup
#
#     Linux/Mac:  chmod +x setup.sh && ./setup.sh
#     Windows:    open "Git Bash" in this folder, then:  ./setup.sh
#     ./setup.sh my-other-repo-name              # custom repo name
#
#  What it does:
#   1. checks tools (git, GitHub CLI, curl)
#   2. logs you in to GitHub (browser)
#   3. asks for your API keys (Gemini, Groq, Pixabay, Telegram) (hidden while typing) and tests each one
#   4. finds your Telegram chat ID by itself
#   5. renders a local test video (optional)
#   6. creates a PUBLIC GitHub repo, uploads the code, stores keys as encrypted secrets
#   7. runs the first real video and shows you the result
#  Safe to run again: it reuses what's already done.
# ============================================================
set -euo pipefail
cd "$(dirname "$0")"

REPO_NAME="${1:-signal-and-shadow}"
B=$'\033[1m'; G=$'\033[32m'; Y=$'\033[33m'; R=$'\033[31m'; N=$'\033[0m'
step() { printf "\n${B}==> %s${N}\n" "$*"; }
ok()   { printf "${G}  ✓ %s${N}\n" "$*"; }
warn() { printf "${Y}  ! %s${N}\n" "$*"; }
die()  { printf "${R}  ✗ %s${N}\n" "$*"; exit 1; }
have() { command -v "$1" >/dev/null 2>&1; }

# ------------------------------------------------------------ 1. tools
step "1/7  Checking tools"
IS_WIN=false
[[ "${OSTYPE:-}" == msys* || "${OSTYPE:-}" == cygwin* || -n "${MSYSTEM:-}" ]] && IS_WIN=true
# Only git, gh (GitHub CLI) and curl are required. Python + ffmpeg are optional
# (just for the local test video) - the real videos are made on GitHub's servers.
missing=()
for c in git gh curl; do have "$c" || missing+=("$c"); done
if ((${#missing[@]})); then
  warn "Missing: ${missing[*]}"
  if $IS_WIN; then
    if have winget.exe || have winget; then
      warn "Installing GitHub CLI with winget..."
      winget install --id GitHub.cli -e --accept-source-agreements --accept-package-agreements || true
    fi
    die "Close this Git Bash window, open a new one in this folder, and run ./setup.sh again"
  elif have pacman; then
    sudo pacman -S --needed --noconfirm git github-cli curl
  elif have apt-get; then
    sudo apt-get update -qq && sudo apt-get install -y git gh curl \
      || die "Install GitHub CLI manually: https://cli.github.com then re-run"
  elif have brew; then
    brew install git gh curl
  else
    die "Please install: ${missing[*]} and run this again"
  fi
fi
ok "git, gh and curl ready"

# find a working Python (on Windows "python3" can be a fake Microsoft Store shortcut)
PY=""
for c in python3 python py; do
  if have "$c" && "$c" -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >/dev/null 2>&1; then
    PY="$c"; break
  fi
done

# ------------------------------------------------------------ 2. GitHub login
step "2/7  GitHub login"
if ! gh auth status >/dev/null 2>&1; then
  echo "  A browser will open. Sign in to GitHub and paste the one-time code shown here."
  gh auth login --web --git-protocol https --hostname github.com
fi
GH_USER=$(gh api user -q .login)
ok "logged in as $GH_USER"
FULL="$GH_USER/$REPO_NAME"

# ------------------------------------------------------------ 3. keys
step "3/7  API keys (typing is hidden; just paste and press Enter)"
declare -A K
if [[ -f .env ]]; then
  while IFS='=' read -r k v; do
    [[ -z "${k// }" || "$k" == \#* ]] && continue
    v="${v%\"}"; v="${v#\"}"; [[ -n "$v" ]] && K["$k"]="$v"
  done < .env
  ok "found existing .env - only asking for missing keys"
fi

ask() { # name, prompt, test-command-name
  local name="$1" prompt="$2" test="$3" val
  while true; do
    if [[ -z "${K[$name]:-}" ]]; then
      read -r -s -p "  $prompt: " val; echo
      val="$(echo -n "$val" | tr -d '[:space:]')"
      [[ -z "$val" ]] && { warn "skipped $name"; return 0; }
      K[$name]="$val"
    fi
    if "$test" "${K[$name]}"; then ok "$name works"; return 0; fi
    warn "$name didn't work - paste it again (or press Enter to skip)"
    unset 'K[$name]'
  done
}
t_gemini() { curl -fsS -o /dev/null -H "x-goog-api-key: $1" \
  "https://generativelanguage.googleapis.com/v1beta/models?pageSize=1"; }
t_groq()   { curl -fsS -o /dev/null -H "Authorization: Bearer $1" "https://api.groq.com/openai/v1/models"; }
t_pixabay(){ curl -fsS -o /dev/null "https://pixabay.com/api/videos/?key=$1&q=space&per_page=3"; }
t_pexels() { curl -fsS -o /dev/null -H "Authorization: $1" "https://api.pexels.com/v1/search?query=space&per_page=1"; }
t_tg()     { curl -fsS "https://api.telegram.org/bot$1/getMe" | grep -q '"ok":true'; }

echo "  Get them here (all free):"
echo "    Gemini : https://aistudio.google.com  -> Get API key"
echo "    Groq   : https://console.groq.com/keys"
echo "    Pixabay: https://pixabay.com/accounts/register  then  https://pixabay.com/api/docs  (key is shown on that page)"
echo "    Telegram: message @BotFather -> /newbot -> copy the token"
ask GEMINI_API_KEY     "Gemini API key"      t_gemini
ask GROQ_API_KEY       "Groq API key"        t_groq
ask PIXABAY_API_KEY    "Pixabay API key"     t_pixabay
if [[ -z "${K[PEXELS_API_KEY]:-}" ]]; then
  read -r -p "  Do you ALREADY have a Pexels API key? (new ones are paused) [y/N] " hp
  [[ "$hp" =~ ^[Yy] ]] && ask PEXELS_API_KEY "Pexels API key" t_pexels
fi
ask TELEGRAM_BOT_TOKEN "Telegram bot token"  t_tg

[[ -z "${K[GEMINI_API_KEY]:-}${K[GROQ_API_KEY]:-}" ]] && die "You need at least a Gemini OR a Groq key"
[[ -z "${K[PIXABAY_API_KEY]:-}${K[PEXELS_API_KEY]:-}" ]] && warn "No stock-footage key: videos will use plain colour backgrounds"

# ------------------------------------------------------------ 4. Telegram chat id
if [[ -n "${K[TELEGRAM_BOT_TOKEN]:-}" && -z "${K[TELEGRAM_CHAT_ID]:-}" ]]; then
  step "4/7  Finding your Telegram chat ID"
  BOT=$(curl -fsS "https://api.telegram.org/bot${K[TELEGRAM_BOT_TOKEN]}/getMe" \
        | grep -o '"username":"[^"]*"' | head -1 | cut -d'"' -f4)
  for _try in 1 2 3 4 5; do
    read -r -p "  Open Telegram, send 'hi' to @$BOT, then press Enter here... " _
    CID=$(curl -fsS "https://api.telegram.org/bot${K[TELEGRAM_BOT_TOKEN]}/getUpdates" \
          | grep -o '"chat":{"id":-\{0,1\}[0-9]*' | tail -1 | grep -o -- '-\{0,1\}[0-9]*$' || true)
    if [[ -n "$CID" ]]; then K[TELEGRAM_CHAT_ID]="$CID"; ok "chat ID found"; break; fi
    warn "no message seen yet - make sure you pressed Start / sent a message to @$BOT"
  done
  if [[ -n "${K[TELEGRAM_CHAT_ID]:-}" ]]; then
    curl -fsS -o /dev/null "https://api.telegram.org/bot${K[TELEGRAM_BOT_TOKEN]}/sendMessage" \
      --data-urlencode "chat_id=${K[TELEGRAM_CHAT_ID]}" \
      --data-urlencode "text=📡 Signal & Shadow bot connected. Your daily videos will arrive here." \
      && ok "test message sent to Telegram"
  else
    warn "couldn't get the chat ID - videos will only be downloadable from GitHub"
  fi
else
  step "4/7  Telegram chat ID"; ok "already set"
fi

# save .env (never committed - it's in .gitignore)
umask 077
: > .env
for k in "${!K[@]}"; do [[ -n "${K[$k]}" ]] && printf '%s=%s\n' "$k" "${K[$k]}" >> .env; done
umask 022
chmod 600 .env
grep -qxF ".env" .gitignore || echo ".env" >> .gitignore
grep -qxF ".venv/" .gitignore || echo ".venv/" >> .gitignore
ok "keys saved to .env (private, not uploaded as a file)"

# ------------------------------------------------------------ 5. local test
step "5/7  Local test render (optional)"
if [[ -z "$PY" ]] || ! have ffmpeg; then
  ok "skipped (needs Python and ffmpeg on this PC - not required, videos are made on GitHub)"
else
  read -r -p "  Make a quick offline test video on this PC? (about 1 minute) [y/N] " ans
  if [[ "$ans" =~ ^[Yy] ]]; then
    [[ -d .venv ]] || "$PY" -m venv .venv
    VPY=.venv/bin/python; [[ -x "$VPY" ]] || VPY=.venv/Scripts/python.exe
    "$VPY" -m pip install -q --upgrade pip
    "$VPY" -m pip install -q -r requirements.txt
    if "$VPY" main.py --dry-run; then
      ok "test video saved in out/final/ (coloured background is normal in test mode)"
    else
      warn "local test failed - the cloud run may still work; continuing"
    fi
  fi
fi

# ------------------------------------------------------------ 6. GitHub repo + secrets
step "6/7  Creating GitHub repo $FULL"
if [[ ! -d .git ]]; then
  git init -q -b main
fi
git config user.name  >/dev/null 2>&1 || git config user.name "$GH_USER"
git config user.email >/dev/null 2>&1 || \
  git config user.email "$(gh api user -q .id)+$GH_USER@users.noreply.github.com"
git add -A
git diff --cached --quiet || git commit -q -m "Signal & Shadow bot"
if git ls-files --error-unmatch .env >/dev/null 2>&1; then die ".env is tracked by git - stop!"; fi

if gh repo view "$FULL" >/dev/null 2>&1; then
  ok "repo already exists"
  git remote get-url origin >/dev/null 2>&1 || git remote add origin "https://github.com/$FULL.git"
  git push -q -u origin main
else
  gh repo create "$FULL" --public --source=. --remote=origin --push \
    --description "Signal & Shadow - automated Shorts pipeline"
fi
ok "code pushed: https://github.com/$FULL"

gh secret set -f .env -R "$FULL"
ok "keys stored as encrypted GitHub secrets"
gh api -X PUT "repos/$FULL/actions/permissions/workflow" \
  -f default_workflow_permissions=write -F can_approve_pull_request_reviews=false >/dev/null 2>&1 \
  && ok "workflow write permission on" || warn "couldn't set workflow permissions (usually fine)"

# ------------------------------------------------------------ 7. first real run
step "7/7  Making the first real video in the cloud (about 5 minutes)"
for _try in 1 2 3 4 5 6; do
  gh workflow run daily-short.yml -R "$FULL" >/dev/null 2>&1 && break
  sleep 5
done
sleep 8
RUN=$(gh run list -R "$FULL" --workflow daily-short.yml -L 1 --json databaseId -q '.[0].databaseId')
[[ -z "$RUN" ]] && die "couldn't start the workflow - open https://github.com/$FULL/actions and press 'Run workflow'"
if gh run watch "$RUN" -R "$FULL" --exit-status; then
  printf "\n${G}${B}All done!${N} The video should be on Telegram now.\n"
  echo "  New videos are made every day automatically. Run log: https://github.com/$FULL/actions"
  echo "  To change the channel: edit config.yaml, then:  git commit -am 'tweak' && git push"
else
  printf "\n${R}The run failed.${N} Last lines of the log:\n"
  gh run view "$RUN" -R "$FULL" --log-failed 2>/dev/null | tail -40 || true
  echo
  echo "  Fix it (or paste these lines to Claude), then re-run:  ./setup.sh"
fi
