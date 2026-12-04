// Drives the real app.js in jsdom against a fake backend: the change-request chat, in every state it can be in.
// Run: cd farmer-app/tests && npm i && npm test
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { JSDOM } from "jsdom";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const html = readFileSync(join(root, "index.html"), "utf8");
const appJs = readFileSync(join(root, "app.js"), "utf8");

const CARD = { farmer_id: 7, status: "farmgate", crop: "tomato", qty_kg: 400, doorstep_per_kg: 14, break_even_per_kg: 16,
  changed: [], fpo_phone: "", phone: { registered: true, masked: "+91 *****1234" },
  consent: { version: "2026-12-v1", decided: true, ai: true, voice: true, action: "grant", at: 1760000000, needs_renewal: false },
  payout: { total_inr: 5600, lines: [{ key: "doorstep_value", value: 5600 }] } };
const CHANGES = [{ field: "qty_kg", label: "Quantity", from: "400 kg", to: "300 kg" }, { field: "ready_hr", label: "Ready time", from: "06:00", to: "08:30" }];

/** A phone with the app loaded and a farmer already logged in. `script` answers POST /farmer/chat in order. */
/** A stand-in for the browser's speech recogniser: the test plays the part of the phone's microphone. */
class FakeSR {
  constructor() { FakeSR.last = this; }
  start() { this.started = true; }
  stop() { this.stopped = true; }          // like the real thing: the words are kept, then onend fires (the test calls end())
  abort() { this.aborted = true; }
  say(...parts) { this.onresult({ results: parts.map((t) => [{ transcript: t }]) }); }
  end() { this.onend(); }
  fail(code) { this.onerror({ error: code }); this.onend(); }
}

async function boot({ chat = [], requests = [], confirmStatus = 200, confirmBody = null, speech = false, card = CARD, consent = undefined, consentStatus = 200 } = {}) {
  card = structuredClone(card);                       // the fake backend edits card.consent: never share it between tests
  if (consent !== undefined) card.consent = consent;  // consent: null = a card from before consent existed
  if (consent === null) delete card.consent;
  const calls = [];
  const dom = new JSDOM(html, { url: "http://localhost/", pretendToBeVisual: true, runScripts: "outside-only" });
  const w = dom.window;
  w.localStorage.token = "tok"; w.localStorage.card = JSON.stringify(card); w.localStorage.cardAt = String(Date.now());
  w.matchMedia = () => ({ matches: false });
  if (speech) w.webkitSpeechRecognition = FakeSR;
  const queue = [...chat], state = { requests: [...requests], offline: false, consentStatus };
  const json = (status, body) => Promise.resolve({ ok: status < 400, status, json: async () => body });
  w.fetch = (url, o = {}) => {
    const path = url.replace(/^.*\/farmer/, "/farmer"), method = o.method || "GET";
    calls.push({ path, method, body: o.body ? JSON.parse(o.body) : undefined, auth: new w.Headers(o.headers).get("Authorization") });
    if (state.offline) return Promise.reject(new TypeError("offline"));
    if (path === "/farmer/me") return json(200, card);
    if (path === "/farmer/consent") {
      if (state.consentStatus && state.consentStatus !== 200) return json(state.consentStatus, { detail: "no" });
      if (method === "POST") { const b = JSON.parse(o.body); card.consent = { ...card.consent, version: b.version, decided: true, ai: b.ai, voice: b.ai && b.voice, action: b.ai ? "grant" : "decline", at: 1760000100 }; }
      if (method === "DELETE") card.consent = { ...card.consent, decided: true, ai: false, voice: false, action: "withdraw", at: 1760000200 };
      return json(200, card.consent);
    }
    if (path === "/farmer/requests" && method === "GET") return json(200, { requests: state.requests });
    if (path === "/farmer/chat") { const r = queue.shift(); return json(r.http || 200, r.body || r); }
    if (/\/confirm$/.test(path)) return json(confirmStatus, confirmStatus === 200 ? { status: "pending" } : (confirmBody || { detail: "Your plan details changed since you asked.", code: "stale" }));
    if (/\/withdraw$/.test(path)) return json(200, { status: "withdrawn" });
    return json(404, {});
  };
  w.eval(readFileSync(join(root, "config.js"), "utf8"));
  w.eval(appJs);
  const $ = (s) => w.document.querySelector(s), $$ = (s) => [...w.document.querySelectorAll(s)];
  const settle = () => new Promise((r) => setTimeout(r, 25));
  const click = async (sel) => { $(sel).click(); await settle(); };
  const type = (sel, v) => { const el = $(sel); el.value = v; el.dispatchEvent(new w.Event("input", { bubbles: true })); };
  const pick = async (sel, v) => { const el = $(sel); el.value = v; el.dispatchEvent(new w.Event("change", { bubbles: true })); await settle(); };
  const text = () => w.document.body.textContent.replace(/\s+/g, " ");
  await settle();
  return { w, calls, state, $, $$, settle, click, type, pick, text, rec: () => FakeSR.last };
}
const posts = (a, path) => a.calls.filter((c) => c.method === "POST" && c.path.includes(path));

test("the chat button shows on the card, opens the chat, and hides itself there", async () => {
  const a = await boot({ requests: [] });
  assert.equal(a.$("#fab").hidden, false);
  assert.match(a.$("#fab").getAttribute("aria-label"), /Ask for a change/);
  assert.ok(a.$("#fab svg"), "the button carries an icon");
  await a.click("#fab");
  assert.match(a.text(), /Ask for a change/);
  assert.ok(a.$("#cq"), "the message box is there");
  assert.equal(a.$("#fab").hidden, true);
  assert.ok(a.calls.some((c) => c.path === "/farmer/requests" && c.auth === "Bearer tok"));
});

test("a message becomes a confirm card with the numbers; Yes sends it; the request shows as waiting", async () => {
  const a = await boot({ chat: [{ status: "confirm", request_id: 41, changes: CHANGES }] });
  await a.click("#fab");
  a.type("#cq", "100 kg less and ready later");
  a.state.requests = [{ id: 41, status: "pending", changes: CHANGES, reason_code: null }];
  await a.click("[data-act=cSend]");
  assert.deepEqual(posts(a, "/farmer/chat")[0].body, { message: "100 kg less and ready later" });
  assert.match(a.text(), /This is what I understood/);
  assert.match(a.text(), /Quantity: 400 kg \u2192 300 kg/);
  assert.match(a.text(), /Ready time: 6:00 AM \u2192 8:30 AM/i);          // times shown the way the card shows them
  assert.ok(a.$("[data-act=cYes]") && a.$("[data-act=cNo]"));
  await a.click("[data-act=cYes]");
  assert.equal(posts(a, "/requests/41/confirm").length, 1);
  assert.match(a.text(), /Sent to your FPO/);
  assert.match(a.text(), /Your requests/);
  assert.match(a.text(), /Waiting for your FPO/);
  assert.ok(a.$("[data-act=cWd]"), "a waiting request can be cancelled");
  await a.click("[data-act=cWd]");
  assert.equal(posts(a, "/requests/41/withdraw").length, 1);
});

test("No discards the draft on the server and goes back to the message box", async () => {
  const a = await boot({ chat: [{ status: "confirm", request_id: 9, changes: CHANGES }] });
  await a.click("#fab"); a.type("#cq", "less"); await a.click("[data-act=cSend]");
  await a.click("[data-act=cNo]");
  assert.equal(posts(a, "/requests/9/withdraw").length, 1);
  assert.ok(a.$("#cq") && !a.$("[data-act=cYes]"));
});

test("a clarifying question is shown as plain text, never as HTML", async () => {
  const a = await boot({ chat: [{ status: "clarify", code: "llm", message: "How many kg? <img src=x onerror=alert(1)>" }] });
  await a.click("#fab"); a.type("#cq", "less"); await a.click("[data-act=cSend]");
  assert.match(a.text(), /How many kg\? <img src=x/);
  assert.equal(a.$$("img").length, 0);
  assert.match(a.text(), /less/, "the farmer's own message stays on screen");
});

test("a refusal is shown in the farmer's language, with the number filled in", async () => {
  const a = await boot({ chat: [{ status: "invalid", code: "qty_range", params: { max: 5000 }, message: "English fallback" }] });
  await a.click("#fab");
  await a.click("[data-lang=te]");
  a.type("#cq", "99999"); await a.click("[data-act=cSend]");
  assert.match(a.text(), /పరిమాణం 0 కంటే ఎక్కువ, గరిష్ఠంగా 5000 కిలోలు/);
  assert.doesNotMatch(a.text(), /English fallback/);
  await a.click("[data-lang=hi]");
  assert.match(a.text(), /अधिकतम 5000 किलो/, "switching language re-words messages already on screen");
});

test("when the language model is unavailable the form appears, and its values go as structured changes", async () => {
  const a = await boot({ chat: [{ status: "llm_unavailable", message: "x" }, { status: "confirm", request_id: 5, changes: CHANGES }, { status: "confirm", request_id: 6, changes: CHANGES }] });
  await a.click("#fab"); a.type("#cq", "hello"); await a.click("[data-act=cSend]");
  assert.match(a.text(), /Please use the form/);
  assert.ok(a.$("#cf") && a.$("#ch") && a.$("#cv"));
  assert.equal(a.$("#cv").type, "number");
  // "Remove 2 kg" -> shift -2
  await a.pick("#ch", "less"); a.type("#cv", "2"); await a.click("[data-act=cFormSend]");
  assert.deepEqual(posts(a, "/farmer/chat")[1].body, { structured: { changes: [{ field: "qty_kg", mode: "shift", value: -2 }] } });
  await a.click("[data-act=cNo]");
  // ready time "Set to" 06:30 -> set 6.5 (the box becomes a time box)
  assert.ok(a.$("#cf"), "still in the form after No: the language model is still off");
  await a.pick("#cf", "ready_hr"); await a.pick("#ch", "set");
  assert.equal(a.$("#cv").type, "time");
  a.type("#cv", "06:30"); await a.click("[data-act=cFormSend]");
  assert.deepEqual(posts(a, "/farmer/chat")[2].body, { structured: { changes: [{ field: "ready_hr", mode: "set", value: 6.5 }] } });
});

test("an empty or negative form value is refused before anything is sent", async () => {
  const a = await boot({ chat: [{ status: "llm_unavailable", message: "x" }] });
  await a.click("#fab"); a.type("#cq", "hi"); await a.click("[data-act=cSend]");
  await a.click("[data-act=cFormSend]");
  assert.match(a.text(), /Tell me what to change/);
  await a.pick("#ch", "more"); a.type("#cv", "-5"); await a.click("[data-act=cFormSend]");
  assert.equal(posts(a, "/farmer/chat").length, 1, "only the first message reached the server");
});

test("a rejected request shows the FPO's reason; a stale confirm asks the farmer to try again", async () => {
  const a = await boot({ requests: [{ id: 3, status: "rejected", changes: CHANGES, reason_code: "too_late" }], chat: [{ status: "confirm", request_id: 8, changes: CHANGES }], confirmStatus: 409 });
  await a.click("#fab");
  assert.match(a.text(), /Not possible: Too late/);
  a.type("#cq", "less"); await a.click("[data-act=cSend]"); await a.click("[data-act=cYes]");
  assert.match(a.text(), /Your details changed/);
  assert.ok(a.$("#cq"), "back to the message box");
});

test("an ended session sends the farmer back to log in; offline hides the button", async () => {
  const a = await boot({ chat: [{ http: 401, body: { detail: "expired" } }] });
  await a.click("#fab"); a.type("#cq", "less"); await a.click("[data-act=cSend]");
  assert.equal(a.w.localStorage.token, undefined, "token cleared");
  assert.equal(a.$("#fab").hidden, true);
  const b = await boot();
  assert.equal(b.$("#fab").hidden, false);
  b.state.offline = true; b.w.dispatchEvent(new b.w.Event("online")); await b.settle();
  assert.equal(b.$("#fab").hidden, true);
});

test("every language has every chat string, and the app source has no stray quotes in them", () => {
  const src = appJs.slice(appJs.indexOf("const L = {"), appJs.indexOf("const CROP"));
  const L = new Function(src + "; return L;")();
  const need = Object.keys(L.en);
  for (const lang of ["te", "hi", "ta"]) {
    const missing = need.filter((k) => !(k in L[lang]));
    // pre-existing app strings may legitimately fall back to English; the new chat strings must not
    const chatKeys = missing.filter((k) => /^(chat|c[A-Z]\w*|f(Qty|Ready|Dead|Cancel)|h[QT][sml]|s[PARWES]|r[1-4]|e([0-9]|1[01])|p(Out|In)|d(Next|Many|None|Today|Tom|After)|w(T|B|Btn))$/.test(k));
    assert.deepEqual(chatKeys, [], `${lang} is missing ${chatKeys.join(", ")}`);
  }
});

// ---------------------------------------------------------------- speaking instead of typing
test("no microphone button where the browser has no speech recognition", async () => {
  const a = await boot();
  await a.click("#fab");
  assert.ok(a.$("#cq"));
  assert.equal(a.$(".mic"), null);
});

test("the microphone fills the message box, shows that it is listening, and sends nothing by itself", async () => {
  const a = await boot({ speech: true, chat: [{ status: "confirm", request_id: 2, changes: CHANGES }] });
  await a.click("#fab");
  assert.match(a.$(".mic").getAttribute("aria-label"), /Speak instead of typing/);
  assert.equal(a.$(".mic svg") !== null, true);
  await a.click(".mic");
  assert.equal(a.rec().started, true);
  assert.equal(a.rec().lang, "en-IN");
  assert.match(a.text(), /Listening\.\.\. speak now/);
  assert.equal(a.$(".mic").getAttribute("aria-pressed"), "true");
  a.rec().say("hundred kg");                                      // words appear while the farmer is still talking
  assert.equal(a.$("#cq").value, "hundred kg");
  a.rec().say("hundred kg less");
  a.rec().end(); await a.settle();
  assert.equal(a.$("#cq").value, "hundred kg less");
  assert.doesNotMatch(a.text(), /Listening/);
  assert.equal(posts(a, "/farmer/chat").length, 0, "nothing was sent; the farmer checks the words and taps Send");
  await a.click("[data-act=cSend]");
  assert.deepEqual(posts(a, "/farmer/chat")[0].body, { message: "hundred kg less" });
});

test("speech is added after what the farmer already typed", async () => {
  const a = await boot({ speech: true });
  await a.click("#fab"); a.type("#cq", "ready"); await a.click(".mic");
  a.rec().say("2 hours later"); a.rec().end(); await a.settle();
  assert.equal(a.$("#cq").value, "ready 2 hours later");
});

test("tapping the microphone again stops listening and keeps the words", async () => {
  const a = await boot({ speech: true });
  await a.click("#fab"); await a.click(".mic");
  a.rec().say("less produce");
  await a.click(".mic");
  assert.equal(a.rec().stopped, true);
  a.rec().end(); await a.settle();
  assert.equal(a.$("#cq").value, "less produce");
});

test("it listens in the language the app is showing", async () => {
  const a = await boot({ speech: true });
  await a.click("#fab");
  for (const [lang, code] of [["te", "te-IN"], ["hi", "hi-IN"], ["ta", "ta-IN"], ["en", "en-IN"]]) {
    await a.click(`[data-lang=${lang}]`); await a.click(".mic");
    assert.equal(a.rec().lang, code);
    a.rec().end(); await a.settle();
  }
});

test("changing the language, leaving the chat, or switching to the form drops the listening", async () => {
  const a = await boot({ speech: true });
  await a.click("#fab"); await a.click(".mic");
  const first = a.rec();
  await a.click("[data-lang=hi]");
  assert.equal(first.aborted, true);
  assert.doesNotMatch(a.text(), /Listening|सुन रहा/);
  await a.click(".mic"); const second = a.rec();
  await a.click("[data-act=home]");
  assert.equal(second.aborted, true);
  assert.equal(a.$("#fab").hidden, false, "back on the card");
});

test("sending while listening stops the microphone first", async () => {
  const a = await boot({ speech: true, chat: [{ status: "confirm", request_id: 2, changes: CHANGES }] });
  await a.click("#fab"); await a.click(".mic");
  a.type("#cq", "100 kg less");
  await a.click("[data-act=cSend]");
  assert.equal(a.rec().aborted, true);
  assert.deepEqual(posts(a, "/farmer/chat")[0].body, { message: "100 kg less" });
});

test("a blocked or unavailable microphone says what to do, in words", async () => {
  const a = await boot({ speech: true });
  await a.click("#fab");
  for (const [code, re] of [["not-allowed", /microphone is blocked/i], ["service-not-allowed", /microphone is blocked/i],
                            ["no-speech", /did not hear anything/i], ["network", /needs internet/i], ["audio-capture", /did not work/i]]) {
    await a.click(".mic"); a.rec().fail(code); await a.settle();
    assert.match(a.text(), re, code);
    assert.ok(a.$("#cq"), "typing still works");
  }
  await a.click(".mic"); a.rec().end(); await a.settle();                   // listened, heard nothing
  assert.match(a.text(), /did not hear anything/i);
});

test("every language has the microphone strings", () => {
  const src = appJs.slice(appJs.indexOf("const L = {"), appJs.indexOf("const CROP"));
  const L = new Function(src + "; return L;")();
  for (const lang of ["en", "te", "hi", "ta"])
    for (const k of ["cMic", "cMicOn", "cMicDenied", "cMicNone", "cMicNet", "cMicFail"]) assert.ok(L[lang][k], `${lang}.${k}`);
});

// ---------------------------------------------------------------- v2: several requests, next-day times, cancel and rejoin
const L2 = { ...CARD, status: "hauled", trip: { pickup_eta: "30:12", mandis: [{ id: 2 }] } };
const OUT = { farmer_id: 7, status: "withdrawn", fpo_phone: "9876543210", phone: { registered: true, masked: "+91 *****1234" }, consent: CARD.consent };

test("a pickup after midnight says which day, on the card and in the day's list", async () => {
  const a = await boot({ card: L2 });
  assert.match(a.$(".big").textContent, /6:12\s*AM/);
  assert.match(a.$("#app").textContent, /6:12AM\s*next day/);                  // its own line under the big time
  assert.match(a.text(), /6:12 AM \(next day\)/);                               // and in "your day"
  const b = await boot({ card: { ...L2, trip: { pickup_eta: "54:00", mandis: [{ id: 2 }] } } });
  assert.match(b.text(), /2 days later/);
  const c = await boot({ card: { ...L2, trip: { pickup_eta: "06:30", mandis: [{ id: 2 }] } } });
  assert.doesNotMatch(c.text(), /next day|days later/);
});

test("the confirm card shows a next-day time and a request to stop selling", async () => {
  const lines = [{ field: "ready_hr", label: "Ready time", from: "06:00", to: "06:00", from_day: 0, to_day: 1 }];
  const a = await boot({ chat: [{ status: "confirm", request_id: 3, changes: lines }, { status: "confirm", request_id: 4, changes: [{ field: "active", label: "Participation", from: "in", to: "out", from_day: 0, to_day: 0 }] }] });
  await a.click("#fab"); a.type("#cq", "ready tomorrow 6 am"); await a.click("[data-act=cSend]");
  assert.match(a.text(), /Ready time: 6:00 AM \u2192 6:00 AM \(next day\)/);
  await a.click("[data-act=cNo]"); a.type("#cq", "I will not sell this time"); await a.click("[data-act=cSend]");
  assert.match(a.text(), /You will not sell this time/);
});

test("several waiting requests are all listed, and a replaced one says so", async () => {
  const mk = (id, status, f) => ({ id, status, reason_code: null, changes: [{ field: f, label: "x", from: f === "qty_kg" ? "400 kg" : "06:00", to: f === "qty_kg" ? "300 kg" : "07:00", from_day: 0, to_day: 0 }] });
  const a = await boot({ requests: [mk(1, "pending", "qty_kg"), mk(2, "pending", "ready_hr"), mk(3, "superseded", "qty_kg")] });
  await a.click("#fab");
  assert.equal(a.$$("[data-act=cWd]").length, 2, "each waiting request can be cancelled");
  assert.match(a.text(), /Waiting for your FPO.*Waiting for your FPO/);
  assert.match(a.text(), /Not needed any more/);
});

test("confirming can be refused because too many are waiting or it was already asked, in words", async () => {
  for (const [code, re] of [["max_pending", /several requests waiting/], ["duplicate", /already asked for exactly this/], ["closed", /not open right now/], ["stale", /details changed/]]) {
    const a = await boot({ chat: [{ status: "confirm", request_id: 3, changes: CHANGES }], confirmStatus: 409, confirmBody: { detail: "x", code } });
    await a.click("#fab"); a.type("#cq", "less"); await a.click("[data-act=cSend]"); await a.click("[data-act=cYes]");
    assert.match(a.text(), re, code);
  }
});

test("the new refusals are shown in the farmer's language", async () => {
  const a = await boot({ chat: [{ status: "invalid", code: "inactive", params: {}, message: "SERVER-ENGLISH-TEXT" }, { status: "invalid", code: "date_past", params: {}, message: "SERVER-ENGLISH-TEXT" }] });
  await a.click("#fab"); await a.click("[data-lang=hi]");
  a.type("#cq", "x"); await a.click("[data-act=cSend]");
  assert.match(a.text(), /आप अभी इस योजना में नहीं हैं/);
  a.type("#cq", "y"); await a.click("[data-act=cSend]");
  assert.match(a.text(), /वह दिन योजना शुरू होने से पहले है/);
  assert.doesNotMatch(a.text(), /SERVER-ENGLISH-TEXT/);
});

test("the form can say \"I will not sell this time\", and put a time on a named day", async () => {
  const a = await boot({ chat: [{ status: "llm_unavailable", message: "x" }, { status: "confirm", request_id: 5, changes: CHANGES }, { status: "confirm", request_id: 6, changes: CHANGES }] });
  await a.click("#fab"); a.type("#cq", "hi"); await a.click("[data-act=cSend]");
  assert.match([...a.$$("#cf option")].map((o) => o.textContent).join("|"), /I will not sell this time/);
  await a.pick("#cf", "cancel");
  assert.equal(a.$("#cv"), null, "no value box for cancel");
  await a.click("[data-act=cFormSend]");
  assert.deepEqual(posts(a, "/farmer/chat")[1].body, { structured: { participation: "cancel" } });
  await a.click("[data-act=cNo]");
  await a.pick("#cf", "ready_hr"); await a.pick("#ch", "set");
  assert.ok(a.$("#cdy"), "a day box for a time");
  assert.deepEqual([...a.$$("#cdy option")].map((o) => o.value), ["", "today", "tomorrow", "day_after_tomorrow"]);
  await a.pick("#cdy", "tomorrow"); a.type("#cv", "06:00"); await a.click("[data-act=cFormSend]");
  assert.deepEqual(posts(a, "/farmer/chat")[2].body, { structured: { changes: [{ field: "ready_hr", mode: "at", day: "tomorrow", clock: "06:00" }] } });
});

test("a farmer who has left the plan sees that, and one button to ask to join again", async () => {
  const a = await boot({ card: OUT, chat: [{ status: "confirm", request_id: 8, changes: [{ field: "active", label: "Participation", from: "out", to: "in", from_day: 0, to_day: 0 }] }] });
  assert.match(a.text(), /You are not selling this time/);
  assert.match(a.text(), /ask to join again/);
  assert.equal(a.$(".big"), null, "no truck time");
  await a.click("[data-act=rejoin]");
  assert.deepEqual(posts(a, "/farmer/chat")[0].body, { structured: { participation: "rejoin" } });
  assert.match(a.text(), /You will sell again/);
  await a.click("[data-act=cYes]");
  assert.equal(posts(a, "/requests/8/confirm").length, 1);
});

test("while out, the form offers only joining again", async () => {
  const a = await boot({ card: OUT, chat: [{ status: "llm_unavailable", message: "x" }, { status: "confirm", request_id: 9, changes: CHANGES }] });
  await a.click("#fab"); a.type("#cq", "hi"); await a.click("[data-act=cSend]");
  assert.deepEqual([...a.$$("#cf option")].map((o) => o.value), ["rejoin"]);
  assert.equal(a.$("#cv"), null);
  await a.click("[data-act=cFormSend]");
  assert.deepEqual(posts(a, "/farmer/chat")[1].body, { structured: { participation: "rejoin" } });
});

test("every language has the v2 strings", () => {
  const src = appJs.slice(appJs.indexOf("const L = {"), appJs.indexOf("const CROP"));
  const L = new Function(src + "; return L;")();
  for (const lang of ["en", "te", "hi", "ta"])
    for (const k of ["pOut", "pIn", "dNext", "dMany", "sS", "cMax", "cDup", "e7", "e8", "e9", "e10", "e11", "fCancel", "wT", "wB", "wBtn", "cDay", "dNone", "dToday", "dTom", "dAfter"])
      assert.ok(L[lang][k], `${lang}.${k}`);
  assert.match(L.en.dMany, /\{n\}/); assert.match(L.te.dMany, /\{n\}/); assert.match(L.hi.dMany, /\{n\}/); assert.match(L.ta.dMany, /\{n\}/);
});

// ---------------------------------------------------------------- "my trader pays less: I want to join the pooling"
const JOINED = [{ field: "trader_quote_per_kg", label: "Trader's offer", from: "14", to: "10", from_day: 0, to_day: 0 }];

test("a low trader offer on the offer screen can be handed to the chat as a join-the-pooling request", async () => {
  const a = await boot({ chat: [{ status: "confirm", request_id: 9, changes: JOINED }] });
  await a.click("[data-act=quote]");
  assert.equal(a.$("#qjoin").hidden, true, "nothing typed yet");
  a.type("#q", "16"); assert.equal(a.$("#qjoin").hidden, true, "16 is not below the expected door price of 14");
  a.type("#q", "10"); assert.equal(a.$("#qjoin").hidden, false);
  await a.click("[data-act=qJoin]");
  assert.deepEqual(posts(a, "/farmer/chat")[0].body, { structured: { pool_join: { quote_per_kg: 10 } } });
  assert.match(a.text(), /Your trader offers 10 rupees a kilo \(expected about 14\)/);
  await a.click("[data-act=cYes]");
  assert.equal(posts(a, "/confirm").length, 1);
});

test("a farmer who already has a truck is not offered the join button", async () => {
  const hauled = { ...CARD, status: "hauled", trip: { pickup_eta: "06:30", mandis: [{ id: 1, lat: 1, lng: 1 }] } };
  const a = await boot({ card: hauled });
  await a.click("[data-act=quote]");
  assert.equal(a.$("#qjoin"), null);
});

test("the trader-pays-less refusals are shown in the farmer's language with the numbers", async () => {
  const a = await boot({ chat: [{ status: "invalid", code: "not_lower", params: { quote: 16, expected: 14 }, message: "SERVER-ENGLISH-TEXT" }] });
  await a.click("#fab"); await a.click("[data-lang=hi]");
  a.type("#cq", "x"); await a.click("[data-act=cSend]");
  assert.match(a.text(), /16 रुपये किलो.*14 रुपये किलो/);
  assert.doesNotMatch(a.text(), /SERVER-ENGLISH-TEXT/);
});

test("the form fallback can ask to join the pooling with the trader's price per kg", async () => {
  const a = await boot({ chat: [{ status: "llm_unavailable", message: "x" }, { status: "confirm", request_id: 11, changes: JOINED }] });
  await a.click("#fab"); a.type("#cq", "hi"); await a.click("[data-act=cSend]");
  assert.match([...a.$$("#cf option")].map((o) => o.textContent).join("|"), /My trader pays less/);
  await a.pick("#cf", "join");
  assert.equal(a.$("#ch"), null, "no how-box for a price");
  a.type("#cv", "0"); await a.click("[data-act=cFormSend]");
  assert.equal(posts(a, "/farmer/chat").length, 1, "a price that is not positive is never sent");
  a.type("#cv", "10"); await a.click("[data-act=cFormSend]");
  assert.deepEqual(posts(a, "/farmer/chat")[1].body, { structured: { pool_join: { quote_per_kg: 10 } } });
});


// ---------------------------------------------------------------- privacy and consent
const ASK = { version: "2026-12-v1", decided: false, ai: false, voice: false, action: null, at: null, needs_renewal: false };
const NO = { ...ASK, decided: true, action: "decline" };

test("the app's notice version is the backend's (so a changed notice cannot ship half-updated)", () => {
  const py = readFileSync(join(root, "..", "backend", "consent.py"), "utf8");
  assert.equal(/CONSENT_V = "([^"]+)"/.exec(appJs)[1], /CURRENT_VERSION = "([^"]+)"/.exec(py)[1]);
});

test("every language has every privacy string", () => {
  const src = appJs.slice(appJs.indexOf("const L = {"), appJs.indexOf("const CROP"));
  const L = new Function(src + "; return L;")();
  const keys = Object.keys(L.en).filter((k) => /^(cn|pv|as|al)[A-Z]/.test(k));
  assert.ok(keys.length >= 23, "the privacy strings exist");
  for (const lang of ["te", "hi", "ta"]) for (const k of keys) assert.ok(L[lang][k], `${lang}.${k}`);
  for (const lang of ["en", "te", "hi", "ta"]) assert.match(L[lang].pvDate, /\{d\}/);
});

test("before the first AI message the app asks, and says what is and is not sent", async () => {
  const a = await boot({ consent: ASK });
  await a.click("#fab");
  assert.match(a.text(), /Before you ask for a change/);
  assert.match(a.text(), /AI service reads it/);
  assert.match(a.text(), /do not send your name, farmer ID, phone number or PIN/);
  assert.match(a.text(), /still ask for changes with the form/);
  assert.ok(a.$("[data-act=cnYes]") && a.$("[data-act=cnNo]"));
  assert.equal(a.$("#cq"), null, "no message box until the farmer has answered");
  assert.equal(a.calls.filter((c) => c.path === "/farmer/chat").length, 0);
});

test("Yes records the version, opens the message box, and nothing was sent before it", async () => {
  const a = await boot({ consent: ASK });
  await a.click("#fab"); await a.click("[data-act=cnYes]");
  const post = a.calls.find((c) => c.path === "/farmer/consent" && c.method === "POST");
  assert.deepEqual(post.body, { version: "2026-12-v1", ai: true, voice: false });
  assert.ok(a.$("#cq"), "the message box is there");
});

test("No opens the form only, with no text box, and a way to change the answer", async () => {
  const a = await boot({ consent: ASK });
  await a.click("#fab"); await a.click("[data-act=cnNo]");
  assert.deepEqual(a.calls.find((c) => c.path === "/farmer/consent" && c.method === "POST").body, { version: "2026-12-v1", ai: false, voice: false });
  assert.ok(a.$("#cf") && !a.$("#cq"), "the form, not the message box");
  assert.ok(a.$("[data-act=cnOpen]"));
  assert.doesNotMatch(a.text(), /Type a message instead/i);
});

test("a farmer who said no is not asked again: the chat opens straight on the form", async () => {
  const a = await boot({ consent: NO });
  await a.click("#fab");
  assert.ok(a.$("#cf") && !a.$("#cq") && !a.$("[data-act=cnYes]"));
});

test("a card saved before consent existed asks first (nothing is assumed)", async () => {
  const a = await boot({ consent: null });
  await a.click("#fab");
  assert.ok(a.$("[data-act=cnYes]"));
});

test("with the form only, a request still goes through and carries no free text", async () => {
  const a = await boot({ consent: NO, chat: [{ status: "confirm", request_id: 3, changes: CHANGES }] });
  await a.click("#fab");
  a.type("#cv", "300"); await a.click("[data-act=cFormSend]");
  const body = a.calls.find((c) => c.path === "/farmer/chat").body;
  assert.ok(body.structured && body.message === undefined);
});

test("the voice box only shows where the phone can listen, and is off until ticked", async () => {
  const none = await boot({ consent: ASK, speech: false });
  await none.click("#fab");
  assert.equal(none.$("#cnv"), null);
  const a = await boot({ consent: ASK, speech: true });
  await a.click("#fab");
  assert.ok(a.$("#cnv") && !a.$("#cnv").checked);
  assert.match(a.text(), /online speech service will hear your voice/);
  a.$("#cnv").checked = true; await a.click("[data-act=cnYes]");
  assert.equal(a.calls.find((c) => c.path === "/farmer/consent").body.voice, true);
});

test("the microphone asks for its own permission first, and never starts listening before it", async () => {
  FakeSR.last = undefined;                       // a recogniser left by an earlier test must not count
  const a = await boot({ speech: true, consent: { ...ASK, decided: true, ai: true, action: "grant" } });
  await a.click("#fab");
  await a.click("[data-act=cMic]");
  assert.equal(a.rec(), undefined, "no recogniser was created");
  assert.ok(a.$("#cnv") && a.$("#cnv").checked, "the voice box is already ticked");
});

test("a server refusal (permission withdrawn on another phone) sends the farmer back to the question", async () => {
  const a = await boot({ chat: [{ http: 403, body: { detail: "no", code: "consent_required" } }] });
  await a.click("#fab"); a.type("#cq", "less"); await a.click("[data-act=cSend]");
  assert.ok(a.$("[data-act=cnYes]"));
});

test("Privacy shows the answer, and taking it back deletes through the server and closes the message box", async () => {
  const a = await boot({ speech: true });
  await a.click("[data-act=pvOpen]");
  assert.match(a.text(), /AI assistant: allowed/);
  assert.match(a.text(), /Speaking: allowed/);
  assert.match(a.text(), /Saved on/);
  await a.click("[data-act=pvWd]");
  assert.equal(a.calls.filter((c) => c.path === "/farmer/consent" && c.method === "DELETE").length, 1);
  assert.match(a.text(), /AI assistant: not allowed/);
  assert.match(a.text(), /Speaking: not allowed/);
  assert.match(a.w.localStorage.card, /"ai":false/, "the saved card no longer says yes");
  await a.click("[data-act=home]"); await a.click("#fab");
  assert.ok(a.$("#cf") && !a.$("#cq"), "after withdrawing, only the form");
});

test("the privacy screen reads in Telugu", async () => {
  const a = await boot();
  await a.click("[data-lang=te]"); await a.click("[data-act=pvOpen]");
  assert.match(a.text(), /మీ గోప్యత/);
  assert.match(a.text(), /AI సహాయకుడు: అనుమతి ఉంది/);
});

test("offline, taking permission back says so instead of pretending", async () => {
  const a = await boot();
  await a.click("[data-act=pvOpen]");
  a.state.offline = true;
  await a.click("[data-act=pvWd]");
  assert.match(a.text(), /AI assistant: allowed/, "still allowed: nothing was changed");
  assert.equal(a.$("#sp").hidden, false, "a message tells the farmer");
});

test("an out-of-date app is told to reload, not silently refused", async () => {
  const a = await boot({ consent: ASK, consentStatus: 409 });
  await a.click("#fab"); await a.click("[data-act=cnYes]");
  assert.match(a.text(), /out of date/);
});

test("a request an operator made for the farmer says who sent it; the farmer's own does not", async () => {
  const mine = { id: 1, status: "pending", changes: [{ field: "qty_kg", label: "Quantity", from: "400 kg", to: "300 kg", from_day: 0, to_day: 0 }], reason_code: null, submitted_by: "farmer", assisted_by: null };
  const theirs = { ...mine, id: 2, submitted_by: "operator", assisted_by: "Meena" };
  const a = await boot({ requests: [mine, theirs] });
  await a.click("#fab");
  assert.equal((a.text().match(/Sent for you by/g) || []).length, 1);
  assert.match(a.text(), /Sent for you by Meena at your FPO/);
});

test("the operator's name cannot inject markup into the farmer's screen", async () => {
  const r = { id: 3, status: "pending", changes: [], reason_code: null, submitted_by: "operator", assisted_by: "<img src=x onerror=alert(1)>" };
  const a = await boot({ requests: [r] });
  await a.click("#fab");
  assert.equal(a.$("img[src=x]"), null);
  assert.match(a.text(), /<img src=x/);
});

test("a farmer whose vehicle has a temperature incident sees a calm status, and otherwise nothing", async () => {
  const none = await boot();
  assert.doesNotMatch(none.text(), /checking the temperature/);
  const a = await boot({ card: { ...CARD, alert: { state: "checking" } } });
  assert.match(a.text(), /Your FPO is checking the temperature on the vehicle/);
  assert.match(a.text(), /do not need to do anything/);
  const b = await boot({ card: { ...CARD, alert: { state: "handled" } } });
  assert.match(b.text(), /taking action/);
  assert.doesNotMatch(b.text(), /checking the temperature/);
});

test("the temperature status reads in Hindi too", async () => {
  const a = await boot({ card: { ...CARD, alert: { state: "checking" } } });
  await a.click("[data-lang=hi]");
  assert.match(a.text(), /तापमान की जाँच आपका FPO कर रहा है/);
});

test("a quantity with long decimals is shown to one decimal place", async () => {
  const a = await boot({ card: { ...CARD, status: "hauled", qty_kg: 581.917147567334, trip: { ...(CARD.trip || {}), mandis: [{ id: 1 }], pickup_hr: 6 } } });
  assert.doesNotMatch(a.text(), /581\.917/);
  assert.match(a.text(), /581\.9 kg/);
});
