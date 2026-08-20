# FPL → Telegram Weekly Gameweek Summary

Production-ready Python automation that pulls official Fantasy Premier League data and posts a formatted weekly briefing to a Telegram channel or chat.

## Features

- **FPL API** — `bootstrap-static`, `event/{id}/live`, and `fixtures` with a custom `User-Agent`, retries, and backoff
- **Top performers** — previous GW top scorer + GKP/DEF/MID/FWD leaders and Dream Team highlights
- **Transfer targets** — ranked by form, points-per-million, transfers-in, and upcoming FDR
- **Telegram** — HTML-formatted message with deadline countdown
- **Scheduling** — APScheduler (long-running) or GitHub Actions cron (recommended for production)

## Project layout

```
fpl_telegram/
  __init__.py
  __main__.py          # python -m fpl_telegram
  config.py            # env / .env loading
  fpl_client.py        # official FPL API client
  analysis.py          # GW performers + transfer scoring
  telegram_bot.py      # Telegram Bot API sender + HTML formatter
  runner.py            # CLI + orchestration
  scheduler.py         # APScheduler daily job
  requirements.txt
  .env.example
.github/workflows/fpl_telegram.yml
```

## Setup

### 1. Create a Telegram bot

1. Open Telegram and message [@BotFather](https://t.me/BotFather) → `/newbot`
2. Copy the bot token
3. Create a channel (or use a group/chat) and add the bot as an **administrator** (post messages)
4. Get the chat ID:
   - Channel: often `-100…` — forward a channel post to [@userinfobot](https://t.me/userinfobot) or call  
     `https://api.telegram.org/bot<TOKEN>/getUpdates` after posting something the bot can see
   - Private chat: message the bot first, then call `getUpdates`

### 2. Install dependencies

```bash
cd /path/to/repo
python3 -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r fpl_telegram/requirements.txt
```

### 3. Configure secrets

```bash
cp fpl_telegram/.env.example .env
# edit .env — set TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID
```

| Variable | Required | Default | Description |
|---|---|---|---|
| `TELEGRAM_BOT_TOKEN` | yes* | — | BotFather token |
| `TELEGRAM_CHAT_ID` | yes* | — | Channel/group/user chat id |
| `FPL_USER_AGENT` | no | built-in | Custom User-Agent for FPL |
| `HOURS_BEFORE_DEADLINE` | no | `36` | Post ~this many hours before next deadline |
| `TOP_TRANSFER_COUNT` | no | `5` | Number of transfer tips |
| `DRY_RUN` | no | `false` | Print message, skip Telegram |
| `LOG_LEVEL` | no | `INFO` | Logging verbosity |

\* Not required for `--dry-run`.

### 4. Run once (dry-run)

```bash
python -m fpl_telegram --dry-run --force
```

This hits the live FPL API and prints the HTML message without calling Telegram.

### 5. Send for real

```bash
python -m fpl_telegram --force
```

`--force` bypasses the “only post ~36h before deadline” gate (useful for testing).

Without `--force`, the script only sends when “now” falls in a ±6h window centered on  
`deadline − HOURS_BEFORE_DEADLINE` (default 36h → roughly 24–48h before kickoff deadline).

## Scheduling options

### Option A — GitHub Actions (recommended)

1. Repo → **Settings → Secrets and variables → Actions**
2. Add secrets: `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`
3. Workflow file: `.github/workflows/fpl_telegram.yml`
4. Runs daily at **09:00 UTC**; the script no-ops outside the pre-deadline window
5. Manual run: **Actions → FPL Telegram Weekly Summary → Run workflow**  
   (optional `force=true` / `dry_run=true`)

### Option B — APScheduler (long-running process)

```bash
python -m fpl_telegram --schedule
```

Checks once on startup, then every day at 09:00 UTC. Suitable for a small VPS / Docker sidecar.

### Option C — system cron

```cron
0 9 * * * cd /path/to/repo && /path/to/.venv/bin/python -m fpl_telegram >> /var/log/fpl_telegram.log 2>&1
```

## Message preview

```
⚽ FPL Weekly Briefing · GW12 → GW13

🏆 GW12 Top Scorer: Salah (LIV, MID) — 18 pts

📋 Position leaders
  · GKP: …
  · DEF: …
  · MID: …
  · FWD: …

✨ Dream Team highlights
  · …

📈 Top Transfer Recommendations
1. Player (TEAM, POS)
   💰 £7.5m · Form 8.2 · Own 12.4%
   🎯 Next: vs ARS (H) · FDR 2.0 · In 125,000

⏰ Next Gameweek Deadline (GW13):
   Sat 20 Dec 2025 · 11:00 UTC
   ⏳ Countdown: 1d 14h 22m
```

## Error handling

- HTTP retries with exponential backoff on `429` / `5xx`
- Clear logging on FPL / Telegram failures
- Process exits non-zero on unexpected errors (CI-friendly)

## Security notes

- Keep `.env` out of git (already covered by root `.gitignore`)
- Prefer GitHub Actions secrets over committing tokens
- Rotate the bot token if it is ever exposed
