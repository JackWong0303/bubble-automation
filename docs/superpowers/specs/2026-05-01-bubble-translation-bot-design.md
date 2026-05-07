# Bubble Translation Bot — Design Spec

> Status: Superseded. The current working architecture is AutoX.js accessibility capture on Android plus a Render FastAPI backend. See [docs/current-architecture.md](../../current-architecture.md). This file is kept as historical context for the earlier private API polling idea.

## Overview

A personal automation bot that polls the JYP Bubble app API for new NMIXX messages, translates them from Korean to English using the Claude API, and delivers translations via a Telegram bot.

## Goals

- Automatically receive English translations of NMIXX Bubble messages without manual copy-paste
- Preserve tone, humor, and context of casual Korean idol-to-fan messages
- Run unattended with minimal maintenance

## Non-Goals (v1)

- No web UI
- No multi-user support
- No media translation (photos, voice notes)
- No reply/send functionality (read-only)
- No complex retry or queue logic

## Architecture

```
[Bubble API] → [Poller (60s)] → [SQLite (store)] → [Claude API (translate)] → [Telegram Bot (deliver)]
```

### Component 1: API Discovery (One-Time Research Phase)

A manual research phase using mitmproxy to reverse-engineer the Bubble app's API.

**Setup:**
- Install mitmproxy on macOS
- Configure iPhone to route traffic through the proxy (Wi-Fi proxy settings)
- Install mitmproxy's CA certificate on iOS (Settings → Profile → Trust)

**Process:**
- Open the Bubble app, browse messages, observe requests in mitmproxy
- Document: auth endpoint (login/token), message list endpoint, message detail endpoint, session/token management

**Certificate Pinning Contingency:**
If Bubble pins certificates and blocks the MITM proxy:
- Option 1: Use Frida + objection to bypass pinning at runtime (re-sign app via Xcode, no jailbreak)
- Option 2: Use an Android emulator where pinning is easier to bypass (apk-mitm)
- Option 3: Fall back to an iOS Shortcut-based semi-manual approach

**Deliverables:**
- Base URL and endpoint documentation
- Auth flow (token acquisition and refresh)
- Message payload structure (fields, timestamps, media flags)
- Rate limit / anti-bot observations

### Component 2: Message Poller

A Python process that authenticates with the Bubble API and polls for new messages.

**Behavior:**
- Authenticates using credentials/tokens from the discovery phase
- Polls the message endpoint every 60 seconds (configurable)
- Tracks last-seen message ID/timestamp in SQLite to avoid reprocessing
- When new messages are found, passes them to the translation engine
- Handles token refresh automatically
- On session expiry (forced re-login), pauses and notifies via Telegram instead of failing silently

**Edge Cases:**
- Media messages (photos/voice): store a flag, only translate the text portion
- Empty or emoji-only messages: pass through as-is
- Multiple members: poll all subscribed NMIXX members, tag each message with the member name

### Component 3: Translation Engine

Translates Korean messages to English using the Claude API.

**Input:** Raw Korean text + member name
**Output:** English translation

**Prompt Design:**
- System prompt: "You are translating messages from a K-pop idol to a fan. Preserve tone, humor, and intent. Translate Korean internet slang naturally."
- Include the member name for speaker context
- Output the translation only, no commentary

**Model:** Claude Haiku (cost-efficient for this well-scoped task)

**Estimated Cost:** Well under $1/month at ~5-15 messages/day across 6 members.

### Component 4: Telegram Delivery

Sends translated messages to a private Telegram chat.

**Setup:**
- Create a bot via BotFather, obtain token
- User starts a chat with the bot to get their chat ID

**Message Format:**
```
[Haewon] 오늘 날씨 너무 좋다 ㅎㅎ

→ The weather is so nice today haha
```

Each message includes: member name, original Korean text, English translation, timestamp.

**Implementation:** Direct HTTP calls to Telegram Bot API — no framework needed.

### Component 5: SQLite Database

Single-file database for message storage and deduplication.

**Schema:**
- `messages` table: bubble_message_id (primary key, from Bubble API), member_name, original_text, translated_text, bubble_timestamp, has_media, created_at
- Index on bubble_timestamp for chronological queries
- Primary key on bubble_message_id for deduplication

**Serves dual purpose:**
- Deduplication (track what's already been processed)
- Message archive (powers a potential future web UI)

## Project Structure

```
bubble-automation/
├── discovery/           # mitmproxy scripts and API notes
├── src/
│   ├── poller.py        # Bubble API client and polling loop
│   ├── translator.py    # Claude API translation
│   ├── telegram.py      # Telegram bot delivery
│   ├── db.py            # SQLite operations
│   └── main.py          # Entry point, orchestration
├── config.yaml          # Credentials, API keys, polling interval, member list
├── docker-compose.yaml  # Optional containerized deployment
└── requirements.txt
```

## Configuration (config.yaml)

```yaml
bubble:
  # Populated after API discovery
  base_url: ""
  auth_token: ""

anthropic:
  api_key: ""
  model: "claude-haiku-4-5-20251001"

telegram:
  bot_token: ""
  chat_id: ""

polling:
  interval_seconds: 60

members:
  - haewon
  - minju
  - lily
  - sullyoon
  - bae
  - kyujin
```

## Dependencies

- Python 3.12+
- `httpx` — HTTP client
- `anthropic` — Claude API SDK
- `pyyaml` — config loading
- `sqlite3` — stdlib, no install needed

## Deployment

**Local (v1):** Run directly on macOS as a background process or via Docker.

**Cloud (future):** Deploy to a small VPS ($4-6/mo) with the same SQLite setup. Swap to Postgres or Turso later if needed.

## Risks and Open Questions

1. **API discovery is the critical blocker.** If Bubble's API is heavily protected (pinning, device attestation), we may need to fall back to a semi-manual approach.
2. **API stability.** Bubble may change their API without notice. The bot should log errors clearly so breakages are easy to diagnose.
3. **Account risk.** Automated polling could theoretically flag the account. Polling at 60s intervals with a single account for personal use is low-risk, but worth being aware of.
