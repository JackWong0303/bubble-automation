## 1. Recommended harness architecture

Think “application service layer” that your FastAPI routes and CLIs both call.

### Core modules/components

- `app/core/models.py`
  - Pydantic models for:
    - `BubbleRawMessage` (what FastAPI receives).
    - `TranslationRequest`, `TranslationResult`.
    - `ContextSnippet`, `RouteDecision`, `ErrorInfo`.
    - `Correction`, `GlossaryEntry`.
- `app/core/orchestrator.py`
  - `TranslationOrchestrator` class with a single main entry:
    - `translate(req: TranslationRequest) -> TranslationResult`.
  - Orchestrates: dedupe → context retrieval → routing → model call → validation → logging → delivery trigger.
- `app/core/context.py`
  - `GlossaryStore` interface (markdown-backed).
  - `ContextRetriever` that does simple keyword/fuzzy lookup.
- `app/core/routing.py`
  - `RoutingPolicy` with:
    - `decide_route(req, context, history) -> RouteDecision`.
- `app/core/llm_clients.py`
  - Thin wrappers around OpenRouter / model APIs.
  - `LLMClient` interface, `TierAClient`, `TierBClient`.
- `app/core/logging_.py`
  - Structured logging + DB write helpers.
- `app/core/corrections.py`
  - CRUD for corrections, promotion to glossary/eval sets.
- `app/delivery/telegram_client.py`
  - Sends translations to Telegram bot.
- `app/api/http.py`
  - FastAPI router functions—very thin.

### Request flow through the harness

1. FastAPI route `/bubble-message` receives Bubble payload.
2. Route converts JSON → `BubbleRawMessage` → `TranslationRequest` (adapter).
3. Route calls `orchestrator.translate(req)` (sync or async).
4. Orchestrator steps:
   - Check dedupe (Redis / in‑memory) using `message_id` + hash(text).
   - Fetch reply/context messages if needed (from your own cache/logs).
   - Call `ContextRetriever.get_snippets(req)` (glossary/KB).
   - Call `RoutingPolicy.decide_route(...)` → choose model, prompt version, maybe flags (`needs_research`, `force_high_quality`).
   - Build prompt from `req` + `context_snippets` + `prompt_version`.
   - Invoke appropriate `LLMClient` with retries.
   - Run output validation (non‑empty, language sanity checks, not identical to input).
   - Persist translation, context, routing decision, latency, errors.
   - Return `TranslationResult`.
5. FastAPI route adapts `TranslationResult` back into your current API response shape and triggers Telegram delivery via `telegram_client.send(result)`.

### Keeping FastAPI routes thin

- Routes only:
  - Parse request → map to `TranslationRequest`.
  - Call orchestrator.
  - Map `TranslationResult` to HTTP response and optionally kick off async delivery.
- No routing, prompting, or glossary logic in the route functions.
- All business logic is testable by instantiating `TranslationOrchestrator` with in‑memory dependencies in pytest.

### Testability outside HTTP

- Constructor-inject dependencies into `TranslationOrchestrator`:
  - `LLMClient`, `ContextRetriever`, `RoutingPolicy`, `Logger`, `DeliveryClient`, `DedupeStore`.
- In tests:
  - Use fake LLM client that returns canned translations.
  - Use in‑memory context retriever with a small test markdown KB.
  - Use no-op or in‑memory logger/delivery.
- Then test scenarios as simple function calls:

```python
result = orchestrator.translate(example_request)
assert result.text == "預期翻譯"
assert result.route.model_name == "tier-a-mini"
```

This decouples your “application harness” from HTTP, Telegram, and Redis.

***

## 2. Agent vs pipeline design

### Overall recommendation

- Start with a **deterministic pipeline** orchestrated in Python.
- Treat “agents” as an optional layer on top when you add rare web research or complex eval flows.

### What should be rules/code vs LLM

Rules / code:

- Dedupe, idempotency, and retry policies.
- Routing between Tier A and Tier B models.
- Emoji density, length thresholds, “hard case” heuristics.
- Glossary retrieval and alias matching.
- Logging, cost estimation, and PII redaction.

LLM calls:

- Core translation.
- Optional second-pass refinement for very hard messages.
- Optional LLM-as-judge in offline evals (not in the live path) using tools like promptfoo or LangSmith. [pecollective](https://pecollective.com/tools/promptfoo/)

### Avoiding unnecessary agent autonomy

- Do **not** let the model decide arbitrarily whether to search the web, call tools, etc., on each live message—this adds latency and cost with little benefit for most Bubble chats.
- Keep a single main LLM call per message in the live path; only trigger extra calls under explicit deterministic conditions.
- For the first cascade, trigger Tier B only when Tier A output fails validation. Do not pre-route hard cases or use LLM-as-judge in the live path yet.

### When tool-calling / multi-step behavior is useful

- Optional “research agent” for:
  - New idol nicknames.
  - Obscure meme phrases.
- Offline evaluation:
  - LLM-as-judge scoring translation quality on saved logs.
  - Multi-model bakeoffs via promptfoo or similar. [promptfoo](https://www.promptfoo.dev/docs/guides/)

You can implement those as **separate commands/scripts** reusing the same `TranslationRequest` / `TranslationResult` models, not as part of the low-latency production path.

***

## 3. Translation orchestration details

### Translation request/response objects

Pydantic-style (simplified):

```python
class BubbleMetadata(BaseModel):
    platform: Literal["bubble"]
    artist_id: str
    artist_name: str
    room_id: str
    room_name: str | None = None
    speaker_id: str | None = None   # idol vs fan vs system
    speaker_role: Literal["idol", "fan", "system"] | None = None
    message_id: str
    timestamp_ms: int

class ReplyContextMessage(BaseModel):
    message_id: str
    timestamp_ms: int
    speaker_role: str
    text_ko: str

class TranslationRequest(BaseModel):
    text_ko: str
    source_lang: Literal["ko"] = "ko"
    target_lang: Literal["zh-Hant"] = "zh-Hant"
    metadata: BubbleMetadata
    reply_context: list[ReplyContextMessage] = []
    prompt_version_hint: str | None = None
    previous_attempt_ids: list[str] = []
    is_retry: bool = False
```

```python
class ContextSnippet(BaseModel):
    id: str
    title: str
    content: str          # 1–3 sentences
    relevance_score: float
    source_path: str      # markdown file path

class RouteDecision(BaseModel):
    model_name: str
    tier: Literal["A", "B"]
    prompt_version: str
    reasons: list[str]

class TranslationResult(BaseModel):
    translation_zh: str
    route: RouteDecision
    context_snippets: list[ContextSnippet]
    latency_ms: int
    cost_estimate_usd: float | None
    error: ErrorInfo | None = None
    metadata: BubbleMetadata
```

Your HTTP response can still be the old shape by adding a thin adapter layer.

### Including artist, room, speaker, contexts

- Put **artist/room/speaker** in `BubbleMetadata` as above.
- Include **reply messages** in `reply_context` with raw Korean text.
- In the prompt template, stringify relevant fields:

  - System prompt: translation instructions + style guide for Taiwanese/HK fandom.
  - User prompt: current message + 1–3 most relevant previous messages formatted like a short chat transcript (truncated, not entire history).

### Choosing prompt version and model

- Maintain a simple config (YAML/JSON) like:

```yaml
default:
  tier_a_model: "openrouter/gpt-4.1-mini"
  tier_b_model: "openrouter/gpt-4.1"
  prompt_version: "v3"
by_artist:
  nmixx:
    prompt_version: "v3-nmixx"
```

- `RoutingPolicy`:
  - Uses `prompt_version_hint` from request if present.
  - Else look up by artist → fallback to default.
  - Decides model tier based on “hard case” flags.

### Retries, failures, bad outputs, duplicates

- Retries:
  - On network / API errors, retry same model up to N times with exponential backoff.
  - On model-level errors (empty output, non‑Chinese output, or clearly malformed), optionally:
    - One re-prompt on same model with slightly different instructions.
    - Then escalate to Tier B.
- Bad outputs:
  - Simple validator:
    - Not empty.
    - Contains mostly CJK characters vs pure emojis.
    - Length ratio between source and target in reasonable range (e.g., 0.3–3.0).
- Duplicates:
  - Redis key: `bubble:{room_id}:{message_id}:{hash(text_ko)}`.
  - If key exists, you can:
    - Return previously logged `TranslationResult` from DB; or
    - Short-circuit with a 200/“duplicate ignored”.

### Preserving current API shape

- Wrap `TranslationResult` in an adapter for your existing FastAPI response model, e.g.:

```python
class LegacyTranslateResponse(BaseModel):
    message_id: str
    translation: str
    model: str
    # existing fields...

def to_legacy_response(result: TranslationResult) -> LegacyTranslateResponse:
    return LegacyTranslateResponse(
        message_id=result.metadata.message_id,
        translation=result.translation_zh,
        model=result.route.model_name,
        # map anything else as needed
    )
```

This lets you refactor internals without breaking clients.

***

## 4. Context and glossary harness

### Markdown KB structure

Use one file per group or per broad topic under `kb/`:

- `kb/nmixx.md`
- `kb/generic-kpop-memes.md`
- Structure example:

```markdown
---
entity_type: group
name_ko: 엔믹스
name_romaji: NMIXX
name_en: NMIXX
name_zh: NMIXX
aliases:
  - 엔믹
  - 엔믹쓰
---

# Members

## 설윤
aliases: ["설윤", "Seol Yoon", "雪倫"]
notes: >
  Nickname "곰젤리" (gummy bear); fans sometimes call her "熊熊".

## 해원
aliases: ["해원", "Haewon", "海媛"]
notes: >
  Leader; often uses playful honorifics with fans.

# Songs

## Love Me Like This
aliases: ["러브미", "LMLT", "愛我就現在"]
notes: >
  ...

# Memes & recurring phrases

## 곰젤리
aliases: ["곰젤리", "gummy bear", "熊仔軟糖"]
notes: >
  설윤's nickname; translate as "熊仔軟糖" when used as nickname, not literal candy.
```

Markdown keeps it human-editable while still parseable.

### Alias index design

- Build a periodic offline job or startup routine:
  - Parse all `kb/*.md`.
  - For each entity and its aliases, create entries in an in‑memory map or small local DB:

```python
class AliasRecord(BaseModel):
    normalized: str
    display: str
    entity_id: str         # e.g., "nmixx:member:seolyoon"
    canonical_zh: str | None
    notes: str | None
    source_path: str
```

- Normalize variants:
  - Lowercase, strip spaces, unify Hangul/romanization forms as much as possible.
  - Keep multiple entries when ambiguous.

### Simple retrieval strategy pre-embeddings

- Tokenize Korean text heuristically (e.g., split on whitespace and punctuation; later, adopt better tokenization).
- For each token / bigram:
  - Exact match in alias index.
  - Fuzzy match using something like RapidFuzz with threshold (e.g., ratio > 85).
- For each hit, aggregate candidate `AliasRecord`s and group by entity; compute simple scores (frequency × fuzzy score).
- For longer memes/phrases, also do substring search across the `notes` fields.
- Return top K (say 3–5) `ContextSnippet`s, each with:
  - Short summary.
  - Canonical Chinese rendering.
  - Where it came from.

This keeps dependencies light (pure Python + one fuzzy matching lib).

### Injecting context into prompts

- Template pattern:

> System:  
> You translate Korean idol-fan chat into natural Traditional Chinese for Taiwanese and Hong Kong K‑pop fans. Use casual fandom tone, not formal news. If context is provided, use it only when clearly relevant.

> User:  
> Context (if any):  
> - 곰젤리: 설윤's nickname; translate as 熊仔軟糖 when clearly used as nickname.  
> - [another snippet]

> Chat:  
> [Brief reply context transcript]  
> Idol: {text_ko}

- Always:
  - Limit context to short bullet points (< 50–80 tokens).
  - Clearly label them as “context hints” so model doesn’t hallucinate beyond them.

### Preventing context pollution

- In system prompt, explicitly instruct:

  - “If the context hints contradict the actual chat text, trust the chat text.”
  - “Do not invent extra details from context; only use it to disambiguate names and memes.”

- In evaluation, watch for:
  - Over-literal reuse of notes text; adjust prompt if you see that.
- Keep context retrieval conservative:
  - Require reasonably high relevance score.
  - Avoid injecting low-confidence matches.

***

## 5. Routing and fallback design

The first live cascade should be validation-only. See `docs/llm-cascade-live-fallback.md` for the implementation plan.

### Detecting hard cases

Feature heuristics (pure code):

- Very short & ambiguous:
  - Length < 3 and not clearly a standard expression.
- Emoji-heavy:
  - More than, say, 70% of characters are emoji / symbols.
- High OOV / alias hits:
  - Contains tokens that didn’t resolve cleanly in alias index but look like names.
- Reply complexity:
  - Strong dependency on previous message (e.g., reply to another Korean message that itself was tough or previously corrected).
- History:
  - Previous translation attempts for same `message_id` failed validation.
  - Message has a correction record from users.

Collect these as flags and log them.

Do not use these hard-case flags for initial live routing. Add them only after durable logs and evaluation results show that the flags correlate with bad Tier A translations.

### Routing Tier A vs Tier B

- Tier A (“cheap”):
  - Default for everything.
  - Configured by `OPENROUTER_MODEL`.
- Tier B (“stronger”):
  - Optional.
  - Configured by `OPENROUTER_TIER_B_MODEL`.
  - Unset or blank means no Tier B fallback.
  - First trigger: Tier A fails deterministic output validation.
- `RouteDecision.reasons`:
  - Example:
    - `["tier_a_validation_failed:no_cjk", "tier_b_fallback"]`.

Validation rules for the initial cascade:

- Empty or whitespace-only output fails.
- Output identical to source text after trimming fails.
- For `Traditional Chinese`, output with no CJK characters fails.
- Emoji-only or symbol-only source messages skip CJK validation.

If Tier B also fails validation, release the dedupe claim and raise an error so a later retry can process the message.

V2 validation should remain deterministic and heuristic:

- Script mix: fail or flag mostly-Hangul output for Traditional Chinese.
- Length ratio: fail extreme source/output ratios, with emoji-heavy exemptions.
- Boilerplate/refusal detection: fail apology, refusal, or `as an AI` style output.
- Prompt leakage: fail labels, JSON fragments, markdown fences, or prompt text.
- Preservation checks: flag lost URLs, @mentions, hashtags, or emoji.
- Traditional Chinese preference: flag common Simplified-only characters when a Traditional equivalent is expected.

Only add a small validator model in V3, and only for borderline cases where deterministic signals disagree or are uncertain. The validator should return strict JSON with validity, reason, and severity, and it should never rewrite the translation.

### Logging routing reasons

- Persist the `reasons` list with each translation.
- This gives you:
  - Quick filters (“show all Tier B uses and why”).
  - Data to simplify/adjust heuristics later.

### Avoiding premature routing complexity

Early stage:

- Start with:
  - “Always Tier A” + optional fallback to Tier B only when Tier A fails validation.
- Once you have logs and corrections, analyze:
  - Where Tier A struggled.
  - Which heuristics correlate with bad translations.
- Only then formalize more detailed routing rules.

***

## 6. Correction loop

### Telegram command design

- Two patterns:
  - Users reply to the bot’s translation with:

    - `#fix <better translation>`
    - Bot can read the replied-to message’s `message_id`.
  - Or explicit:

    - `/fix <message_id> <better translation>`

- Bot handler:
  - Resolves `message_id` in your DB.
  - Writes a `Correction` record.

Example schema:

```python
class Correction(BaseModel):
    id: str
    message_id: str
    original_text_ko: str
    original_translation_zh: str
    corrected_translation_zh: str
    user_id: str
    created_at: datetime
    reason: str | None = None  # optional: free text or tags
```

### Linking corrections to translations

- Your translation log table should have a primary key (e.g., `translation_id`).
- Store `translation_id` in `Correction` as well.
- When fetching a translation, you can attach latest correction if needed to show “updated translation”.

### Promoting corrections into glossary/evals

Offline scripts:

- `scripts/promote_corrections.py`:
  - Scan corrections grouped by:
    - Same Korean phrase + similar contexts.
  - Identify repeated patterns:
    - “Model keeps translating X like Y but users want Z.”
  - Present them (CLI or simple admin page) for **manual approval**:
    - Option A: Add as new `GlossaryEntry` in a markdown file.
    - Option B: Add to `eval/kpop_dev.jsonl` as a golden example.

This ensures you don’t treat every one-off preference as ground truth.

### Avoid blindly training prompts on one-offs

- Only auto-promote to glossary when:
  - Manual approval is given; or
  - Correction appears multiple times across users/sessions.
- In the prompt:
  - Prefer to mention “fans usually prefer X translation for Y in this fandom” only when there’s consensus.

***

## 7. Durable logging and observability

### Storage options for Render + FastAPI

- Primary:
  - Managed PostgreSQL on Render (or Supabase/Neon) for durability.
- Secondary:
  - JSONL log files (for local dev) rotated periodically.
- Redis:
  - For dedupe, ephemeral state only.

You don’t need a full observability SaaS unless you scale; JSON logs + Postgres will go far.

### What to log per translation

Into DB table `translations` and JSON logs:

- Request:
  - `message_id`, `artist_id`, `room_id`, `speaker_role`.
  - Raw Korean text (optionally truncated for privacy).
  - Reply context (truncated).
- Processing:
  - `route.tier`, `route.model_name`, `route.prompt_version`.
  - `context_snippets` IDs and titles.
  - Routing reasons.
- Output:
  - Final translated text.
  - Validation flags (pass/fail, reasons).
- Metrics:
  - Latency (ms).
  - Token usage and approximate cost (if provided by OpenRouter).
  - Error information (if any).

### Redaction / privacy

- Fandom chat is relatively low-risk, but you can still:
  - Strip/obfuscate:
    - Phone numbers, emails, URLs.
    - Obvious PII patterns via regex.
  - Allow a “debug mode” where full text is logged only for a short time or in dev environments.

### Inspecting recent translations & failures

- Local scripts:
  - `scripts/inspect_recent.py`:
    - Print last N translations filtered by artist/room/error.
  - `scripts/export_failures.py`:
    - Dump failed cases or low‑confidence outputs to JSON/CSV for manual review.
- Minimal admin UI (optional later):
  - Read-only HTML with pagination.
- If you want more advanced tracing later:
  - Tools like LangSmith and Langfuse can attach to any framework, giving trace views and eval hooks without forcing you into LangChain. [langfuse](https://langfuse.com/integrations/frameworks/pydantic-ai)

Logs should make it easy to:

- Debug:
  - “Why did this message go to Tier B and still fail?”
- Evaluate:
  - Build eval datasets from real traffic.
- Drive corrections:
  - Identify classes of issues by artist/room/phrase.

***

## 8. Optional research agent

### Is web research worth it?

- Only for **rare new terms**:
  - Newly debuted idols.
  - Fresh memes or hashtags.
- For generic slang, the base model + glossary will usually suffice.

### Safe research workflow

- A separate component, e.g., `ResearchAgent`:

  - Receives a `ResearchTask`:
    - Term(s) to investigate.
    - Context snippet.
  - Uses controlled tools:
    - Web search → fetch 1–3 pages → scrape short passages.
  - Summarizes into:
    - 2–3 candidate explanations.
    - A recommended Chinese rendering (if any).
    - Confidence level.

- Treat web content as untrusted:
  - Do not immediately inject into live translations.
  - Store as:
    - `kb/pending-research/*.md` with flags “needs review”.

### Caching research as markdown

- For each researched term:

```markdown
---
status: pending_review
term: 곰젤리어쩌구
source_urls:
  - ...
---

# Summary

- Likely meaning: ...
- Proposed zh-Hant translation: "..."

# Evidence

- ...
```

- After manual review:
  - Change `status: approved`.
  - Move/merge into canonical KB files.

### Why research shouldn’t run on every message

- Latency:
  - Web calls are far slower than a single LLM call.
- Cost:
  - Extra tokens and ops for little marginal gain on common chat messages.
- Risk:
  - Ingesting noisy internet content into live translations.

So: keep research as an **on-demand/offline tool**, triggered manually or by very specific heuristics (e.g., flagged terms + repeated failures).

***

## 9. Evaluation harness integrated with the app

### Reusing orchestration in offline eval

- Create an `EvalRunner` that calls `TranslationOrchestrator.translate` with:
  - `DeliveryClient` = no-op.
  - `Logger` that writes to local JSON for analysis.
- Dataset format: `eval/kpop_dev.jsonl`:

```jsonl
{"id":"ex1","text_ko":"곰젤리 사랑해","expected_zh":"熊仔軟糖我愛你"}
{"id":"ex2","text_ko":"ㅋㅋㅋㅋ","expected_zh":"哈哈哈哈"}
```

- CLI:

```bash
uv run python -m app.eval.run \
  --dataset eval/kpop_dev.jsonl \
  --model-tier A \
  --prompt-version v3
```

### Model/prompt bakeoffs

- Run the same dataset across:
  - Different models (Tier A candidate vs current).
  - Different prompt versions (`v3`, `v4-experiment`).
- Store results in `eval/results/*.jsonl`.
- You can integrate **promptfoo**:

  - It lets you define prompts, test cases, and expectations in YAML, compare models, and use LLM-as-judge. [github](https://github.com/promptfoo/promptfoo)
  - For your use case:
    - Use your FastAPI or a Python wrapper as the “model” target.
    - Define assertions like “semantic similarity above threshold to expected translation” plus LLM-graded adequacy/fluency.

### Regression testing before changes

- Maintain a **golden set**:
  - A subset of highly curated Bubble messages with agreed translations (including corrections).
- Before:
  - Changing prompt version.
  - Swapping Tier A model.
  - Adjusting routing.
- Run:

```bash
uv run pytest tests/test_regressions.py
```

Where tests call the eval harness and fail if:

- Overall score drops below threshold.
- Critical examples regress.

### Combining manual review and LLM-as-judge

- Manual:
  - Periodically sample:
    - Hard cases.
    - Newly routed Tier B outputs.
- LLM-as-judge:
  - For large datasets, LLM judge can rate translations on adequacy and naturalness (1–5).
  - Tools like promptfoo and LangSmith support LLM-based graders and dashboards for CI/CD. [langchain](https://www.langchain.com/langsmith-platform)
- Keep it simple:
  - Start with manual review + a few exact/substring/semantic metrics.
  - Add LLM-as-judge once you have a stable eval pipeline.

***

## 10. Implementation plan (Python/FastAPI with uv + pytest)

### Suggested file layout

```text
app/
  api/
    http.py               # FastAPI routes
  core/
    models.py             # Pydantic models
    orchestrator.py       # TranslationOrchestrator
    routing.py            # RoutingPolicy
    context.py            # GlossaryStore, ContextRetriever
    llm_clients.py        # OpenRouter clients
    logging_.py           # structured logging helpers
    corrections.py        # correction logic
  delivery/
    telegram_client.py
  infra/
    db.py                 # Postgres connection
    redis_client.py
    settings.py           # config via env
  eval/
    run.py                # eval harness
    bakeoff.py            # multi-model experiments
  scripts/
    build_alias_index.py
    promote_corrections.py
tests/
  test_orchestrator.py
  test_routing.py
  test_context.py
  test_regressions.py
kb/
  nmixx.md
  generic-kpop-memes.md
eval/
  kpop_dev.jsonl
  golden_regressions.jsonl
```

### Concrete class/function boundaries

- `TranslationOrchestrator` (core/orchestrator.py)
  - `translate(self, req: TranslationRequest) -> TranslationResult`
- `RoutingPolicy` (core/routing.py)
  - `decide_route(self, req, context, history) -> RouteDecision`
- `ContextRetriever` (core/context.py)
  - `get_snippets(self, req) -> list[ContextSnippet]`
- LLM clients (core/llm_clients.py)
  - `LLMClient.translate(self, prompt, model_name) -> str`
- `CorrectionService` (core/corrections.py)
  - `record_correction(self, correction: Correction)`
  - `get_corrections_for_message(self, message_id) -> list[Correction]`

### Example JSON/Pydantic schemas

You already saw request/response models above; you can mirror your existing API schema in a `LegacyTranslateResponse` model to keep the wire format stable.

### Example commands

Using `uv`:

- Run server:

```bash
uv run uvicorn app.api.http:app --reload
```

- Run one-off translation from CLI:

```bash
uv run python -m app.scripts.translate_once \
  --text "곰젤리 사랑해" \
  --artist-id "nmixx" \
  --room-id "123"
```

- Run bakeoff:

```bash
uv run python -m app.eval.bakeoff \
  --dataset eval/kpop_dev.jsonl \
  --configs configs/bakeoff.yaml
```

- Run regression tests:

```bash
uv run pytest
```

- Import corrections and rebuild glossary candidates:

```bash
uv run python -m app.scripts.promote_corrections
```

All of these commands should reuse the same orchestrator wiring, just with different dependencies (e.g., no Telegram in eval).

***

## 11. Framework comparisons for this project

### Custom Python orchestration

- Pros:
  - Maximum control, minimal dependencies.
  - Fits your very specific translation pipeline and future plans.
  - Easy to keep FastAPI‑ish style with Pydantic models.
- Cons:
  - You own all the glue code (but your use case is narrow, so this is fine).

**Recommendation:** This should be your primary approach.

### LangChain

- LangChain still helps with building LLM “chains”, but its older `AgentExecutor` pattern is deprecated in favor of `create_react_agent` and has a more complex agent API surface. [folio3](https://www.folio3.ai/blog/langchain-vs-langgraph-ai-agent-framework)
- Overkill for:
  - A single translation call + simple routing.
- You don’t need its tool-calling or retrieval abstractions here.

**Recommendation:** Not necessary; you’d be adding abstractions mostly to work around.

### LangGraph

- LangGraph is optimized for **stateful, cyclic agent workflows** with loops, retries, and durable state via “checkpointers,” and is positioned as the “production standard” for complex agents. [myengineeringpath](https://myengineeringpath.dev/tools/langchain-vs-langgraph/)
- Great when:
  - You need long-running, multi-step agents, human-in-the-loop approvals, etc.
- Your translation pipeline:
  - Mostly a straight, short pipeline; routing is simple; research is rare.

**Recommendation:** Overkill right now; maybe revisit if you later build a more complex multi-agent “fandom assistant”.

### OpenAI Agents SDK

- The updated Agents SDK includes sandboxed runtimes, sub-agents, and a “long-horizon harness” designed for enterprise-grade, long-running agents. [theaiinsider](https://theaiinsider.tech/2026/04/16/openai-expands-agents-sdk-with-sandbox-and-advanced-tooling-for-enterprise-ai-automation/)
- Strong fit when:
  - You’re all‑in on OpenAI models and want managed tooling, sandboxes, and multi‑agent flows.
- For you:
  - You’re on OpenRouter and likely mixing providers.
  - Your use case is not long-horizon or enterprise-compliance focused.

**Recommendation:** Interesting to watch, but not needed for a small, provider-agnostic translation backend.

### PydanticAI

- PydanticAI is a type-safe agent framework by the Pydantic creators, explicitly aiming to bring a FastAPI-like developer experience to GenAI apps and integrates with Pydantic’s Logfire tracing. [slashdot](https://slashdot.org/software/comparison/DSPy-vs-PydanticAI/)
- Good for:
  - Small agents where you want strong type checking of inputs/outputs and an opinionated pattern.
- For your harness:
  - Could be a good fit for an optional “research agent” or for LLM-as-judge eval flows.
  - Less necessary for the main translation call, which is already well-served by a single `LLMClient.translate`.

**Recommendation:** Nice-to-have later for specific flows; not mandatory for v1.

### DSPy

- DSPy focuses on declarative LM programs and **algorithmic prompt/weight optimization**, helping tune complex LLM pipelines and agents. [respan](https://respan.ai/market-map/compare/dspy-vs-pydantic-ai)
- Useful when:
  - You want automated prompt search or program-level optimization.
- For you:
  - Translating short chat messages is relatively constrained.
  - Manual prompt iteration plus promptfoo evals likely suffice.

**Recommendation:** Overkill for now; maybe consider later if you want automated prompt tuning.

### Haystack / LlamaIndex

- Both are RAG frameworks designed for document retrieval and synthesis.
- You only need:
  - Small markdown KB, lightweight alias search.
- You’d incur complexity around indices, stores, and retrievers you don’t need.

**Recommendation:** Not needed unless your KB explodes into large documents and you add long-form QA.

### Eval/observability tools

- **Promptfoo**:
  - Open-source CLI/CI tool for prompt & model evaluation with assertions, LLM-as-judge, and multi-model comparison. [pecollective](https://pecollective.com/tools/promptfoo/)
  - Works with any stack; straightforward to integrate.
  - Great for your offline regression/bakeoffs.
- **LangSmith**:
  - Framework-agnostic observability and evaluation for LLM apps and agents: traces, dashboards, online evals. [langchain](https://www.langchain.com/langsmith/observability)
  - Good if you want cloud dashboards and deep tracing later.
- **Braintrust**:
  - Full AI observability/eval platform; more enterprise-focused and recently had to ask customers to rotate API keys after a cloud account incident. [braintrust](https://www.braintrust.dev)
  - Probably heavier than you need for a single translation bot.

**Recommendation:** Start with:
- Simple DB + JSON logs.
- Promptfoo for offline evals.
Add LangSmith or Langfuse later if you need richer tracing.

***

If you want, next step I can sketch a concrete `TranslationOrchestrator` implementation skeleton (with prompt template and a fake `LLMClient`) tailored to one of your current OpenRouter models, plus an example eval dataset layout you can drop into your repo.
