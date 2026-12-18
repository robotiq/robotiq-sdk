/* Which calibration a finger gets, which taxel faces which, and how two counts
   compare: no DOM here, so that tests/test_match.js runs it with node. The page
   loads it before app.js. */

const sameSensor = (a, b) => String(a).replace(/[^0-9a-z]/gi, "").toUpperCase() === String(b).replace(/[^0-9a-z]/gi, "").toUpperCase();

/* The pads face each other, so the columns of finger 1 are mirrored: in a row,
   T0 of one finger faces T3 of the other. Index 0-55 -> index of the facing taxel. */
const facing = i => (i < 28 ? 28 : 0) + ((i % 28) >> 2) * 4 + 3 - i % 4;

// larger / smaller - 1: 0 for equal counts, 1 when one is twice the other
const imbalance = (a, b) => { const lo = Math.min(a, b); return lo > 0 ? Math.max(a, b) / lo - 1 : Infinity; };
// the same, + when a is the larger, - when b is: the two taxels of a pair read
// the same number with opposite signs
const signedImbalance = (a, b) => (a >= b ? 1 : -1) * imbalance(a, b);

/* Which finger of the session each connected finger is, by serial number: the
   calibration and the load spread belong to the finger, not to its place on the
   hub. [1, 0] when the two are swapped since the session; null for a finger the
   session does not have, or without serials. */
function fingerMatch(tsf, sess) {
  const now = (tsf && tsf.fingers) || [], then = (sess && sess.fingers) || [];
  return [0, 1].map(p => {
    const q = [p, 1 - p].find(k => now[p] && then[k] && sameSensor(now[p], then[k]));
    return q == null ? null : q;
  });
}

/* What differs between the TSF connected and the one of the session: one line
   per part, e.g. "finger 0 is TSF85-00033, the session had TSF85-00011". Each
   serial is compared only when both sides have it: the fingers by position, the
   hub with hub_serial. Sessions older than hub_serial only have the hub in
   their name, used when the session has no finger serials. Empty: the same TSF,
   as far as the serials tell. */
const differs = (a, b) => !!(a && b) && !sameSensor(a, b);
const hubDiff = (tsf, sess) => sess.hub_serial && differs(tsf.sensor, sess.hub_serial) ? [`the hub is ${tsf.sensor}, the session had ${sess.hub_serial}`] : [];
function tsfDiff(tsf, sess) {
  const now = tsf.fingers || [], then = sess.fingers || [], out = [];
  for (const i of [0, 1]) if (differs(now[i], then[i])) out.push(`finger ${i} is ${now[i]}, the session had ${then[i]}`);
  if (sess.hub_serial) out.push(...hubDiff(tsf, sess));
  else if (!then.some(Boolean) && differs(tsf.sensor, sess.sensor)) out.push(`the hub is ${tsf.sensor}, the session is ${sess.sensor}`);
  return out;
}

/* The TSF connected against the session of the Live panel. swapped: the two
   fingers of the session, each on the other's place: each one keeps its own
   calibration, so that is not a warning; only another hub then is. diff: the
   warning, one line per part (tsfDiff), empty when there is none. */
function liveMatch(tsf, sess) {
  if (!tsf || !sess) return { swapped: false, diff: [] };
  const m = fingerMatch(tsf, sess), known = m.every(q => q != null) && m[0] !== m[1];
  return { swapped: known && m[0] === 1, diff: known ? hubDiff(tsf, sess) : tsfDiff(tsf, sess) };
}
// the calibration file of the session, [finger 0, finger 1], in the order of the fingers connected
const calForFingers = (file, swapped) => file && swapped ? [file[1], file[0]] : file;

if (typeof module !== "undefined") module.exports = { sameSensor, facing, imbalance, signedImbalance, fingerMatch, tsfDiff, liveMatch, calForFingers };
