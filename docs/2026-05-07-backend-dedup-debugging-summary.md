# 2026-05-07 Backend Dedup Debugging Summary

## What We Figured Out

Duplicate Telegram messages were still possible because deduplication only existed in the AutoX capture script. AutoX generated a stable `message_id` from artist, room, speaker, and message text, and it stored that ID locally after a successful HTTP response. The backend accepted the `message_id`, but it did not persist or check it before translating and sending.

That meant any repeated POST to `/bubble-message` could still reach OpenRouter and Telegram. Common ways this could happen include an AutoX timeout after the backend already sent the message, an AutoX storage reset, another script instance posting the same payload, or a manual retry.

## Decision

Deduplication belongs on the backend as the final send gate. Client-side dedupe is still useful for reducing requests, but it cannot be trusted as the only protection against duplicate Telegram sends.

The backend now stores message processing state in Redis-compatible storage through `KEY_VALUE_URL` or `REDIS_URL`.

## Current Behavior

For `POST /bubble-message`:

- New message ID: claim the ID as `processing`, translate, send to Telegram, then mark it `sent`.
- Already `sent`: return `{"ok": true, "translated": false, "duplicate": true}` and skip OpenRouter and Telegram.
- Already `processing`: return HTTP `409` so concurrent duplicates do not send twice.
- Translation or Telegram failure: release the claim so a later retry can process the message.
- Stale `processing` claim: a claim older than `DEDUP_PROCESSING_TTL_SECONDS` can be retried.

If AutoX omits `message_id`, the backend falls back to a hash of `artist`, `room`, `speaker`, and stripped `text`.

## Operational Notes

`KEY_VALUE_URL` should point to the Render Key Value internal connection string in deployment. `DEDUP_SENT_TTL_SECONDS` controls how long sent message IDs are retained, and `DEDUP_PROCESSING_TTL_SECONDS` controls the in-progress lock TTL.

On Render Free, Key Value dedupe state is in-memory only. It protects against short-window duplicates while the Key Value instance is running, but it is not durable across KV restarts.

If duplicate messages still appear after this fix, check whether:

- The deployed Render service includes the dedupe commit.
- The duplicate payloads have the same `message_id`.
- Render restarted the Key Value instance between duplicate sends.
- AutoX is extracting slightly different text for what looks like the same Bubble message.
- More than one backend deployment is active and receiving posts.

## Verification

The regression test posts the same payload twice and verifies the second request is skipped:

```bash
python -m pytest tests/test_main.py -q
```

AutoX parser behavior is covered separately:

```bash
node --test scripts/autoX/bubble_capture.test.mjs
```

Run whitespace checks before committing docs or code:

```bash
git diff --check
```
