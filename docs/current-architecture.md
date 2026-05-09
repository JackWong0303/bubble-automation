# Bubble Automation Current Architecture

Last updated: 2026-05-07

## Conversation Summary

The original goal was an automatic Bubble translation pipeline for Korean idol messages, delivered in a language that is easier to read than Bubble's built-in translations.

We first considered reverse engineering the JYP Bubble private API with traffic capture and endpoint discovery. That path did not work reliably because Bubble appears to defend the app/API surface with protections that make normal proxying and endpoint capture difficult. A physical iPhone or Android phone can help with observation, but it does not remove the core problem: private API access may require bypassing pinning, app integrity checks, or account/session defenses.

We then explored Android notification capture with Automate, Tasker-like workflows, and notification listener behavior. Automate could trigger on notifications, but Bubble's notifications were grouped and generic, usually only saying `sent a new message` or `has new messages`. That made notification capture useful as a wake signal, but not as the source of message content.

The project then moved to a Render-hosted FastAPI backend. The first backend forwarded notification payloads to Telegram. It was later extended with `/bubble-message`, which accepts text extracted from Android, translates it with OpenRouter, and sends both the original text and translation to Telegram.

We also considered a backend OCR route with `/bubble-screenshot` and EasyOCR. That route was removed because the phone still needed to open the correct Bubble chatroom before taking a useful screenshot. Once AutoX.js proved it could read Korean Bubble UI nodes directly, OCR became unnecessary for the current prototype.

The current capture method is AutoX.js/OpenAutojs running on an Android device. A test script showed Bubble exposes visible Korean chat text through accessibility nodes. The production script parses visible text into `speaker -> message -> time` segments, handles `ARTIST的回复` reply blocks, filters UI chrome and likely existing translations, dedupes locally, and posts messages to the Render backend.

We later found that client-side dedupe was not enough. AutoX generated and stored `message_id` values locally, but the backend accepted duplicate `/bubble-message` posts without checking that ID. Server-side SQLite dedupe was added so repeated message IDs are skipped before OpenRouter translation and Telegram delivery.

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

File: `src/main.py`

Active endpoints:

- `GET /health`
- `POST /bubble-notification`
- `POST /bubble-message`

Authentication:

- `POST` endpoints require `X-Webhook-Secret`.
- The header must match `WEBHOOK_SECRET`.

Telegram delivery:

- Uses Telegram Bot API `sendMessage`.
- Requires `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID`.

Translation:

- `/bubble-message` calls OpenRouter.
- Requires `OPENROUTER_API_KEY`.
- Defaults to `deepseek/deepseek-chat` in code unless `OPENROUTER_MODEL` overrides it.
- `render.yaml` currently overrides the model to `qwen/qwen3.5-flash-02-23`.
- Target language defaults to `Traditional Chinese`.

Deduplication:

- AutoX sends a `message_id`.
- Backend stores message processing/sent state in SQLite via `DEDUP_DB_PATH`.
- Duplicate `sent` IDs return `{"ok": true, "translated": false, "duplicate": true}`.
- Concurrent `processing` IDs return HTTP `409`.
- Failed translation or Telegram sends release the claim so a later retry can process the message.
- `DEDUP_PROCESSING_TTL_SECONDS` controls when stale in-progress claims can be retried.
- On Render Free, this is runtime dedupe only because the filesystem is ephemeral.

### Render Deployment

File: `render.yaml`

The Render Blueprint creates one Python web service on the Free plan. Render runs:

```bash
uv sync --locked --no-dev
uv run --no-sync uvicorn src.main:app --host 0.0.0.0 --port $PORT
```

Operational notes:

- Free services can spin down after idle time.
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

## Retired Or Deferred Approaches

### Private Bubble API Polling

Status: retired for now.

Reason: endpoint discovery and reliable authenticated polling were blocked by Bubble app/API protections. This path also carries higher account risk because it depends on unsupported private APIs.

### Notification-Only Capture

Status: kept only as a generic alert path.

Reason: Bubble grouped notifications did not expose the actual message body.

### Backend OCR

Status: removed.

Reason: OCR on Render can work technically, but screenshots still require the phone to navigate to the correct chatroom. OCR also adds heavier dependencies, slower cold starts, and more privacy risk. AutoX accessibility capture is cleaner for the current device.

### Custom Android Accessibility Service

Status: deferred.

Reason: a native Android app could provide a more controlled capture service than AutoX, but it requires Android Studio or a Gradle Android project and more implementation time. AutoX.js is enough for the prototype.

### Cloud Android Device

Status: possible but not recommended for v1.

Reason: cloud Android stacks such as redroid, Waydroid, Anbox, or hosted emulator providers may run AutoX-like automation, but Bubble login and message access can break on emulator detection, missing Google Play services, Play Integrity checks, or app compatibility. This also moves the Bubble session to a third-party host. A cheap physical Android device kept awake and charging is the most reliable capture device for now.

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
- SQLite dedupe on Render Free is not durable across restarts.
- If duplicates recur, compare the posted `message_id` values first. Different IDs mean AutoX extracted different text or metadata; identical IDs mean the backend dedupe state was missing, reset, or not deployed.
- The generated AutoX local script contains the webhook secret, so it must stay ignored and local.
- Translation quality depends on the OpenRouter model. The model can be changed without code edits through `OPENROUTER_MODEL`.
