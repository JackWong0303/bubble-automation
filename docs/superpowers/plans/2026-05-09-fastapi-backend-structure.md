# FastAPI Backend Structure Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Split the FastAPI backend into API, core config, and service modules while preserving existing webhook behavior and replacing manual Telegram HTTP calls with `python-telegram-bot`.

**Architecture:** `src/main.py` remains the Uvicorn entrypoint and only creates/includes the FastAPI app. `src/api/` owns route handlers and request dependencies. `src/services/` owns Telegram delivery, OpenRouter translation, SQLite dedupe, and message formatting/parsing.

**Tech Stack:** Python 3.12, FastAPI, httpx for OpenRouter, python-telegram-bot for Telegram Bot API, pytest.

---

### Task 1: Pin New Module Boundaries With Tests

**Files:**
- Modify: `tests/test_main.py`

- [x] **Step 1: Update imports to target the new modules**

```python
from src import main
from src.api import routes
from src.core.config import DEFAULT_OPENROUTER_MODEL, Settings
from src.services import messages, openrouter, telegram
```

- [x] **Step 2: Patch route dependencies at their real import sites**

```python
monkeypatch.setattr(routes, "send_telegram_message", fake_send_telegram_message)
monkeypatch.setattr(routes, "translate_text", fake_translate_text)
```

- [x] **Step 3: Add a Telegram wrapper test**

```python
asyncio.run(telegram.send_telegram_message("hello", settings))
assert recorded["chat_id"] == "456"
assert recorded["disable_web_page_preview"] is True
```

- [x] **Step 4: Run tests to verify they fail before implementation**

Run: `.venv/bin/pytest tests/test_main.py -q`
Expected: FAIL with imports missing for `src.api`, `src.core`, or `src.services`.

### Task 2: Create Focused Modules

**Files:**
- Create: `src/api/__init__.py`
- Create: `src/api/routes.py`
- Create: `src/core/__init__.py`
- Create: `src/core/config.py`
- Create: `src/services/__init__.py`
- Create: `src/services/dedup.py`
- Create: `src/services/messages.py`
- Create: `src/services/openrouter.py`
- Create: `src/services/telegram.py`
- Modify: `src/main.py`

- [x] **Step 1: Move environment configuration to `src/core/config.py`**
- [x] **Step 2: Move message parsing, formatting, truncation, and message ID helpers to `src/services/messages.py`**
- [x] **Step 3: Move SQLite claim/release/sent functions to `src/services/dedup.py`**
- [x] **Step 4: Move OpenRouter translation to `src/services/openrouter.py`**
- [x] **Step 5: Move route handlers to `src/api/routes.py`**
- [x] **Step 6: Reduce `src/main.py` to app creation and compatibility exports**

### Task 3: Replace Manual Telegram HTTP

**Files:**
- Modify: `pyproject.toml`
- Modify: `src/services/telegram.py`
- Modify: `tests/test_main.py`

- [x] **Step 1: Add dependency**

```toml
"python-telegram-bot>=22,<23",
```

- [x] **Step 2: Implement Telegram delivery with `telegram.Bot.send_message`**

```python
async with Bot(settings.telegram_bot_token) as bot:
    await bot.send_message(
        chat_id=settings.telegram_chat_id,
        text=message,
        disable_web_page_preview=True,
        read_timeout=TELEGRAM_TIMEOUT_SECONDS,
        write_timeout=TELEGRAM_TIMEOUT_SECONDS,
        connect_timeout=TELEGRAM_TIMEOUT_SECONDS,
        pool_timeout=TELEGRAM_TIMEOUT_SECONDS,
    )
```

- [x] **Step 3: Convert `TelegramError` into FastAPI `HTTPException(status_code=502)`**

### Task 4: Verify And Update Documentation

**Files:**
- Modify: `README.md`
- Modify: `docs/current-architecture.md`

- [x] **Step 1: Update architecture docs to point to `src/main.py`, `src/api/routes.py`, and `src/services/*`**
- [x] **Step 2: Run focused tests**

Run: `.venv/bin/pytest tests/test_main.py -q`
Expected: PASS

- [x] **Step 3: Run full tests**

Run: `.venv/bin/pytest -q`
Expected: PASS
