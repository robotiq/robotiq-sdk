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
  tab: "setup",
  profiles: [], defaultProfile: "",
};

/* ------------------------------------------------------------ socket --- */
function connect() {
  const ws = new WebSocket(`ws://${location.hostname || "localhost"}:${(+location.port || 8090) + 1}`);
  S.ws = ws;
  ws.onopen = () => { $("hdrConn").hidden = true; };
  ws.onclose = () => { $("hdrConn").hidden = false; setTimeout(connect, 1500); };
  ws.onmessage = e => {
    const m = JSON.parse(e.data);
    if (m.type === "hello") {
      S.grips.clear(); S.order = []; S.fits = null; S.files = null; S.logKey = null;
      S.timing = m.timing;
      S.profiles = m.profiles || []; S.defaultProfile = m.default_profile || "";
      fillProfiles(m.profile); estimate();
      for (const ev of m.events) applyEvent(ev);
      S.state = m.state;
      fillFormFromState(true);
    } else if (m.type === "tick") {
      for (const ev of m.events) applyEvent(ev);
      S.state = m.state;
      applyLive(m.live);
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
  else if (ev.type === "results") { S.fits = ev.fits; S.files = ev.files; if (S.tab === "collect" && ev.outcome !== "error") showTab("results"); }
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
  S.tab = id;
  for (const v of ["setup", "collect", "results", "data"]) { $("view-" + v).hidden = v !== id; $("tab-" + v).setAttribute("aria-selected", String(v === id)); }
  if (id === "data") loadSessions(); else render();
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

/* -------------------------------------------------------------- setup --- */
function cfgFromForm() {
  return {
    socks: $("s-socks").value, repeats: +$("s-rep").value || 10,
    sensor: $("s-sensor").value.trim(), gripper_serial: $("s-gser").value.trim(),
    force_profile: $("s-profile").value || null,
    ...S.timing,     // standard timing, from the calibrator (calibration.md 2.4)
    wait_max_s: Math.max(S.timing.wait_min_s, +$("s-wait").value || S.timing.wait_max_s),
  };
}
function fillFormFromState(first) {
  const st = S.state; if (!st) return;
  const t = st.conn.tsf;
  if (!$("s-sensor").value && t.sensor) $("s-sensor").value = t.sensor;
  if (first && st.cfg) {
    const c = st.cfg;
    if (c.force_profile && S.profiles.some(p => p.name === c.force_profile && !p.error)) { $("s-profile").value = c.force_profile; renderProfile(); }
    $("s-socks").value = c.socks; $("s-rep").value = c.repeats; if (c.wait_max_s) $("s-wait").value = c.wait_max_s; $("s-sensor").value = c.sensor; $("s-gser").value = c.gripper_serial || "";
  }
  if (first && st.phase !== "setup") showTab(st.phase === "done" || st.phase === "stopped" ? "results" : "collect");
}
function estimate() {
  const c = cfgFromForm(), npos = c.socks === "full" ? 1 : 7, n = npos * 11 * c.repeats;
  // the wait after opening ends when the counts are back: typically ~1 s past the minimum
  const grip = c.baseline_s + 1.8 + c.hold_s + c.wait_min_s + 1.0, s = n * grip + npos * 45;
  $("s-est").textContent = "≈ " + hm(s); $("s-estd").textContent = `${n} grips × ~${grip.toFixed(1)} s + ${npos} sock placement${npos > 1 ? "s" : ""}`;
  $("s-lines").textContent = c.socks === "full" ? "1 position · full pad" : "All 7 · L0–L6";
}
["s-socks", "s-rep", "s-wait"].forEach(id => $(id).addEventListener("input", estimate));
$("s-manual").onchange = e => { $("s-tsfport").disabled = $("s-gport").disabled = !e.target.checked; };
$("detectBtn").onclick = () => send("detect", $("s-manual").checked ? { tsf_port: $("s-tsfport").value.trim() || null, gripper_port: $("s-gport").value.trim() || null } : {});
$("actBtn").onclick = () => send("activate");
$("startBtn").onclick = () => { send("start", cfgFromForm()); showTab("collect"); };

function fillProfiles(current) {
  const sel = $("s-profile"), keep = sel.value || current || S.defaultProfile;
  sel.innerHTML = S.profiles.map(p => `<option value="${esc(p.name)}"${p.error ? " disabled" : ""}>${esc(p.name)}${p.name === S.defaultProfile ? " (example)" : ""}${p.error ? " · unusable: " + esc(p.error) : ""}</option>`).join("");
  const ok = S.profiles.filter(p => !p.error);
  sel.value = ok.some(p => p.name === keep) ? keep : ok.length ? ok[0].name : "";
  renderProfile();
}
function renderProfile() {
  const p = S.profiles.find(x => x.name === $("s-profile").value), w = $("profWarn");
  const example = !!p && p.name === S.defaultProfile;
  w.className = "prof-warn" + (!p ? " bad" : example ? " example" : "");
  $("profTitle").textContent = !p ? "⚠ No usable force profile in force_profiles/. Add one (steps below) and reload the page."
    : example ? "⚠ This is the example profile, measured on one 2F-85 at Robotiq. It may not match your gripper."
    : `Profile ${p.name}: make sure it was measured on the gripper you calibrate with.`;
  $("profSub").textContent = p ? `force_profiles/${p.name}.csv` : "";
  $("profDesc").textContent = p ? p.description : "";
  // at the calibration speeds, interpolated linearly like the calibrator does
  const at = s => { const r = p.rows; if (s <= r[0][0]) return r[0][1]; for (let i = 1; i < r.length; i++) if (s <= r[i][0]) return r[i - 1][1] + (r[i][1] - r[i - 1][1]) * (s - r[i - 1][0]) / (r[i][0] - r[i - 1][0]); return r[r.length - 1][1]; };
  $("profRows").innerHTML = p ? SPEEDS.map(s => { const f = at(s); return `<tr><td class="n">${s}</td><td class="n">${f.toFixed(1)}</td><td class="n">${(f / 4).toFixed(1)}</td><td class="n">${(f / 28).toFixed(2)}</td></tr>`; }).join("") : "";
  if (S.state) renderSetup();
}
$("s-profile").addEventListener("change", renderProfile);

function renderSetup() {
  const st = S.state; if (!st) return;
  const t = st.conn.tsf, g = st.conn.gripper, gs = g.status || {};
  if ($("s-tsfport").disabled) { $("s-tsfport").value = t.port || ""; $("s-gport").value = g.port || ""; }
  $("connSub").textContent = st.conn.detecting ? "detecting…" : "";
  $("detectBtn").disabled = st.conn.detecting || !["setup", "done", "stopped", "error"].includes(st.phase);
  $("s-tsfinfo").textContent = t.ok ? `${t.sensor || "hub"} · firmware ${t.firmware || "?"} · fingers ${t.fingers.map(f => f || "?").join(", ")}` : (t.error || "not found");
  $("s-ginfo").textContent = g.ok ? `2F-85 · slave ID 9 · gSTA ${gs.gSTA ?? "?"}${gs.gFLT ? " · fault " + gs.gFLT : ""}` : (g.error || "not found");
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

function renderOperator() {
  const st = S.state, p = st.prompt, a = $("opActions"), panel = $("opPanel");
  panel.classList.toggle("attn", st.phase === "waiting" || st.phase === "done");
  panel.classList.toggle("fault", !!(p && p.kind === "fault") || st.phase === "error");
  const cur = st.current, npos = st.positions.length;
  const stopBtn = `<button class="btn danger" id="aStop" title="Ends the session now, the gripper opens, and analyses what was recorded">Stop and save</button>`;
  let step = "Not started", msg = "Set up the test on the Setup tab, then press Start collection.", btns = "";
  if (st.phase === "waiting") {
    step = `Position ${st.progress.pos_index + 1} of ${npos} · waiting for you`;
    msg = p.text;
    btns = `<button class="btn primary" id="aGo">Start ${esc(p.position)}</button>` + (p.previous ? `<button class="btn ghost" id="aRedoL">Redo ${esc(p.previous)}</button>` : "") + stopBtn;
  } else if (st.phase === "running" || st.phase === "paused") {
    step = cur ? `${posName(cur.position)} · sweep ${cur.rep + 1} of ${st.cfg.repeats} · rSP ${cur.speed}` : `Position ${st.progress.pos_index + 1} of ${npos}`;
    msg = st.phase === "paused" ? p.text : (S.pausing ? "Pausing after this grip. The gripper opens first." : "Running. Keep hands clear of the gripper.");
    btns = (st.phase === "paused" ? `<button class="btn primary" id="aResume">Resume</button>` : `<button class="btn" id="aPause">Pause after this grip</button>`)
      + (st.phase === "paused" && p && p.redo ? `<button class="btn ghost" id="aRedoL">Redo ${esc(p.redo)}</button>` : "")
      + `<button class="btn ghost" id="aRedo">Redo last grip</button>` + stopBtn;
  } else if (st.phase === "analysing") { step = "Analysing"; msg = p ? p.text : ""; }
  else if (st.phase === "done" || st.phase === "stopped" || st.phase === "error") {
    step = st.phase === "done" ? "Collection complete" : st.phase === "stopped" ? "Collection stopped" : "Error";
    msg = p ? p.text : st.error || ""; btns = S.files ? `<button class="btn primary" id="aRes">See results</button>` : "";
  }
  if (st.phase !== "paused") S.pausing = S.pausing && st.phase === "running";
  $("opStep").textContent = step; $("opMsg").textContent = msg;
  if (a.dataset.html !== btns) {
    a.innerHTML = btns; a.dataset.html = btns;
    const on = (id, f) => { const el = $(id); if (el) el.onclick = f; };
    on("aGo", () => send("continue"));
    on("aRedoL", () => send("redo_line"));
    on("aPause", () => { S.pausing = true; send("pause"); });
    on("aResume", () => { S.pausing = false; send("resume"); });
    on("aRedo", () => send("redo_last"));
    on("aRes", () => showTab("results"));
    on("aStop", () => send("stop"));
  }
  // pads
  const pos = st.phase === "waiting" ? (p.position === "full pad" ? null : +p.position.slice(1)) : cur ? cur.position : undefined;
  const doneRows = new Set(activeGrips().map(g => g.position));
  for (const id of ["padF0", "padF1"]) {
    let h = "";
    for (let t = 0; t < 28; t++) { const r = t >> 2, on = pos === null || (pos !== undefined && r === pos), dn = doneRows.has(r) || doneRows.has(null); h += `<i class="${on ? "on" : dn ? "done" : ""}"></i>`; }
    $(id).innerHTML = h;
  }
}

function renderProgress() {
  const st = S.state, pr = st.progress;
  const pct = pr.total ? pr.done / pr.total * 100 : 0;
  $("pFill").style.width = pct.toFixed(1) + "%";
  $("pDone").textContent = `${pr.done} / ${pr.total}`; $("pPct").textContent = `${pct.toFixed(0)} % of grips`;
  $("pEl").textContent = mmss(pr.elapsed);
  $("pRem").textContent = pr.remaining == null ? (st.phase === "done" ? "0:00" : "–") : "≈ " + mmss(pr.remaining);
  $("pEnd").textContent = pr.remaining == null ? "" : `ends ~${new Date(Date.now() + pr.remaining * 1000).toTimeString().slice(0, 5)}`;
  $("pSub").textContent = pr.total ? `${pr.avg_grip.toFixed(1)} s per grip · sock move ≈ ${Math.round(pr.sock_move)} s` : "";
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
  $("matrix").innerHTML = h;
}

function renderGripper() {
  const st = S.state, gs = st.conn.gripper.status || {}, cur = st.current;
  $("gSP").textContent = cur ? cur.speed : "–";
  $("gPO").textContent = gs.gPO ?? "–";
  $("gOBJ").textContent = gs.gOBJ == null ? "–" : `${gs.gOBJ} · ${["moving", "object (opening)", "object", "at position"][gs.gOBJ]}`;
  $("gG").textContent = cur ? cur.grip_force.toFixed(1) + " N" : "–";
  $("gF").textContent = cur ? cur.force_per_taxel.toFixed(1) + " N" : "–";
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
  $("ctSub").textContent = grip ? `grip ${grip.index + 1} · ${posName(grip.position)} · rSP ${grip.speed} · count above the grip's baseline` : "last grip · count above the grip's baseline";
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
    return `<tr class="${g.discarded ? "gone" : ""}"><td class="num">${g.index + 1}</td><td>${posName(g.position)}</td><td class="n">${g.rep + 1}/${reps}</td><td class="n">${g.speed}</td><td class="n">${g.grip_force.toFixed(1)}</td><td class="n">${g.force_per_taxel.toFixed(1)}</td><td class="n">${g.contact_gpo ?? "–"}</td><td class="n">${g.hold.length ? Math.round(med(g, 0)) : "–"}</td><td class="n">${g.hold.length ? Math.round(med(g, 1)) : "–"}</td><td class="n">${g.drift > 0 ? "+" : ""}${Math.round(g.drift)}</td><td>${chk}</td></tr>`;
  }).join("");
}

/* ------------------------------------------------------------ results --- */
function renderResults() {
  const has = !!(S.fits && S.files);
  $("noResults").hidden = has; $("resultsBody").hidden = !has;
  if (!has) return;
  const st = S.state, sum = S.files.summary, dir = (st.out_dir || "").split(/[\\/]/).pop();
  $("outDir").textContent = st.out_dir || "";
  const filled = sum.filled.length;
  $("kpis").innerHTML = `<span>Taxels fitted <b>${sum.fitted} / 56</b></span>` + (filled ? `<span class="warn">Filled with the pad median <b>${esc(sum.filled.join(", "))}</b></span>` : "")
    + `<span>Grips used <b>${sum.grips}</b> of ${sum.recorded ?? sum.grips}</span>`
    + (sum.early ? `<span class="warn">Started before the baseline settled <b>${sum.early}</b> (left out)</span>` : "")
    + (sum.outliers ? `<span>Outlier points left out <b>${sum.outliers}</b></span>` : "")
    + `<span>Flagged <b>${sum.flagged}</b></span>`
    + (sum.fit_method ? `<span>Fit <b>${sum.fit_method === "k6" ? "K fixed at 6 N" : "Cmax and K free"}</b></span>` : "")
    + kSpan(sum.k_check);
  const fl = S.fits.flat().filter(Boolean), rms = median(fl.map(f => f.rms));
  if (!isNaN(rms)) $("kpis").innerHTML += `<span>rms median <b>${rms.toFixed(0)}</b> counts</span>`;
  const fingers = st.cfg ? st.cfg.fingers : ["", ""];
  $("envT0").textContent = `Finger 0 · ${fingers[0] || ""}`; $("envT1").textContent = `Finger 1 · ${fingers[1] || ""}`;
  const desc = {
    report: "Raw data report: pad map, count vs force per taxel with its fit, load and unload per speed, envelopes, residual map",
    calibration_csv: "Calibration, a per-taxel table as CSV: K fixed at 6 N (recommended)", calibration_inc: "The same table as a C++ initialiser",
    calibration_free_csv: "Calibration, a per-taxel table as CSV: Cmax and K free per taxel", calibration_free_inc: "The same table as a C++ initialiser",
    fits: "Fit of every taxel, with its free-fit K",
    points: "Extracted count-to-force points, one row per taxel and grip", grips: "One row per grip: times, contact, flags",
    raw: "Every TSF frame and gripper status of every grip", session: "Setup, serials, plan, timing",
  };
  $("files").innerHTML = Object.entries(desc).filter(([k]) => S.files[k]).map(([k, d]) => {
    const f = S.files[k], link = k === "raw" ? "" : `<a class="btn ghost" href="/data/${encodeURIComponent(dir)}/${encodeURIComponent(f)}" target="_blank" rel="noopener">Open</a>`;
    return `<li><span class="p">${esc(f)}<small>${d}</small></span>${link}</li>`;
  }).join("") + (S.files.calibration_csv ? "" : `<li><span class="p" style="color:var(--warn)">No calibration file<small>No taxel could be fitted on a pad. See the report.</small></span></li>`);
  $("openReport").href = `/data/${encodeURIComponent(dir)}/report.html`;
  drawEnvelopes(); drawMaps();
}
$("openFolder").onclick = () => send("open_folder");
$("newSession").onclick = () => showTab("setup");
document.querySelectorAll("#mapSeg button").forEach(b => b.onclick = () => { S.mapKey = b.dataset.v; document.querySelectorAll("#mapSeg button").forEach(x => x.setAttribute("aria-pressed", String(x === b))); drawMaps(); });

function drawEnvelopes() {
  if (S.tab !== "results") return;
  const fitsAll = S.fits.flat().filter(Boolean);
  const xMax = Math.ceil(Math.max(5, ...fitsAll.map(f => f.f_max)) * 1.05 / 5) * 5;
  const yMax = Math.ceil(Math.max(200, ...fitsAll.map(f => model(f, f.f_max))) * 1.1 / 200) * 200;
  for (const pad of [0, 1]) {
    const fits = S.fits[pad].filter(Boolean);
    const { ctx, w, h } = fitCanvas($("env" + pad)), box = { L: 50, T: 8, W: w - 60, H: h - 38 };
    const X = v => box.L + v / xMax * box.W, Y = v => box.T + box.H - v / yMax * box.H;
    if (!fits.length) { axes(ctx, box, xMax, yMax, "Force per taxel (N)", "Count"); continue; }
    const fmin = Math.min(...fits.map(f => f.f_min)), fmax = Math.max(...fits.map(f => f.f_max));
    ctx.fillStyle = "rgba(160,170,200,.08)"; ctx.fillRect(X(0), box.T, X(fmin) - X(0), box.H);
    axes(ctx, box, xMax, yMax, "Force per taxel (N)", "Count");
    const rows = []; for (let k = 0; k <= 120; k++) { const F = fmax * k / 120, v = fits.map(f => model(f, F)).sort((a, b) => a - b); rows.push({ F, v }); }
    const q = (v, p) => v[Math.round(p * (v.length - 1))];
    const band = (lo, hi, al) => { ctx.beginPath(); rows.forEach((r, i) => i ? ctx.lineTo(X(r.F), Y(q(r.v, hi))) : ctx.moveTo(X(r.F), Y(q(r.v, hi)))); for (let i = rows.length - 1; i >= 0; i--) ctx.lineTo(X(rows[i].F), Y(q(rows[i].v, lo))); ctx.closePath(); ctx.fillStyle = css(pad ? "--f1" : "--f0"); ctx.globalAlpha = al; ctx.fill(); ctx.globalAlpha = 1; };
    band(0, 1, .16); band(.1, .9, .32);
    ctx.strokeStyle = "rgba(160,170,200,.35)"; ctx.lineWidth = .8;
    for (const f of fits) { ctx.beginPath(); rows.forEach((r, i) => i ? ctx.lineTo(X(r.F), Y(model(f, r.F))) : ctx.moveTo(X(r.F), Y(model(f, r.F)))); ctx.stroke(); }
    ctx.strokeStyle = css("--fg"); ctx.lineWidth = 2.2; ctx.beginPath(); rows.forEach((r, i) => i ? ctx.lineTo(X(r.F), Y(q(r.v, .5))) : ctx.moveTo(X(r.F), Y(q(r.v, .5)))); ctx.stroke();
  }
}
function drawMaps() {
  if (!S.fits) return;
  const key = S.mapKey, all = S.fits.flat().filter(f => f && !f.filled).map(f => f[key]).filter(v => v != null);
  const lo = Math.min(...all), hi = Math.max(...all);
  for (const pad of [0, 1]) $("map" + pad).innerHTML = S.fits[pad].map((f, t) => {
    if (!f) return `<div style="background:#333">T${t}<b>–</b></div>`;
    const v = f[key], u = v == null || hi === lo ? 0 : (v - lo) / (hi - lo);
    return `<div class="${f.filled ? "filled" : ""}" style="background:hsl(${210 - u * 170} 65% ${62 + u * 6}%)" title="Taxel ${t}: Cmax ${f.Cmax.toFixed(0)}, K ${f.K.toFixed(2)} N${f.K_free == null ? "" : `, free-fit K ${f.K_free.toFixed(2)} N`}, rms ${f.rms == null ? "–" : f.rms.toFixed(1)}${f.filled ? " · no fit, pad median" : ""}">T${t}<b>${v == null ? "–" : key.startsWith("K") ? v.toFixed(1) : Math.round(v)}</b></div>`;
  }).join("");
}

/* The median free-fit K of a session, flagged when it is far from the
   standard 6 N (analysis.k_check). */
function kSpan(kc) {
  if (!kc) return "";
  if (kc.median == null) return `<span title="${esc(kc.text)}">Free-fit K <b>not checked</b> (forces too low)</span>`;
  return `<span${kc.ok ? "" : ' class="warn"'} title="${esc(kc.text)}">Median free-fit K <b>${kc.median.toFixed(1)} N</b>${kc.ok ? "" : ` · far from 6 N`}</span>`;
}

/* --------------------------------------------------------------- data --- */
/* Browses the sessions saved in the data folder: /api/sessions lists them,
   then the tab reads points.csv and the calibration CSV of the one chosen,
   both served under /data/<session>/. Independent of the websocket. */
const D = { sessions: [], name: null, pts: [], fits: null, positions: [], colorBy: "line", mapKey: "Cmax", sel: { pad: 0, taxel: 13 } };

function parseCsv(text) {
  const lines = text.split(/\r?\n/).filter(l => l && !l.startsWith("#"));
  const head = lines.shift().split(",");
  return lines.map(l => { const v = l.split(","), o = {}; head.forEach((h, i) => o[h] = v[i]); return o; });
}
const socksName = s => s === "full" ? "full pad" : s === "line" ? "one line" : s || "–";
async function loadSessions() {
  try { D.sessions = await (await fetch("/api/sessions", { cache: "no-store" })).json(); } catch (e) { D.sessions = []; }
  const sel = $("dSession");
  sel.innerHTML = D.sessions.map(x => `<option value="${esc(x.name)}">${esc(x.name)} · ${esc(socksName(x.socks))}${x.outcome && x.outcome !== "done" ? " · " + esc(x.outcome) : ""}</option>`).join("");
  $("dEmpty").hidden = D.sessions.length > 0;
  if (!D.sessions.length) { $("dBody").hidden = true; $("dKpis").innerHTML = ""; $("dReport").hidden = true; return; }
  const want = D.name || decodeURIComponent((location.hash.match(/^#data=(.+)$/) || [])[1] || "");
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
  D.fits = null;
  if (s.fits) {
    try {
      const fits = [Array(28).fill(null), Array(28).fill(null)];
      for (const r of parseCsv(await (await fetch(base + "fits.csv", { cache: "no-store" })).text()))
        if (r.Cmax !== "") fits[+r.pad][+r.taxel] = { Cmax: +r.Cmax, K: +r.K, K_free: r.K_free === "" ? null : +r.K_free, f_min: 0, f_max: 0 };
      D.fits = fits;
    } catch (e) { D.fits = null; }
  }
  if (s.calibration) {
    try {
      const fits = [Array(28).fill(null), Array(28).fill(null)];
      for (const r of parseCsv(await (await fetch(base + encodeURIComponent(s.calibration), { cache: "no-store" })).text())) {
        const old = D.fits && D.fits[+r.pad][+r.taxel];
        fits[+r.pad][+r.taxel] = { Cmax: +r.Cmax, K: +r.K, K_free: old ? old.K_free : null, f_min: +r.f_min, f_max: +r.f_max };
      }
      D.fits = fits;
    } catch (e) { D.fits = null; }
  }
  // a taxel without kept points of its own got the pad median in the calibration file
  if (D.fits) for (const pad of [0, 1]) for (let t = 0; t < 28; t++) {
    const f = D.fits[pad][t]; if (f) f.filled = !D.pts.some(p => p.pad === pad && p.taxel === t && !p.out);
  }
  D.name = name;
  D.positions = [...new Set(D.pts.map(p => p.position))];
  if (fresh) { const first = D.pts.find(p => !p.out); if (first) D.sel = { pad: first.pad, taxel: first.taxel }; }
  $("dReport").hidden = !s.report; if (s.report) $("dReport").href = base + "report.html";
  const nOut = D.pts.filter(p => p.out).length, grips = new Set(D.pts.map(p => p.grip)).size;
  const fitted = D.fits ? D.fits.flat().filter(f => f && !f.filled).length : 0;
  $("dKpis").innerHTML = `<span>Sensor <b>${esc(s.sensor || "–")}</b></span><span>Fingers <b>${esc((s.fingers || []).map(f => f || "?").join(", "))}</b></span>`
    + `<span>Started <b>${esc(String(s.started || "–").replace("T", " "))}</b></span><span>Socks <b>${esc(socksName(s.socks))}</b></span>`
    + `<span>Grips used <b>${grips}</b></span><span>Points <b>${D.pts.length}</b></span><span>Left out <b>${nOut}</b></span>`
    + `<span${D.fits ? "" : ' class="warn"'}>Taxels fitted <b>${D.fits ? fitted + " / 56" : "no calibration file"}</b></span>`
    + (s.fit_method ? `<span>Fit <b>${s.fit_method === "k6" ? "K fixed at 6 N" : "Cmax and K free"}</b></span>` : "")
    + kSpan(s.k_check);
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
  if (S.tab !== "data" || !D.name) return;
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
  drawDataMaps(); drawDataTaxel();
}
function drawDataMaps() {
  const key = D.mapKey, nOut = (pad, t) => D.pts.filter(p => p.pad === pad && p.taxel === t && p.out).length;
  const val = (pad, t) => key === "out" ? nOut(pad, t) : D.fits && D.fits[pad][t] ? D.fits[pad][t][key] : null;
  const all = [];
  for (const pad of [0, 1]) for (let t = 0; t < 28; t++) { const f = D.fits && D.fits[pad][t]; if (key === "out" || (f && !f.filled)) all.push(val(pad, t)); }
  // colours on the 10th-90th percentile, so one runaway fit does not flatten the others
  const srt = all.filter(v => v != null).sort((a, b) => a - b), q = p => srt.length ? srt[Math.round(p * (srt.length - 1))] : 0;
  const lo = key === "out" ? 0 : q(.1), hi = key === "out" ? Math.max(1, q(1)) : q(.9);
  const short = v => Math.abs(v) >= 10000 ? Math.round(v / 1000) + "k" : Math.round(v);
  for (const pad of [0, 1]) {
    const el = $("dmap" + pad);
    el.innerHTML = Array.from({ length: 28 }, (_, t) => {
      const f = D.fits && D.fits[pad][t], v = val(pad, t), u = v == null || hi === lo ? 0 : Math.min(1, Math.max(0, (v - lo) / (hi - lo)));
      const cls = [f && f.filled ? "filled" : "", D.sel.pad === pad && D.sel.taxel === t ? "sel" : ""].join(" ").trim();
      const bg = v == null ? "#333" : key === "out" ? (v ? `hsl(4 75% ${78 - u * 22}%)` : "hsl(220 15% 70%)") : `hsl(${210 - u * 170} 65% ${62 + u * 6}%)`;
      const txt = v == null ? "–" : key.startsWith("K") ? (v >= 100 ? short(v) : v.toFixed(1)) : short(v);
      return `<div class="${cls}" data-t="${t}" style="background:${bg}" title="Finger ${pad}, taxel ${t}">T${t}<b>${txt}</b></div>`;
    }).join("");
    el.querySelectorAll("div[data-t]").forEach(d => d.onclick = () => { D.sel = { pad, taxel: +d.dataset.t }; drawDataMaps(); drawDataTaxel(); });
  }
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
    : `Cmax ${f.Cmax.toFixed(0)} · K ${f.K.toFixed(2)} N${f.K_free == null ? "" : ` (free fit ${f.K_free.toFixed(2)} N)`} · rms ${rms == null ? "–" : rms.toFixed(0)} · ${kept.length} kept, ${out.length} left out`;
}
$("dSession").onchange = e => loadSession(e.target.value);
$("dRefresh").onclick = () => loadSessions();
$("dShowFit").onchange = $("dShowOut").onchange = () => renderData();
document.querySelectorAll("#dColorSeg button").forEach(b => b.onclick = () => { D.colorBy = b.dataset.v; document.querySelectorAll("#dColorSeg button").forEach(x => x.setAttribute("aria-pressed", String(x === b))); renderData(); });
document.querySelectorAll("#dMapSeg button").forEach(b => b.onclick = () => { D.mapKey = b.dataset.v; document.querySelectorAll("#dMapSeg button").forEach(x => x.setAttribute("aria-pressed", String(x === b))); drawDataMaps(); });

/* ------------------------------------------------------------- render --- */
let lastHeavy = 0;
function render() {
  if (!S.state) return;
  renderSetup();
  if (S.tab === "collect") {
    renderOperator(); renderProgress(); renderGripper(); drawCountTime();
    const now = performance.now();
    if (now - lastHeavy > 900 || S.lastCount !== S.order.length) { lastHeavy = now; S.lastCount = S.order.length; drawScatter(); renderLog(); }
  } else if (S.tab === "results") renderResults();
}
window.addEventListener("resize", () => { S.lastCount = -1; render(); renderData(); });
estimate();
connect();
if (location.hash.startsWith("#data")) showTab("data");
