/* TSF static signal calibrator page. Everything shown comes from the calibrator
   over the websocket (port + 1): a full "hello" on connect, then a "tick" 10
   times a second with the state, the new events and the new live frames. */

const $ = id => document.getElementById(id);
/* Any text that is not a constant of this page (names, serials, ports, errors,
   file names) goes through esc() before innerHTML: a sensor name or a session
   folder from someone else must not run script in the page. */
/* Median of the finite values (mean of the two middle ones for an even count); NaN when none. */
const median = a => { const b = a.filter(v => v != null && isFinite(v)).sort((x, y) => x - y); if (!b.length) return NaN; const m = b.length >> 1; return b.length % 2 ? b[m] : (b[m - 1] + b[m]) / 2; };
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const css = n => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
const SPEEDS = Array.from({ length: 11 }, (_, i) => i * 25);
const PHASES = [["baseline", "Baseline"], ["closing", "Closing"], ["hold", "Hold · reading"], ["opening", "Opening"], ["settling", "Back to baseline"]];

const S = {
  ws: null, state: null, grips: new Map(), order: [], fits: null, files: null,
  live: { grip: -1, t: [], c: [], pos: [] }, colorBy: "line", mapKey: "Cmax",
  timing: { baseline_s: 0.5, hold_s: 5.0, read_s: 0.5, wait_min_s: 2.0, wait_max_s: 5.0 },
  tab: "collect",
  profiles: [], defaultProfile: "",
  // the force profile run (Force profile tab): its grips, and the load cell trace of the current or last grip
  pgrips: new Map(), porder: [], trace: { id: -1, p: [] }, pDone: null, pLogKey: null,
};

/* ------------------------------------------------------------ socket --- */
function connect() {
  const ws = new WebSocket(`ws://${location.hostname || "localhost"}:${(+location.port || 8090) + 1}`);
  S.ws = ws;
  ws.onopen = () => { $("hdrConn").hidden = true; sentSerials = ""; };
  ws.onclose = () => { $("hdrConn").hidden = false; setTimeout(connect, 1500); };
  ws.onmessage = e => {
    const m = JSON.parse(e.data);
    if (m.type === "hello") {
      S.grips.clear(); S.order = []; S.fits = null; S.files = null; S.logKey = null;
      S.pgrips.clear(); S.porder = []; S.pDone = null; S.pLogKey = null;
      S.timing = m.timing; fpEstimate();
      S.profiles = m.profiles || []; S.defaultProfile = m.default_profile || "";
      fillProfiles(m.profile); estimate();
      for (const ev of m.events) applyEvent(ev);
      S.state = m.state;
      // the form is filled from the last session once per page load: a reconnect keeps what was typed
      fillFormFromState(!S.helloSeen); S.helloSeen = true;
    } else if (m.type === "tick") {
      for (const ev of m.events) applyEvent(ev);
      S.state = m.state;
      applyLive(m.live);
      applyTrace(m.trace);
      liveTick(m.now);
      touchTick(m.now);
    }
    render();
  };
}
function send(cmd, args = {}) { if (S.ws && S.ws.readyState === 1) S.ws.send(JSON.stringify({ cmd, ...args })); }

function applyEvent(ev) {
  if (ev.type === "reset") { S.grips.clear(); S.order = []; S.fits = null; S.files = null; }
  else if (ev.type === "grip") { S.grips.set(ev.grip.index, ev.grip); S.order.push(ev.grip.index); }
  else if (ev.type === "discard") { for (const i of ev.indices) { const g = S.grips.get(i); if (g) g.discarded = true; } }
  // after an error the Collection tab stays, with the error
  else if (ev.type === "results") {
    S.fits = ev.fits; S.files = ev.files;
    // the Results tab selects the session that just ended
    const dir = S.state && S.state.out_dir; if (dir) D.name = dir.split(/[\/]/).pop();
    if (S.tab === "collect" && ev.outcome !== "error") showTab("results"); else if (S.tab === "results") loadSessions();
  }
  // the force profile run
  else if (ev.type === "preset") { S.pgrips.clear(); S.porder = []; S.pDone = null; }
  else if (ev.type === "pgrip") { S.pgrips.set(ev.grip.index, ev.grip); S.porder.push(ev.grip.index); }
  else if (ev.type === "pdiscard") { for (const i of ev.indices) { const g = S.pgrips.get(i); if (g) g.discarded = true; } }
  else if (ev.type === "pdone") {
    S.pDone = ev;
    // the new profile is listed in the static calibration plan at once
    if (ev.profiles && ev.profiles.length) { S.profiles = ev.profiles; fillProfiles(); }
  }
}
function applyTrace(tr) {
  if (!tr) return;
  if (tr.reset || tr.id !== S.trace.id) S.trace = { id: tr.id, p: [] };
  S.trace.p.push(...tr.p);
}
function applyLive(l) {
  if (!l) return;
  if (l.reset || l.grip !== S.live.grip) S.live = { grip: l.grip, t: [], c: [], pos: [] };
  S.live.t.push(...l.t); S.live.c.push(...l.c);
  if (l.reset) S.live.pos = l.pos.slice();
  else { const last = S.live.pos.length ? S.live.pos[S.live.pos.length - 1][0] : -1; for (const p of l.pos) if (p[0] > last) S.live.pos.push(p); }
}

/* --------------------------------------------------------------- tabs --- */
function showTab(id) {
  S.tab = id; S.lastPCount = null;     // the plots of a hidden tab have no size: drawn again when shown
  for (const v of ["collect", "results", "profile"]) { $("view-" + v).hidden = v !== id; $("tab-" + v).setAttribute("aria-selected", String(v === id)); }
  if (id === "results") loadSessions(); else render();
}
document.querySelectorAll(".tabs button").forEach(b => b.onclick = () => showTab(b.dataset.tab));

/* ------------------------------------------------------------- helpers --- */
const mmss = s => { if (s == null) return "–"; s = Math.max(0, Math.round(s)); const h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60), ss = s % 60; return (h ? h + ":" + String(m).padStart(2, "0") : m) + ":" + String(ss).padStart(2, "0"); };
const hm = s => { const h = Math.floor(s / 3600), m = Math.round(s % 3600 / 60); return h ? `${h} h ${m} min` : `${m} min`; };
const posName = p => p == null ? "full pad" : "L" + p;
const loadedOf = p => p == null ? Array.from({ length: 28 }, (_, i) => i) : [0, 1, 2, 3].map(c => p * 4 + c);
const posHue = (i, n) => `hsl(${195 + i * (168 / Math.max(1, n - 1))} 70% 62%)`;
const colHue = c => ["#5ec8e8", "#a98bf0", "#f07aa8", "#f5c36b"][c];
function fitCanvas(cv) {
  const r = cv.getBoundingClientRect(), d = window.devicePixelRatio || 1, w = Math.max(1, Math.round(r.width * d)), h = Math.max(1, Math.round(r.height * d));
  if (cv.width !== w || cv.height !== h) { cv.width = w; cv.height = h; }
  const ctx = cv.getContext("2d"); ctx.setTransform(d, 0, 0, d, 0, 0); ctx.clearRect(0, 0, r.width, r.height); return { ctx, w: r.width, h: r.height };
}
function niceStep(max, n) { const raw = max / n, p = Math.pow(10, Math.floor(Math.log10(raw))), m = raw / p; return (m < 1.5 ? 1 : m < 3 ? 2 : m < 7 ? 5 : 10) * p; }
function axes(ctx, box, xMax, yMax, xl, yl, opts = {}) {
  const { L, T, W, H } = box, x0 = opts.x0 || 0;
  ctx.font = "10.5px " + css("--mono"); ctx.fillStyle = css("--fg3"); ctx.strokeStyle = "rgba(80,100,150,.25)"; ctx.lineWidth = 1;
  const ys = opts.ystep || niceStep(yMax, 4), xs = opts.xstep || niceStep(xMax - x0, 6);
  ctx.textAlign = "right"; ctx.textBaseline = "middle";
  for (let v = 0; v <= yMax + 1e-9; v += ys) { const y = Math.round(T + H - v / yMax * H) + .5; ctx.beginPath(); ctx.moveTo(L, y); ctx.lineTo(L + W, y); ctx.stroke(); ctx.fillText(+v.toFixed(3), L - 5, y); }
  ctx.textAlign = "center"; ctx.textBaseline = "top";
  if (!opts.noX) for (let v = Math.ceil(x0 / xs) * xs; v <= xMax + 1e-9; v += xs) { const x = Math.round(L + (v - x0) / (xMax - x0) * W) + .5; ctx.beginPath(); ctx.moveTo(x, T); ctx.lineTo(x, T + H); ctx.stroke(); ctx.fillText(+v.toFixed(3), x, T + H + 4); }
  ctx.fillStyle = css("--fg2"); ctx.font = "11px " + css("--sans");
  if (xl) ctx.fillText(xl, L + W / 2, T + H + 18);
  if (yl) { ctx.save(); ctx.translate(11, T + H / 2); ctx.rotate(-Math.PI / 2); ctx.textBaseline = "middle"; ctx.fillText(yl, 0, 0); ctx.restore(); }
}
const model = (f, F) => F <= 0 ? 0 : f.Cmax * F / (F + f.K);

/* Distribution of one fitted parameter over the taxels: a histogram per
   finger, side by side in each bin, and the Gaussian of the finger's mean and
   standard deviation, scaled to the counts. vals = [finger 0 values, finger 1
   values]. The axis spans the 2nd to 98th percentile so one runaway fit does
   not squash the others; values outside fall in the end bins. Hovering a bin
   shows its range and counts. Writes the legend into legendEl. */
function drawDist(cv, vals, xl, legendEl, digits = 0) {
  const { ctx, w, h } = fitCanvas(cv), box = { L: 40, T: 8, W: w - 62, H: h - 38 };
  const all = vals.flat().filter(v => v != null && isFinite(v)).sort((a, b) => a - b);
  const stats = vals.map(v => {
    const a = v.filter(x => x != null && isFinite(x)), n = a.length;
    const mu = n ? a.reduce((s, x) => s + x, 0) / n : NaN;
    const sd = n > 1 ? Math.sqrt(a.reduce((s, x) => s + (x - mu) ** 2, 0) / (n - 1)) : NaN;
    return { a, n, mu, sd };
  });
  const fmt = v => isFinite(v) ? v.toFixed(digits) : "–";
  legendEl.innerHTML = [0, 1].map(p => `<span><i class="bg-f${p}"></i>Finger ${p} · mean <b class="num">${fmt(stats[p].mu)}</b> · σ <b class="num">${fmt(stats[p].sd)}</b>`
    + (isFinite(stats[p].sd) && stats[p].mu ? ` (${(stats[p].sd / Math.abs(stats[p].mu) * 100).toFixed(1)} %)` : "") + ` · ${stats[p].n} taxels</span>`).join("")
    + `<span><i class="bg-fg3" style="height:2px"></i>Gaussian of the mean and σ</span>`;
  cv.onmousemove = null; cv.title = "";
  if (all.length < 2) { axes(ctx, box, 1, 1, xl, "Taxels", { noX: true }); return; }
  const q = p => all[Math.round(p * (all.length - 1))];
  let lo = q(.02), hi = q(.98);
  if (hi - lo < 1e-9) { const d = Math.max(Math.abs(lo) * .05, 1e-3); lo -= d; hi += d; }
  const nb = Math.max(6, Math.min(14, Math.round(Math.sqrt(all.length)) + 2));
  const step = niceStep(hi - lo, nb), x0 = Math.floor(lo / step) * step, nbin = Math.max(1, Math.ceil((hi - x0) / step + 1e-9));
  const x1 = x0 + nbin * step;
  const counts = stats.map(s => { const c = new Array(nbin).fill(0); for (const v of s.a) c[Math.min(nbin - 1, Math.max(0, Math.floor((v - x0) / step)))]++; return c; });
  const pdf = (s, x) => s.n * step * Math.exp(-.5 * ((x - s.mu) / s.sd) ** 2) / (s.sd * Math.sqrt(2 * Math.PI));
  let yMax = Math.max(1, ...counts.flat());
  for (const s of stats) if (s.n > 1 && s.sd > 0) yMax = Math.max(yMax, pdf(s, s.mu));
  const ys = Math.max(1, niceStep(yMax * 1.1, 4)); yMax = Math.ceil(yMax * 1.1 / ys) * ys;
  axes(ctx, box, x1, yMax, xl, "Taxels", { x0, ystep: ys });
  const X = v => box.L + (v - x0) / (x1 - x0) * box.W, Y = v => box.T + box.H - v / yMax * box.H;
  const bw = (X(x0 + step) - X(x0)) / 2;
  for (const p of [0, 1]) {
    ctx.fillStyle = css(p ? "--f1" : "--f0"); ctx.globalAlpha = .55;
    counts[p].forEach((k, i) => { if (!k) return; const x = X(x0 + i * step) + p * bw + 1; ctx.fillRect(x, Y(k), Math.max(1, bw - 2), Y(0) - Y(k)); });
    ctx.globalAlpha = 1;
    const s = stats[p];
    if (s.n > 1 && s.sd > 0) {
      ctx.strokeStyle = css(p ? "--f1" : "--f0"); ctx.lineWidth = 2; ctx.beginPath();
      for (let k = 0; k <= 120; k++) { const x = x0 + (x1 - x0) * k / 120; k ? ctx.lineTo(X(x), Y(pdf(s, x))) : ctx.moveTo(X(x), Y(pdf(s, x))); }
      ctx.stroke();
      if (s.mu >= x0 && s.mu <= x1) { ctx.setLineDash([4, 3]); ctx.lineWidth = 1; ctx.beginPath(); ctx.moveTo(X(s.mu), box.T); ctx.lineTo(X(s.mu), Y(0)); ctx.stroke(); ctx.setLineDash([]); }
    }
  }
  const out = all.filter(v => v < x0 || v >= x1).length;
  if (out) { ctx.fillStyle = css("--fg3"); ctx.font = "10.5px " + css("--sans"); ctx.textAlign = "right"; ctx.textBaseline = "top"; ctx.fillText(`${out} outside the axis, in the end bins`, box.L + box.W, box.T + 2); }
  cv.onmousemove = e => {
    const r = cv.getBoundingClientRect(), i = Math.floor(((e.clientX - r.left) - box.L) / (2 * bw));
    cv.title = i >= 0 && i < nbin ? `${fmt(x0 + i * step)} to ${fmt(x0 + (i + 1) * step)}: finger 0 ${counts[0][i]}, finger 1 ${counts[1][i]} taxels` : "";
  };
}

/* -------------------------------------------------------------- setup --- */
function cfgFromForm() {
  return {
    socks: $("s-socks").value, repeats: +$("s-rep").value || 10,
    sensor: $("s-sensor").value.trim(), hub_serial: $("s-hser").value.trim(),
    fingers: [$("s-f0ser").value.trim(), $("s-f1ser").value.trim()], gripper_serial: $("s-gser").value.trim(),
    force_profile: $("s-profile").value || null,
    ...S.timing,     // standard timing, from the calibrator (calibration.md 2.4)
  };
}
// a serial its device reports fills its field; another one can be typed over
// it, for a device that reports none or a wrong one. An emptied field goes back
// to the device's serial.
const SERIAL_FIELDS = ["s-hser", "s-f0ser", "s-f1ser", "s-gser"];
const typedSerial = {};     // field id -> true while a serial typed there is kept
SERIAL_FIELDS.forEach(id => $(id).addEventListener("input", e => { typedSerial[id] = !!e.target.value.trim(); sendSerials(); }));
function fillSerials(conn, cfg) {
  const t = conn.tsf, g = conn.gripper, c = cfg || {}, f = t.fingers || [], cf = c.fingers || [];
  for (const [id, read, saved] of [["s-hser", t.sensor, c.hub_serial], ["s-f0ser", f[0], cf[0]], ["s-f1ser", f[1], cf[1]], ["s-gser", g.serial, c.gripper_serial]]) {
    const el = $(id);
    if (typedSerial[id]) { /* kept as typed */ }
    else if (read) el.value = read;
    else if (el.dataset.read) el.value = "";    // it was the serial of a device no longer connected
    else if (saved && !el.value) el.value = saved;
    el.dataset.read = read || "";
    el.title = read && el.value.trim() !== read ? `The device reports ${read}. Empty the field to use it.` : "";
  }
}
// the serials go to the calibrator, which sends back the default sensor name
let sentSerials = "";
function sendSerials() {
  const c = cfgFromForm(), msg = JSON.stringify([c.hub_serial, c.fingers]);
  if (msg !== sentSerials && S.ws && S.ws.readyState === 1) { sentSerials = msg; send("serials", { hub_serial: c.hub_serial, fingers: c.fingers }); }
}
let autoName = "";      // the sensor name filled from the serials: it follows them until another name is typed
function fillFromDevices(cfg) {
  fillSerials(S.state.conn, cfg);
  sendSerials();
  const name = $("s-sensor"), auto = S.state.default_sensor;
  if (auto && (!name.value || name.value === autoName) && document.activeElement !== name) name.value = autoName = auto;
}
function fillFormFromState(first) {
  const st = S.state; if (!st) return;
  if (first && st.cfg) {
    const c = st.cfg;
    if (c.force_profile && S.profiles.some(p => p.name === c.force_profile && !p.error)) { $("s-profile").value = c.force_profile; renderProfile(); }
    $("s-socks").value = c.socks; $("s-rep").value = c.repeats; $("s-sensor").value = c.sensor;
    if (c.auto_name || c.sensor === st.default_sensor) autoName = c.sensor;
  }
  fillFromDevices(first && st.cfg);
  if (first && st.phase !== "setup") showTab(st.mode === "profile" ? "profile" : st.phase === "done" || st.phase === "stopped" ? "results" : "collect");
}
function estimate() {
  const c = cfgFromForm(), npos = c.socks === "full" ? 1 : 7, n = npos * 11 * c.repeats;
  // the wait after opening ends when the counts are back: typically ~1 s past the minimum
  const grip = c.baseline_s + 1.8 + c.hold_s + c.wait_min_s + 1.0, s = n * grip + npos * 45;
  $("s-est").textContent = "≈ " + hm(s); $("s-estd").textContent = `${n} grips × ~${grip.toFixed(1)} s + ${npos} sock placement${npos > 1 ? "s" : ""}`;
  $("s-lines").textContent = c.socks === "full" ? "1 position · full pad" : "All 7 · L0–L6";
}
["s-socks", "s-rep"].forEach(id => $(id).addEventListener("input", estimate));
$("s-socks").addEventListener("input", renderProfile);
$("s-manual").onchange = e => { $("s-tsfport").disabled = $("s-gport").disabled = !e.target.checked; };
$("detectBtn").onclick = () => send("detect", $("s-manual").checked ? { tsf_port: $("s-tsfport").value.trim() || null, gripper_port: $("s-gport").value.trim() || null } : {});
$("actBtn").onclick = () => send("activate");
$("startBtn").onclick = () => { send("start", cfgFromForm()); showTab("collect"); };

function fillProfiles(current) {
  const sel = $("s-profile"), keep = sel.value || current || S.defaultProfile;
  sel.innerHTML = S.profiles.map(p => `<option value="${esc(p.name)}"${p.error ? " disabled" : ""}>${esc(p.name)}${p.error ? " · unusable: " + esc(p.error) : ""}</option>`).join("");
  const ok = S.profiles.filter(p => !p.error);
  sel.value = ok.some(p => p.name === keep) ? keep : ok.length ? ok[0].name : "";
  renderProfile();
}
function renderProfile() {
  const p = S.profiles.find(x => x.name === $("s-profile").value), w = $("profWarn");
  const example = !!p && p.name === S.defaultProfile;
  w.className = "prof-warn" + (!p ? " bad" : example ? " example" : "");
  $("profTitle").textContent = !p ? "⚠ No usable force profile in force_profiles/. Add one (steps below) and reload the page."
    : example ? "⚠ This is the default profile, measured on one 2F-85 at Robotiq. It may not match your gripper."
    : `Profile ${p.name}: make sure it was measured on the gripper you calibrate with.`;
  // the grip force changes with the line pressed (calibration.md 2.3): a single column gives every line the same force
  const sameEveryLine = !!p && !p.per_line && $("s-socks").value === "line";
  $("profLine").hidden = !sameEveryLine;
  if (sameEveryLine && !example) w.className = "prof-warn example";
  $("profSub").textContent = p ? `force_profiles/${p.name}.csv` : "";
  $("profDesc").textContent = p ? p.description : "";
  // at the calibration speeds: the force of each line as the calibrator computes it (measured, or
  // estimated from one measured line), else each column interpolated linearly like the calibrator does
  const raw = p ? (p.columns && p.columns.length ? p.columns : ["force_N"]) : [];
  const at = (s, j) => { const r = p.rows; if (s <= r[0][0]) return r[0][j]; for (let i = 1; i < r.length; i++) if (s <= r[i][0]) return r[i - 1][j] + (r[i][j] - r[i - 1][j]) * (s - r[i - 1][0]) / (r[i][0] - r[i - 1][0]); return r[r.length - 1][j]; };
  const lf = p && p.line_forces, cols = lf ? [...Object.keys(lf), ...raw.filter(c => c === "full")] : raw;
  const val = (s, c) => lf && lf[c] ? (lf[c].find(r => r[0] === s) || [s, NaN])[1] : at(s, raw.indexOf(c) + 1);
  const est = c => p && p.estimated_from && lf && lf[c] && c !== p.estimated_from;
  const colName = c => c === "force_N" ? "Grip (N), every line" : c === "full" ? "Full pad (N)" : `${c} (N)${est(c) ? " est." : ""}`;
  $("profHead").innerHTML = `<tr><th class="n">rSP</th>${cols.map(c => `<th class="n">${esc(colName(c))}</th>`).join("")}<th class="n">Per taxel, line (N)</th></tr>`;
  $("profRows").innerHTML = p ? SPEEDS.map(s => {
    const f = cols.map(c => val(s, c)), lines = f.filter((_, j) => cols[j] !== "full");
    const lo = Math.min(...lines) / 4, hi = Math.max(...lines) / 4;
    return `<tr><td class="n">${s}</td>${f.map(v => `<td class="n">${v.toFixed(1)}</td>`).join("")}<td class="n">${lo.toFixed(1)}${hi > lo + 0.05 ? "–" + hi.toFixed(1) : ""}</td></tr>`;
  }).join("") : "";
  if (S.state) renderSetup();
}
$("s-profile").addEventListener("change", renderProfile);

/* One grip of the plan against time, recorded with a load cell: what is read and
   when. The windows follow the calibrator's timing (calibration.md 2.4). */
let gripEx = null, gripExWidth = 0;
fetch("grip_example.csv").then(r => r.ok ? r.text() : Promise.reject()).then(txt => {
  const lines = txt.trim().split(/\r?\n/), mark = k => +txt.match(new RegExp(k + "=(-?[\\d.]+)"))[1];
  gripEx = { rows: lines.filter(l => /^-?\d/.test(l)).map(l => l.split(",").map(Number)), close: mark("t_close"), open: mark("t_open"), next: mark("t_next") };
  gripExWidth = 0; drawGripExample();
}).catch(() => { $("gripHelp").hidden = true; });
// the example is drawn when its popover opens: hidden, it has no size
const showGripHelp = () => requestAnimationFrame(() => { gripExWidth = 0; drawGripExample(); });
$("gripHelp").addEventListener("mouseenter", showGripHelp);
$("gripHelp").addEventListener("focus", showGripHelp);
function drawGripExample() {
  const cv = $("gripChart"), g = gripEx;
  if (!g || !cv.clientWidth || cv.clientWidth === gripExWidth) return;
  gripExWidth = cv.clientWidth;
  const tm = S.timing, { ctx, w, h } = fitCanvas(cv), L = 52, W = w - L - 12, top = 46, gap = 26, H = (h - top - gap - 36) / 2;
  const t0 = g.rows[0][0], t1 = g.rows[g.rows.length - 1][0] + .1, X = t => L + (t - t0) / (t1 - t0) * W;
  const read = [g.open - tm.read_s, g.open], base = [g.close - tm.baseline_s, g.close];
  const inRead = g.rows.filter(r => r[0] >= read[0] && r[0] <= read[1]), G = median(inRead.map(r => r[1])), c = median(inRead.map(r => r[2]));
  const bottom = top + 2 * H + gap, text = (s, x, y, col, align = "left", font = "11px " + css("--sans")) => { ctx.font = font; ctx.fillStyle = col; ctx.textAlign = align; ctx.textBaseline = "middle"; ctx.fillText(s, x, y); };
  const band = (a, b, col) => { ctx.fillStyle = col; ctx.fillRect(X(a), top, X(b) - X(a), bottom - top); };
  band(...base, "rgba(154,166,192,.18)"); band(...read, "rgba(76,175,80,.25)");
  const plots = [[1, 100, 25, css("--f0"), "Grip force (N)", G, `${G.toFixed(1)} N`], [2, 1500, 500, css("--f1"), "Count above baseline", c, `${Math.round(c)} counts`]];
  plots.forEach(([col, yMax, step, color, name, val, label], k) => {
    const box = { L, T: top + k * (H + gap), W, H }, Y = v => box.T + H - v / yMax * H;
    axes(ctx, box, t1, yMax, k ? "Time after the object detection (s)" : "", "", { x0: t0, xstep: 1, ystep: step, noX: !k });
    ctx.strokeStyle = color; ctx.lineWidth = 2; ctx.lineJoin = "round"; ctx.beginPath();
    g.rows.forEach((r, i) => ctx[i ? "lineTo" : "moveTo"](X(r[0]), Y(Math.max(0, r[col])))); ctx.stroke();
    text(name + (k ? ", one taxel" : ", load cell"), X(.25), box.T + H - 14, color, "left", "600 12px " + css("--sans"));
    // the value read, over the window, and its label clear of the curve
    ctx.strokeStyle = css("--ok"); ctx.lineWidth = 4; ctx.beginPath(); ctx.moveTo(X(read[0]), Y(val)); ctx.lineTo(X(read[1]), Y(val)); ctx.stroke();
    text(label, X(read[0]) - 8, Y(val) + 18, css("--fg"), "right", "600 12px " + css("--mono"));
  });
  const dot = (n, t, y, col, fg) => { ctx.fillStyle = col; ctx.beginPath(); ctx.arc(X(t), y, 9, 0, 7); ctx.fill(); text(n, X(t), y + .5, fg, "center", "600 11px " + css("--sans")); };
  for (const [n, t] of [[2, g.close], [3, 0], [5, g.open], [6, g.next]]) {
    ctx.strokeStyle = css("--fg2"); ctx.lineWidth = 1; ctx.setLineDash([3, 3]); ctx.beginPath(); ctx.moveTo(X(t), 20); ctx.lineTo(X(t), bottom); ctx.stroke(); ctx.setLineDash([]);
    dot(n, t, 11, css("--line2"), css("--fg"));
  }
  dot(1, (base[0] + base[1]) / 2, 34, css("--line2"), css("--fg")); dot(4, (read[0] + read[1]) / 2, 34, css("--ok"), "#10301a");
  const steps = [
    ["Baseline", `mean count over the ${tm.baseline_s} s before closing.`],
    ["Close command", "from fully open, at the speed rSP that sets the force."],
    ["Object detected", "(gOBJ = 2). The force peaks then relaxes, the count rises then settles."],
    ["Reading", `${tm.hold_s - tm.read_s} to ${tm.hold_s} s after the detection. Count: median minus baseline. Force: from the force profile, measured over the same window.`],
    ["Open command", `${tm.hold_s} s after the detection.`],
    ["Next grip", `at least ${tm.wait_min_s} s after opening, once the counts are back to the baseline (${tm.wait_max_s} s at most).`]];
  $("gripSteps").innerHTML = steps.map(([b, s], i) => `<li${i === 3 ? ' class="read"' : ""}><i>${i + 1}</i><span><b>${b}</b> ${s}</span></li>`).join("");
  $("gripPoint").innerHTML = `<b>Calibration point of this taxel:</b> force = ${G.toFixed(1)} N ÷ 4 loaded taxels = <b class="f0">${(G / 4).toFixed(1)} N</b>, count = <b class="f1">${Math.round(c)}</b>`;
}

function renderSetup() {
  const st = S.state; if (!st) return;
  const t = st.conn.tsf, g = st.conn.gripper, gs = g.status || {};
  if ($("s-tsfport").disabled) { $("s-tsfport").value = t.port || ""; $("s-gport").value = g.port || ""; }
  drawGripExample();
  fillFromDevices();     // also after Auto-detect again, with other devices
  $("connSub").textContent = st.conn.detecting ? "detecting…" : "";
  $("detectBtn").disabled = st.conn.detecting || !["setup", "done", "stopped", "error"].includes(st.phase);
  $("s-tsfinfo").textContent = t.ok ? `${t.sensor || "hub"} · firmware ${t.firmware || "?"} · fingers ${t.fingers.map(f => f || "?").join(", ")}` : (t.error || "not found");
  $("s-ginfo").textContent = g.ok ? `2F-85${g.serial ? " " + g.serial : ""} · slave ID 9 · gSTA ${gs.gSTA ?? "?"}${gs.gFLT ? " · fault " + gs.gFLT : ""}` : (g.error || "not found");
  const ic = (el, cls, txt) => { el.className = "ic " + cls; el.textContent = txt; };
  if (t.ok && t.streaming) { ic($("chkTsfIc"), "ok", "✓"); $("chkTsf").innerHTML = `TSF streaming, 56 taxels <small>· ${esc(t.port)}</small>`; }
  else if (t.ok) { ic($("chkTsfIc"), "warn", "!"); $("chkTsf").innerHTML = `TSF connected, no data <small>· check the finger cables</small>`; }
  else { ic($("chkTsfIc"), "bad", "✕"); $("chkTsf").innerHTML = `TSF not found <small>· ${esc(t.error)}</small>`; }
  const act = $("actBtn");
  if (!g.ok) { ic($("chkGripIc"), "bad", "✕"); $("chkGrip").innerHTML = `Gripper not found <small>· ${esc(g.error)}</small>`; act.disabled = true; }
  else if (g.activating) { ic($("chkGripIc"), "warn", "…"); $("chkGrip").innerHTML = "Activating <small>· fingers moving</small>"; act.disabled = true; act.textContent = "Activating…"; }
  else if (g.activated) { ic($("chkGripIc"), "ok", "✓"); $("chkGrip").innerHTML = `Gripper activated <small>· gSTA ${esc(gs.gSTA)}</small>`; act.disabled = false; act.textContent = "Activate again"; act.className = "btn"; }
  else { ic($("chkGripIc"), "warn", "!"); $("chkGrip").innerHTML = `Gripper not activated <small>· gSTA ${esc(gs.gSTA ?? "?")}${gs.gFLT ? ", fault " + esc(gs.gFLT) : ""}${g.error ? " · " + esc(g.error) : ""} · keep the jaws empty</small>`; act.disabled = false; act.textContent = "Activate gripper"; act.className = "btn primary"; }
  const free = ["setup", "done", "stopped", "error"].includes(st.phase);
  const prof = S.profiles.find(p => p.name === $("s-profile").value);
  const why = !free ? "A collection is running." : !prof || prof.error ? "Choose a usable force profile." : !t.ok ? "Connect the TSF first." : !t.streaming ? "The TSF sends no data." : !g.ok ? "Connect the gripper first." : !g.activated ? "Activate the gripper first." : "";
  $("startBtn").disabled = !!why; $("startWhy").textContent = why;
  // header
  $("ledTsf").className = "led " + (t.ok && t.streaming ? "ok" : t.ok ? "warn" : "bad");
  $("hdrTsf").textContent = t.ok ? `${t.sensor || "hub"} · ${t.port}` : "not found";
  $("ledGrip").className = "led " + (g.ok && g.activated ? "ok" : g.ok ? "warn" : "bad");
  $("hdrGrip").textContent = g.ok ? `2F-85 · ${g.port}` : "not found";
}

/* --------------------------------------------------------- collection --- */
function activeGrips() { return S.order.map(i => S.grips.get(i)).filter(g => g && !g.discarded); }

/* The operator panel of the Collection tab (pre "") and of the Force profile
   tab (pre "fp-"): the same guidance, line by line. Each shows its own kind of
   run; while the other kind runs, it says where to follow it. */
function renderOperator(pre = "") {
  const st = S.state, kind = pre ? "profile" : "calibration", mine = st.mode === kind;
  const E = id => $(pre + id), p = st.prompt, a = E("opActions"), panel = E("opPanel");
  const busy = !["setup", "done", "stopped", "error"].includes(st.phase);
  if (!mine && st.phase !== "setup") {
    const other = kind === "profile" ? "a calibration" : "a force profile", tab = kind === "profile" ? "Static calibration" : "Force profile";
    panel.classList.remove("attn", "fault");
    E("opStep").textContent = busy ? `${other[2].toUpperCase()}${other.slice(3)} is running` : "Not started";
    E("opMsg").textContent = busy ? `The gripper is busy with ${other}: follow it on the ${tab} tab.`
      : pre ? "Set the plan and the load cell below, then press Start profile." : "Set the test plan below, then press Start collection.";
    if (a.dataset.html) { a.innerHTML = ""; a.dataset.html = ""; }
    [E("padF0"), E("padF1")].forEach(el => { el.innerHTML = Array.from({ length: 28 }, () => "<i></i>").join(""); });
    renderTouchHint(pre);
    return;
  }
  panel.classList.toggle("attn", st.phase === "waiting" || st.phase === "done");
  panel.classList.toggle("fault", !!(p && p.kind === "fault") || st.phase === "error");
  const cur = st.current, npos = st.positions.length;
  const stopBtn = `<button class="btn danger" id="${pre}aStop" title="Ends the session now, the gripper opens, and ${pre ? "saves the lines measured" : "analyses what was recorded"}">Stop and save</button>`;
  let step = "Not started", msg = pre ? "Set the plan and the load cell below, then press Start profile." : "Set the test plan below, then press Start collection.", btns = "";
  if (st.phase === "waiting") {
    step = `Position ${st.progress.pos_index + 1} of ${npos} · waiting for you`;
    msg = p.text;
    btns = `<button class="btn primary" id="${pre}aGo">Start ${esc(p.position)}</button>` + (p.previous ? `<button class="btn ghost" id="${pre}aRedoL">Redo ${esc(p.previous)}</button>` : "") + stopBtn;
  } else if (st.phase === "running" || st.phase === "paused") {
    step = cur ? `${posName(cur.position)} · sweep ${cur.rep + 1} of ${st.cfg.repeats} · rSP ${cur.speed}` : `Position ${st.progress.pos_index + 1} of ${npos}`;
    msg = st.phase === "paused" ? p.text : (S.pausing ? "Pausing after this grip. The gripper opens first." : "Running. Keep hands clear of the gripper.");
    btns = (st.phase === "paused" ? `<button class="btn primary" id="${pre}aResume">Resume</button>` : `<button class="btn" id="${pre}aPause">Pause after this grip</button>`)
      + (st.phase === "paused" && p && p.redo ? `<button class="btn ghost" id="${pre}aRedoL">Redo ${esc(p.redo)}</button>` : "")
      + `<button class="btn ghost" id="${pre}aRedo">Redo last grip</button>` + stopBtn;
  } else if (st.phase === "analysing") { step = "Analysing"; msg = p ? p.text : ""; }
  else if (st.phase === "done" || st.phase === "stopped" || st.phase === "error") {
    step = st.phase === "done" ? "Collection complete" : st.phase === "stopped" ? "Collection stopped" : "Error";
    msg = p ? p.text : st.error || ""; btns = S.files && !pre ? `<button class="btn primary" id="aRes">See results</button>` : "";
    if (pre && st.phase !== "error") step = st.phase === "done" ? "Profile complete" : "Profile stopped";
  }
  if (st.phase !== "paused") S.pausing = S.pausing && st.phase === "running";
  E("opStep").textContent = step; E("opMsg").textContent = msg;
  if (a.dataset.html !== btns) {
    a.innerHTML = btns; a.dataset.html = btns;
    // the buttons are rebuilt in place when the phase changes: a click in the
    // first 0.6 s is dropped, so a click meant for "Pause" cannot land on "Start L(n+1)"
    const built = Date.now();
    const on = (id, f) => { const el = $(id === "aRes" ? id : pre + id); if (el) el.onclick = () => { if (Date.now() - built > 600) f(); }; };
    on("aGo", () => send("continue"));
    on("aRedoL", () => {
      // a whole line of grips is discarded: ask first
      const name = st.phase === "waiting" ? p.previous : p.redo;
      const n = Object.values(st.progress.cells[name] || {}).reduce((s, c) => s + c[0], 0);
      if (!n || confirm(`Redo ${name}: its ${n} recorded grip${n > 1 ? "s are" : " is"} discarded. Continue?`)) send("redo_line");
    });
    on("aPause", () => { S.pausing = true; send("pause"); });
    on("aResume", () => { S.pausing = false; send("resume"); });
    on("aRedo", () => send("redo_last"));
    on("aRes", () => showTab("results"));
    on("aStop", () => send("stop"));
  }
  // pads
  const pos = st.phase === "waiting" ? (p.position === "full pad" ? null : +p.position.slice(1)) : cur ? cur.position : undefined;
  const doneRows = new Set(Object.keys(st.progress.cells).map(n => n === "full pad" ? null : +n.slice(1)));
  [pre + "padF0", pre + "padF1"].forEach((id, pad) => {
    let h = "";
    for (let t = 0; t < 28; t++) {
      const r = t >> 2, on = pos === null || (pos !== undefined && r === pos), dn = doneRows.has(r) || doneRows.has(null);
      const a = Math.min(1, touchOf(pad * 28 + t) / TOUCH_FULL);
      h += `<i class="${on ? "on" : dn ? "done" : ""}${a > 0 ? " touch" : ""}"${a > 0 ? ` style="--t:${(.35 + .65 * a).toFixed(2)}"` : ""}></i>`;
    }
    $(id).innerHTML = h;
  });
  renderTouchHint(pre);
}

function renderProgress(pre = "") {
  const E = id => $(pre + id), st0 = S.state, mine = st0.mode === (pre ? "profile" : "calibration");
  // the other kind of run: this tab's progress is empty
  const st = mine ? st0 : { ...st0, positions: [], current: null, cfg: null,
    progress: { done: 0, total: 0, elapsed: 0, remaining: null, avg_grip: 0, sock_move: 0, cells: {} } }, pr = st.progress;
  const pct = pr.total ? pr.done / pr.total * 100 : 0;
  E("pFill").style.width = pct.toFixed(1) + "%";
  E("pDone").textContent = `${pr.done} / ${pr.total}`; E("pPct").textContent = `${pct.toFixed(0)} % of grips`;
  E("pEl").textContent = mmss(pr.elapsed);
  E("pRem").textContent = pr.remaining == null ? (st.phase === "done" && mine ? "0:00" : "–") : "≈ " + mmss(pr.remaining);
  E("pEnd").textContent = pr.remaining == null ? "" : `ends ~${new Date(Date.now() + pr.remaining * 1000).toTimeString().slice(0, 5)}`;
  E("pSub").textContent = pr.total ? `${pr.avg_grip.toFixed(1)} s per grip · ${pre ? "indenter" : "sock"} move ≈ ${Math.round(pr.sock_move)} s` : "";
  const reps = st.cfg ? st.cfg.repeats : 1, cur = st.current;
  let h = `<span></span>` + SPEEDS.map(s => `<span class="h">${s}</span>`).join("") + `<span class="h">rSP</span>`;
  for (const name of st.positions) {
    const row = pr.cells[name] || {};
    let n = 0;
    h += `<span class="rl">${name === "full pad" ? "Full" : esc(name)}</span>`;
    for (const s of SPEEDS) {
      const [k, w] = row[s] || [0, 0]; n += k;
      const isCur = cur && posName(cur.position) === name && cur.speed === s;
      const cls = isCur ? "cur" : w ? "warn" : k ? "ok" : "";
      const op = !isCur && !w && k && k < reps ? ` style="opacity:${(.25 + .5 * k / reps).toFixed(2)}"` : "";
      h += `<span class="cell ${cls}"${op} title="${esc(name)}, rSP ${s}: ${k} of ${reps}${w ? `, ${w} flagged` : ""}"></span>`;
    }
    h += `<span class="rs">${n}/${reps * 11}</span>`;
  }
  E("matrix").innerHTML = h;
}

function renderGripper() {
  const st = S.state, gs = st.conn.gripper.status || {}, cur = st.current;
  $("gSP").textContent = cur ? cur.speed : "–";
  $("gPO").textContent = gs.gPO ?? "–";
  $("gOBJ").textContent = gs.gOBJ == null ? "–" : `${gs.gOBJ} · ${["moving", "object (opening)", "object", "at position"][gs.gOBJ]}`;
  $("gG").textContent = cur && cur.grip_force != null ? cur.grip_force.toFixed(1) + " N" : "–";
  $("gF").textContent = cur && cur.force_per_taxel != null ? cur.force_per_taxel.toFixed(1) + " N" : "–";
  const ph = cur ? cur.phase : null;
  $("phase").innerHTML = PHASES.map(([k, l]) => `<span class="${k === ph ? "on" : ""}">${l}</span>`).join("");
}

function drawCountTime() {
  const st = S.state, cur = st.current, L = S.live, cfg = st.cfg;
  const grip = cur && cur.index === L.grip ? cur : null;
  const t0 = grip ? grip.t_start : (L.t[0] || 0);
  // grows when the counts are slow to come back
  const XMAX = Math.max(cfg ? Math.ceil(cfg.baseline_s + 4 + cfg.hold_s + cfg.wait_min_s + 2) : 12,
                        L.t.length ? Math.ceil(L.t[L.t.length - 1] - (L.t[0] || 0) + 1) : 0);
  const pos = grip ? grip.position : (S.order.length ? S.grips.get(S.order[S.order.length - 1]).position : 0);
  const loaded = loadedOf(pos);
  // baseline: mean before the close (or the first frames)
  const tClose = grip && grip.t_close ? grip.t_close : null;
  const base = new Array(56).fill(0); let nb = 0;
  for (let i = 0; i < L.t.length; i++) { if (tClose ? (L.t[i] < tClose && L.t[i] >= tClose - cfg.baseline_s) : i < 5) { for (let k = 0; k < 56; k++) base[k] += L.c[i][k]; nb++; } }
  if (nb) for (let k = 0; k < 56; k++) base[k] /= nb; else if (L.c.length) for (let k = 0; k < 56; k++) base[k] = L.c[0][k];
  let ymax = 50;
  for (let i = 0; i < L.t.length; i++) for (const pad of [0, 1]) for (const t of loaded) ymax = Math.max(ymax, L.c[i][pad * 28 + t] - base[pad * 28 + t]);
  const ys = niceStep(ymax * 1.1, 4); ymax = Math.ceil(ymax * 1.1 / ys) * ys;
  for (const pad of [0, 1]) {
    const { ctx, w, h } = fitCanvas($("ct" + pad)), box = { L: 46, T: 8, W: w - 56, H: h - 36 };
    const X = v => box.L + Math.min(XMAX, v) / XMAX * box.W, Y = v => box.T + box.H - Math.max(-ymax * .05, v) / ymax * box.H;
    if (tClose) { ctx.fillStyle = "rgba(160,170,200,.12)"; ctx.fillRect(X(tClose - t0 - cfg.baseline_s), box.T, X(tClose - t0) - X(tClose - t0 - cfg.baseline_s), box.H); }
    const readEnd = grip && grip.t_open ? grip.t_open : grip && grip.t_contact ? Math.min(st.now, grip.t_contact + cfg.hold_s) : null;
    if (grip && grip.t_contact && readEnd - grip.t_contact > cfg.hold_s - cfg.read_s) { ctx.fillStyle = "rgba(233,69,96,.2)"; ctx.fillRect(X(grip.t_contact + cfg.hold_s - cfg.read_s - t0), box.T, X(readEnd - t0) - X(grip.t_contact + cfg.hold_s - cfg.read_s - t0), box.H); }
    axes(ctx, box, XMAX, ymax, "Time since grip start (s)", "Count", { xstep: 2, ystep: ys });
    const trace = k => { ctx.beginPath(); for (let i = 0; i < L.t.length; i++) { const x = X(L.t[i] - t0), y = Y(L.c[i][k] - base[k]); i ? ctx.lineTo(x, y) : ctx.moveTo(x, y); } ctx.stroke(); };
    ctx.lineWidth = 1; ctx.strokeStyle = "rgba(102,113,140,.55)";
    for (let t = 0; t < 28; t++) if (!loaded.includes(t) || loaded.length === 28) { if (loaded.length < 28) trace(pad * 28 + t); }
    ctx.lineWidth = 1.6; ctx.strokeStyle = css(pad ? "--f1" : "--f0");
    loaded.forEach((t, i) => { ctx.globalAlpha = loaded.length > 4 ? .7 : 1 - i * .16; trace(pad * 28 + t); }); ctx.globalAlpha = 1;
    const last = L.c.length ? L.c[L.c.length - 1] : null;
    $("ctR" + pad).textContent = last ? `${loaded.length === 28 ? "all 28 taxels" : `taxels ${loaded[0]}–${loaded[3]}`} · ${Math.round(Math.min(...loaded.map(t => last[pad * 28 + t] - base[pad * 28 + t])))}–${Math.round(Math.max(...loaded.map(t => last[pad * 28 + t] - base[pad * 28 + t])))} counts` : "";
  }
  const { ctx, w, h } = fitCanvas($("pos")), box = { L: 46, T: 6, W: w - 56, H: h - 14 };
  const X = v => box.L + Math.min(XMAX, v) / XMAX * box.W, Y = v => box.T + box.H - v / 255 * box.H;
  axes(ctx, box, XMAX, 255, "", "", { noX: true, ystep: 255 });
  if (grip && grip.t_contact) { ctx.fillStyle = "rgba(76,175,80,.16)"; const e = grip.t_open || st.now; ctx.fillRect(X(grip.t_contact - t0), box.T, X(e - t0) - X(grip.t_contact - t0), box.H); ctx.fillStyle = css("--ok"); ctx.font = "10.5px " + css("--sans"); ctx.textAlign = "left"; ctx.textBaseline = "top"; ctx.fillText("gOBJ = 2", X(grip.t_contact - t0) + 4, box.T + 1); }
  ctx.strokeStyle = css("--fg"); ctx.lineWidth = 1.5; ctx.beginPath();
  L.pos.forEach((p, i) => { const x = X(p[0] - t0), y = Y(p[1]); i ? ctx.lineTo(x, y) : ctx.moveTo(x, y); }); ctx.stroke();
  $("ctSub").textContent = grip ? `grip ${grip.index} · ${posName(grip.position)} · rSP ${grip.speed} · count above the grip's baseline` : "last grip · count above the grip's baseline";
}

function fitQuick(pts) {          // live preview only; the real fit runs at the end
  if (pts.length < 4) return null; let best = null;
  for (let k = 0; k <= 60; k++) { const K = Math.pow(10, -0.5 + 2.6 * k / 60); let hh = 0, hy = 0; for (const p of pts) { const h = p.F / (p.F + K); hh += h * h; hy += h * p.c; } const C = hy / hh; let e = 0; for (const p of pts) { const d = C * p.F / (p.F + K) - p.c; e += d * d; } if (!best || e < best.e) best = { K, C, e }; }
  return best;
}
function drawScatter() {
  const st = S.state, grips = activeGrips().filter(g => g.ok), npos = Math.max(1, st.positions.length);
  let xMax = 5, yMax = 200;
  for (const g of grips) for (const p of g.points) { xMax = Math.max(xMax, p.F); yMax = Math.max(yMax, p.c); }
  xMax = Math.ceil(xMax * 1.05 / 5) * 5; yMax = Math.ceil(yMax * 1.1 / 200) * 200;
  const last = grips.length ? grips[grips.length - 1].index : -1;
  const curPos = st.current ? st.current.position : grips.length ? grips[grips.length - 1].position : null;
  for (const pad of [0, 1]) {
    const { ctx, w, h } = fitCanvas($("sc" + pad)), box = { L: 50, T: 8, W: w - 60, H: h - 38 };
    const X = v => box.L + v / xMax * box.W, Y = v => box.T + box.H - Math.max(0, v) / yMax * box.H;
    axes(ctx, box, xMax, yMax, "Force per loaded taxel (N)", "Count at end of hold");
    let n = 0; const taxels = new Set();
    for (const g of grips) for (const p of g.points) {
      if (p.pad !== pad) continue; n++; taxels.add(p.taxel);
      const pi = g.position == null ? 0 : g.position, isLast = g.index === last;
      ctx.fillStyle = S.colorBy === "line" ? posHue(pi, npos) : colHue(p.taxel & 3); ctx.globalAlpha = isLast ? 1 : .7;
      ctx.beginPath(); ctx.arc(X(p.F), Y(p.c), isLast ? 4.2 : 2.4, 0, 7); ctx.fill();
      if (isLast) { ctx.strokeStyle = "#fff"; ctx.lineWidth = 1.5; ctx.stroke(); }
    }
    ctx.globalAlpha = 1;
    if ($("showFit").checked && grips.length) for (const t of loadedOf(curPos)) {
      const pts = []; for (const g of grips) for (const p of g.points) if (p.pad === pad && p.taxel === t) pts.push(p);
      const f = fitQuick(pts); if (!f) continue; const fm = Math.max(...pts.map(p => p.F));
      ctx.strokeStyle = S.colorBy === "line" ? posHue(curPos == null ? 0 : curPos, npos) : colHue(t & 3); ctx.lineWidth = 1.3; ctx.setLineDash([4, 3]); ctx.beginPath();
      for (let k = 0; k <= 60; k++) { const F = fm * k / 60, y = f.C * F / (F + f.K); k ? ctx.lineTo(X(F), Y(y)) : ctx.moveTo(X(F), Y(y)); }
      ctx.stroke(); ctx.setLineDash([]);
    }
    $("sc" + pad + "n").textContent = `${n} points · ${taxels.size} / 28 taxels`;
  }
  $("scLegend").innerHTML = (S.colorBy === "line"
    ? st.positions.map((name, i) => `<span><i class="dot" style="background:${posHue(i, npos)}"></i>${esc(name)}</span>`).join("")
    : [0, 1, 2, 3].map(c => `<span><i class="dot" style="background:${colHue(c)}"></i>Column ${c}</span>`).join(""))
    + `<span><i class="dot" style="background:#fff"></i>Latest grip</span><span><i class="bg-fg3"></i>Live fit (dashed)</span>`;
}
document.querySelectorAll("#colorSeg button").forEach(b => b.onclick = () => { S.colorBy = b.dataset.v; document.querySelectorAll("#colorSeg button").forEach(x => x.setAttribute("aria-pressed", String(x === b))); render(); });
$("showFit").onchange = () => render();

function renderLog() {
  const st = S.state, reps = st.cfg ? st.cfg.repeats : 1;
  // Every grip, newest first. Rewritten only when a grip is added or redone,
  // so the operator's scroll position in the box is kept.
  const key = S.order.length + ":" + activeGrips().length;
  if (key === S.logKey) return;
  S.logKey = key;
  const rows = S.order.slice().reverse().map(i => S.grips.get(i)).filter(Boolean);
  const med = (g, pad) => median(loadedOf(g.position).map(t => g.hold[pad * 28 + t]));
  $("log").innerHTML = rows.map(g => {
    const chk = g.discarded ? `<span class="chipwarn">Redone</span>` : g.flags.length ? `<span class="${g.ok ? "chipwarn" : "chipbad"}">${esc(g.flags.join("; "))}</span>` : `<span class="chipok">OK</span>`;
    return `<tr class="${g.discarded ? "gone" : ""}"><td class="num" title="raw/grip_${String(g.index).padStart(3, "0")}_tsf.csv">${g.index}</td><td>${posName(g.position)}</td><td class="n">${g.rep + 1}/${reps}</td><td class="n">${g.speed}</td><td class="n">${g.grip_force.toFixed(1)}</td><td class="n">${g.force_per_taxel.toFixed(1)}</td><td class="n">${g.contact_gpo ?? "–"}</td><td class="n">${g.hold.length ? Math.round(med(g, 0)) : "–"}</td><td class="n">${g.hold.length ? Math.round(med(g, 1)) : "–"}</td><td class="n">${g.drift > 0 ? "+" : ""}${Math.round(g.drift)}</td><td>${chk}</td></tr>`;
  }).join("");
}

function drawLiveDists() {
  const pts = [new Map(), new Map()];
  for (const g of activeGrips().filter(g => g.ok)) for (const p of g.points) {
    const m = pts[p.pad]; if (!m.has(p.taxel)) m.set(p.taxel, []); m.get(p.taxel).push(p);
  }
  const fits = pts.map(m => [...m.values()].map(fitQuick).filter(Boolean));
  drawDist($("ldistC"), fits.map(a => a.map(f => f.C)), "Cmax (counts)", $("ldistCleg"));
  drawDist($("ldistK"), fits.map(a => a.map(f => f.K)), "K (N)", $("ldistKleg"), 2);
}

/* ------------------------------------------------------------ gripper --- */
/* The gripper panel of the Results tab: activate, then move to a position at
   the speed and force set ("move" command). The calibrator moves it only
   between sessions. */
const OBJ = ["moving", "object (opening)", "object (closing)", "at position"];
for (const id of ["gcPos", "gcSpd", "gcFrc"]) $(id).oninput = () => { $(id + "V").textContent = $(id).value; };
const gcMove = pos => send("move", { position: pos, speed: +$("gcSpd").value, force: +$("gcFrc").value });
$("gcOpen").onclick = () => gcMove(0);
$("gcClose").onclick = () => gcMove(255);
$("gcGo").onclick = () => gcMove(+$("gcPos").value);
$("gcAct").onclick = () => send("activate");
function renderGripperPanel() {
  const st = S.state, g = st.conn.gripper, gs = g.status || {};
  const free = ["setup", "done", "stopped", "error"].includes(st.phase);
  const why = !g.ok ? "No gripper connected." : !free ? "A collection is running: the gripper is controlled by it."
    : g.activating ? "Activating… the fingers open and close fully." : !g.activated ? "Activate the gripper first, jaws empty." : "";
  $("gcState").textContent = why || `Activated · position gPO ${gs.gPO ?? "–"} · ${gs.gOBJ == null ? "–" : OBJ[gs.gOBJ]}${g.error ? " · " + g.error : ""}`;
  $("gcAct").disabled = !g.ok || !free || g.activating;
  $("gcAct").textContent = g.activated ? "Activate again" : "Activate";
  for (const id of ["gcOpen", "gcClose", "gcGo"]) $(id).disabled = !!why;
}

/* ------------------------------------------------------- touch helper --- */
/* Which finger is which: the two pads of the operator panel show the live
   counts, so pressing a finger with a fingertip lights its pad. The baseline
   follows the counts slowly while nothing presses (drift), and stops while a
   taxel is pressed so a held press does not fade. */
const TOUCH_MIN = 40, TOUCH_FULL = 300, TOUCH_ALPHA = .05;
const TB = { base: null, now: null };
function touchTick(now) {
  TB.now = now || null;
  if (!now) return;
  if (!TB.base || TB.base.length !== now.length) { TB.base = now.slice(); return; }
  for (let i = 0; i < now.length; i++) {
    const d = now[i] - TB.base[i];
    if (d < TOUCH_MIN) TB.base[i] += TOUCH_ALPHA * d;          // follow drift and releases
    if (d < 0) TB.base[i] = Math.min(TB.base[i], now[i] + 5);  // a lower baseline is taken at once
  }
}
const touchOf = i => TB.now && TB.base ? Math.max(0, TB.now[i] - TB.base[i] - TOUCH_MIN + 1) : 0;
function renderTouchHint(pre = "") {
  const el = $(pre + "padHint"); if (!el) return;
  const tot = [0, 1].map(p => { let s = 0; for (let t = 0; t < 28; t++) s += touchOf(p * 28 + t); return s; });
  const busy = !!(S.state && S.state.current && ["closing", "hold", "opening"].includes(S.state.current.phase));
  el.parentElement.querySelectorAll(".padlbl").forEach((e, p) => e.classList.toggle("touch", tot[p] > 0 && !busy));
  if (!TB.now) { el.textContent = "No TSF data"; return; }
  if (busy) { el.textContent = "Gripping"; return; }
  const big = tot[0] > tot[1] ? 0 : 1;
  el.innerHTML = tot[0] + tot[1] === 0 ? "Press a fingertip: its pad lights up here"
    : `<b>Finger ${big}</b> pressed` + (Math.min(...tot) > .25 * Math.max(...tot) ? " (both)" : "");
}

/* --------------------------------------------------------------- live --- */
/* The TSF now, on the Results tab, raw and calibrated. Each tick brings "now",
   the mean of the 56 counts over the last 0.1 s. The baseline is the mean of
   ZERO_TICKS ticks with nothing touching the pads: taken by itself on the
   first frames, and again with the Zero button. The calibration is the
   selected session's calibration file, gain method (_gain) or free K
   (_free_k), converted as calibrated_counts.py does (calibration.md,
   section 2.12). */
const STD_CMAX = 1200, STD_K = 6, ZERO_TICKS = 10, LOADED_MIN = 50;
const L = { now: null, base: null, zero: [], zeroAt: null, method: "gain", view: "count", hover: null, spread: false };   // load spread removal: experimental, off by default
function toStandard(c, f) {
  if (!f || !(c > 0)) return 0;
  if (c >= f.Cmax) return STD_CMAX;
  return STD_CMAX * f.K * c / (f.K * c + STD_K * (f.Cmax - c));
}
function liveTick(now) {
  L.now = now || null;
  if (!now || !L.zero) return;
  L.zero.push(now);
  if (L.zero.length >= ZERO_TICKS) {
    L.base = now.map((_, i) => L.zero.reduce((a, f) => a + f[i], 0) / L.zero.length);
    L.zero = null; L.zeroAt = new Date();
  }
}
$("lvZero").onclick = () => { L.zero = []; renderLive(); };
document.querySelectorAll("#lvMethod button").forEach(b => b.onclick = () => { L.method = b.dataset.v; document.querySelectorAll("#lvMethod button").forEach(x => x.setAttribute("aria-pressed", String(x === b))); renderLive(); });
document.querySelectorAll("#lvSpread button").forEach(b => b.onclick = () => { L.spread = b.dataset.v === "on"; document.querySelectorAll("#lvSpread button").forEach(x => x.setAttribute("aria-pressed", String(x === b))); renderLive(); });
document.querySelectorAll("#lvView button").forEach(b => b.onclick = () => { L.view = b.dataset.v; document.querySelectorAll("#lvView button").forEach(x => x.setAttribute("aria-pressed", String(x === b))); renderLive(); });
// facing, imbalance and the matching of the fingers to the session: match.js
for (const pad of [0, 1]) for (const id of ["lvR", "lvC"]) {
  const el = $(id + pad);
  el.onmouseover = e => { const c = e.target.closest("[data-t]"); L.hover = c ? pad * 28 + +c.dataset.t : null; renderLive(); };
  el.onmouseleave = () => { L.hover = null; renderLive(); };
}
/* Load spread, as calibrated_counts.remove_spread(): per pad and column the 7
   counts read m = (I + S) c, S from the S_m2 ... S_p2 columns of the file
   (shares of the taxels 2 rows up ... 2 rows down). Solved for c. */
const SPREAD_ROWS = [-2, -1, 1, 2];
const hasSpread = cal => !!cal && cal.some(pad => pad.some(f => f && f.S && f.S.some(v => v > 0)));
function removeSpread(m, cal) {
  const out = m.map(v => Math.max(0, v));
  for (let pad = 0; pad < 2; pad++) for (let col = 0; col < 4; col++) {
    const idx = Array.from({ length: 7 }, (_, r) => pad * 28 + r * 4 + col);
    const a = idx.map((_, r) => idx.map((__, q) => +(r === q))), b = idx.map(i => out[i]);
    idx.forEach((i, r) => { const S = cal[pad][r * 4 + col].S || []; SPREAD_ROWS.forEach((off, k) => { if (r + off >= 0 && r + off < 7) a[r][r + off] = S[k] || 0; }); });
    for (let p = 0; p < 7; p++) for (let r = p + 1; r < 7; r++) { const f = a[r][p] / a[p][p]; if (f) { for (let q = p; q < 7; q++) a[r][q] -= f * a[p][q]; b[r] -= f * b[p]; } }
    const c = new Array(7).fill(0);
    for (let r = 6; r >= 0; r--) { let s = b[r]; for (let q = r + 1; q < 7; q++) s -= a[r][q] * c[q]; c[r] = s / a[r][r]; }
    idx.forEach((i, r) => { out[i] = Math.max(0, c[r]); });
  }
  return out;
}
function spread(v) {
  if (v.length < 2) return null;
  const m = v.reduce((a, x) => a + x, 0) / v.length, sd = Math.sqrt(v.reduce((a, x) => a + (x - m) ** 2, 0) / (v.length - 1));
  return { m, cv: m > 0 ? sd / m * 100 : null };
}
/* Balance dial: the total counts of the two fingers. Both carry the same grip
   force, so equal totals put the needle at the top. Imbalance = larger total
   / smaller - 1; the needle leans to the finger with the larger total, by
   d = (t1 - t0) / (t0 + t1), full scale at d = 1/3 (one total twice the
   other). Zones by imbalance, named in the legend under the dials. */
const DIAL_ZONES = [[.05, "--ok", "balanced"], [.15, "--warn", "5 to 15 %"], [.30, "--serious", "15 to 30 %"], [Infinity, "--bad", "over 30 %"]];
const DIAL_FULL = 1 / 3;
const devToD = dev => isFinite(dev) ? dev / (2 + dev) : 1;  // imbalance -> d
function drawDial(cv, txtEl, t0, t1) {
  const { ctx, w, h } = fitCanvas(cv);
  const cx = w / 2, cy = h - 22, R = Math.min(w / 2 - 34, h - 40), th = 12;
  const ang = d => 1.5 * Math.PI + Math.max(-1, Math.min(1, d / DIAL_FULL)) * .5 * Math.PI;
  // zones, symmetric, with a 2 px surface gap between them
  let lo = 0;
  ctx.lineWidth = th; ctx.lineCap = "butt";
  for (const [dev, col] of DIAL_ZONES) {
    const a = devToD(lo), b = Math.min(DIAL_FULL, devToD(dev)), gap = 1 / R;
    ctx.strokeStyle = css(col); ctx.globalAlpha = .85;
    for (const s of [-1, 1]) {
      const a0 = ang(s * a), a1 = ang(s * b);
      ctx.beginPath(); ctx.arc(cx, cy, R, Math.min(a0, a1) + (a ? gap : 0), Math.max(a0, a1) - (b < DIAL_FULL ? gap : 0)); ctx.stroke();
    }
    ctx.globalAlpha = 1;
    lo = dev; if (b >= DIAL_FULL) break;
  }
  // ticks and labels: imbalance 0, 10 %, 25 %, 50 %, x2
  ctx.strokeStyle = css("--fg3"); ctx.fillStyle = css("--fg3"); ctx.lineWidth = 1;
  ctx.font = "10px " + css("--mono"); ctx.textAlign = "center"; ctx.textBaseline = "middle";
  for (const [dev, lab] of [[0, "0"], [.1, "10%"], [.25, "25%"], [.5, "50%"], [1, "×2"]]) for (const s of dev ? [-1, 1] : [1]) {
    const a = ang(s * devToD(dev)), c = Math.cos(a), si = Math.sin(a);
    ctx.beginPath(); ctx.moveTo(cx + c * (R - th / 2 - 3), cy + si * (R - th / 2 - 3)); ctx.lineTo(cx + c * (R - th / 2 - 8), cy + si * (R - th / 2 - 8)); ctx.stroke();
    ctx.fillText(lab, cx + c * (R + th / 2 + 12), cy + si * (R + th / 2 + 12));
  }
  // finger names at the two ends, coloured marker beside text ink
  ctx.font = "11px " + css("--sans"); ctx.textBaseline = "top";
  for (const [p, x] of [[0, cx - R], [1, cx + R]]) {
    ctx.fillStyle = css(p ? "--f1" : "--f0"); ctx.beginPath(); ctx.arc(x - 26, cy + 12, 3.5, 0, 7); ctx.fill();
    ctx.fillStyle = css("--fg2"); ctx.textAlign = "left"; ctx.fillText(`Finger ${p}`, x - 20, cy + 6);
  }
  const ok = t0 != null && t1 != null && t0 + t1 > 0;
  if (ok) {
    const a = ang((t1 - t0) / (t0 + t1));
    ctx.strokeStyle = css("--fg"); ctx.lineWidth = 2.5; ctx.lineCap = "round";
    ctx.beginPath(); ctx.moveTo(cx, cy); ctx.lineTo(cx + Math.cos(a) * (R - th / 2 - 4), cy + Math.sin(a) * (R - th / 2 - 4)); ctx.stroke();
  }
  ctx.fillStyle = css("--fg"); ctx.beginPath(); ctx.arc(cx, cy, 5, 0, 7); ctx.fill();
  if (!ok) { txtEl.innerHTML = "<b>–</b>no counts"; cv.title = ""; return; }
  const big = Math.max(t0, t1), small = Math.min(t0, t1), dev = small > 0 ? Math.round((big / small - 1) * 1000) / 1000 : Infinity;
  const zone = DIAL_ZONES.find(z => dev <= z[0]);
  const who = dev < .005 ? "equal totals" : `finger ${t1 > t0 ? 1 : 0} +${isFinite(dev) ? Math.round(dev * 100) + " %" : "∞"}`;
  txtEl.innerHTML = `<b>${t1 > 0 ? (t0 / t1).toFixed(2) : "–"}</b>${who} · <span style="color:var(--fg)">${zone[2]}</span>`;
  cv.title = `Finger 0 total ${Math.round(t0)}, finger 1 total ${Math.round(t1)}: ratio ${t1 > 0 ? (t0 / t1).toFixed(3) : "–"}, ${zone[2]}`;
}

function renderLive() {
  if (S.tab !== "results") return;
  const tsf = S.state && S.state.conn && S.state.conn.tsf, sess = D.sessions.find(x => x.name === D.name);
  const { swapped, diff } = liveMatch(tsf, sess);
  const file = L.method === "free" ? D.calFree : D.cal, cal = calForFingers(file, swapped), calName = L.method === "free" ? D.calFreeName : D.calName;
  const raw = L.now && L.base ? L.now.map((v, i) => v - L.base[i]) : null;
  const withSpread = hasSpread(cal);
  const direct = raw && cal && L.spread && withSpread ? removeSpread(raw, cal) : raw;
  const std = raw && cal ? direct.map((c, i) => toStandard(c, cal[i < 28 ? 0 : 1][i % 28])) : null;
  let sub = !L.now ? (tsf && tsf.ok ? "no frame from the TSF" : "no TSF connected")
    : !cal ? (D.name ? `this session has no ${L.method === "free" ? "free-K" : "gain"} calibration file: raw only` : "no session selected: raw only")
    : `calibrated with ${calName}` + (!withSpread ? " · no load spread in this file (full-pad or older session)" : L.spread ? " · load spread removed" : " · load spread kept");
  $("lvSub").innerHTML = esc(sub) + (cal && swapped ? ` · <span style="color:var(--fg)">fingers swapped since the session: each one uses its own calibration</span>` : "") + (cal && diff.length ? ` · <span style="color:var(--warn)">not the TSF of the session: ${esc(diff.join("; "))}</span>` : "");
  $("lvBase").textContent = L.zero ? `Taking the baseline… keep the pads free (${L.zero.length} / ${ZERO_TICKS})`
    : L.base ? `Baseline taken at ${L.zeroAt.toLocaleTimeString()}. Press Zero with nothing touching the pads to take it again.`
    : "Take the baseline with nothing touching the pads.";
  // one colour scale per side, so that the highest raw taxel and the highest
  // calibrated taxel get the same colour: the patterns compare, not the levels
  const top = v => Math.max(0, ...(v || []));
  const scaleR = Math.max(200, Math.ceil(top(raw) / 100) * 100);
  const scaleC = top(raw) > 0 && top(std) > 0 ? scaleR * top(std) / top(raw) : scaleR;
  // a pair of facing taxels counts as loaded when one of the two is, on the raw
  // counts, so that raw and calibrated show the same pairs
  const pairLoaded = i => Math.max(raw[i], raw[facing(i)]) > LOADED_MIN;
  const cell = (v, i, scale) => {
    const t = i % 28, at = `data-t="${t}"${L.hover === i || L.hover === facing(i) ? ' class="sel"' : ""}`;
    if (!v || (L.view === "balance" && !pairLoaded(i))) return `<div ${at} style="background:#2a2f3c;color:var(--fg3)">T${t}<b>–</b></div>`;
    if (L.view === "balance") {
      const a = Math.max(0, v[i]), b = Math.max(0, v[facing(i)]);
      if (Math.min(a, b) < 1) return `<div ${at} style="background:#2a2f3c;color:var(--fg3)">T${t}<b>–</b></div>`;
      const p = Math.round(signedImbalance(a, b) * 100);
      const txt = (p > 0 ? "+" : p < 0 ? "−" : "") + (Math.abs(p) > 999 ? ">999" : Math.abs(p));
      return `<div ${at} style="background:var(${DIAL_ZONES.find(z => imbalance(a, b) <= z[0])[1]})">T${t}<b>${txt} %</b></div>`;
    }
    const u = Math.min(1, Math.max(0, v[i] / scale));
    return `<div ${at} style="background:hsl(${210 - u * 170} ${25 + 40 * u}% ${20 + 44 * u}%);color:${u < .4 ? "var(--fg)" : "#10131c"}">T${t}<b>${Math.round(v[i])}</b></div>`;
  };
  for (const pad of [0, 1]) {
    $("lvR" + pad).innerHTML = Array.from({ length: 28 }, (_, t) => cell(raw, pad * 28 + t, scaleR)).join("");
    $("lvC" + pad).innerHTML = Array.from({ length: 28 }, (_, t) => cell(std, pad * 28 + t, scaleC)).join("");
  }
  // median over the pairs that have a balance on both sides, raw and calibrated
  const medPair = v => {
    const d = Array.from({ length: 28 }, (_, i) => i).filter(i => pairLoaded(i) && [raw, std].every(x => !x || Math.min(x[i], x[facing(i)]) >= 1))
      .map(i => imbalance(v[i], v[facing(i)])).sort((a, b) => a - b);
    if (!d.length) return "–";
    const m = d.length % 2 ? d[d.length >> 1] : (d[d.length / 2 - 1] + d[d.length / 2]) / 2;
    return Math.round(m * 100) + " %";
  };
  const loaded = raw ? raw.map((c, i) => c > LOADED_MIN ? i : -1).filter(i => i >= 0) : [];
  const r = spread(loaded.map(i => raw[i])), c = std ? spread(loaded.map(i => std[i])) : null;
  const pct = x => x && x.cv != null ? x.cv.toFixed(0) + " %" : "–";
  // total per finger, positive counts only (noise below the baseline left out):
  // both fingers carry the same grip force, so after calibration their totals
  // should be close when the contact covers about the same area on both pads
  const total = (v, pad) => v ? v.slice(pad * 28, pad * 28 + 28).reduce((a, x) => a + Math.max(0, x), 0) : null;
  const tR = [0, 1].map(p => total(raw, p)), tC = [0, 1].map(p => total(std, p));
  const sig = t => t == null ? "" : `Σ ${Math.round(t).toLocaleString("en-US").replace(/,/g, " ")}`;
  for (const p of [0, 1]) { $("lvSR" + p).textContent = sig(tR[p]); $("lvSC" + p).textContent = sig(tC[p]); }
  drawDial($("dialR"), $("dialRtxt"), tR[0], tR[1]);
  drawDial($("dialC"), $("dialCtxt"), tC[0], tC[1]);
  const ratio = t => t[0] != null && t[1] > 0 ? (t[0] / t[1]).toFixed(2) : "–";
  $("lvStats").innerHTML = (L.view === "count" ? `<span title="Each side has its own scale: the highest taxel of each has the same colour">Colour scale <b>raw 0 – ${scaleR}${std ? ` · calibrated 0 – ${Math.round(scaleC)}` : ""}</b> counts</span>` : "")
    + `<span>Loaded taxels (above ${LOADED_MIN} counts) <b>${loaded.length}</b></span>`
    + (r ? `<span>Raw mean <b>${r.m.toFixed(0)}</b> · spread <b>${pct(r)}</b></span>` : "")
    + (c ? `<span>Calibrated mean <b>${c.m.toFixed(0)}</b> · spread <b>${pct(c)}</b></span>` : "")
    + (raw ? `<span title="Total count of finger 0 divided by finger 1. Both fingers carry the same grip force: 1.00 is balanced, for contacts of about the same area on both pads">Balance finger 0 / finger 1 <b>raw ${ratio(tR)}</b>${std ? ` → <b>calibrated ${ratio(tC)}</b>` : ""}</span>` : "")
    + (raw ? `<span title="Median over the pairs of facing taxels with at least one above ${LOADED_MIN} raw counts and neither at zero: larger count / smaller - 1">Facing taxels, median imbalance <b>raw ${medPair(raw)}</b>${std ? ` → <b>calibrated ${medPair(std)}</b>` : ""}</span>` : "");
}

/* The median free-fit K of a session, for information (analysis.k_check). */
function kSpan(kc) {
  if (!kc) return "";
  if (kc.median == null) return `<span title="${esc(kc.text)}">Free-fit K <b>not measured</b> (forces too low)</span>`;
  return `<span title="${esc(kc.text)}">Median free-fit K <b>${kc.median.toFixed(1)} N</b></span>`;
}

/* ------------------------------------------------------------ results --- */
/* Browses the sessions saved in the data folder: /api/sessions lists them,
   then the tab reads points.csv and the calibration CSV of the one chosen,
   both served under /data/<session>/. The session that just ended is
   selected when a collection finishes. D.cal: the calibration file's 56
   rows, used by the live panel; null without a calibration file. */
const D = { sessions: [], name: null, pts: [], fits: null, cal: null, calName: "", calFree: null, calFreeName: "", positions: [], colorBy: "line", mapKey: "Cmax", sel: { pad: 0, taxel: 13 } };
const FILE_DESC = {
  report: "Raw data report: pad map, count vs force per taxel with its fit, load and unload per speed, envelopes, residual map",
  calibration_csv: "Calibration, gain method (K fixed at 6 N, recommended): a per-taxel table as CSV, with the force curve and the load spread", calibration_inc: "The same table as a C++ initialiser, and the load spread array",
  calibration_free_csv: "Calibration, free-K method (Cmax and K per taxel): a per-taxel table as CSV, with the force curve and the load spread", calibration_free_inc: "The same table as a C++ initialiser, and the load spread array",
  fits: "Fit of every taxel, with its free-fit K",
  points: "Extracted count-to-force points, one row per taxel and grip", grips: "One row per grip: times, contact, flags",
  raw: "Every TSF frame and gripper status of every grip", session: "Setup, serials, plan, timing, summary",
};

function parseCsv(text) {
  const lines = text.split(/\r?\n/).filter(l => l && !l.startsWith("#"));
  const head = lines.shift().split(",");
  return lines.map(l => { const v = l.split(","), o = {}; head.forEach((h, i) => o[h] = v[i]); return o; });
}
const spreadOf = r => ["S_m2", "S_m1", "S_p1", "S_p2"].map(k => +(r[k] || 0));
function spreadKpi() {
  if (!hasSpread(D.cal)) return `<span title="Measured on the line grips; a full-pad session or a file written before the load spread cannot remove it">Load spread <b>not in the calibration file</b></span>`;
  const med = pad => { const v = Array.from({ length: 28 }, (_, t) => nextRowSpread(pad, t)).filter(x => x != null).sort((a, b) => a - b); return v.length ? v[v.length >> 1] : 0; };
  return `<span title="Median share of the next row's count a taxel reads, removed before the taxel formula (calibration.md 2.12)">Load spread, next row <b>F0 ${Math.round(med(0) * 100)} % · F1 ${Math.round(med(1) * 100)} %</b></span>`;
}
const socksName = s => s === "full" ? "full pad" : s === "line" ? "one line" : s || "–";
async function loadSessions() {
  try { D.sessions = await (await fetch("/api/sessions", { cache: "no-store" })).json(); } catch (e) { D.sessions = []; }
  const sel = $("dSession");
  sel.innerHTML = D.sessions.map(x => `<option value="${esc(x.name)}">${esc(x.name)} · ${esc(socksName(x.socks))}${x.outcome && x.outcome !== "done" ? " · " + esc(x.outcome) : ""}</option>`).join("");
  $("dEmpty").hidden = D.sessions.length > 0;
  if (!D.sessions.length) { $("dBody").hidden = true; $("dKpis").innerHTML = ""; $("dReport").hidden = $("dFolder").hidden = true; D.name = null; D.cal = null; renderLive(); return; }
  const want = D.name || decodeURIComponent((location.hash.match(/^#(?:data|results)=(.+)$/) || [])[1] || "");
  const keep = D.sessions.find(x => x.name === want) ? want : D.sessions[0].name;
  sel.value = keep;
  await loadSession(keep, keep !== D.name);
}
async function loadSession(name, fresh = true) {
  const s = D.sessions.find(x => x.name === name); if (!s) return;
  const base = `/data/${encodeURIComponent(name)}/`;
  try {
    D.pts = parseCsv(await (await fetch(base + "points.csv", { cache: "no-store" })).text()).map(r => ({
      grip: +r.grip, position: r.position, speed: +r.speed, pad: +r.pad, taxel: +r.taxel, F: +r.force_per_taxel_N, c: +r.count, out: r.outlier === "1" }));
  } catch (e) { D.pts = []; }
  D.fits = null; D.cal = null; D.calName = ""; D.calFree = null; D.calFreeName = "";
  if (s.calibration_free) {
    try {
      const fits = [Array(28).fill(null), Array(28).fill(null)];
      for (const r of parseCsv(await (await fetch(base + encodeURIComponent(s.calibration_free), { cache: "no-store" })).text()))
        fits[+r.pad][+r.taxel] = { Cmax: +r.Cmax, K: +r.K, S: spreadOf(r) };
      D.calFree = fits; D.calFreeName = s.calibration_free;
    } catch (e) { D.calFree = null; }
  }
  if (s.fits) {
    try {
      const fits = [Array(28).fill(null), Array(28).fill(null)];
      for (const r of parseCsv(await (await fetch(base + "fits.csv", { cache: "no-store" })).text()))
        if (r.Cmax !== "") fits[+r.pad][+r.taxel] = { Cmax: +r.Cmax, K: +r.K, K_free: r.K_free === "" ? null : +r.K_free, f_min: 0, f_max: 0,
          filled: r.filled === undefined ? undefined : r.filled === "1" };
      D.fits = fits;
    } catch (e) { D.fits = null; }
  }
  if (s.calibration) {
    try {
      const fits = [Array(28).fill(null), Array(28).fill(null)];
      for (const r of parseCsv(await (await fetch(base + encodeURIComponent(s.calibration), { cache: "no-store" })).text())) {
        const old = D.fits && D.fits[+r.pad][+r.taxel];
        fits[+r.pad][+r.taxel] = { Cmax: +r.Cmax, K: +r.K, K_free: old ? old.K_free : null, f_min: +r.f_min, f_max: +r.f_max, S: spreadOf(r), filled: old ? old.filled : undefined };
      }
      D.fits = fits; D.cal = fits; D.calName = s.calibration;
    } catch (e) { D.fits = null; }
  }
  // filled (the pad median in the calibration file): as fits.csv says; older sessions without
  // that column fall back on "no kept point" (the server also fills taxels with too few points)
  if (D.fits) for (const pad of [0, 1]) for (let t = 0; t < 28; t++) {
    const f = D.fits[pad][t]; if (f && f.filled === undefined) f.filled = !D.pts.some(p => p.pad === pad && p.taxel === t && !p.out);
  }
  D.name = name;
  D.positions = [...new Set(D.pts.map(p => p.position))];
  if (fresh) { const first = D.pts.find(p => !p.out); if (first) D.sel = { pad: first.pad, taxel: first.taxel }; }
  $("dReport").hidden = !s.report; if (s.report) $("dReport").href = base + "report.html";
  $("dFolder").hidden = false;
  const nOut = D.pts.filter(p => p.out).length, grips = new Set(D.pts.map(p => p.grip)).size;
  const fitted = D.fits ? D.fits.flat().filter(f => f && !f.filled).length : 0;
  $("dKpis").innerHTML = `<span>Sensor <b>${esc(s.sensor || "–")}</b></span><span>Fingers <b>${esc((s.fingers || []).map(f => f || "?").join(", "))}</b></span>`
    + (s.hub_serial && !String(s.sensor).includes(s.hub_serial) ? `<span>Hub <b>${esc(s.hub_serial)}</b></span>` : "") + (s.gripper_serial ? `<span>Gripper <b>${esc(s.gripper_serial)}</b></span>` : "")
    + `<span>Started <b>${esc(String(s.started || "–").replace("T", " "))}</b></span><span>Socks <b>${esc(socksName(s.socks))}</b></span>`
    + `<span>Grips used <b>${grips}</b></span><span>Points <b>${D.pts.length}</b></span><span>Left out <b>${nOut}</b></span>`
    + `<span${D.fits ? "" : ' class="warn"'}>Taxels fitted <b>${D.fits ? fitted + " / 56" : "no calibration file"}</b></span>`
    + (s.fit_method ? `<span>Fit shown <b>${s.fit_method === "free" ? "free K" : "gain (K fixed at 6 N)"}</b></span>` : "")
    + kSpan(s.k_check);
  const sum = s.summary;
  if (sum) $("dKpis").innerHTML += (sum.filled && sum.filled.length ? `<span class="warn">Filled with the pad median <b>${esc(sum.filled.join(", "))}</b></span>` : "")
    + (sum.early ? `<span class="warn">Started before the baseline settled <b>${sum.early}</b> (left out)</span>` : "")
    + `<span>Flagged grips <b>${sum.flagged}</b></span>`
    + (spreadKpi() || "")
    + (sum.force_curve && sum.force_curve.gain ? `<span title="Standard count of the gain method = Cmax·F / (F + K): to estimate a force, F = K·c / (Cmax − c) (calibration.md 2.12)">Force curve, gain <b>${sum.force_curve.gain.Cmax.toFixed(0)}·F / (F + ${sum.force_curve.gain.K.toFixed(2)})</b></span>` : "");
  const files = s.files || {};
  $("outDir").textContent = name;
  $("files").innerHTML = Object.entries(FILE_DESC).filter(([k]) => files[k]).map(([k, d]) => {
    const f = files[k], link = k === "raw" ? "" : `<a class="btn ghost" href="${base}${encodeURIComponent(f)}" target="_blank" rel="noopener">Open</a>`;
    return `<li><span class="p">${esc(f)}<small>${d}</small></span>${link}</li>`;
  }).join("") + (files.calibration_csv || s.calibration ? "" : `<li><span class="p" style="color:var(--warn)">No calibration file<small>No taxel could be fitted on a pad. See the report.</small></span></li>`);
  $("dT0").textContent = `Finger 0 · ${(s.fingers || [])[0] || ""}`; $("dT1").textContent = `Finger 1 · ${(s.fingers || [])[1] || ""}`;
  $("dBody").hidden = false;
  renderData();
}
function dRanges() {
  let xMax = 5, yMax = 200;
  for (const p of D.pts) { xMax = Math.max(xMax, p.F); yMax = Math.max(yMax, p.c); }
  return { xMax: Math.ceil(xMax * 1.05 / 5) * 5, yMax: Math.ceil(yMax * 1.1 / 200) * 200 };
}
function curve(ctx, X, Y, f, F0, F1) { ctx.beginPath(); for (let k = 0; k <= 80; k++) { const F = F0 + (F1 - F0) * k / 80; k ? ctx.lineTo(X(F), Y(model(f, F))) : ctx.moveTo(X(F), Y(model(f, F))); } ctx.stroke(); }
function xMark(ctx, x, y, r) { ctx.beginPath(); ctx.moveTo(x - r, y - r); ctx.lineTo(x + r, y + r); ctx.moveTo(x + r, y - r); ctx.lineTo(x - r, y + r); ctx.stroke(); }
function renderData() {
  if (S.tab !== "results" || !D.name) return;
  const { xMax, yMax } = dRanges(), npos = Math.max(1, D.positions.length), showOut = $("dShowOut").checked;
  for (const pad of [0, 1]) {
    const { ctx, w, h } = fitCanvas($("dsc" + pad)), box = { L: 50, T: 8, W: w - 60, H: h - 38 };
    const X = v => box.L + v / xMax * box.W, Y = v => box.T + box.H - Math.max(0, v) / yMax * box.H;
    axes(ctx, box, xMax, yMax, "Force per loaded taxel (N)", "Count at end of hold");
    if ($("dShowFit").checked && D.fits) {
      ctx.lineWidth = .9; ctx.strokeStyle = "rgba(200,205,220,.45)";
      for (const f of D.fits[pad]) if (f && !f.filled) curve(ctx, X, Y, f, 0, f.f_max);
    }
    let n = 0, no = 0;
    for (const p of D.pts) {
      if (p.pad !== pad) continue;
      if (p.out) { no++; continue; }
      n++; ctx.fillStyle = D.colorBy === "line" ? posHue(D.positions.indexOf(p.position), npos) : colHue(p.taxel & 3); ctx.globalAlpha = .75;
      ctx.beginPath(); ctx.arc(X(p.F), Y(p.c), 2.3, 0, 7); ctx.fill();
    }
    ctx.globalAlpha = 1;
    if (showOut) { ctx.strokeStyle = css("--fg"); ctx.lineWidth = 1.5; for (const p of D.pts) if (p.pad === pad && p.out) xMark(ctx, X(p.F), Y(p.c), 3); }
    $("dN" + pad).textContent = `${n} kept · ${no} left out`;
  }
  $("dLegend").innerHTML = (D.colorBy === "line"
    ? D.positions.map((name, i) => `<span><i class="dot" style="background:${posHue(i, npos)}"></i>${esc(name)}</span>`).join("")
    : [0, 1, 2, 3].map(c => `<span><i class="dot" style="background:${colHue(c)}"></i>Column ${c}</span>`).join(""))
    + (showOut ? `<span><i class="dot xmark" style="color:var(--fg)"></i>Left out of the fit</span>` : "") + (D.fits ? `<span><i class="bg-fg3"></i>Fitted formula of each taxel</span>` : "");
  drawDataMaps(); drawDataTaxel(); drawDataDists();
}
function drawDataDists() {
  const fitted = pad => D.fits ? D.fits[pad].filter(f => f && !f.filled) : [];
  const s = D.sessions.find(x => x.name === D.name);
  $("distCsub").textContent = s && s.fit_method === "free" ? "free K" : "gain method, K fixed at 6 N, as in the calibration file";
  drawDist($("distC"), [0, 1].map(p => fitted(p).map(f => f.Cmax)), "Cmax (counts)", $("distCleg"));
  drawDist($("distK"), [0, 1].map(p => fitted(p).map(f => f.K_free ?? f.K)), "K (N)", $("distKleg"), 2);
}
const MAP_DEF = {
  Cmax: "<b>Cmax</b>: the count the taxel tends to at very high force, from the fit of its points (the gain is 1200 / Cmax).",
  K_free: "<b>Free-fit K</b>: the force (N) at which the taxel reads half of its Cmax, with K free in the fit. Information only: the calibration fixes K at 6 N.",
  spread: "<b>Load spread</b>: when the line presses the row next to this taxel, the taxel also reads this share of that row's count. Mean of the row above and the row below (one of them on rows 0 and 6). The calibration removes it before the taxel formula (calibration.md 2.12).",
  out: "<b>Left out</b>: the number of points of the taxel left out of its fit: too far from the fitted curve, or from a grip started before the counts were back to the baseline.",
};
function drawDataMaps() {
  $("dMapDef").innerHTML = MAP_DEF[D.mapKey] || "";
  const key = D.mapKey, nOut = (pad, t) => D.pts.filter(p => p.pad === pad && p.taxel === t && p.out).length;
  const val = (pad, t) => key === "out" ? nOut(pad, t) : key === "spread" ? nextRowSpread(pad, t)
    : D.fits && D.fits[pad][t] ? D.fits[pad][t][key] : null;
  const all = [];
  for (const pad of [0, 1]) for (let t = 0; t < 28; t++) { const f = D.fits && D.fits[pad][t]; if (key === "out" || key === "spread" || (f && !f.filled)) all.push(val(pad, t)); }
  // colours on the 10th-90th percentile, so one runaway fit does not flatten the others
  const srt = all.filter(v => v != null).sort((a, b) => a - b), q = p => srt.length ? srt[Math.round(p * (srt.length - 1))] : 0;
  const lo = key === "out" || key === "spread" ? 0 : q(.1), hi = key === "out" ? Math.max(1, q(1)) : key === "spread" ? Math.max(.05, q(1)) : q(.9);
  const short = v => Math.abs(v) >= 10000 ? Math.round(v / 1000) + "k" : Math.round(v);
  for (const pad of [0, 1]) {
    const el = $("dmap" + pad);
    el.innerHTML = Array.from({ length: 28 }, (_, t) => {
      const f = D.fits && D.fits[pad][t], v = val(pad, t), u = v == null || hi === lo ? 0 : Math.min(1, Math.max(0, (v - lo) / (hi - lo)));
      const cls = [f && f.filled ? "filled" : "", D.sel.pad === pad && D.sel.taxel === t ? "sel" : ""].join(" ").trim();
      const bg = v == null ? "#333" : key === "out" ? (v ? `hsl(4 75% ${78 - u * 22}%)` : "hsl(220 15% 70%)") : `hsl(${210 - u * 170} 65% ${62 + u * 6}%)`;
      const txt = v == null ? "–" : key === "spread" ? Math.round(v * 100) + " %" : key.startsWith("K") ? (v >= 100 ? short(v) : v.toFixed(1)) : short(v);
      return `<div class="${cls}" data-t="${t}" style="background:${bg}" title="Finger ${pad}, taxel ${t}">T${t}<b>${txt}</b></div>`;
    }).join("");
    el.querySelectorAll("div[data-t]").forEach(d => d.onclick = () => { D.sel = { pad, taxel: +d.dataset.t }; drawDataMaps(); drawDataTaxel(); });
  }
}
// load spread of a taxel in the calibration file: mean share of the next row
// (above and below; one of them on rows 0 and 6); null without spread
function nextRowSpread(pad, t) {
  const f = D.cal && D.cal[pad][t]; if (!hasSpread(D.cal) || !f || !f.S) return null;
  const r = t >> 2, v = [];
  if (r > 0) v.push(f.S[1]); if (r < 6) v.push(f.S[2]);
  return v.reduce((a, x) => a + x, 0) / v.length;
}
function drawDataTaxel() {
  const { pad, taxel } = D.sel, pts = D.pts.filter(p => p.pad === pad && p.taxel === taxel), f = D.fits && D.fits[pad][taxel];
  const { xMax, yMax } = dRanges();
  const { ctx, w, h } = fitCanvas($("dtax")), box = { L: 50, T: 8, W: w - 60, H: h - 38 };
  const X = v => box.L + v / xMax * box.W, Y = v => box.T + box.H - Math.max(0, v) / yMax * box.H;
  const kept = pts.filter(p => !p.out), out = pts.filter(p => p.out);
  const fmin = kept.length ? Math.min(...kept.map(p => p.F)) : 0;
  if (fmin > 0) { ctx.fillStyle = "rgba(160,170,200,.08)"; ctx.fillRect(X(0), box.T, X(fmin) - X(0), box.H); }
  axes(ctx, box, xMax, yMax, "Force per loaded taxel (N)", "Count at end of hold");
  if (f) { ctx.strokeStyle = css("--fg"); ctx.lineWidth = 2; curve(ctx, X, Y, f, 0, xMax); }
  ctx.fillStyle = css(pad ? "--f1" : "--f0"); ctx.globalAlpha = .85;
  for (const p of kept) { ctx.beginPath(); ctx.arc(X(p.F), Y(p.c), 3, 0, 7); ctx.fill(); }
  ctx.globalAlpha = 1; ctx.strokeStyle = css("--bad"); ctx.lineWidth = 1.7;
  for (const p of out) xMark(ctx, X(p.F), Y(p.c), 4);
  const rms = f && kept.length ? Math.sqrt(kept.reduce((a, p) => a + (p.c - model(f, p.F)) ** 2, 0) / kept.length) : null;
  $("dTaxT").textContent = `Finger ${pad}, taxel ${taxel} (row ${taxel >> 2}, column ${taxel & 3})`;
  $("dTaxP").textContent = !f ? "no fit" : f.filled ? "no points: pad median used"
    : `Cmax ${f.Cmax.toFixed(0)} · K ${f.K.toFixed(2)} N${f.K_free == null ? "" : ` (free fit ${f.K_free.toFixed(2)} N)`} · rms ${rms == null ? "–" : rms.toFixed(0)} · ${kept.length} kept, ${out.length} left out`
      + (f.S && hasSpread(D.cal) ? ` · spread from rows −2, −1, +1, +2: ${f.S.map(v => Math.round(v * 100) + " %").join(", ")}` : "");
}
$("dSession").onchange = e => loadSession(e.target.value);
$("dRefresh").onclick = () => loadSessions();
$("dFolder").onclick = () => { if (D.name) send("open_folder", { name: D.name }); };
$("dShowFit").onchange = $("dShowOut").onchange = () => renderData();
document.querySelectorAll("#dColorSeg button").forEach(b => b.onclick = () => { D.colorBy = b.dataset.v; document.querySelectorAll("#dColorSeg button").forEach(x => x.setAttribute("aria-pressed", String(x === b))); renderData(); });
document.querySelectorAll("#dMapSeg button").forEach(b => b.onclick = () => { D.mapKey = b.dataset.v; document.querySelectorAll("#dMapSeg button").forEach(x => x.setAttribute("aria-pressed", String(x === b))); drawDataMaps(); });

/* ------------------------------------------------------ force profile --- */
/* The Force profile tab: a load cell between the line indenters, read by a
   Phidget bridge, gives the grip force of each line and speed; the runner
   writes the profile (force_profiles/2F-85_<serial>.csv) when the run ends. */
const FREE = ph => ["setup", "done", "stopped", "error"].includes(ph);
let fpTyped = false;    // a gripper serial typed on this tab is kept
$("fp-gser").addEventListener("input", e => { fpTyped = !!e.target.value.trim(); });
$("fp-rep").addEventListener("input", () => fpEstimate());
$("fgZero").onclick = () => send("gauge_zero");
$("fgDetect").onclick = () => send("gauge_detect", { serial: $("fgSerial").value.trim(), channel: $("fgChannel").value });
$("fgRated").onclick = () => send("gauge_rated", { capacity_n: $("fgCap").value, output_mv_v: $("fgOut").value });
$("fgCal").onclick = () => send("gauge_mass", { mass_kg: $("fgMass").value });
$("fp-start").onclick = () => send("start_profile", { repeats: +$("fp-rep").value || 5, gripper_serial: $("fp-gser").value.trim(),
  hub_serial: $("s-hser").value.trim(), fingers: [$("s-f0ser").value.trim(), $("s-f1ser").value.trim()], ...S.timing });
$("fpCmp").onchange = () => drawProfileCurve();
function fpEstimate() {
  const t = S.timing, reps = Math.max(1, +$("fp-rep").value || 5), n = 7 * 11 * reps;
  const grip = t.baseline_s + 1.8 + t.hold_s + t.wait_min_s, s = n * grip + 7 * 45;
  $("fp-est").textContent = "≈ " + hm(s); $("fp-estd").textContent = `${n} grips × ~${grip.toFixed(1)} s + 7 indenter placements`;
}
/* The live load cell force, trimmed at 0 within the noise around it so the
   reading doesn't flicker between 0.0 and -0.0. A pull beyond the noise (load
   cell the wrong way round, zero drifted) still shows as negative. */
const fN = f => `${(f < 0 && f > -1 ? 0 : f).toFixed(1)} N`;
function renderGauge() {
  const st = S.state, g = st.gauge || {}, c = g.cfg || {};
  const led = $("ledGauge");
  led.className = "led " + (g.ok && g.streaming && g.ready ? "ok" : g.ok ? "warn" : "");
  $("hdrGauge").textContent = !g.ok ? "not found" : !g.streaming ? "no data" : g.force != null ? fN(g.force) : "no gain";
  $("fgSub").textContent = g.ok ? (g.streaming ? "streaming" : "no data") : "";
  $("fgNow").textContent = !g.ok || !g.streaming ? "–" : g.force != null ? fN(g.force) : c.zero_ratio == null && g.ready ? "press Zero" : "set the gain";
  $("fgRatio").textContent = g.ratio != null ? `${(g.ratio * 1000).toFixed(4)} mV/V` : "";
  $("fgDev").textContent = g.ok ? `${g.name || "Phidget"}${g.serial ? " · serial " + g.serial : ""} · channel ${g.channel ?? 0}` : (g.error || "not found");
  $("fgGain").textContent = g.ready ? `${Math.round(c.gain_N_per_VV).toLocaleString("en-US").replace(/,/g, " ")} N per V/V · ${c.method || ""}${c.calibrated && c.calibrated !== "simulated" ? " · " + c.calibrated.replace("T", " ") : ""}` : "not set: see below";
  const m = $("fgMsg"); m.textContent = g.msg ? g.msg.text : ""; m.className = "note" + (g.msg ? (g.msg.ok ? " ok" : " bad") : "");
  const free = FREE(st.phase);
  $("fgDetect").disabled = !free;
  $("fgZero").disabled = !g.ok || !g.streaming;
  $("fgCal").disabled = !g.ok || !g.streaming || !(free || st.mode !== "profile");
  $("fgRated").disabled = !(free || st.mode !== "profile");
  if (!$("fgSerial").value && document.activeElement !== $("fgSerial") && c.phidget_serial) $("fgSerial").value = c.phidget_serial;
  // the plan
  const gr = st.conn.gripper, tsf = st.conn.tsf;
  if (!fpTyped && document.activeElement !== $("fp-gser")) $("fp-gser").value = gr.serial || $("s-gser").value || "";
  $("fp-fingers").textContent = (tsf.fingers || []).some(Boolean) ? tsf.fingers.map(f => f || "?").join(", ") : "not reported (the TSF is not needed)";
  const why = !free ? "A run is in progress." : !g.ok ? "Connect the load cell first (Detect again)." : !g.streaming ? "The load cell sends no data."
    : !g.ready ? "Set the gain of the load cell first." : !gr.ok ? "Connect the gripper first (Static calibration tab)." : !gr.activated ? "Activate the gripper first, jaws empty." : "";
  $("fp-start").disabled = !!why; $("fp-why").textContent = why;
}
/* The gripper panel of the Force profile tab: like the one of the Results tab,
   and also while a profile run waits for the operator or is paused, to hold
   the load cell while placing it on the line. */
for (const id of ["fpgPos", "fpgSpd", "fpgFrc"]) $(id).oninput = () => { $(id + "V").textContent = $(id).value; };
const fpgMove = pos => { $("fpgPos").value = pos; $("fpgPosV").textContent = pos; send("move", { position: pos, speed: +$("fpgSpd").value, force: +$("fpgFrc").value }); };
$("fpgOpen").onclick = () => fpgMove(0);
$("fpgClose").onclick = () => fpgMove(255);
$("fpgGo").onclick = () => fpgMove(+$("fpgPos").value);
$("fpgAct").onclick = () => send("activate");
// a step starts from where the gripper was last sent (gPR), not from the slider: after
// a reload, or a move from another tab, the slider can be far from the gripper
const fpgTarget = () => { const gs = S.state && S.state.conn.gripper.status || {}; return gs.gPR ?? +$("fpgPos").value; };
document.querySelectorAll("#fpgPanel .jog button").forEach(b => b.onclick = () => fpgMove(Math.max(0, Math.min(255, fpgTarget() + +b.dataset.step))));
let fpgSynced = false;      // the slider starts at the gripper's position once per page load
function renderProfileGripper() {
  const st = S.state, g = st.conn.gripper, gs = g.status || {};
  const free = FREE(st.phase), waiting = st.mode === "profile" && ["waiting", "paused"].includes(st.phase);
  const why = !g.ok ? "No gripper connected." : g.activating ? "Activating… the fingers open and close fully."
    : !free && !waiting ? (st.mode === "profile" ? "A grip is running: the run moves the gripper. Pause it to move the gripper." : "A calibration is running: the gripper is controlled by it.")
    : !g.activated ? "Activate the gripper first, jaws empty." : "";
  $("fpgState").textContent = why || g.error || "";     // only when something blocks the controls
  if (!fpgSynced && gs.gPR != null) { fpgSynced = true; $("fpgPos").value = gs.gPR; $("fpgPosV").textContent = gs.gPR; }
  $("fpgAct").disabled = !g.ok || !free || g.activating;    // activation moves the jaws fully: not with the load cell placed
  $("fpgAct").textContent = g.activated ? "Activate again" : "Activate";
  for (const b of $("fpgPanel").querySelectorAll(".op-actions button")) b.disabled = !!why;
}
function pGrips() { return S.porder.map(i => S.pgrips.get(i)).filter(g => g && !g.discarded); }
// {"L3": {rSP: {median, n}}} of the kept grips, as force_profile.table
function pTable() {
  const by = {};
  for (const g of pGrips()) if (g.ok) ((by["L" + g.position] ||= {})[g.speed] ||= []).push(g.force);
  const out = {};
  for (const [l, cells] of Object.entries(by)) { out[l] = {}; for (const [s, v] of Object.entries(cells)) out[l][s] = { median: median(v), n: v.length }; }
  return out;
}
const lineHue = k => posHue(k, 7);
function drawProfileTrace() {
  const st = S.state, cfg = S.timing, P = S.trace.p;
  const cur = st.mode === "profile" && st.current ? st.current : null;
  const last = S.porder.length ? S.pgrips.get(S.porder[S.porder.length - 1]) : null;
  const g = cur || last;
  const { ctx, w, h } = fitCanvas($("fpTrace")), box = { L: 46, T: 8, W: w - 56, H: h - 36 };
  const t0 = g && g.t_close ? g.t_close - cfg.baseline_s : P.length ? P[0][0] : 0;
  const XMAX = Math.max(Math.ceil(cfg.baseline_s + 2.5 + cfg.hold_s + cfg.wait_min_s), P.length ? Math.ceil(P[P.length - 1][0] - t0 + .5) : 0);
  let yMax = 10; for (const q of P) yMax = Math.max(yMax, q[1]);
  const ys = niceStep(yMax * 1.1, 4); yMax = Math.ceil(yMax * 1.1 / ys) * ys;
  const X = v => box.L + Math.max(0, Math.min(XMAX, v - t0)) / XMAX * box.W, Y = v => box.T + box.H - Math.max(-yMax * .05, v) / yMax * box.H;
  if (g && g.t_close) { ctx.fillStyle = "rgba(160,170,200,.12)"; ctx.fillRect(X(g.t_close - cfg.baseline_s), box.T, X(g.t_close) - X(g.t_close - cfg.baseline_s), box.H); }
  const rd = g && g.t_contact ? [g.t_contact + cfg.hold_s - cfg.read_s, g.t_contact + cfg.hold_s] : null;
  if (rd && (!cur || st.now > rd[0])) { ctx.fillStyle = "rgba(233,69,96,.2)"; ctx.fillRect(X(rd[0]), box.T, X(Math.min(rd[1], cur ? st.now : rd[1])) - X(rd[0]), box.H); }
  axes(ctx, box, XMAX, yMax, "Time since grip start (s)", "Force (N)", { xstep: 1, ystep: ys });
  ctx.strokeStyle = css("--f0"); ctx.lineWidth = 1.8; ctx.lineJoin = "round"; ctx.beginPath();
  P.forEach((q, i) => ctx[i ? "lineTo" : "moveTo"](X(q[0]), Y(q[1]))); ctx.stroke();
  if (!cur && last && last.force != null && rd) {
    ctx.strokeStyle = css("--ok"); ctx.lineWidth = 4; ctx.beginPath(); ctx.moveTo(X(rd[0]), Y(last.force)); ctx.lineTo(X(rd[1]), Y(last.force)); ctx.stroke();
    ctx.fillStyle = css("--fg"); ctx.font = "600 12px " + css("--mono"); ctx.textAlign = "right"; ctx.textBaseline = "bottom";
    ctx.fillText(`${last.force.toFixed(1)} N`, X(rd[0]) - 6, Y(last.force) - 4);
  }
  $("fpTraceSub").textContent = g ? `${cur ? "current" : "last"} grip ${g.index} · L${g.position} · rSP ${g.speed} · from the load cell's zero before the close` : "current grip, from the load cell's zero before the close";
}
function drawProfileCurve() {
  if (S.tab !== "profile") return;
  const grips = pGrips().filter(g => g.ok), tab = pTable();
  const cmp = $("fpCmp").checked ? S.profiles.find(x => x.name === $("s-profile").value && !x.error) : null;
  let yMax = 20; for (const g of grips) yMax = Math.max(yMax, g.force);
  if (cmp && cmp.line_forces) for (const r of Object.values(cmp.line_forces)) for (const [, f] of r) yMax = Math.max(yMax, f);
  else if (cmp) for (const r of cmp.rows) yMax = Math.max(yMax, ...r.slice(1));
  const ys = niceStep(yMax * 1.1, 5); yMax = Math.ceil(yMax * 1.1 / ys) * ys;
  const { ctx, w, h } = fitCanvas($("fpCurve")), box = { L: 50, T: 8, W: w - 60, H: h - 38 };
  const X = v => box.L + v / 250 * box.W, Y = v => box.T + box.H - Math.max(0, v) / yMax * box.H;
  axes(ctx, box, 250, yMax, "Speed rSP", "Grip force (N)", { xstep: 25, ystep: ys });
  if (cmp) {
    ctx.setLineDash([5, 4]); ctx.lineWidth = 1.2;
    const series = cmp.line_forces ? Object.entries(cmp.line_forces).map(([l, r]) => [+l.slice(1), r]) : [[null, cmp.rows.map(r => [r[0], r[1]])]];
    for (const [k, r] of series) {
      ctx.strokeStyle = k == null ? css("--fg3") : lineHue(k); ctx.globalAlpha = .55; ctx.beginPath();
      r.forEach(([s, f], i) => ctx[i ? "lineTo" : "moveTo"](X(s), Y(f))); ctx.stroke();
    }
    ctx.setLineDash([]); ctx.globalAlpha = 1;
  }
  for (const g of grips) {
    ctx.fillStyle = lineHue(g.position); ctx.globalAlpha = .6;
    ctx.beginPath(); ctx.arc(X(g.speed + (g.position - 3) * 1.2), Y(g.force), 2.4, 0, 7); ctx.fill();
  }
  ctx.globalAlpha = 1; ctx.lineWidth = 2;
  for (const [l, cells] of Object.entries(tab).sort()) {
    const pts = Object.entries(cells).map(([s, c]) => [+s, c.median]).sort((a, b) => a[0] - b[0]);
    ctx.strokeStyle = lineHue(+l.slice(1)); ctx.beginPath(); pts.forEach(([s, f], i) => ctx[i ? "lineTo" : "moveTo"](X(s), Y(f))); ctx.stroke();
  }
  $("fpCurveLeg").innerHTML = Array.from({ length: 7 }, (_, k) => `<span><i style="background:${lineHue(k)}"></i>L${k}${tab["L" + k] ? "" : " <span class='muted'>(not yet)</span>"}</span>`).join("")
    + (cmp ? `<span><i style="background:var(--fg3)"></i>${esc(cmp.name)} (dashed)</span>` : "");
}
function renderProfileTable() {
  const tab = pTable(), lines = Array.from({ length: 7 }, (_, k) => "L" + k);
  const full = l => tab[l] && SPEEDS.every(s => tab[l][s]);
  $("fpTabHead").innerHTML = `<tr><th class="n">rSP</th>${lines.map(l => `<th class="n"${full(l) ? "" : ' style="opacity:.55"'} title="${full(l) ? "every speed measured: saved" : "not every speed yet: left empty, estimated by the calibrator"}">${l}${full(l) ? " ✓" : ""}</th>`).join("")}</tr>`;
  $("fpTabRows").innerHTML = SPEEDS.map(s => `<tr><td class="n">${s}</td>${lines.map(l => {
    const c = tab[l] && tab[l][s];
    return `<td class="n"${full(l) ? "" : ' style="color:var(--fg3)"'}>${c ? `${c.median.toFixed(1)} <small class="muted">×${c.n}</small>` : "–"}</td>`;
  }).join("")}</tr>`).join("");
  const name = S.pDone ? S.pDone.profile : S.state.mode === "profile" && FREE(S.state.phase) ? S.state.profile_file : null;
  const box = $("fpDone"), html = name ? `<span class="muted">Saved as <b class="num">force_profiles/${esc(name)}.csv</b></span><button class="btn primary" id="fpUse">Use it for the static calibration</button>` : "";
  if (box.dataset.html !== html) {
    box.innerHTML = html; box.dataset.html = html;
    if (name) $("fpUse").onclick = () => { $("s-profile").value = name; renderProfile(); showTab("collect"); };
  }
}
function renderProfileLog() {
  const key = S.porder.length + ":" + pGrips().length;
  if (key === S.pLogKey) return;
  S.pLogKey = key;
  const reps = S.state.cfg && S.state.mode === "profile" ? S.state.cfg.repeats : 1;
  $("fpLog").innerHTML = S.porder.slice().reverse().map(i => S.pgrips.get(i)).filter(Boolean).map(g => {
    const chk = g.discarded ? `<span class="chipwarn">Redone</span>` : g.flags.length ? `<span class="chipbad">${esc(g.flags.join("; "))}</span>` : `<span class="chipok">OK</span>`;
    const n = v => v == null ? "–" : v.toFixed(1);
    return `<tr class="${g.discarded ? "gone" : ""}"><td class="num">${g.index}</td><td>L${g.position}</td><td class="n">${g.rep + 1}/${reps}</td><td class="n">${g.speed}</td><td class="n">${n(g.force)}</td><td class="n">${n(g.peak)}</td><td class="n">${g.contact_gpo ?? "–"}</td><td>${chk}</td></tr>`;
  }).join("");
}

/* ------------------------------------------------------------- render --- */
let lastHeavy = 0;
function render() {
  if (!S.state) return;
  renderSetup();
  renderGauge();
  if (S.tab === "collect") {
    renderOperator(); renderProgress(); renderGripper(); drawCountTime();
    const now = performance.now();
    if (now - lastHeavy > 900 || S.lastCount !== S.order.length) { lastHeavy = now; S.lastCount = S.order.length; drawScatter(); drawLiveDists(); renderLog(); }
  } else if (S.tab === "results") { renderLive(); renderGripperPanel(); }
  else if (S.tab === "profile") {
    renderOperator("fp-"); renderProgress("fp-"); renderProfileGripper(); drawProfileTrace();
    const key = `${S.porder.length}:${pGrips().length}:${S.pDone ? S.pDone.profile : ""}:${S.state.profile_file}`;
    if (S.lastPCount !== key) { S.lastPCount = key; S.pLogKey = null; drawProfileCurve(); renderProfileTable(); renderProfileLog(); }
  }
}
window.addEventListener("resize", () => { S.lastCount = -1; S.lastPCount = null; render(); renderData(); });
estimate();
fpEstimate();
connect();
if (/^#(data|results)/.test(location.hash)) showTab("results");
else if (/^#profile/.test(location.hash)) showTab("profile");
