auto.waitFor();
console.show();
stopOtherEngines();

var CONFIG = {
  backendUrl: "https://bubble-automation.onrender.com/bubble-message",
  webhookSecret: "__WEBHOOK_SECRET__",
  bubblePackage: "com.dearu.bubble.jyp",
  artist: "sullyoon",
  room: "설유니",
  speakerNames: ["설유니"],
  pollMs: 30000,
  launchBubble: false,
  debug: true
};

var store = storages.create("bubble_translation_capture");

function main() {
  if (!CONFIG.webhookSecret || CONFIG.webhookSecret.charAt(0) === "_") {
    throw new Error("Missing WEBHOOK_SECRET. Run: node scripts/autoX/build_bundle.mjs");
  }

  logInfo("Bubble capture started");

  while (true) {
    try {
      if (CONFIG.launchBubble) {
        app.launchPackage(CONFIG.bubblePackage);
        sleep(5000);
      }

      var messages = collectMessagesFromScreen();
      logInfo("candidate messages=" + messages.length);

      for (var i = 0; i < messages.length; i++) {
        postIfNew(messages[i]);
      }
    } catch (error) {
      console.error("capture loop failed: " + error);
    }

    sleep(CONFIG.pollMs);
  }
}

function stopOtherEngines() {
  var currentEngine = engines.myEngine();
  var currentEngineId = String(currentEngine.id);
  var allEngines = engines.all();

  for (var i = 0; i < allEngines.length; i++) {
    var engine = allEngines[i];
    var engineId = String(engine.id);
    if (engineId !== currentEngineId) {
      console.log("stopping old AutoX engine: " + engine.id);
      engine.forceStop();
    }
  }
}

function collectMessagesFromScreen() {
  var texts = collectVisibleTexts();
  var messages = [];

  for (var i = 0; i < texts.length; i++) {
    if (!isSpeakerName(texts[i])) continue;

    var segmentEnd = findSegmentEnd(texts, i + 1);
    var segment = texts.slice(i + 1, segmentEnd);
    var messageText = chooseMessageFromSegment(segment);

    if (!messageText) {
      if (CONFIG.debug) console.log("no message found after speaker at index " + i + ": " + texts[i]);
      continue;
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

function findSegmentEnd(texts, startIndex) {
  for (var i = startIndex; i < texts.length; i++) {
    if (isTimeText(texts[i])) return i;
    if (isSpeakerName(texts[i])) return i;
  }

  return texts.length;
}

function chooseMessageFromSegment(segment) {
  var candidates = [];
  var seenReplyMarker = false;

  for (var i = 0; i < segment.length; i++) {
    var text = segment[i];

    if (isReplyMarker(text)) {
      seenReplyMarker = true;
      continue;
    }

    if (!isMessageCandidate(text)) continue;
    candidates.push(text);
  }

  if (CONFIG.debug) {
    console.log("segment=" + JSON.stringify(segment));
    console.log("message candidates=" + JSON.stringify(candidates));
  }

  if (candidates.length === 0) return "";
  if (seenReplyMarker) return formatReplyMessage(candidates);
  return candidates[0];
}

function formatReplyMessage(candidates) {
  var artistMessage = candidates[candidates.length - 1];
  var repliedToMessages = candidates.slice(0, candidates.length - 1);

  if (repliedToMessages.length === 0) return artistMessage;

  return "Replying to:\n" + repliedToMessages.join("\n") + "\n\nArtist:\n" + artistMessage;
}

function collectVisibleTexts() {
  var texts = [];
  var textNodes = textMatches(/.+/).find();

  for (var i = 0; i < textNodes.length; i++) {
    addUniqueText(texts, normalizeText(textNodes[i].text()));
  }

  var descNodes = descMatches(/.+/).find();

  for (var i = 0; i < descNodes.length; i++) {
    addUniqueText(texts, normalizeText(descNodes[i].desc()));
  }

  if (CONFIG.debug) {
    console.log("visible text nodes=" + texts.length);
    for (var i = 0; i < Math.min(texts.length, 80); i++) {
      console.log(i + ": " + texts[i]);
    }
  }

  return texts;
}

function addUniqueText(texts, value) {
  if (!value) return;
  texts.push(value);
}

function postIfNew(message) {
  var messageId = sha256([message.artist, message.room, message.speaker, message.text].join("|"));
  if (store.get(messageId)) {
    if (CONFIG.debug) console.log("skip duplicate: " + message.text);
    return;
  }

  var payload = {
    source: message.source,
    artist: message.artist,
    room: message.room,
    speaker: message.speaker,
    message_id: messageId,
    text: message.text,
    captured_at: message.captured_at
  };

  var response = http.postJson(CONFIG.backendUrl, payload, {
    headers: {
      "X-Webhook-Secret": CONFIG.webhookSecret
    }
  });

  var statusCode = response.statusCode;
  var body = response.body ? response.body.string() : "";
  console.log("POST " + statusCode + " " + body);

  if (statusCode >= 200 && statusCode < 300) {
    store.put(messageId, true);
    store.put("last_sent_at", Date.now());
    store.put("last_sent_text", message.text);
  }
}

function isSpeakerName(text) {
  var normalized = normalizeText(text);

  for (var i = 0; i < CONFIG.speakerNames.length; i++) {
    var speakerName = normalizeText(CONFIG.speakerNames[i]);
    if (normalized === speakerName) return true;
    if (normalized.indexOf(speakerName) === 0 && normalized.length <= speakerName.length + 8) return true;
  }

  return false;
}

function isMessageCandidate(text) {
  if (!text) return false;
  if (isSpeakerName(text)) return false;
  if (isReplyMarker(text)) return false;
  if (isTimeText(text)) return false;
  if (isDateText(text)) return false;
  if (isUiChrome(text)) return false;
  if (isLikelyEnglishTranslation(text)) return false;
  return true;
}

function isReplyMarker(text) {
  return text === "ARTIST的回复" || text === "ARTIST的回覆" || text === "ARTIST reply";
}

function isTimeText(text) {
  return /^\d{1,2}:\d{2}$/.test(text);
}

function isDateText(text) {
  return /^\d{4}年\d{1,2}月\d{1,2}日/.test(text) || /^\d{4}[.-]\d{1,2}[.-]\d{1,2}/.test(text);
}

function isUiChrome(text) {
  return text === "+" || /^\d+$/.test(text) || text === CONFIG.room || text.indexOf("查看全部") !== -1;
}

function isLikelyEnglishTranslation(text) {
  if (hasKorean(text)) return false;

  var lettersOnly = text.replace(/[^A-Za-z]/g, "");
  if (!lettersOnly) return false;

  return lettersOnly.length >= Math.max(3, Math.floor(text.length * 0.4));
}

function hasKorean(text) {
  return /[ㄱ-ㅎㅏ-ㅣ가-힣]/.test(text);
}

function normalizeText(text) {
  if (text === null || text === undefined) return "";
  return String(text).replace(/\s+/g, " ").trim();
}

function sha256(input) {
  var digest = java.security.MessageDigest.getInstance("SHA-256");
  var bytes = new java.lang.String(input).getBytes("UTF-8");
  var hash = digest.digest(bytes);
  var output = "";

  for (var i = 0; i < hash.length; i++) {
    var value = hash[i];
    if (value < 0) value += 256;
    var hex = value.toString(16);
    if (hex.length === 1) hex = "0" + hex;
    output += hex;
  }

  return output;
}

function logInfo(message) {
  console.log(new Date().toISOString() + " " + message);
}

main();
