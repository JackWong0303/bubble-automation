# Bubble Translation Bot Implementation Plan

> Status: Superseded. The current working architecture is AutoX.js accessibility capture on Android plus a Render FastAPI backend. See [docs/current-architecture.md](../../current-architecture.md). This file is kept as historical context for the earlier private API polling plan.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a Python bot that polls the JYP Bubble API for NMIXX messages, translates them from Korean to English via the Claude API, and delivers translations to a personal Telegram bot.

**Architecture:** A single Python process with four components wired together: Bubble API client (stub until API is reverse-engineered) → SQLite for dedup/storage → Claude API for translation → Telegram Bot API for delivery. A polling loop ties it all together.

**Tech Stack:** Python 3.12+, httpx, anthropic SDK, pyyaml, sqlite3 (stdlib), pytest

---

## File Structure

```
bubble-automation/
├── src/
│   ├── __init__.py
│   ├── config.py          # YAML config loading
│   ├── db.py              # SQLite operations
│   ├── translator.py      # Claude API translation
│   ├── telegram.py        # Telegram bot delivery
│   ├── bubble_client.py   # BubbleClient protocol + stub
│   ├── poller.py          # Polling loop orchestration
│   └── main.py            # Entry point
├── tests/
│   ├── __init__.py
│   ├── test_config.py
│   ├── test_db.py
│   ├── test_translator.py
│   ├── test_telegram.py
│   └── test_poller.py
├── discovery/
│   └── README.md          # API discovery guide
├── config.example.yaml
├── .gitignore
└── requirements.txt
```

---

### Task 1: Project Scaffolding & Config

**Files:**
- Create: `requirements.txt`
- Create: `.gitignore`
- Create: `config.example.yaml`
- Create: `src/__init__.py`
- Create: `src/config.py`
- Create: `tests/__init__.py`
- Create: `tests/test_config.py`

- [ ] **Step 1: Create project files**

`requirements.txt`:
```
httpx>=0.27,<1
anthropic>=0.40,<1
pyyaml>=6,<7
pytest>=8,<9
```

`.gitignore`:
```
__pycache__/
*.pyc
.pytest_cache/
config.yaml
messages.db
.venv/
```

`config.example.yaml`:
```yaml
bubble:
  base_url: ""
  auth_token: ""

anthropic:
  api_key: ""
  model: "claude-haiku-4-5-20251001"

telegram:
  bot_token: ""
  chat_id: ""

polling:
  interval_seconds: 60

members:
  - haewon
  - minju
  - lily
  - sullyoon
  - bae
  - kyujin
```

`src/__init__.py`: empty file

`tests/__init__.py`: empty file

- [ ] **Step 2: Install dependencies**

Run: `python3 -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt`

- [ ] **Step 3: Write failing test for config loading**

`tests/test_config.py`:
```python
import tempfile
import pytest
from src.config import load_config


def test_load_config():
    content = """
bubble:
  base_url: "https://example.com"
  auth_token: "test-token"
anthropic:
  api_key: "test-key"
  model: "claude-haiku-4-5-20251001"
telegram:
  bot_token: "123:ABC"
  chat_id: "456"
polling:
  interval_seconds: 30
members:
  - haewon
  - lily
"""
    with tempfile.NamedTemporaryFile(mode="w", suffix=".yaml", delete=False) as f:
        f.write(content)
        f.flush()
        config = load_config(f.name)

    assert config["bubble"]["base_url"] == "https://example.com"
    assert config["anthropic"]["api_key"] == "test-key"
    assert config["telegram"]["bot_token"] == "123:ABC"
    assert config["polling"]["interval_seconds"] == 30
    assert config["members"] == ["haewon", "lily"]


def test_load_config_missing_file():
    with pytest.raises(FileNotFoundError):
        load_config("nonexistent.yaml")
```

- [ ] **Step 4: Run test to verify it fails**

Run: `python3 -m pytest tests/test_config.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'src.config'`

- [ ] **Step 5: Implement config loading**

`src/config.py`:
```python
import yaml


def load_config(path: str = "config.yaml") -> dict:
    with open(path) as f:
        return yaml.safe_load(f)
```

- [ ] **Step 6: Run test to verify it passes**

Run: `python3 -m pytest tests/test_config.py -v`
Expected: 2 passed

- [ ] **Step 7: Commit**

```bash
git add requirements.txt .gitignore config.example.yaml src/__init__.py src/config.py tests/__init__.py tests/test_config.py
git commit -m "feat: project scaffolding and config loading"
```

---

### Task 2: SQLite Database Layer

**Files:**
- Create: `src/db.py`
- Create: `tests/test_db.py`

- [ ] **Step 1: Write failing tests**

`tests/test_db.py`:
```python
import pytest
from src.db import MessageDB


@pytest.fixture
def db():
    database = MessageDB(":memory:")
    yield database
    database.close()


def test_message_exists_returns_false_for_new(db):
    assert db.message_exists("msg-1") is False


def test_insert_and_exists(db):
    db.insert_message(
        bubble_message_id="msg-1",
        member_name="haewon",
        original_text="안녕하세요",
        translated_text="Hello",
        bubble_timestamp="2026-05-01T12:00:00",
    )
    assert db.message_exists("msg-1") is True


def test_duplicate_insert_raises(db):
    db.insert_message(
        bubble_message_id="msg-1",
        member_name="haewon",
        original_text="안녕하세요",
        translated_text="Hello",
        bubble_timestamp="2026-05-01T12:00:00",
    )
    with pytest.raises(Exception):
        db.insert_message(
            bubble_message_id="msg-1",
            member_name="haewon",
            original_text="안녕하세요",
            translated_text="Hello",
            bubble_timestamp="2026-05-01T12:00:00",
        )


def test_get_recent_messages(db):
    db.insert_message("msg-1", "haewon", "첫번째", "First", "2026-05-01T12:00:00")
    db.insert_message("msg-2", "lily", "두번째", "Second", "2026-05-01T12:01:00")

    messages = db.get_recent_messages(limit=10)
    assert len(messages) == 2
    assert messages[0]["member_name"] == "lily"
    assert messages[1]["member_name"] == "haewon"


def test_get_recent_messages_respects_limit(db):
    for i in range(5):
        db.insert_message(
            f"msg-{i}", "haewon", f"msg {i}", f"msg {i}", f"2026-05-01T12:0{i}:00"
        )

    messages = db.get_recent_messages(limit=3)
    assert len(messages) == 3
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python3 -m pytest tests/test_db.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'src.db'`

- [ ] **Step 3: Implement db.py**

`src/db.py`:
```python
import sqlite3


class MessageDB:
    def __init__(self, db_path: str = "messages.db"):
        self.conn = sqlite3.connect(db_path)
        self.conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self):
        self.conn.execute(
            """
            CREATE TABLE IF NOT EXISTS messages (
                bubble_message_id TEXT PRIMARY KEY,
                member_name TEXT NOT NULL,
                original_text TEXT,
                translated_text TEXT,
                bubble_timestamp TEXT,
                has_media INTEGER DEFAULT 0,
                created_at TEXT DEFAULT (datetime('now'))
            )
            """
        )
        self.conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_bubble_timestamp
            ON messages(bubble_timestamp)
            """
        )
        self.conn.commit()

    def message_exists(self, bubble_message_id: str) -> bool:
        cur = self.conn.execute(
            "SELECT 1 FROM messages WHERE bubble_message_id = ?",
            (bubble_message_id,),
        )
        return cur.fetchone() is not None

    def insert_message(
        self,
        bubble_message_id: str,
        member_name: str,
        original_text: str,
        translated_text: str,
        bubble_timestamp: str,
        has_media: bool = False,
    ):
        self.conn.execute(
            """INSERT INTO messages
            (bubble_message_id, member_name, original_text, translated_text,
             bubble_timestamp, has_media)
            VALUES (?, ?, ?, ?, ?, ?)""",
            (
                bubble_message_id,
                member_name,
                original_text,
                translated_text,
                bubble_timestamp,
                int(has_media),
            ),
        )
        self.conn.commit()

    def get_recent_messages(self, limit: int = 50) -> list[dict]:
        cur = self.conn.execute(
            "SELECT * FROM messages ORDER BY bubble_timestamp DESC LIMIT ?",
            (limit,),
        )
        return [dict(row) for row in cur.fetchall()]

    def close(self):
        self.conn.close()
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python3 -m pytest tests/test_db.py -v`
Expected: 5 passed

- [ ] **Step 5: Commit**

```bash
git add src/db.py tests/test_db.py
git commit -m "feat: SQLite database layer for message storage and dedup"
```

---

### Task 3: Translation Engine

**Files:**
- Create: `src/translator.py`
- Create: `tests/test_translator.py`

- [ ] **Step 1: Write failing tests**

`tests/test_translator.py`:
```python
from unittest.mock import MagicMock, patch
from src.translator import Translator


def test_translate_returns_translated_text():
    mock_response = MagicMock()
    mock_response.content = [MagicMock(text="Hello everyone!")]

    with patch("src.translator.anthropic.Anthropic") as mock_anthropic:
        mock_client = MagicMock()
        mock_client.messages.create.return_value = mock_response
        mock_anthropic.return_value = mock_client

        translator = Translator(api_key="test-key")
        result = translator.translate("안녕하세요 여러분!", "Haewon")

    assert result == "Hello everyone!"
    mock_client.messages.create.assert_called_once()
    call_kwargs = mock_client.messages.create.call_args.kwargs
    assert "Haewon" in call_kwargs["messages"][0]["content"]


def test_translate_empty_text_returns_empty():
    with patch("src.translator.anthropic.Anthropic"):
        translator = Translator(api_key="test-key")
        result = translator.translate("", "Haewon")
    assert result == ""


def test_translate_whitespace_only_returns_original():
    with patch("src.translator.anthropic.Anthropic"):
        translator = Translator(api_key="test-key")
        result = translator.translate("   ", "Haewon")
    assert result == "   "
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python3 -m pytest tests/test_translator.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'src.translator'`

- [ ] **Step 3: Implement translator.py**

`src/translator.py`:
```python
import anthropic


class Translator:
    SYSTEM_PROMPT = (
        "You are translating messages from a K-pop idol to a fan. "
        "Preserve tone, humor, and intent. "
        "Translate Korean internet slang naturally. "
        "Output only the English translation, nothing else."
    )

    def __init__(self, api_key: str, model: str = "claude-haiku-4-5-20251001"):
        self.client = anthropic.Anthropic(api_key=api_key)
        self.model = model

    def translate(self, text: str, member_name: str) -> str:
        if not text or not text.strip():
            return text or ""

        response = self.client.messages.create(
            model=self.model,
            max_tokens=1024,
            system=self.SYSTEM_PROMPT,
            messages=[
                {"role": "user", "content": f"[Message from {member_name}]\n{text}"}
            ],
        )
        return response.content[0].text
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python3 -m pytest tests/test_translator.py -v`
Expected: 3 passed

- [ ] **Step 5: Commit**

```bash
git add src/translator.py tests/test_translator.py
git commit -m "feat: Claude API translation engine for Korean to English"
```

---

### Task 4: Telegram Delivery

**Files:**
- Create: `src/telegram.py`
- Create: `tests/test_telegram.py`

- [ ] **Step 1: Write failing tests**

`tests/test_telegram.py`:
```python
from unittest.mock import patch, MagicMock
from src.telegram import TelegramBot


def test_format_message():
    result = TelegramBot.format_message(
        member_name="Haewon",
        original_text="오늘 날씨 좋다",
        translated_text="The weather is nice today",
        timestamp="2026-05-01 12:00",
    )
    assert "<b>[Haewon]</b>" in result
    assert "오늘 날씨 좋다" in result
    assert "→ The weather is nice today" in result
    assert "2026-05-01 12:00" in result


def test_send_message():
    with patch("src.telegram.httpx.post") as mock_post:
        mock_response = MagicMock()
        mock_response.json.return_value = {"ok": True}
        mock_response.raise_for_status = MagicMock()
        mock_post.return_value = mock_response

        bot = TelegramBot(bot_token="123:ABC", chat_id="456")
        result = bot.send_message(
            member_name="Haewon",
            original_text="안녕",
            translated_text="Hello",
            timestamp="2026-05-01 12:00",
        )

    assert result == {"ok": True}
    mock_post.assert_called_once()
    call_args = mock_post.call_args
    assert call_args.kwargs["json"]["chat_id"] == "456"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python3 -m pytest tests/test_telegram.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'src.telegram'`

- [ ] **Step 3: Implement telegram.py**

`src/telegram.py`:
```python
import httpx


class TelegramBot:
    BASE_URL = "https://api.telegram.org/bot{token}"

    def __init__(self, bot_token: str, chat_id: str):
        self.bot_token = bot_token
        self.chat_id = chat_id
        self.base_url = self.BASE_URL.format(token=bot_token)

    def send_message(
        self,
        member_name: str,
        original_text: str,
        translated_text: str,
        timestamp: str,
    ) -> dict:
        text = self.format_message(member_name, original_text, translated_text, timestamp)
        response = httpx.post(
            f"{self.base_url}/sendMessage",
            json={"chat_id": self.chat_id, "text": text, "parse_mode": "HTML"},
        )
        response.raise_for_status()
        return response.json()

    @staticmethod
    def format_message(
        member_name: str,
        original_text: str,
        translated_text: str,
        timestamp: str,
    ) -> str:
        return (
            f"<b>[{member_name}]</b> {timestamp}\n\n"
            f"{original_text}\n\n"
            f"→ {translated_text}"
        )
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python3 -m pytest tests/test_telegram.py -v`
Expected: 2 passed

- [ ] **Step 5: Commit**

```bash
git add src/telegram.py tests/test_telegram.py
git commit -m "feat: Telegram bot delivery for translated messages"
```

---

### Task 5: Bubble Client & Poller

**Files:**
- Create: `src/bubble_client.py`
- Create: `src/poller.py`
- Create: `tests/test_poller.py`

- [ ] **Step 1: Create the Bubble client protocol and data model**

`src/bubble_client.py`:
```python
from typing import Protocol
from dataclasses import dataclass


@dataclass
class BubbleMessage:
    message_id: str
    member_name: str
    text: str
    timestamp: str
    has_media: bool


class BubbleClient(Protocol):
    def authenticate(self) -> None: ...
    def fetch_messages(self, member: str) -> list[BubbleMessage]: ...


class StubBubbleClient:
    """Placeholder until API is reverse-engineered."""

    def authenticate(self) -> None:
        pass

    def fetch_messages(self, member: str) -> list[BubbleMessage]:
        return []
```

- [ ] **Step 2: Write failing tests for poller**

`tests/test_poller.py`:
```python
from unittest.mock import MagicMock
from src.bubble_client import BubbleMessage
from src.poller import Poller
from src.db import MessageDB


def make_message(
    id="msg-1", member="haewon", text="안녕", timestamp="2026-05-01T12:00:00"
):
    return BubbleMessage(
        message_id=id,
        member_name=member,
        text=text,
        timestamp=timestamp,
        has_media=False,
    )


def test_poll_once_processes_new_messages():
    client = MagicMock()
    client.fetch_messages.return_value = [make_message()]

    db = MessageDB(":memory:")
    translator = MagicMock()
    translator.translate.return_value = "Hello"
    telegram = MagicMock()

    poller = Poller(
        client=client,
        db=db,
        translator=translator,
        telegram=telegram,
        members=["haewon"],
    )

    new = poller.poll_once()

    assert len(new) == 1
    translator.translate.assert_called_once_with("안녕", "haewon")
    telegram.send_message.assert_called_once()
    assert db.message_exists("msg-1")
    db.close()


def test_poll_once_skips_existing_messages():
    client = MagicMock()
    client.fetch_messages.return_value = [make_message()]

    db = MessageDB(":memory:")
    db.insert_message("msg-1", "haewon", "안녕", "Hello", "2026-05-01T12:00:00")

    translator = MagicMock()
    telegram = MagicMock()

    poller = Poller(
        client=client,
        db=db,
        translator=translator,
        telegram=telegram,
        members=["haewon"],
    )

    new = poller.poll_once()

    assert len(new) == 0
    translator.translate.assert_not_called()
    telegram.send_message.assert_not_called()
    db.close()


def test_poll_once_skips_translation_for_empty_text():
    msg = BubbleMessage(
        message_id="msg-2",
        member_name="lily",
        text="",
        timestamp="2026-05-01T12:00:00",
        has_media=True,
    )
    client = MagicMock()
    client.fetch_messages.return_value = [msg]

    db = MessageDB(":memory:")
    translator = MagicMock()
    telegram = MagicMock()

    poller = Poller(
        client=client,
        db=db,
        translator=translator,
        telegram=telegram,
        members=["lily"],
    )

    new = poller.poll_once()

    assert len(new) == 1
    translator.translate.assert_not_called()
    telegram.send_message.assert_called_once()
    db.close()


def test_poll_once_continues_on_member_error():
    client = MagicMock()
    client.fetch_messages.side_effect = [
        Exception("network error"),
        [make_message(id="msg-2", member="lily")],
    ]

    db = MessageDB(":memory:")
    translator = MagicMock()
    translator.translate.return_value = "Hello"
    telegram = MagicMock()

    poller = Poller(
        client=client,
        db=db,
        translator=translator,
        telegram=telegram,
        members=["haewon", "lily"],
    )

    new = poller.poll_once()

    assert len(new) == 1
    assert new[0].member_name == "lily"
    db.close()
```

- [ ] **Step 3: Run tests to verify they fail**

Run: `python3 -m pytest tests/test_poller.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'src.poller'`

- [ ] **Step 4: Implement poller.py**

`src/poller.py`:
```python
import time
import logging
from src.bubble_client import BubbleClient, BubbleMessage
from src.db import MessageDB
from src.translator import Translator
from src.telegram import TelegramBot

logger = logging.getLogger(__name__)


class Poller:
    def __init__(
        self,
        client: BubbleClient,
        db: MessageDB,
        translator: Translator,
        telegram: TelegramBot,
        members: list[str],
        interval: int = 60,
    ):
        self.client = client
        self.db = db
        self.translator = translator
        self.telegram = telegram
        self.members = members
        self.interval = interval

    def poll_once(self) -> list[BubbleMessage]:
        new_messages = []
        for member in self.members:
            try:
                messages = self.client.fetch_messages(member)
                for msg in messages:
                    if self.db.message_exists(msg.message_id):
                        continue
                    self._process_message(msg)
                    new_messages.append(msg)
            except Exception:
                logger.exception("Error polling %s", member)
        return new_messages

    def _process_message(self, msg: BubbleMessage):
        if msg.text and msg.text.strip():
            translated = self.translator.translate(msg.text, msg.member_name)
        else:
            translated = msg.text or ""

        self.db.insert_message(
            bubble_message_id=msg.message_id,
            member_name=msg.member_name,
            original_text=msg.text or "",
            translated_text=translated,
            bubble_timestamp=msg.timestamp,
            has_media=msg.has_media,
        )

        self.telegram.send_message(
            member_name=msg.member_name,
            original_text=msg.text or "",
            translated_text=translated,
            timestamp=msg.timestamp,
        )

    def run(self):
        logger.info("Starting poller...")
        self.client.authenticate()
        while True:
            try:
                new = self.poll_once()
                if new:
                    logger.info("Processed %d new messages", len(new))
            except Exception:
                logger.exception("Error in poll cycle")
            time.sleep(self.interval)
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `python3 -m pytest tests/test_poller.py -v`
Expected: 4 passed

- [ ] **Step 6: Commit**

```bash
git add src/bubble_client.py src/poller.py tests/test_poller.py
git commit -m "feat: Bubble client protocol and polling orchestration"
```

---

### Task 6: Main Entry Point

**Files:**
- Create: `src/main.py`

- [ ] **Step 1: Implement main.py**

`src/main.py`:
```python
import logging
from src.config import load_config
from src.db import MessageDB
from src.translator import Translator
from src.telegram import TelegramBot
from src.bubble_client import StubBubbleClient
from src.poller import Poller


def main():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(name)s %(levelname)s %(message)s",
    )

    config = load_config()

    db = MessageDB()
    translator = Translator(
        api_key=config["anthropic"]["api_key"],
        model=config["anthropic"]["model"],
    )
    telegram = TelegramBot(
        bot_token=config["telegram"]["bot_token"],
        chat_id=config["telegram"]["chat_id"],
    )
    client = StubBubbleClient()

    poller = Poller(
        client=client,
        db=db,
        translator=translator,
        telegram=telegram,
        members=config["members"],
        interval=config["polling"]["interval_seconds"],
    )

    try:
        poller.run()
    except KeyboardInterrupt:
        logging.info("Shutting down...")
    finally:
        db.close()


if __name__ == "__main__":
    main()
```

- [ ] **Step 2: Run full test suite**

Run: `python3 -m pytest -v`
Expected: all 14 tests pass

- [ ] **Step 3: Commit**

```bash
git add src/main.py
git commit -m "feat: main entry point wiring all components together"
```

---

### Task 7: API Discovery Guide

**Files:**
- Create: `discovery/README.md`

- [ ] **Step 1: Write the discovery guide**

`discovery/README.md`:
```markdown
# Bubble API Discovery Guide

Step-by-step guide for reverse-engineering the JYP Bubble app API using mitmproxy.

## Prerequisites

- macOS with Homebrew
- iPhone on the same Wi-Fi network as your Mac
- Bubble app installed with an active NMIXX subscription

## Step 1: Install mitmproxy

```bash
brew install mitmproxy
```

## Step 2: Start the proxy

```bash
mitmweb --listen-port 8080
```

This opens a web UI at http://localhost:8081 where you can inspect traffic.

## Step 3: Configure iPhone

1. Open Settings → Wi-Fi → tap the (i) on your connected network
2. Scroll to HTTP Proxy → Manual
3. Set Server to your Mac's local IP (find it with `ifconfig en0`)
4. Set Port to 8080

## Step 4: Install the CA certificate

1. On your iPhone, visit http://mitm.it
2. Download the iOS certificate
3. Go to Settings → General → VPN & Device Management → install the profile
4. Go to Settings → General → About → Certificate Trust Settings → enable the mitmproxy cert

## Step 5: Capture Bubble traffic

1. Open the Bubble app on your iPhone
2. Browse messages from different NMIXX members
3. Watch requests appear in the mitmweb UI

## Step 6: Document what you find

For each endpoint, record:
- Method and URL
- Request headers (especially auth headers)
- Request body (if any)
- Response body structure (JSON fields)

Key endpoints to find:
- **Auth/Login**: How does the app authenticate? Token-based? OAuth?
- **Message list**: How does it fetch messages for a member?
- **Message detail**: Is there a separate endpoint for full message content?

## If Certificate Pinning Blocks You

If the Bubble app refuses to connect through the proxy (shows network errors), it likely uses certificate pinning.

**Option A: Frida + objection (iOS, no jailbreak)**
```bash
pip install frida-tools objection
# Requires re-signing the app with your dev certificate via Xcode
objection patchipa --source Bubble.ipa --codesign-signature "Your Dev ID"
# Install patched app, then:
objection explore --startup-command "ios sslpinning disable"
```

**Option B: Android emulator (easier)**
```bash
# Install Android Studio, create an emulator
# Download Bubble APK
pip install apk-mitm
apk-mitm bubble.apk
# Install patched APK on emulator, configure proxy
```

## After Discovery

Update `src/bubble_client.py` — replace `StubBubbleClient` with a real implementation using the endpoints you found. The `BubbleClient` protocol defines the interface:

- `authenticate()`: Log in and store the session token
- `fetch_messages(member: str) -> list[BubbleMessage]`: Fetch recent messages for a member
```

- [ ] **Step 2: Commit**

```bash
git add discovery/README.md
git commit -m "docs: API discovery guide for reverse-engineering Bubble endpoints"
```
