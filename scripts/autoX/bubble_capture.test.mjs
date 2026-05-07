import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import vm from "node:vm";

function loadCapture(overrides = {}) {
  const source = readCaptureSource().replace(/main\(\);\s*$/, "");
  const logs = [];
  const sandbox = {
    auto: { waitFor() {} },
    console: {
      show() {},
      log(message) {
        logs.push(String(message));
      },
      error(message) {
        logs.push(String(message));
      },
    },
    storages: {
      create() {
        return { get() {}, put() {} };
      },
    },
    engines: {
      myEngine() {
        return { id: 1 };
      },
      all() {
        return [];
      },
    },
    textMatches() {
      return { find: () => [] };
    },
    descMatches() {
      return { find: () => [] };
    },
    Date,
    ...overrides,
  };

  vm.createContext(sandbox);
  vm.runInContext(source, sandbox);
  return { sandbox, logs };
}

function readCaptureSource() {
  return readFileSync(new URL("./bubble_capture.js", import.meta.url), "utf8");
}

test("AutoX runtime script stays on ES5-compatible variable declarations", () => {
  assert.doesNotMatch(readCaptureSource(), /\b(?:const|let)\b/);
});

test("stopOtherEngines does not stop the current engine when AutoX returns boxed ids", () => {
  let currentStopped = 0;
  let oldStopped = 0;
  const currentId = { toString: () => "101" };

  loadCapture({
    engines: {
      myEngine() {
        return { id: currentId };
      },
      all() {
        return [
          {
            id: { toString: () => "101" },
            forceStop() {
              currentStopped += 1;
            },
          },
          {
            id: { toString: () => "202" },
            forceStop() {
              oldStopped += 1;
            },
          },
        ];
      },
    },
  });

  assert.equal(currentStopped, 0);
  assert.equal(oldStopped, 1);
});

test("collectMessagesFromScreen extracts each Korean message after display-name speaker nodes", () => {
  const visibleTexts = [
    "您上次讀到這裡。",
    "2026年5月7日星期四",
    "설유니 •.•",
    "굿모닝…",
    "07:29",
    "설유니 •.•",
    "점검 먼데ㅠㅜ!!!!",
    "07:29",
    "설유니 •.•",
    "진짜",
    "07:32",
    "설유니 •.•",
    "연락하려구 했는데",
    "07:32",
    "설유니 •.•",
    "갑자기 서비스일시점검안내",
    "07:32",
    "설유니 •.•",
    "화면 뜨길래",
    "07:32",
    "설유니 •.•",
    "응?????? 해써 ㅠ",
    "07:32",
    "설유니 •.•",
    "ㅋㅋㅋㅋ ㅠㅠ",
    "07:35",
    "설유니 •.•",
    "암튼",
    "07:35",
    "설유니 •.•",
    "+",
    "6",
  ];
  const { sandbox } = loadCapture();
  sandbox.collectVisibleTexts = () => visibleTexts;

  const messages = sandbox.collectMessagesFromScreen();

  assert.deepEqual(
    Array.from(messages, (message) => message.text),
    [
      "굿모닝…",
      "점검 먼데ㅠㅜ!!!!",
      "진짜",
      "연락하려구 했는데",
      "갑자기 서비스일시점검안내",
      "화면 뜨길래",
      "응?????? 해써 ㅠ",
      "ㅋㅋㅋㅋ ㅠㅠ",
      "암튼",
    ]
  );
});

test("reply segments include the replied-to text and artist reply in one message", () => {
  const visibleTexts = [
    "설유니 •.•",
    "ARTIST的回复",
    "먼지 알러지 정도 아닐까? 나도 청소할때만 가끔 재채기하고 눈 간지럽던데",
    "먼지알러지 진짜 최악이야",
    "20:02",
  ];
  const { sandbox } = loadCapture();
  sandbox.collectVisibleTexts = () => visibleTexts;

  const messages = sandbox.collectMessagesFromScreen();

  assert.deepEqual(Array.from(messages, (message) => message.text), [
    [
      "Replying to:",
      "먼지 알러지 정도 아닐까? 나도 청소할때만 가끔 재채기하고 눈 간지럽던데",
      "",
      "Artist:",
      "먼지알러지 진짜 최악이야",
    ].join("\n"),
  ]);
});
