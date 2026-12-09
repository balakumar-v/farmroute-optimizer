import test from "node:test";
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";
import path from "node:path";

const here = path.dirname(fileURLToPath(import.meta.url));
const app = await readFile(path.join(here, "..", "app.js"), "utf8");
const sw = await readFile(path.join(here, "..", "sw.js"), "utf8");

test("offline farmers can open the chat entry point from their cached card", () => {
  assert.match(app, /const chatOk = \(\) => !!\(S\.token && S\.card && S\.view === "card"\)/);
  assert.match(app, /chat\(\) \{ hush\(\); if \(S\.online && !cn\(\)\.decided\)/);
});

test("offline submissions require a local read-back confirmation and preserve submission time", () => {
  assert.match(app, /C\.offlinePending \? .*offlineReview/s);
  assert.match(app, /submitted_at: Date\.now\(\) \/ 1000/);
  assert.match(app, /submitted_at: item\.submitted_at/);
});

test("transient synchronization failures stay queued for automatic retry", () => {
  assert.match(app, /item\.status = "queued"; item\.error = ""; transient = true/);
  assert.match(app, /scheduleOfflineRetry\(\)/);
});

test("offline interface labels exist for all supported farmer languages", () => {
  for (const locale of ["en", "te", "hi", "ta"]) {
    const start = app.indexOf(`${locale}: {`);
    const end = app.indexOf("\n}", start);
    assert.ok(start >= 0 && end > start);
    const dictionary = app.slice(start, end);
    for (const key of ["offlineReview", "offlineConfirm", "offlineQueued", "offlineWaiting", "offlineSynced", "offlineConflict"]) {
      assert.match(dictionary, new RegExp(`${key}:`));
    }
  }
});

test("service worker cache version was bumped for the changed app shell", () => {
  assert.match(sw, /farmroute-v18/);
});
