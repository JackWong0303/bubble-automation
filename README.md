# Bubble Automation

Personal Bubble capture and translation prototype.

The current working path is:

```text
Bubble Android app, open to a chatroom
  -> AutoX.js accessibility node parser
  -> Render FastAPI POST /bubble-message
  -> OpenRouter translation
  -> Telegram bot message
```

There is also a generic notification webhook:

```text
Bubble notification
  -> Automate HTTP request
  -> Render FastAPI POST /bubble-notification
  -> Telegram bot message
```

Bubble's notification content is usually generic, such as `sent a new message` or `has new messages`, so the notification route is useful as a wake signal or health test. The actual message content currently comes from AutoX.js reading Bubble's accessibility nodes while the chatroom is visible on Android.

See [docs/current-architecture.md](docs/current-architecture.md) for the current architecture, decisions, retired approaches, and open risks.

Session notes:

- [AutoX parser debugging summary](docs/2026-05-07-autox-parser-debugging-summary.md)
- [Backend dedup debugging summary](docs/2026-05-07-backend-dedup-debugging-summary.md)

## Active Endpoints

| Endpoint | Auth | Purpose |
| --- | --- | --- |
| `GET /health` | none | Render health check |
| `POST /bubble-notification` | `X-Webhook-Secret` | Forward generic Automate notification payloads to Telegram |
| `POST /bubble-message` | `X-Webhook-Secret` | Translate AutoX-extracted Bubble text and forward it to Telegram |

`/bubble-screenshot` and backend OCR are intentionally not active. OCR was removed because the screenshot route still required navigating into the correct chatroom, while AutoX could already read the real Korean text nodes.

## Backend Environment Variables

Required for the FastAPI service:

```bash
export TELEGRAM_BOT_TOKEN="123456:ABC..."
export TELEGRAM_CHAT_ID="123456789"
export WEBHOOK_SECRET="choose-a-long-random-secret"
```

Required for `/bubble-message` translation:

```bash
export OPENROUTER_API_KEY="sk-or-..."
```

Optional:

```bash
export OPENROUTER_MODEL="deepseek/deepseek-chat"
export TRANSLATION_TARGET_LANGUAGE="Traditional Chinese"
export DEDUP_DB_PATH="bubble_dedup.sqlite3"
export DEDUP_PROCESSING_TTL_SECONDS="600"
```

`WEBHOOK_SECRET` must match the `X-Webhook-Secret` header sent by Automate and AutoX.

`DEDUP_DB_PATH` stores processed AutoX `message_id` values so repeated posts are not translated and sent again. On Render Free this SQLite file is useful only for runtime dedupe because the filesystem is ephemeral and can disappear across restarts or redeploys.

## Backend Message Deduplication

`/bubble-message` dedupes before translation and Telegram delivery:

- New `message_id`: translate, send, then mark as sent.
- Already sent `message_id`: return `{"ok": true, "translated": false, "duplicate": true}`.
- Currently processing `message_id`: return HTTP `409`.
- Translation or Telegram failure: release the claim so a later retry can process it.

AutoX still dedupes locally to reduce duplicate requests, but the backend is the final send gate. If `message_id` is missing, the backend falls back to a hash of `artist`, `room`, `speaker`, and `text`.

On Render Free, this protects against duplicates while the runtime filesystem survives. It is not durable across restarts or redeploys.

## Run The Backend Locally

Install dependencies:

```bash
uv sync
```

Run the API:

```bash
uv run uvicorn src.main:app --reload
```

Health check:

```bash
curl http://127.0.0.1:8000/health
```

Generic notification test:

```bash
curl -X POST http://127.0.0.1:8000/bubble-notification \
  -H "Content-Type: application/json" \
  -H "X-Webhook-Secret: $WEBHOOK_SECRET" \
  -d '{"package":"test","title":"Bubble","message":"has new messages","when":"2026-05-07T01:23:45Z"}'
```

AutoX message test:

```bash
curl -X POST http://127.0.0.1:8000/bubble-message \
  -H "Content-Type: application/json" \
  -H "X-Webhook-Secret: $WEBHOOK_SECRET" \
  -d '{"source":"autox","artist":"sullyoon","room":"설유니","speaker":"설유니 •.•","message_id":"manual-test","text":"오늘","captured_at":1778000000}'
```

Expected response:

```json
{"ok": true, "translated": true}
```

Telegram should receive a message with `Original:` and `Translation:` sections.

## Deploy To Render

This repo includes `render.yaml` for a single Render Free Python web service.

1. Push this repo to GitHub, GitLab, or Bitbucket.
2. In Render, create a new Blueprint from the repo.
3. Let Render use the included build command:

```bash
uv sync --locked --no-dev
```

4. Let Render use the included start command:

```bash
uv run --no-sync uvicorn src.main:app --host 0.0.0.0 --port $PORT
```

5. Set these Render environment variables:

```text
TELEGRAM_BOT_TOKEN
TELEGRAM_CHAT_ID
WEBHOOK_SECRET
OPENROUTER_API_KEY
OPENROUTER_MODEL
TRANSLATION_TARGET_LANGUAGE
```

`render.yaml` currently pins `UV_VERSION` to the lockfile generator version, sets `OPENROUTER_MODEL` to `qwen/qwen3.5-flash-02-23`, and sets `TRANSLATION_TARGET_LANGUAGE` to `Traditional Chinese`. You can override the model or target language in the Render dashboard.

Test after deployment:

```bash
curl https://YOUR-RENDER-SERVICE.onrender.com/health
```

Render Free services spin down after about 15 minutes without inbound traffic. The first request after idle can take about a minute while the service wakes up, so set Automate and AutoX HTTP timeouts conservatively when possible.

After deploying dedupe changes, resend the same `/bubble-message` payload twice. The second response should be:

```json
{"ok": true, "translated": false, "duplicate": true}
```

## Automate Notification Workflow

Use this only for generic notification forwarding or as a trigger that something changed in Bubble.

Automate block outline:

1. `Notification posted`
2. Filter package to Bubble, for example `com.dearu.bubble.jyp`
3. `HTTP request`

HTTP request settings:

```text
Method: POST
URL: https://YOUR-RENDER-SERVICE.onrender.com/bubble-notification
Content type: application/json
Timeout: 90s or higher
Header: X-Webhook-Secret: YOUR_WEBHOOK_SECRET
```

Example body:

```json
{
  "package": "{pkg}",
  "title": "{title}",
  "message": "{message}",
  "ticker": "{ticker}",
  "when": "{when}"
}
```

Adjust the variable names to the output variables configured in Automate's `Notification posted` block.

Known Bubble limitation: on the tested device, Bubble posts grouped notifications that do not include the actual message text. That is why the production path uses AutoX.js for content capture.

## AutoX.js Message Capture

AutoX.js reads Bubble's visible accessibility text nodes and posts newly detected artist messages to `/bubble-message`.

Requirements:

- Android device logged into Bubble
- AutoX.js or OpenAutojs installed
- AutoX accessibility permission enabled
- VS Code AutoX extension connected to the phone
- Bubble opened to the target chatroom for reliable capture

Create a local env file at either `.env` or `scripts/autoX/.env`:

```bash
WEBHOOK_SECRET="same-secret-as-render"
BACKEND_URL="https://YOUR-RENDER-SERVICE.onrender.com/bubble-message"
BUBBLE_PACKAGE="com.dearu.bubble.jyp"
ARTIST="sullyoon"
ROOM="설유니"
SPEAKER_NAMES="설유니"
```

The `.env` file stays on the laptop. Do not copy it to the phone.

Generate the phone-safe local script:

```bash
node scripts/autoX/build_bundle.mjs
```

This writes `scripts/autoX/bubble_capture.local.js`. That generated file contains the webhook secret and is ignored by git.

Implementation note: `scripts/autoX/bubble_capture.js` intentionally uses ES5-style `var` declarations. The tested AutoX runtime reused loop-local `const` values in a way that made every segment look like the first message.

Run from VS Code:

1. Open Bubble to the target chatroom on the phone.
2. Run `scripts/autoX/test.js` first to confirm Korean text nodes are visible.
3. Run `scripts/autoX/bubble_capture.local.js` from the VS Code AutoX extension.

The capture script automatically calls `stopOtherEngines()` at startup so old AutoX runs do not keep posting in parallel.

During parser testing, clear AutoX's local dedupe storage from a temporary script if you need to resend the same visible messages:

```js
storages.create("bubble_translation_capture").clear();
```

## Parser Behavior

The parser expects Bubble's visible text to look roughly like:

```text
speaker
message
time
speaker
message
time
```

It also handles reply segments such as:

```text
speaker
ARTIST的回复
quoted fan text
artist reply
time
```

For reply segments, the backend receives one combined message with `Replying to:` and `Artist:` sections. The parser filters timestamps, date labels, UI chrome, room badges, `查看全部`, and likely English auto-translations.

Example reply payload text:

```text
Replying to:
quoted fan text

Artist:
artist reply
```

## Test Commands

Python API tests:

```bash
uv run pytest tests -v
```

AutoX parser tests:

```bash
node scripts/autoX/bubble_capture.test.mjs
```

Syntax checks:

```bash
node --check scripts/autoX/bubble_capture.js
node --check scripts/autoX/build_bundle.mjs
```

## Retired Approaches

- Private Bubble API reverse engineering: tried first, but Bubble protections made this unreliable.
- Notification-only capture: Bubble notifications were grouped and generic.
- Backend OCR route: removed because the phone still had to navigate into the correct chatroom, and AutoX already reads real text nodes.
- Full custom Android accessibility app: still possible, but AutoX.js is faster for this prototype.
- Cloud-hosted Android emulator: possible with redroid, Waydroid, Anbox, or Genymotion-style setups, but likely fragile for Bubble login, Play Integrity, and anti-emulator checks. A cheap physical Android phone kept awake is the pragmatic capture device for now.
