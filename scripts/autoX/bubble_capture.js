auto.waitFor();
console.show();

const CONFIG = {
  backendUrl: "https://bubble-automation.onrender.com/bubble-message",
  webhookSecret: "8R1X1ayhInmp0efoYTWwnjCA3pdyCiLYloLA5B0lGQs",
  bubblePackage: "com.dearu.bubble.jyp",
  artist: "sullyoon",
  room: "설유니",
  speakerNames: ["설유니"],
  pollMs: 30000,
  launchBubble: false,
  debug: true
};

const store = storages.create("bubble_translation_capture");

function main() {
  logInfo("Bubble capture started");

  while (true) {
    try {
      if (CONFIG.launchBubble) {
        app.launchPackage(CONFIG.bubblePackage);
        sleep(5000);
      }

      const messages = collectMessagesFromScreen();
      logInfo("candidate messages=" + messages.length);

      for (let i = 0; i < messages.length; i++) {
        postIfNew(messages[i]);
      }
    } catch (error) {
      console.error("capture loop failed: " + error);
    }

    sleep(CONFIG.pollMs);
  }
}

function collectMessagesFromScreen() {
  const texts = collectVisibleTexts();
  const messages = [];

  for (let i = 0; i < texts.length; i++) {
    if (!isSpeakerName(texts[i])) continue;

    const messageText = texts[i + 1];
    const timeText = texts[i + 2];

    if (!isMessageCandidate(messageText)) continue;
    if (timeText && !isTimeText(timeText) && CONFIG.debug) {
      console.log("speaker followed by non-time third node: " + timeText);
    }

    messages.push({
      source: "autox",
      artist: CONFIG.artist,
      room: CONFIG.room,
      speaker: texts[i],
      text: messageText,
      captured_at: Date.now()
    });
  }

  return messages;
}

function collectVisibleTexts() {
  const nodes = textMatches(/.+/).find();
  const texts = [];

  for (let i = 0; i < nodes.length; i++) {
    const value = normalizeText(nodes[i].text());
    if (value) texts.push(value);
  }

  if (CONFIG.debug) {
    console.log("visible text nodes=" + texts.length);
    for (let i = 0; i < Math.min(texts.length, 80); i++) {
      console.log(i + ": " + texts[i]);
    }
  }

  return texts;
}

function postIfNew(message) {
  const messageId = sha256([message.artist, message.room, message.speaker, message.text].join("|"));
  if (store.get(messageId)) {
    if (CONFIG.debug) console.log("skip duplicate: " + message.text);
    return;
  }

  const payload = {
    source: message.source,
    artist: message.artist,
    room: message.room,
    speaker: message.speaker,
    message_id: messageId,
    text: message.text,
    captured_at: message.captured_at
  };

  const response = http.postJson(CONFIG.backendUrl, payload, {
    headers: {
      "X-Webhook-Secret": CONFIG.webhookSecret
    }
  });

  const statusCode = response.statusCode;
  const body = response.body ? response.body.string() : "";
  console.log("POST " + statusCode + " " + body);

  if (statusCode >= 200 && statusCode < 300) {
    store.put(messageId, true);
    store.put("last_sent_at", Date.now());
    store.put("last_sent_text", message.text);
  }
}

function isSpeakerName(text) {
  for (let i = 0; i < CONFIG.speakerNames.length; i++) {
    if (text === normalizeText(CONFIG.speakerNames[i])) return true;
  }
  return false;
}

function isMessageCandidate(text) {
  if (!text) return false;
  if (isTimeText(text)) return false;
  if (isDateText(text)) return false;
  if (isUiChrome(text)) return false;
  return hasKorean(text);
}

function isTimeText(text) {
  return /^\d{1,2}:\d{2}$/.test(text);
}

function isDateText(text) {
  return /^\d{4}年\d{1,2}月\d{1,2}日/.test(text) || /^\d{4}[.-]\d{1,2}[.-]\d{1,2}/.test(text);
}

function isUiChrome(text) {
  return text === "+" || /^\d+$/.test(text) || text === CONFIG.room;
}

function hasKorean(text) {
  return /[ㄱ-ㅎㅏ-ㅣ가-힣]/.test(text);
}

function normalizeText(text) {
  if (text === null || text === undefined) return "";
  return String(text).replace(/\s+/g, " ").trim();
}

function sha256(input) {
  const digest = java.security.MessageDigest.getInstance("SHA-256");
  const bytes = new java.lang.String(input).getBytes("UTF-8");
  const hash = digest.digest(bytes);
  let output = "";

  for (let i = 0; i < hash.length; i++) {
    let value = hash[i];
    if (value < 0) value += 256;
    let hex = value.toString(16);
    if (hex.length === 1) hex = "0" + hex;
    output += hex;
  }

  return output;
}

function logInfo(message) {
  console.log(new Date().toISOString() + " " + message);
}

main();
