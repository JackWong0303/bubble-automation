# Translation Engine Todo List

This checklist breaks the Perplexity research report into actionable work for the current Bubble translation backend.

## Phase 1: Stronger Baseline

- [x] Replace the current minimal translation prompt with a context-aware Korean idol chat translation prompt.
- [x] Preserve the current public `/bubble-message` API response shape.
- [x] Add a prompt version constant so future logs and evaluation results can identify which prompt produced a translation.
- [x] Disable OpenRouter reasoning tokens by default with `reasoning.effort = "none"` to avoid Qwen thinking-token cost spikes.
- [x] Add tests that verify the OpenRouter request includes the richer prompt, prompt version, target language, and reasoning suppression.

## Phase 2: Translation Logging

- [ ] Add durable translation logs with `message_id`, `artist`, `room`, `speaker`, `original_text`, `translated_text`, `model`, `prompt_version`, `created_at`, and error fields.
- [ ] Choose durable storage before implementation; Redis dedupe is not enough for long-term translation history.
- [ ] Add tests for successful translation logging, failed translation logging, and duplicate-message behavior.

## Phase 3: Bakeoff Dataset

- [ ] Define a private JSONL or CSV dataset format with `message_id`, `artist`, `room`, `speaker`, `korean_text`, `notes`, `tags`, and optional `gold_translation`.
- [ ] Seed 50-100 examples from real Bubble-style messages.
- [ ] Cover short fragments, slang, fandom terms, proper nouns, jokes, emotional messages, reply context, and emoji-heavy text.
- [ ] Add a script to run the same prompt across candidate OpenRouter models.

## Phase 4: Model Evaluation

- [ ] Evaluate `qwen/qwen3.5-flash-02-23`, `openai/gpt-4o-mini`, `anthropic/claude-3.5-haiku`, `google/gemini-2.5-flash`, and optionally `deepseek/deepseek-chat`.
- [ ] Score adequacy, Traditional Chinese fluency, tone/style, fandom correctness, and ambiguity robustness.
- [ ] Add optional LLM-as-judge scoring while keeping manual spot checks for slang, memes, and inside jokes.
- [ ] Pick a Tier B fallback model based on quality lift per cost.

## Phase 5: Local Glossary And Markdown KB

- [ ] Create a markdown knowledge base for members, songs, shows, memes, and nicknames.
- [ ] Add an alias index mapping Korean, English, romanized, and Chinese names to KB files.
- [ ] Implement simple keyword or BM25-style retrieval before considering embeddings.
- [ ] Inject only short matched snippets into translation prompts.
- [ ] Add tests proving glossary matches influence prompt context without changing output format.

## Phase 6: Fallback Routing

- [ ] Add hard-case detection for unknown terms, very short ambiguous text, heavy emoji, reply context, and prior bad-pattern tags.
- [ ] Route normal messages to Tier A Qwen.
- [ ] Route hard cases to the selected Tier B fallback.
- [ ] Log routing reason and selected model.
- [ ] Add tests for Tier A routing, Tier B routing, and fallback failure behavior.

## Phase 7: Correction Loop

- [ ] Define a manual correction format, likely a Telegram reply such as `#fix <message_id>: <better translation>`.
- [ ] Store corrections linked to original translation logs.
- [ ] Add a promote-to-glossary workflow for corrected names, memes, and recurring phrasing.
- [ ] Use corrections as gold examples in future bakeoffs.

## Phase 8: Optional Web Research

- [ ] Add an entity extraction prompt for unknown terms.
- [ ] Add a web query generation prompt.
- [ ] Integrate a search provider only after the local glossary proves useful.
- [ ] Summarize search results into short markdown notes.
- [ ] Treat web text as untrusted input and never paste raw pages directly into translation prompts.
- [ ] Cache research notes so web lookup is not run per message.

## Phase 9: Regression Testing

- [ ] Add a command that runs the evaluation set against the current prompt/model/routing setup.
- [ ] Compare new results against the previous accepted baseline.
- [ ] Track regressions by coverage tag.
- [ ] Require regression results before changing default model, prompt, retrieval, or routing.
