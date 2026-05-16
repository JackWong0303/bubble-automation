# Translation Engine Todo List

This checklist turns the application/agent harness research and the V1 implementation plan into staged work for the current Bubble translation backend.

Principle: build a small deterministic Python application harness first. Keep the live path simple, testable, and framework-free; layer in logs, glossary, routing, corrections, evals, and optional research only after the harness exists.

## Phase 1: Stronger Baseline

- [x] Replace the current minimal translation prompt with a context-aware Korean idol chat translation prompt.
- [x] Preserve the current public `/bubble-message` API response shape.
- [x] Add a prompt version constant so future logs and evaluation results can identify which prompt produced a translation.
- [x] Disable OpenRouter reasoning tokens by default with `reasoning.effort = "none"` to avoid Qwen thinking-token cost spikes.
- [x] Add tests that verify the OpenRouter request includes the richer prompt, prompt version, target language, and reasoning suppression.

## Phase 2: V1 Application Harness

- [x] Add typed translation models, likely `TranslationRequest`, `RouteDecision`, `TranslationResult`, and `DuplicateTranslation`.
- [x] Add a `TranslationOrchestrator` that owns the current live flow: dedupe claim, context-free route decision, OpenRouter translation, Telegram formatting/send, claim release on failure, and mark-sent on success.
- [x] Keep `/bubble-message` response shapes unchanged: translated success, duplicate skip, and HTTP 409 for currently processing messages.
- [x] Refactor FastAPI routes so `/bubble-message` only verifies auth, parses JSON, builds a translation request, calls the orchestrator, and maps the result to the legacy response.
- [x] Keep the V1 harness custom Python only; do not add LangGraph, LangChain, PydanticAI, database storage, glossary retrieval, or eval framework dependencies yet.
- [x] Add orchestrator tests with fake dependencies for success, duplicate, processing, failure-release, route metadata, and route-level HTTP compatibility.
- [x] Keep existing OpenRouter prompt tests passing after the refactor.

## Phase 3: Durable Translation Logging

- [ ] Add durable translation logs with `message_id`, `artist`, `room`, `speaker`, `original_text`, `translated_text`, `model`, `prompt_version`, `created_at`, and error fields.
- [ ] Choose durable storage before implementation; Redis dedupe is not enough for long-term translation history.
- [ ] Log route metadata from the harness: selected model, prompt version, target language, routing reasons, latency, and error information.
- [ ] Add local inspection/export scripts for recent translations, failures, and candidate eval examples.
- [ ] Add tests for successful translation logging, failed translation logging, and duplicate-message behavior.

## Phase 4: Context And Glossary Harness

- [ ] Create a markdown knowledge base for members, songs, shows, memes, nicknames, and recurring phrases.
- [ ] Add an alias index mapping Korean, English, romanized, and Chinese names to KB files.
- [ ] Implement conservative keyword/fuzzy retrieval before considering embeddings.
- [ ] Inject only short, high-confidence context snippets into the translation prompt.
- [ ] Add prompt safeguards so retrieved context is used only to disambiguate names and references, not to add extra information.
- [ ] Add tests proving glossary matches influence prompt context without changing the public output format.

## Phase 5: Routing And Fallback

- [ ] Add optional Tier B config with `OPENROUTER_TIER_B_MODEL`; unset or blank keeps current single-model behavior.
- [ ] Expand route metadata so `RouteDecision.tier` can record `"A"` or `"B"` and fallback reasons.
- [ ] Add V1 conservative output validation for empty output, output identical to source text, and likely wrong-language output for Traditional Chinese.
- [ ] Exempt emoji-only or symbol-only source messages from CJK target-language validation.
- [ ] Start with validation-only fallback: Tier A by default, Tier B only after Tier A output validation failure.
- [ ] Preserve `/bubble-message` public response shapes for translated, duplicate, and processing outcomes.
- [ ] Add tests for Tier A success, Tier B fallback, missing Tier B config, Tier B validation failure, claim release, and route metadata.
- [ ] Defer hard-case detection for unknown terms, very short ambiguous text, heavy emoji, reply context, prior failures, and correction history until durable logs and evals exist.
- [ ] Log routing reasons and selected model for every translation after durable logging is available.
- [ ] After V1 is stable, add V2 deterministic validation checks for script mix, extreme length ratio, boilerplate/refusal text, prompt leakage, lost URLs/@mentions/hashtags/emoji, and common Simplified-vs-Traditional issues.
- [ ] Add a V3 small-model validator only for borderline cases where deterministic validation is uncertain; require strict JSON and do not let the validator rewrite translations.

## Phase 6: Correction Loop

- [ ] Define a manual correction format, likely a Telegram reply such as `#fix <better translation>` or an explicit `/fix <message_id> <better translation>`.
- [ ] Store corrections linked to original translation logs.
- [ ] Add a promote-to-glossary workflow for corrected names, memes, and recurring phrasing.
- [ ] Use approved corrections as gold examples in future bakeoffs.
- [ ] Avoid blindly promoting one-off corrections into prompts or glossary entries without manual approval.

## Phase 7: Bakeoff Dataset

- [ ] Define a private JSONL or CSV dataset format with `message_id`, `artist`, `room`, `speaker`, `korean_text`, `notes`, `tags`, and optional `gold_translation`.
- [ ] Seed 50-100 examples from real Bubble-style messages.
- [ ] Cover short fragments, slang, fandom terms, proper nouns, jokes, emotional messages, reply context, and emoji-heavy text.
- [ ] Include examples derived from approved corrections.
- [ ] Add a script that reuses the same translation harness to run the same request set across candidate OpenRouter models and prompt versions.

## Phase 8: Model Evaluation And Regression Testing

- [ ] Evaluate `qwen/qwen3.5-flash-02-23`, `openai/gpt-4o-mini`, `anthropic/claude-3.5-haiku`, `google/gemini-2.5-flash`, and optionally `deepseek/deepseek-chat`.
- [ ] Score adequacy, Traditional Chinese fluency, tone/style, fandom correctness, and ambiguity robustness.
- [ ] Add optional offline LLM-as-judge scoring while keeping manual spot checks for slang, memes, and inside jokes.
- [ ] Evaluate any proposed small-model live validator against logged borderline cases before enabling it in production.
- [ ] Pick a Tier B fallback model based on quality lift per cost.
- [ ] Add a command that runs the evaluation set against the current prompt/model/routing setup.
- [ ] Compare new results against the previous accepted baseline.
- [ ] Track regressions by coverage tag.
- [ ] Require regression results before changing default model, prompt, retrieval, or routing.

## Phase 9: Optional Research Agent

- [ ] Add an entity extraction prompt for unknown terms only after glossary and correction logs show repeated misses.
- [ ] Add a web query generation prompt for manual or offline research tasks.
- [ ] Integrate a search provider only after the local glossary proves useful.
- [ ] Summarize search results into short markdown notes under a pending-review area.
- [ ] Treat web text as untrusted input and never paste raw pages directly into translation prompts.
- [ ] Cache approved research notes so web lookup is not run per live message.
- [ ] Reconsider PydanticAI only for this optional research/eval agent layer, not for the V1 live translation path.
