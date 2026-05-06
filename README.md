# Bubble Automation

FastAPI webhook service that receives Android notification payloads from Automate and forwards them to a Telegram bot.
It can also receive Bubble screenshots, run backend OCR, and forward extracted text to Telegram.
AutoX.js can post extracted Bubble message nodes for OpenRouter translation before Telegram delivery.

## Environment Variables

```bash
export TELEGRAM_BOT_TOKEN="123456:ABC..."
export TELEGRAM_CHAT_ID="123456789"
export WEBHOOK_SECRET="choose-a-long-random-secret"
export OPENROUTER_API_KEY="sk-or-..."
export OPENROUTER_MODEL="deepseek/deepseek-chat"
export TRANSLATION_TARGET_LANGUAGE="Traditional Chinese"
```

`WEBHOOK_SECRET` must match the `X-Webhook-Secret` header sent by Automate.

## Run Locally

Install dependencies:

```bash
pip install -r requirements.txt
```

Run the API:

```bash
uvicorn src.main:app --reload
```

Health check:

```bash
curl http://127.0.0.1:8000/health
```

Test notification:

```bash
curl -X POST http://127.0.0.1:8000/bubble-notification \
  -H "Content-Type: application/json" \
  -H "X-Webhook-Secret: $WEBHOOK_SECRET" \
  -d '{"package":"test","title":"Haewon","message":"has new messages","when":"2026-05-05T01:23:45Z"}'
```

## Deploy to Render

This repo includes `render.yaml` for a single Free Render web service.

1. Push this repo to GitHub, GitLab, or Bitbucket.
2. In Render, create a new Blueprint from the repo.
3. Set these environment variables in Render:
  - `TELEGRAM_BOT_TOKEN`
  - `TELEGRAM_CHAT_ID`
  - `WEBHOOK_SECRET`
   - `OPENROUTER_API_KEY`
   - `OPENROUTER_MODEL`
   - `TRANSLATION_TARGET_LANGUAGE`
4. Deploy the service.
5. Test:

```bash
curl https://YOUR-RENDER-SERVICE.onrender.com/health
```

Send a test notification:

```bash
curl -X POST https://YOUR-RENDER-SERVICE.onrender.com/bubble-notification \
  -H "Content-Type: application/json" \
  -H "X-Webhook-Secret: YOUR_WEBHOOK_SECRET" \
  -d '{"package":"test","title":"Haewon","message":"has new messages","when":"2026-05-05T01:23:45Z"}'
```

Render Free web services spin down after 15 minutes without inbound traffic. The first request after idle can take about a minute while the service wakes up, so set Automate's HTTP timeout to at least 90 seconds.

## Automate HTTP Request

Use an `HTTP request` block after `Notification posted`.

- Method: `POST`
- URL: `https://YOUR-RENDER-SERVICE.onrender.com/bubble-notification`
- Content type: `application/json`
- Timeout: `90s`
- Header: `X-Webhook-Secret: YOUR_WEBHOOK_SECRET`
- Body:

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

## Screenshot OCR Upload

The OCR endpoint accepts a screenshot upload and processes it in memory.

```text
POST /bubble-screenshot
```

Required header:

```text
X-Webhook-Secret: YOUR_WEBHOOK_SECRET
```

Multipart fields:

- `screenshot`: PNG, JPEG, or WebP image file
- `package`: optional app package
- `title`: optional notification title
- `when`: optional timestamp

Manual test with a local screenshot:

```bash
curl -X POST https://YOUR-RENDER-SERVICE.onrender.com/bubble-screenshot \
  -H "X-Webhook-Secret: YOUR_WEBHOOK_SECRET" \
  -F "package=com.bubble.test" \
  -F "title=Bubble" \
  -F "when=2026-05-06T01:23:45Z" \
  -F "screenshot=@/path/to/screenshot.png;type=image/png"
```

Successful response:

```json
{"ok":true,"text_found":true}
```

If OCR finds no text, the backend still sends a Telegram notice and returns:

```json
{"ok":true,"text_found":false}
```

For Automate, use a screenshot/capture block or a share-file flow that uploads the image file as multipart form data to `/bubble-screenshot`. Keep the HTTP timeout at `90-120s` because OCR plus Render Free cold start can be slow.

## AutoX.js Node Capture

Bubble exposes chat text through accessibility nodes on the tested Android device. Use `scripts/autoX/bubble_capture.js` to extract message nodes and post them to Render for OpenRouter translation.

Configure the top of `scripts/autoX/bubble_capture.js`:

```js
const CONFIG = {
  backendUrl: "https://YOUR-RENDER-SERVICE.onrender.com/bubble-message",
  webhookSecret: "YOUR_WEBHOOK_SECRET",
  bubblePackage: "YOUR_BUBBLE_PACKAGE",
  artist: "haewon",
  room: "해오니",
  speakerNames: ["해오니"],
  pollMs: 30000,
  launchBubble: false,
  debug: true
};
```

Run `scripts/autoX/test.js` first from VS Code while Bubble is open to the target chatroom. If the console shows message nodes in the pattern `speaker -> message -> time`, run `scripts/autoX/bubble_capture.js`.

Manual backend test:

```bash
curl -X POST https://YOUR-RENDER-SERVICE.onrender.com/bubble-message \
  -H "Content-Type: application/json" \
  -H "X-Webhook-Secret: YOUR_WEBHOOK_SECRET" \
  -d '{"source":"autox","artist":"haewon","room":"해오니","message_id":"manual-test","text":"오늘","captured_at":1778000000}'
```

Expected response:

```json
{"ok":true,"translated":true}
```

Telegram should receive both:

```text
Original:
오늘

Translation:
今天
```
