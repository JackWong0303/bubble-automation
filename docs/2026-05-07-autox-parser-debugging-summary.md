# 2026-05-07 AutoX Parser Debugging Summary

## What We Figured Out

The working Bubble capture path is:

```text
Bubble Android chatroom
  -> AutoX.js visible accessibility text nodes
  -> Render POST /bubble-message
  -> OpenRouter translation
  -> Telegram
```

The parser now handles three important Bubble UI patterns:

- Normal messages shaped as `speaker -> message -> time`.
- Speaker display names with suffixes, such as `설유니 •.•`, by matching configured speaker names as prefixes.
- Reply blocks shaped as `speaker -> ARTIST的回复 -> quoted text -> artist reply -> time`.

For reply blocks, AutoX sends one combined message so Telegram shows the quoted context and artist reply together:

```text
Replying to:
먼지 알러지 정도 아닐까? 나도 청소할때만 가끔 재채기하고 눈 간지럽던데

Artist:
먼지알러지 진짜 최악이야
```

## Debugging Notes

The first parser issue was `candidate messages=0` even though the visible nodes clearly contained Korean messages. The likely cause was stale AutoX engines still running old code, so `stopOtherEngines()` was made safer by comparing engine IDs as strings.

The second issue was every parsed segment repeating the first message, for example ten copies of `["굿모닝…"]`. The source list was correct, so the bug was in runtime behavior. AutoX's JavaScript runtime did not handle `const` and `let` reliably inside the parser loop. The runtime script now uses ES5-compatible `var` declarations, and the test suite enforces that `scripts/autoX/bubble_capture.js` does not reintroduce `const` or `let`.

## Files To Remember

- `scripts/autoX/bubble_capture.js`: AutoX runtime parser template.
- `scripts/autoX/bubble_capture.local.js`: generated local script with secrets; ignored by git.
- `scripts/autoX/build_bundle.mjs`: injects local `.env` values into the AutoX runtime script.
- `scripts/autoX/bubble_capture.test.mjs`: Node regression tests for the parser.
- `src/main.py`: FastAPI backend and translation forwarding.

## Verification Commands

Use these after parser changes:

```bash
node --test scripts/autoX/bubble_capture.test.mjs
python3 -m pytest
git diff --check
```

Regenerate the phone-side script after changes to `bubble_capture.js`:

```bash
node scripts/autoX/build_bundle.mjs
```

## Next Actions

- Collect more Bubble reply-block samples to confirm the `quoted text -> artist reply` ordering is stable.
- Watch for multiline replies or image/media reply blocks; those may need additional parsing rules.
- Keep the AutoX runtime script ES5-compatible unless the target AutoX runtime is proven to support modern JavaScript correctly.
