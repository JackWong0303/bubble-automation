# Bubble Automation Current Architecture

Last updated: 2026-05-16

## Current Data Flow

```text
Bubble Android chatroom
  -> AutoX.js accessibility node capture
  -> POST /bubble-message on Render
  -> OpenRouter translation
  -> Telegram Bot API
  -> private Telegram chat
```

Secondary notification flow:

```text
Bubble notification
  -> Automate notification trigger
  -> POST /bubble-notification on Render
  -> Telegram Bot API
```

The secondary flow does not provide reliable message text for Bubble. Keep it as a trigger, health check, or alert path.

## Active Components

### FastAPI Backend

Entry point: `src/main.py`

Backend package layout:

- `src/main.py`: creates the FastAPI app and includes routers.
- `src/api/routes.py`: owns active HTTP routes and webhook authentication checks.
- `src/core/config.py`: loads environment-backed settings.
- `src/core/models.py`: defines typed translation request/result and route metadata models.
- `src/core/orchestrator.py`: owns the `/bubble-message` translation harness flow.
- `src/services/messages.py`: parses webhook payloads and formats Telegram messages.
- `src/services/openrouter.py`: calls OpenRouter for translation.
- `src/services/telegram.py`: sends messages through `python-telegram-bot`.
- `src/services/dedup.py`: stores message processing state in Redis-compatible storage.

Active endpoints:

- `GET /health`
- `POST /bubble-notification`
- `POST /bubble-message`

Authentication:

- `POST` endpoints require `X-Webhook-Secret`.
- The header must match `WEBHOOK_SECRET`.

Telegram delivery:

- Uses `python-telegram-bot` as the Telegram Bot API wrapper.
- Requires `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID`.

Translation:

- `/bubble-message` verifies auth, parses JSON, builds a `TranslationRequest`, and calls `TranslationOrchestrator`.
- The orchestrator claims dedupe, creates context-free Tier A route metadata, calls OpenRouter, formats/sends Telegram, releases claims on translation or delivery failure, and marks successful messages as sent.
- Requires `OPENROUTER_API_KEY`.
- Defaults to `qwen/qwen3.5-flash-02-23` in code unless `OPENROUTER_MODEL` overrides it.
- `OPENROUTER_REASONING_EFFORT` defaults to `none` to avoid Qwen reasoning-token cost spikes.
- Target language defaults to `Traditional Chinese`.
- Prompt version and selected model are exposed internally on `RouteDecision` for future logging and evaluation work.

Planned live cascade:

- Design note: `docs/llm-cascade-live-fallback.md`.
- Tier A will remain `OPENROUTER_MODEL`.
- Tier B will be opt-in through `OPENROUTER_TIER_B_MODEL`; unset or blank means the current single-model behavior remains.
- The first fallback trigger will be deterministic output validation only: empty output, output identical to source text, or likely wrong-language output for Traditional Chinese.
- Hard-case pre-routing, LLM-as-judge scoring, and learned model routers are deferred until durable logs and evaluation datasets exist.

Deduplication:

- AutoX sends a `message_id`.
- Backend stores message processing/sent state in Redis-compatible storage via `KEY_VALUE_URL` or `REDIS_URL`.
- Duplicate `sent` IDs return `{"ok": true, "translated": false, "duplicate": true}`.
- Concurrent `processing` IDs return HTTP `409`.
- Failed translation or Telegram sends release the claim so a later retry can process the message.
- `DEDUP_PROCESSING_TTL_SECONDS` controls when stale in-progress claims can be retried.
- `DEDUP_SENT_TTL_SECONDS` controls how long successfully sent IDs are retained.
- On Render Free, this is short-lived runtime dedupe because Free Key Value instances are in-memory only.

### Render Deployment

File: `render.yaml`

The Render Blueprint creates one Python web service and one Free Key Value instance. The web service receives the Key Value internal connection string as `KEY_VALUE_URL`.

Render runs:

```bash
uv sync --locked --no-dev
uv run --no-sync uvicorn src.main:app --host 0.0.0.0 --port $PORT
```

Operational notes:

- Free services can spin down after idle time.
- Free Key Value instances can restart and lose in-memory dedupe state.
- Cold starts can make the first request slow.
- Automate should use a timeout of at least 90 seconds.
- Do not rely on local files for durable storage on Render Free.

### AutoX.js Capture

Files:

- `scripts/autoX/test.js`
- `scripts/autoX/bubble_capture.js`
- `scripts/autoX/build_bundle.mjs`
- `scripts/autoX/bubble_capture.test.mjs`

Local secret workflow:

1. Store secrets in `.env` or `scripts/autoX/.env` on the laptop.
2. Run `node scripts/autoX/build_bundle.mjs`.
3. The bundler writes `scripts/autoX/bubble_capture.local.js`.
4. Run `bubble_capture.local.js` from VS Code on the connected Android device.

The generated `.local.js` file contains the webhook secret and is ignored by git.

Capture behavior:

- Requires Bubble to be open to the target chatroom.
- Reads visible `text` and `desc` accessibility nodes.
- Parses repeated `speaker -> message -> time` sequences.
- Treats `ARTIST的回复` / `ARTIST的回覆` as reply markers.
- Combines reply blocks into one message with `Replying to:` and `Artist:` sections so the quoted message and artist reply arrive together in Telegram.
- Filters date/time labels, plus buttons, numeric badges, `查看全部`, room labels, and likely English translations.
- Calls `stopOtherEngines()` on startup so old AutoX runs are stopped.
- Stores local sent-message hashes in AutoX storage key `bubble_translation_capture`.
- Uses ES5-compatible `var` declarations because the tested AutoX runtime handled loop-local `const` / `let` unreliably.

## Current Operational Checklist

1. Render service is deployed and `/health` returns `{"ok": true}`.
2. Telegram bot token and chat ID are valid.
3. Render env vars include `WEBHOOK_SECRET` and `OPENROUTER_API_KEY`.
4. Laptop `.env` or `scripts/autoX/.env` has the same `WEBHOOK_SECRET` and the Render `/bubble-message` URL.
5. `node scripts/autoX/build_bundle.mjs` has generated `bubble_capture.local.js`.
6. Android is logged into Bubble and open to the target chatroom.
7. VS Code AutoX extension runs `scripts/autoX/test.js` and shows Korean nodes.
8. VS Code AutoX extension runs `scripts/autoX/bubble_capture.local.js`.
9. Telegram receives translated messages.

## Open Risks And Next Work

- AutoX can only capture what is visible on screen. New messages hidden behind room lists, collapsed views, images, or scroll position changes may need additional navigation logic.
- Reply parsing is heuristic. It may need more samples to avoid mixing quoted fan text with the artist reply.
- AutoX runtime compatibility is part of the parser contract. Keep `scripts/autoX/bubble_capture.js` ES5-compatible unless the target runtime is changed and retested.
- Render Free cold starts can delay the first translation.
- Render Free Key Value dedupe is not durable across KV restarts.
- If duplicates recur, compare the posted `message_id` values first. Different IDs mean AutoX extracted different text or metadata; identical IDs mean the backend dedupe state was missing, reset, or not deployed.
- The generated AutoX local script contains the webhook secret, so it must stay ignored and local.
- Translation quality depends on the OpenRouter model. The model can be changed without code edits through `OPENROUTER_MODEL`.
- Planned Tier B fallback should be enabled only after choosing an explicit `OPENROUTER_TIER_B_MODEL` and verifying the validation-only cascade path with tests.
