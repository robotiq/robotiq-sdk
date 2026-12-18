// The rules of web/match.js: run by test_page_rules.py, or `node --test tests/test_match.js`.
const test = require("node:test");
const assert = require("node:assert/strict");
const m = require("../web/match.js");

const TSF = { sensor: "TH100001", fingers: ["TSF85-00011", "TSF85-00022"] };
const SESSION = { sensor: "TH100001_TSF85-00011_TSF85-00022", hub_serial: "TH100001", fingers: ["TSF85-00011", "TSF85-00022"] };
// saved before hub_serial: the name is the hub
const OLD = { sensor: "TH100001", fingers: ["TSF85-00011", "TSF85-00022"] };
const with_ = (base, more) => ({ ...base, ...more });

test("facing taxels are mirrored in the row, on the other finger", () => {
  assert.equal(m.facing(0), 31);
  assert.equal(m.facing(3), 28);
  assert.equal(m.facing(27), 52);
  assert.equal(m.facing(31), 0);
  for (let i = 0; i < 56; i++) {
    assert.equal(m.facing(m.facing(i)), i);
    assert.equal(m.facing(i) < 28, i >= 28);
    assert.equal(m.facing(i) % 28 >> 2, i % 28 >> 2);     // same row
  }
});

test("both taxels of a pair show the same imbalance, with opposite signs", () => {
  assert.equal(m.imbalance(150, 100), 0.5);
  assert.equal(m.imbalance(100, 150), 0.5);
  assert.equal(m.signedImbalance(150, 100), 0.5);
  assert.equal(m.signedImbalance(100, 150), -0.5);
  assert.equal(m.signedImbalance(100, 100), 0);
  assert.equal(m.imbalance(100, 0), Infinity);
});

test("fingers in order keep their calibration", () => {
  assert.deepEqual(m.fingerMatch(TSF, SESSION), [0, 1]);
  const r = m.liveMatch(TSF, SESSION);
  assert.deepEqual(r, { swapped: false, diff: [] });
  assert.deepEqual(m.calForFingers(["c0", "c1"], r.swapped), ["c0", "c1"]);
});

test("swapped fingers each keep their own calibration, without a warning", () => {
  const tsf = with_(TSF, { fingers: ["tsf85 00022", "TSF85-00011"] });   // spelling does not matter
  assert.deepEqual(m.fingerMatch(tsf, SESSION), [1, 0]);
  const r = m.liveMatch(tsf, SESSION);
  assert.deepEqual(r, { swapped: true, diff: [] });
  assert.deepEqual(m.calForFingers(["c0", "c1"], r.swapped), ["c1", "c0"]);
  assert.deepEqual(m.liveMatch(with_(tsf, { sensor: "TH100002" }), SESSION).diff,
    ["the hub is TH100002, the session had TH100001"]);
});

test("a replaced finger is named in the warning", () => {
  const tsf = with_(TSF, { fingers: ["TSF85-00033", "TSF85-00022"] });
  assert.deepEqual(m.fingerMatch(tsf, SESSION), [null, 1]);
  assert.deepEqual(m.liveMatch(tsf, SESSION), { swapped: false, diff: ["finger 0 is TSF85-00033, the session had TSF85-00011"] });
});

test("a session without hub_serial still warns of a replaced finger", () => {
  const tsf = with_(TSF, { fingers: ["TSF85-00033", "TSF85-00022"] });
  assert.deepEqual(m.liveMatch(tsf, OLD).diff, ["finger 0 is TSF85-00033, the session had TSF85-00011"]);
  // a hub that reports no serial
  assert.deepEqual(m.liveMatch(with_(tsf, { sensor: "" }), with_(SESSION, { hub_serial: "" })).diff,
    ["finger 0 is TSF85-00033, the session had TSF85-00011"]);
  assert.deepEqual(m.liveMatch(TSF, OLD).diff, []);
});

test("the session name is used only when the session has no finger serials", () => {
  const noFingers = with_(OLD, { fingers: ["", ""] });
  assert.deepEqual(m.liveMatch(with_(TSF, { sensor: "TH100002" }), noFingers).diff,
    ["the hub is TH100002, the session is TH100001"]);
  assert.deepEqual(m.liveMatch(TSF, noFingers).diff, []);
  // with finger serials, a typed name is not compared with the hub
  assert.deepEqual(m.liveMatch(TSF, with_(OLD, { sensor: "my pads" })).diff, []);
});

test("another hub is named in the warning", () => {
  assert.deepEqual(m.liveMatch(with_(TSF, { sensor: "TH100002" }), SESSION).diff,
    ["the hub is TH100002, the session had TH100001"]);
});

test("a serial missing on one side is not compared", () => {
  assert.deepEqual(m.liveMatch(with_(TSF, { sensor: "", fingers: ["", "TSF85-00022"] }), SESSION).diff, []);
  assert.deepEqual(m.liveMatch(null, SESSION), { swapped: false, diff: [] });
  assert.deepEqual(m.liveMatch(TSF, undefined), { swapped: false, diff: [] });
});
