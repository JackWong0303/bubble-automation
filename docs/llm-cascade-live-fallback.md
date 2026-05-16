# Live LLM Cascade Fallback Plan

Last updated: 2026-05-16

## Summary

The first live LLM cascade for the Bubble translation harness should be conservative: call the configured Tier A OpenRouter model first, validate the translation, and call an optional Tier B model only when Tier A returns an invalid translation.

This is not a learned router, LLM-as-judge flow, or hard-case pre-router. It is a deterministic fallback layer that preserves the current `/bubble-message` response shape and keeps model spend opt-in.

## Approved Decisions

- Tier A remains `OPENROUTER_MODEL`.
- Tier B is configured by `OPENROUTER_TIER_B_MODEL`.
- If `OPENROUTER_TIER_B_MODEL` is unset or blank, the app keeps single-model behavior.
- Tier B is triggered only by output validation failure in the first version.
- OpenRouter API/network errors are not treated as cascade quality failures; they still release the dedupe claim and surface as errors.
- Hard-case pre-routing, LLM-as-judge scoring, learned routers, and offline evaluator dependencies stay out of this live-path change.

## Live Flow

```text
/bubble-message
  -> build TranslationRequest
  -> claim dedupe
  -> call Tier A model
  -> validate Tier A output
      -> valid: send Telegram, mark sent, return Tier A route
      -> invalid and Tier B configured: call Tier B
          -> valid: send Telegram, mark sent, return Tier B route
          -> invalid: release claim, raise error
      -> invalid and Tier B unset: release claim, raise error
```

The public HTTP response remains unchanged:

- success: `{"ok": true, "translated": true}`
- duplicate: `{"ok": true, "translated": false, "duplicate": true}`
- processing: HTTP `409`

## Validation Rules

V1 starts with deterministic checks that catch obvious bad outputs without over-escalating:

- fail empty or whitespace-only output
- fail output identical to the source text after trimming
- for `Traditional Chinese`, fail output with no CJK characters

These rules intentionally avoid nuanced translation quality judgments. Nuanced quality checks belong in later logging, correction, and evaluation phases.

For emoji-only or symbol-only source messages, skip target-language validation and allow a non-empty symbol-only output. These messages do not need CJK characters to be acceptable.

### V2 Validation Strategy

After the V1 fallback is stable and logged, add richer deterministic and heuristic checks before introducing another model call:

- Script mix: fail or flag outputs that are mostly Hangul when the target is Traditional Chinese.
- Length ratio: fail extreme source/output ratios that look like explanations, refusals, or truncation, while exempting emoji-heavy messages.
- Boilerplate/refusal detection: fail outputs containing phrases like `I'm sorry`, `I cannot translate`, or `as an AI`.
- Prompt leakage: fail outputs containing labels or artifacts like `Translation:`, `Context notes`, JSON fragments, or markdown fences.
- Preservation checks: flag when URLs, @mentions, hashtags, or emoji present in the source disappear from the output.
- Traditional Chinese preference: flag common Simplified-only characters when a Traditional equivalent is expected.

V2 should still be code-first. It should not use an LLM judge on every live message.

### V3 Selective Validator Model

Only add a small validator model if logs show that deterministic validation either misses real failures or escalates too often.

Use the validator as a gated judge for borderline cases only, such as:

- valid-looking CJK output with suspicious length ratio
- mixed Korean and Chinese output
- slang, proper nouns, or fandom terms that deterministic checks cannot assess
- conflicting validation signals where the deterministic result is uncertain

The validator should return strict structured JSON, for example:

```json
{
  "valid": true,
  "reason": "ok",
  "severity": "pass"
}
```

The validator should decide whether the output is acceptable enough to send or should escalate to Tier B. It should not rewrite the translation.

## Interfaces

Expected config addition:

- `Settings.openrouter_tier_b_model: str | None`
- env var: `OPENROUTER_TIER_B_MODEL`

Expected route metadata:

- `RouteDecision.tier`: `"A"` or `"B"`
- `RouteDecision.model_name`: accepted model
- `RouteDecision.prompt_version`: active prompt version
- `RouteDecision.target_language`: request target language
- `RouteDecision.reasons`: deterministic routing/fallback reasons

Recommended fallback reasons:

- `default_tier_a`
- `tier_a_validation_failed:<reason>`
- `tier_b_fallback`
- `tier_b_validation_failed:<reason>`
- `tier_b_not_configured`

## Test Coverage

Add tests for:

- valid Tier A output does not call Tier B
- invalid Tier A output falls back to Tier B when configured
- invalid Tier A output raises and releases the claim when Tier B is unset
- invalid Tier B output raises and releases the claim
- accepted Tier B output returns `RouteDecision.tier == "B"` and the Tier B model name
- Telegram delivery only happens after the accepted final translation
- `OPENROUTER_TIER_B_MODEL` parsing treats unset and blank values as `None`

Run:

```bash
uv run pytest
```

## Later Work

After durable logs and eval datasets exist, revisit:

- hard-case pre-routing for short ambiguous text, emoji-heavy messages, reply context, prior failures, and correction history
- per-artist or per-room high-touch routing
- V2 deterministic validation heuristics for script mix, length ratio, refusals, prompt leakage, preservation, and Traditional Chinese preferences
- V3 selective small-model validation for borderline live cases
- offline LLM-as-judge scoring for broader evaluation, not live traffic by default
- model bakeoffs that pick Tier B by quality lift per cost
- learned routers only if traffic volume and labels justify them
